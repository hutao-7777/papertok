"""RRF fusion and AI quality scoring for PaperAgent."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from collections import Counter
from typing import Any

from ..sources.normalizer import PaperRecord


# ═══════════════════════════════════════════════════════════════════════
# RRF Fusion
# ═══════════════════════════════════════════════════════════════════════

LANE_WEIGHTS: dict[str, float] = {
    "relevance": 1.0,
    "recent": 0.8,
}

RRF_K: int = 60


# ── Stopwords ────────────────────────────────────────────────────────
_STOPWORDS: set[str] = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "could", "should", "may", "might", "can", "shall", "you", "your",
    "we", "our", "they", "them", "their", "its", "it", "this", "that",
    "these", "those", "not", "no", "nor", "so", "as", "if", "than",
    "too", "very", "just", "about", "also", "into", "over", "such",
    "only", "other", "new", "some", "any", "each", "all", "both",
    "few", "more", "most", "which", "who", "whom", "what", "when",
    "where", "how", "up", "out", "then", "now", "here", "there",
}


def _tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase alphanumeric tokens, removing stopwords."""
    tokens = re.findall(r"[a-zA-Z0-9一-鿿]+", text.lower())
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 1]


def _normalize_title(title: str) -> str:
    """Normalize a title for dedup comparison: lowercase, strip punctuation."""
    return re.sub(r"[^a-z0-9一-鿿\s]", "", title.lower().strip())


# ── Deduplication ────────────────────────────────────────────────────

def deduplicate(lane_docs: dict[str, list[PaperRecord]]) -> list[PaperRecord]:
    """Deduplicate papers across multiple retrieval lanes.

    Priority order: arxiv_id > doi > normalized title.
    """
    seen_ids: set[str] = set()
    seen_dois: set[str] = set()
    seen_titles: set[str] = set()
    result: list[PaperRecord] = []

    for lane_docs_list in lane_docs.values():
        for doc in lane_docs_list:
            # 1. arxiv_id
            if doc.arxiv_id and doc.arxiv_id in seen_ids:
                continue
            # 2. DOI
            if doc.doi and doc.doi in seen_dois:
                continue
            # 3. Normalized title
            norm_title = _normalize_title(doc.title)
            if norm_title and norm_title in seen_titles:
                continue

            # Record
            if doc.arxiv_id:
                seen_ids.add(doc.arxiv_id)
            if doc.doi:
                seen_dois.add(doc.doi)
            if norm_title:
                seen_titles.add(norm_title)
            result.append(doc)

    return result


# ── BM25 (Pure Python) ──────────────────────────────────────────────

