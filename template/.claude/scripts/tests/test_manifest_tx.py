"""Tests for manifest transaction support."""
import json
import subprocess
from pathlib import Path


def test_begin_transaction_returns_txid(tmp_wiki):
    from manifest import begin_transaction
    result = begin_transaction("https://example.com/paper")
    assert "txid" in result
    assert len(result["txid"]) == 12
    assert result["url"] == "https://example.com/paper"


def test_commit_transaction_idempotent():
    from manifest import commit_transaction
    r = commit_transaction("abc123")
    assert r["committed"] is True
    assert r["txid"] == "abc123"


def test_rollback_via_manifest_calls_safe_write(tmp_wiki, monkeypatch):
    """manifest.rollback_transaction delegates to safe_write."""
    from manifest import rollback_transaction as mrb
    from safe_write import write_page
    target = tmp_wiki / "wiki/concepts/T.md"
    target.write_text("orig")
    monkeypatch.setenv("AIWIKI_TXID", "rb-test")
    write_page(target, "modified")
    monkeypatch.delenv("AIWIKI_TXID")
    result = mrb("rb-test")
    assert len(result["rolled_back"]) == 1
    assert target.read_text() == "orig"
