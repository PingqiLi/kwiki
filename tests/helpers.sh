#!/usr/bin/env bash
# Test helpers. Source this from each test file.
# Exposes: KWIKI (path to CLI), KWIKI_TEST_HOME (sandbox HOME),
#          assert_eq, assert_contains, assert_exit, fail, pass.

set -u  # strict but allow non-zero (caught by assert_exit)

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KWIKI="$REPO_ROOT/bin/kwiki"

# Each test gets its own HOME so registry writes don't leak.
KWIKI_TEST_HOME="$(mktemp -d -t kwiki-test-XXXX)"
export HOME="$KWIKI_TEST_HOME"
export XDG_CONFIG_HOME="$KWIKI_TEST_HOME/.config"

cleanup() {
  rm -rf "$KWIKI_TEST_HOME"
}
trap cleanup EXIT

CURRENT_TEST=""

start_test() {
  CURRENT_TEST="$1"
  printf "  %-50s " "$CURRENT_TEST"
}

pass() {
  echo "ok"
}

fail() {
  echo "FAIL"
  echo "    $*" >&2
  exit 1
}

assert_eq() {
  local actual="$1" expected="$2" msg="${3:-}"
  if [[ "$actual" != "$expected" ]]; then
    fail "expected: $expected | actual: $actual | $msg"
  fi
}

assert_contains() {
  local haystack="$1" needle="$2" msg="${3:-}"
  if [[ "$haystack" != *"$needle"* ]]; then
    fail "expected to contain: $needle | actual: $haystack | $msg"
  fi
}

assert_exit() {
  local expected="$1"
  shift
  local out rc
  set +e
  out="$("$@" 2>&1)"
  rc=$?
  set -e
  if [[ "$rc" != "$expected" ]]; then
    fail "exit code expected: $expected | actual: $rc | output: $out"
  fi
  echo "$out"
}
