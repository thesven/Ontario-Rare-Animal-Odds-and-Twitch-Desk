#!/usr/bin/env bash
# Stop hook shared by Antigravity, OpenAI Codex, and Claude Code.
# Runs lint and type checks when the working tree has changes, blocking at most once per turn.
set -uo pipefail

input=$(cat)
is_agy=$(jq -r 'has("hookEventName") or has("continuationActive") or has("terminationReason")' <<<"$input" 2>/dev/null || echo "false")

allow_stop() {
  if [ "$is_agy" = "true" ]; then
    printf '{"decision":"stop"}\n'
  fi
  exit 0
}

if [ "$is_agy" = "true" ]; then
  cont=$(jq -r '.continuationActive // false' <<<"$input" 2>/dev/null || echo "false")
  term=$(jq -r '.terminationReason // "NO_TOOL_CALL"' <<<"$input" 2>/dev/null || echo "NO_TOOL_CALL")
  if [ "$cont" = "true" ] || [ "$term" != "NO_TOOL_CALL" ]; then
    allow_stop
  fi
else
  if [ "$(jq -r '.stop_hook_active // false' <<<"$input" 2>/dev/null)" = "true" ]; then
    exit 0
  fi
fi

repo_dir=$(jq -r '.cwd // .workspacePaths[0] // empty' <<<"$input" 2>/dev/null || true)
if [ -z "$repo_dir" ]; then
  repo_dir="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
fi
cd "$repo_dir" || allow_stop

[ -z "$(git status --porcelain 2>/dev/null)" ] && allow_stop

has() { [ -e "$1" ]; }
cfg() { has pyproject.toml && grep -q "^\[tool\.$1\]" pyproject.toml; }
py() { if has uv.lock; then uv run --quiet "$@"; else "$@"; fi; }
has_ruff() { { has uv.lock && grep -q '^name = "ruff"' uv.lock; } || command -v ruff >/dev/null; }

out=""
if has_ruff; then
  r=$(py ruff check --quiet . 2>&1) || out+=$'\n'"$r"
fi
if has tsconfig.json && [ -x node_modules/.bin/tsc ]; then
  out+=$(node_modules/.bin/tsc --noEmit --pretty false 2>&1) || true
fi
if has pyrightconfig.json || cfg pyright; then
  r=$(py pyright 2>&1) || out+=$'\n'"$r"
elif has ty.toml || cfg ty; then
  r=$(py ty check 2>&1) || out+=$'\n'"$r"
elif has mypy.ini || cfg mypy; then
  r=$(py mypy . 2>&1) || out+=$'\n'"$r"
fi

if [ -n "${out//[[:space:]]/}" ]; then
  msg=$(printf 'Lint or type check failed. Fix these before finishing:\n%s' "$(printf '%s' "$out" | head -n 60)")
  if [ "$is_agy" = "true" ]; then
    jq -nc --arg r "$msg" '{decision:"continue",reason:$r}'
    exit 0
  fi
  printf '%s\n' "$msg" >&2
  exit 2
fi

allow_stop
