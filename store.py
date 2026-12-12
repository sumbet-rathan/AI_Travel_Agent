"""Tiny SQLite helper shared by cache, metrics, governance and audit log."""
import os
import sqlite3
import threading

import config

os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, ns TEXT, value TEXT, expires REAL, hits INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS spans(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, trace_id TEXT, name TEXT, duration_ms REAL, status TEXT, attrs TEXT);
CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, trace_id TEXT, user_id TEXT, node TEXT, model TEXT, in_tokens INTEGER, out_tokens INTEGER, cost REAL, cached INTEGER);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, trace_id TEXT, user_id TEXT, event TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, user_id TEXT);
CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id);
CREATE INDEX IF NOT EXISTS idx_usage_user ON usage(user_id, ts);
CREATE INDEX IF NOT EXISTS idx_req_user ON requests(user_id, ts);
"""


def _connect():
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def execute(sql, params=()):
    with _lock:
        conn = _connect()
        try:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur.fetchall()
        finally:
            conn.close()


with _lock:
    _c = _connect()
    _c.executescript(SCHEMA)
    _c.commit()
    _c.close()
