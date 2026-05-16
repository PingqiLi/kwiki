"""Alias index: maps any known form (lowercased) of a term to its canonical slug.

Sources of aliases (in priority order):
  1. filename (slug)
  2. frontmatter title
  3. frontmatter aliases: [...]

The canonical slug is the filename without .md extension.
"""
from __future__ import annotations
import json
import re
import unicodedata
from pathlib import Path

WIKI_ROOT = Path("wiki")
INDEX_CACHE = Path(".aliases.json")
WIKILINK_RE = re.compile(r"\[\[([^\]]+)\]\]")


def _parse_frontmatter(text: str) -> dict:
    """Minimal YAML frontmatter parser. Handles strings and lists of strings."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fm = text[3:end].strip()
    out: dict = {}
    for line in fm.splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            inner = v[1:-1].strip()
            items: list[str] = []
            if inner:
                # Split by comma, then strip quotes from each item
                for item in inner.split(","):
                    item = item.strip().strip("'\"")
                    if item:
                        items.append(item)
            out[k] = items
        else:
            v = v.strip("'\"")
            out[k] = v
    return out


def build_index(wiki_root: Path | str = WIKI_ROOT) -> dict[str, str]:
    """Return {lower_alias: canonical_slug} over all wiki pages."""
    wiki_root = Path(wiki_root)
    idx: dict[str, str] = {}
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        slug = md.stem
        text = md.read_text(encoding="utf-8")
        meta = _parse_frontmatter(text)
        idx[slug.lower()] = slug
        if title := meta.get("title"):
            idx[str(title).lower()] = slug
        for a in meta.get("aliases", []):
            idx[str(a).lower()] = slug
    return idx


def save_cache(idx: dict[str, str], path: Path = INDEX_CACHE) -> None:
    path.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")


def load_cache(path: Path = INDEX_CACHE) -> dict[str, str] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_alias_key(term: str) -> str:
    """Aggressive normalization for fuzzy alias matching.

    Pipeline:
    1. NFKC unicode normalization (collapses 全角/半角)
    2. Lowercase
    3. Strip whitespace, dashes, underscores
    """
    term = unicodedata.normalize("NFKC", term)
    term = term.lower()
    term = re.sub(r"[\s\-_]+", "", term)
    return term


def _generate_lookup_keys(term: str) -> list[str]:
    """Produce all reasonable lookup keys for a term, in priority order.

    For 'MoE（混合专家）' → ['moe（混合专家）', 'moe(混合专家)', 'moe', '混合专家', 'moe混合专家']
    For 'chain-of-thought' → ['chain-of-thought', 'chainofthought']
    The first match against the index wins.
    """
    keys: list[str] = []
    seen: set[str] = set()

    def add(k: str):
        k = k.strip()
        if k and k.lower() not in seen:
            keys.append(k.lower())
            seen.add(k.lower())

    # Tier 1: original form, lowercase
    add(term)

    # Tier 2: NFKC normalized (full-width → half-width)
    nfkc = unicodedata.normalize("NFKC", term)
    if nfkc != term:
        add(nfkc)

    # Tier 3: parens variants — both with and without parenthetical content
    # Match both Chinese (（...）) and ASCII (...) parens
    paren_re = re.compile(r"[（(]([^）)]*)[）)]")
    if paren_re.search(nfkc):
        # Outside-only: drop parenthetical content
        outside = paren_re.sub("", nfkc).strip()
        if outside:
            add(outside)
        # Inside-only: keep just the parenthetical content
        for m in paren_re.finditer(nfkc):
            inner = m.group(1).strip()
            if inner:
                add(inner)

    # Tier 4: aggressive normalization (collapse to alnum)
    add(normalize_alias_key(term))

    return keys


def _build_normalized_index(idx: dict[str, str]) -> dict[str, str]:
    """Build a parallel index keyed by normalize_alias_key().
    On collision, first-seen wins (deterministic since callers iterate sorted)."""
    n_idx: dict[str, str] = {}
    for key, slug in idx.items():
        nk = normalize_alias_key(key)
        if nk and nk not in n_idx:
            n_idx[nk] = slug
    return n_idx


def resolve(term: str, idx: dict[str, str] | None = None) -> str | None:
    """Return canonical slug for term, or None.

    Resolution tiers (first match wins):
      1. Exact lowercase
      2. NFKC + lowercase
      3. Parens-stripped variants (outside / inside)
      4. Aggressive normalize (alnum-only)
    """
    if idx is None:
        idx = load_cache() or build_index()
    for key in _generate_lookup_keys(term):
        if key in idx:
            return idx[key]
    # Final fallback: aggressive normalize against parallel index
    nk = normalize_alias_key(term)
    if nk:
        n_idx = _build_normalized_index(idx)
        if nk in n_idx:
            return n_idx[nk]
    return None


def rewrite_wikilinks(content: str, idx: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Rewrite [[X]] to [[Canonical|X]] when X resolves to a canonical != X."""
    if idx is None:
        idx = load_cache() or build_index()
    unresolved: list[str] = []

    def repl(m: re.Match) -> str:
        inner = m.group(1)
        target, sep, display = inner.partition("|")
        target = target.strip()
        canonical = resolve(target, idx)  # CHANGED: was idx.get(target.lower())
        if canonical is None:
            unresolved.append(target)
            return m.group(0)
        if canonical == target and not sep:
            return m.group(0)
        if sep:
            return f"[[{canonical}|{display.strip()}]]"
        return f"[[{canonical}|{target}]]"

    return WIKILINK_RE.sub(repl, content), unresolved


def find_alias_conflicts(wiki_root: Path | str = WIKI_ROOT) -> list[dict]:
    """Detect aliases claimed by multiple pages.

    Returns list of {alias: str, pages: list[str]} for each conflict.
    Each page implicitly claims its own slug (filename). A conflict occurs
    when two or more distinct pages claim the same alias key.
    """
    wiki_root = Path(wiki_root)
    # alias_key (lowercased original) -> list of slugs claiming it
    claims: dict[str, list[str]] = {}
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        slug = md.stem
        text = md.read_text(encoding="utf-8")
        meta = _parse_frontmatter(text)
        # Each page implicitly claims its own slug
        candidates: list[str] = [slug]
        if title := meta.get("title"):
            candidates.append(str(title))
        for a in meta.get("aliases", []):
            candidates.append(str(a))
        for c in candidates:
            key = c.lower().strip()
            if not key:
                continue
            claims.setdefault(key, []).append(slug)

    conflicts: list[dict] = []
    for key, slugs in claims.items():
        unique = sorted(set(slugs))
        if len(unique) >= 2:
            conflicts.append({"alias": key, "pages": unique})
    conflicts.sort(key=lambda c: c["alias"])
    return conflicts


def _cli():
    import argparse, sys
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rebuild")
    rs = sub.add_parser("resolve"); rs.add_argument("term")
    sub.add_parser("rewrite-stdin")
    sub.add_parser("conflicts")  # NEW
    a = p.parse_args()

    if a.cmd == "rebuild":
        idx = build_index()
        save_cache(idx)
        print(json.dumps({"count": len(idx)}))
    elif a.cmd == "resolve":
        result = resolve(a.term)
        print(json.dumps({"term": a.term, "canonical": result}, ensure_ascii=False))
    elif a.cmd == "rewrite-stdin":
        out, unresolved = rewrite_wikilinks(sys.stdin.read())
        sys.stdout.write(out)
        sys.stderr.write(json.dumps({"unresolved": unresolved}, ensure_ascii=False) + "\n")
    elif a.cmd == "conflicts":
        result = find_alias_conflicts()
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
