"""Tests for AgentConfig loading and resolution."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from unittest.mock import patch

import pytest

from app.config import AgentConfig


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

class TestDefaults:
    """Verify that every field has the documented default."""

    def test_default_provider(self):
        cfg = AgentConfig()
        assert cfg.llm_provider == "deepseek"

    def test_default_model(self):
        cfg = AgentConfig()
        assert cfg.llm_model == "deepseek-chat"

    def test_default_api_key_is_empty(self):
        cfg = AgentConfig()
        assert cfg.llm_api_key == ""

    def test_default_base_url(self):
        cfg = AgentConfig()
        assert cfg.llm_base_url == "https://api.deepseek.com/v1"

    def test_default_timeout(self):
        cfg = AgentConfig()
        assert cfg.llm_timeout_seconds == 180

    def test_default_max_retries(self):
        cfg = AgentConfig()
        assert cfg.llm_max_retries == 3

    def test_search_defaults(self):
        cfg = AgentConfig()
        assert cfg.target_min == 20
        assert cfg.target_max == 200
        assert cfg.max_iterations == 1
        assert cfg.retrieval_lane_limit == 100

    def test_quality_scoring_defaults(self):
        cfg = AgentConfig()
        assert cfg.quality_scoring_enabled is True
        assert cfg.quality_top_n == 50
        assert cfg.quality_batch_size == 25
        assert cfg.quality_concurrency == 3
        assert cfg.quality_timeout_seconds == 180

    def test_recommend_defaults(self):
        cfg = AgentConfig()
        assert cfg.recommend_cold_start_count == 10
        assert cfg.recommend_daily_count == 20

    def test_cache_defaults(self):
        cfg = AgentConfig()
        assert cfg.paper_cache_max == 10_000
        assert cfg.quality_cache_days == 90

    def test_db_defaults(self):
        cfg = AgentConfig()
        assert cfg.db_path == "./data/paperagent.db"
        assert cfg.chroma_path == "./data/chroma"


# ---------------------------------------------------------------------------
# Env-var loading
# ---------------------------------------------------------------------------

class TestEnvVarLoading:
    """Ensure environment variables override defaults (with type conversion)."""

    def test_dedicated_env_vars(self, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-123")
        monkeypatch.setenv("LLM_MODEL", "deepseek-v3")
        monkeypatch.setenv("LLM_BASE_URL", "https://custom.api/v1")
        cfg = AgentConfig.load()
        assert cfg.llm_api_key == "sk-test-123"
        assert cfg.llm_model == "deepseek-v3"
        assert cfg.llm_base_url == "https://custom.api/v1"

    def test_upper_case_field_names(self, monkeypatch):
        """LLM_PROVIDER (not in the dedicated map) should still work."""
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        cfg = AgentConfig.load()
        assert cfg.llm_provider == "openai"

    def test_int_env_vars(self, monkeypatch):
        monkeypatch.setenv("TARGET_MIN", "42")
        monkeypatch.setenv("TARGET_MAX", "500")
        monkeypatch.setenv("MAX_ITERATIONS", "10")
        cfg = AgentConfig.load()
        assert cfg.target_min == 42
        assert cfg.target_max == 500
        assert cfg.max_iterations == 10

    def test_bool_env_vars(self, monkeypatch):
        monkeypatch.setenv("QUALITY_SCORING_ENABLED", "false")
        cfg = AgentConfig.load()
        assert cfg.quality_scoring_enabled is False

    def test_bool_env_var_true_variants(self, monkeypatch):
        monkeypatch.setenv("QUALITY_SCORING_ENABLED", "1")
        cfg = AgentConfig.load()
        assert cfg.quality_scoring_enabled is True

    def test_int_env_var_invalid(self, monkeypatch):
        monkeypatch.setenv("TARGET_MIN", "not-a-number")
        with pytest.raises(ValueError):
            AgentConfig.load()

    def test_int_env_vars_full_set(self, monkeypatch):
        monkeypatch.setenv("RETRIEVAL_LANE_LIMIT", "50")
        monkeypatch.setenv("QUALITY_TOP_N", "25")
        monkeypatch.setenv("QUALITY_BATCH_SIZE", "10")
        monkeypatch.setenv("QUALITY_CONCURRENCY", "3")
        monkeypatch.setenv("QUALITY_TIMEOUT_SECONDS", "120")
        monkeypatch.setenv("RECOMMEND_COLD_START_COUNT", "5")
        monkeypatch.setenv("RECOMMEND_DAILY_COUNT", "15")
        monkeypatch.setenv("PAPER_CACHE_MAX", "5000")
        monkeypatch.setenv("QUALITY_CACHE_DAYS", "180")
        cfg = AgentConfig.load()
        assert cfg.retrieval_lane_limit == 50
        assert cfg.quality_top_n == 25
        assert cfg.quality_batch_size == 10
        assert cfg.quality_concurrency == 3
        assert cfg.quality_timeout_seconds == 120
        assert cfg.recommend_cold_start_count == 5
        assert cfg.recommend_daily_count == 15
        assert cfg.paper_cache_max == 5_000
        assert cfg.quality_cache_days == 180

    def test_path_env_vars(self, monkeypatch):
        monkeypatch.setenv("DB_PATH", "/custom/path/db.sqlite")
        monkeypatch.setenv("CHROMA_PATH", "/custom/chroma")
        cfg = AgentConfig.load()
        assert cfg.db_path == "/custom/path/db.sqlite"
        assert cfg.chroma_path == "/custom/chroma"

    def test_env_vars_dont_leak_between_tests(self):
        """Without env vars set, load should return defaults."""
        cfg = AgentConfig.load(db_path=":memory:", _env={})
        assert cfg.target_min == 20
        assert cfg.llm_api_key == ""


# ---------------------------------------------------------------------------
# SQLite settings table
# ---------------------------------------------------------------------------

class TestSQLiteSettings:
    """Ensure the SQLite settings table can override defaults (below env vars)."""

    def test_load_from_settings_table(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            db_path = tf.name

        try:
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT (datetime('now')))")
            conn.execute("INSERT INTO settings (key, value) VALUES ('llm_model', 'deepseek-v2')")
            conn.execute("INSERT INTO settings (key, value) VALUES ('target_min', '15')")
            conn.execute("INSERT INTO settings (key, value) VALUES ('quality_scoring_enabled', 'false')")
            conn.commit()
            conn.close()

            with patch.dict(os.environ, {}, clear=True):
                cfg = AgentConfig.load(db_path=db_path)

            assert cfg.llm_model == "deepseek-v2"
            assert cfg.target_min == 15
            assert cfg.quality_scoring_enabled is False
            # Fields not in the table keep defaults
            assert cfg.llm_api_key == ""
            assert cfg.llm_provider == "deepseek"
        finally:
            try:
                os.unlink(db_path)
            except (PermissionError, OSError):
                pass  # Windows may keep a lock briefly; temp file is harmless

    def test_env_vars_override_settings_table(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            db_path = tf.name

        try:
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT (datetime('now')))")
            conn.execute("INSERT INTO settings (key, value) VALUES ('target_min', '15')")
            conn.commit()
            conn.close()

            monkeypatch = pytest.MonkeyPatch()
            monkeypatch.setenv("TARGET_MIN", "99")
            cfg = AgentConfig.load(db_path=db_path)
            # Env var (99) should win over SQLite (15)
            assert cfg.target_min == 99
            monkeypatch.undo()
        finally:
            try:
                os.unlink(db_path)
            except (PermissionError, OSError):
                pass  # Windows may keep a lock briefly; temp file is harmless


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    """Configuration edge cases."""

    def test_missing_db_is_silent(self):
        """Loading with a non-existent DB path should not crash."""
        with patch.dict(os.environ, {}, clear=True):
            cfg = AgentConfig.load(db_path="/nonexistent/path.db")
            assert cfg.llm_model == "deepseek-chat"

    def test_empty_env_var_is_ignored(self, monkeypatch):
        """An empty string env var should be treated as not set."""
        monkeypatch.setenv("LLM_MODEL", "")
        cfg = AgentConfig.load(db_path="/nonexistent/path.db")
        assert cfg.llm_model == "deepseek-chat"

    def test_custom_values_in_constructor(self):
        """Direct constructor arguments should be respected."""
        cfg = AgentConfig(
            llm_provider="openai",
            llm_model="gpt-4",
            target_min=10,
        )
        assert cfg.llm_provider == "openai"
        assert cfg.llm_model == "gpt-4"
        assert cfg.target_min == 10
        # Other fields still have defaults
        assert cfg.target_max == 200
