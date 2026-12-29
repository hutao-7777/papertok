import json

import pytest

from app.config import AgentConfig
from app.domain.models import PaperRecord
from app.infra.db.database import Database
from app.infra.db.repositories import PapersRepo, SearchRepo
from app.services.scoring_service import ScoringService
from app.services.search_service import SearchService
from tests.services.fakes import FakeProvider, ScriptedLLM

INTENT = json.dumps({"keywords_en": ["diffusion model"], "categories": ["cs.CV"], "summary": "s"})
QUERY = json.dumps({"query": 'ti:"diffusion model" AND cat:cs.CV'})
BROADEN = json.dumps({"query": 'all:"diffusion model"'})
NARROW = json.dumps({"query": 'ti:"diffusion model" AND cat:cs.CV AND abs:"image generation"'})


def _rec(aid: str, title: str = "", abstract: str = "") -> PaperRecord:
    return PaperRecord(uid=f"arxiv:{aid}", arxiv_id=aid,
                       title=title or f"diffusion model {aid}",
                       abstract=abstract or "diffusion model image generation",
                       categories=["cs.CV"], primary_category="cs.CV", year=2024)


@pytest.fixture
async def repos(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield PapersRepo(db), SearchRepo(db)
    await db.close()


def _svc(cfg, llm, provider, papers, search_repo):
    scoring = ScoringService(llm, cfg, papers)
    return SearchService(cfg, llm, provider, papers, search_repo, scoring)


async def test_calibration_broadens_until_in_range(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"TARGET_MIN": "20", "TARGET_MAX": "200", "MAX_ITERATIONS": "5"})
    provider = FakeProvider(totals=[3, 50], hits=[_rec("a1"), _rec("a2")])
    llm = ScriptedLLM([INTENT, QUERY, BROADEN, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("diffusion model image generation")
    assert out["final_query"] == 'all:"diffusion model"'
    assert out["iterations"] == 2
    actions = [h["action"] for h in out["history"]]
    assert actions == ["initial", "broaden"]
    assert [h["total"] for h in out["history"]] == [3, 50]
    # lanes: relevance+recent fetched for the final query
    lane_calls = [c for c in provider.calls if c["lane"] in ("relevance", "recent")]
    assert any(c["lane"] == "recent" and c["query"] == 'all:"diffusion model"' for c in lane_calls)


async def test_calibration_narrows_when_too_many(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"TARGET_MIN": "20", "TARGET_MAX": "200"})
    provider = FakeProvider(totals=[5000, 100], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY, NARROW, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert out["iterations"] == 2
    assert out["history"][1]["action"] == "narrow"
    assert out["history"][1]["query"] != out["history"][0]["query"]
    assert [h["total"] for h in out["history"]] == [5000, 100]


async def test_llm_intent_failure_falls_back(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([RuntimeError("down"), RuntimeError("down"), "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("扩散模型")
    assert out["ranked"]
    assert out["final_query"].startswith('all:"')
    assert out["history"][0]["iteration"] == 1


async def test_invalid_generated_query_falls_back_to_safe(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    bad_query = json.dumps({"query": "nonsense:foo bar"})
    llm = ScriptedLLM([INTENT, bad_query, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert out["final_query"] == 'all:"diffusion model"'
    assert provider.calls[0]["query"] == 'all:"diffusion model"'
    assert provider.calls[0]["lane"] == "relevance"


async def test_unprefixed_generated_query_falls_back_to_safe(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    natural_language = json.dumps({"query": "find papers about diffusion models"})
    llm = ScriptedLLM([INTENT, natural_language, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert out["final_query"] == 'all:"diffusion model"'
    assert provider.calls[0]["query"] == 'all:"diffusion model"'


async def test_scoring_merges_sorts_and_caches_metadata_without_wiping(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1"), _rec("a2")])
    score_resp = ('[{"arxiv_id": "a1", "quality_score": 9}, '
                  '{"arxiv_id": "a2", "quality_score": 4}]')
    llm = ScriptedLLM([INTENT, QUERY, score_resp])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert [e["arxiv_id"] for e in out["ranked"]] == ["a1", "a2"]
    assert out["ranked"][0]["quality_score"] == 9.0
    assert out["ranked"][0]["rank"] == 1
    got = await papers.get("a1")
    assert got["quality_score"] == 9.0

    # Second run: cached scores reused (no scoring LLM call) and metadata
    # re-save must not clobber the scores.
    llm2 = ScriptedLLM([INTENT, QUERY])
    svc2 = _svc(cfg, llm2, provider, papers, search_repo)
    out2 = await svc2.run("q")
    assert out2["ranked"][0]["quality_score"] == 9.0
    got2 = await papers.get("a1")
    assert got2["quality_score"] == 9.0
    assert len(llm2.calls) == 2  # intent + query only, no scoring call


async def test_scoring_disabled_skips_llm_scores(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1", "QUALITY_SCORING_ENABLED": "false"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert "quality_score" not in out["ranked"][0]
    assert out["ranked"][0]["fusion_score"] > 0


async def test_calibration_stops_when_query_unchanged(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"TARGET_MIN": "20", "TARGET_MAX": "200", "MAX_ITERATIONS": "5"})
    provider = FakeProvider(totals=[5000], hits=[_rec("a1")])
    same = json.dumps({"query": 'ti:"diffusion model" AND cat:cs.CV'})
    llm = ScriptedLLM([INTENT, QUERY, same, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert len(out["history"]) == 1
    # 1 calibration call + relevance/recent lane calls for the final query
    assert len(provider.calls) == 3
    assert out["final_query"] == 'ti:"diffusion model" AND cat:cs.CV'


async def test_llm_failure_stops_calibration(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"TARGET_MIN": "20", "TARGET_MAX": "200", "MAX_ITERATIONS": "5"})
    provider = FakeProvider(totals=[5000], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY, RuntimeError("down"), "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert len(out["history"]) == 1
    assert out["final_query"] == 'ti:"diffusion model" AND cat:cs.CV'


async def test_best_query_kept_when_no_round_in_range(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={
        "TARGET_MIN": "20", "TARGET_MAX": "200", "MAX_ITERATIONS": "3",
    })
    provider = FakeProvider(totals=[1, 5, 10000], hits=[_rec("a1")])
    q2 = json.dumps({"query": 'all:"diffusion model"'})
    q3 = json.dumps({"query": 'all:"image generation"'})
    llm = ScriptedLLM([INTENT, QUERY, q2, q3, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert out["iterations"] == 3
    assert out["final_query"] == 'all:"diffusion model"'


async def test_stale_cache_not_merged_when_rescore_fails(repos):
    papers, search_repo = repos
    await papers.save_metadata(_rec("a1").to_dict())
    await papers.update_quality_scores({
        "a1": {
            "quality_score": 9.0, "quality_reasoning": "old", "quality_novelty": 9.0,
            "quality_rigor": 9.0, "quality_impact": 9.0,
            "quality_timestamp": "2000-01-01T00:00:00+00:00",
        }
    })
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY, RuntimeError("score down")])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert "quality_score" not in out["ranked"][0]


async def test_disabled_scoring_ignores_cached_quality(repos):
    papers, search_repo = repos
    await papers.save_metadata(_rec("a1").to_dict())
    await papers.update_quality_scores({
        "a1": {
            "quality_score": 9.0, "quality_reasoning": "fresh", "quality_novelty": 9.0,
            "quality_rigor": 9.0, "quality_impact": 9.0,
            "quality_timestamp": "2999-01-01T00:00:00+00:00",
        }
    })
    cfg = AgentConfig.load(_env={
        "MAX_ITERATIONS": "1", "QUALITY_SCORING_ENABLED": "false",
    })
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    out = await svc.run("q")
    assert "quality_score" not in out["ranked"][0]


async def test_search_history_saved(repos):
    papers, search_repo = repos
    cfg = AgentConfig.load(_env={"MAX_ITERATIONS": "1"})
    provider = FakeProvider(totals=[50], hits=[_rec("a1")])
    llm = ScriptedLLM([INTENT, QUERY, "[]"])
    svc = _svc(cfg, llm, provider, papers, search_repo)
    await svc.run("q")
    hist = await search_repo.list_history(10)
    assert hist[0]["question"] == "q"
    assert hist[0]["ranked_ids"] == ["a1"]
