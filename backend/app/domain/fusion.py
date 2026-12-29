"""RRF fusion for PaperAgent."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from .models import PaperRecord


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
