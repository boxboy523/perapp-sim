#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PROJECT_ROOT="$(dirname -- "$SCRIPT_DIR")"
LSAPP_DIR="$PROJECT_ROOT/data/raw/LSApp"
LSAPP_ARCHIVE="$LSAPP_DIR/lsapp.tsv.gz"
PROCESSED_DIR="$PROJECT_ROOT/data/processed/lsapp"
LSAPP_REPOSITORY="https://github.com/aliannejadi/LSApp.git"
LSAPP_COMMIT="c001713b5c9f56069d48ecb3128da53f0fdd9534"
LSAPP_SHA256="12a1d2f673df5ef6c016e4523eef66214c6bd43781ab69d2dfb58b0a8fc800b3"

cd "$PROJECT_ROOT"

if [[ -z "${IN_NIX_SHELL:-}" ]]; then
  echo "Entering the Nix development environment..."
  exec nix develop --command "$0" "$@"
fi

if [[ ! -d "$LSAPP_DIR/.git" ]]; then
  if [[ -e "$LSAPP_DIR" ]]; then
    echo "error: $LSAPP_DIR exists but is not a Git repository" >&2
    exit 1
  fi
  echo "Cloning LSApp..."
  git clone "$LSAPP_REPOSITORY" "$LSAPP_DIR"
  git -C "$LSAPP_DIR" checkout --detach "$LSAPP_COMMIT"
else
  CURRENT_COMMIT="$(git -C "$LSAPP_DIR" rev-parse HEAD)"
  if [[ "$CURRENT_COMMIT" != "$LSAPP_COMMIT" ]]; then
    echo "error: existing LSApp checkout is at $CURRENT_COMMIT" >&2
    echo "expected: $LSAPP_COMMIT" >&2
    echo "Move or remove $LSAPP_DIR, then run this script again." >&2
    exit 1
  fi
fi

echo "Verifying LSApp dataset..."
printf '%s  %s\n' "$LSAPP_SHA256" "$LSAPP_ARCHIVE" | sha256sum --check

echo "Preprocessing per-user launch traces..."
simulator preprocess --input "$LSAPP_ARCHIVE" --output "$PROCESSED_DIR" >/dev/null
USER_COUNT="$(find "$PROCESSED_DIR" -maxdepth 1 -type f -name '*.csv' | wc -l)"
echo "Prepared $USER_COUNT user workloads."

echo "Running the LSApp policy comparison..."
simulator run --config "$PROJECT_ROOT/configs/lsapp.toml"
