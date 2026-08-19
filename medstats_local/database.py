from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA_VERSION = 2


MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    idea TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    hypothesis TEXT NOT NULL DEFAULT '',
    design TEXT NOT NULL DEFAULT '',
    primary_outcome TEXT NOT NULL DEFAULT '',
    secondary_outcomes TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'アイデア',
    plan_status TEXT NOT NULL DEFAULT '未確定',
    analysis_status TEXT NOT NULL DEFAULT '未実施',
    structured_design_json TEXT NOT NULL DEFAULT '{}',
    plan_draft_json TEXT NOT NULL DEFAULT '{}',
    required_variables_json TEXT NOT NULL DEFAULT '[]',
    unresolved_json TEXT NOT NULL DEFAULT '[]',
    statistician_questions_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS brainstorm_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    question_key TEXT,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_plan_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    change_type TEXT NOT NULL,
    change_summary TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    checksum_sha256 TEXT NOT NULL,
    finalized_at TEXT NOT NULL,
    UNIQUE(project_id, version)
);

CREATE TRIGGER IF NOT EXISTS prevent_plan_version_update
BEFORE UPDATE ON analysis_plan_versions
BEGIN
    SELECT RAISE(ABORT, '確定済み解析計画は変更できません');
END;

CREATE TRIGGER IF NOT EXISTS prevent_plan_version_delete
BEFORE DELETE ON analysis_plan_versions
BEGIN
    SELECT RAISE(ABORT, '確定済み解析計画は削除できません');
END;

CREATE TABLE IF NOT EXISTS sample_size_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    method TEXT NOT NULL,
    inputs_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    code TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_files (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    original_path TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    columns_json TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    registered_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS column_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    data_file_id TEXT NOT NULL REFERENCES data_files(id) ON DELETE CASCADE,
    mapping_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS validation_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    data_file_id TEXT NOT NULL REFERENCES data_files(id) ON DELETE CASCADE,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    plan_version TEXT,
    classification TEXT NOT NULL,
    method TEXT NOT NULL,
    input_file_id TEXT NOT NULL REFERENCES data_files(id),
    input_hash TEXT NOT NULL,
    variables_json TEXT NOT NULL,
    exclusions_json TEXT NOT NULL,
    missing_handling TEXT NOT NULL,
    result_json TEXT NOT NULL,
    warnings_json TEXT NOT NULL,
    error_text TEXT,
    code TEXT NOT NULL,
    runtime_json TEXT NOT NULL,
    graph_paths_json TEXT NOT NULL DEFAULT '[]',
    executed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS update_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_projects_updated ON projects(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_brainstorm_project ON brainstorm_entries(project_id, id);
CREATE INDEX IF NOT EXISTS idx_plans_project ON analysis_plan_versions(project_id, id);
CREATE INDEX IF NOT EXISTS idx_analysis_project ON analysis_runs(project_id, executed_at);
"""


MIGRATION_2 = """
ALTER TABLE analysis_runs ADD COLUMN r_code TEXT NOT NULL DEFAULT '';
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    def migrate(self) -> None:
        connection = self.connect()
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            versions = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
            if 1 not in versions:
                connection.executescript(MIGRATION_1)
                connection.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, datetime('now'))",
                    (1,),
                )
            if 2 not in versions:
                connection.executescript(MIGRATION_2)
                connection.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, datetime('now'))",
                    (2,),
                )
            connection.commit()
        finally:
            connection.close()

    def backup_to(self, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = self.connect()
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    def restore_from(self, source_path: Path) -> None:
        source = sqlite3.connect(source_path)
        target = self.connect()
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        self.migrate()
