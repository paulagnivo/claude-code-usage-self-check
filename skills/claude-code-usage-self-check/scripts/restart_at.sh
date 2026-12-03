#!/bin/bash
# Local machine: schedule `claude -p --resume SESSION "PROMPT"` at an epoch time using `at` (or cron when `at` is missing).
# usage: restart_at.sh EPOCH SESSION_ID "prompt text without single quotes"
set -e
AT="$1"; SID="$2"; PROMPT="$3"
[ -n "$AT" ] && [ -n "$SID" ] && [ -n "$PROMPT" ] || { echo "usage: restart_at.sh EPOCH SESSION_ID PROMPT" >&2; exit 2; }
CMD="cd '$PWD' && claude -p --resume '$SID' '$PROMPT' >> \"\$HOME/.claude/usage-watch-restart.log\" 2>&1"
if command -v at >/dev/null 2>&1; then
  echo "$CMD" | at -t "$(date -d "@$AT" +%Y%m%d%H%M.%S)"
else
  M=$(date -d "@$AT" +'%M %H %d %m')
  ( crontab -l 2>/dev/null; echo "$M * $CMD # usage-watch one-shot: remove after it runs" ) | crontab -
  echo "no 'at' found: added a one-shot cron line; remove it after it fires"
fi