def _bm25_score(
    query: str,
    text: str,
    doc_freq: dict[str, int],
    avg_len: float,
    total_docs: int,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    """Pure Python BM25 scoring between *query* and *text*.

    Parameters
    ----------
    doc_freq : dict
        Number of documents in the corpus that contain each token.
    avg_len : float
        Average document length (in tokens) across the corpus.
    total_docs : int
        Total number of documents in the corpus.
    """
    query_tokens = _tokenize(query)
    doc_tokens = _tokenize(text)
    doc_len = len(doc_tokens)

    if doc_len == 0 or not query_tokens:
        return 0.0

    tf = Counter(doc_tokens)
    score = 0.0

    for qt in query_tokens:
        n = doc_freq.get(qt, 0)
        if n == 0:
            continue
        idf = math.log((total_docs - n + 0.5) / (n + 0.5) + 1.0)
        f = tf.get(qt, 0)
        numerator = f * (k1 + 1)
        denominator = f + k1 * (1 - b + b * doc_len / avg_len)
        score += idf * numerator / denominator

    return score


# ── Hashing-based local embedding ───────────────────────────────────

def _hashed_vector(text: str, dimensions: int = 512) -> dict[int, float]:
    """Create a sparse hash-based vector from *text* using SHA-256.

    Features: word tokens + character 3-grams.
    Returns an L2-normalized sparse vector represented as ``{index: value}``.
    """
    tokens = _tokenize(text)

    features: list[str] = list(tokens)

    # Character 3-grams (from the original, un-tokenized lowercase text)
    clean = re.sub(r"[^a-z0-9一-鿿]", "", text.lower())
    for i in range(len(clean) - 2):
        features.append(clean[i : i + 3])

    if not features:
        return {}

    # Hash each feature → bin index
    bins: dict[int, float] = {}
    for feat in features:
        h = hashlib.sha256(feat.encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "big") % dimensions
        bins[idx] = bins.get(idx, 0.0) + 1.0

    # L2-normalize
    norm = math.sqrt(sum(v * v for v in bins.values()))
    if norm > 0:
        for k in bins:
            bins[k] /= norm

    return bins


def _cosine_similarity(a: dict[int, float], b: dict[int, float]) -> float:
    """Cosine similarity between two sparse vectors (L2-normalized)."""
    if not a or not b:
        return 0.0
    # Since both are L2-normalized, dot product == cosine similarity.
    dot = 0.0
    # Iterate over the smaller dict
    if len(a) > len(b):
        a, b = b, a
    for k, va in a.items():
        vb = b.get(k, 0.0)
        dot += va * vb
    return max(0.0, min(1.0, dot))


def _term_coverage(query: str, document: str) -> float:
    """Fraction of query tokens that appear in the document text."""
    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return 0.0
    d_tokens = set(_tokenize(document))
    return len(q_tokens & d_tokens) / len(q_tokens)


# ── RRF Fusion ──────────────────────────────────────────────────────

def fuse_candidates_rrf(
    query: str,
    lane_docs: dict[str, list[PaperRecord]],
    pool_max: int = 3000,
    rrf_k: int = 60,
) -> list[tuple[PaperRecord, float]]:
    """Multi-lane RRF fusion with BM25 + local embedding + term coverage.

    For each unique document::

        rrf_score = sum(LANE_WEIGHTS[lane] / (rrf_k + lane_rank)
                        for each lane the doc appears in)
        final = rrf_score
                + 0.35 * bm25_normalized
                + 0.35 * local_cosine_similarity
                + 0.20 * term_coverage

    Returns list of ``(PaperRecord, final_score)`` sorted descending,
    truncated to *pool_max*.
    """
    # 1. Build a full corpus for BM25 statistics
    all_docs: list[PaperRecord] = []
    for docs in lane_docs.values():
        all_docs.extend(docs)

    # Deduplicate while preserving first-seen order
    unique_docs = deduplicate(lane_docs)

    # Build corpus stats for BM25
    corpus_texts = [
        _tokenize(doc.title + " " + doc.abstract) for doc in unique_docs
    ]
    doc_freq: dict[str, int] = {}
    for tokens in corpus_texts:
        for t in set(tokens):
            doc_freq[t] = doc_freq.get(t, 0) + 1
    total_docs = len(unique_docs)
    avg_len = (
        sum(len(t) for t in corpus_texts) / total_docs if total_docs > 0 else 1.0
    )

    # 2. Build lane rank maps (1-indexed), respecting per-lane ordering
    lane_ranks: dict[str, dict[str, int]] = {}
    for lane, docs in lane_docs.items():
        lane_ranks[lane] = {}
        for rank, doc in enumerate(docs, start=1):
            key = doc.arxiv_id or _normalize_title(doc.title)
            if key not in lane_ranks[lane]:
                lane_ranks[lane][key] = rank

    # 3. Pre-compute local embedding and term coverage for each unique doc
    query_vec = _hashed_vector(query)

    bm25_scores: list[float] = []
    cosine_scores: list[float] = []
    coverage_scores: list[float] = []

    for doc in unique_docs:
        full_text = doc.title + " " + doc.abstract
        # BM25
        bm = _bm25_score(query, full_text, doc_freq, avg_len, total_docs)
        bm25_scores.append(bm)
        # Cosine via hashed vectors
        doc_vec = _hashed_vector(full_text)
        cosine_scores.append(_cosine_similarity(query_vec, doc_vec))
        # Term coverage
        coverage_scores.append(_term_coverage(query, full_text))

    # Normalise BM25 to [0, 1] range across the pool
    max_bm = max(bm25_scores) if bm25_scores else 1.0
    bm25_norm = [s / max_bm for s in bm25_scores] if max_bm > 0 else bm25_scores

    # 4. Compute final scores
    scored: list[tuple[PaperRecord, float]] = []
    for i, doc in enumerate(unique_docs):
        # RRF contribution
        rrf_score = 0.0
        for lane, docs in lane_docs.items():
            key = doc.arxiv_id or _normalize_title(doc.title)
            rank = lane_ranks[lane].get(key)
            if rank is not None:
                lane_weight = LANE_WEIGHTS.get(lane, 1.0)
                rrf_score += lane_weight / (rrf_k + rank)

        final = (
            rrf_score
            + 0.35 * bm25_norm[i]
            + 0.35 * cosine_scores[i]
            + 0.20 * coverage_scores[i]
        )
        scored.append((doc, final))

    # 5. Sort descending, truncate
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:pool_max]


# ═══════════════════════════════════════════════════════════════════════
# AI Quality Scoring
# ═══════════════════════════════════════════════════════════════════════

from ..agent.prompts import QUALITY_SCORING_SYSTEM_PROMPT


