"""httpx-based API client for the OpenShelf Sync API."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx

from .models import DiffResponse, SyncManifest, SyncResult

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 60.0
UPLOAD_TIMEOUT = 300.0  # 5 min for large files


class APIClientError(Exception):
    """Raised when the server returns a non-success response."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"HTTP {status_code}: {detail}")


class SyncAPIClient:
    """Client for the OpenShelf Sync API (``/api/sync/v1/*``)."""

    def __init__(self, server_url: str, api_token: str) -> None:
        self._base_url = server_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {api_token}",
        }
        self._client = httpx.Client(
            base_url=self._base_url,
            headers=self._headers,
            timeout=DEFAULT_TIMEOUT,
            follow_redirects=True,
        )

    # ── API methods ───────────────────────────────────────────────────

    def diff(self, manifest: SyncManifest) -> DiffResponse:
        """Send manifest to server and receive diff actions."""
        resp = self._client.post(
            "/api/sync/v1/diff/",
            json=manifest.model_dump(),
        )
        self._check_response(resp)
        return DiffResponse.model_validate(resp.json())

    def upload(
        self,
        file_path: Path,
        rel_path: str,
        sync_id: str,
        content_hash: str,
        ai_processing_enabled: bool = True,
    ) -> dict[str, Any]:
        """Upload a single file. Returns the server response dict."""
        with file_path.open("rb") as f:
            resp = self._client.post(
                "/api/sync/v1/upload/",
                data={
                    "rel_path": rel_path,
                    "sync_id": sync_id,
                    "content_hash": content_hash,
                    "ai_processing_enabled": "true" if ai_processing_enabled else "false",
                },
                files={"file": (file_path.name, f)},
                timeout=UPLOAD_TIMEOUT,
            )
        self._check_response(resp)
        return resp.json()

    def mkdir(self, rel_path: str, sync_id: str) -> dict[str, Any]:
        """Create a directory on the server."""
        resp = self._client.post(
            "/api/sync/v1/mkdir/",
            json={"rel_path": rel_path, "sync_id": sync_id},
        )
        self._check_response(resp)
        return resp.json()

    def delete(self, node_uids: list[str], sync_id: str) -> dict[str, Any]:
        """Request soft-delete for the given node UIDs."""
        resp = self._client.post(
            "/api/sync/v1/delete/",
            json={"node_uids": node_uids, "sync_id": sync_id},
        )
        self._check_response(resp)
        return resp.json()

    def confirm(
        self,
        sync_id: str,
        results: list[SyncResult],
    ) -> dict[str, Any]:
        """Confirm sync completion."""
        resp = self._client.post(
            "/api/sync/v1/confirm/",
            json={
                "sync_id": sync_id,
                "results": [r.model_dump() for r in results],
            },
        )
        self._check_response(resp)
        return resp.json()

    def ping(self) -> bool:
        """Quick connectivity check."""
        try:
            resp = self._client.get("/api/sync/v1/ping/")
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    # ── Helpers ────────────────────────────────────────────────────────

    def _check_response(self, resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text
            raise APIClientError(resp.status_code, str(detail))

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SyncAPIClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
