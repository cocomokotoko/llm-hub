"""API key management.

Keys are stored hashed (SHA-256) in the api_keys table; the full key is
shown only once at creation time. Keys authenticate callers of LLM Hub
(for a future server mode / integrations).
"""

import hashlib
import secrets
import sqlite3

KEY_TABLE = """
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    key_prefix TEXT NOT NULL,        -- first 8 chars, for identification
    key_hash TEXT NOT NULL UNIQUE,   -- sha256 hex of the full key
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    revoked_at TEXT                  -- NULL while active
);
"""


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.executescript(KEY_TABLE)
    conn.commit()


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_key(conn: sqlite3.Connection, name: str) -> str:
    """Create a new key, return the full plaintext key (shown only now!)."""
    ensure_table(conn)
    raw = "llmh_" + secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO api_keys (name, key_prefix, key_hash) VALUES (?, ?, ?)",
        (name, raw[:8], _hash(raw)),
    )
    conn.commit()
    return raw


def verify_key(conn: sqlite3.Connection, key: str):
    """Return the key row (id, name) if the key is valid and not revoked."""
    ensure_table(conn)
    row = conn.execute(
        "SELECT id, name FROM api_keys "
        "WHERE key_hash = ? AND revoked_at IS NULL",
        (_hash(key),),
    ).fetchone()
    return row


def list_keys(conn: sqlite3.Connection):
    ensure_table(conn)
    return conn.execute(
        "SELECT id, name, key_prefix, created_at, revoked_at "
        "FROM api_keys ORDER BY id"
    ).fetchall()


def revoke_key(conn: sqlite3.Connection, key_prefix: str) -> int:
    """Revoke a key by its prefix. Returns number of keys revoked."""
    ensure_table(conn)
    cur = conn.execute(
        "UPDATE api_keys SET revoked_at = CURRENT_TIMESTAMP "
        "WHERE key_prefix = ? AND revoked_at IS NULL",
        (key_prefix,),
    )
    conn.commit()
    return cur.rowcount
