#!/usr/bin/env bash
# PreToolUse guard shared by Antigravity, OpenAI Codex, and Claude Code.
# Blocks destructive shell commands and direct reads/copies of secret files.
set -uo pipefail

input=$(cat)
is_agy=$(jq -r 'has("hookEventName") or has("toolCall")' <<<"$input" 2>/dev/null || echo "false")

allow() {
  if [ "$is_agy" = "true" ]; then
    printf '{"decision":"allow"}\n'
  fi
  exit 0
}

block() {
  local msg="Blocked by guard.sh: $1. Ask the user to run it themselves if it is really needed."
  if [ "$is_agy" = "true" ]; then
    jq -nc --arg r "$msg" '{decision:"deny",reason:$r}'
    exit 0
  fi
  printf '%s\n' "$msg" >&2
  exit 2
}

# 1. File-read secret guard (Antigravity read_file / Read tool calls)
tool_name=$(jq -r '.toolCall.name // .tool_name // empty' <<<"$input" 2>/dev/null || true)
read_path=$(jq -r '.toolCall.args.Path // .tool_input.file_path // empty' <<<"$input" 2>/dev/null || true)
if [ -n "$read_path" ] && [[ "$tool_name" =~ ^(read_file|view_file|Read)$ ]]; then
  if ! grep -Eq '\.(example|sample|template)$' <<<"$read_path"; then
    grep -Eq '(^|/)\.env(\.(local|production|staging|[^/]+\.local))?$' <<<"$read_path" \
      && block "reading a .env secret file (use .env.example)"
    grep -Eq '(^|/)\.dev\.vars(\.[^/]+)?$' <<<"$read_path" \
      && block "reading a .dev.vars secret file (use .dev.vars.example)"
    grep -Eq '(^|/)secrets/|(\.(pem|key)$)|(^|/)id_(rsa|ed25519)' <<<"$read_path" \
      && block "reading credentials or private key material"
  fi
fi

# 2. Shell command guard (Claude Bash, Codex Bash, Antigravity run_command)
cmd=$(jq -r '.tool_input.command // .tool_input.cmd // .toolCall.args.CommandLine // empty' <<<"$input" 2>/dev/null || true)
[ -z "$cmd" ] && allow

# shellcheck disable=SC2016  # $HOME is matched literally, not expanded
grep -Eq 'rm[[:space:]]+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r|-r[[:space:]]+-f|-f[[:space:]]+-r)[[:space:]]+(/|~|\$HOME|\.)([[:space:]]|/?$|/\*)' <<<"$cmd" \
  && block "recursive delete of /, home or the repo root"
grep -Eq 'git[[:space:]]+push([^;&|]*)[[:space:]](--force([[:space:]]|$)|-f([[:space:]]|$))' <<<"$cmd" \
  && block "git push --force (use --force-with-lease)"
grep -Eq 'git[[:space:]]+reset[[:space:]]+([^;&|]*[[:space:]])?--hard' <<<"$cmd" \
  && block "git reset --hard discards uncommitted work"
grep -Eq 'git[[:space:]]+clean[[:space:]]+-[a-zA-Z]*f' <<<"$cmd" \
  && block "git clean -f deletes untracked files"
grep -Eq 'git[[:space:]]+(checkout|restore)[[:space:]]+(--[[:space:]]+)?\.([[:space:]]|$)' <<<"$cmd" \
  && block "discarding all working-tree changes"
grep -Eq 'git[[:space:]]+branch[[:space:]]+-D[[:space:]]+(main|master)\b' <<<"$cmd" \
  && block "deleting the main branch"
grep -Eq '(cat|less|more|head|tail|cp|scp|curl[^|]*-d[[:space:]]*@)[^|;&]*(^|[[:space:]/])\.env(\.[a-z]+)?([[:space:]]|$)' <<<"$cmd" \
  && ! grep -Eq '\.env\.(example|sample|template)' <<<"$cmd" \
  && block "reading or copying a .env file"
grep -Eq '(cat|less|more|head|tail|cp|scp|curl[^|]*-d[[:space:]]*@)[^|;&]*(^|[[:space:]/])\.dev\.vars(\.[a-z]+)?([[:space:]]|$)' <<<"$cmd" \
  && ! grep -Eq '\.dev\.vars\.(example|sample|template)' <<<"$cmd" \
  && block "reading or copying a .dev.vars file"

allow
