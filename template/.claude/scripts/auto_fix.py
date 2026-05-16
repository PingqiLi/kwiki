"""Deterministic auto-fix for /lint.

Each rule is conservative (near-zero false-positive). Anything ambiguous
is left for the user via lint_report.generate_residue().
"""
from __future__ import annotations
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from aliases import (
    build_index, find_alias_conflicts, resolve, rewrite_wikilinks,
    _parse_frontmatter, WIKILINK_RE,
)
from safe_write import write_page

CATEGORY_PRIORITY = {"concepts": 0, "entities": 1, "synthesis": 2, "sources": 3}


# ── helpers ────────────────────────────────────────────────────────────────

def _replace_aliases_in_frontmatter(text: str, new_aliases: list[str]) -> str:
    """Replace or insert the aliases: line in YAML frontmatter."""
    if not text.startswith("---"):
        return text
    end = text.find("\n---", 3)
    if end == -1:
        return text
    fm = text[3:end]
    inner = ", ".join(repr(a) for a in new_aliases)
    new_line = f"aliases: [{inner}]"
    if re.search(r"^aliases:\s*\[.*?\]\s*$", fm, re.M):
        new_fm = re.sub(r"^aliases:\s*\[.*?\]\s*$", new_line, fm, count=1, flags=re.M)
    else:
        new_fm = fm.rstrip() + "\n" + new_line + "\n"
    return "---" + new_fm + text[end:]


def _split_frontmatter(text: str) -> tuple[str, str]:
    """Return (head_including_closing_---, body)."""
    if not text.startswith("---"):
        return "", text
    end = text.find("\n---", 3)
    if end == -1:
        return "", text
    return text[: end + 4], text[end + 4 :].lstrip("\n")


def _insert_after_first_paragraph(text: str, addition: str) -> str:
    """Append `addition` to the end of the first non-heading, non-empty paragraph."""
    head, body = _split_frontmatter(text)
    lines = body.split("\n")
    # Find first non-empty, non-heading line
    para_start = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s and not s.startswith("#"):
            para_start = i
            break
    if para_start is None:
        return text
    # Find end of paragraph
    para_end = len(lines)
    for i in range(para_start + 1, len(lines)):
        if not lines[i].strip():
            para_end = i
            break
    # Append to last paragraph line
    last_idx = para_end - 1
    sep = "" if lines[last_idx].rstrip().endswith(("。", "？", "！", ".", "?", "!")) else " "
    lines[last_idx] = lines[last_idx].rstrip() + sep + addition
    return (head + "\n" if head else "") + "\n".join(lines)


def _list_wiki_pages(wiki_root: Path) -> list[Path]:
    return [
        md for md in wiki_root.rglob("*.md")
        if md.name not in ("index.md", "log.md", "hot.md")
    ]


def _page_meta(md: Path) -> tuple[dict, str]:
    text = md.read_text(encoding="utf-8")
    return _parse_frontmatter(text), text


# ── R1 ─────────────────────────────────────────────────────────────────────

def fix_alias_conflicts_yield(wiki_root: Path) -> list[dict]:
    """Cross-category alias conflicts: lowest-priority page drops the alias."""
    fixes: list[dict] = []
    conflicts = find_alias_conflicts(wiki_root)
    for c in conflicts:
        alias = c["alias"]
        page_records: list[tuple[str, str, Path]] = []
        for slug in c["pages"]:
            md = next(wiki_root.rglob(f"{slug}.md"), None)
            if md:
                page_records.append((slug, md.parent.name, md))
        if not page_records:
            continue
        cats = {pr[1] for pr in page_records}
        if len(cats) <= 1:
            continue  # same-category — surface to user
        # Title-based check: if alias matches any page's title/slug, that page can't yield.
        # Yieldable = pages where alias is in explicit `aliases:` (not title or slug).
        yieldable: list[tuple[str, str, Path]] = []
        for slug, cat, md in page_records:
            meta, _ = _page_meta(md)
            title = str(meta.get("title", slug)).lower()
            if alias == title or alias == slug.lower():
                continue
            existing = [str(a).lower() for a in meta.get("aliases", []) or []]
            if alias in existing:
                yieldable.append((slug, cat, md))
        if not yieldable:
            continue  # all conflicts via title — surface
        # Lowest priority yields (highest CATEGORY_PRIORITY value = lowest wiki priority)
        yieldable.sort(key=lambda x: -CATEGORY_PRIORITY.get(x[1], 99))
        loser_slug, loser_cat, loser_md = yieldable[0]
        meta, text = _page_meta(loser_md)
        old = list(meta.get("aliases", []) or [])
        new = [a for a in old if str(a).lower() != alias]
        if len(new) == len(old):
            continue
        write_page(loser_md, _replace_aliases_in_frontmatter(text, new))
        # Pick highest-priority page that kept the alias as the "yielded_to" target
        winners = [(s, c) for s, c, _ in page_records if s != loser_slug]
        winners.sort(key=lambda x: CATEGORY_PRIORITY.get(x[1], 99))
        yielded_to = winners[0][0] if winners else ""
        fixes.append({
            "alias": alias,
            "removed_from": loser_slug,
            "yielded_to": yielded_to,
        })
    return fixes


# ── R2 ─────────────────────────────────────────────────────────────────────

