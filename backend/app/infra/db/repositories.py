"""Repository classes split by table domain."""

from __future__ import annotations

import json

from .database import Database


def _unpack_paper_row(d: dict) -> dict:
    d["authors"] = json.loads(d.pop("authors_json", "[]"))
    d["categories"] = json.loads(d.pop("categories_json", "[]"))
    d["raw"] = json.loads(d.pop("raw_json", "{}"))
    return d


def _unpack_subscription_row(d: dict) -> dict:
    d["keywords"] = json.loads(d.pop("keywords_json", "[]"))
    d["categories"] = json.loads(d.pop("categories_json", "[]"))
    if "enabled" in d:
        d["enabled"] = bool(d["enabled"])
    return d


class PapersRepo:
    def __init__(self, db: Database):
        self.db = db

    async def save_metadata(self, paper: dict) -> None:
        """Insert/update metadata columns ONLY — never touches quality_* columns."""
        await self.db.conn.execute(
            """INSERT INTO paper_cache (
                arxiv_id, title, authors_json, abstract, year, primary_category,
                categories_json, doi, pdf_url, published, updated, comment,
                journal_ref, raw_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(arxiv_id) DO UPDATE SET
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
                raw_json = excluded.raw_json,
                updated_at = datetime('now')""",
            (
                paper.get("arxiv_id", ""), paper.get("title", ""),
                json.dumps(paper.get("authors", [])), paper.get("abstract", ""),
                paper.get("year"), paper.get("primary_category", ""),
                json.dumps(paper.get("categories", [])), paper.get("doi", ""),
                paper.get("pdf_url", ""), paper.get("published", ""),
                paper.get("updated", ""), paper.get("comment", ""),
                paper.get("journal_ref", ""), json.dumps(paper.get("raw", {})),
            ),
        )
        await self.db.conn.commit()

    async def update_quality_scores(self, scores: dict[str, dict]) -> None:
        """The ONLY way to write quality columns. scores: {arxiv_id: field dict}."""
        for aid, f in scores.items():
            await self.db.conn.execute(
                """UPDATE paper_cache SET
                    quality_score = ?, quality_reasoning = ?, quality_novelty = ?,
                    quality_rigor = ?, quality_impact = ?, quality_timestamp = ?,
                    updated_at = datetime('now')
                WHERE arxiv_id = ?""",
                (
                    f.get("quality_score"), f.get("quality_reasoning", ""),
                    f.get("quality_novelty"), f.get("quality_rigor"),
                    f.get("quality_impact"), f.get("quality_timestamp"), aid,
                ),
            )
        await self.db.conn.commit()

    async def get(self, arxiv_id: str) -> dict | None:
        cur = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE arxiv_id = ?", (arxiv_id,)
        )
        row = await cur.fetchone()
        return _unpack_paper_row(dict(row)) if row else None

    async def get_many(self, arxiv_ids: list[str]) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for i in range(0, len(arxiv_ids), 500):
            chunk = arxiv_ids[i : i + 500]
            placeholders = ",".join("?" for _ in chunk)
            cur = await self.db.conn.execute(
                f"SELECT * FROM paper_cache WHERE arxiv_id IN ({placeholders})",
                tuple(chunk),
            )
            for row in await cur.fetchall():
                d = dict(row)
                result[d["arxiv_id"]] = _unpack_paper_row(d)
        return result

    async def get_by_category(self, category: str, limit: int) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE primary_category = ? "
            "ORDER BY quality_score DESC NULLS LAST LIMIT ?",
            (category, limit),
        )
        out = []
        for row in await cur.fetchall():
            d = _unpack_paper_row(dict(row))
            d.pop("raw", None)
            out.append(d)
        return out

    async def get_random_scored(self, limit: int) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM paper_cache WHERE quality_score IS NOT NULL "
            "ORDER BY RANDOM() LIMIT ?",
            (limit,),
        )
        out = []
        for row in await cur.fetchall():
            d = _unpack_paper_row(dict(row))
            d.pop("raw", None)
            out.append(d)
        return out

    async def count(self) -> int:
        cur = await self.db.conn.execute("SELECT COUNT(*) FROM paper_cache")
        return (await cur.fetchone())[0]

    async def prune(self, max_entries: int) -> int:
        if await self.count() <= max_entries:
            return 0
        excess = await self.count() - max_entries
        cur = await self.db.conn.execute(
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
        await self.db.conn.commit()
        return cur.rowcount


class SearchRepo:
    def __init__(self, db: Database):
        self.db = db

    async def save_search(self, question: str, source: str, final_query: str,
                          total: int, iterations: int, ranked_ids: list[str]) -> int:
        cur = await self.db.conn.execute(
            """INSERT INTO search_history
                (question, source, final_query, total, iterations, ranked_ids_json)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (question, source, final_query, total, iterations, json.dumps(ranked_ids)),
        )
        await self.db.conn.commit()
        return cur.lastrowid

    async def list_history(self, limit: int = 50) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM search_history ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        out = []
        for row in await cur.fetchall():
            d = dict(row)
            d["ranked_ids"] = json.loads(d.pop("ranked_ids_json", "[]"))
            out.append(d)
        return out


class PreferencesRepo:
    def __init__(self, db: Database):
        self.db = db

    async def record(self, arxiv_id: str, event_type: str,
                     value: float = 0.0, duration_ms: int | None = None) -> int:
        cur = await self.db.conn.execute(
            """INSERT INTO preference_events
                (arxiv_id, event_type, value, duration_ms) VALUES (?, ?, ?, ?)""",
            (arxiv_id, event_type, value, duration_ms),
        )
        await self.db.conn.commit()
        return cur.lastrowid

    async def list_events(self, limit: int = 10000, arxiv_id: str | None = None,
                          event_type: str | None = None) -> list[dict]:
        clauses: list[str] = []
        params: list = []
        if arxiv_id is not None:
            clauses.append("arxiv_id = ?")
            params.append(arxiv_id)
        if event_type is not None:
            clauses.append("event_type = ?")
            params.append(event_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cur = await self.db.conn.execute(
            f"SELECT * FROM preference_events {where} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        )
        return [dict(r) for r in await cur.fetchall()]

    async def liked_ids(self, limit: int = 100) -> list[str]:
        cur = await self.db.conn.execute(
            """SELECT DISTINCT arxiv_id FROM preference_events
            WHERE event_type IN ('like', 'bookmark')
            ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        )
        return [r["arxiv_id"] for r in await cur.fetchall()]

    async def clear_all(self) -> int:
        cur = await self.db.conn.execute("SELECT COUNT(*) FROM preference_events")
        count = (await cur.fetchone())[0]
        await self.db.conn.execute("DELETE FROM preference_events")
        await self.db.conn.commit()
        return count


class ProfileRepo:
    def __init__(self, db: Database):
        self.db = db

    async def get(self) -> dict:
        cur = await self.db.conn.execute("SELECT * FROM user_profile WHERE id = 1")
        row = await cur.fetchone()
        if row is None:
            await self.db.conn.execute("INSERT OR IGNORE INTO user_profile (id) VALUES (1)")
            await self.db.conn.commit()
            cur = await self.db.conn.execute("SELECT * FROM user_profile WHERE id = 1")
            row = await cur.fetchone()
        d = dict(row)
        d["top_categories"] = json.loads(d.pop("top_categories_json", "{}"))
        d["top_keywords"] = json.loads(d.pop("top_keywords_json", "[]"))
        d["preferred_years"] = json.loads(d.pop("preferred_years_json", "[]"))
        d["topic_vector"] = json.loads(d.pop("topic_vector_json", "[]"))
        return d

    async def update(self, data: dict) -> None:
        set_parts: list[str] = []
        params: dict = {}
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
        await self.db.conn.execute(
            f"UPDATE user_profile SET {', '.join(set_parts)} WHERE id = 1", params
        )
        await self.db.conn.commit()

    async def reset(self) -> None:
        await self.db.conn.execute(
            """UPDATE user_profile SET
                top_categories_json = '{}', top_keywords_json = '[]',
                quality_threshold = 5.0, topic_vector_json = '[]',
                total_interactions = 0, updated_at = datetime('now')
            WHERE id = 1"""
        )
        await self.db.conn.commit()


class SettingsRepo:
    def __init__(self, db: Database):
        self.db = db

    async def get(self, key: str) -> str | None:
        cur = await self.db.conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = await cur.fetchone()
        return row["value"] if row else None

    async def set(self, key: str, value: str) -> None:
        await self.db.conn.execute(
            """INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')""",
            (key, value),
        )
        await self.db.conn.commit()

    async def all(self) -> dict[str, str]:
        cur = await self.db.conn.execute("SELECT key, value FROM settings")
        return {r["key"]: r["value"] for r in await cur.fetchall()}


class SubscriptionsRepo:
    def __init__(self, db: Database):
        self.db = db

    async def create(self, keywords: list[str], categories: list[str],
                     frequency: str = "daily") -> int:
        cur = await self.db.conn.execute(
            """INSERT INTO subscription_configs (keywords_json, categories_json, frequency)
            VALUES (?, ?, ?)""",
            (json.dumps(keywords), json.dumps(categories), frequency),
        )
        await self.db.conn.commit()
        return cur.lastrowid

    async def list_all(self) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM subscription_configs ORDER BY created_at DESC"
        )
        return [_unpack_subscription_row(dict(r)) for r in await cur.fetchall()]

    async def update(self, sub_id: int, data: dict) -> bool:
        set_parts: list[str] = []
        params: dict = {"sub_id": sub_id}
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
        cur = await self.db.conn.execute(
            f"UPDATE subscription_configs SET {', '.join(set_parts)} WHERE id = :sub_id",
            params,
        )
        await self.db.conn.commit()
        return cur.rowcount > 0

    async def delete(self, sub_id: int) -> bool:
        cur = await self.db.conn.execute(
            "DELETE FROM subscription_configs WHERE id = ?", (sub_id,)
        )
        await self.db.conn.commit()
        return cur.rowcount > 0

    async def active(self) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM subscription_configs WHERE enabled = 1 ORDER BY created_at DESC"
        )
        return [_unpack_subscription_row(dict(r)) for r in await cur.fetchall()]

    async def mark_run(self, sub_id: int, ts: str) -> None:
        await self.db.conn.execute(
            "UPDATE subscription_configs SET last_run = ? WHERE id = ?", (ts, sub_id)
        )
        await self.db.conn.commit()


