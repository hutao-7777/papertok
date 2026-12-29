import pytest

from app.config import AgentConfig
from app.infra.db.database import Database
from app.infra.db.repositories import PapersRepo
from app.services.scoring_service import ScoringService
from tests.services.fakes import ScriptedLLM

SCORE_JSON = '[{"arxiv_id": "a1", "quality_score": 8, "reasoning": "r", "novelty": 7, "rigor": 8, "impact": 9}]'


def _paper(aid="a1", **kw):
    return {"arxiv_id": aid, "title": "T", "authors": [], "abstract": "A", "year": 2024,
            "primary_category": "cs.CL", **kw}


@pytest.fixture
async def papers_repo(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield PapersRepo(db)
    await db.close()


async def test_scores_and_persists(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    llm = ScriptedLLM([SCORE_JSON])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.score("q", [_paper()])
    assert out["a1"]["quality_score"] == 8.0
    assert out["a1"]["quality_reasoning"] == "r"
    got = await papers_repo.get("a1")
    assert got["quality_score"] == 8.0
    assert got["quality_novelty"] == 7.0
    assert len(llm.calls) == 1


async def test_fresh_cache_skips_llm(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    await papers_repo.update_quality_scores({
        "a1": {"quality_score": 9.0, "quality_reasoning": "cached", "quality_timestamp": "2999-01-01T00:00:00+00:00"}
    })
    paper = await papers_repo.get("a1")
    llm = ScriptedLLM([])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.score("q", [paper])
    assert out["a1"]["quality_score"] == 9.0
    assert llm.calls == []


async def test_force_rescore_ignores_cache(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    await papers_repo.update_quality_scores({
        "a1": {"quality_score": 9.0, "quality_timestamp": "2999-01-01T00:00:00+00:00"}
    })
    paper = await papers_repo.get("a1")
    llm = ScriptedLLM([SCORE_JSON])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.rescore("q", [paper])
    assert out["a1"]["quality_score"] == 8.0
    assert len(llm.calls) == 1


async def test_batch_failure_is_isolated(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper("a1"))
    await papers_repo.save_metadata(_paper("a2"))
    cfg.quality_batch_size = 1
    cfg.quality_concurrency = 1
    failed_paper = '[{"arxiv_id": "a1", "quality_score": 5}]'
    llm = ScriptedLLM([RuntimeError("boom"), failed_paper])
    svc = ScoringService(llm, cfg, papers_repo)
    out = await svc.score("q", [_paper("a1"), _paper("a2")])
    assert "a1" in out or "a2" in out  # one failed, the other succeeded
    assert len(out) == 1


async def test_cached_fields_shape_matches_service_output(papers_repo):
    cfg = AgentConfig.load(_env={})
    await papers_repo.save_metadata(_paper())
    await papers_repo.update_quality_scores({
        "a1": {"quality_score": 9.0, "quality_reasoning": "c", "quality_novelty": 8.0,
               "quality_rigor": 9.0, "quality_impact": 9.0,
               "quality_timestamp": "2999-01-01T00:00:00+00:00"}
    })
    paper = await papers_repo.get("a1")
    out = await ScoringService(ScriptedLLM([]), cfg, papers_repo).score("q", [paper])
    assert set(out["a1"]) == {"quality_score", "quality_reasoning", "quality_novelty",
                              "quality_rigor", "quality_impact", "quality_timestamp"}
