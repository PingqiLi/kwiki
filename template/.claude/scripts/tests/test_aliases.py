from pathlib import Path
from aliases import build_index, resolve, rewrite_wikilinks, normalize_alias_key, find_alias_conflicts


def test_index_includes_title_and_aliases(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation", "KD"])
    page_factory("concepts", "PPO", aliases=["Proximal Policy Optimization"])
    idx = build_index(tmp_wiki / "wiki")
    assert idx["蒸馏"] == "蒸馏"
    assert idx["distillation"] == "蒸馏"
    assert idx["kd"] == "蒸馏"
    assert idx["ppo"] == "PPO"
    assert idx["proximal policy optimization"] == "PPO"


def test_index_handles_filename_when_no_title(page_factory, tmp_wiki):
    page_factory("concepts", "GRPO")
    idx = build_index(tmp_wiki / "wiki")
    assert idx["grpo"] == "GRPO"


def test_rewrite_uses_canonical_with_display(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation", "KD"])
    idx = build_index(tmp_wiki / "wiki")
    text = "用 [[Distillation]] 训练，又称 [[KD]]。原文 [[蒸馏]] 不变。"
    out, unresolved = rewrite_wikilinks(text, idx)
    assert "[[蒸馏|Distillation]]" in out
    assert "[[蒸馏|KD]]" in out
    assert "[[蒸馏]]" in out  # canonical form unchanged
    assert "[[Distillation]]" not in out
    assert unresolved == []


def test_rewrite_preserves_existing_pipe_syntax(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation"])
    idx = build_index(tmp_wiki / "wiki")
    text = "[[Distillation|蒸馏方法]] 是关键技术"
    out, _ = rewrite_wikilinks(text, idx)
    assert "[[蒸馏|蒸馏方法]]" in out


def test_rewrite_reports_unresolved(page_factory, tmp_wiki):
    page_factory("concepts", "PPO")
    idx = build_index(tmp_wiki / "wiki")
    text = "[[PPO]] 和 [[NeverHeardOf]]"
    _, unresolved = rewrite_wikilinks(text, idx)
    assert "NeverHeardOf" in unresolved
    assert "PPO" not in unresolved


def test_build_against_real_wiki():
    """Smoke test against the actual wiki/. Must not crash on any page."""
    real_wiki = Path("/Users/patrick/Documents/wiki/wiki")
    if not real_wiki.exists():
        return  # skip when running outside wiki
    idx = build_index(real_wiki)
    assert len(idx) > 100, f"Expected >100 aliases, got {len(idx)}"
    # Known canonical slugs (case-insensitive lookup)
    assert idx.get("grpo") == "GRPO"
    assert idx.get("ppo") == "PPO"


# ── New tests for normalize + conflicts (Task R1) ──────────────────


def test_normalize_strips_full_width_parens(page_factory, tmp_wiki):
    page_factory("concepts", "MPO", aliases=["混合偏好优化"])
    idx = build_index(tmp_wiki / "wiki")
    # Full-width parens with content should resolve to MPO via paren-strip
    assert resolve("混合偏好优化（MPO）", idx) == "MPO"
    # Inside extraction also works
    assert resolve("MoE（混合专家）", idx) is None  # no MoE page yet


def test_normalize_dash_and_space_collapse(page_factory, tmp_wiki):
    page_factory("concepts", "CoT", aliases=["chain-of-thought"])
    idx = build_index(tmp_wiki / "wiki")
    # Same exact form
    assert resolve("chain-of-thought", idx) == "CoT"
    # Whitespace variant should resolve via aggressive normalize
    assert resolve("chain of thought", idx) == "CoT"
    # CamelCase variant
    assert resolve("ChainOfThought", idx) == "CoT"


def test_normalize_full_width_to_half_width(page_factory, tmp_wiki):
    page_factory("concepts", "PPO", aliases=["Proximal Policy Optimization"])
    idx = build_index(tmp_wiki / "wiki")
    # Full-width letters
    assert resolve("ＰＰＯ", idx) == "PPO"


def test_resolve_exact_match_takes_priority(page_factory, tmp_wiki):
    """Exact match should win even when normalized version would match different page."""
    page_factory("concepts", "RL", aliases=[])
    page_factory("concepts", "rl-algorithms", aliases=[])
    idx = build_index(tmp_wiki / "wiki")
    # 'RL' lowercase should hit RL page exactly, not rl-algorithms
    assert resolve("RL", idx) == "RL"
    assert resolve("rl", idx) == "RL"


def test_find_alias_conflicts_detects_mutual_claim(page_factory, tmp_wiki):
    """Two pages mutually claiming each other's title as their alias is a conflict."""
    page_factory("entities", "THUDM", aliases=["智谱AI"])
    page_factory("entities", "智谱AI", aliases=["THUDM"])
    conflicts = find_alias_conflicts(tmp_wiki / "wiki")
    aliases_in_conflict = {c["alias"] for c in conflicts}
    assert "thudm" in aliases_in_conflict
    assert "智谱ai" in aliases_in_conflict


def test_find_alias_conflicts_ignores_unique_aliases(page_factory, tmp_wiki):
    page_factory("concepts", "PPO", aliases=["Proximal Policy Optimization"])
    page_factory("concepts", "GRPO", aliases=["Group Relative Policy Optimization"])
    conflicts = find_alias_conflicts(tmp_wiki / "wiki")
    assert conflicts == []


def test_find_alias_conflicts_skips_self_filename(page_factory, tmp_wiki):
    """If page X has alias 'X' (matching its own slug), that's not a conflict."""
    page_factory("concepts", "PPO")  # title=PPO, no aliases
    conflicts = find_alias_conflicts(tmp_wiki / "wiki")
    # No conflict expected: only PPO claims 'ppo'
    assert all(c["alias"] != "ppo" for c in conflicts)


def test_rewrite_uses_normalize(page_factory, tmp_wiki):
    """rewrite_wikilinks should benefit from new normalize tiers."""
    page_factory("concepts", "MPO", aliases=["混合偏好优化"])
    idx = build_index(tmp_wiki / "wiki")
    text = "见 [[混合偏好优化（MPO）]] 算法"
    out, unresolved = rewrite_wikilinks(text, idx)
    # Should resolve via paren-strip, rewrite to MPO with display preserved
    assert "[[MPO|混合偏好优化（MPO）]]" in out or "[[MPO|" in out
    assert unresolved == []
