#!/usr/bin/env bash
# PostToolUse hook shared by Antigravity, OpenAI Codex, and Claude Code.
# Formats and lint-fixes edited files using tools already configured in the repo.
set -uo pipefail

input=$(cat)
is_agy=$(jq -r 'has("hookEventName") or has("toolCall")' <<<"$input" 2>/dev/null || echo "false")

finish() {
  if [ "$is_agy" = "true" ]; then
    printf '{}\n'
    exit 0
  fi
  if [ -n "${out:-}" ]; then
    printf 'Lint issues remain:\n%s\n' "$out" >&2
    exit 2
  fi
  exit 0
}

repo_dir=$(jq -r '.cwd // .workspacePaths[0] // empty' <<<"$input" 2>/dev/null || true)
if [ -z "$repo_dir" ]; then
  repo_dir="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
fi
cd "$repo_dir" || finish

has() { [ -e "$1" ]; }
bin() { [ -x "node_modules/.bin/$1" ]; }
py() { if has uv.lock; then uv run --quiet "$@"; else "$@"; fi; }
has_ruff() { { has uv.lock && grep -q '^name = "ruff"' uv.lock; } || command -v ruff >/dev/null; }

out=""
lint() { local r; r=$("$@" 2>&1) || out+="$r"$'\n'; }

single_file=$(jq -r '.tool_input.file_path // .toolCall.args.Path // empty' <<<"$input" 2>/dev/null || true)
patch_files=$(jq -r 'if (.tool_input | type) == "string" then .tool_input else (.tool_input.patch // .tool_input.input // empty) end' <<<"$input" 2>/dev/null \
  | sed -nE 's/^\*\*\* (Update|Add) File: (.+)$/\2/p')

files=()
if [ -n "$single_file" ]; then
  files+=("$single_file")
fi
while IFS= read -r pf; do
  [ -n "$pf" ] && files+=("$pf")
done <<<"$patch_files"

[ ${#files[@]} -eq 0 ] && finish

# Deduplicate while preserving order
seen=""
for file in "${files[@]}"; do
  case $'\n'"$seen"$'\n' in
    *$'\n'"$file"$'\n'*) continue ;;
  esac
  seen+="$file"$'\n'
  [ -f "$file" ] || continue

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
done

finish
