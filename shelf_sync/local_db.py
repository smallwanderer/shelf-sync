"""SQLite-based local sync state management.

Tracks which files have been synced, their content hashes at the time of
sync, and the corresponding server Node UIDs.  This allows incremental
syncs — only files whose mtime/hash have changed since the last sync need
to be uploaded again.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

from .models import FileEntry

SCHEMA_VERSION = 1

_CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS sync_state (
    rel_path        TEXT PRIMARY KEY,
    content_hash    TEXT NOT NULL,
    size            INTEGER NOT NULL,
    mtime           REAL NOT NULL,
    server_node_uid TEXT,
    synced_at       TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'synced'
);

CREATE TABLE IF NOT EXISTS sync_config (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS sync_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sync_id    TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    files_uploaded  INTEGER DEFAULT 0,
    files_updated   INTEGER DEFAULT 0,
    files_deleted   INTEGER DEFAULT 0,
    errors          INTEGER DEFAULT 0,
    status     TEXT NOT NULL DEFAULT 'running'
);
"""


class LocalDB:
    """SQLite wrapper for local sync state."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._transaction():
            self._conn.executescript(_CREATE_TABLES)
            # Set schema version if not present
            cur = self._conn.execute(
                "SELECT value FROM sync_config WHERE key = 'schema_version'"
            )
            if cur.fetchone() is None:
                self._conn.execute(
                    "INSERT INTO sync_config (key, value) VALUES (?, ?)",
                    ("schema_version", str(SCHEMA_VERSION)),
                )

    @contextmanager
    def _transaction(self) -> Generator[None, None, None]:
        try:
            yield
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    # ── Read ──────────────────────────────────────────────────────────

    def get_state(self, rel_path: str) -> dict | None:
        """Return the sync state row for *rel_path*, or None."""
        cur = self._conn.execute(
            "SELECT * FROM sync_state WHERE rel_path = ?", (rel_path,)
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def get_all_states(self) -> list[dict]:
        """Return all sync state rows."""
        cur = self._conn.execute("SELECT * FROM sync_state ORDER BY rel_path")
        return [dict(row) for row in cur.fetchall()]

    def get_synced_paths(self) -> set[str]:
        """Return the set of all rel_paths currently tracked."""
        cur = self._conn.execute(
            "SELECT rel_path FROM sync_state WHERE status = 'synced'"
        )
        return {row["rel_path"] for row in cur.fetchall()}

    # ── Write ─────────────────────────────────────────────────────────

    def upsert_state(
        self,
        rel_path: str,
        content_hash: str,
        size: int,
        mtime: float,
        server_node_uid: str | None = None,
        status: str = "synced",
    ) -> None:
        """Insert or update a sync state entry."""
        now = datetime.now(timezone.utc).isoformat()
        with self._transaction():
            self._conn.execute(
                """
                INSERT INTO sync_state (rel_path, content_hash, size, mtime,
                                        server_node_uid, synced_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    content_hash    = excluded.content_hash,
                    size            = excluded.size,
                    mtime           = excluded.mtime,
                    server_node_uid = COALESCE(excluded.server_node_uid, server_node_uid),
                    synced_at       = excluded.synced_at,
                    status          = excluded.status
                """,
                (rel_path, content_hash, size, mtime, server_node_uid, now, status),
            )

    def mark_deleted(self, rel_path: str) -> None:
        """Mark a path as deleted (soft-delete on server)."""
        now = datetime.now(timezone.utc).isoformat()
        with self._transaction():
            self._conn.execute(
                "UPDATE sync_state SET status = 'deleted', synced_at = ? WHERE rel_path = ?",
                (now, rel_path),
            )

    def remove_state(self, rel_path: str) -> None:
        """Remove a path from the sync state entirely."""
        with self._transaction():
            self._conn.execute(
                "DELETE FROM sync_state WHERE rel_path = ?", (rel_path,)
            )

    # ── Change detection ──────────────────────────────────────────────

    def needs_sync(self, entry: FileEntry) -> bool:
        """Check if a file entry has changed since the last sync.

        Uses mtime as a cheap first check — only if mtime differs do we
        compare the content hash.
        """
        state = self.get_state(entry.rel_path)
        if state is None:
            return True  # New file
        if state["status"] == "deleted":
            return True  # Was deleted, re-appeared
        if entry.mtime != state["mtime"]:
            return entry.content_hash != state["content_hash"]
        return False

    # ── Sync log ──────────────────────────────────────────────────────

    def start_sync_log(self, sync_id: str) -> int:
        """Create a sync log entry and return its ID."""
        now = datetime.now(timezone.utc).isoformat()
        with self._transaction():
            cur = self._conn.execute(
                "INSERT INTO sync_log (sync_id, started_at) VALUES (?, ?)",
                (sync_id, now),
            )
            return cur.lastrowid  # type: ignore[return-value]

    def finish_sync_log(
        self,
        log_id: int,
        *,
        uploaded: int = 0,
        updated: int = 0,
        deleted: int = 0,
        errors: int = 0,
        status: str = "completed",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._transaction():
            self._conn.execute(
                """
                UPDATE sync_log SET
                    finished_at = ?,
                    files_uploaded = ?,
                    files_updated = ?,
                    files_deleted = ?,
                    errors = ?,
                    status = ?
                WHERE id = ?
                """,
                (now, uploaded, updated, deleted, errors, status, log_id),
            )

    def get_last_sync(self) -> dict | None:
        """Return the most recent sync log entry."""
        cur = self._conn.execute(
            "SELECT * FROM sync_log ORDER BY id DESC LIMIT 1"
        )
        row = cur.fetchone()
        return dict(row) if row else None

    # ── Config ────────────────────────────────────────────────────────

    def get_config(self, key: str) -> str | None:
        cur = self._conn.execute(
            "SELECT value FROM sync_config WHERE key = ?", (key,)
        )
        row = cur.fetchone()
        return row["value"] if row else None

    def set_config(self, key: str, value: str) -> None:
        with self._transaction():
            self._conn.execute(
                "INSERT INTO sync_config (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # ── Lifecycle ─────────────────────────────────────────────────────

    def close(self) -> None:
        self._conn.close()
