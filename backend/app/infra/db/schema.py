"""Database schema and ordered migrations."""

SCHEMA_V1_SQL = """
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

MIGRATIONS: list[tuple[int, str]] = [(1, SCHEMA_V1_SQL)]
