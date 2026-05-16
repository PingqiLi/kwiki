from pathlib import Path
from safe_write import write_page


def test_new_file_no_backup_needed(tmp_wiki):
    target = tmp_wiki / "wiki/concepts/NEW.md"
    write_page(target, "hello")
    assert target.read_text() == "hello"
    history = tmp_wiki / ".wiki-history"
    assert not history.exists() or not list(history.rglob("*.md*"))


def test_existing_file_is_backed_up(tmp_wiki):
    target = tmp_wiki / "wiki/concepts/X.md"
    target.write_text("v1")
    write_page(target, "v2")
    assert target.read_text() == "v2"
    backups = list((tmp_wiki / ".wiki-history").rglob("X.md.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "v1"


def test_atomic_write_no_partial_on_failure(tmp_wiki, monkeypatch):
    target = tmp_wiki / "wiki/concepts/Y.md"
    target.write_text("original")
    # Force os.replace to fail
    import os
    def boom(*a, **kw):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    try:
        write_page(target, "new")
    except OSError:
        pass
    # Original content preserved
    assert target.read_text() == "original"


def test_multiple_writes_keep_all_backups(tmp_wiki):
    target = tmp_wiki / "wiki/concepts/Z.md"
    target.write_text("v1")
    write_page(target, "v2")
    write_page(target, "v3")
    write_page(target, "v4")
    backups = sorted((tmp_wiki / ".wiki-history").rglob("Z.md.*"))
    assert len(backups) == 3
    contents = sorted(b.read_text() for b in backups)
    assert contents == ["v1", "v2", "v3"]


import os


def test_write_under_wiki_invalidates_caches(tmp_wiki):
    # Pre-create cache files
    (tmp_wiki / ".aliases.json").write_text('{"foo": "bar"}')
    (tmp_wiki / ".graph.json").write_text('{"nodes": {}}')
    target = tmp_wiki / "wiki/concepts/X.md"
    write_page(target, "hello")
    # Caches should be invalidated (deleted)
    assert not (tmp_wiki / ".aliases.json").exists()
    assert not (tmp_wiki / ".graph.json").exists()


def test_write_outside_wiki_keeps_caches(tmp_wiki):
    (tmp_wiki / ".aliases.json").write_text('{"foo": "bar"}')
    target = tmp_wiki / "raw/foo.md"
    write_page(target, "hello")
    # raw/ writes do NOT invalidate
    assert (tmp_wiki / ".aliases.json").exists()


def test_txid_tagged_backup(tmp_wiki, monkeypatch):
    monkeypatch.setenv("AIWIKI_TXID", "abc123")
    target = tmp_wiki / "wiki/concepts/Y.md"
    target.write_text("v1")
    write_page(target, "v2")
    backups = list((tmp_wiki / ".wiki-history").rglob("Y.md.*"))
    assert len(backups) == 1
    assert backups[0].name.endswith(".tx-abc123")


def test_rollback_restores_txid_files(tmp_wiki, monkeypatch):
    monkeypatch.setenv("AIWIKI_TXID", "tx-rollback-test")
    # Pre-existing files
    a = tmp_wiki / "wiki/concepts/A.md"
    b = tmp_wiki / "wiki/entities/B.md"
    a.write_text("orig-A")
    b.write_text("orig-B")
    # Modify within transaction
    write_page(a, "new-A")
    write_page(b, "new-B")
    assert a.read_text() == "new-A"
    assert b.read_text() == "new-B"
    # Rollback
    from safe_write import rollback_transaction
    result = rollback_transaction("tx-rollback-test")
    assert len(result) == 2
    assert a.read_text() == "orig-A"
    assert b.read_text() == "orig-B"


def test_rollback_no_match_is_safe(tmp_wiki):
    from safe_write import rollback_transaction
    result = rollback_transaction("nonexistent-txid")
    assert result == []


def test_no_txid_means_no_suffix(tmp_wiki, monkeypatch):
    monkeypatch.delenv("AIWIKI_TXID", raising=False)
    target = tmp_wiki / "wiki/concepts/Z.md"
    target.write_text("v1")
    write_page(target, "v2")
    backups = list((tmp_wiki / ".wiki-history").rglob("Z.md.*"))
    assert len(backups) == 1
    assert ".tx-" not in backups[0].name