def fix_isolated_sources(wiki_root: Path) -> list[dict]:
    """Source pages with body in-degree ≤ 1 and exactly 1 frontmatter referrer →
    insert link in the referrer."""
    idx = build_index(wiki_root)
    incoming: dict[str, int] = defaultdict(int)
    for md in _list_wiki_pages(wiki_root):
        text = md.read_text(encoding="utf-8")
        body = text[text.find("---", 3) + 3 :] if text.startswith("---") else text
        for m in WIKILINK_RE.finditer(body):
            target = m.group(1).split("|")[0].strip()
            canonical = resolve(target, idx)
            if canonical and canonical != md.stem:
                incoming[canonical] += 1
    referrer_map: dict[str, list[Path]] = defaultdict(list)
    for md in _list_wiki_pages(wiki_root):
        if md.parent.name == "sources":
            continue
        meta, _ = _page_meta(md)
        for s in meta.get("sources", []) or []:
            slug = str(s).replace(".md", "")
            referrer_map[slug].append(md)
    sources_dir = wiki_root / "sources"
    if not sources_dir.exists():
        return []
    fixes: list[dict] = []
    for src_md in sources_dir.rglob("*.md"):
        if src_md.name in ("index.md", "log.md", "hot.md"):
            continue
        slug = src_md.stem
        if incoming.get(slug, 0) > 1:
            continue
        refs = referrer_map.get(slug, [])
        if len(refs) != 1:
            continue
        ref_md = refs[0]
        ref_text = ref_md.read_text(encoding="utf-8")
        if f"[[{slug}]]" in ref_text:
            continue
        new_text = _insert_after_first_paragraph(ref_text, f"（详见 [[{slug}]]）")
        if new_text != ref_text:
            write_page(ref_md, new_text)
            fixes.append({"isolated": slug, "linked_from": ref_md.stem})
    return fixes


# ── R3 ─────────────────────────────────────────────────────────────────────

YEAR_VARIANT_RE = re.compile(r"^(.+?)\s+(20[0-9]{2})$")


def fix_year_variant_aliases(wiki_root: Path, min_count: int = 5) -> list[dict]:
    """High-freq broken wikilinks of form `<canonical> <YYYY>` → add as canonical's alias."""
    idx = build_index(wiki_root)
    counts: Counter = Counter()
    for md in _list_wiki_pages(wiki_root):
        text = md.read_text(encoding="utf-8")
        for m in WIKILINK_RE.finditer(text):
            target = m.group(1).split("|")[0].strip()
            if resolve(target, idx) is None:
                counts[target] += 1
    fixes: list[dict] = []
    for target, n in counts.items():
        if n < min_count:
            continue
        m = YEAR_VARIANT_RE.match(target)
        if not m:
            continue
        base = m.group(1).strip()
        canonical = resolve(base, idx)
        if not canonical:
            continue
        canonical_md = next(wiki_root.rglob(f"{canonical}.md"), None)
        if not canonical_md:
            continue
        meta, text = _page_meta(canonical_md)
        existing = [str(a) for a in meta.get("aliases", []) or []]
        if target in existing:
            continue
        new = sorted(set(existing + [target]))
        write_page(canonical_md, _replace_aliases_in_frontmatter(text, new))
        fixes.append({"target": target, "added_to": canonical, "count": n})
    return fixes


# ── R4 ─────────────────────────────────────────────────────────────────────

def fix_normalize_wikilinks(wiki_root: Path) -> list[dict]:
    """Rewrite wikilinks across all pages so format-variant targets become canonical refs."""
    idx = build_index(wiki_root)
    fixes: list[dict] = []
    for md in _list_wiki_pages(wiki_root):
        text = md.read_text(encoding="utf-8")
        new_text, _ = rewrite_wikilinks(text, idx)
        if new_text == text:
            continue
        # Count actual rewrites (where target was changed, not just same)
        old_targets = [m.group(1).split("|")[0].strip() for m in WIKILINK_RE.finditer(text)]
        new_targets = [m.group(1).split("|")[0].strip() for m in WIKILINK_RE.finditer(new_text)]
        rewrites = sum(1 for a, b in zip(old_targets, new_targets) if a != b)
        if rewrites == 0:
            continue
        write_page(md, new_text)
        fixes.append({"page": md.stem, "rewrites": rewrites})
    return fixes


# ── orchestrator ───────────────────────────────────────────────────────────

def run_all(wiki_root: Path | str = "wiki") -> dict:
    """Returns a fix_summary in the shape lint_report.render_markdown expects:
        {<key>: {"fixed": N, "details": [...]}}
    Keys: alias_conflicts, isolated_sources, promote_year_variants, wikilink_normalize.
    The first three are surfaced in the lint report's "auto-fixed" section.
    wikilink_normalize is silent maintenance (per H2) — deltas visible via git diff.
    """
    wiki_root = Path(wiki_root)
    r1 = fix_alias_conflicts_yield(wiki_root)
    r2 = fix_isolated_sources(wiki_root)
    r3 = fix_year_variant_aliases(wiki_root)
    r4 = fix_normalize_wikilinks(wiki_root)
    return {
        "alias_conflicts": {"fixed": len(r1), "details": r1},
        "isolated_sources": {"fixed": len(r2), "details": r2},
        "promote_year_variants": {"fixed": len(r3), "details": r3},
        "wikilink_normalize": {"fixed": len(r4), "details": r4},
    }


def _cli():
    print(json.dumps(run_all(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