def _format_paper_for_prompt(paper) -> str:
    """Format a PaperRecord or dict as a compact string for the LLM prompt."""
    if isinstance(paper, dict):
        # Handle dict from DB cache
        authors_raw = paper.get("authors", [])
        title = paper.get("title", "")
        abstract = paper.get("abstract", "")
        year = paper.get("year")
        primary_category = paper.get("primary_category", "")
        arxiv_id = paper.get("arxiv_id", "")
    else:
        authors_raw = paper.authors
        title = paper.title
        abstract = paper.abstract
        year = paper.year
        primary_category = paper.primary_category
        arxiv_id = paper.arxiv_id

    # Normalize authors: handle both string and dict forms
    author_list = authors_raw if isinstance(authors_raw, list) else []
    authors = ", ".join(
        a.get("name", a) if isinstance(a, dict) else str(a)
        for a in author_list[:5]
    )
    if len(author_list) > 5:
        authors += " et al."
    lines = [
        f"arxiv_id: {arxiv_id}",
        f"标题: {title}",
        f"作者: {authors}",
        f"年份: {year or 'N/A'}",
        f"分类: {primary_category}",
        f"摘要: {(abstract or '')[:200]}",
    ]
    return "\n".join(lines)


async def _score_batch(
    llm_client: Any,
    question: str,
    batch: list[PaperRecord],
    temperature: float = 0.1,
) -> list[dict]:
    """Score a single batch of papers. Returns list of quality dicts or empty list on failure."""
    papers_text = "\n\n---\n\n".join(
        _format_paper_for_prompt(p) for p in batch
    )
    user_prompt = (
        f"研究问题: {question}\n\n"
        f"请对以下 {len(batch)} 篇论文进行含金量分析:\n\n"
        f"{papers_text}"
    )

    messages = [
        {"role": "system", "content": QUALITY_SCORING_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    try:
        raw = await llm_client.chat(messages, temperature=temperature)
        # Extract JSON array from response (handle markdown fences)
        json_match = re.search(r"\[\s*\{.*\}\s*\]", raw, re.DOTALL)
        if not json_match:
            return []
        parsed = json.loads(json_match.group(0))
        if not isinstance(parsed, list):
            return []
        return parsed
    except Exception:
        return []


async def quality_scoring(
    llm_client: Any,
    question: str,
    candidates: list[PaperRecord],
    batch_size: int = 5,
    concurrency: int = 5,
    timeout_seconds: int = 60,
    enabled: bool = True,
) -> dict[str, dict[str, Any]]:
    """AI quality scoring via LLM. Batched, concurrent.

    Parameters
    ----------
    llm_client : object
        An LLM client with an async ``chat(messages, temperature)`` method.
    question : str
        The original research question for context.
    candidates : list[PaperRecord]
        Papers to score.
    batch_size : int
        Papers per batch.
    concurrency : int
        Maximum concurrent LLM calls.
    timeout_seconds : int
        Per-batch timeout.
    enabled : bool
        If ``False``, returns an empty dict immediately.

    Returns
    -------
    dict
        Mapping of ``arxiv_id`` → quality data dict (with keys
        ``quality_score``, ``reasoning``, ``novelty``, ``rigor``, ``impact``).
        Empty dict if scoring is disabled or all batches fail.
    """
    if not enabled or not candidates:
        return {}

    batches = [
        candidates[i : i + batch_size]
        for i in range(0, len(candidates), batch_size)
    ]

    sem = asyncio.Semaphore(concurrency)
    all_scores: list[dict] = []

    async def _score_one_batch(
        batch: list[PaperRecord], idx: int
    ) -> None:
        async with sem:
            try:
                result = await asyncio.wait_for(
                    _score_batch(llm_client, question, batch),
                    timeout=timeout_seconds,
                )
                all_scores.extend(result)
            except asyncio.TimeoutError:
                pass  # emit_log would go here in the full pipeline
            except Exception:
                pass

    tasks = [
        _score_one_batch(batch, i) for i, batch in enumerate(batches)
    ]
    await asyncio.gather(*tasks, return_exceptions=True)

    # Index by arxiv_id
    out: dict[str, dict[str, Any]] = {}
    for entry in all_scores:
        if not isinstance(entry, dict):
            continue
        aid = entry.get("arxiv_id", "")
        if not aid:
            continue
        try:
            score = float(entry.get("quality_score"))
        except (TypeError, ValueError):
            continue
        out[aid] = {
            "quality_score": score,
            "reasoning": entry.get("reasoning", ""),
            "novelty": float(entry.get("novelty")) if entry.get("novelty") is not None else None,
            "rigor": float(entry.get("rigor")) if entry.get("rigor") is not None else None,
            "impact": float(entry.get("impact")) if entry.get("impact") is not None else None,
            "quality_timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return out
