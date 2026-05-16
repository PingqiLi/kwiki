from citations import build_references, validate_citations, ensure_references_section


def test_build_references_from_sources():
    sources = ["2024-03-grpo-deepseek.md", "2025-01-deepseek-r1.md"]
    refs = build_references(sources, wiki_root="wiki")
    assert "## References\n" in refs
    assert "1. [2024-03-grpo-deepseek]" in refs and "2. [2025-01-deepseek-r1]" in refs
    assert "2024-03-grpo-deepseek" in refs


def test_validate_passes_when_all_n_have_refs():
    body = "GRPO 是 [1] 提出的 [2]。"
    refs = "## References\n1. [a](a.md)\n2. [b](b.md)\n"
    ok, errs = validate_citations(body + refs)
    assert ok
    real_errors = [e for e in errs if not e.startswith("WARN:")]
    assert real_errors == []


def test_validate_fails_when_n_missing_ref():
    body = "GRPO 是 [1] 提出的 [3]。"
    refs = "## References\n1. [a](a.md)\n"
    ok, errs = validate_citations(body + refs)
    assert not ok
    assert any("[3]" in e and not e.startswith("WARN:") for e in errs)


def test_validate_warns_unused_ref():
    body = "GRPO 是 [1] 提出的。"
    refs = "## References\n1. [a](a.md)\n2. [unused](b.md)\n"
    ok, errs = validate_citations(body + refs)
    assert ok  # WARN doesn't break validity
    assert any("WARN" in e and "[2]" in e for e in errs)


def test_ensure_section_appends_when_missing():
    content = "---\nsources: [a.md]\n---\n正文 [1]"
    out = ensure_references_section(content)
    assert "## References" in out
    assert "[1]" in out


def test_ensure_section_idempotent():
    content = "---\nsources: [a.md]\n---\n正文 [1]\n\n## References\n1. [a](a.md)\n"
    out = ensure_references_section(content)
    # Should not duplicate the References section
    assert out.count("## References") == 1


def test_ensure_section_skips_when_no_sources():
    content = "---\ntitle: X\n---\nbody"
    out = ensure_references_section(content)
    assert "## References" not in out
