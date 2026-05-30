"""Full sync orchestration: scan → diff → upload/delete → confirm."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from rich.console import Console

from .api_client import SyncAPIClient
from .config import SyncConfig
from .local_db import LocalDB
from .manifest import build_manifest
from .models import SyncResult
from .uploader import upload_files

logger = logging.getLogger(__name__)
console = Console()


def run_sync(root: Path, config: SyncConfig) -> None:
    """Execute a full sync cycle for *root*."""
    sync_id = uuid.uuid4().hex[:12]
    console.print(f"[bold]Sync started[/bold]  id={sync_id}  root={root}")

    db = LocalDB(config.db_path)
    try:
        log_id = db.start_sync_log(sync_id)
        with SyncAPIClient(config.server_url, config.api_token) as client:
            # 1. Build manifest
            console.print("[dim]Scanning local folder...[/dim]")
            manifest = build_manifest(root)
            file_count = sum(1 for e in manifest.entries if not e.is_dir)
            dir_count = sum(1 for e in manifest.entries if e.is_dir)
            console.print(f"  Found {file_count} files, {dir_count} directories")

            # 2. Request diff from server
            console.print("[dim]Requesting diff from server...[/dim]")
            diff = client.diff(manifest)
            if not diff.actions:
                console.print("[green]Everything is up to date.[/green]")
                db.finish_sync_log(log_id, status="completed")
                return

            _summarize_diff(diff.actions)

            # 3. Process actions
            uploads = [a for a in diff.actions if a.action in ("upload", "update")]
            mkdirs = [a for a in diff.actions if a.action == "mkdir"]
            deletes = [a for a in diff.actions if a.action == "delete"]

            results: list[SyncResult] = []
            uploaded, updated, deleted, errors = 0, 0, 0, 0

            # 3a. Create directories first
            for d in mkdirs:
                try:
                    client.mkdir(d.rel_path, sync_id)
                    results.append(SyncResult(rel_path=d.rel_path, action="mkdir", success=True))
                except Exception as exc:
                    results.append(SyncResult(rel_path=d.rel_path, action="mkdir", success=False, error=str(exc)))
                    errors += 1

            # 3b. Upload files
            if uploads:
                items = [{"rel_path": a.rel_path, "content_hash": _find_hash(manifest, a.rel_path), "action": a.action} for a in uploads]
                up_results = upload_files(client, root, items, sync_id, ai_processing_enabled=config.ai_processing_enabled)
                for r in up_results:
                    results.append(r)
                    if r.success:
                        entry = _find_entry(manifest, r.rel_path)
                        if entry:
                            db.upsert_state(r.rel_path, entry.content_hash, entry.size, entry.mtime, r.server_node_uid)
                        if r.action == "upload":
                            uploaded += 1
                        else:
                            updated += 1
                    else:
                        errors += 1

            # 3c. Delete
            if deletes:
                uids = [a.server_node_uid for a in deletes if a.server_node_uid]
                if uids:
                    try:
                        client.delete(uids, sync_id)
                        for a in deletes:
                            db.mark_deleted(a.rel_path)
                            deleted += 1
                            results.append(SyncResult(rel_path=a.rel_path, action="delete", success=True))
                    except Exception as exc:
                        errors += len(deletes)
                        for a in deletes:
                            results.append(SyncResult(rel_path=a.rel_path, action="delete", success=False, error=str(exc)))

            # 4. Confirm
            try:
                client.confirm(sync_id, results)
            except Exception as exc:
                logger.warning("Confirm failed: %s", exc)

            # 5. Summary
            db.finish_sync_log(log_id, uploaded=uploaded, updated=updated, deleted=deleted, errors=errors)
            console.print(f"\n[bold green]Sync complete[/bold green]  uploaded={uploaded} updated={updated} deleted={deleted} errors={errors}")
    finally:
        db.close()


def _summarize_diff(actions):
    from collections import Counter
    counts = Counter(a.action for a in actions)
    parts = [f"{v} {k}" for k, v in counts.items()]
    console.print(f"  Diff: {', '.join(parts)}")


def _find_hash(manifest, rel_path: str) -> str:
    for e in manifest.entries:
        if e.rel_path == rel_path:
            return e.content_hash
    return ""


def _find_entry(manifest, rel_path: str):
    for e in manifest.entries:
        if e.rel_path == rel_path:
            return e
    return None
