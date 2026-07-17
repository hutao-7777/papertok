"""Chat routes: /api/chat — SSE streaming with tool-calling support."""

import asyncio
import json
import re

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..agent.searcher import SearchAgent
from ..agent.ranking import quality_scoring
from ..agent.prompts import CHAT_SYSTEM_PROMPT

router = APIRouter()

# ── Constants ────────────────────────────────────────────────────────

MAX_TOOL_ROUNDS = 3

# Regex to find [TOOL:name] {json} [/TOOL] markers in LLM output
_TOOL_RE = re.compile(
    r"\[TOOL:([^\]]+)\]\s*(\{(?:[^{}]|\{[^{}]*\})*\})\s*\[/TOOL\]",
    re.DOTALL,
)


# ── Request model ────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    messages: list[dict]
    arxiv_ids: list[str] = []


# ── Paper context builder ────────────────────────────────────────────

def _build_paper_context(paper_dicts: dict[str, dict]) -> str:
    """Build a compact context block from cached paper dicts."""
    if not paper_dicts:
        return ""
    lines = ["\n## 当前上下文中的论文\n"]
    for aid, p in paper_dicts.items():
        authors = p.get("authors", [])
        if isinstance(authors, list):
            author_str = ", ".join(
                a.get("name", a) if isinstance(a, dict) else str(a)
                for a in authors[:3]
            )
            if len(authors) > 3:
                author_str += " et al."
        else:
            author_str = str(authors)
        lines.append(
            f"- [{aid}] {p.get('title', '')} ({p.get('year', '')}) - {author_str}"
        )
        abstract = (p.get("abstract", "") or "")[:150]
        if abstract:
            lines.append(f"  摘要: {abstract}...")
    return "\n".join(lines)


# ── Tool parser ──────────────────────────────────────────────────────

def _parse_tool_calls(text: str) -> list[tuple[str, dict, tuple[int, int]]]:
    """Find all ``[TOOL:name] {json} [/TOOL]`` markers in *text*.

    Returns list of ``(tool_name, args_dict, (start, end))`` tuples.
    """
    results: list[tuple[str, dict, tuple[int, int]]] = []
    for m in _TOOL_RE.finditer(text):
        name = m.group(1).strip()
        try:
            args = json.loads(m.group(2))
        except json.JSONDecodeError:
            continue
        if isinstance(args, dict):
            results.append((name, args, m.span()))
    return results


# ── Tool executors ───────────────────────────────────────────────────

async def _execute_tool(
    tool_name: str,
    args: dict,
    search_agent: SearchAgent,
    db,
    llm,
    config,
) -> dict:
    """Execute a single tool call and return the result dict."""
    if tool_name == "search_papers":
        query = args.get("query", "")
        if not query:
            return {"error": "query is required"}
        result = await search_agent.search(query)
        ranked = result.get("ranked", [])[:15]
        papers = []
        for p in ranked:
            papers.append({
                "arxiv_id": p.get("arxiv_id", ""),
                "title": p.get("title", ""),
                "authors": p.get("authors", []),
                "year": p.get("year"),
                "abstract": (p.get("abstract", "") or "")[:300],
                "quality_score": p.get("quality_score"),
            })
        return {"papers": papers, "total": len(papers)}

    if tool_name == "analyze_papers":
        arxiv_ids = args.get("arxiv_ids", [])
        criterion = args.get("criterion", "overall quality")
        if not arxiv_ids:
            return {"error": "arxiv_ids is required"}

        paper_dicts = await db.get_cached_papers(arxiv_ids)
        candidates = [paper_dicts[aid] for aid in arxiv_ids if aid in paper_dicts]

        if not candidates:
            return {"error": "no cached papers found for the given IDs"}

        scores = await quality_scoring(
            llm_client=llm,
            question=criterion,
            candidates=candidates,
            batch_size=config.quality_batch_size,
            concurrency=config.quality_concurrency,
            timeout_seconds=config.quality_timeout_seconds,
            enabled=True,
        )

        results = []
        for aid in arxiv_ids:
            if aid in scores:
                s = scores[aid]
                results.append({
                    "arxiv_id": aid,
                    "quality_score": s.get("quality_score"),
                    "reasoning": s.get("reasoning", ""),
                    "novelty": s.get("novelty"),
                    "rigor": s.get("rigor"),
                    "impact": s.get("impact"),
                })

        return {"scores": results, "criterion": criterion}

    return {"error": f"unknown tool: {tool_name}"}


