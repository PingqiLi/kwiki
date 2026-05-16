"""Integration test for /query helper functions.
Verifies the deterministic plumbing without invoking an LLM."""
from aliases import build_index, resolve
from graph import build_graph, score_relevance, neighbors
from coverage import classify_query, coverage_status, should_trigger_synthesis


def test_query_finds_via_alias(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation", "KD"])
    idx = build_index(tmp_wiki / "wiki")
    # User asks in English; canonical is Chinese
    canonical = resolve("Distillation", idx)
    assert canonical == "蒸馏"
    # Lowercase should also work
    assert resolve("kd", idx) == "蒸馏"


def test_query_expands_neighbors(page_factory, tmp_wiki):
    page_factory("concepts", "GRPO", body="[[PPO]] [[KL散度]]")
    page_factory("concepts", "PPO", body="[[KL散度]]")
    page_factory("concepts", "KL散度")
    g = build_graph(tmp_wiki / "wiki")
    # 1-hop from GRPO
    nb = neighbors(g, "GRPO", depth=1)
    assert nb == {"PPO", "KL散度"}
    # 2-hop from KL散度 reaches GRPO via PPO (and directly)
    nb2 = neighbors(g, "KL散度", depth=2)
    assert "GRPO" in nb2
    assert "PPO" in nb2


def test_query_classifier_drives_synthesis_decision_lookup():
    qt = classify_query("什么是 GRPO?")
    cov = coverage_status([0.92])
    assert qt == "lookup"
    assert cov == "full"
    assert should_trigger_synthesis(qt, cov, 1, False) is False


def test_query_classifier_drives_synthesis_decision_comparison():
    qt = classify_query("PPO 和 GRPO 的区别？")
    cov = coverage_status([0.9, 0.85])
    assert qt == "comparison"
    assert cov == "full"
    assert should_trigger_synthesis(qt, cov, 2, False) is True


def test_query_gap_triggers_research_branch():
    """If wiki has no high-relevance hits, coverage is gap."""
    qt = classify_query("Group Sequence Reasoning 是什么？")
    # All scores low or empty
    cov = coverage_status([0.3, 0.2])
    assert cov == "gap"
    # When user agrees to web research (web_research_done=True), synthesis triggers
    assert should_trigger_synthesis(qt, cov, 0, True) is True


def test_query_score_relevance_uses_aliases(page_factory, tmp_wiki):
    """Two pages linked via an alias should score as direct neighbors."""
    page_factory("concepts", "蒸馏", aliases=["Distillation"])
    page_factory("concepts", "GRPO", body="使用 [[Distillation]] 训练")
    g = build_graph(tmp_wiki / "wiki")
    # The wikilink [[Distillation]] resolves to 蒸馏, so GRPO->蒸馏 is a direct edge
    score = score_relevance(g, "GRPO", "蒸馏")
    assert score >= 3.0  # direct edge weight
