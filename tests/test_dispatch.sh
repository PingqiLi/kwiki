#!/usr/bin/env bash
source "$(dirname "$0")/helpers.sh"

start_test "kwiki with no args prints usage and exits 1"
out="$(assert_exit 1 "$KWIKI")"
assert_contains "$out" "Usage:" "expected usage line"
pass

start_test "kwiki --help prints usage and exits 0"
out="$(assert_exit 0 "$KWIKI" --help)"
assert_contains "$out" "Usage:"
assert_contains "$out" "init"
assert_contains "$out" "register"
assert_contains "$out" "list"
pass

start_test "kwiki bogus-subcommand prints error and exits 1"
out="$(assert_exit 1 "$KWIKI" bogus-subcommand)"
assert_contains "$out" "unknown subcommand"
pass
