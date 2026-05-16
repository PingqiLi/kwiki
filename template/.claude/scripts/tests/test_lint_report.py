"""Tests for the simplified lint_report (post-2026-05-08 redesign).

Drops: dedup, alias_suggestions, sparse communities, should-be-linked, mid/low-freq broken.
Surfaces: auto_fix summary + knowledge gaps + ambiguous residue.
"""
from lint_report import generate_residue, render_markdown


# ── residue: broken-link promote tier ──────────────────────────────────


def test_residue_promote_tier_includes_high_freq(page_factory, tmp_wiki):
    """≥5 cross-page references go to the promote tier."""
    for i in range(6):
        page_factory("concepts", f"Page{i}", body="see [[MissingCore]]")
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    targets = [b["target"] for b in residue["broken_promote"]]
    assert "MissingCore" in targets


def test_residue_skips_low_freq(page_factory, tmp_wiki):
    """Low-frequency typos are folded into broken_other_count, not surfaced."""
    page_factory("concepts", "A", body="see [[Typo]]")
    page_factory("concepts", "B")
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    targets = [b["target"] for b in residue["broken_promote"]]
    assert "Typo" not in targets
    assert residue["broken_other_count"] >= 1


def test_residue_uses_normalize_resolve(page_factory, tmp_wiki):
    """Targets resolvable via NFKC/parens normalization should NOT appear as broken."""
    page_factory("concepts", "MPO", aliases=["混合偏好优化"])
    page_factory("concepts", "Caller", body="see [[混合偏好优化（MPO）]]")
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    targets = [b["target"] for b in residue["broken_promote"]]
    assert "混合偏好优化（MPO）" not in targets


# ── residue: alias conflicts (only the ones auto_fix couldn't resolve) ─


def test_residue_surfaces_same_category_conflict(page_factory, tmp_wiki):
    page_factory("concepts", "A-thing", aliases=["shared"])
    page_factory("concepts", "B-thing", aliases=["shared"])
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    aliases = {c["alias"] for c in residue["alias_conflicts"]}
    assert "shared" in aliases


# ── residue: orphan source pages (zero frontmatter referrers only) ─────


def test_residue_drops_multi_referrer_isolated(page_factory, tmp_wiki):
    """A source cited by multiple entities via frontmatter should NOT be
    surfaced as orphan — frontmatter citation is enough for /query retrieval."""
    page_factory("sources", "2026-01-foo")
    page_factory("entities", "EntA", sources=["2026-01-foo.md"])
    page_factory("entities", "EntB", sources=["2026-01-foo.md"])
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    slugs = [a["slug"] for a in residue["orphan_sources"]]
    assert "2026-01-foo" not in slugs


def test_residue_surfaces_orphan_source_zero_referrers(page_factory, tmp_wiki):
    page_factory("sources", "2026-01-orphan")
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    slugs = [a["slug"] for a in residue["orphan_sources"]]
    assert "2026-01-orphan" in slugs


# ── render_markdown: shape ─────────────────────────────────────────────


def test_render_includes_autofix_section_and_gaps(page_factory, tmp_wiki):
    for i in range(6):
        page_factory("concepts", f"Page{i}", body="see [[MissingCore]]")
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    md = render_markdown({}, residue)
    assert "自动修复" in md
    assert "真知识缺口" in md
    assert "MissingCore" in md


def test_render_no_legacy_subcommands(page_factory, tmp_wiki):
    """Old --merge/--add-alias/--link/--not-dup commands must not appear in output."""
    page_factory("concepts", "蒸馏", aliases=["Distillation"])
    page_factory("concepts", "Distillation", aliases=["蒸馏"])
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    md = render_markdown({}, residue)
    for legacy in ["--merge", "--add-alias", "--not-dup", "--link"]:
        assert legacy not in md, f"legacy subcommand leaked: {legacy}"


def test_render_summarizes_autofix_results(page_factory, tmp_wiki):
    """Given a fix_summary dict, the auto-fixed section enumerates each change."""
    fix_summary = {
        "alias_conflicts": {
            "fixed": 1,
            "details": [{"alias": "X", "removed_from": "Src", "yielded_to": "Ent"}],
        },
        "isolated_sources": {
            "fixed": 1,
            "details": [{"isolated": "2026-01-foo", "linked_from": "Foo"}],
        },
        "promote_year_variants": {
            "fixed": 1,
            "details": [{"target": "AIME 2024", "added_to": "AIME", "count": 6}],
        },
    }
    md = render_markdown(fix_summary, {"broken_promote": [], "broken_other_count": 0,
                                       "alias_conflicts": [], "orphan_sources": []})
    assert "自动修复 (3 项)" in md
    assert "Src" in md and "Ent" in md
    assert "2026-01-foo" in md
    assert "AIME 2024" in md


def test_residue_includes_tag_drift(page_factory, tmp_wiki):
    page_factory("concepts", "X", tags=["model", "made-up-tag-xyz"])
    from lint_report import generate_residue
    r = generate_residue(tmp_wiki / "wiki")
    drift_pages = [d["page"] for d in r.get("tag_drift", [])]
    assert "X" in drift_pages


# ── Unresolved conflict callouts ───────────────────────────────────────


def test_residue_detects_conflict_callout(page_factory, tmp_wiki):
    """Pages containing > [!conflict] callouts surface as unresolved_conflicts."""
    body = """## intro
some text

> [!conflict] vs [[OtherPage]] (via [[2026-01-src]])
> 本页声称: A
> [[OtherPage]] 声称: B
"""
    page_factory("concepts", "ClashingThing", body=body)
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    pages = [c["page"] for c in residue["unresolved_conflicts"]]
    assert "ClashingThing" in pages


def test_residue_no_conflicts_when_none(page_factory, tmp_wiki):
    page_factory("concepts", "Clean", body="no callouts here")
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    assert residue["unresolved_conflicts"] == []


def test_residue_counts_multiple_conflicts_per_page(page_factory, tmp_wiki):
    body = """body
> [!conflict] one
> body of one

> [!conflict] two
> body of two
"""
    page_factory("concepts", "MultiConflict", body=body)
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    multi = [c for c in residue["unresolved_conflicts"] if c["page"] == "MultiConflict"]
    assert multi and multi[0]["count"] == 2


def test_render_includes_conflicts_section(page_factory, tmp_wiki):
    body = "x\n\n> [!conflict] vs [[Other]]\n> body\n"
    page_factory("concepts", "Conflicting", body=body)
    residue = generate_residue(wiki_root=tmp_wiki / "wiki")
    md = render_markdown({}, residue)
    assert "未解决冲突" in md or "[!conflict]" in md
    assert "Conflicting" in md
