#!/bin/bash
# Local Claude Code only. Use as the statusLine command: it saves the status line JSON (which carries rate_limits for
# Pro, Max and Ultra subscribers) to a file the agent can read, and prints a short status. Inferred bridge, not a documented pattern.
OUT="${USAGE_WATCH_FILE:-$HOME/.claude/usage-watch.json}"
IN=$(cat)
umask 077
printf '%s' "$IN" > "$OUT.tmp" && mv "$OUT.tmp" "$OUT"
printf '%s' "$IN" | python3 -c "
import sys, json
d = json.load(sys.stdin).get('rate_limits', {})
f, s = d.get('five_hour', {}), d.get('seven_day', {})
print('5h ' + (str(round(f['used_percentage'])) + '%' if 'used_percentage' in f else '?') + ' | 7d ' + (str(round(s['used_percentage'])) + '%' if 'used_percentage' in s else '?'))
"
