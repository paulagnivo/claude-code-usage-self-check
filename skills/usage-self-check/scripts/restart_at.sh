#!/bin/bash
# Local machine: resume a session once at an epoch time. macOS uses launchd (its `at` service is off by default);
# elsewhere `at`, or cron when `at` is missing. The machine must be on; launchd runs a job missed during sleep on wake.
# usage: restart_at.sh EPOCH SESSION_ID "prompt"      USAGE_WATCH_DRY_RUN=1 writes the job files without scheduling them.
set -e
AT="$1"; SID="$2"; PROMPT="$3"
[ -n "$AT" ] && [ -n "$SID" ] && [ -n "$PROMPT" ] || { echo "usage: restart_at.sh EPOCH SESSION_ID PROMPT" >&2; exit 2; }
case "$AT" in *[!0-9]*) echo "EPOCH must be a number" >&2; exit 2 ;; esac
case "$SID" in *[!A-Za-z0-9_-]*) echo "SESSION_ID has unexpected characters" >&2; exit 2 ;; esac
[ "$AT" -gt "$(date +%s)" ] || { echo "EPOCH is in the past" >&2; exit 2; }
[ "$CLAUDE_CODE_REMOTE" != true ] || { echo "this is a cloud machine, which can be paused or replaced: use send_later instead" >&2; exit 1; }
CLAUDE=$(command -v claude) || { echo "claude is not on PATH" >&2; exit 1; }
AT=$(( (AT + 59) / 60 * 60 ))  # schedulers work in whole minutes: round up, never before the reset
fmt() { if [ "$(uname)" = Darwin ]; then date -r "$AT" "$1"; else date -d "@$AT" "$1"; fi; }

HERE=$(cd "$(dirname "$0")" && pwd)
DIR="$HOME/.claude/usage-watch"; JOB="$DIR/restart-$SID.sh"; LOG="$DIR/restart.log"
LABEL="claude-usage-restart.$SID"; PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UNLOAD=true; if [ "$(uname)" = Darwin ]; then UNLOAD="launchctl bootout gui/$(id -u)/$LABEL"; fi
if [ -n "$USAGE_WATCH_DRY_RUN" ]; then PLIST="$DIR/$LABEL.plist"; fi  # launchd loads anything in LaunchAgents at login
umask 077; mkdir -p "$DIR"
# the scripts are copied because a plugin update moves the plugin directory
cp "$HERE/usage_hook.py" "$HERE/usage_plan.py" "$HERE/usage_config.py" "$DIR/"
{
  echo '#!/bin/bash'
  echo "# restart at $AT"
  printf 'export PATH=%q\n' "$PATH"
  # runs however the job ends, so it cannot fire again next year
  printf 'cleanup() { rm -f %q %q; %s; }\ntrap cleanup EXIT\n' "$JOB" "$PLIST" "$UNLOAD"
  printf 'cd %q || exit 1\n' "$PWD"
  printf '%q -p --resume %q %q --output-format stream-json --verbose < /dev/null 2>&1 | python3 %q stream >> %q\n' "$CLAUDE" "$SID" "$PROMPT" "$DIR/usage_hook.py" "$LOG"
  printf 'echo "claude exited ${PIPESTATUS[0]}" >> %q\n' "$LOG"
} > "$JOB"

if [ "$(uname)" = Darwin ]; then
  mkdir -p "$(dirname "$PLIST")"
  python3 - "$PLIST" "$LABEL" "$JOB" $(fmt '+%m %d %H %M') <<'P'
import plistlib, sys
path, label, job, *when = sys.argv[1:]
with open(path, "wb") as f:
    plistlib.dump({"Label": label, "ProgramArguments": ["/bin/bash", job],
                   "StartCalendarInterval": dict(zip(("Month", "Day", "Hour", "Minute"), map(int, when)))}, f)
P
  [ -n "$USAGE_WATCH_DRY_RUN" ] && exit 0
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true  # replaces an earlier restart for this session
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
elif [ -n "$USAGE_WATCH_DRY_RUN" ]; then exit 0
elif command -v at >/dev/null 2>&1; then
  printf 'bash %q\n' "$JOB" | at -t "$(fmt +%Y%m%d%H%M)"
else
  ( crontab -l 2>/dev/null; printf '%s * bash %q # usage-watch one-shot: remove after it runs\n' "$(fmt '+%M %H %d %m')" "$JOB" ) | crontab -
  echo "no 'at' found: added a one-shot cron line; remove it after it fires"
fi
echo "restart scheduled for $(fmt '+%Y-%m-%d %H:%M'), log: $LOG"
