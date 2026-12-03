#!/usr/bin/env bash
# PreToolUse hook (Bash): block commands that destroy work or history.
# A mistake-stopper, not a sandbox: it matches common spellings, not every one.
set -uo pipefail

cmd=$(jq -r '.tool_input.command // empty')

block() { printf 'Blocked by guard-bash.sh: %s. Ask the user to run it themselves if it is really needed.\n' "$1" >&2; exit 2; }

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
exit 0
