#!/usr/bin/env python3
"""
Route and clip a URL to raw/. Updates manifest on success.
Always run from wiki root.

Usage:
  clip.py <url>

Return JSON (stdout):
  {"status": "skip",          "reason": "already_ingested|already_clipped", "path": "..."}
  {"status": "clipped",       "path": "raw/...", "title": "..."}
  {"status": "needs_webfetch","fetch_url": "...", "jina_url": "...",
                               "suggested_path": "raw/02-articles/...", "category": "02-articles"}
  {"status": "pending",       "error": "...", "url": "..."}
"""
import sys
import json
import re
import subprocess
import urllib.request
import urllib.error
import unicodedata
from pathlib import Path
from datetime import date, datetime

sys.path.insert(0, str(Path(__file__).parent))
import manifest as mf


# ── helpers ────────────────────────────────────────────────────────────────

def today_iso() -> str:
    return date.today().isoformat()


def month_prefix() -> str:
    return date.today().strftime('%Y-%m')


def slugify(text: str, max_len: int = 50) -> str:
    if not text:
        return 'untitled'
    text = unicodedata.normalize('NFKD', text)
    text = text.encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'[^\w\s-]', '', text.lower())
    text = re.sub(r'[\s_]+', '-', text).strip('-')
    text = re.sub(r'-+', '-', text)
    return (text[:max_len].strip('-')) or 'untitled'