class RecLogRepo:
    def __init__(self, db: Database):
        self.db = db

    async def save_batch(self, recs: list[dict]) -> None:
        for rec in recs:
            await self.db.conn.execute(
                "INSERT INTO recommendation_log (arxiv_id, strategy, score) VALUES (?, ?, ?)",
                (rec["arxiv_id"], rec["strategy"], rec.get("score", 0.0)),
            )
        await self.db.conn.commit()

    async def recent(self, limit: int = 20) -> list[dict]:
        cur = await self.db.conn.execute(
            "SELECT * FROM recommendation_log ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in await cur.fetchall()]


class StatsRepo:
    def __init__(self, db: Database):
        self.db = db

    async def stats(self) -> dict:
        async def count(sql: str, params: tuple = ()) -> int:
            cur = await self.db.conn.execute(sql, params)
            return (await cur.fetchone())[0]

        return {
            "total_searches": await count("SELECT COUNT(*) FROM search_history"),
            "total_likes": await count(
                "SELECT COUNT(*) FROM preference_events WHERE event_type = 'like'"
            ),
            "total_bookmarks": await count(
                "SELECT COUNT(*) FROM preference_events WHERE event_type = 'bookmark'"
            ),
            "total_cached_papers": await count("SELECT COUNT(*) FROM paper_cache"),
        }
