"""Pure quality-scoring helpers: prompt building and LLM output parsing."""

from __future__ import annotations

import json
import re
from typing import Any

from .models import QualityScore
from .prompts import QUALITY_SCORING_SYSTEM_PROMPT


def _as_dict(paper: Any) -> dict:
    if isinstance(paper, dict):
        return paper
    if hasattr(paper, "to_dict"):
        return paper.to_dict()
    return {}


def format_paper_for_prompt(paper: Any) -> str:
    p = _as_dict(paper)
    authors_raw = p.get("authors", [])
    author_list = authors_raw if isinstance(authors_raw, list) else []
    authors = ", ".join(
        a.get("name", "") if isinstance(a, dict) else str(a) for a in author_list[:5]
    )
    if len(author_list) > 5:
        authors += " et al."
    return "\n".join(
        [
            f"arxiv_id: {p.get('arxiv_id', '')}",
            f"标题: {p.get('title', '')}",
            f"作者: {authors}",
            f"年份: {p.get('year') or 'N/A'}",
            f"分类: {p.get('primary_category', '')}",
            f"摘要: {(p.get('abstract') or '')[:200]}",
        ]
    )


def build_scoring_messages(question: str, batch: list[Any]) -> list[dict]:
    papers_text = "\n\n---\n\n".join(format_paper_for_prompt(p) for p in batch)
    user_prompt = (
        f"研究问题: {question}\n\n"
        f"请对以下 {len(batch)} 篇论文进行含金量分析:\n\n{papers_text}"
    )
    return [
        {"role": "system", "content": QUALITY_SCORING_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def _clamp_score(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(10.0, v))


def _extract_json_array(raw: str) -> list | None:
    """Return the first decodable non-empty JSON array of objects in ``raw``."""
    decoder = json.JSONDecoder()
    length = len(raw)
    idx = 0
    while True:
        start = raw.find("[", idx)
        if start == -1:
            return None
        lookahead = start + 1
        while lookahead < length and raw[lookahead] in " \t\r\n":
            lookahead += 1
        if lookahead < length and raw[lookahead] == "{":
            try:
                parsed, _ = decoder.raw_decode(raw, start)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list) and parsed:
                return parsed
        idx = start + 1


def parse_scores(raw: str) -> dict[str, QualityScore]:
    """Parse the LLM's JSON array response into ``{arxiv_id: QualityScore}``."""
    out: dict[str, QualityScore] = {}
    parsed = _extract_json_array(raw)
    if parsed is None:
        match = re.search(r"\[\s*\{.*\}\s*\]", raw, re.DOTALL)
        if not match:
            return out
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError:
            return out
    if not isinstance(parsed, list):
        return out
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        aid = str(entry.get("arxiv_id", "")).strip()
        score = _clamp_score(entry.get("quality_score"))
        if not aid or score is None:
            continue
        out[aid] = QualityScore(
            arxiv_id=aid,
            quality_score=score,
            reasoning=str(entry.get("reasoning", "") or ""),
            novelty=_clamp_score(entry.get("novelty")),
            rigor=_clamp_score(entry.get("rigor")),
            impact=_clamp_score(entry.get("impact")),
        )
    return out
