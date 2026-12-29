"""Tests for AgentConfig loading."""

import sqlite3
from pathlib import Path

import pytest

from app.config import AgentConfig, _base_dir, _default_db_path


def test_defaults():
    cfg = AgentConfig.load(_env={})
    assert cfg.max_iterations == 5
    assert cfg.target_min == 20
    assert cfg.target_max == 200
    assert cfg.llm_model


def test_env_overrides_defaults():
    cfg = AgentConfig.load(_env={"TARGET_MIN": "5", "MAX_ITERATIONS": "3", "LLM_MODEL": "m1"})
    assert cfg.target_min == 5
    assert cfg.max_iterations == 3
    assert cfg.llm_model == "m1"


def test_bool_conversion():
    cfg = AgentConfig.load(_env={"QUALITY_SCORING_ENABLED": "false"})
    assert cfg.quality_scoring_enabled is False


@pytest.mark.real_default_db_path
def test_default_db_path_is_absolute(monkeypatch):
    def _blocked(*args, **kwargs):
        raise sqlite3.OperationalError("isolated test: database access blocked")

    monkeypatch.setattr(sqlite3, "connect", _blocked)
    cfg = AgentConfig.load(_env={})
    assert Path(cfg.db_path).is_absolute()
    assert cfg.db_path.endswith("data/paperagent.db") or cfg.db_path.endswith("data\\paperagent.db")
    assert str(_base_dir() / "data" / "paperagent.db") == _default_db_path()


def test_relative_db_path_resolved_against_base_dir():
    cfg = AgentConfig.load(_env={"DB_PATH": "./data/x.db"})
    assert Path(cfg.db_path).is_absolute()
    assert cfg.db_path.endswith("x.db")


def test_sqlite_settings_overlay(tmp_path):
    db = tmp_path / "t.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('target_min', '7')")
        conn.execute("INSERT INTO settings VALUES ('max_iterations', '2')")
    cfg = AgentConfig.load(db_path=str(db), _env={})
    assert cfg.target_min == 7
    assert cfg.max_iterations == 2


def test_env_beats_sqlite(tmp_path):
    db = tmp_path / "t.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('target_min', '7')")
    cfg = AgentConfig.load(db_path=str(db), _env={"TARGET_MIN": "9"})
    assert cfg.target_min == 9
