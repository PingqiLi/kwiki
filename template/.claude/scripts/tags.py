"""Tag taxonomy for wiki frontmatter.

The TAXONOMY is the canonical set of tag values, organized by 类 (kind).
Pages may use multiple tags; ingest is responsible for mapping LLM-
proposed tags to this vocabulary. Lint surfaces drift (off-taxonomy tags).
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

# Three top-level kinds. Each has a flat set of canonical tag values.
TAXONOMY: dict[str, set[str]] = {
    "org": {
        # Pages that name organizations: companies, labs, research groups, teams
        "company", "team", "institution", "lab", "research-group", "open-source",
        "frontier-lab",
    },
    "artifact": {
        # Pages that name concrete artifacts produced by orgs
        "model", "frontier-model", "framework", "tool", "infrastructure",
        "benchmark", "dataset", "library",
    },
    "method": {
        # Concept pages: algorithms, training paradigms, research themes
        "algorithm", "policy-gradient", "training-paradigm", "alignment",
        "evaluation", "process-reward-model", "reasoning", "agentic",
        "tool-use", "rlhf", "rl", "sft", "moe", "long-context",
        "multimodal", "vision-language", "vlm", "mllm",
        "reward", "math", "code", "rl4llm",
    },
    "topic": {
        # Cross-cutting topical tags (region, era, paper venue, etc.)
        "china", "english", "open-weights", "closed-weights",
        "preprint", "published", "blogpost", "deprecated",
    },
}


def all_tags() -> set[str]:
    """Flat set of all canonical tag values."""
    out: set[str] = set()
    for v in TAXONOMY.values():
        out |= v
    return out


def validate_tags(page_tags: list[str]) -> dict:
    """Return {ok: bool, unknown: [...]} for a page's tag list."""
    canonical = all_tags()
    unknown = sorted(t for t in page_tags if t.lower() not in canonical)
    return {"ok": not unknown, "unknown": unknown}


def _cli():
    """CLI: scan wiki/ and report tag drift across all pages."""
    import json, argparse
    sys.path.insert(0, str(Path(__file__).parent))
    from aliases import _parse_frontmatter
    p = argparse.ArgumentParser()
    p.add_argument("--list", action="store_true", help="print taxonomy")
    a = p.parse_args()
    if a.list:
        out = {kind: sorted(v) for kind, v in TAXONOMY.items()}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    drift: list[dict] = []
    for md in Path("wiki").rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        meta = _parse_frontmatter(md.read_text(encoding="utf-8"))
        tags = [str(t) for t in meta.get("tags", []) or []]
        result = validate_tags(tags)
        if not result["ok"]:
            drift.append({"page": md.stem, "unknown_tags": result["unknown"]})
    print(json.dumps({"drift": drift, "total": len(drift)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
