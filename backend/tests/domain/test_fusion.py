from app.domain.fusion import (
    LANE_WEIGHTS,
    RRF_K,
    deduplicate,
    fuse_candidates_rrf,
)
from app.domain.models import PaperRecord


def _paper(aid: str, title: str = "", abstract: str = "") -> PaperRecord:
    return PaperRecord(uid=f"arxiv:{aid}", arxiv_id=aid, title=title or f"title {aid}", abstract=abstract)


def test_deduplicate_by_arxiv_id_doi_and_title():
    a = _paper("1", title="Same Title")
    b = _paper("1", title="Other")
    c = _paper("2", title="Same Title")
    d = PaperRecord(uid="x", arxiv_id="3", title="T3", doi="10.1/x")
    e = PaperRecord(uid="y", arxiv_id="4", title="T4", doi="10.1/x")
    out = deduplicate({"relevance": [a, c], "recent": [b, d, e]})
    assert [p.arxiv_id for p in out] == ["1", "3"]


def test_fuse_prefers_paper_in_both_lanes():
    assert LANE_WEIGHTS["relevance"] > LANE_WEIGHTS["recent"]
    assert RRF_K == 60
    # Titles contain no query terms so lexical signals tie between the papers.
    both = _paper("1", title="alpha paper", abstract="diffusion model image generation")
    only = _paper("2", title="beta paper", abstract="diffusion model image generation")
    fused = fuse_candidates_rrf("diffusion model", {"relevance": [only, both], "recent": [both]})
    assert fused[0][0].arxiv_id == "1"
    relevance_only = fuse_candidates_rrf("diffusion model", {"relevance": [only, both]})
    assert relevance_only[0][0].arxiv_id == "2"


def test_fuse_empty_lanes():
    assert fuse_candidates_rrf("q", {}) == []
    assert fuse_candidates_rrf("q", {"relevance": []}) == []


def test_fuse_term_coverage_boosts_relevant():
    rel = _paper("1", title="quantum computing error correction", abstract="quantum error correction codes")
    irr = _paper("2", title="medieval poetry", abstract="poetry analysis")
    fused = fuse_candidates_rrf(
        "quantum error correction",
        {"relevance": [rel, irr]},
    )
    assert fused[0][0].arxiv_id == "1"
