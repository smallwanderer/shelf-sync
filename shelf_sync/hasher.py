"""SHA-256 content hash calculation.

Compatible with the server-side calculate_sha256() in
local-openshelf/app/files/services/utils.py.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

CHUNK_SIZE = 65_536  # 64 KB


def hash_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a file, read in 64 KB chunks."""
    sha256 = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            sha256.update(chunk)
    return sha256.hexdigest()
