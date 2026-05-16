# kwiki — Skill-driven Wiki Template

**Date:** 2026-05-16
**Status:** Approved (brainstorming → implementation)

## Goal

Extract the generic wiki-building skills and scripts currently embedded in `~/Documents/aiwiki` into a standalone, reusable template project named **kwiki**. A user can clone kwiki, run `kwiki init <path>` to scaffold a new wiki anywhere on disk, open an agent session in it, and immediately have working `/ingest`, `/add`, `/query`, `/lint`, `/retry` workflows. Existing wiki directories can be tracked via `kwiki register <path>`.

The template is **domain-agnostic** by construction: the wiki theme (RL4LLM, biology, infra, personal notes) is decided by the user the first time they open a session in the new wiki and fill in the `<FILL_ME>` placeholders in `CLAUDE.md`.

The template ships layouts for **two agent platforms** in v1: Claude Code (`.claude/`) and OpenAI Codex (`.agents/skills/` + `AGENTS.md`). Skill content is duplicated, not symlinked, to remain Windows-safe and obvious.

## Non-goals

- Migrating `~/Documents/aiwiki` itself to the new template. aiwiki keeps its domain-loaded CLAUDE.md and its current `raw/01-papers/…` layout. A migration path can be a future task.
- Cross-version sync: there is no `kwiki sync` command. After `init`, the new wiki is an independent copy; upstream kwiki updates do not propagate.
- Support for Gemini CLI or Copilot CLI in v1.

## Repository Layout

```
~/Projects/kwiki/
├── README.md
├── LICENSE                       # MIT
├── bin/kwiki                     # Bash CLI (single file, stdlib + jq)
├── install.sh                    # Symlinks bin/kwiki → ~/.local/bin/kwiki
├── template/                     # Verbatim copied by `kwiki init`
│   ├── CLAUDE.md
│   ├── AGENTS.md
│   ├── pyproject.toml
│   ├── .gitignore
│   ├── .claude/
│   │   ├── settings.local.json
│   │   ├── commands/
│   │   │   ├── ingest.md
│   │   │   ├── add.md
│   │   │   ├── query.md
│   │   │   ├── lint.md
│   │   │   ├── retry.md
│   │   │   ├── clip.md
│   │   │   ├── batch.md
│   │   │   └── batchclip.md
│   │   ├── agents/
│   │   ├── skills/
│   │   │   ├── ingest/SKILL.md
│   │   │   ├── add/SKILL.md
│   │   │   ├── clip/SKILL.md
│   │   │   ├── query/SKILL.md
│   │   │   ├── lint/SKILL.md
│   │   │   ├── retry/SKILL.md
│   │   │   ├── batch/SKILL.md
│   │   │   └── batchclip/SKILL.md
│   │   └── scripts/
│   │       ├── safe_write.py
│   │       ├── aliases.py
│   │       ├── graph.py
│   │       ├── citations.py
│   │       ├── coverage.py
│   │       ├── dedup.py
│   │       ├── auto_fix.py
│   │       ├── lint_report.py
│   │       ├── ingest_validate.py
│   │       ├── tags.py
│   │       ├── manifest.py
│   │       ├── clip.py
│   │       ├── inbox.py
│   │       └── tests/
│   ├── .agents/
│   │   └── skills/               # Same 8 skills duplicated for Codex discovery
│   │       └── (mirror of .claude/skills/)
│   ├── raw/
│   │   └── assets/.gitkeep
│   └── wiki/
│       ├── entities/.gitkeep
│       ├── concepts/.gitkeep
│       ├── sources/.gitkeep
│       ├── synthesis/.gitkeep
│       ├── reports/.gitkeep
│       ├── hot.md                # Stub with three section headers
│       ├── index.md              # Stub with four category headers
│       ├── log.md                # Empty
│       └── _taxonomy.md          # Stub
└── docs/specs/                   # Design documents
    └── 2026-05-16-kwiki-template-design.md
```

## CLI

`bin/kwiki` is a single Bash script. Hard dependencies: `bash >= 4`, `cp`, `jq`, `date`. Optional: `git` (for the post-init `git init` step).

### `kwiki init [--name NAME] <path>`

1. Resolve `<path>` to an absolute path.
2. Refuse if `<path>` exists AND is non-empty. Empty directory is OK; missing directory is created.
3. `cp -R template/. <path>/`. `.gitkeep` files preserve empty dirs; they are not stripped.
4. If `git` is available and `<path>/.git` does not exist, run `git init -q -b main` inside `<path>` (no auto-commit — the user may want to customize CLAUDE.md before first commit).
5. Append a registry entry: `{name: NAME || basename(<path>), path: <abs>, kind: "init", added: <ISO-8601 date>}`.
6. Print: "Created wiki at `<path>`. Open it in your agent (`cd <path> && claude` or `codex`) and fill the `<FILL_ME>` placeholders in `CLAUDE.md`."

### `kwiki register [--name NAME] <path>`

