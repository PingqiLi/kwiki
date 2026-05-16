#!/usr/bin/env bash
source "$(dirname "$0")/helpers.sh"

# Resolve test home to canonical path so test assertions match what cmd_init stores.
REAL_TEST_HOME="$(cd "$KWIKI_TEST_HOME" && pwd -P)"

REG_DIR="$XDG_CONFIG_HOME/kwiki"
REG="$REG_DIR/registry.json"

NEW_WIKI="$REAL_TEST_HOME/new-wiki"

start_test "init creates wiki at path that does not exist"
out="$(assert_exit 0 "$KWIKI" init "$NEW_WIKI")"
assert_contains "$out" "Created wiki"
[[ -d "$NEW_WIKI" ]] || fail "wiki dir not created"
[[ -f "$NEW_WIKI/CLAUDE.md" ]] || fail "CLAUDE.md missing"
[[ -f "$NEW_WIKI/AGENTS.md" ]] || fail "AGENTS.md missing"
[[ -d "$NEW_WIKI/.claude/skills/ingest" ]] || fail ".claude/skills/ingest missing"
[[ -d "$NEW_WIKI/.agents/skills/ingest" ]] || fail ".agents/skills/ingest missing"
[[ -d "$NEW_WIKI/wiki/entities" ]] || fail "wiki/entities missing"
[[ -d "$NEW_WIKI/raw/assets" ]] || fail "raw/assets missing"
pass

start_test "init writes registry entry with kind=init"
count=$(jq 'length' "$REG")
assert_eq "$count" "1"
kind=$(jq -r '.[0].kind' "$REG")
assert_eq "$kind" "init"
pass

start_test "init initializes a git repo by default"
[[ -d "$NEW_WIKI/.git" ]] || fail ".git not initialized"
pass

start_test "init refuses non-empty path"
EXISTING="$REAL_TEST_HOME/existing"
mkdir -p "$EXISTING"
touch "$EXISTING/some-file"
out="$(assert_exit 1 "$KWIKI" init "$EXISTING")"
assert_contains "$out" "not empty"
pass

start_test "init accepts an empty existing directory"
EMPTY="$REAL_TEST_HOME/empty-dir"
mkdir -p "$EMPTY"
out="$(assert_exit 0 "$KWIKI" init "$EMPTY")"
[[ -f "$EMPTY/CLAUDE.md" ]] || fail "init into empty dir should populate it"
pass

start_test "init --name overrides default name in registry"
NAMED="$REAL_TEST_HOME/named-wiki"
out="$(assert_exit 0 "$KWIKI" init --name my-special "$NAMED")"
entry_name=$(jq -r --arg p "$NAMED" '.[] | select(.path == $p) | .name' "$REG")
assert_eq "$entry_name" "my-special"
pass

start_test "init does not copy untracked scratch files from template"
# Plant a sentinel under template/ that mimics .venv/__pycache__/etc.
SENTINEL_DIR="$REPO_ROOT/template/.scratch-test-only"
mkdir -p "$SENTINEL_DIR"
touch "$SENTINEL_DIR/marker.txt"

CLEAN_WIKI="$REAL_TEST_HOME/clean-wiki"
init_out=$("$KWIKI" init "$CLEAN_WIKI" 2>&1)
init_rc=$?

# Always remove the sentinel from template/ before assertions.
rm -rf "$SENTINEL_DIR"

[[ "$init_rc" == "0" ]] || fail "init failed: $init_out"
[[ ! -e "$CLEAN_WIKI/.scratch-test-only" ]] || fail "untracked .scratch-test-only leaked into init'd wiki"
pass
