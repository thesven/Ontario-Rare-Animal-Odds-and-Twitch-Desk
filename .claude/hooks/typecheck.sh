#!/usr/bin/env bash
# Stop hook: type check before Claude finishes, using the checker this repo has configured.
# Errors go back to Claude (exit 2). It blocks at most once per stop: on the retry
# (stop_hook_active=true) it lets Claude finish, so an unfixable error can't loop forever.
set -uo pipefail

[ "$(jq -r '.stop_hook_active // false')" = "true" ] && exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
# Nothing changed in the working tree: nothing to check.
[ -z "$(git status --porcelain 2>/dev/null)" ] && exit 0

has() { [ -e "$1" ]; }
cfg() { has pyproject.toml && grep -q "^\[tool\.$1\]" pyproject.toml; }
py() { if has uv.lock; then uv run --quiet "$@"; else "$@"; fi; }

out=""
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
  printf 'Type check failed. Fix these before finishing:\n%s\n' "$(printf '%s' "$out" | head -n 60)" >&2
  exit 2
fi
exit 0