1. Resolve `<path>`. Must exist and be a directory. No structural checks (per design decision — `register` is purely metadata).
2. Refuse if the path is already in registry. Suggest `kwiki list` to inspect.
3. Append `{name, path, kind: "register", added}`.

### `kwiki list`

Read registry, print a fixed-width table sorted by `added` descending:

```
NAME          KIND       PATH                                       ADDED
aiwiki        register   /Users/patrick/Documents/aiwiki            2026-05-16
my-bio-wiki   init       /Users/patrick/Documents/bio-wiki          2026-05-15
```

If the registry file does not exist or is empty, print `No wikis registered. Run \`kwiki init <path>\` or \`kwiki register <path>\`.` and exit 0. Stale entries (registered path later deleted from disk) are NOT auto-pruned in v1 — surface this as future work (`kwiki unregister`).

No `--json` flag in v1.

### Registry

Path: `~/.config/kwiki/registry.json` (XDG-compliant). Created on first write with `mkdir -p`.

Schema:

```json
[
  {
    "name": "aiwiki",
    "path": "/Users/patrick/Documents/aiwiki",
    "kind": "register",
    "added": "2026-05-16"
  }
]
```

Mutations use a read-modify-write with `jq` and an atomic rename (`mv tmp registry.json`).

## Template Decisions Relative to aiwiki

The eight skills (`ingest/add/clip/query/lint/retry/batch/batchclip`) and thirteen scripts copy from aiwiki **as-is** — they are already domain-neutral. The following targeted changes de-LLM-ify the template:

1. **`CLAUDE.md`** keeps:
   - Directory structure section
   - User command table
   - Page template + frontmatter schema (provenance, aliases, wikilinks, conflict callouts)
   - Code module conventions
   - Pipeline descriptions (ingest stages, query workflow, lint workflow)
   - Special files section (`hot.md`, `.manifest.json`, `log.md`, `.forward_refs.json`, `index.md`)

   Drops or replaces with `<FILL_ME>`:
   - Wiki theme description (currently "RL4LLM / RL4MLLM …")
   - Concrete examples in entities (Qwen2.5, DeepSeek-R1) and concepts (GRPO, PPO, …)
   - Tag taxonomy contents
   - Anything else referencing LLM-specific filenames or dates

2. **`AGENTS.md`** = `CLAUDE.md` content verbatim. Codex reads this file at the project root for project instructions. Skill prose continues to reference Claude Code tool names (`Read`, `Write`, `Bash`, `TodoWrite`) per the upstream skill convention; Codex maps them internally via its own tool-equivalent table.

3. **`clip.py`** routing changes:
   - All clipped sources land in `raw/` (flat), regardless of source type (arxiv, YouTube, GitHub, generic article).
   - `raw/assets/` is preserved as the only subdirectory, used for images.
   - URL-type-specific fetching logic (yt-dlp, arxiv abs page, pdftotext, Jina Reader fallback) is unchanged — only the destination path differs.

4. **`wiki/_taxonomy.md`** ships as a stub: one `# Tag Taxonomy` heading + a one-line note ("Populated incrementally as the wiki grows; `/lint` reports tag drift against this list."). No tag entries yet.

5. **`.manifest.json`** ships as `{}`.

6. **`wiki/hot.md` / `wiki/index.md`** ship with section headers only, no content.

## Cross-platform Strategy (v1)

`kwiki init` generates layouts for **both** Claude Code and Codex simultaneously:

| Platform | Project instructions | Skill discovery path |
|---|---|---|
| Claude Code | `CLAUDE.md` | `.claude/skills/<name>/SKILL.md` |
| Codex | `AGENTS.md` | `.agents/skills/<name>/SKILL.md` |

Slash commands (`.claude/commands/`) remain Claude-specific. On Codex, the user invokes skills by name (e.g., "use ingest skill on this URL") rather than `/ingest`. This is a Codex convention, not a kwiki limitation.

Both platforms read project instructions identically (markdown), so `CLAUDE.md` and `AGENTS.md` are identical files in the template.

Skill content (`SKILL.md`) is **duplicated** into both `.claude/skills/` and `.agents/skills/` rather than symlinked. Reasons: Windows portability, obviousness for users inspecting the wiki, and triviality of update (one `cp -R` in `kwiki init`).

## GitHub

- **Name:** `kwiki`
- **Visibility:** Public
- **Description:** `A skill-driven template for building knowledge wikis with agents`
- **License:** MIT

## Out of scope (future work)

- `kwiki sync <wiki>` to update an existing wiki's `.claude/skills/` and `.agents/skills/` from a newer kwiki checkout.
- `kwiki unregister <path|name>` to remove a stale entry from registry.
- `kwiki init --profile {academic,engineering,personal}` for opinionated raw/ layouts (deliberately dropped — the user prefers a single flat inbox-style raw/).
- Gemini CLI / Copilot CLI support.
- Migrating aiwiki to the template.
