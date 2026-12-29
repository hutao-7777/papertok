"""arXiv query string validation, sanitisation and fallback construction."""

from __future__ import annotations

import re

ALLOWED_PREFIXES: frozenset[str] = frozenset(
    {"all", "ti", "abs", "au", "cat", "co", "jr", "rn", "id"}
)
MAX_QUERY_LENGTH = 512

_QUOTED_RE = re.compile(r'"[^"]*"')
_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]+):")
_EDGE_OP_RE = re.compile(r"(\b(?:AND|OR|ANDNOT)\s*$)|(^(?:AND|OR|ANDNOT)\b)")


def normalize_query(query: str) -> str:
    """Strip control characters and collapse whitespace."""
    cleaned = "".join(ch for ch in query if ch >= " " or ch == "\t")
    return re.sub(r"\s+", " ", cleaned).strip()


def escape_term(term: str) -> str:
    """Escape a free-text term for use inside a quoted arXiv phrase."""
    return normalize_query(normalize_query(term).replace('"', " "))


def validate_arxiv_query(query: str) -> str | None:
    """Return a normalised query if valid, else ``None``."""
    q = normalize_query(query)
    if not q or len(q) > MAX_QUERY_LENGTH:
        return None
    if q.count('"') % 2 != 0:
        return None
    if q.count("(") != q.count(")"):
        return None
    if _EDGE_OP_RE.search(q):
        return None
    unquoted = _QUOTED_RE.sub(" ", q)
    prefixes = [m.group(1).lower() for m in _PREFIX_RE.finditer(unquoted)]
    if not prefixes:
        return None
    if any(p not in ALLOWED_PREFIXES for p in prefixes):
        return None
    return q


def build_fallback_query(keywords: list[str]) -> str:
    """Build a safe ``all:`` query from keywords (max 5 AND-ed terms)."""
    terms = [escape_term(k) for k in keywords]
    terms = [t for t in terms if t]
    if not terms:
        return ""
    return " AND ".join(f'all:"{t}"' for t in terms[:5])
