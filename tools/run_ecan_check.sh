#!/usr/bin/env bash
set -euo pipefail

# Tiny launcher for tools/check_ecan_ids_keywords.metta.
# It only prepares a clean offline sandbox, then runs the MeTTa checker.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PETTA_HOME="${PETTA_HOME:-$ROOT/../PeTTa}"
VENV="$ROOT/.venv"

if [[ ! -f "$PETTA_HOME/src/main.pl" ]]; then
  echo "Missing PeTTa entrypoint: $PETTA_HOME/src/main.pl" >&2
  exit 1
fi

if ! command -v swipl >/dev/null 2>&1; then
  echo "swipl not found on PATH" >&2
  exit 1
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  echo "Missing virtual environment: $VENV" >&2
  exit 1
fi

# Keep this check offline.
for name in $(compgen -e); do
  case "$name" in
    *API_KEY|*BOT_TOKEN) unset "$name" ;;
  esac
done

export VIRTUAL_ENV="$VENV"
export PATH="$VENV/bin:$PATH"

TMP_BASE="${TMPDIR:-/tmp/opencode}"
mkdir -p "$TMP_BASE"
SANDBOX="$(mktemp -d "$TMP_BASE/mettaclaw-ecan-check-XXXXXX")"
trap 'rm -rf "$SANDBOX"' EXIT

mkdir -p "$SANDBOX/repos/mettaclaw/memory"
: > "$SANDBOX/repos/mettaclaw/memory/persistent.metta"
: > "$SANDBOX/repos/mettaclaw/memory/history.metta"

cd "$SANDBOX"

swipl -q -s "$PETTA_HOME/src/main.pl" \
  -- "$ROOT/tools/check_ecan_ids_keywords.metta" -s
