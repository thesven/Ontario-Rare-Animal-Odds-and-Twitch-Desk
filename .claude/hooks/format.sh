#!/usr/bin/env bash
# PostToolUse hook (Edit|Write): format and lint-fix the file Claude just edited,
# using only the tools this repo already has configured. Installs nothing.
# Lint errors that can't be auto-fixed go back to Claude (exit 2) so it fixes them
# while the file is still in context.
set -uo pipefail

file=$(jq -r '.tool_input.file_path // empty')
[ -n "$file" ] && [ -f "$file" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

has() { [ -e "$1" ]; }
bin() { [ -x "node_modules/.bin/$1" ]; }
py() { if has uv.lock; then uv run --quiet "$@"; else "$@"; fi; }
# Ruff is available either from the project's uv lockfile or on PATH (an activated venv).
has_ruff() { { has uv.lock && grep -q '^name = "ruff"' uv.lock; } || command -v ruff >/dev/null; }
# Runs a linter; keeps its output only when it exits non-zero, so warnings don't block.
out=""
lint() { local r; r=$("$@" 2>&1) || out+="$r"$'\n'; }

case "$file" in
  *.py|*.pyi)
    if has_ruff; then
      lint py ruff check --fix --quiet "$file"
      py ruff format --quiet "$file" >/dev/null 2>&1
    fi
    ;;
  *.ts|*.tsx|*.js|*.jsx|*.mjs|*.cjs|*.mts|*.cts|*.json|*.jsonc|*.css|*.md)
    if bin biome && { has biome.json || has biome.jsonc; }; then
      lint node_modules/.bin/biome check --write --files-ignore-unknown=true --no-errors-on-unmatched "$file"
    else
      bin prettier && node_modules/.bin/prettier --write --log-level warn "$file" >/dev/null 2>&1
      case "$file" in
        *.json|*.jsonc|*.css|*.md) ;;
        *) bin eslint && lint node_modules/.bin/eslint --fix --no-warn-ignored "$file" ;;
      esac
    fi
    ;;
esac

if [ -n "$out" ]; then
  printf 'Lint issues remain in %s:\n%s\n' "$file" "$out" >&2
  exit 2
fi
exit 0
