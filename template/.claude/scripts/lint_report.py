"""Lint report — surfaces only actionable knowledge gaps after auto_fix runs.

Design (2026-05-08): user does not audit wiki pages directly, only retrieves
via /query. Therefore lint must:
  - Auto-apply deterministic fixes (see auto_fix.py)
  - Surface ONLY residue that requires user action (knowledge gaps via /ingest,
    ambiguous conflicts that auto_fix couldn't resolve)
  - Drop categories with high false-positive rates (sparse communities,
    should-be-linked Jaccard pairs, generic alias suggestions, mid-confidence
    dedup) — user has marked all such items as noise.
"""
from __future__ import annotations
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from aliases import build_index, WIKILINK_RE, find_alias_conflicts, resolve  # noqa: E402
from graph import build_graph  # noqa: E402
from tags import validate_tags as _validate_tags  # noqa: E402

PROMOTE_THRESHOLD = 5  # broken-link count threshold for "true knowledge gap"

# Obsidian-flavored callout marker for ingest-time-detected contradictions
# that need human resolution. Format expected in wiki pages:
#   > [!conflict] <header text>
#   > <body line(s)>
CONFLICT_RE = re.compile(r"^>\s*\[!conflict\](?P<header>.*)$", re.M)


def _find_broken_links(wiki_root: Path, idx: dict[str, str]) -> list[dict]:
    broken: list[dict] = []
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        text = md.read_text(encoding="utf-8")
        for m in WIKILINK_RE.finditer(text):
            target = m.group(1).split("|")[0].strip()
            if resolve(target, idx) is None:
                broken.append({"page": md.stem, "target": target})
    return broken


def _tier_broken_links(broken: list[dict], promote_threshold: int = PROMOTE_THRESHOLD) -> dict:
    """Split broken links by cross-wiki frequency. Only the 'promote' tier
    is surfaced — low/mid frequency are typos/noise the user won't fix one-by-one."""
    target_to_pages: dict[str, list[str]] = {}
    for b in broken:
        target_to_pages.setdefault(b["target"], []).append(b["page"])

    promote: list[dict] = []
    other_count = 0
    for target, pages in target_to_pages.items():
        n = len(pages)
        unique_pages = sorted(set(pages))
        if n >= promote_threshold:
            promote.append({"target": target, "count": n, "examples": unique_pages[:5]})
        else:
            other_count += 1
    promote.sort(key=lambda x: -x["count"])
    return {"promote": promote, "other_count": other_count}


def _find_isolated_with_referrers(wiki_root: Path) -> tuple[list[str], dict[str, list[str]]]:
    """Return (isolated_slugs, source→referrers map).
    Isolated = body-graph in-degree ≤ 1 (mirrors auto_fix.py)."""
    g = build_graph(wiki_root)
    in_count: dict[str, int] = {}
    for e in g["edges"]:
        in_count[e["dst"]] = in_count.get(e["dst"], 0) + 1
    referrers: dict[str, list[str]] = {}
    for slug, node in g["nodes"].items():
        for src_filename in node.get("sources", []):
            src_slug = src_filename[:-3] if src_filename.endswith(".md") else src_filename
            referrers.setdefault(src_slug, []).append(slug)
    isolated = [s for s, n in g["nodes"].items() if in_count.get(s, 0) <= 1]
    isolated.sort()
    return isolated, referrers


def _find_unresolved_conflicts(wiki_root: Path) -> list[dict]:
    """Scan wiki pages for `> [!conflict]` callouts left by ingest's
    contradiction detection. Each callout is an unresolved item the user
    must reconcile (or rewrite once new evidence arrives).
    """
    out: list[dict] = []
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        text = md.read_text(encoding="utf-8")
        matches = CONFLICT_RE.findall(text)
        if matches:
            out.append({
                "page": md.stem,
                "count": len(matches),
                "headers": [m.strip() for m in matches[:3]],
            })
    out.sort(key=lambda x: (-x["count"], x["page"]))
    return out


def _find_tag_drift(wiki_root: Path) -> list[dict]:
    """Return pages with off-taxonomy tags."""
    from aliases import _parse_frontmatter
    drift: list[dict] = []
    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        meta = _parse_frontmatter(md.read_text(encoding="utf-8"))
        tags = [str(t) for t in meta.get("tags", []) or []]
        result = _validate_tags(tags)
        if not result["ok"]:
            drift.append({"page": md.stem, "unknown": result["unknown"]})
    return drift


def generate_residue(wiki_root: Path | str = "wiki") -> dict:
    """Compute the residue *after* auto_fix has run. The skill is responsible
    for invoking auto_fix.run() before this. Returns only items requiring
    user action.
    """
    wiki_root = Path(wiki_root)
    idx = build_index(wiki_root)

    broken = _find_broken_links(wiki_root, idx)
    tiered = _tier_broken_links(broken)

    # Alias conflicts that auto_fix couldn't resolve (same-priority, title-based)
    conflicts = find_alias_conflicts(wiki_root)

    # Truly orphan source pages: zero frontmatter referrers. Multi-referrer
    # sources are dropped from output — they're cited via frontmatter, which
    # is enough for /query retrieval. Auto-picking which entity to body-link
    # would be arbitrary, and surfacing 49+ items violates the "no manual
    # triage" design principle.
    isolated, referrers = _find_isolated_with_referrers(wiki_root)
    g = build_graph(wiki_root)
    orphan_sources: list[dict] = []
    for slug in isolated:
        node = g["nodes"].get(slug, {})
        if node.get("category") != "sources":
            continue
        if len(referrers.get(slug, [])) == 0:
            orphan_sources.append({"slug": slug})

    return {
        "broken_promote": tiered["promote"],
        "broken_other_count": tiered["other_count"],
        "alias_conflicts": conflicts,
        "orphan_sources": orphan_sources,
        "tag_drift": _find_tag_drift(wiki_root),
        "unresolved_conflicts": _find_unresolved_conflicts(wiki_root),
    }


