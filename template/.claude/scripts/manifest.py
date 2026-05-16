#!/usr/bin/env python3
"""
Manifest CRUD for the wiki pipeline.
Run from wiki root (where .manifest.json lives).

CLI usage:
  manifest.py get <url>
  manifest.py add <url> --path <path> --category <cat> [--status clipped] [--title <t>] [--error <msg>]
  manifest.py update <url> [--status <s>] [--hash <h> | --compute-hash-from <path>]
                           [--pages-created <json>] [--pages-updated <json>] [--error <msg|null>]
  manifest.py check-hash <url>
  manifest.py list-pending
  manifest.py list-clipped
  manifest.py list-untracked <dir>

All output is JSON to stdout. Errors go to stderr, exit 1.
"""
import sys
import json
import argparse
import subprocess
from pathlib import Path
from datetime import date

MANIFEST_PATH = Path('.manifest.json')


# ── module-level helpers (importable by clip.py / inbox.py) ────────────────

def load_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {}
    return json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))


def save_manifest(m: dict) -> None:
    MANIFEST_PATH.write_text(
        json.dumps(m, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )


def _today() -> str:
    return date.today().isoformat()


def compute_hash(path: str) -> str:
    r = subprocess.run(['shasum', '-a', '256', path], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout:
        return ''
    return 'sha256:' + r.stdout.split()[0]


def add_entry(url: str, path: str, category: str,
              title: str = '', status: str = 'clipped', error: str = '') -> None:
    m = load_manifest()
    existing = m.get(url, {})
    # Don't overwrite a meaningful status with a retry attempt
    if existing.get('status') in ('clipped', 'ingested'):
        return
    entry = {
        'path': path,
        'status': status,
        'category': category,
        'added': existing.get('added', _today()),
        'clipped_at': _today() if status == 'clipped' else None,
        'ingested_at': None,
        'content_hash': None,
        'pages_created': [],
        'pages_updated': [],
        'error': error or None,
    }
    if title:
        entry['title'] = title
    m[url] = entry
    save_manifest(m)


def update_entry(url: str, status: str = None, error: str = None,
                 hash_val: str = None, pages_created: list = None,
                 pages_updated: list = None) -> None:
    m = load_manifest()
    entry = m.setdefault(url, {'added': _today()})
    if status is not None:
        entry['status'] = status
        if status == 'ingested':
            entry['ingested_at'] = _today()
        elif status == 'clipped':
            entry['clipped_at'] = _today()
    if error is not None:
        entry['error'] = None if error == 'null' else error
    if hash_val is not None:
        entry['content_hash'] = hash_val
    if pages_created is not None:
        entry['pages_created'] = pages_created
    if pages_updated is not None:
        entry['pages_updated'] = pages_updated
    save_manifest(m)


import uuid


def begin_transaction(url: str) -> dict:
    """Generate a fresh transaction id and return { url, txid }.
    Caller is responsible for setting AIWIKI_TXID env var to this txid
    for all safe_write calls within the transaction."""
    txid = uuid.uuid4().hex[:12]
    return {"url": url, "txid": txid}


def commit_transaction(txid: str) -> dict:
    """No-op success marker. Returns { committed: True, txid }.
    Subsequent calls to rollback with the same txid will still succeed
    (idempotent), but typically there are no more matching backups
    once a commit is done — caller can prune backups if desired."""
    return {"committed": True, "txid": txid}


def rollback_transaction(txid: str) -> dict:
    """Delegate to safe_write.rollback_transaction. Returns the file list."""
    from safe_write import rollback_transaction as _rb
    return {"rolled_back": _rb(txid), "txid": txid}


# ── CLI commands ───────────────────────────────────────────────────────────

def cmd_get(args):
    m = load_manifest()
    print(json.dumps(m.get(args.url, {}), ensure_ascii=False))


def cmd_add(args):
    m = load_manifest()
    existing = m.get(args.url, {})
    if existing.get('status') in ('clipped', 'ingested'):
        print(json.dumps({'skipped': True, 'existing_status': existing['status']}))
        return
    add_entry(args.url, args.path, args.category,
              title=args.title or '', status=args.status, error=args.error or '')
    print(json.dumps({'ok': True, 'url': args.url, 'path': args.path}))


def cmd_update(args):
    m = load_manifest()
    if args.url not in m:
        print(json.dumps({'error': f'URL not in manifest: {args.url}'}), file=sys.stderr)
        sys.exit(1)

    hash_val = args.hash
    if args.compute_hash_from:
        hash_val = compute_hash(args.compute_hash_from)

    pages_created = json.loads(args.pages_created) if args.pages_created else None
    pages_updated = json.loads(args.pages_updated) if args.pages_updated else None

    update_entry(args.url, status=args.status, error=args.error,
                 hash_val=hash_val, pages_created=pages_created,
                 pages_updated=pages_updated)
    print(json.dumps({'ok': True}))


def cmd_check_hash(args):
    m = load_manifest()
    entry = m.get(args.url, {})
    path = entry.get('path', '')
    stored = entry.get('content_hash', '')
    if not path or not Path(path).exists():
        print(json.dumps({'match': False, 'error': 'file not found', 'path': path}))
        return
    actual = compute_hash(path)
    print(json.dumps({'match': bool(stored) and actual == stored,
                      'stored': stored, 'actual': actual, 'path': path}))


def cmd_list_pending(args):
    m = load_manifest()
    result = [{'url': u, 'path': v.get('path', ''), 'error': v.get('error', '')}
              for u, v in m.items() if v.get('status') == 'pending']
    print(json.dumps(result, ensure_ascii=False))


def cmd_list_clipped(args):
    m = load_manifest()
    result = [{'url': u, 'path': v.get('path', ''), 'category': v.get('category', '')}
              for u, v in m.items() if v.get('status') == 'clipped']
    print(json.dumps(result, ensure_ascii=False))


def cmd_list_untracked(args):
    m = load_manifest()
    tracked = {v.get('path') for v in m.values()}
    d = Path(args.dir)
    if not d.is_dir():
        print(json.dumps({'error': f'Not a directory: {args.dir}'}), file=sys.stderr)
        sys.exit(1)
    untracked = [str(p) for p in sorted(d.rglob('*.md'))
                 if not p.name.startswith('.') and str(p) not in tracked]
    print(json.dumps(untracked, ensure_ascii=False))


# ── argparse wiring ────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='Wiki manifest CRUD')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('get')
    p.add_argument('url')

    p = sub.add_parser('add')
    p.add_argument('url')
    p.add_argument('--path', required=True)
    p.add_argument('--category', required=True)
    p.add_argument('--status', default='clipped')
    p.add_argument('--title', default='')
    p.add_argument('--error', default='')

    p = sub.add_parser('update')
    p.add_argument('url')
    p.add_argument('--status')
    p.add_argument('--hash')
    p.add_argument('--compute-hash-from', dest='compute_hash_from')
    p.add_argument('--pages-created')
    p.add_argument('--pages-updated')
    p.add_argument('--error')

    p = sub.add_parser('check-hash')
    p.add_argument('url')

    sub.add_parser('list-pending')
    sub.add_parser('list-clipped')

    p = sub.add_parser('list-untracked')
    p.add_argument('dir')

    btx = sub.add_parser('begin-tx')
    btx.add_argument('url')

    ctx = sub.add_parser('commit-tx')
    ctx.add_argument('txid')

    rtx = sub.add_parser('rollback-tx')
    rtx.add_argument('txid')

    args = parser.parse_args()

    if args.cmd == 'begin-tx':
        print(json.dumps(begin_transaction(args.url), ensure_ascii=False))
        return
    elif args.cmd == 'commit-tx':
        print(json.dumps(commit_transaction(args.txid), ensure_ascii=False))
        return
    elif args.cmd == 'rollback-tx':
        print(json.dumps(rollback_transaction(args.txid), ensure_ascii=False))
        return

    {
        'get': cmd_get,
        'add': cmd_add,
        'update': cmd_update,
        'check-hash': cmd_check_hash,
        'list-pending': cmd_list_pending,
        'list-clipped': cmd_list_clipped,
        'list-untracked': cmd_list_untracked,
    }[args.cmd](args)


if __name__ == '__main__':
    main()
