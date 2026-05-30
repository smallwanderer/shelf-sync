"""Tests for shelf_sync.scanner."""

import os
import textwrap
from pathlib import Path

import pytest

from shelf_sync.scanner import scan, load_ragignore, BUILTIN_EXCLUDES
from shelf_sync.config import ALLOWED_EXTENSIONS


@pytest.fixture
def sample_tree(tmp_path):
    """Create a sample directory tree for testing."""
    # Allowed files
    (tmp_path / "doc.pdf").write_bytes(b"%PDF-1.4 test")
    (tmp_path / "readme.md").write_text("# Hello", encoding="utf-8")
    (tmp_path / "data.txt").write_text("some data", encoding="utf-8")

    # Subdirectory with files
    sub = tmp_path / "subdir"
    sub.mkdir()
    (sub / "report.docx").write_bytes(b"PK\x03\x04 fake docx")
    (sub / "image.png").write_bytes(b"\x89PNG fake")

    # Disallowed extension
    (tmp_path / "script.py").write_text("print('hi')", encoding="utf-8")
    (tmp_path / "archive.zip").write_bytes(b"PK fake zip")

    # Built-in exclude directory
    venv = tmp_path / ".venv"
    venv.mkdir()
    (venv / "lib.txt").write_text("should be ignored", encoding="utf-8")

    return tmp_path


@pytest.fixture
def tree_with_ragignore(sample_tree):
    """Add a .ragignore file to the sample tree."""
    ragignore = sample_tree / ".ragignore"
    ragignore.write_text(
        textwrap.dedent("""\
            # Ignore data files
            data.txt
            subdir/image.png
        """),
        encoding="utf-8",
    )
    return sample_tree


class TestScan:
    def test_basic_scan_collects_allowed_files(self, sample_tree):
        entries = scan(sample_tree, compute_hash=False)
        file_entries = [e for e in entries if not e.is_dir]
        paths = {e.rel_path for e in file_entries}

        assert "doc.pdf" in paths
        assert "readme.md" in paths
        assert "data.txt" in paths
        assert "subdir/report.docx" in paths
        assert "subdir/image.png" in paths

    def test_disallowed_extensions_excluded(self, sample_tree):
        entries = scan(sample_tree, compute_hash=False)
        paths = {e.rel_path for e in entries}

        assert "script.py" not in paths
        assert "archive.zip" not in paths

    def test_builtin_dirs_excluded(self, sample_tree):
        entries = scan(sample_tree, compute_hash=False)
        paths = {e.rel_path for e in entries}

        assert not any(".venv" in p for p in paths)

    def test_directories_collected(self, sample_tree):
        entries = scan(sample_tree, compute_hash=False)
        dir_entries = [e for e in entries if e.is_dir]
        dir_paths = {e.rel_path for e in dir_entries}

        assert "subdir" in dir_paths

    def test_ragignore_excludes(self, tree_with_ragignore):
        entries = scan(tree_with_ragignore, compute_hash=False)
        paths = {e.rel_path for e in entries}

        assert "data.txt" not in paths
        assert "subdir/image.png" not in paths
        # These should still exist
        assert "doc.pdf" in paths
        assert "readme.md" in paths
        assert "subdir/report.docx" in paths

    def test_hash_computation(self, sample_tree):
        entries = scan(sample_tree, compute_hash=True)
        file_entries = [e for e in entries if not e.is_dir]

        for entry in file_entries:
            assert entry.content_hash, f"Hash missing for {entry.rel_path}"
            assert len(entry.content_hash) == 64  # SHA-256 hex

    def test_no_hash_when_disabled(self, sample_tree):
        entries = scan(sample_tree, compute_hash=False)
        file_entries = [e for e in entries if not e.is_dir]

        for entry in file_entries:
            assert entry.content_hash == ""

    def test_empty_directory(self, tmp_path):
        entries = scan(tmp_path, compute_hash=False)
        assert entries == []


class TestLoadRagignore:
    def test_returns_none_when_missing(self, tmp_path):
        assert load_ragignore(tmp_path) is None

    def test_loads_patterns(self, tmp_path):
        (tmp_path / ".ragignore").write_text("*.log\ntemp/\n", encoding="utf-8")
        spec = load_ragignore(tmp_path)
        assert spec is not None
        assert spec.match_file("error.log")
        assert spec.match_file("temp/")
        assert not spec.match_file("readme.md")