# ── SSE streaming endpoint ───────────────────────────────────────────

@router.post("/chat")
async def chat_endpoint(req: ChatRequest, request: Request):
    """SSE streaming chat endpoint with tool-calling support.

    Events emitted (SSE ``event:`` field = ``type`` key in the JSON payload):

    - ``text_delta`` — incremental LLM token text
    - ``tool_call`` — a tool invocation request
    - ``tool_result`` — result from an executed tool
    - ``done`` — conversation complete
    - ``error`` — something went wrong
    """
    llm = request.app.state.llm
    db = request.app.state.db
    config = request.app.state.config
    old_agent = request.app.state.search_agent
    search_agent = SearchAgent(
        old_agent.config, old_agent.llm, old_agent.provider, old_agent.db
    )

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()

        async def emit(evt: dict):
            try:
                queue.put_nowait(evt)
            except asyncio.QueueFull:
                pass

        # ── Background task: run the agentic chat loop ────────────
        async def run_chat():
            try:
                # Build system message with optional paper context
                system_content = CHAT_SYSTEM_PROMPT
                if req.arxiv_ids:
                    paper_dicts = await db.get_cached_papers(req.arxiv_ids)
                    context_block = _build_paper_context(paper_dicts)
                    if context_block:
                        system_content += context_block

                messages = [{"role": "system", "content": system_content}]
                messages.extend(req.messages)

                # ── Tool-calling loop ────────────────────────────
                for _round_num in range(1, MAX_TOOL_ROUNDS + 1):
                    full_text = ""
                    try:
                        async for chunk in llm.chat_stream(messages, temperature=0.7):
                            full_text += chunk
                            await emit({"type": "text_delta", "content": chunk})
                    except Exception as exc:
                        await emit({
                            "type": "error",
                            "message": f"LLM 调用失败: {exc}",
                        })
                        return

                    # Check for tool-call markers in the accumulated text
                    tool_calls = _parse_tool_calls(full_text)
                    if not tool_calls:
                        # No tool calls — conversation finished naturally
                        await emit({"type": "done"})
                        return

                    # Strip tool-call blocks from the displayed assistant text
                    assistant_text = full_text
                    for _, _, span in reversed(tool_calls):
                        assistant_text = (
                            assistant_text[: span[0]] + assistant_text[span[1] :]
                        )
                    assistant_text = assistant_text.strip()
                    if not assistant_text:
                        assistant_text = "我来帮你处理。"

                    messages.append({
                        "role": "assistant",
                        "content": assistant_text,
                    })

                    # Execute each tool, emit events and feed results back
                    for tool_name, args, _span in tool_calls:
                        await emit({
                            "type": "tool_call",
                            "tool": tool_name,
                            "args": args,
                        })

                        result = await _execute_tool(
                            tool_name, args, search_agent, db, llm, config,
                        )

                        await emit({
                            "type": "tool_result",
                            "tool": tool_name,
                            "result": result,
                        })

                        messages.append({
                            "role": "tool",
                            "content": json.dumps(result, ensure_ascii=False),
                        })

                # Max rounds reached without a final answer
                await emit({"type": "done"})

            except Exception as exc:
                await emit({"type": "error", "message": str(exc)})

        chat_task = asyncio.create_task(run_chat())

        try:
            while not chat_task.done() or not queue.empty():
                try:
                    evt = queue.get_nowait()
                    yield (
                        f"event: {evt['type']}\n"
                        f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
                    )
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.05)

            # Re-raise any exception from the background task
            await chat_task
        except Exception as exc:
            yield (
                f"event: error\n"
                f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"
            )
        finally:
            if not chat_task.done():
                chat_task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
