"""File upload helper with retry logic and progress reporting."""

from __future__ import annotations

import logging
from pathlib import Path
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from .api_client import APIClientError, SyncAPIClient
from .models import SyncResult

logger = logging.getLogger(__name__)
MAX_RETRIES = 2


def upload_files(
    client: SyncAPIClient, root: Path, files: list[dict], sync_id: str,
    *, show_progress: bool = True, ai_processing_enabled: bool = True,
) -> list[SyncResult]:
    results: list[SyncResult] = []
    if show_progress:
        with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn()) as prog:
            task = prog.add_task("Uploading...", total=len(files))
            for item in files:
                results.append(_upload_one(client, root, item, sync_id, ai_processing_enabled))
                prog.update(task, advance=1, description=f"  {item['rel_path']}")
    else:
        for item in files:
            results.append(_upload_one(client, root, item, sync_id, ai_processing_enabled))
    return results


def _upload_one(client: SyncAPIClient, root: Path, item: dict, sync_id: str, ai_processing_enabled: bool) -> SyncResult:
    rel_path = item["rel_path"]
    file_path = root / rel_path
    action = item.get("action", "upload")
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = client.upload(file_path, rel_path, sync_id, item.get("content_hash", ""), ai_processing_enabled=ai_processing_enabled)
            return SyncResult(rel_path=rel_path, action=action, success=True, server_node_uid=resp.get("node_uid"))
        except APIClientError as exc:
            logger.warning("Upload failed (%d/%d) %s: %s", attempt, MAX_RETRIES, rel_path, exc)
            if attempt == MAX_RETRIES:
                return SyncResult(rel_path=rel_path, action=action, success=False, error=str(exc))
        except Exception as exc:
            return SyncResult(rel_path=rel_path, action=action, success=False, error=str(exc))
    return SyncResult(rel_path=rel_path, action=action, success=False, error="max retries")
