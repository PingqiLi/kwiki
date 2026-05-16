"""Citation helpers: build a References section from frontmatter sources;
validate that body [N] markers correspond to References entries."""
from __future__ import annotations
import re
from pathlib import Path
from aliases import _parse_frontmatter

CITATION_RE = re.compile(r"\[(\d+)\]")
REFERENCES_HEADING = "## References"


def build_references(sources: list[str], wiki_root: str | Path = "wiki") -> str:
    """sources is a list of filenames in wiki/sources/. Build a numbered list."""
    lines = [REFERENCES_HEADING]
    for i, src in enumerate(sources, 1):
        slug = src.replace(".md", "")
        lines.append(f"{i}. [{slug}](../sources/{slug}.md)")
    return "\n".join(lines) + "\n"


def validate_citations(content: str) -> tuple[bool, list[str]]:
    """Check that every [N] in body has a matching References entry.

    Returns (is_valid, errors_and_warnings).
    Warnings are prefixed 'WARN:' and do not affect is_valid.
    """
    if REFERENCES_HEADING not in content:
        body, refs = content, ""
    else:
        body, _, refs = content.partition(REFERENCES_HEADING)
    used = set(int(m.group(1)) for m in CITATION_RE.finditer(body))
    declared = set(int(m.group(1)) for m in re.finditer(r"^(\d+)\.", refs, re.M))
    errors: list[str] = []
    for n in sorted(used - declared):
        errors.append(f"[{n}] referenced in body but missing in References")
    for n in sorted(declared - used):
        errors.append(f"WARN: [{n}] declared but unused")
    has_error = any(not e.startswith("WARN:") for e in errors)
    return not has_error, errors


def ensure_references_section(content: str) -> str:
    """If content has frontmatter sources: but no References section, append one."""
    if REFERENCES_HEADING in content:
        return content
    meta = _parse_frontmatter(content)
    sources = meta.get("sources", [])
    if not sources:
        return content
    refs = build_references(sources)
    return content.rstrip() + "\n\n" + refs


def _cli():
    import argparse, sys, json
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate-stdin")
    sub.add_parser("ensure-stdin")
    a = p.parse_args()
    content = sys.stdin.read()
    if a.cmd == "validate-stdin":
        ok, errs = validate_citations(content)
        print(json.dumps({"ok": ok, "errors": errs}, ensure_ascii=False))
        sys.exit(0 if ok else 1)
    elif a.cmd == "ensure-stdin":
        sys.stdout.write(ensure_references_section(content))


if __name__ == "__main__":
    _cli()