def http_get(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', errors='replace')


# ── URL type detection ─────────────────────────────────────────────────────

def detect_type(url: str) -> str:
    u = url.lower().split('?')[0]
    if 'arxiv.org' in u:
        return 'arxiv'
    if 'youtube.com/watch' in u or 'youtu.be/' in u or 'youtube.com/shorts/' in u:
        return 'youtube'
    if 'github.com' in u:
        return 'github'
    if u.endswith('.pdf'):
        return 'pdf'
    return 'web'


def extract_arxiv_id(url: str):
    m = re.search(r'arxiv\.org/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)', url)
    if m:
        return re.sub(r'v\d+$', '', m.group(1))
    return None


# ── clippers ──────────────────────────────────────────────────────────────

def clip_arxiv(url: str) -> dict:
    arxiv_id = extract_arxiv_id(url)
    if not arxiv_id:
        return {'status': 'pending', 'error': 'Cannot extract arxiv ID', 'url': url}

    abs_url = f'https://arxiv.org/abs/{arxiv_id}'
    try:
        html = http_get(abs_url)
    except Exception as e:
        return {'status': 'pending', 'error': f'fetch failed: {e}', 'url': url}

    # title
    m = re.search(r'<title>(.*?)</title>', html, re.DOTALL)
    title = m.group(1).strip() if m else arxiv_id
    title = re.sub(r'\s*[-–]\s*arXiv.*$', '', title, flags=re.IGNORECASE).strip()
    title = re.sub(r'^\[.*?\]\s*', '', title).strip()

    # abstract
    m = re.search(r'<blockquote[^>]*class="abstract[^"]*"[^>]*>(.*?)</blockquote>',
                  html, re.DOTALL)
    abstract = ''
    if m:
        abstract = re.sub(r'<[^>]+>', '', m.group(1))
        abstract = re.sub(r'^Abstract:\s*', '', abstract.strip())

    # authors
    m = re.search(r'<div class="authors">(.*?)</div>', html, re.DOTALL)
    authors = ''
    if m:
        authors = re.sub(r'<[^>]+>', '', m.group(1))
        authors = re.sub(r'\s+', ' ', authors).strip()

    slug = slugify(title)
    path = Path('raw/01-papers') / f'{month_prefix()}-{arxiv_id}-{slug}.md'
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(
        f'---\n'
        f'source_url: {abs_url}\n'
        f'arxiv_id: {arxiv_id}\n'
        f'clipped_at: {today_iso()}\n'
        f'title: "{title}"\n'
        f'authors: "{authors}"\n'
        f'category: 01-papers\n'
        f'status: clipped\n'
        f'---\n\n'
        f'## Abstract\n\n{abstract}\n\n'
        f'<!-- 全文将在 ingest 时从 https://arxiv.org/html/{arxiv_id} 获取 -->\n',
        encoding='utf-8',
    )
    mf.add_entry(url, str(path), '01-papers', title=title)
    return {'status': 'clipped', 'path': str(path), 'title': title, 'arxiv_id': arxiv_id}


def clip_youtube(url: str) -> dict:
    Path('raw/04-transcripts').mkdir(parents=True, exist_ok=True)

    # metadata
    r = subprocess.run(
        ['yt-dlp', '--print', '%(title)s\t%(upload_date)s\t%(id)s', '--no-playlist', url],
        capture_output=True, text=True, timeout=60,
    )
    if r.returncode != 0:
        return {'status': 'pending', 'error': f'yt-dlp metadata: {r.stderr[:200]}', 'url': url}

    parts = r.stdout.strip().split('\t')
    if len(parts) < 3:
        return {'status': 'pending', 'error': 'yt-dlp bad output', 'url': url}
    title, upload_date, vid_id = parts[0], parts[1], parts[2]

    # subtitles
    out_tpl = 'raw/04-transcripts/%(upload_date)s-%(id)s.%(ext)s'
    subprocess.run(
        ['yt-dlp', '--write-auto-sub', '--sub-lang', 'en,zh-Hans',
         '--skip-download', '--sub-format', 'vtt', '--no-playlist',
         '--output', out_tpl, url],
        capture_output=True, text=True, timeout=120,
    )

    vtt_files = list(Path('raw/04-transcripts').glob(f'*{vid_id}*.vtt'))
    if not vtt_files:
        return {'status': 'pending', 'error': 'No subtitles available', 'url': url}

    try:
        date_prefix = datetime.strptime(upload_date, '%Y%m%d').strftime('%Y-%m')
    except Exception:
        date_prefix = month_prefix()

    # clean VTT → plain text
    raw_vtt = vtt_files[0].read_text(encoding='utf-8', errors='replace')
    lines = []
    for line in raw_vtt.split('\n'):
        line = line.strip()
        if not line or '-->' in line or re.match(r'WEBVTT|^\d{2}:\d{2}', line):
            continue
        line = re.sub(r'<[^>]+>', '', line)
        if line and (not lines or line != lines[-1]):
            lines.append(line)
    for vf in vtt_files:
        vf.unlink(missing_ok=True)

    slug = slugify(title)
    path = Path('raw/04-transcripts') / f'{date_prefix}-{slug}.md'
    path.write_text(
        f'---\n'
        f'source_url: {url}\n'
        f'video_id: {vid_id}\n'
        f'clipped_at: {today_iso()}\n'
        f'title: "{title}"\n'
        f'upload_date: {date_prefix}\n'
        f'category: 04-transcripts\n'
        f'status: clipped\n'
        f'---\n\n' + '\n'.join(lines) + '\n',
        encoding='utf-8',
    )
    mf.add_entry(url, str(path), '04-transcripts', title=title)
    return {'status': 'clipped', 'path': str(path), 'title': title}


def clip_github(url: str) -> dict:
    m = re.match(r'https://github\.com/([^/]+/[^/]+)(?:/blob/([^/]+)/(.+))?', url)
    if not m:
        return {'status': 'pending', 'error': 'Cannot parse GitHub URL', 'url': url}

    repo = m.group(1)
    if m.group(2):
        raw_url = f'https://raw.githubusercontent.com/{repo}/{m.group(2)}/{m.group(3)}'
        candidates = [raw_url]
    else:
        candidates = [
            f'https://raw.githubusercontent.com/{repo}/main/README.md',
            f'https://raw.githubusercontent.com/{repo}/master/README.md',
        ]

    content_text = ''
    used_url = ''
    for raw_url in candidates:
        try:
            content_text = http_get(raw_url)
            used_url = raw_url
            break
        except Exception:
            continue

    if not content_text:
        return {'status': 'pending', 'error': 'fetch failed for all candidates', 'url': url}

    repo_name = repo.split('/')[-1]
    title = f'{repo} README'
    path = Path('raw/03-github') / f'{month_prefix()}-{slugify(repo_name)}-readme.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'---\n'
        f'source_url: {url}\n'
        f'raw_url: {used_url}\n'
        f'clipped_at: {today_iso()}\n'
        f'title: "{title}"\n'
        f'category: 03-github\n'
        f'status: clipped\n'
        f'---\n\n{content_text}\n',
        encoding='utf-8',
    )
    mf.add_entry(url, str(path), '03-github', title=title)
    return {'status': 'clipped', 'path': str(path), 'title': title}


