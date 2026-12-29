import json
import pytest

from app.domain.export import export_papers

PAPERS = [
    {
        "arxiv_id": "2301.00001",
        "title": "A & B_test",
        "authors": [{"name": "Ada Lovelace"}],
        "year": 2023,
        "primary_category": "cs.CL",
        "pdf_url": "https://example.com/1.pdf",
        "quality_score": 7.5,
        "raw": {"secret": 1},
    },
    {
        "arxiv_id": "2301.00002",
        "title": "=cmd",
        "authors": [{"name": "Bob"}],
        "year": 2022,
        "primary_category": "cs.AI",
        "pdf_url": "",
        "quality_score": None,
        "raw": {},
    },
]


def test_bibtex_escapes_and_key():
    content, mime = export_papers(PAPERS, "bibtex")
    assert "text/plain" in mime
    assert "@article{Lovelace2023_2301.00001," in content
    assert r"A \& B\_test" in content


def test_csv_injects_formula_guard():
    content, mime = export_papers(PAPERS, "csv")
    assert "text/csv" in mime
    assert "'=cmd" in content


def test_json_strips_raw():
    content, mime = export_papers(PAPERS, "json")
    assert "application/json" in mime
    parsed = json.loads(content)
    assert "raw" not in parsed[0]
    assert parsed[0]["quality_score"] == 7.5


def test_invalid_format_raises():
    with pytest.raises(ValueError):
        export_papers(PAPERS, "nope")
