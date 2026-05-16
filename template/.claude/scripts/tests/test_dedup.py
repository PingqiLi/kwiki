import json
from dedup import (
    detect_candidates, load_not_duplicates, save_not_duplicate,
    merge_pages,
)


def test_detect_via_alias_overlap(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation"])
    page_factory("concepts", "Distillation", aliases=["蒸馏方法"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("Distillation", "蒸馏") in pairs


def test_detect_via_shared_sources_high_overlap(page_factory, tmp_wiki):
    page_factory("concepts", "PRM", sources=["paper1.md", "paper2.md"])
    page_factory("concepts", "过程奖励模型", sources=["paper1.md", "paper2.md"])
    cands = detect_candidates(tmp_wiki / "wiki", source_overlap_threshold=0.8)
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("PRM", "过程奖励模型") in pairs


def test_detect_skips_not_duplicates(page_factory, tmp_wiki):
    page_factory("concepts", "X", aliases=["Y"])
    page_factory("concepts", "Y", aliases=["X"])
    (tmp_wiki / ".not_duplicates.json").write_text(
        json.dumps([sorted(["X", "Y"])])
    )
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("X", "Y") not in pairs


def test_load_not_duplicates_returns_set_of_tuples(tmp_wiki):
    (tmp_wiki / ".not_duplicates.json").write_text(
        json.dumps([["A", "B"], ["C", "D"]])
    )
    nd = load_not_duplicates()
    assert ("A", "B") in nd
    assert ("C", "D") in nd


def test_save_not_duplicate_persists(tmp_wiki):
    save_not_duplicate("foo", "bar")
    nd = load_not_duplicates()
    assert ("bar", "foo") in nd


def test_detect_only_within_same_category(page_factory, tmp_wiki):
    """A concept and an entity with shared sources should NOT be paired."""
    page_factory("concepts", "X", sources=["a.md", "b.md"])
    page_factory("entities", "X-Entity", sources=["a.md", "b.md"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("X", "X-Entity") not in pairs


def test_merge_unions_frontmatter_arrays(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["KD"], sources=["a.md"], tags=["rl"])
    page_factory("concepts", "Distillation", aliases=["DK"], sources=["b.md"], tags=["llm"])
    merge_pages(
        canonical="蒸馏", deprecated="Distillation",
        wiki_root=tmp_wiki / "wiki",
    )
    canonical_path = tmp_wiki / "wiki/concepts/蒸馏.md"
    content = canonical_path.read_text()
    assert "Distillation" in content  # added as alias
    assert "KD" in content
    assert "DK" in content
    assert "a.md" in content
    assert "b.md" in content
    assert not (tmp_wiki / "wiki/concepts/Distillation.md").exists()
    # Backup snapshot exists
    assert (tmp_wiki / ".wiki-history").exists()


def test_merge_rewrites_wikilinks_across_wiki(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=[])
    page_factory("concepts", "Distillation", aliases=[])
    page_factory("concepts", "PPO", body="使用 [[Distillation]] 训练")
    page_factory("entities", "Qwen", body="Built on [[Distillation]]")
    merge_pages(canonical="蒸馏", deprecated="Distillation",
                wiki_root=tmp_wiki / "wiki")
    ppo_text = (tmp_wiki / "wiki/concepts/PPO.md").read_text()
    qwen_text = (tmp_wiki / "wiki/entities/Qwen.md").read_text()
    assert "[[蒸馏|Distillation]]" in ppo_text
    assert "[[蒸馏|Distillation]]" in qwen_text
    assert "[[Distillation]]" not in ppo_text
    assert "[[Distillation]]" not in qwen_text


# ── New tests for R3: type filter, IDF, mutual link veto ──────────────────

def test_skip_type_incompatible_team_vs_model(page_factory, tmp_wiki):
    page_factory("entities", "NVIDIA", sources=["a.md", "b.md"], tags=["team"])
    page_factory("entities", "Megatron-Bridge", sources=["a.md", "b.md"], tags=["framework"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("Megatron-Bridge", "NVIDIA") not in pairs


def test_skip_type_incompatible_benchmark_vs_model(page_factory, tmp_wiki):
    page_factory("entities", "MMLU", sources=["a.md", "b.md"], tags=["benchmark"])
    page_factory("entities", "GPT-4", sources=["a.md", "b.md"], tags=["model"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("GPT-4", "MMLU") not in pairs


def test_skip_when_pages_link_to_each_other(page_factory, tmp_wiki):
    """Two concept pages sharing sources but linked → not a duplicate."""
    page_factory("concepts", "GRPO", sources=["a.md", "b.md"],
                 body="改进自 [[PPO]]")
    page_factory("concepts", "PPO", sources=["a.md", "b.md"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("GRPO", "PPO") not in pairs


def test_skip_when_only_one_source(page_factory, tmp_wiki):
    """source_overlap should not fire if either page has only 1 source."""
    page_factory("concepts", "蒸馏", sources=["only.md"])
    page_factory("concepts", "冷启动数据", sources=["only.md"])
    cands = detect_candidates(tmp_wiki / "wiki")
    # Should NOT report dedup since min_sources=2
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("冷启动数据", "蒸馏") not in pairs


def test_idf_dampens_popular_sources(page_factory, tmp_wiki):
    """A source shared by many pages contributes less to overlap than a rarely-shared source."""
    # Popular paper shared by 5 pages
    for slug in ["A", "B", "C", "D", "E"]:
        page_factory("concepts", slug, sources=["popular.md", f"unique-{slug}.md"])
    # A and B share 1 popular + each has 1 unique → IDF Jaccard low
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs_with_idf = [c for c in cands
                       if tuple(sorted([c["a"], c["b"]])) == ("A", "B")]
    # Expect either no flag or medium confidence (not high)
    if pairs_with_idf:
        assert pairs_with_idf[0]["confidence"] != "high", \
            f"Popular-source pair flagged high: {pairs_with_idf[0]}"


def test_alias_overlap_still_high_confidence(page_factory, tmp_wiki):
    """Even with new filters, alias overlap should still be high confidence."""
    page_factory("concepts", "蒸馏", aliases=["Distillation"], tags=["algorithm"])
    page_factory("concepts", "Distillation", aliases=["蒸馏"], tags=["algorithm"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [(c["a"], c["b"], c["confidence"]) for c in cands]
    matching = [p for p in pairs if {p[0], p[1]} == {"蒸馏", "Distillation"}]
    assert matching, "alias_overlap candidate missing"
    assert matching[0][2] == "high"


def test_dedup_still_finds_real_duplicate(page_factory, tmp_wiki):
    """Sanity: two pages with identical 3-source set, no mutual link, same tags → still flagged."""
    page_factory("concepts", "PRM", sources=["p1.md", "p2.md", "p3.md"],
                 tags=["algorithm"])
    page_factory("concepts", "过程奖励模型", sources=["p1.md", "p2.md", "p3.md"],
                 tags=["algorithm"])
    cands = detect_candidates(tmp_wiki / "wiki")
    pairs = [tuple(sorted([c["a"], c["b"]])) for c in cands]
    assert ("PRM", "过程奖励模型") in pairs


def test_merge_records_deleted_slug(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["KD"])
    page_factory("concepts", "Distillation", aliases=[])
    merge_pages(canonical="蒸馏", deprecated="Distillation",
                wiki_root=tmp_wiki / "wiki")
    from dedup import load_deleted_slugs
    deleted = load_deleted_slugs()
    assert "Distillation" in deleted
    assert deleted["Distillation"]["canonical"] == "蒸馏"
    assert deleted["Distillation"]["reason"] == "merged"
    assert "deleted_at" in deleted["Distillation"]


def test_load_deleted_slugs_empty_when_no_file(tmp_wiki):
    from dedup import load_deleted_slugs
    assert load_deleted_slugs() == {}
