"""Async SQLite database manager for PaperAgent."""

from __future__ import annotations

import json
from pathlib import Path

import aiosqlite


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS paper_cache (
    arxiv_id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    authors_json TEXT NOT NULL DEFAULT '[]',
    abstract TEXT NOT NULL DEFAULT '',
    year INTEGER,
    primary_category TEXT NOT NULL DEFAULT '',
    categories_json TEXT NOT NULL DEFAULT '[]',
    doi TEXT DEFAULT '',
    pdf_url TEXT DEFAULT '',
    published TEXT DEFAULT '',
    updated TEXT DEFAULT '',
    comment TEXT DEFAULT '',
    journal_ref TEXT DEFAULT '',
    quality_score REAL,
    quality_reasoning TEXT DEFAULT '',
    quality_novelty REAL,
    quality_rigor REAL,
    quality_impact REAL,
    quality_timestamp TEXT,
    raw_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'arxiv',
    final_query TEXT NOT NULL DEFAULT '',
    total INTEGER NOT NULL DEFAULT 0,
    iterations INTEGER NOT NULL DEFAULT 0,
    ranked_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS preference_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arxiv_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    value REAL NOT NULL DEFAULT 0.0,
    duration_ms INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (arxiv_id) REFERENCES paper_cache(arxiv_id)
);

CREATE TABLE IF NOT EXISTS user_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    top_categories_json TEXT NOT NULL DEFAULT '{}',
    top_keywords_json TEXT NOT NULL DEFAULT '[]',
    quality_threshold REAL NOT NULL DEFAULT 5.0,
    preferred_years_json TEXT NOT NULL DEFAULT '[]',
    topic_vector_json TEXT NOT NULL DEFAULT '[]',
    total_interactions INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS subscription_configs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    categories_json TEXT NOT NULL DEFAULT '[]',
    frequency TEXT NOT NULL DEFAULT 'daily',
    last_run TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS recommendation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arxiv_id TEXT NOT NULL,
    strategy TEXT NOT NULL,
    score REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (arxiv_id) REFERENCES paper_cache(arxiv_id)
);

CREATE INDEX IF NOT EXISTS idx_paper_cache_category ON paper_cache(primary_category);
CREATE INDEX IF NOT EXISTS idx_paper_cache_year ON paper_cache(year);
CREATE INDEX IF NOT EXISTS idx_preference_events_arxiv ON preference_events(arxiv_id);
CREATE INDEX IF NOT EXISTS idx_preference_events_type ON preference_events(event_type);
CREATE INDEX IF NOT EXISTS idx_recommendation_log_arxiv ON recommendation_log(arxiv_id);
CREATE INDEX IF NOT EXISTS idx_recommendation_log_created ON recommendation_log(created_at);

