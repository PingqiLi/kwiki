#!/usr/bin/env bash
# Runs every tests/test_*.sh in a subshell.
set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

fail_count=0
pass_count=0

for t in tests/test_*.sh; do
  echo "==> $t"
  if bash "$t"; then
    pass_count=$((pass_count + 1))
  else
    fail_count=$((fail_count + 1))
  fi
done

echo
echo "===================="
echo "passed: $pass_count"
echo "failed: $fail_count"
[[ "$fail_count" -eq 0 ]] || exit 1
