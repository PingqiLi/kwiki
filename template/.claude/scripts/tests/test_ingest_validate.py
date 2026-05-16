import json
from pathlib import Path
from ingest_validate import validate_stage2, authorized_slugs


def test_authorized_slugs_collects_all_sources():
    s1 = {
        "page_to_create": {"slug": "GRPO"},
        "entities_mentioned": [{"slug": "DeepSeek", "action": "update"}],
        "concepts_covered": [{"slug": "PPO", "action": "update"},
                             {"slug": "KL散度", "action": "create"}],
    }
    auth = authorized_slugs(s1)
    assert auth == {"GRPO", "DeepSeek", "PPO", "KL散度"}


def test_validate_passes_when_pages_match():
    s1 = {
        "page_to_create": {"slug": "GRPO"},
        "entities_mentioned": [],
        "concepts_covered": [{"slug": "PPO", "action": "update"}],
    }
    result = validate_stage2(s1, ["GRPO", "PPO"])
    assert result["ok"] is True
    assert result["unauthorized"] == []
    assert result["missing"] == []


def test_validate_flags_unauthorized():
    s1 = {
        "page_to_create": {"slug": "GRPO"},
        "entities_mentioned": [],
        "concepts_covered": [],
    }
    result = validate_stage2(s1, ["GRPO", "DAPO"])  # DAPO not authorized
    assert result["ok"] is False
    assert "DAPO" in result["unauthorized"]


def test_validate_flags_missing_create():
    s1 = {
        "page_to_create": {"slug": "GRPO"},
        "entities_mentioned": [],
        "concepts_covered": [{"slug": "KL散度", "action": "create"}],
    }
    result = validate_stage2(s1, ["GRPO"])  # KL散度 missing
    assert result["ok"] is False
    assert "KL散度" in result["missing"]


def test_validate_update_not_required_to_write():
    """If Stage 1 says 'update' but Stage 2 found no actual change needed,
    that's not a missing — only 'create' is required."""
    s1 = {
        "page_to_create": {"slug": "GRPO"},
        "entities_mentioned": [{"slug": "DeepSeek", "action": "update"}],
        "concepts_covered": [],
    }
    # Stage 2 only wrote GRPO; chose not to update DeepSeek
    result = validate_stage2(s1, ["GRPO"])
    assert result["ok"] is True


def test_validate_accepts_paths_or_slugs():
    s1 = {"page_to_create": {"slug": "GRPO"}, "entities_mentioned": [], "concepts_covered": []}
    # Path-style input also works
    result = validate_stage2(s1, ["wiki/concepts/GRPO.md"])
    assert result["ok"] is True


def test_promote_stubs_flips_unknown_slug(tmp_wiki, page_factory):
    # No CoT page exists in the tmp wiki
    page_factory("concepts", "GRPO")  # different page
    s1 = {
        "page_to_create": {"slug": "GRPO"},
        "entities_mentioned": [],
        "concepts_covered": [
            {"slug": "CoT", "action": "update", "evidence": "we use CoT prompting"},
        ],
    }
    from ingest_validate import promote_stubs
    # threshold=1 to preserve original "flip mechanism" test intent
    result = promote_stubs(s1, source_slug="2026-04-foo", threshold=1)
    cot_item = result["concepts_covered"][0]
    assert cot_item["action"] == "create"
    assert cot_item["stub"] is True
    assert cot_item["category"] == "concepts"
    assert cot_item["source_slug"] == "2026-04-foo"
    promotions = result["_promotions"]
    assert {"slug": "CoT", "category": "concepts",
            "from": "update", "to": "create+stub"} in promotions


def test_promote_stubs_keeps_existing_canonicals_as_update(tmp_wiki, page_factory):
    page_factory("concepts", "GRPO")
    s1 = {
        "page_to_create": {"slug": "DAPO"},
        "entities_mentioned": [],
        "concepts_covered": [
            {"slug": "GRPO", "action": "update", "evidence": "improves GRPO"},
        ],
    }
    from ingest_validate import promote_stubs
    result = promote_stubs(s1, source_slug="2026-04-foo", threshold=1)
    assert result["concepts_covered"][0]["action"] == "update"
    assert "stub" not in result["concepts_covered"][0]
    assert result["_promotions"] == []


def test_promote_stubs_handles_entities(tmp_wiki, page_factory):
    page_factory("entities", "Qwen3-VL")
    s1 = {
        "page_to_create": {"slug": "Foo"},
        "entities_mentioned": [
            {"slug": "MMStar", "action": "update", "evidence": "evaluated on MMStar"},
        ],
        "concepts_covered": [],
    }
    from ingest_validate import promote_stubs
    result = promote_stubs(s1, source_slug="2026-04-foo", threshold=1)
    mmstar = result["entities_mentioned"][0]
    assert mmstar["action"] == "create"
    assert mmstar["stub"] is True
    assert mmstar["category"] == "entities"


