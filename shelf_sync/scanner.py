"""Local folder scanner with .ragignore support and extension filtering.

Recursively walks a directory tree, skips entries matched by a .ragignore
file (gitignore-style syntax via pathspec), and only collects files whose
extension is in the server's ALLOWED_EXTENSIONS set.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pathspec

from .config import ALLOWED_EXTENSIONS
from .hasher import hash_file
from .models import FileEntry

logger = logging.getLogger(__name__)

RAGIGNORE_FILENAME = ".ragignore"

# Directories always excluded regardless of .ragignore
BUILTIN_EXCLUDES = {
    ".git",
    ".svn",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".shelf-sync",
}


def load_ragignore(root: Path) -> pathspec.PathSpec | None:
    """Load .ragignore from *root* if it exists, return a PathSpec or None."""
    ragignore_path = root / RAGIGNORE_FILENAME
    if not ragignore_path.is_file():
        return None
    patterns = ragignore_path.read_text(encoding="utf-8").splitlines()
    return pathspec.PathSpec.from_lines("gitignore", patterns)


def scan(
    root: Path,
    *,
    allowed_extensions: frozenset[str] = ALLOWED_EXTENSIONS,
    compute_hash: bool = True,
) -> list[FileEntry]:
    """Scan *root* recursively and return a list of FileEntry objects.

    Parameters
    ----------
    root : Path
        The directory to scan.
    allowed_extensions : frozenset[str]
        Only files with these extensions (including the leading dot) are
        collected.  Directories are always collected so the server can
        recreate the folder structure.
    compute_hash : bool
        If False, ``content_hash`` is set to ``""`` (useful for quick
        dry-run previews).
    """
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"Scan target is not a directory: {root}")

    spec = load_ragignore(root)
    entries: list[FileEntry] = []

    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        current = Path(dirpath)
        rel_dir = current.relative_to(root).as_posix()

        # Prune built-in excludes in-place so os.walk skips them
        dirnames[:] = [
            d
            for d in dirnames
            if d not in BUILTIN_EXCLUDES
            and not _is_ignored(spec, _join_rel(rel_dir, d) + "/")
        ]

        # Record directory entry (except root itself)
        if rel_dir and rel_dir != ".":
            try:
                stat = current.stat()
                entries.append(
                    FileEntry(
                        rel_path=rel_dir,
                        size=0,
                        mtime=stat.st_mtime,
                        ctime=stat.st_ctime,
                        content_hash="",
                        is_dir=True,
                    )
                )
            except OSError as exc:
                logger.warning("Cannot stat directory %s: %s", current, exc)

        for fname in filenames:
            file_rel = _join_rel(rel_dir, fname)    # 서버 전송 및 필터링용 경로 (상대)
            file_path = current / fname             # 로컬 디스크용 읽기 경로 (절대)

            # Skip .ragignore matches
            if _is_ignored(spec, file_rel):
                logger.debug("Ignored by .ragignore: %s", file_rel)
                continue

            # Extension filter
            ext = os.path.splitext(fname)[1].lower()
            if ext not in allowed_extensions:
                logger.debug("Skipped (extension not allowed): %s", file_rel)
                continue

            try:
                stat = file_path.stat()
                content_hash = hash_file(file_path) if compute_hash else ""
                entries.append(
                    FileEntry(
                        rel_path=file_rel,
                        size=stat.st_size,
                        mtime=stat.st_mtime,
                        ctime=stat.st_ctime,
                        content_hash=content_hash,
                    )
                )
            except OSError as exc:
                logger.warning("Cannot read file %s: %s", file_path, exc)

    logger.info(
        "Scanned %s: %d files, %d directories",
        root,
        sum(1 for e in entries if not e.is_dir),
        sum(1 for e in entries if e.is_dir),
    )
    return entries


def _join_rel(rel_dir: str, name: str) -> str:
    """Join a relative directory and a filename using forward slashes."""
    if rel_dir and rel_dir != ".":
        return f"{rel_dir}/{name}"
    return name


def _is_ignored(spec: pathspec.PathSpec | None, rel_path: str) -> bool:
    """Check whether *rel_path* matches the ragignore spec."""
    if spec is None:
        return False
    return spec.match_file(rel_path)
