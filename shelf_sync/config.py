"""Configuration loading for shelf-sync.

Settings are stored in ~/.shelf-sync/config.toml (INI-like format parsed
manually to avoid a TOML dependency).  Values can also be passed via
environment variables prefixed with ``SHELF_SYNC_``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Allowed extensions — must match server's ALLOWED_EXTENSIONS in
# local-openshelf/app/files/services/storage.py
ALLOWED_EXTENSIONS: frozenset[str] = frozenset({
    ".pdf",
    ".txt",
    ".docx",
    ".xlsx",
    ".pptx",
    ".md",
    ".hwp",
    ".hwpx",
    ".png",
    ".jpg",
    ".jpeg",
    ".html",
})

DEFAULT_CONFIG_DIR = Path.home() / ".shelf-sync"
DEFAULT_CONFIG_FILE = DEFAULT_CONFIG_DIR / "config.toml"
DEFAULT_DB_PATH = DEFAULT_CONFIG_DIR / "sync.db"


@dataclass
class SyncConfig:
    """Runtime configuration for a sync session."""

    server_url: str = ""
    api_token: str = ""
    db_path: Path = DEFAULT_DB_PATH
    config_dir: Path = DEFAULT_CONFIG_DIR
    allowed_extensions: frozenset[str] = field(default_factory=lambda: ALLOWED_EXTENSIONS)
    ai_processing_enabled: bool = True

    @classmethod
    def load(cls, config_path: Path | None = None) -> "SyncConfig":
        """Load config from file and environment variables.

        Environment variables take precedence over file values.
        """
        config_path = config_path or DEFAULT_CONFIG_FILE
        values: dict[str, str] = {}

        if config_path.exists():
            values = _parse_simple_toml(config_path)

        server_url = os.getenv("SHELF_SYNC_SERVER_URL", values.get("server_url", ""))
        api_token = os.getenv("SHELF_SYNC_API_TOKEN", values.get("api_token", ""))
        db_path_str = os.getenv("SHELF_SYNC_DB_PATH", values.get("db_path", ""))

        return cls(
            server_url=server_url.rstrip("/"),
            api_token=api_token,
            db_path=Path(db_path_str) if db_path_str else DEFAULT_DB_PATH,
        )

    def ensure_dirs(self) -> None:
        """Create config and DB directories if needed."""
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def write_initial(self, path: Path | None = None) -> Path:
        """Write a skeleton config file."""
        path = path or DEFAULT_CONFIG_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"server_url = \"{self.server_url}\"\n"
            f"api_token = \"{self.api_token}\"\n"
            f"db_path = \"{self.db_path}\"\n",
            encoding="utf-8",
        )
        return path


def _parse_simple_toml(path: Path) -> dict[str, str]:
    """Minimal key = value parser (no sections, no nested tables)."""
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        result[key] = value
    return result
