"""
Lightweight SQLite store. One table, dedup'd by URL hash, so reruns never
re-score or re-list the same posting.
"""

import sqlite3
import hashlib
from contextlib import contextmanager

DB_PATH = "matches.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    url_hash TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    company TEXT,
    location TEXT,
    comp_text TEXT,
    comp_type TEXT,
    posted_date TEXT,
    summary TEXT,
    score INTEGER,
    reasoning TEXT,
    found_at TEXT DEFAULT (datetime('now')),
    status TEXT DEFAULT 'new'
);
"""


@contextmanager
def get_conn(db_path: str = DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.execute(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def url_hash(url: str) -> str:
    return hashlib.sha256(url.strip().lower().encode()).hexdigest()


def already_seen(conn, url: str) -> bool:
    cur = conn.execute(
        "SELECT 1 FROM matches WHERE url_hash = ?", (url_hash(url),)
    )
    return cur.fetchone() is not None


def insert_match(conn, *, url, title, company, location, comp_text, comp_type, posted_date, summary, score, reasoning):
    conn.execute(
        """INSERT OR IGNORE INTO matches
           (url_hash, url, title, company, location, comp_text, comp_type, posted_date, summary, score, reasoning)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (url_hash(url), url, title, company, location, comp_text, comp_type, posted_date, summary, score, reasoning),
    )


def all_matches(conn, order_by: str = "score DESC, found_at DESC"):
    cur = conn.execute(f"SELECT * FROM matches ORDER BY {order_by}")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]
