"""Database module - nieuwste versie - Windows .exe met auto-update.

Combined store in one SQLite file:
- models      : installed GGUF models
- kv          : key/value memory
- notes       : free-text memory
- vectors     : embeddings (stored as JSON floats, cosine similarity in Python)
- api_keys    : hashed API keys

The LLM gets full read/write access through the tools in agent.py.
"""

import json
import math
import sqlite3
from pathlib import Path

DB_PATH = Path.home() / ".llm_hub" / "memory.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS models (
    name TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    size_bytes INTEGER
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS vectors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    embedding TEXT NOT NULL,          -- JSON list of floats
    ref_id INTEGER                    -- optional link to notes.id / kv.key row
);
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    key_prefix TEXT NOT NULL,        -- first 8 chars, for identification
    key_hash TEXT NOT NULL UNIQUE,   -- sha256 hex of the full key
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    revoked_at TEXT                  -- NULL while active
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # timeout: wacht even i.p.v. direct "database is locked" als een andere
    # thread (chat, studie, dbgraph) tegelijk schrijft.
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        # WAL: lezers blokkeren schrijvers niet (en andersom).
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.DatabaseError:
        pass  # bv. netwerkschijf zonder WAL-support; dan gewoon doorgaan
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


# --- model registry -------------------------------------------------------

def register_model(conn, name: str, file_path: str, size_bytes: int) -> None:
    conn.execute(
        "INSERT INTO models (name, file_path, size_bytes) VALUES (?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET file_path=excluded.file_path, "
        "size_bytes=excluded.size_bytes",
        (name, file_path, size_bytes),
    )
    conn.commit()


def list_models(conn):
    return conn.execute("SELECT name, file_path, size_bytes FROM models").fetchall()


def get_model_path(conn, name: str):
    row = conn.execute(
        "SELECT file_path FROM models WHERE name = ?", (name,)
    ).fetchone()
    return row["file_path"] if row else None


# --- cosine similarity (vectors stored as JSON) ---------------------------

def _cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def search_vectors(conn, query_embedding, top_k: int = 5):
    """Naive but dependency-free vector search over all stored embeddings."""
    rows = conn.execute("SELECT id, source, ref_id, embedding FROM vectors").fetchall()
    scored = []
    for r in rows:
        vec = json.loads(r["embedding"])
        scored.append((r["id"], r["source"], r["ref_id"], _cosine(query_embedding, vec)))
    scored.sort(key=lambda t: t[3], reverse=True)
    return scored[:top_k]
