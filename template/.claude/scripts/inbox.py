#!/usr/bin/env python3
"""
Process manually dropped files in raw/inbox/.
Always run from wiki root.

Usage:
  inbox.py scan           -- list .md files in raw/inbox/ not yet in manifest
  inbox.py process <file> -- rename + move to raw/<category>/ + register in manifest
  inbox.py process-all    -- process every untracked file in inbox

Output: JSON to stdout.
"""
import sys
import json
import re
import unicodedata
import argparse
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent))
import manifest as mf

INBOX = Path('raw/inbox')


# ── helpers ────────────────────────────────────────────────────────────────

def slugify(text: str, max_len: int = 50) -> str:
    if not text:
        return 'untitled'
    text = unicodedata.normalize('NFKD', text)
    text = text.encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'[^\w\s-]', '', text.lower())
    text = re.sub(r'[\s_]+', '-', text).strip('-')
    text = re.sub(r'-+', '-', text)
    return (text[:max_len].strip('-')) or 'untitled'


def parse_frontmatter(content: str) -> tuple[dict, str]:
    """Return (frontmatter_dict, body). Frontmatter may be empty."""
    if not content.startswith('---'):
        return {}, content
    end = content.find('\n---', 3)
    if end == -1:
        return {}, content
    fm_text = content[3:end].strip()
    body = content[end + 4:].lstrip('\n')
    fm = {}
    for line in fm_text.split('\n'):
        m = re.match(r'^(\w[\w-]*):\s*(.+)$', line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"\'')
    return fm, body


def extract_title(content: str, fm: dict, filename: str) -> str:
    if fm.get('title'):
        return fm['title']
    h1 = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
    if h1:
        return h1.group(1).strip()
    # first non-empty, non-frontmatter line
    in_fm = content.startswith('---')
    for line in content.split('\n'):
        line = line.strip()
        if line == '---':
            in_fm = not in_fm
            continue
        if in_fm or not line or line.startswith('#'):
            continue
        return line[:120]
    return Path(filename).stem


def extract_date_prefix(fm: dict, content: str) -> str:
    for key in ('date', 'published', 'created', 'pub_date', 'upload_date'):
        val = fm.get(key, '')
        m = re.match(r'(\d{4}-\d{2})', val)
        if m:
            return m.group(1)
    m = re.search(r'\b(20\d{2}-(?:0[1-9]|1[0-2]))\b', content[:500])
    if m:
        return m.group(1)
    return date.today().strftime('%Y-%m')


def detect_category(fm: dict, content: str) -> str:
    if fm.get('arxiv_id') or re.search(r'arxiv\.org', content):
        return '01-papers'
    if fm.get('video_id') or re.search(r'youtube\.com|youtu\.be', content):
        return '04-transcripts'
    if re.search(r'github\.com', fm.get('source_url', '')):
        return '03-github'
    return '02-articles'


def build_frontmatter(fm: dict, title: str, category: str, source_url: str) -> str:
    fm_out = dict(fm)
    fm_out.setdefault('title', title)
    fm_out.setdefault('source_url', source_url or 'manual')
    fm_out['clipped_at'] = date.today().isoformat()
    fm_out['category'] = category
    fm_out['status'] = 'clipped'
    lines = ['---']
    for k, v in fm_out.items():
        lines.append(f'{k}: "{v}"' if ' ' in str(v) or ':' in str(v) else f'{k}: {v}')
    lines.append('---')
    return '\n'.join(lines)


# ── commands ───────────────────────────────────────────────────────────────

def cmd_scan(_args):
    INBOX.mkdir(parents=True, exist_ok=True)
    tracked = {v.get('path') for v in mf.load_manifest().values()}
    files = [str(p) for p in sorted(INBOX.glob('*.md'))
             if not p.name.startswith('.') and str(p) not in tracked]
    print(json.dumps(files, ensure_ascii=False))


def process_file(file_path: Path) -> dict:
    content = file_path.read_text(encoding='utf-8', errors='replace')
    fm, body = parse_frontmatter(content)

    title = extract_title(content, fm, file_path.name)
    date_prefix = extract_date_prefix(fm, content)
    category = detect_category(fm, content)
    source_url = fm.get('source_url', '')

    target_dir = Path(f'raw/{category}')
    target_dir.mkdir(parents=True, exist_ok=True)

    slug = slugify(title)
    target = target_dir / f'{date_prefix}-{slug}.md'
    counter = 1
    while target.exists():
        target = target_dir / f'{date_prefix}-{slug}-{counter}.md'
        counter += 1

    # Rewrite with clean frontmatter
    new_fm = build_frontmatter(fm, title, category, source_url)
    target.write_text(f'{new_fm}\n\n{body}', encoding='utf-8')
    file_path.unlink()

    url_key = source_url if source_url and source_url != 'manual' else f'file:{target}'
    mf.add_entry(url_key, str(target), category, title=title)

    return {
        'status': 'ok',
        'path': str(target),
        'title': title,
        'category': category,
        'url_key': url_key,
    }


def cmd_process(args):
    p = Path(args.file)
    if not p.exists():
        print(json.dumps({'error': f'File not found: {args.file}'}), file=sys.stderr)
        sys.exit(1)
    print(json.dumps(process_file(p), ensure_ascii=False))


def cmd_process_all(_args):
    INBOX.mkdir(parents=True, exist_ok=True)
    tracked = {v.get('path') for v in mf.load_manifest().values()}
    files = [p for p in sorted(INBOX.glob('*.md'))
             if not p.name.startswith('.') and str(p) not in tracked]
    results = []
    for f in files:
        try:
            results.append(process_file(f))
        except Exception as e:
            results.append({'status': 'error', 'file': str(f), 'error': str(e)})
    print(json.dumps(results, ensure_ascii=False))


# ── main ──────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='Inbox processor for wiki')
    sub = parser.add_subparsers(dest='cmd', required=True)

    sub.add_parser('scan')

    p = sub.add_parser('process')
    p.add_argument('file')

    sub.add_parser('process-all')

    args = parser.parse_args()
    {'scan': cmd_scan, 'process': cmd_process, 'process-all': cmd_process_all}[args.cmd](args)


if __name__ == '__main__':
    main()
