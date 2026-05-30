"""Manifest generation from scanner output."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .models import FileEntry, SyncManifest
from .scanner import scan


def build_manifest(
    root: Path,
    *,
    compute_hash: bool = True,
) -> SyncManifest:
    """Scan *root* and return a SyncManifest ready to send to the server."""
    entries: list[FileEntry] = scan(root, compute_hash=compute_hash)
    return SyncManifest(
        root_path=root.resolve().as_posix(),
        scanned_at=datetime.now(timezone.utc).isoformat(),
        entries=entries,
    )
