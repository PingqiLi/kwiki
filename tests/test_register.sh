#!/usr/bin/env bash
source "$(dirname "$0")/helpers.sh"

REG_DIR="$XDG_CONFIG_HOME/kwiki"
REG="$REG_DIR/registry.json"

# Resolve $KWIKI_TEST_HOME through symlinks so paths match what pwd -P returns
# inside cmd_register (needed on macOS where /var -> /private/var).
REAL_TEST_HOME="$(cd "$KWIKI_TEST_HOME" && pwd -P)"

WIKI_A="$REAL_TEST_HOME/wiki-a"
WIKI_B="$REAL_TEST_HOME/wiki-b"
mkdir -p "$WIKI_A" "$WIKI_B"

start_test "register a fresh path adds entry to registry"
out="$(assert_exit 0 "$KWIKI" register "$WIKI_A")"
assert_contains "$out" "Registered"
[[ -f "$REG" ]] || fail "registry file not created"
count=$(jq 'length' "$REG")
assert_eq "$count" "1" "registry should have 1 entry"
name=$(jq -r '.[0].name' "$REG")
assert_eq "$name" "wiki-a" "name should default to basename(path)"
kind=$(jq -r '.[0].kind' "$REG")
assert_eq "$kind" "register"
abspath=$(jq -r '.[0].path' "$REG")
assert_eq "$abspath" "$WIKI_A" "path should be absolute"
pass

start_test "register --name overrides default name"
out="$(assert_exit 0 "$KWIKI" register --name custom-name "$WIKI_B")"
name=$(jq -r '.[1].name' "$REG")
assert_eq "$name" "custom-name"
pass

start_test "register on already-registered path errors and exits 1"
out="$(assert_exit 1 "$KWIKI" register "$WIKI_A")"
assert_contains "$out" "already registered"
pass

start_test "register on nonexistent path errors and exits 1"
out="$(assert_exit 1 "$KWIKI" register "$KWIKI_TEST_HOME/does-not-exist")"
assert_contains "$out" "does not exist"
pass

start_test "register on a file (not directory) errors and exits 1"
touch "$KWIKI_TEST_HOME/a-file"
out="$(assert_exit 1 "$KWIKI" register "$KWIKI_TEST_HOME/a-file")"
assert_contains "$out" "not a directory"
pass
