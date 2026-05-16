from tags import TAXONOMY, all_tags, validate_tags


def test_all_tags_is_union_of_taxonomy():
    expected = set()
    for v in TAXONOMY.values():
        expected |= v
    assert all_tags() == expected


def test_validate_passes_when_all_known():
    result = validate_tags(["model", "rl4llm", "frontier-model"])
    assert result["ok"] is True
    assert result["unknown"] == []


def test_validate_flags_unknown():
    result = validate_tags(["model", "made-up-tag", "ALGORITHM"])
    # Case-insensitive, so ALGORITHM is fine; made-up-tag is unknown
    assert result["ok"] is False
    assert "made-up-tag" in result["unknown"]


def test_validate_handles_empty():
    result = validate_tags([])
    assert result["ok"] is True
