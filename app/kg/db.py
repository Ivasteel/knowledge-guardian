"""SQLite storage: schema, immutability triggers, connection helper."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = r"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id     TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    role        TEXT NOT NULL CHECK (role IN ('manager','employee','reviewer','coordinator','system')),
    department  TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    synthetic   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS documentation_tasks (
    task_id      TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    description  TEXT,
    kind         TEXT NOT NULL DEFAULT 'incident',   -- incident | instruction | lesson
    assigned_by  TEXT NOT NULL REFERENCES users(user_id),
    assignee     TEXT NOT NULL REFERENCES users(user_id),
    department   TEXT,
    project      TEXT,
    due_date     TEXT,
    status       TEXT NOT NULL DEFAULT 'assigned',   -- assigned | submitted | in_review | done | cancelled
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY,
    task_id       TEXT REFERENCES documentation_tasks(task_id),
    author_id     TEXT NOT NULL REFERENCES users(user_id),
    kind          TEXT NOT NULL CHECK (kind IN ('text','audio','video')),
    text          TEXT,                 -- typed text or transcript
    media_id      TEXT,
    source_case_id TEXT,                -- id of the synthetic dataset case (traceability)
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_files (
    media_id    TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,          -- audio | video
    path        TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    duration_s  REAL,
    synthetic   INTEGER NOT NULL DEFAULT 1,
    derived_json TEXT,                  -- transcript, stages, key frames, clips, slides
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS records (
    record_id      TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    kind           TEXT NOT NULL DEFAULT 'incident_card',
    department     TEXT,
    project        TEXT,
    equipment      TEXT NOT NULL DEFAULT '[]',
    technology     TEXT NOT NULL DEFAULT '[]',
    author_id      TEXT NOT NULL REFERENCES users(user_id),
    access_level   TEXT NOT NULL CHECK (access_level IN ('public','department','restricted')),
    state          TEXT NOT NULL CHECK (state IN ('draft','review','approved','revision','archived')),
    current_version INTEGER,           -- approved version shown to users (NULL until first approval)
    latest_version  INTEGER NOT NULL DEFAULT 0,
    task_id        TEXT,
    source_case_id TEXT,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS record_versions (
    record_id     TEXT NOT NULL REFERENCES records(record_id),
    version       INTEGER NOT NULL,
    content_json  TEXT NOT NULL,        -- knowledge card fields (Д.3/Д.4)
    ai_generated  INTEGER NOT NULL,     -- 1 if any field was prepared by the model
    ai_fields     TEXT NOT NULL DEFAULT '[]',
    flags_json    TEXT NOT NULL DEFAULT '{}',  -- missing info, unsupported conclusions, consistency flags
    source_submission_id TEXT REFERENCES submissions(submission_id),
    created_by    TEXT NOT NULL REFERENCES users(user_id),
    created_at    TEXT NOT NULL,
    change_note   TEXT,
    status        TEXT NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','in_review','approved','rework','superseded','rejected')),
    PRIMARY KEY (record_id, version)
);

-- Versions are immutable: only the status may change.
CREATE TRIGGER IF NOT EXISTS record_versions_immutable
BEFORE UPDATE ON record_versions
WHEN NEW.content_json IS NOT OLD.content_json OR NEW.ai_fields IS NOT OLD.ai_fields
  OR NEW.created_by IS NOT OLD.created_by OR NEW.created_at IS NOT OLD.created_at
  OR NEW.source_submission_id IS NOT OLD.source_submission_id OR NEW.version IS NOT OLD.version
  OR NEW.record_id IS NOT OLD.record_id OR NEW.ai_generated IS NOT OLD.ai_generated
BEGIN SELECT RAISE(ABORT, 'record_versions are immutable'); END;

CREATE TRIGGER IF NOT EXISTS record_versions_nodelete
BEFORE DELETE ON record_versions
BEGIN SELECT RAISE(ABORT, 'record_versions cannot be deleted'); END;

CREATE TABLE IF NOT EXISTS reviews (
    review_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id    TEXT NOT NULL,
    version      INTEGER NOT NULL,
    reviewer_id  TEXT NOT NULL REFERENCES users(user_id),
    checklist_json TEXT NOT NULL,       -- Д.6 criteria -> так | ні | доопрацювати
    decision     TEXT NOT NULL CHECK (decision IN ('approve','rework','reject')),
    comment      TEXT,
    decided_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS qr_tokens (
    token      TEXT PRIMARY KEY,
    record_id  TEXT NOT NULL UNIQUE REFERENCES records(record_id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recommendations (
    rec_id        TEXT PRIMARY KEY,
    text          TEXT NOT NULL,
    rationale     TEXT,
    basis_records TEXT NOT NULL,        -- JSON list of approved record ids
    status        TEXT NOT NULL CHECK (status IN ('proposal','accepted','rejected')),
    generated_by  TEXT NOT NULL,        -- model id or 'rule'
    decided_by    TEXT,
    decided_at    TEXT,
    justification TEXT,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS improvement_measures (
    measure_id   TEXT PRIMARY KEY,
    rec_id       TEXT NOT NULL REFERENCES recommendations(rec_id),
    text         TEXT NOT NULL,
    owner_id     TEXT REFERENCES users(user_id),
    due_date     TEXT,
    status       TEXT NOT NULL DEFAULT 'planned',  -- planned | in_progress | done
    created_by   TEXT NOT NULL REFERENCES users(user_id),
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_gaps (
    gap_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,          -- assistant_abstention | search_no_result | missing_information
    text        TEXT NOT NULL,
    record_id   TEXT,
    user_id     TEXT,
    status      TEXT NOT NULL DEFAULT 'open',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS embeddings (
    record_id  TEXT NOT NULL,
    version    INTEGER NOT NULL,
    model_id   TEXT NOT NULL,
    dim        INTEGER NOT NULL,
    vector     BLOB NOT NULL,
    PRIMARY KEY (record_id, version, model_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    actor_id   TEXT,
    role       TEXT,
    action     TEXT NOT NULL,
    object_type TEXT,
    object_id  TEXT,
    allowed    INTEGER NOT NULL DEFAULT 1,
    details    TEXT
);

CREATE TRIGGER IF NOT EXISTS audit_log_append_only_u
BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_append_only_d
BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

-- Full-text index of approved current versions only (what ordinary users may find).
CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
    record_id UNINDEXED, title, meta, body, tokenize = 'unicode61 remove_diacritics 0');
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def loads(text, default=None):
    if text is None:
        return default
    return json.loads(text)
