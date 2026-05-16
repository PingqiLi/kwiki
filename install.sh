#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_SRC="$SCRIPT_DIR/bin/kwiki"
BIN_DST="${HOME}/.local/bin/kwiki"

if [[ ! -x "$BIN_SRC" ]]; then
  echo "error: $BIN_SRC is not executable. Run: chmod +x $BIN_SRC" >&2
  exit 1
fi

mkdir -p "$(dirname "$BIN_DST")"
ln -sfn "$BIN_SRC" "$BIN_DST"
echo "linked $BIN_DST -> $BIN_SRC"

if ! command -v kwiki >/dev/null 2>&1; then
  echo
  echo "note: ~/.local/bin is not on your PATH. Add this to your shell rc:"
  echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
fi
