"""Duplicate detection (code-side coarse filter; LLM confirms ambiguous cases).

Strategy:
  1. Pages whose titles/slugs appear in another's aliases → high confidence
  2. Pages sharing >=50% of sources but different titles → medium/high confidence

Persistent rejections in .not_duplicates.json prevent re-surfacing.
"""
from __future__ import annotations
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

# Allow imports of sibling modules
sys.path.insert(0, str(Path(__file__).parent))
from aliases import _parse_frontmatter, WIKILINK_RE
from safe_write import write_page

NOT_DUP_PATH = Path(".not_duplicates.json")
DELETED_SLUGS_PATH = Path(".deleted_slugs.json")


def _record_deletion(old_slug: str, canonical: str, reason: str = "merged") -> None:
    """Append entry to .deleted_slugs.json so other tools can resolve old wikilinks."""
    from datetime import date
    if DELETED_SLUGS_PATH.exists():
        try:
            data = json.loads(DELETED_SLUGS_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
    else:
        data = {}
    data[old_slug] = {
        "canonical": canonical,
        "deleted_at": date.today().isoformat(),
        "reason": reason,
    }
    DELETED_SLUGS_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_deleted_slugs() -> dict:
    if not DELETED_SLUGS_PATH.exists():
        return {}
    try:
        return json.loads(DELETED_SLUGS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}

# Tag-based type incompatibility: pairs that should NEVER be duplicate candidates.
# Each entry is (set_a, set_b) — if one page has any tag in set_a and the other has any tag in set_b, skip.
TYPE_INCOMPATIBLE: list[tuple[set[str], set[str]]] = [
    # Organizations vs concrete artifacts
    ({"team", "institution", "company", "lab", "research-group"},
     {"model", "framework", "tool", "benchmark", "dataset", "frontier-model", "infrastructure"}),
    # Evaluation artifacts vs the things they evaluate
    ({"benchmark", "dataset", "evaluation"},
     {"model", "algorithm", "framework", "frontier-model"}),
]


def _types_incompatible(p_tags: list[str], q_tags: list[str]) -> bool:
    """True if the two pages' tags fall on opposite sides of any incompatibility pair."""
    p_set = {t.lower() for t in p_tags}
    q_set = {t.lower() for t in q_tags}
    for type_a, type_b in TYPE_INCOMPATIBLE:
        if (p_set & type_a and q_set & type_b) or (p_set & type_b and q_set & type_a):
            return True
    return False


def _build_source_df(pages: list[dict]) -> Counter:
    """Document frequency: how many pages reference each source."""
    df: Counter = Counter()
    for p in pages:
        for s in p["sources"]:
            df[s] += 1
    return df


def _idf_weighted_jaccard(p_sources: set[str], q_sources: set[str], df: Counter) -> float:
    """Source overlap with IDF damping: frequently-shared sources contribute less.
    Returns weighted Jaccard in [0, 1]."""
    shared = p_sources & q_sources
    union = p_sources | q_sources
    if not union:
        return 0.0
    def w(s):
        return 1.0 / math.log(2 + df[s])
    num = sum(w(s) for s in shared)
    den = sum(w(s) for s in union)
    return num / den if den else 0.0


def _build_wikilink_pairs(wiki_root: Path) -> set[tuple[str, str]]:
    """Returns set of (slug_a, slug_b) pairs (sorted) where a links to b OR b links to a.
    Resolves wikilinks via aliases.resolve so that [[Distillation]] counts as link to 蒸馏."""
    from aliases import build_index, resolve
    idx = build_index(wiki_root)
    pairs: set[tuple[str, str]] = set()
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        slug = md.stem
        text = md.read_text(encoding="utf-8")
        body = text[text.find("---", 3) + 3:] if text.startswith("---") else text
        for m in WIKILINK_RE.finditer(body):
            target = m.group(1).split("|")[0].strip()
            canonical = resolve(target, idx)
            if canonical and canonical != slug:
                pairs.add(tuple(sorted((slug, canonical))))
    return pairs


def _has_mutual_or_any_link(slug_a: str, slug_b: str, link_pairs: set[tuple[str, str]]) -> bool:
    """True if either page links to the other (resolved through aliases)."""
    return tuple(sorted((slug_a, slug_b))) in link_pairs


def load_not_duplicates() -> set[tuple[str, str]]:
    if not NOT_DUP_PATH.exists():
        return set()
    raw = json.loads(NOT_DUP_PATH.read_text(encoding="utf-8"))
    return {tuple(sorted(p)) for p in raw}


def save_not_duplicate(a: str, b: str) -> None:
    pair = tuple(sorted([a, b]))
    existing = load_not_duplicates()
    existing.add(pair)
    NOT_DUP_PATH.write_text(
        json.dumps([list(p) for p in sorted(existing)], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def detect_candidates(
    wiki_root: Path | str = "wiki",
    source_overlap_threshold: float = 0.5,
    min_sources: int = 2,
    high_confidence_threshold: float = 0.8,
) -> list[dict]:
    """Return list of {a, b, reason, confidence} duplicate candidates.

    Filters in order:
      1. Same category required
      2. .not_duplicates.json exclusions
      3. Type incompatibility (via tags)
      4. Mutual wikilink veto (linked pages are related, not duplicate)

    Signals:
      - alias_overlap: high confidence
      - source_overlap (IDF-weighted, requires both pages have >= min_sources sources)
    """
    wiki_root = Path(wiki_root)
    not_dup = load_not_duplicates()

    pages = []
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        meta = _parse_frontmatter(md.read_text(encoding="utf-8"))
        pages.append({
            "slug": md.stem,
            "category": md.parent.name,
            "title": meta.get("title", md.stem),
            "aliases": [str(a).lower() for a in meta.get("aliases", [])],
            "sources": set(meta.get("sources", [])),
            "tags": list(meta.get("tags", [])),
        })

    df = _build_source_df(pages)
    link_pairs = _build_wikilink_pairs(wiki_root)

    candidates: list[dict] = []
    for i, p in enumerate(pages):
        for q in pages[i+1:]:
            if p["category"] != q["category"]:
                continue
            pair = tuple(sorted([p["slug"], q["slug"]]))
            if pair in not_dup:
                continue
            # Type incompatibility veto
            if _types_incompatible(p["tags"], q["tags"]):
                continue
            # Mutual link veto: if one page links to the other, they're related, not duplicates
            if _has_mutual_or_any_link(p["slug"], q["slug"], link_pairs):
                continue

            # Signal 1: alias overlap (high confidence)
            if (p["slug"].lower() in q["aliases"] or
                str(p["title"]).lower() in q["aliases"] or
                q["slug"].lower() in p["aliases"] or
                str(q["title"]).lower() in p["aliases"]):
                candidates.append({
                    "a": p["slug"], "b": q["slug"],
                    "reason": "alias_overlap", "confidence": "high",
                })
                continue

            # Signal 2: IDF-weighted source overlap
            if (len(p["sources"]) >= min_sources and
                len(q["sources"]) >= min_sources):
                jw = _idf_weighted_jaccard(p["sources"], q["sources"], df)
                if jw >= source_overlap_threshold:
                    confidence = "high" if jw >= high_confidence_threshold else "medium"
                    candidates.append({
                        "a": p["slug"], "b": q["slug"],
                        "reason": f"source_overlap_idf_{jw:.2f}",
                        "confidence": confidence,
                    })
    return candidates


# ── merge ────────────────────────────────────────────────────────────────────

def _emit_frontmatter(meta: dict) -> str:
    lines = ["---"]
    for k, v in meta.items():
        if isinstance(v, list):
            inner = ", ".join(repr(x) for x in v)
            lines.append(f"{k}: [{inner}]")
        else:
            lines.append(f"{k}: {v!r}")
    lines.append("---")
    return "\n".join(lines)


def _split_frontmatter(content: str) -> tuple[dict, str]:
    if not content.startswith("---"):
        return {}, content
    end = content.find("\n---", 3)
    if end == -1:
        return {}, content
    meta = _parse_frontmatter(content)
    body = content[end + 4:].lstrip("\n")
    return meta, body


def merge_pages(
    canonical: str,
    deprecated: str,
    wiki_root: Path | str = "wiki",
) -> dict:
    """Merge deprecated page into canonical, then rewrite all wikilinks.

    Steps:
      1. Backup both files via safe_write.
      2. Union frontmatter arrays (aliases, sources, tags) into canonical.
         The deprecated slug + its title + its aliases all become canonical.aliases.
      3. Concatenate body of deprecated under "## Merged from {deprecated}".
      4. Delete deprecated file (already snapshotted).
      5. Walk all .md, rewrite [[deprecated]] -> [[canonical|deprecated]].
    """
    wiki_root = Path(wiki_root)
    can_path = next(wiki_root.rglob(f"{canonical}.md"))
    dep_path = next(wiki_root.rglob(f"{deprecated}.md"))

    can_content = can_path.read_text(encoding="utf-8")
    dep_content = dep_path.read_text(encoding="utf-8")

    can_meta, can_body = _split_frontmatter(can_content)
    dep_meta, dep_body = _split_frontmatter(dep_content)

    # Union aliases
    aliases = set(can_meta.get("aliases", []) or [])
    aliases.add(deprecated)
    if t := dep_meta.get("title"):
        aliases.add(str(t))
    for a in dep_meta.get("aliases", []) or []:
        aliases.add(str(a))
    aliases.discard(canonical)
    can_meta["aliases"] = sorted(aliases)
    can_meta["sources"] = sorted(set(
        list(can_meta.get("sources", []) or []) + list(dep_meta.get("sources", []) or [])
    ))
    can_meta["tags"] = sorted(set(
        list(can_meta.get("tags", []) or []) + list(dep_meta.get("tags", []) or [])
    ))

    merged_body = (
        can_body.rstrip()
        + f"\n\n## Merged from {deprecated}\n\n"
        + dep_body.strip()
        + "\n"
    )
    new_content = _emit_frontmatter(can_meta) + "\n\n" + merged_body
    write_page(can_path, new_content)

    # Snapshot deprecated, then unlink
    write_page(dep_path, dep_content)  # snapshot via safe_write (records old content)
    dep_path.unlink()

    # Record deletion so future broken wikilinks can be classified as "renamed" not "typo"
    _record_deletion(deprecated, canonical)

    # Rewrite all wikilinks pointing to deprecated across the wiki
    rewritten: list[str] = []
    pattern = re.compile(r"\[\[" + re.escape(deprecated) + r"(\|[^\]]*)?\]\]")
    for md in wiki_root.rglob("*.md"):
        if md.name in ("log.md", "hot.md"):
            continue
        text = md.read_text(encoding="utf-8")
        if deprecated not in text:
            continue
        def repl(m: re.Match) -> str:
            pipe = m.group(1) or ""
            display = pipe[1:] if pipe else deprecated
            return f"[[{canonical}|{display}]]"
        new_text = pattern.sub(repl, text)
        if new_text != text:
            write_page(md, new_text)
            rewritten.append(str(md.relative_to(wiki_root)))

    return {
        "canonical": canonical,
        "deprecated": deprecated,
        "rewritten_files": rewritten,
    }


def _cli():
    import argparse
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect")
    nd = sub.add_parser("not-dup"); nd.add_argument("a"); nd.add_argument("b")
    mg = sub.add_parser("merge")
    mg.add_argument("--canonical", required=True)
    mg.add_argument("--deprecated", required=True)
    a = p.parse_args()
    if a.cmd == "detect":
        print(json.dumps(detect_candidates(), ensure_ascii=False, indent=2))
    elif a.cmd == "not-dup":
        save_not_duplicate(a.a, a.b)
        print(json.dumps({"saved": [a.a, a.b]}))
    elif a.cmd == "merge":
        print(json.dumps(merge_pages(a.canonical, a.deprecated), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
