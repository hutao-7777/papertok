"""Pure profile computation: signal weights with time decay."""

from __future__ import annotations

import re
from datetime import datetime, timezone

SIGNAL_WEIGHTS: dict[str, float] = {
    "like": 1.0,
    "bookmark": 0.8,
    "dislike": -0.5,
    "set_interest": 0.6,
    "view": 0.4,
    "click_pdf": 0.5,
    "search": 0.3,
    "export": 0.6,
    "scroll_visible": 0.1,
}

SIGNAL_HALF_LIFE_DAYS: dict[str, float | None] = {
    "like": None,
    "bookmark": None,
    "dislike": None,
    "set_interest": None,
    "view": 7,
    "click_pdf": 14,
    "search": 30,
    "export": None,
    "scroll_visible": 7,
}

_STOPWORDS: set[str] = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will",
    "would", "could", "should", "may", "might", "can", "shall",
    "to", "of", "in", "for", "on", "with", "at", "by", "from",
    "as", "into", "through", "during", "before", "after", "above",
    "below", "between", "under", "and", "but", "or", "nor", "not",
    "so", "yet", "both", "either", "neither", "each", "every",
    "all", "any", "few", "more", "most", "other", "some", "such",
    "no", "only", "own", "same", "than", "too", "very", "just",
    "that", "this", "these", "those", "it", "its", "we", "they",
    "them", "their", "he", "she", "his", "her", "which", "who",
    "whom", "what", "when", "where", "how", "if", "then", "else",
}


def compute_weight(event_type: str, raw_value: float, event_age_days: float) -> float:
    """weight = SIGNAL_WEIGHTS[type] * value * decay(0.5 ^ age/half_life)."""
    base = SIGNAL_WEIGHTS.get(event_type, 0.0)
    half_life = SIGNAL_HALF_LIFE_DAYS.get(event_type)
    if half_life is not None and event_age_days > 0:
        decay = 0.5 ** (event_age_days / half_life)
    else:
        decay = 1.0
    return base * raw_value * decay


def tokenize_keywords(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z-]*[a-zA-Z]", text.lower())
    return [w for w in words if len(w) > 2 and w not in _STOPWORDS]


def _age_days(created_at: str, now: datetime) -> float:
    try:
        dt = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (now - dt).total_seconds() / 86400.0)
    except (ValueError, TypeError):
        return 0.0


def build_profile_data(
    events: list[dict], papers: dict[str, dict], now: datetime | None = None
) -> dict:
    """Aggregate preference events into profile fields.

    An event's ``value`` defaults to 1.0 when absent/``None``; a non-numeric
    value is ignored (the event is skipped) rather than aborting the build.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    category_weights: dict[str, float] = {}
    keyword_weights: dict[str, float] = {}
    year_weights: dict[int, float] = {}
    quality_weighted_sum = 0.0
    quality_weight_total = 0.0

    for ev in events:
        raw_value = ev.get("value")
        if raw_value is None:
            value = 1.0
        else:
            try:
                value = float(raw_value)
            except (TypeError, ValueError):
                continue
        w = compute_weight(
            str(ev.get("event_type", "")),
            value,
            _age_days(str(ev.get("created_at", "")), now),
        )
        if w == 0:
            continue
        paper = papers.get(str(ev.get("arxiv_id", "")))
        if not paper:
            continue
        for cat in paper.get("categories", []) or []:
            category_weights[cat] = category_weights.get(cat, 0.0) + w
        text = f"{paper.get('title', '')} {paper.get('abstract', '')}"
        for tok in tokenize_keywords(text):
            keyword_weights[tok] = keyword_weights.get(tok, 0.0) + w
        year = paper.get("year")
        if year:
            year_weights[int(year)] = year_weights.get(int(year), 0.0) + w
        qs = paper.get("quality_score")
        if qs is not None and w > 0:
            quality_weighted_sum += float(qs) * w
            quality_weight_total += w

    positive_cats = {c: w for c, w in category_weights.items() if w > 0}
    total_cat = sum(positive_cats.values()) or 1.0
    top_categories = {
        c: w / total_cat
        for c, w in sorted(positive_cats.items(), key=lambda kv: -kv[1])[:10]
    }
    top_keywords = [
        k for k, w in sorted(keyword_weights.items(), key=lambda kv: -kv[1]) if w > 0
    ][:30]
    preferred_years = [
        y for y, w in sorted(year_weights.items(), key=lambda kv: -kv[1]) if w > 0
    ][:5]
    quality_threshold = (
        max(5.0, quality_weighted_sum / quality_weight_total)
        if quality_weight_total > 0
        else 5.0
    )

    return {
        "top_categories": top_categories,
        "top_keywords": top_keywords,
        "quality_threshold": quality_threshold,
        "preferred_years": preferred_years,
        "total_interactions": len(events),
    }
