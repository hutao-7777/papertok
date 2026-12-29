from pathlib import Path

import pytest

from app.infra.db.database import Database, migrate_legacy_db
from app.infra.db.repositories import (
    PapersRepo,
    PreferencesRepo,
    ProfileRepo,
    RecLogRepo,
    SearchRepo,
    SettingsRepo,
    StatsRepo,
    SubscriptionsRepo,
)


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


PAPER = {
    "arxiv_id": "2301.00001",
    "title": "T1",
    "authors": [{"name": "Ada"}],
    "abstract": "A",
    "year": 2023,
    "primary_category": "cs.CL",
    "categories": ["cs.CL"],
    "doi": "",
    "pdf_url": "",
    "published": "",
    "updated": "",
    "comment": "",
    "journal_ref": "",
    "raw": {},
}


async def test_save_metadata_never_clobbers_quality(db):
    papers = PapersRepo(db)
    await papers.save_metadata(PAPER)
    await papers.update_quality_scores({
        "2301.00001": {
            "quality_score": 8.0, "quality_reasoning": "good",
            "quality_novelty": 7.0, "quality_rigor": 8.0, "quality_impact": 9.0,
            "quality_timestamp": "2026-07-20T00:00:00+00:00",
        }
    })
    # Re-saving metadata (e.g. a new search) must NOT clear quality fields.
    await papers.save_metadata({**PAPER, "title": "T1-updated"})
    got = await papers.get("2301.00001")
    assert got["title"] == "T1-updated"
    assert got["quality_score"] == 8.0
    assert got["quality_reasoning"] == "good"
    assert got["quality_timestamp"] == "2026-07-20T00:00:00+00:00"


async def test_papers_get_many_and_category_and_prune(db):
    papers = PapersRepo(db)
    await papers.save_metadata({**PAPER, "arxiv_id": "a"})
    await papers.save_metadata({**PAPER, "arxiv_id": "b", "primary_category": "cs.AI"})
    got = await papers.get_many(["a", "b", "missing"])
    assert set(got) == {"a", "b"}
    assert got["a"]["authors"] == [{"name": "Ada"}]
    assert [p["arxiv_id"] for p in await papers.get_by_category("cs.CL", 10)] == ["a"]
    assert await papers.count() == 2
    assert await papers.get_random_scored(5) == []
    await papers.update_quality_scores({"a": {"quality_score": 6.0}})
    assert len(await papers.get_random_scored(5)) == 1


async def test_search_history(db):
    repo = SearchRepo(db)
    sid = await repo.save_search("q", "arxiv", "all:q", 1, 1, ["a"])
    assert sid == 1
    hist = await repo.list_history(10)
    assert hist[0]["question"] == "q"
    assert hist[0]["ranked_ids"] == ["a"]


async def test_preferences_and_profile(db):
    prefs = PreferencesRepo(db)
    await prefs.record("a", "like", 1.0, None)
    await prefs.record("b", "view", 1.0, 5000)
    assert await prefs.liked_ids() == ["a"]
    assert len(await prefs.list_events()) == 2
    assert len(await prefs.list_events(event_type="like")) == 1
    prof = ProfileRepo(db)
    await prof.update({"top_categories": {"cs.CL": 1.0}, "top_keywords": ["x"], "quality_threshold": 7.0, "preferred_years": [2023], "total_interactions": 2})
    p = await prof.get()
    assert p["top_categories"] == {"cs.CL": 1.0}
    assert p["total_interactions"] == 2
    await prof.reset()
    p = await prof.get()
    assert p["top_categories"] == {}
    assert p["total_interactions"] == 0
    deleted = await prefs.clear_all()
    assert deleted == 2


async def test_settings_repo(db):
    repo = SettingsRepo(db)
    await repo.set("target_min", "9")
    await repo.set("target_min", "10")
    assert await repo.get("target_min") == "10"
    assert await repo.all() == {"target_min": "10"}


async def test_subscriptions_repo(db):
    repo = SubscriptionsRepo(db)
    sid = await repo.create(["kw"], ["cs.CL"], "daily")
    subs = await repo.list_all()
    assert subs[0]["keywords"] == ["kw"]
    assert subs[0]["enabled"] is True
    assert await repo.active() == subs
    assert await repo.update(sid, {"enabled": 0}) is True
    assert await repo.active() == []
    await repo.mark_run(sid, "2026-07-20T00:00:00Z")
    assert (await repo.list_all())[0]["last_run"] == "2026-07-20T00:00:00Z"
    assert await repo.delete(sid) is True
    assert await repo.delete(sid) is False


