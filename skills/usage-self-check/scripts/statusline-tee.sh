#!/bin/bash
# Terminal Claude Code only. Use as the statusLine command: it saves the status line JSON (which carries rate_limits for
# Pro, Max and Ultra subscribers) to a file the hooks and the agent can read. Inferred bridge, not a documented pattern.
# usage: statusline-tee.sh ['existing status line command']   With an argument, that command draws the status line.
OUT="${USAGE_WATCH_FILE:-$HOME/.claude/usage-watch.json}"
IN=$(cat)
umask 077
# a session has no rate_limits before its first response: do not replace a good reading with nothing
case "$IN" in *'"rate_limits"'*) printf '%s' "$IN" > "$OUT.$$.tmp" && mv "$OUT.$$.tmp" "$OUT" ;; esac
if [ -n "$1" ]; then printf '%s' "$IN" | bash -c "$1"; exit; fi
printf '%s' "$IN" | python3 -c "
import sys, json
d = json.load(sys.stdin).get('rate_limits') or {}
f, s = d.get('five_hour') or {}, d.get('seven_day') or {}
print('5h ' + (str(round(f['used_percentage'])) + '%' if 'used_percentage' in f else '?') + ' | 7d ' + (str(round(s['used_percentage'])) + '%' if 'used_percentage' in s else '?'))
"
