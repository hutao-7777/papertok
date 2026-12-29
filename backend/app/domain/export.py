"""Paper export utilities: BibTeX, CSV, JSON."""

import csv
import io
import json
from datetime import datetime


_BIBTEX_ESCAPES = [
    ("\\", r"\textbackslash{}"),
    ("&", r"\&"),
    ("%", r"\%"),
    ("#", r"\#"),
    ("_", r"\_"),
    ("$", r"\$"),
]


def _bib_escape(s: str) -> str:
    """Escape BibTeX special characters in free-text fields."""
    if not isinstance(s, str):
        s = str(s)
    for old, new in _BIBTEX_ESCAPES:
        s = s.replace(old, new)
    return s


def _csv_escape_cell(v) -> str:
    """Prefix cells that look like spreadsheet formulas to avoid CSV injection."""
    s = str(v) if v is not None else ""
    if s and s[0] in ("=", "+", "-", "@"):
        return "'" + s
    return s


def export_papers(papers: list[dict], format: str) -> tuple[str, str]:
    """
    Export a list of paper dicts in the requested format.

    Returns ``(content, mime_type)``.
    """
    if format == "bibtex":
        return _to_bibtex(papers), "text/plain; charset=utf-8"
    elif format == "csv":
        return _to_csv(papers), "text/csv; charset=utf-8"
    elif format == "json":
        return _to_json(papers), "application/json; charset=utf-8"
    else:
        raise ValueError(f"Unsupported export format: {format}")


def _to_bibtex(papers: list[dict]) -> str:
    """Generate BibTeX entries."""
    entries = []
    for p in papers:
        arxiv_id = p.get("arxiv_id", "unknown")
        # Generate a citation key
        first_author = "unknown"
        if p.get("authors"):
            authors_list = p["authors"]
            if isinstance(authors_list, str):
                try:
                    authors_list = json.loads(authors_list)
                except json.JSONDecodeError:
                    authors_list = []
            if authors_list:
                first = authors_list[0]
                if isinstance(first, dict):
                    name = first.get("name", "unknown")
                else:
                    name = str(first)
                first_author = name.split()[-1]

        year = p.get("year") or datetime.now().year
        key = f"{first_author}{year}_{arxiv_id.replace('/', '_')}"

        entry = f"""@article{{{key},
  title = {{{{{_bib_escape(p.get('title', ''))}}}}},
  author = {{{{{_format_authors_bibtex(p.get('authors', []))}}}}},
  year = {{{{{year}}}}},
  eprint = {{{{{arxiv_id}}}}},
  archivePrefix = {{arXiv}},
  primaryClass = {{{{{p.get('primary_category', '')}}}}},
  doi = {{{{{p.get('doi', '')}}}}},
}}"""
        entries.append(entry)

    return "\n\n".join(entries)


def _format_authors_bibtex(authors) -> str:
    """Format author list for BibTeX."""
    if isinstance(authors, str):
        try:
            authors = json.loads(authors)
        except json.JSONDecodeError:
            return _bib_escape(authors)
    if not authors:
        return ""
    names = [a.get("name", a) if isinstance(a, dict) else str(a) for a in authors]
    return " and ".join(_bib_escape(name) for name in names)


def _to_csv(papers: list[dict]) -> str:
    """Generate CSV."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["title", "authors", "year", "category", "arxiv_id", "url", "quality_score"]
    )

    for p in papers:
        authors = p.get("authors", [])
        if isinstance(authors, str):
            try:
                authors = json.loads(authors)
            except json.JSONDecodeError:
                pass
        author_str = "; ".join(
            a.get("name", a) if isinstance(a, dict) else str(a)
            for a in (authors if isinstance(authors, list) else [])
        )

        writer.writerow(
            [
                _csv_escape_cell(p.get("title", "")),
                _csv_escape_cell(author_str),
                _csv_escape_cell(p.get("year", "")),
                _csv_escape_cell(p.get("primary_category", "")),
                _csv_escape_cell(p.get("arxiv_id", "")),
                _csv_escape_cell(p.get("pdf_url", "")),
                _csv_escape_cell(p.get("quality_score", "")),
            ]
        )

    return output.getvalue()


def _to_json(papers: list[dict]) -> str:
    """Generate formatted JSON."""
    # Remove raw_json and raw for cleaner export
    cleaned = []
    for p in papers:
        c = dict(p)
        c.pop("raw_json", None)
        c.pop("raw", None)
        cleaned.append(c)
    return json.dumps(cleaned, ensure_ascii=False, indent=2)
