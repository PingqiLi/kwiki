"""End-to-end test of the ingest helper functions used by ingest/SKILL.md.
We're not running an LLM here — we're verifying the deterministic plumbing."""
import json
from pathlib import Path
from safe_write import write_page
from aliases import build_index, save_cache, rewrite_wikilinks
from citations import ensure_references_section, validate_citations
from graph import build_graph, suggest_unlinked


def test_full_ingest_pipeline(tmp_wiki, page_factory):
    # Pre-existing wiki state
    page_factory("concepts", "PPO", aliases=["Proximal Policy Optimization"])
    page_factory("sources", "2024-03-grpo", body="GRPO source page")

    # Build index BEFORE rewrite (so [[Proximal Policy Optimization]] resolves)
    idx = build_index(tmp_wiki / "wiki")

    # Stage 2 LLM output (mocked): page body with wikilinks and [N] citations
    body_from_llm = """---
title: GRPO
category: concepts
tags: [algorithm, rl]
aliases: [Group Relative Policy Optimization]
sources: [2024-03-grpo.md]
summary: GRPO 用组内归一化代替 PPO 的 critic [1]。
created: 2026-05-07
updated: 2026-05-07
---

GRPO 是 [[Proximal Policy Optimization]] 的简化版本 [1]。
"""

    # Step A: rewrite wikilinks via alias resolution
    body_rewritten, unresolved = rewrite_wikilinks(body_from_llm, idx)
    assert "[[PPO|Proximal Policy Optimization]]" in body_rewritten
    assert unresolved == []

    # Step B: ensure References section (frontmatter has sources, body has [1])
    body_with_refs = ensure_references_section(body_rewritten)
    assert "## References" in body_with_refs
    assert "2024-03-grpo" in body_with_refs

    # Step C: validate citations
    ok, errs = validate_citations(body_with_refs)
    real_errors = [e for e in errs if not e.startswith("WARN:")]
    assert ok, f"citations invalid: {real_errors}"

    # Step D: write via safe_write
    target = tmp_wiki / "wiki/concepts/GRPO.md"
    write_page(target, body_with_refs)
    assert target.exists()

    # Step E: rebuild index, verify GRPO and aliases now resolvable
    new_idx = build_index(tmp_wiki / "wiki")
    save_cache(new_idx)
    assert new_idx.get("grpo") == "GRPO"
    assert new_idx.get("group relative policy optimization") == "GRPO"

    # Step F: rebuild graph, verify edges
    g = build_graph(tmp_wiki / "wiki")
    assert "GRPO" in g["nodes"]
    assert {"src": "GRPO", "dst": "PPO"} in g["edges"]


def test_unresolved_wikilink_is_reported(tmp_wiki, page_factory):
    """If LLM writes a wikilink to a nonexistent page, rewrite reports it."""
    page_factory("concepts", "PPO")
    idx = build_index(tmp_wiki / "wiki")
    body = "GRPO uses [[NonExistentMethod]] technique."
    _, unresolved = rewrite_wikilinks(body, idx)
    assert "NonExistentMethod" in unresolved


def test_citations_fail_when_n_missing_ref(tmp_wiki, page_factory):
    """Pipeline must reject pages where [N] doesn't match References."""
    page_factory("concepts", "PPO")
    body = """---
title: GRPO
sources: [a.md]
---
正文 [1] 和 [3]
"""
    body_with_refs = ensure_references_section(body)
    ok, errs = validate_citations(body_with_refs)
    # Has [1] (matches) but [3] is missing
    assert not ok
    assert any("[3]" in e for e in errs if not e.startswith("WARN:"))
