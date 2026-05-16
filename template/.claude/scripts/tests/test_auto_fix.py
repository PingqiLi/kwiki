import json
from pathlib import Path
from auto_fix import (
    fix_alias_conflicts_yield,
    fix_isolated_sources,
    fix_year_variant_aliases,
    fix_normalize_wikilinks,
    run_all,
)


# ── R1 ─────────────────────────────────────────────────────────────────────

def test_r1_yields_lower_priority_in_cross_category(page_factory, tmp_wiki):
    page_factory("concepts", "GRPO", aliases=["DeepSeek-GRPO"])
    page_factory("sources", "2024-03-grpo", aliases=["DeepSeek-GRPO"])
    fixes = fix_alias_conflicts_yield(tmp_wiki / "wiki")
    assert len(fixes) == 1
    f = fixes[0]
    assert f["alias"] == "deepseek-grpo"
    # sources is lower priority than concepts → sources yields
    assert f["removed_from"] == "2024-03-grpo"
    assert f["yielded_to"] == "GRPO"
    # Verify the alias is removed from sources frontmatter
    src_text = (tmp_wiki / "wiki/sources/2024-03-grpo.md").read_text()
    assert "DeepSeek-GRPO" not in src_text
    # And kept in concepts
    con_text = (tmp_wiki / "wiki/concepts/GRPO.md").read_text()
    assert "DeepSeek-GRPO" in con_text


def test_r1_skips_same_category(page_factory, tmp_wiki):
    page_factory("concepts", "PPO", aliases=["PG"])
    page_factory("concepts", "GRPO", aliases=["PG"])
    fixes = fix_alias_conflicts_yield(tmp_wiki / "wiki")
    assert fixes == []


def test_r1_skips_title_based_conflict(page_factory, tmp_wiki):
    """If the conflicting alias equals one page's title, R1 cannot yield."""
    page_factory("concepts", "GRPO", title="Foo", aliases=[])
    page_factory("entities", "GRPO-Bar", title="GRPO", aliases=[])
    # Both pages have title or slug 'GRPO' or 'foo' — skip
    fixes = fix_alias_conflicts_yield(tmp_wiki / "wiki")
    # Won't yield because the conflicting alias is title-based on at least one page
    titles_only = [f for f in fixes if f.get("alias") == "grpo"]
    assert titles_only == []


# ── R2 ─────────────────────────────────────────────────────────────────────

def test_r2_links_isolated_source_with_single_referrer(page_factory, tmp_wiki):
    src = page_factory("sources", "2024-03-grpo", body="GRPO paper summary.")
    referrer_body = "GRPO 是 PPO 的简化变体。"
    page_factory("concepts", "GRPO",
                 sources=["2024-03-grpo.md"],
                 body=referrer_body)
    fixes = fix_isolated_sources(tmp_wiki / "wiki")
    assert len(fixes) == 1
    assert fixes[0]["isolated"] == "2024-03-grpo"
    assert fixes[0]["linked_from"] == "GRPO"
    grpo_text = (tmp_wiki / "wiki/concepts/GRPO.md").read_text()
    assert "[[2024-03-grpo]]" in grpo_text


def test_r2_skips_when_two_referrers(page_factory, tmp_wiki):
    page_factory("sources", "2024-03-grpo", body="paper.")
    page_factory("concepts", "GRPO", sources=["2024-03-grpo.md"])
    page_factory("concepts", "PPO", sources=["2024-03-grpo.md"])
    fixes = fix_isolated_sources(tmp_wiki / "wiki")
    assert fixes == []


def test_r2_skips_when_already_linked(page_factory, tmp_wiki):
    page_factory("sources", "2024-03-grpo", body="paper.")
    page_factory("concepts", "GRPO",
                 sources=["2024-03-grpo.md"],
                 body="详情见 [[2024-03-grpo]]")
    fixes = fix_isolated_sources(tmp_wiki / "wiki")
    assert fixes == []


