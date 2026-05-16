#!/usr/bin/env bash
source "$(dirname "$0")/helpers.sh"

REG_DIR="$XDG_CONFIG_HOME/kwiki"
REG="$REG_DIR/registry.json"

REAL_TEST_HOME="$(cd "$KWIKI_TEST_HOME" && pwd -P)"

WIKI_C="$REAL_TEST_HOME/wiki-c"
WIKI_D="$REAL_TEST_HOME/wiki-d"
mkdir -p "$WIKI_C" "$WIKI_D"

start_test "unregister removes a path entry"
"$KWIKI" register "$WIKI_C" > /dev/null
out="$(assert_exit 0 "$KWIKI" unregister "$WIKI_C")"
assert_contains "$out" "Unregistered"
hit=$(jq -r --arg p "$WIKI_C" 'map(select(.path == $p)) | length' "$REG")
assert_eq "$hit" "0"
pass

start_test "unregister --name removes by name"
"$KWIKI" register --name special-d "$WIKI_D" > /dev/null
out="$(assert_exit 0 "$KWIKI" unregister --name special-d)"
assert_contains "$out" "Unregistered"
hit=$(jq -r 'map(select(.name == "special-d")) | length' "$REG")
assert_eq "$hit" "0"
pass

start_test "unregister on never-registered path errors and exits 1"
out="$(assert_exit 1 "$KWIKI" unregister "/path/never/registered")"
assert_contains "$out" "not registered"
pass

start_test "unregister works on stale path that no longer exists on disk"
STALE="$REAL_TEST_HOME/stale-wiki"
mkdir -p "$STALE"
"$KWIKI" register "$STALE" > /dev/null
rm -rf "$STALE"
out="$(assert_exit 0 "$KWIKI" unregister "$STALE")"
assert_contains "$out" "Unregistered"
pass

start_test "unregister with no args errors and exits 1"
out="$(assert_exit 1 "$KWIKI" unregister)"
assert_contains "$out" "requires"
pass