async def test_reclog_and_stats(db):
    papers = PapersRepo(db)
    await papers.save_metadata(PAPER)
    log = RecLogRepo(db)
    await log.save_batch([{"arxiv_id": "2301.00001", "strategy": "cold_start", "score": 1.0}])
    assert len(await log.recent(5)) == 1
    prefs = PreferencesRepo(db)
    await prefs.record("2301.00001", "like", 1.0, None)
    s = await StatsRepo(db).stats()
    assert s["total_cached_papers"] == 1
    assert s["total_likes"] == 1
    assert s["total_searches"] == 0


async def test_migrations_idempotent(tmp_path):
    path = str(tmp_path / "t.db")
    d = Database(path)
    await d.connect()
    cur = await d.conn.execute("SELECT version FROM schema_migrations")
    assert [r[0] for r in await cur.fetchall()] == [1]
    await d.close()
    d2 = Database(path)
    await d2.connect()
    cur = await d2.conn.execute("SELECT version FROM schema_migrations")
    assert [r[0] for r in await cur.fetchall()] == [1]
    await d2.close()


async def test_legacy_db_gets_v1_stamp_and_preserves_data(tmp_path):
    import aiosqlite

    from app.infra.db.schema import SCHEMA_V1_SQL

    path = str(tmp_path / "legacy.db")
    conn = await aiosqlite.connect(path)
    await conn.executescript(SCHEMA_V1_SQL)
    await conn.execute(
        """INSERT INTO paper_cache (arxiv_id, title, authors_json, abstract,
            year, primary_category, categories_json, raw_json, created_at)
        VALUES ('legacy-1', 'Old One', '[]', 'A', 2020, 'cs.CL', '[]', '{}',
            '2020-01-01 00:00:00'),
               ('legacy-2', 'Old Two', '[]', 'B', 2021, 'cs.AI', '[]', '{}',
            '2020-01-02 00:00:00')"""
    )
    await conn.commit()
    assert await _table_exists(conn, "schema_migrations") is False
    await conn.close()

    d = Database(path)
    await d.connect()
    cur = await d.conn.execute("SELECT version FROM schema_migrations")
    assert [r[0] for r in await cur.fetchall()] == [1]

    papers = PapersRepo(d)
    assert await papers.count() == 2
    assert (await papers.get("legacy-1"))["title"] == "Old One"
    assert (await papers.get("legacy-2"))["title"] == "Old Two"

    prof = ProfileRepo(d)
    p = await prof.get()
    assert p["id"] == 1
    await d.close()


async def _table_exists(conn, name):
    cur = await conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    )
    return (await cur.fetchone()) is not None


async def test_prune_protects_liked_and_skips_below_threshold(db):
    papers = PapersRepo(db)
    for aid, ts in (("old", "2020-01-01 00:00:00"),
                    ("mid", "2020-01-02 00:00:00"),
                    ("new", "2020-01-03 00:00:00")):
        await papers.save_metadata({**PAPER, "arxiv_id": aid})
        await db.conn.execute(
            "UPDATE paper_cache SET created_at = ? WHERE arxiv_id = ?", (ts, aid)
        )
    await db.conn.commit()
    await PreferencesRepo(db).record("old", "like", 1.0, None)
    assert await papers.count() == 3

    deleted = await papers.prune(2)
    assert deleted == 1
    assert await papers.count() == 2
    assert await papers.get("old") is not None
    assert await papers.get("mid") is None

    assert await papers.prune(10) == 0
    assert await papers.count() == 2
    assert await papers.get("old") is not None


def test_migrate_legacy_db_copies_once(tmp_path, monkeypatch):
    from app.infra.db import database as db_mod
    legacy = tmp_path / "backend" / "data" / "paperagent.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"old")
    target = tmp_path / "data" / "paperagent.db"
    monkeypatch.setattr(db_mod, "_legacy_db_path", lambda: legacy)
    migrate_legacy_db(str(target))
    assert target.read_bytes() == b"old"
    target.write_bytes(b"new")
    migrate_legacy_db(str(target))
    assert target.read_bytes() == b"new"


def test_migrate_legacy_db_copies_wal_sidecars(tmp_path, monkeypatch):
    from app.infra.db import database as db_mod
    legacy = tmp_path / "backend" / "data" / "paperagent.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"main")
    Path(str(legacy) + "-wal").write_bytes(b"wal")
    Path(str(legacy) + "-shm").write_bytes(b"shm")
    target = tmp_path / "data" / "paperagent.db"
    monkeypatch.setattr(db_mod, "_legacy_db_path", lambda: legacy)
    migrate_legacy_db(str(target))
    assert target.read_bytes() == b"main"
    assert Path(str(target) + "-wal").read_bytes() == b"wal"
    assert Path(str(target) + "-shm").read_bytes() == b"shm"
