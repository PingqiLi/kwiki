#!/usr/bin/env bash
source "$(dirname "$0")/helpers.sh"

REG_DIR="$XDG_CONFIG_HOME/kwiki"
REG="$REG_DIR/registry.json"

start_test "kwiki list on empty registry prints friendly message"
out="$(assert_exit 0 "$KWIKI" list)"
assert_contains "$out" "No wikis registered"
pass

start_test "kwiki list prints table with header and entries"
mkdir -p "$REG_DIR"
cat > "$REG" <<'EOF'
[
  {"name": "aiwiki", "path": "/Users/x/aiwiki", "kind": "register", "added": "2026-05-10"},
  {"name": "bio",    "path": "/Users/x/bio",    "kind": "init",     "added": "2026-05-15"}
]
EOF
out="$(assert_exit 0 "$KWIKI" list)"
assert_contains "$out" "NAME"
assert_contains "$out" "KIND"
assert_contains "$out" "PATH"
assert_contains "$out" "ADDED"
assert_contains "$out" "aiwiki"
assert_contains "$out" "bio"
# bio (2026-05-15) should appear before aiwiki (2026-05-10):
bio_line=$(echo "$out" | grep -n "bio" | head -1 | cut -d: -f1)
ai_line=$(echo "$out" | grep -n "aiwiki" | head -1 | cut -d: -f1)
[[ "$bio_line" -lt "$ai_line" ]] || fail "bio (newer) should sort before aiwiki (older). bio_line=$bio_line ai_line=$ai_line"
pass