def test_promote_stubs_skips_create_actions(tmp_wiki, page_factory):
    """If Stage 1 already said create, don't add stub flag (Stage 2 should
    have rich content for these)."""
    s1 = {
        "page_to_create": {"slug": "NewConcept"},
        "entities_mentioned": [],
        "concepts_covered": [
            {"slug": "AnotherNew", "action": "create", "evidence": "..."},
        ],
    }
    from ingest_validate import promote_stubs
    result = promote_stubs(s1, source_slug="2026-04-foo", threshold=1)
    item = result["concepts_covered"][0]
    assert item["action"] == "create"
    assert "stub" not in item  # No stub flag — Stage 2 should fully build it
    assert result["_promotions"] == []


# ── Concept-gate (3+ refs) tests ──────────────────────────────────────


def test_promote_stubs_defers_below_threshold(tmp_wiki, page_factory):
    """Single-source forward ref under default threshold=3 → defer, not promote."""
    page_factory("concepts", "GRPO")
    s1 = {
        "page_to_create": {"slug": "DAPO"},
        "entities_mentioned": [],
        "concepts_covered": [
            {"slug": "CoT", "action": "update", "evidence": "uses CoT"},
        ],
    }
    from ingest_validate import promote_stubs
    result = promote_stubs(s1, source_slug="2026-04-a")
    cot = result["concepts_covered"][0]
    assert cot["action"] == "update"  # NOT promoted
    assert "stub" not in cot
    assert result["_promotions"] == []
    assert any(d["slug"] == "CoT" and d["refs"] == ["2026-04-a"] and d["needed"] == 2
               for d in result["_deferred"])


def test_promote_stubs_accumulates_refs_across_calls(tmp_wiki, page_factory):
    """Three ingests of same forward ref from distinct sources → promotion on 3rd."""
    from ingest_validate import promote_stubs
    page_factory("concepts", "GRPO")
    stage1 = lambda src: {
        "page_to_create": {"slug": src},  # different page each time
        "entities_mentioned": [],
        "concepts_covered": [{"slug": "CoT", "action": "update", "evidence": f"in {src}"}],
    }
    r1 = promote_stubs(stage1("2026-04-a"), source_slug="2026-04-a")
    r2 = promote_stubs(stage1("2026-04-b"), source_slug="2026-04-b")
    r3 = promote_stubs(stage1("2026-04-c"), source_slug="2026-04-c")
    assert r1["_promotions"] == [] and r1["_deferred"][0]["refs"] == ["2026-04-a"]
    assert r2["_promotions"] == [] and r2["_deferred"][0]["refs"] == ["2026-04-a", "2026-04-b"]
    # 3rd call crosses threshold
    assert r3["_deferred"] == []
    assert r3["concepts_covered"][0]["action"] == "create"
    assert r3["concepts_covered"][0]["stub"] is True
    assert r3["_promotions"][0]["slug"] == "CoT"


def test_promote_stubs_dedups_same_source(tmp_wiki, page_factory):
    """Same source referencing the slug twice (e.g., re-ingest) counts as 1."""
    from ingest_validate import promote_stubs
    page_factory("concepts", "GRPO")
    s1 = {
        "page_to_create": {"slug": "PageA"},
        "entities_mentioned": [],
        "concepts_covered": [{"slug": "CoT", "action": "update", "evidence": "..."}],
    }
    promote_stubs(s1, source_slug="2026-04-a")
    # Re-ingest same source — should not increment
    s1b = {
        "page_to_create": {"slug": "PageA"},
        "entities_mentioned": [],
        "concepts_covered": [{"slug": "CoT", "action": "update", "evidence": "..."}],
    }
    r2 = promote_stubs(s1b, source_slug="2026-04-a")
    assert r2["_deferred"][0]["refs"] == ["2026-04-a"]
    assert r2["_promotions"] == []


def test_promote_stubs_clears_forward_ref_when_page_directly_created(tmp_wiki, page_factory):
    """If Stage 1's page_to_create.slug matches a tracked forward ref,
    drop it from the index — it's no longer a forward ref."""
    from ingest_validate import promote_stubs
    page_factory("concepts", "GRPO")
    # First, accrue a couple of forward refs for CoT
    s1a = {
        "page_to_create": {"slug": "A"},
        "entities_mentioned": [],
        "concepts_covered": [{"slug": "CoT", "action": "update", "evidence": "..."}],
    }
    promote_stubs(s1a, source_slug="2026-04-a")
    # Now an ingest directly creates the CoT page
    s1b = {
        "page_to_create": {"slug": "CoT"},  # this IS the CoT page
        "entities_mentioned": [],
        "concepts_covered": [],
    }
    promote_stubs(s1b, source_slug="2026-04-b")
    # Verify forward_refs no longer tracks CoT
    import json
    refs = json.loads((tmp_wiki / ".forward_refs.json").read_text())
    assert "CoT" not in refs