def test_r2_skips_when_high_indegree(page_factory, tmp_wiki):
    page_factory("sources", "2024-03-grpo", body="paper.")
    page_factory("concepts", "GRPO", body="[[2024-03-grpo]]", sources=["2024-03-grpo.md"])
    page_factory("concepts", "DAPO", body="[[2024-03-grpo]]")
    fixes = fix_isolated_sources(tmp_wiki / "wiki")
    # 2 incoming links, no fix
    assert fixes == []


# ── R3 ─────────────────────────────────────────────────────────────────────

def test_r3_adds_year_variant_alias(page_factory, tmp_wiki):
    page_factory("concepts", "GRPO", aliases=[])
    # Create 5 referrers with [[GRPO 2024]]
    for i in range(5):
        page_factory("concepts", f"P{i}", body="see [[GRPO 2024]]")
    fixes = fix_year_variant_aliases(tmp_wiki / "wiki")
    assert len(fixes) == 1
    assert fixes[0]["target"] == "GRPO 2024"
    assert fixes[0]["added_to"] == "GRPO"
    grpo_text = (tmp_wiki / "wiki/concepts/GRPO.md").read_text()
    assert "GRPO 2024" in grpo_text


def test_r3_skips_low_freq(page_factory, tmp_wiki):
    page_factory("concepts", "GRPO", aliases=[])
    for i in range(2):
        page_factory("concepts", f"P{i}", body="see [[GRPO 2024]]")
    fixes = fix_year_variant_aliases(tmp_wiki / "wiki")
    assert fixes == []


def test_r3_skips_non_year_variants(page_factory, tmp_wiki):
    page_factory("concepts", "MMMU", aliases=[])
    for i in range(5):
        page_factory("concepts", f"P{i}", body="see [[MMMU-Pro]]")
    fixes = fix_year_variant_aliases(tmp_wiki / "wiki")
    assert fixes == []


# ── R4 ─────────────────────────────────────────────────────────────────────

def test_r4_normalizes_wikilinks_to_canonical(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation"])
    page_factory("concepts", "Caller", body="使用 [[Distillation]] 训练")
    fixes = fix_normalize_wikilinks(tmp_wiki / "wiki")
    rewritten_pages = [f["page"] for f in fixes]
    assert "Caller" in rewritten_pages
    text = (tmp_wiki / "wiki/concepts/Caller.md").read_text()
    assert "[[蒸馏|Distillation]]" in text
    assert "[[Distillation]]" not in text


def test_r4_skips_already_canonical(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏")
    page_factory("concepts", "Caller", body="使用 [[蒸馏]] 训练")
    fixes = fix_normalize_wikilinks(tmp_wiki / "wiki")
    # No rewrites needed
    assert fixes == []


def test_r4_handles_paren_normalization(page_factory, tmp_wiki):
    page_factory("concepts", "MPO", aliases=["混合偏好优化"])
    page_factory("concepts", "Caller", body="见 [[混合偏好优化（MPO）]]")
    fixes = fix_normalize_wikilinks(tmp_wiki / "wiki")
    text = (tmp_wiki / "wiki/concepts/Caller.md").read_text()
    # Should rewrite to canonical
    assert "[[MPO|" in text


# ── orchestrator ───────────────────────────────────────────────────────────

def test_run_all_returns_lint_compatible_shape(page_factory, tmp_wiki):
    """run_all must produce a fix_summary in the shape lint_report.render_markdown expects."""
    page_factory("concepts", "X")
    result = run_all(tmp_wiki / "wiki")
    assert set(result.keys()) == {
        "alias_conflicts",
        "isolated_sources",
        "promote_year_variants",
        "wikilink_normalize",
    }
    for v in result.values():
        assert "fixed" in v
        assert "details" in v
        assert isinstance(v["fixed"], int)
        assert isinstance(v["details"], list)
        assert v["fixed"] == len(v["details"])