INSERT OR IGNORE INTO user_profile (id) VALUES (1);
"""


def _row_to_dict(row: aiosqlite.Row) -> dict:
    """Convert an aiosqlite.Row to a plain dict."""
    return dict(row) if row else {}


class Database:
    """Async SQLite database manager for PaperAgent."""

    def __init__(self, db_path: str = "./data/paperagent.db"):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self):
        """Open connection and ensure schema exists."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await self._conn.executescript(SCHEMA_SQL)
        await self._conn.commit()

    async def close(self):
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call await db.connect() first.")
        return self._conn

    # ── Paper Cache ────────────────────────────────────────────────────────

    async def cache_paper(self, paper: dict) -> None:
        """Insert a paper into cache, updating all fields except ``created_at``
        on conflict (the first-seen timestamp is preserved)."""
        await self.conn.execute(
            """INSERT INTO paper_cache (
                arxiv_id, title, authors_json, abstract, year,
                primary_category, categories_json, doi, pdf_url,
                published, updated, comment, journal_ref,
                quality_score, quality_reasoning, quality_novelty,
                quality_rigor, quality_impact, quality_timestamp,
                raw_json, updated_at
            ) VALUES (
                :arxiv_id, :title, :authors_json, :abstract, :year,
                :primary_category, :categories_json, :doi, :pdf_url,
                :published, :updated, :comment, :journal_ref,
                :quality_score, :quality_reasoning, :quality_novelty,
                :quality_rigor, :quality_impact, :quality_timestamp,
                :raw_json, datetime('now')
            ) ON CONFLICT(arxiv_id) DO UPDATE SET
                title = excluded.title,
                authors_json = excluded.authors_json,
                abstract = excluded.abstract,
                year = excluded.year,
                primary_category = excluded.primary_category,
                categories_json = excluded.categories_json,
                doi = excluded.doi,
                pdf_url = excluded.pdf_url,
                published = excluded.published,
                updated = excluded.updated,
                comment = excluded.comment,
                journal_ref = excluded.journal_ref,
                quality_score = excluded.quality_score,
                quality_reasoning = excluded.quality_reasoning,
                quality_novelty = excluded.quality_novelty,
                quality_rigor = excluded.quality_rigor,
                quality_impact = excluded.quality_impact,
                quality_timestamp = excluded.quality_timestamp,
                raw_json = excluded.raw_json,
                updated_at = datetime('now')""",
            {
                "arxiv_id": paper.get("arxiv_id", ""),
                "title": paper.get("title", ""),
                "authors_json": json.dumps(paper.get("authors", [])),
                "abstract": paper.get("abstract", ""),
                "year": paper.get("year"),
                "primary_category": paper.get("primary_category", ""),
                "categories_json": json.dumps(paper.get("categories", [])),
                "doi": paper.get("doi", ""),
                "pdf_url": paper.get("pdf_url", ""),
                "published": paper.get("published", ""),
                "updated": paper.get("updated", ""),
                "comment": paper.get("comment", ""),
                "journal_ref": paper.get("journal_ref", ""),
                "quality_score": paper.get("quality_score"),
                "quality_reasoning": paper.get("quality_reasoning", ""),
                "quality_novelty": paper.get("quality_novelty"),
                "quality_rigor": paper.get("quality_rigor"),
                "quality_impact": paper.get("quality_impact"),
                "quality_timestamp": paper.get("quality_timestamp"),
                "raw_json": json.dumps(paper.get("raw", {})),
            },
        )
        await self.conn.commit()

    async def get_cached_paper(self, arxiv_id: str) -> dict | None:
        """Get a cached paper by arxiv_id."""
        cursor = await self.conn.execute(
            "SELECT * FROM paper_cache WHERE arxiv_id = ?", (arxiv_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return _unpack_paper_row(dict(row))

    async def get_cached_papers(self, arxiv_ids: list[str]) -> dict[str, dict]:
        """Batch get cached papers. Returns {arxiv_id: paper_dict}."""
        if not arxiv_ids:
            return {}
        result: dict[str, dict] = {}
        # SQLite caps the number of host parameters, so chunk the IN query.
        for i in range(0, len(arxiv_ids), 500):
            chunk = arxiv_ids[i:i + 500]
            placeholders = ",".join("?" for _ in chunk)
            cursor = await self.conn.execute(
                f"SELECT * FROM paper_cache WHERE arxiv_id IN ({placeholders})",
                tuple(chunk),
            )
            rows = await cursor.fetchall()
            for row in rows:
                d = dict(row)
                result[d["arxiv_id"]] = _unpack_paper_row(d)
        return result

    async def update_quality_scores(self, scores: dict[str, dict]) -> None:
        """Update quality score fields for cached papers.

        *scores* is ``{arxiv_id: {quality_score, quality_reasoning, ...}}``.
        """
        for arxiv_id, fields in scores.items():
            await self.conn.execute(
                """UPDATE paper_cache SET
                    quality_score = :quality_score,
                    quality_reasoning = :quality_reasoning,
                    quality_novelty = :quality_novelty,
                    quality_rigor = :quality_rigor,
                    quality_impact = :quality_impact,
                    quality_timestamp = :quality_timestamp,
                    updated_at = datetime('now')
                WHERE arxiv_id = :arxiv_id""",
                {
                    "arxiv_id": arxiv_id,
                    "quality_score": fields.get("quality_score"),
                    "quality_reasoning": fields.get("quality_reasoning", ""),
                    "quality_novelty": fields.get("quality_novelty"),
                    "quality_rigor": fields.get("quality_rigor"),
                    "quality_impact": fields.get("quality_impact"),
                    "quality_timestamp": fields.get("quality_timestamp"),
                },
            )
        await self.conn.commit()

    async def prune_cache(self, max_entries: int = 10000) -> int:
        """Delete oldest entries beyond *max_entries*. Returns count deleted."""
        cursor = await self.conn.execute("SELECT COUNT(*) FROM paper_cache")
        count = (await cursor.fetchone())[0]
        if count <= max_entries:
            return 0
        excess = count - max_entries
        # Never prune papers the user liked or bookmarked.
        await self.conn.execute(
            """DELETE FROM paper_cache WHERE arxiv_id IN (
                SELECT arxiv_id FROM paper_cache
                WHERE arxiv_id NOT IN (
                    SELECT DISTINCT arxiv_id FROM preference_events
                    WHERE event_type IN ('like', 'bookmark')
                )
                ORDER BY created_at ASC LIMIT ?
            )""",
            (excess,),
        )
        await self.conn.commit()
        return excess

    # ── Search History ─────────────────────────────────────────────────────

    async def save_search(self, question: str, source: str, final_query: str,
                          total: int, iterations: int, ranked_ids: list[str]) -> int:
        """Save a search run, return its id."""
        cursor = await self.conn.execute(
            """INSERT INTO search_history
                (question, source, final_query, total, iterations, ranked_ids_json)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (question, source, final_query, total, iterations,
             json.dumps(ranked_ids)),
        )
        await self.conn.commit()
        return cursor.lastrowid

    async def get_search_history(self, limit: int = 50) -> list[dict]:
        """Get recent searches."""
        cursor = await self.conn.execute(
            "SELECT * FROM search_history ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        results: list[dict] = []
        for row in rows:
            d = dict(row)
            d["ranked_ids"] = json.loads(d.pop("ranked_ids_json", "[]"))
            results.append(d)
        return results

    # ── Preference Events ──────────────────────────────────────────────────

    async def record_preference(self, arxiv_id: str, event_type: str,
                                value: float = 0.0, duration_ms: int | None = None) -> int:
        """Record a user preference event, return id."""
        cursor = await self.conn.execute(
            """INSERT INTO preference_events
                (arxiv_id, event_type, value, duration_ms)
            VALUES (?, ?, ?, ?)""",
            (arxiv_id, event_type, value, duration_ms),
        )
        await self.conn.commit()
        return cursor.lastrowid

    async def get_preference_events(self, arxiv_id: str | None = None,
                                     event_type: str | None = None,
                                     limit: int = 100) -> list[dict]:
        """Query preference events with optional filters."""
        clauses: list[str] = []
        params: list[str | int] = []
        if arxiv_id is not None:
            clauses.append("arxiv_id = ?")
            params.append(arxiv_id)
        if event_type is not None:
            clauses.append("event_type = ?")
            params.append(event_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cursor = await self.conn.execute(
            f"SELECT * FROM preference_events {where} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_liked_papers(self, limit: int = 100) -> list[str]:
        """Get arxiv_ids of papers the user liked or bookmarked."""
        cursor = await self.conn.execute(
            """SELECT DISTINCT arxiv_id FROM preference_events
            WHERE event_type IN ('like', 'bookmark')
            ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [r["arxiv_id"] for r in rows]

    async def clear_all_preferences(self) -> int:
        """Delete ALL preference events and reset user profile interactions.
        Returns the number of deleted events."""
        cursor = await self.conn.execute("SELECT COUNT(*) FROM preference_events")
        count = (await cursor.fetchone())[0]
        await self.conn.execute("DELETE FROM preference_events")
        await self.conn.execute(
            """UPDATE user_profile SET
                top_categories_json = '{}',
                top_keywords_json = '[]',
                quality_threshold = 5.0,
                topic_vector_json = '[]',
                total_interactions = 0,
                updated_at = datetime('now')
            WHERE id = 1"""
        )
        await self.conn.commit()
        return count

    # ── User Profile ───────────────────────────────────────────────────────

    async def get_profile(self) -> dict:
        """Get the single-row user profile (create if not exists)."""
        cursor = await self.conn.execute("SELECT * FROM user_profile WHERE id = 1")
        row = await cursor.fetchone()
        if row is None:
            await self.conn.execute("INSERT OR IGNORE INTO user_profile (id) VALUES (1)")
            await self.conn.commit()
            cursor = await self.conn.execute("SELECT * FROM user_profile WHERE id = 1")
            row = await cursor.fetchone()
        d = dict(row)
        d["top_categories"] = json.loads(d.pop("top_categories_json", "{}"))
        d["top_keywords"] = json.loads(d.pop("top_keywords_json", "[]"))
        d["preferred_years"] = json.loads(d.pop("preferred_years_json", "[]"))
        d["topic_vector"] = json.loads(d.pop("topic_vector_json", "[]"))
        return d

    async def update_profile(self, data: dict) -> None:
        """Update profile fields (merge)."""
        set_parts: list[str] = []
        params: dict[str, str | int | float] = {}
        for key in ("top_categories", "top_keywords", "preferred_years", "topic_vector"):
            if key in data:
                set_parts.append(f"{key}_json = :{key}")
                params[key] = json.dumps(data[key])
        for key in ("quality_threshold", "total_interactions"):
            if key in data:
                set_parts.append(f"{key} = :{key}")
                params[key] = data[key]
        if not set_parts:
            return
        set_parts.append("updated_at = datetime('now')")
        sql = f"UPDATE user_profile SET {', '.join(set_parts)} WHERE id = 1"
        await self.conn.execute(sql, params)
        await self.conn.commit()

    # ── Settings ───────────────────────────────────────────────────────────

    async def get_setting(self, key: str) -> str | None:
        cursor = await self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        return row["value"] if row else None

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            """INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = datetime('now')""",
            (key, value),
        )
        await self.conn.commit()

    async def get_all_settings(self) -> dict[str, str]:
        cursor = await self.conn.execute("SELECT key, value FROM settings")
        rows = await cursor.fetchall()
        return {r["key"]: r["value"] for r in rows}

    # ── Subscription ───────────────────────────────────────────────────────

    async def create_subscription(self, keywords: list[str], categories: list[str],
                                   frequency: str = "daily") -> int:
        cursor = await self.conn.execute(
            """INSERT INTO subscription_configs
                (keywords_json, categories_json, frequency)
            VALUES (?, ?, ?)""",
            (json.dumps(keywords), json.dumps(categories), frequency),
        )
        await self.conn.commit()
        return cursor.lastrowid

    async def get_subscriptions(self) -> list[dict]:
        cursor = await self.conn.execute(
            "SELECT * FROM subscription_configs ORDER BY created_at DESC"
        )
        rows = await cursor.fetchall()
        return [_unpack_subscription_row(dict(r)) for r in rows]

    async def update_subscription(self, sub_id: int, data: dict) -> bool:
        set_parts: list[str] = []
        params: dict[str, str | int | list[str] | None] = {"sub_id": sub_id}
        for field in ("keywords", "categories"):
            if field in data:
                set_parts.append(f"{field}_json = :{field}")
                params[field] = json.dumps(data[field])
        for field in ("frequency", "last_run", "enabled"):
            if field in data:
                set_parts.append(f"{field} = :{field}")
                params[field] = data[field]
        if not set_parts:
            return False
        sql = f"UPDATE subscription_configs SET {', '.join(set_parts)} WHERE id = :sub_id"
        cursor = await self.conn.execute(sql, params)
        await self.conn.commit()
        return cursor.rowcount > 0

    async def delete_subscription(self, sub_id: int) -> bool:
        cursor = await self.conn.execute(
            "DELETE FROM subscription_configs WHERE id = ?", (sub_id,)
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    async def get_active_subscriptions(self) -> list[dict]:
        """Get all enabled subscriptions."""
        cursor = await self.conn.execute(
            "SELECT * FROM subscription_configs WHERE enabled = 1 ORDER BY created_at DESC"
        )
        rows = await cursor.fetchall()
        return [_unpack_subscription_row(dict(r)) for r in rows]

    async def update_subscription_last_run(self, sub_id: int, last_run: str) -> None:
        await self.conn.execute(
            "UPDATE subscription_configs SET last_run = ? WHERE id = ?",
            (last_run, sub_id),
        )
        await self.conn.commit()

    # ── Recommendation Log ─────────────────────────────────────────────────

    async def save_recommendations(self, recs: list[dict]) -> None:
        """Batch save recommendations. Each rec: {arxiv_id, strategy, score}."""
        for rec in recs:
            await self.conn.execute(
                """INSERT INTO recommendation_log (arxiv_id, strategy, score)
                VALUES (?, ?, ?)""",
                (rec["arxiv_id"], rec["strategy"], rec.get("score", 0.0)),
            )
        await self.conn.commit()

    async def get_recent_recommendations(self, limit: int = 20) -> list[dict]:
        cursor = await self.conn.execute(
            """SELECT * FROM recommendation_log
            ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    # ── Stats ──────────────────────────────────────────────────────────────

    async def get_stats(self) -> dict:
        """Get user stats: total searches, likes, bookmarks, cached papers."""
        searches = await self.conn.execute("SELECT COUNT(*) FROM search_history")
        total_searches = (await searches.fetchone())[0]

        likes = await self.conn.execute(
            "SELECT COUNT(*) FROM preference_events WHERE event_type = 'like'"
        )
        total_likes = (await likes.fetchone())[0]

        bookmarks = await self.conn.execute(
            "SELECT COUNT(*) FROM preference_events WHERE event_type = 'bookmark'"
        )
        total_bookmarks = (await bookmarks.fetchone())[0]

        cached = await self.conn.execute("SELECT COUNT(*) FROM paper_cache")
        total_cached = (await cached.fetchone())[0]

        return {
            "total_searches": total_searches,
            "total_likes": total_likes,
            "total_bookmarks": total_bookmarks,
            "total_cached_papers": total_cached,
        }


# ── Row-unpacking helpers ───────────────────────────────────────────────────

def _unpack_paper_row(d: dict) -> dict:
    """Deserialize JSON columns in a paper_cache row dict."""
    d["authors"] = json.loads(d.pop("authors_json", "[]"))
    d["categories"] = json.loads(d.pop("categories_json", "[]"))
    d["raw"] = json.loads(d.pop("raw_json", "{}"))
    return d


def _unpack_subscription_row(d: dict) -> dict:
    """Deserialize JSON columns in a subscription_configs row dict."""
    d["keywords"] = json.loads(d.pop("keywords_json", "[]"))
    d["categories"] = json.loads(d.pop("categories_json", "[]"))
    if "enabled" in d:
        d["enabled"] = bool(d["enabled"])
    return d
