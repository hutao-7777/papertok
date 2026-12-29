"""AgentConfig — configuration management with multi-source loading.

Priority: environment variables > SQLite settings table > built-in defaults.
"""

import os
import sqlite3
from dataclasses import MISSING, dataclass, fields
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

# Load .env (if present) into the process environment before anything reads
# os.environ. Existing environment variables always take precedence.
load_dotenv()


def _base_dir() -> Path:
    """Project base directory used to resolve relative data paths.

    In the repo checkout (``docker-compose.yml`` sits next to ``backend/``) the
    repo root wins; inside the Docker image (``/app``) the backend directory is
    used instead.
    """
    backend_dir = Path(__file__).resolve().parents[1]
    repo_root = backend_dir.parent
    if (repo_root / "docker-compose.yml").exists():
        return repo_root
    return backend_dir


def _default_db_path() -> str:
    return str(_base_dir() / "data" / "paperagent.db")


_ENV_VAR_MAP: dict[str, str] = {
    "DEEPSEEK_API_KEY": "llm_api_key",
    "LLM_MODEL": "llm_model",
    "LLM_BASE_URL": "llm_base_url",
    "LLM_TIMEOUT_SECONDS": "llm_timeout_seconds",
    "LLM_MAX_RETRIES": "llm_max_retries",
    "TARGET_MIN": "target_min",
    "TARGET_MAX": "target_max",
    "MAX_ITERATIONS": "max_iterations",
    "RETRIEVAL_LANE_LIMIT": "retrieval_lane_limit",
    "QUALITY_SCORING_ENABLED": "quality_scoring_enabled",
    "QUALITY_TOP_N": "quality_top_n",
    "QUALITY_BATCH_SIZE": "quality_batch_size",
    "QUALITY_CONCURRENCY": "quality_concurrency",
    "QUALITY_TIMEOUT_SECONDS": "quality_timeout_seconds",
    "RECOMMEND_COLD_START_COUNT": "recommend_cold_start_count",
    "RECOMMEND_DAILY_COUNT": "recommend_daily_count",
    "PAPER_CACHE_MAX": "paper_cache_max",
    "QUALITY_CACHE_DAYS": "quality_cache_days",
    "DB_PATH": "db_path",
}


@dataclass
class AgentConfig:
    """Runtime configuration for the PaperAgent backend."""

    # ── LLM ──────────────────────────────────────────────────────────────
    llm_provider: str = "deepseek"
    llm_model: str = "deepseek-v4-flash"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_timeout_seconds: int = 180
    llm_max_retries: int = 3

    # ── Search ───────────────────────────────────────────────────────────
    target_min: int = 20
    target_max: int = 200
    max_iterations: int = 5
    retrieval_lane_limit: int = 100

    # ── Quality Scoring ──────────────────────────────────────────────────
    quality_scoring_enabled: bool = True
    quality_top_n: int = 50
    quality_batch_size: int = 25
    quality_concurrency: int = 3
    quality_timeout_seconds: int = 180

    # ── Recommendation ───────────────────────────────────────────────────
    recommend_cold_start_count: int = 10
    recommend_daily_count: int = 20

    # ── Cache ────────────────────────────────────────────────────────────
    paper_cache_max: int = 10_000
    quality_cache_days: int = 90

    # ── DB ───────────────────────────────────────────────────────────────
    db_path: str = ""  # resolved in load(); empty → default data dir

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @classmethod
    def _field_types(cls) -> dict[str, type]:
        return {f.name: f.type for f in fields(cls)}

    @classmethod
    def _convert_value(cls, key: str, raw: str) -> Any:
        typ = cls._field_types().get(key, str)
        if typ is bool:
            return raw.lower() in ("true", "1", "yes")
        if typ is int:
            return int(raw)
        return raw

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, db_path: Optional[str] = None, *, _env: Optional[dict] = None) -> "AgentConfig":
        """Load configuration from environment → SQLite → defaults."""
        kwargs: dict[str, Any] = {
            f.name: f.default for f in fields(cls) if f.default is not MISSING
        }

        # 1. SQLite settings overlay (if reachable)
        sqlite_path = db_path or _default_db_path()
        try:
            with sqlite3.connect(sqlite_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT key, value FROM settings").fetchall()
            for row in rows:
                key = row["key"]
                if key in kwargs:
                    kwargs[key] = cls._convert_value(key, row["value"])
        except (sqlite3.Error, OSError):
            pass

        # 2. Environment overlay (highest priority)
        env_source = _env if _env is not None else os.environ
        field_to_env: dict[str, list[str]] = {}
        for env_name, field_name in _ENV_VAR_MAP.items():
            field_to_env.setdefault(field_name, []).append(env_name)
        for field_name in kwargs:
            env_upper = field_name.upper()
            if env_upper not in _ENV_VAR_MAP:
                field_to_env.setdefault(field_name, []).append(env_upper)
        for field_name, env_names in field_to_env.items():
            for env_name in env_names:
                raw = env_source.get(env_name)
                if raw is not None and raw != "":
                    kwargs[field_name] = cls._convert_value(field_name, raw)
                    break

        # 3. Resolve db_path (explicit arg wins; relative paths → base dir)
        if db_path:
            kwargs["db_path"] = db_path
        raw_path = str(kwargs.get("db_path") or "")
        if not raw_path:
            kwargs["db_path"] = _default_db_path()
        elif not Path(raw_path).is_absolute():
            kwargs["db_path"] = str((_base_dir() / raw_path).resolve())

        return cls(**kwargs)
