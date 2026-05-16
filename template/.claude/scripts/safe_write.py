"""Atomic write with automatic snapshot of pre-existing content.

All writes to wiki/ MUST go through write_page() so that mistakes can be
rolled back from .wiki-history/.

Side effects on success:
  - When the target is under wiki/, .aliases.json and .graph.json are deleted
    so that subsequent reads rebuild from current state.
  - If env AIWIKI_TXID is set, backups include the txid so a transaction
    rollback can find them.
"""
from __future__ import annotations
import os
import shutil
from datetime import datetime
from pathlib import Path

HISTORY_DIR = Path(".wiki-history")
CACHE_FILES = (Path(".aliases.json"), Path(".graph.json"))


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def _txid_suffix() -> str:
    txid = os.environ.get("AIWIKI_TXID", "").strip()
    return f".tx-{txid}" if txid else ""


def _is_under_wiki(path: Path) -> bool:
    """True if path is inside wiki/ relative to cwd."""
    try:
        path.resolve().relative_to((Path.cwd() / "wiki").resolve())
        return True
    except ValueError:
        return False


def _invalidate_caches() -> None:
    for c in CACHE_FILES:
        if c.exists():
            try:
                c.unlink()
            except OSError:
                pass


def _snapshot(path: Path) -> Path | None:
    """If path exists, copy it to .wiki-history/ and return backup path.
    Backup name includes optional txid for transaction rollback."""
    if not path.exists():
        return None
    # Use resolve() on both sides to handle macOS /var -> /private/var symlinks
    if path.is_absolute():
        rel = path.resolve().relative_to(Path.cwd().resolve())
    else:
        rel = path
    backup_name = f"{rel.name}.{_timestamp()}{_txid_suffix()}"
    backup = HISTORY_DIR / rel.parent / backup_name
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)
    return backup


def write_page(path: Path | str, content: str) -> Path | None:
    """Atomically write content to path. Snapshots any pre-existing file.
    Invalidates alias/graph caches if path is under wiki/.
    Returns backup path or None if no backup made.
    """
    path = Path(path)
    backup = _snapshot(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)
    if _is_under_wiki(path):
        _invalidate_caches()
    return backup


def rollback_transaction(txid: str) -> list[dict]:
    """Find all backups matching .tx-<txid> and restore them to their original locations.
    Returns list of {restored: original_path, from: backup_path}."""
    if not txid:
        return []
    suffix = f".tx-{txid}"
    restored: list[dict] = []
    for backup in HISTORY_DIR.rglob(f"*{suffix}"):
        # backup path: .wiki-history/<orig-parent>/<orig-name>.<timestamp>.tx-<txid>
        rel_parent = backup.parent.relative_to(HISTORY_DIR)
        # Strip the txid suffix first
        orig_name = backup.name[: -len(suffix)]
        # Now strip trailing .<timestamp>
        # timestamp format: YYYYMMDD-HHMMSS-ffffff = 22 chars + 1 dot = 23
        if len(orig_name) > 23 and orig_name[-23] == ".":
            orig_name = orig_name[:-23]
        target = rel_parent / orig_name
        if not target.parent.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup, target)
        restored.append({"restored": str(target), "from": str(backup)})
    if restored:
        _invalidate_caches()
    return restored


def _cli():
    import argparse, sys, json
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd")
    # default: write (preserves backward compat with old single-arg invocation)
    p.add_argument("path", nargs="?")
    p.add_argument("--content-from-stdin", action="store_true")
    p.add_argument("--content", default=None)
    rb = sub.add_parser("rollback")
    rb.add_argument("txid")
    a = p.parse_args()

    if a.cmd == "rollback":
        result = rollback_transaction(a.txid)
        print(json.dumps({"restored": result}, ensure_ascii=False))
        return

    if not a.path:
        sys.stderr.write("usage: safe_write.py <path> [--content-from-stdin | --content TEXT]\n")
        sys.exit(2)
    content = sys.stdin.read() if a.content_from_stdin else (a.content or "")
    backup = write_page(a.path, content)
    print(str(backup) if backup else "")


if __name__ == "__main__":
    _cli()
