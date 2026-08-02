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
USER_ID="0"
MAX_EVENTS="500"
ALL_USERS="false"
USER_WAS_SET="false"
WORKERS="1"

usage() {
  cat <<'EOF'
Usage: ./scripts/run-lsapp.sh [--user USER_ID | --all-users] [--events COUNT] [--workers COUNT]

Options:
  --user USER_ID  LSApp user to simulate (default: 0)
  --all-users      Simulate every processed user and report policy winners
  --events COUNT  Maximum Opened events to replay (default: 500)
  --workers COUNT  CPU worker processes for --all-users (default: 1)
  -h, --help      Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user)
      [[ $# -ge 2 ]] || { echo "error: --user requires a value" >&2; exit 2; }
      USER_ID="$2"
      USER_WAS_SET="true"
      shift 2
      ;;
    --all-users)
      ALL_USERS="true"
      shift
      ;;
    --events)
      [[ $# -ge 2 ]] || { echo "error: --events requires a value" >&2; exit 2; }
      MAX_EVENTS="$2"
      shift 2
      ;;
    --workers)
      [[ $# -ge 2 ]] || { echo "error: --workers requires a value" >&2; exit 2; }
      WORKERS="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown argument $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

[[ "$USER_ID" =~ ^[0-9]+$ ]] || {
  echo "error: --user must be a non-negative integer" >&2
  exit 2
}
[[ "$MAX_EVENTS" =~ ^[1-9][0-9]*$ ]] || {
  echo "error: --events must be a positive integer" >&2
  exit 2
}
[[ "$WORKERS" =~ ^[1-9][0-9]*$ ]] || {
  echo "error: --workers must be a positive integer" >&2
  exit 2
}
if [[ "$ALL_USERS" == "true" && "$USER_WAS_SET" == "true" ]]; then
  echo "error: --user and --all-users cannot be used together" >&2
  exit 2
fi

cd "$PROJECT_ROOT"

if [[ -z "${IN_NIX_SHELL:-}" ]]; then
  echo "Entering the Nix development environment..."
  if [[ "$ALL_USERS" == "true" ]]; then
    exec nix develop --command "$0" --all-users --events "$MAX_EVENTS" --workers "$WORKERS"
  fi
  exec nix develop --command "$0" --user "$USER_ID" --events "$MAX_EVENTS"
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

if [[ "$ALL_USERS" == "true" ]]; then
  echo "Running all LSApp users with up to $MAX_EVENTS Opened events each on $WORKERS CPU workers..."
  simulator users --config "$PROJECT_ROOT/configs/lsapp.toml" --events "$MAX_EVENTS" --workers "$WORKERS"
  exit 0
fi

USER_TRACE="$PROCESSED_DIR/$USER_ID.csv"
if [[ ! -f "$USER_TRACE" ]]; then
  echo "error: no Opened events found for LSApp user $USER_ID" >&2
  exit 1
fi

RUN_CONFIG="$(mktemp --tmpdir perapp-lsapp-config.XXXXXX.toml)"
trap 'rm -f "$RUN_CONFIG"' EXIT
cat >"$RUN_CONFIG" <<EOF
extends = "$PROJECT_ROOT/configs/lsapp.toml"

[experiment]
name = "lsapp-user-$USER_ID"

[workload]
user_id = "$USER_ID"
max_events = $MAX_EVENTS
EOF

echo "Running LSApp user $USER_ID with up to $MAX_EVENTS Opened events..."
simulator run --config "$RUN_CONFIG"
