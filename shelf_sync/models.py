"""Pydantic data models for shelf-sync."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class FileEntry(BaseModel):
    """Snapshot of a single local file."""

    rel_path: str
    size: int
    mtime: float
    ctime: float
    content_hash: str
    is_dir: bool = False


class SyncManifest(BaseModel):
    """Full scan result sent to the server for diffing."""

    root_path: str
    scanned_at: str  # ISO 8601
    entries: list[FileEntry]


class DiffAction(BaseModel):
    """Single diff item returned by the server."""

    rel_path: str
    action: Literal["upload", "update", "delete", "mkdir"]
    server_node_uid: str | None = None


class DiffResponse(BaseModel):
    """Server diff API response."""

    actions: list[DiffAction]
    sync_id: str


class SyncResult(BaseModel):
    """Result of syncing a single file."""

    rel_path: str
    action: str
    success: bool
    server_node_uid: str | None = None
    error: str | None = None