def render_markdown(fix_summary: dict, residue: dict) -> str:
    out: list[str] = ["## /lint\n"]

    # ── Auto-fixed
    ac = fix_summary.get("alias_conflicts", {})
    iso = fix_summary.get("isolated_sources", {})
    pyv = fix_summary.get("promote_year_variants", {})
    total_fixed = ac.get("fixed", 0) + iso.get("fixed", 0) + pyv.get("fixed", 0)

    out.append(f"### ✓ 自动修复 ({total_fixed} 项)")
    if ac.get("fixed"):
        for d in ac.get("details", []):
            out.append(f"- alias conflict: `{d['alias']}` 从 [[{d['removed_from']}]] 移除（让位 [[{d['yielded_to']}]]）")
    if iso.get("fixed"):
        for d in iso.get("details", []):
            out.append(f"- isolated source: [[{d['isolated']}]] 已补 wikilink 到 [[{d['linked_from']}]]")
    if pyv.get("fixed"):
        for d in pyv.get("details", []):
            out.append(f"- 年份变体: `{d['target']}` ×{d['count']} → 加为 [[{d['added_to']}]] 的 alias")
    if total_fixed == 0:
        out.append("- 无")

    # ── Knowledge gaps (the only thing user truly needs to act on)
    promote = residue.get("broken_promote", [])
    out.append(f"\n### ⚠ 真知识缺口 ({len(promote)} 项)")
    if promote:
        out.append("以下高频未解析 wikilink 暗示需要建页或 /ingest 相关 source：")
        for b in promote[:20]:
            out.append(f"- `[[{b['target']}]]` ×{b['count']} — 出现于 {len(b['examples'])} 页")
    else:
        out.append("- 无")

    # ── Skipped: same-category alias conflicts (user must pick winner)
    conflicts = residue.get("alias_conflicts", [])
    if conflicts:
        out.append(f"\n### ⚠ 同类别 alias 冲突 ({len(conflicts)} 项)")
        out.append("以下冲突无法自动让位（同类别页面或 title 冲突），需手动选一页修改：")
        for c in conflicts[:10]:
            pages = ", ".join(f"[[{p}]]" for p in c["pages"])
            out.append(f"- `{c['alias']}` 同被 {pages} 声明")

    # ── Orphan sources: nobody cites them via frontmatter sources
    orphans = residue.get("orphan_sources", [])
    if orphans:
        out.append(f"\n### ⚠ 真孤儿 source 页 ({len(orphans)} 项)")
        out.append("以下 source 页无任何 entity/concept 引用（frontmatter sources 也无）。考虑 /ingest 让其他页面引用，或确认是否应保留：")
        for a in orphans[:10]:
            out.append(f"- [[{a['slug']}]]")

    # ── Unresolved conflict callouts (ingest-detected contradictions)
    conf = residue.get("unresolved_conflicts", [])
    if conf:
        total = sum(c["count"] for c in conf)
        out.append(f"\n### ⚠ 未解决冲突 ({total} 处，{len(conf)} 页)")
        out.append("以下页面含 ingest 时标注的 `[!conflict]` callout，等待人工核实或重写：")
        for c in conf[:10]:
            sample = c["headers"][0] if c["headers"] else ""
            out.append(f"- [[{c['page']}]] ×{c['count']}: {sample}")

    # ── Tag drift (off-taxonomy tags) — Info
    drift = residue.get("tag_drift", [])
    if drift:
        out.append(f"\n### ⓘ Tag drift ({len(drift)} 页)")
        out.append("以下页面使用了不在 taxonomy 内的 tag（参考 `wiki/_taxonomy.md`）：")
        for d in drift[:10]:
            out.append(f"- [[{d['page']}]]: {d['unknown']}")

    other_n = residue.get("broken_other_count", 0)
    if other_n:
        out.append(f"\n_剩余 {other_n} 项低/中频未解析（多为 typo），已忽略。_")

    return "\n".join(out)


def _cli():
    """Standalone CLI for residue-only output (debugging). The skill normally
    invokes auto_fix.run() then this module — see SKILL.md for the full flow.
    """
    import argparse
    import json

    p = argparse.ArgumentParser()
    p.add_argument("--format", choices=["json", "markdown"], default="json")
    a = p.parse_args()
    residue = generate_residue()
    if a.format == "json":
        print(json.dumps(residue, ensure_ascii=False, indent=2))
    else:
        # Empty fix_summary — assume auto_fix not run
        print(render_markdown({}, residue))


if __name__ == "__main__":
    _cli()
