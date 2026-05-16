"""Stage 1 → Stage 2 contract validation for /ingest.

After Stage 2 writes pages, verify the slugs of newly-created pages
match the slugs Stage 1's JSON authorized. Prevents LLM from quietly
creating pages Stage 1 didn't analyze.

Also: promote-stubs implements the **concept gate** (3+ source refs required
before a forward-referenced concept/entity is promoted to a stub page).
Tracks pending refs in .forward_refs.json at project root.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from aliases import resolve  # noqa: E402

FORWARD_REFS_PATH = Path(".forward_refs.json")
DEFAULT_PROMOTE_THRESHOLD = 3


def _load_forward_refs(path: Path = FORWARD_REFS_PATH) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_forward_refs(data: dict, path: Path = FORWARD_REFS_PATH) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def authorized_slugs(stage1_json: dict) -> set[str]:
    """Return the set of slugs Stage 1 authorized to be created OR updated."""
    slugs: set[str] = set()
    p = stage1_json.get("page_to_create") or {}
    if s := p.get("slug"):
        slugs.add(s)
    for key in ("entities_mentioned", "concepts_covered"):
        for item in stage1_json.get(key, []) or []:
            if s := item.get("slug"):
                slugs.add(s)
    return slugs


def validate_stage2(stage1_json: dict, generated_pages: list[str]) -> dict:
    """Return {ok: bool, unauthorized: [...], missing: [...]}.
    `generated_pages` is a list of slugs (or paths/filenames) Stage 2 actually wrote/updated.
    `unauthorized` = generated but not in stage1.
    `missing` = stage1-authorized create-actions that didn't get written.
    """
    auth = authorized_slugs(stage1_json)
    actual: set[str] = set()
    for p in generated_pages:
        slug = Path(p).stem if "/" in p or p.endswith(".md") else p
        actual.add(slug)
    unauthorized = sorted(actual - auth)
    # `missing` only flags create actions, not updates (an "update" that
    # decided no changes were needed doesn't have to write a file).
    missing: list[str] = []
    p = stage1_json.get("page_to_create") or {}
    if (s := p.get("slug")) and s not in actual:
        missing.append(s)
    for key in ("entities_mentioned", "concepts_covered"):
        for item in stage1_json.get(key, []) or []:
            if item.get("action") == "create" and item.get("slug") not in actual:
                missing.append(item["slug"])
    return {
        "ok": not unauthorized and not missing,
        "unauthorized": unauthorized,
        "missing": sorted(set(missing)),
    }


def promote_stubs(
    stage1_json: dict,
    source_slug: str,
    threshold: int = DEFAULT_PROMOTE_THRESHOLD,
    refs_path: Path = FORWARD_REFS_PATH,
) -> dict:
    """Promote forward refs to stub pages only after `threshold` distinct sources
    have referenced the slug. Below threshold, the ref is recorded in
    .forward_refs.json and the Stage 1 item stays as `action: update`.

    Why threshold? Article-2 (knowledge wiki best practices) recommends a
    concept gate to avoid low-value stub accumulation. Default 3 matches
    "3+ entity references" guidance.

    Mutates stage1_json AND returns it. Side-effect: writes refs_path.

    For promoted items, adds:
      - item["action"] = "create"
      - item["stub"] = True
      - item["category"] = "entities" or "concepts"
      - item["source_slug"] = source_slug
    For deferred items, item stays unchanged (still "update"); recorded in
    stage1_json["_deferred"].

    stage1_json output fields:
      - "_promotions": list of {slug, category, from, to} that crossed threshold
      - "_deferred":   list of {slug, category, refs, needed} still under threshold
    """
    forward_refs = _load_forward_refs(refs_path)
    promotions: list[dict] = []
    deferred: list[dict] = []

    # If page_to_create is itself a previously-tracked forward ref,
    # clear it — the page is no longer a forward ref.
    p = stage1_json.get("page_to_create") or {}
    main_slug = p.get("slug")
    if main_slug and main_slug in forward_refs:
        del forward_refs[main_slug]

    for key, default_category in [
        ("entities_mentioned", "entities"),
        ("concepts_covered", "concepts"),
    ]:
        for item in stage1_json.get(key, []) or []:
            if item.get("action") != "update":
                continue
            slug = item.get("slug")
            if not slug:
                continue
            if resolve(slug) is not None:
                continue  # canonical exists; keep as update

            # Record this source ref (dedup on source_slug)
            entry = forward_refs.setdefault(
                slug, {"refs": [], "category": default_category}
            )
            if source_slug not in entry["refs"]:
                entry["refs"].append(source_slug)

            if len(entry["refs"]) >= threshold:
                # Crossed threshold — promote to stub
                item["action"] = "create"
                item["stub"] = True
                item.setdefault("category", default_category)
                item["source_slug"] = source_slug
                promotions.append({
                    "slug": slug,
                    "category": item["category"],
                    "from": "update",
                    "to": "create+stub",
                })
                del forward_refs[slug]
            else:
                deferred.append({
                    "slug": slug,
                    "category": default_category,
                    "refs": list(entry["refs"]),
                    "needed": threshold - len(entry["refs"]),
                })

    _save_forward_refs(forward_refs, refs_path)
    stage1_json["_promotions"] = promotions
    stage1_json["_deferred"] = deferred
    return stage1_json


def _cli():
    """CLI with subcommands:
      validate-stage2  --stage1 <path> --pages <csv|@file>
      promote-stubs    --stage1 <path> --source-slug <slug>
    """
    import argparse
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")

    # validate-stage2 subcommand (existing behaviour)
    vs = sub.add_parser("validate-stage2")
    vs.add_argument("--stage1", required=True, help="path to stage1 JSON")
    vs.add_argument("--pages", required=True, help="csv list of slugs/paths, or @file with one per line")

    # promote-stubs subcommand (new)
    ps = sub.add_parser("promote-stubs")
    ps.add_argument("--stage1", required=True)
    ps.add_argument("--source-slug", required=True)
    ps.add_argument("--threshold", type=int, default=DEFAULT_PROMOTE_THRESHOLD,
                    help="min distinct source refs before promotion (default 3)")

    # Backwards-compat: if no subcommand given but --stage1 + --pages are present,
    # treat as validate-stage2.
    known, _ = parser.parse_known_args()
    if known.cmd is None:
        # Fall back to legacy flat-args mode
        legacy = argparse.ArgumentParser()
        legacy.add_argument("--stage1", required=True)
        legacy.add_argument("--pages", required=True)
        a = legacy.parse_args()
        a.cmd = "validate-stage2"
    else:
        a = parser.parse_args()

    if a.cmd == "validate-stage2":
        stage1 = json.loads(Path(a.stage1).read_text(encoding="utf-8"))
        if a.pages.startswith("@"):
            pages = [line.strip() for line in Path(a.pages[1:]).read_text(encoding="utf-8").splitlines() if line.strip()]
        else:
            pages = [s.strip() for s in a.pages.split(",") if s.strip()]
        result = validate_stage2(stage1, pages)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result["ok"] else 1)
    elif a.cmd == "promote-stubs":
        s1 = json.loads(Path(a.stage1).read_text(encoding="utf-8"))
        augmented = promote_stubs(s1, a.source_slug, threshold=a.threshold)
        print(json.dumps(augmented, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _cli()
