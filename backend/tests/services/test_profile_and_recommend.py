import pytest

from app.config import AgentConfig
from app.domain.models import PaperRecord
from app.infra.db.database import Database
from app.infra.db.repositories import (
    PapersRepo, PreferencesRepo, ProfileRepo, RecLogRepo, SubscriptionsRepo,
)
from app.services.profile_service import ProfileService
from app.services.recommend_service import RecommendService
from tests.services.fakes import FakeProvider


@pytest.fixture
async def repos(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.connect()
    yield {
        "papers": PapersRepo(db),
        "prefs": PreferencesRepo(db),
        "profile": ProfileRepo(db),
        "subs": SubscriptionsRepo(db),
        "reclog": RecLogRepo(db),
    }
    await db.close()


PAPER = {"arxiv_id": "a1", "title": "quantum error correction", "authors": [], "abstract": "",
         "year": 2024, "primary_category": "cs.CL", "categories": ["cs.CL"]}
PAPER2 = {"arxiv_id": "a2", "title": "quantum annealing benchmarks", "authors": [], "abstract": "",
          "year": 2024, "primary_category": "cs.CL", "categories": ["cs.CL"]}


async def test_profile_service_record_and_rebuild(repos):
    await repos["papers"].save_metadata(PAPER)
    svc = ProfileService(repos["prefs"], repos["profile"], repos["papers"])
    await svc.record_preference("a1", "like", 1.0)
    prof = await svc.get()
    assert prof["top_categories"] == {"cs.CL": 1.0}
    assert "quantum" in prof["top_keywords"]
    assert prof["total_interactions"] == 1
    deleted = await svc.clear()
    assert deleted == 1
    prof = await svc.get()
    assert prof["total_interactions"] == 0
    assert prof["top_categories"] == {}


async def test_cold_start_falls_back_to_recent_arxiv(repos):
    cfg = AgentConfig.load(_env={})
    provider = FakeProvider(hits=[
        PaperRecord(uid="arxiv:x1", arxiv_id="x1", title="T1", categories=["cs.CL"], primary_category="cs.CL"),
        PaperRecord(uid="arxiv:x2", arxiv_id="x2", title="T2", categories=["cs.AI"], primary_category="cs.AI"),
    ])
    svc = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                           repos["subs"], repos["reclog"], provider)
    recs = await svc.recommend(10)
    assert len(recs) == 2
    assert recs[0]["strategy"] == "cold_start"
    assert recs[0]["reason"]
    assert provider.calls[0]["lane"] == "recent"
    assert "cat:cs.AI" in provider.calls[0]["query"]
    # picked up from subscription categories when present
    await repos["subs"].create(["kw"], ["cs.RO"], "daily")
    provider2 = FakeProvider(hits=[])
    svc2 = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                            repos["subs"], repos["reclog"], provider2)
    await svc2.recommend(10)
    assert provider2.calls[0]["query"] == "cat:cs.RO"


async def test_cold_start_prefers_scored_cache(repos):
    cfg = AgentConfig.load(_env={})
    await repos["papers"].save_metadata(PAPER)
    await repos["papers"].update_quality_scores({"a1": {"quality_score": 8.0}})
    provider = FakeProvider(hits=[])
    svc = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                           repos["subs"], repos["reclog"], provider)
    recs = await svc.recommend(5)
    assert recs[0]["paper"]["arxiv_id"] == "a1"
    assert recs[0]["score"] == 8.0
    assert provider.calls == []


async def test_warm_content_recommendation_and_log(repos):
    cfg = AgentConfig.load(_env={})
    await repos["papers"].save_metadata(PAPER)
    await repos["papers"].save_metadata(PAPER2)
    svc = ProfileService(repos["prefs"], repos["profile"], repos["papers"])
    # 10+ interactions → warm path
    for _ in range(10):
        await repos["prefs"].record("a1", "like", 1.0)
    await svc.rebuild()
    provider = FakeProvider(hits=[])
    rec = RecommendService(cfg, repos["papers"], repos["profile"], repos["prefs"],
                           repos["subs"], repos["reclog"], provider)
    recs = await rec.recommend(10, save_log=True)
    assert any(r["strategy"] in ("content", "collaborative", "explore") for r in recs)
    assert all(r["paper"].get("arxiv_id") != "a1" for r in recs)
    assert len(await repos["reclog"].recent(50)) == len(recs)
