# kwiki

A skill-driven template for building knowledge wikis with agents.

`kwiki` scaffolds a new wiki at any path on disk, pre-loaded with the
`/ingest`, `/add`, `/query`, `/lint`, and `/retry` workflows. The
template is **domain-agnostic** — you decide the wiki's theme (research
papers, infra docs, personal notes, …) the first time you open the new
wiki in an agent session and fill in the `<FILL_ME>` placeholders in
`CLAUDE.md`.

Layouts ship for two agent platforms: **Claude Code** (`.claude/`) and
**OpenAI Codex** (`.agents/skills/` + `AGENTS.md`).

## Install

```bash
git clone https://github.com/PingqiLi/kwiki ~/Projects/kwiki
cd ~/Projects/kwiki
./install.sh
```

This symlinks `bin/kwiki` to `~/.local/bin/kwiki`. Ensure `~/.local/bin`
is on your `PATH`.

## Usage

```bash
# Create a new wiki at the given path:
kwiki init ~/Documents/my-wiki

# Track an existing wiki directory:
kwiki register ~/Documents/aiwiki

# Remove an entry from the registry (path or --name):
kwiki unregister ~/Documents/aiwiki
kwiki unregister --name aiwiki

# List all tracked wikis:
kwiki list
```

After `init`, open the new wiki in your agent:

```bash
cd ~/Documents/my-wiki
claude    # or: codex
```

and fill in the `<FILL_ME>` placeholders in `CLAUDE.md`.

## Requirements

- `bash` >= 4
- `jq`
- `git` (recommended)
- For the template's Python scripts: `uv`

## License

MIT.
