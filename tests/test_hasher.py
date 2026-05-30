"""Tests for shelf_sync.hasher."""

from pathlib import Path

import hashlib
import pytest

from shelf_sync.hasher import hash_file


class TestHashFile:
    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.txt"
        f.write_bytes(b"")
        expected = hashlib.sha256(b"").hexdigest()
        assert hash_file(f) == expected

    def test_small_file(self, tmp_path):
        content = b"hello world"
        f = tmp_path / "small.txt"
        f.write_bytes(content)
        expected = hashlib.sha256(content).hexdigest()
        assert hash_file(f) == expected

    def test_large_file(self, tmp_path):
        """File larger than the 64KB chunk size."""
        content = b"x" * (128 * 1024)  # 128KB
        f = tmp_path / "large.bin"
        f.write_bytes(content)
        expected = hashlib.sha256(content).hexdigest()
        assert hash_file(f) == expected

    def test_consistent_results(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("consistent hash test", encoding="utf-8")
        h1 = hash_file(f)
        h2 = hash_file(f)
        assert h1 == h2

    def test_different_content_different_hash(self, tmp_path):
        f1 = tmp_path / "a.txt"
        f2 = tmp_path / "b.txt"
        f1.write_text("content A", encoding="utf-8")
        f2.write_text("content B", encoding="utf-8")
        assert hash_file(f1) != hash_file(f2)
