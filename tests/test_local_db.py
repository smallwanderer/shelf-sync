"""Tests for shelf_sync.local_db."""

import pytest
from pathlib import Path

from shelf_sync.local_db import LocalDB
from shelf_sync.models import FileEntry


@pytest.fixture
def db(tmp_path):
    ldb = LocalDB(tmp_path / "test_sync.db")
    yield ldb
    ldb.close()


class TestLocalDB:
    def test_upsert_and_get(self, db):
        db.upsert_state("doc.pdf", "abc123", 1024, 1000.0, "uid-1")
        state = db.get_state("doc.pdf")
        assert state is not None
        assert state["content_hash"] == "abc123"
        assert state["size"] == 1024
        assert state["server_node_uid"] == "uid-1"
        assert state["status"] == "synced"

    def test_upsert_update(self, db):
        db.upsert_state("doc.pdf", "hash1", 100, 1000.0)
        db.upsert_state("doc.pdf", "hash2", 200, 2000.0)
        state = db.get_state("doc.pdf")
        assert state["content_hash"] == "hash2"
        assert state["size"] == 200

    def test_get_nonexistent(self, db):
        assert db.get_state("nope.txt") is None

    def test_get_all_states(self, db):
        db.upsert_state("a.txt", "h1", 10, 1.0)
        db.upsert_state("b.txt", "h2", 20, 2.0)
        all_states = db.get_all_states()
        assert len(all_states) == 2

    def test_get_synced_paths(self, db):
        db.upsert_state("a.txt", "h1", 10, 1.0)
        db.upsert_state("b.txt", "h2", 20, 2.0)
        db.mark_deleted("b.txt")
        paths = db.get_synced_paths()
        assert paths == {"a.txt"}

    def test_mark_deleted(self, db):
        db.upsert_state("doc.pdf", "hash", 100, 1.0)
        db.mark_deleted("doc.pdf")
        state = db.get_state("doc.pdf")
        assert state["status"] == "deleted"

    def test_remove_state(self, db):
        db.upsert_state("doc.pdf", "hash", 100, 1.0)
        db.remove_state("doc.pdf")
        assert db.get_state("doc.pdf") is None

    def test_needs_sync_new_file(self, db):
        entry = FileEntry(rel_path="new.pdf", size=100, mtime=1.0, ctime=1.0, content_hash="h1")
        assert db.needs_sync(entry) is True

    def test_needs_sync_unchanged(self, db):
        db.upsert_state("same.pdf", "h1", 100, 1.0)
        entry = FileEntry(rel_path="same.pdf", size=100, mtime=1.0, ctime=1.0, content_hash="h1")
        assert db.needs_sync(entry) is False

    def test_needs_sync_mtime_changed_hash_same(self, db):
        db.upsert_state("same.pdf", "h1", 100, 1.0)
        entry = FileEntry(rel_path="same.pdf", size=100, mtime=2.0, ctime=1.0, content_hash="h1")
        assert db.needs_sync(entry) is False

    def test_needs_sync_hash_changed(self, db):
        db.upsert_state("mod.pdf", "h1", 100, 1.0)
        entry = FileEntry(rel_path="mod.pdf", size=150, mtime=2.0, ctime=1.0, content_hash="h2")
        assert db.needs_sync(entry) is True

    def test_sync_log(self, db):
        log_id = db.start_sync_log("sync-001")
        assert log_id is not None
        db.finish_sync_log(log_id, uploaded=5, updated=2, deleted=1, errors=0)
        last = db.get_last_sync()
        assert last["sync_id"] == "sync-001"
        assert last["files_uploaded"] == 5
        assert last["status"] == "completed"

    def test_config(self, db):
        assert db.get_config("test_key") is None
        db.set_config("test_key", "test_value")
        assert db.get_config("test_key") == "test_value"
        db.set_config("test_key", "new_value")
        assert db.get_config("test_key") == "new_value"