def clip_pdf(url: str) -> dict:
    Path('raw/01-papers').mkdir(parents=True, exist_ok=True)
    tmp = Path('/tmp/clip_download.pdf')

    r = subprocess.run(
        ['curl', '-L', '--max-time', '60', '-A', 'Mozilla/5.0', '-o', str(tmp), url],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
        tmp.unlink(missing_ok=True)
        return {'status': 'pending', 'error': f'curl failed (rc={r.returncode})', 'url': url}

    r2 = subprocess.run(['pdftotext', str(tmp), '-'], capture_output=True, text=True)
    tmp.unlink(missing_ok=True)

    if r2.returncode != 0 or len(r2.stdout.strip()) < 100:
        return {'status': 'pending', 'error': 'pdftotext failed or empty', 'url': url}

    first_lines = [l.strip() for l in r2.stdout.split('\n') if l.strip()][:3]
    title = first_lines[0][:100] if first_lines else 'untitled'
    slug = slugify(title)
    path = Path('raw/01-papers') / f'{month_prefix()}-{slug}.md'
    path.write_text(
        f'---\n'
        f'source_url: {url}\n'
        f'clipped_at: {today_iso()}\n'
        f'title: "{title}"\n'
        f'category: 01-papers\n'
        f'status: clipped\n'
        f'---\n\n{r2.stdout}\n',
        encoding='utf-8',
    )
    mf.add_entry(url, str(path), '01-papers', title=title)
    return {'status': 'clipped', 'path': str(path), 'title': title}


def clip_web(url: str) -> dict:
    """General web: return needs_webfetch so the skill handles it with WebFetch tool."""
    # Derive a reasonable slug from the URL path
    path_part = url.rstrip('/').split('/')[-1].split('?')[0]
    slug = slugify(path_part) or 'article'
    suggested_path = f'raw/02-articles/{month_prefix()}-{slug}.md'
    return {
        'status': 'needs_webfetch',
        'fetch_url': url,
        'jina_url': f'https://r.jina.ai/{url}',
        'suggested_path': suggested_path,
        'category': '02-articles',
    }


# ── main ──────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print(json.dumps({'error': 'Usage: clip.py <url>'}), file=sys.stderr)
        sys.exit(1)

    url = sys.argv[1].strip()

    # Manifest dedup check
    m = mf.load_manifest()
    entry = m.get(url, {})
    status = entry.get('status')
    if status == 'ingested':
        print(json.dumps({'status': 'skip', 'reason': 'already_ingested',
                          'path': entry.get('path', '')}))
        return
    if status == 'clipped':
        print(json.dumps({'status': 'skip', 'reason': 'already_clipped',
                          'path': entry.get('path', '')}))
        return
    # pending → fall through and retry

    url_type = detect_type(url)
    try:
        if url_type == 'arxiv':
            result = clip_arxiv(url)
        elif url_type == 'youtube':
            result = clip_youtube(url)
        elif url_type == 'github':
            result = clip_github(url)
        elif url_type == 'pdf':
            result = clip_pdf(url)
        else:
            result = clip_web(url)
    except Exception as e:
        result = {'status': 'pending', 'error': str(e), 'url': url}

    if result.get('status') == 'pending':
        mf.update_entry(url, status='pending', error=result.get('error', ''))

    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
