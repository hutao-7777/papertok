"""Chat service: streaming chat with pseudo tool-calling (same protocol as v0.1)."""

from __future__ import annotations

import json
import logging
import re

from ..config import AgentConfig
from ..domain.prompts import CHAT_SYSTEM_PROMPT
from ..events import Emitter
from ..infra.db.repositories import PapersRepo
from ..infra.llm.base import LLMClient
from .scoring_service import ScoringService
from .search_service import SearchService

MAX_TOOL_ROUNDS = 3

logger = logging.getLogger(__name__)

_TOOL_RE = re.compile(
    r"\[TOOL:([^\]]+)\]\s*(\{(?:[^{}]|\{[^{}]*\})*\})\s*\[/TOOL\]",
    re.DOTALL,
)


class ChatService:
    def __init__(
        self,
        llm: LLMClient,
        config: AgentConfig,
        search: SearchService,
        scoring: ScoringService,
        papers: PapersRepo,
    ):
        self.llm = llm
        self.config = config
        self.search = search
        self.scoring = scoring
        self.papers = papers

    # ── Tool parsing ─────────────────────────────────────────────────────

    @staticmethod
    def parse_tool_calls(text: str) -> list[tuple[str, dict, tuple[int, int]]]:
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

    @staticmethod
    def build_paper_context(paper_dicts: dict[str, dict]) -> str:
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
            lines.append(f"- [{aid}] {p.get('title', '')} ({p.get('year', '')}) - {author_str}")
            abstract = (p.get("abstract", "") or "")[:150]
            if abstract:
                lines.append(f"  摘要: {abstract}...")
        return "\n".join(lines)

    # ── Streaming run ────────────────────────────────────────────────────

    async def run(self, messages: list[dict], arxiv_ids: list[str], emit: Emitter) -> None:
        try:
            system_content = CHAT_SYSTEM_PROMPT
            if arxiv_ids:
                paper_dicts = await self.papers.get_many(arxiv_ids)
                context_block = self.build_paper_context(paper_dicts)
                if context_block:
                    system_content += context_block

            full_messages = [{"role": "system", "content": system_content}]
            full_messages.extend(messages)

            for _ in range(MAX_TOOL_ROUNDS):
                full_text = ""
                try:
                    async for chunk in self.llm.chat_stream(full_messages, temperature=0.7):
                        full_text += chunk
                        await emit({"type": "text_delta", "content": chunk})
                except Exception as exc:
                    logger.exception("chat LLM stream failed")
                    await emit({"type": "error", "message": f"LLM 调用失败: {exc}"})
                    return

                tool_calls = self.parse_tool_calls(full_text)
                if not tool_calls:
                    await emit({"type": "done"})
                    return

                assistant_text = full_text
                for _, _, span in reversed(tool_calls):
                    assistant_text = assistant_text[: span[0]] + assistant_text[span[1]:]
                assistant_text = assistant_text.strip() or "我来帮你处理。"
                full_messages.append({"role": "assistant", "content": assistant_text})

                tool_results: list[str] = []
                for tool_name, args, _span in tool_calls:
                    await emit({"type": "tool_call", "tool": tool_name, "args": args})
                    result = await self._execute_tool(tool_name, args)
                    await emit({"type": "tool_result", "tool": tool_name, "result": result})
                    tool_results.append(
                        f"[{tool_name}] {json.dumps(result, ensure_ascii=False)}"
                    )
                # Pseudo tool-calling: no real OpenAI tool_calls were emitted, so a
                # role="tool" message would be rejected (missing tool_call_id).
                # Feed the results back as a single user message instead.
                full_messages.append({
                    "role": "user",
                    "content": "工具返回结果：\n" + "\n".join(tool_results),
                })

            await emit({"type": "done"})
        except Exception as exc:
            logger.exception("chat run failed")
            await emit({"type": "error", "message": str(exc)})

    async def _execute_tool(self, tool_name: str, args: dict) -> dict:
        if tool_name == "search_papers":
            query = args.get("query", "")
            if not query:
                return {"error": "query is required"}
            result = await self.search.run(query)
            papers = []
            for p in result.get("ranked", [])[:15]:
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
            paper_dicts = await self.papers.get_many(arxiv_ids)
            candidates = [paper_dicts[aid] for aid in arxiv_ids if aid in paper_dicts]
            if not candidates:
                return {"error": "no cached papers found for the given IDs"}
            scores = await self.scoring.rescore(criterion, candidates)
            results = []
            for aid in arxiv_ids:
                if aid in scores:
                    s = scores[aid]
                    results.append({
                        "arxiv_id": aid,
                        "quality_score": s.get("quality_score"),
                        "reasoning": s.get("quality_reasoning", ""),
                        "novelty": s.get("quality_novelty"),
                        "rigor": s.get("quality_rigor"),
                        "impact": s.get("quality_impact"),
                    })
            return {"scores": results, "criterion": criterion}

        return {"error": f"unknown tool: {tool_name}"}
