"""Async SQLite connection, migrations and legacy-data handoff."""

from __future__ import annotations

import shutil
from pathlib import Path

import aiosqlite

from .schema import MIGRATIONS


def _legacy_db_path() -> Path:
    """Old per-CWD location: ``backend/data/paperagent.db``."""
    return Path(__file__).resolve().parents[3] / "data" / "paperagent.db"


def migrate_legacy_db(db_path: str) -> None:
    """Copy a legacy DB from backend/data once if the target does not exist."""
    target = Path(db_path)
    legacy = _legacy_db_path()
    if target.resolve() == legacy.resolve():
        return
    if not target.exists() and legacy.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(legacy, target)
        for suffix in ("-wal", "-shm"):
            sidecar = legacy.with_name(legacy.name + suffix)
            if sidecar.exists():
                shutil.copy2(sidecar, target.with_name(target.name + suffix))


async def _table_exists(conn: aiosqlite.Connection, name: str) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    )
    return (await cur.fetchone()) is not None


async def run_migrations(conn: aiosqlite.Connection) -> None:
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, "
        "applied_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    cur = await conn.execute("SELECT version FROM schema_migrations")
    applied = {row[0] for row in await cur.fetchall()}
    # Legacy DB: paper_cache exists but no migration records yet → mark v1.
    if 1 not in applied and await _table_exists(conn, "paper_cache"):
        await conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (1)")
        await conn.commit()
        applied.add(1)
    for version, sql in MIGRATIONS:
        if version in applied:
            continue
        await conn.executescript(sql)
        await conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)", (version,)
        )
        await conn.commit()


class Database:
    """Async SQLite database handle."""

    def __init__(self, db_path: str = "./data/paperagent.db"):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await run_migrations(self._conn)

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call await db.connect() first.")
        return self._conn
