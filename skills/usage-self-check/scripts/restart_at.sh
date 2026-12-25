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
# the time is part of the name, so that a resumed session can schedule its next restart while this one is still running
DIR="$HOME/.claude/usage-watch"; JOB="$DIR/restart-$SID.$AT.sh"; FAILED="$DIR/restart-$SID.failed"; LOG="$DIR/restart.log"
LABEL="claude-usage-restart.$SID.$AT"; PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UNLOAD=true; if [ "$(uname)" = Darwin ]; then UNLOAD="launchctl bootout gui/$(id -u)/$LABEL"; fi
if [ -n "$USAGE_WATCH_DRY_RUN" ]; then PLIST="$DIR/$LABEL.plist"; fi  # launchd loads anything in LaunchAgents at login
umask 077; mkdir -p "$DIR"
# the scripts are copied because a plugin update moves the plugin directory
trap 'rm -f "$JOB" "$PLIST"' EXIT  # until it is scheduled: a leftover would be listed as a restart, and launchd would load it at login
cp "$HERE/usage_hook.py" "$HERE/usage_plan.py" "$HERE/usage_config.py" "$DIR/"
{
  echo '#!/bin/bash'
  echo "# restart at $AT"
  printf 'export PATH=%q\n' "$PATH"
  # runs however the job ends, so it cannot fire again next year
  printf 'cleanup() { rm -f %q %q; %s; }\ntrap cleanup EXIT\n' "$JOB" "$PLIST" "$UNLOAD"
  # SessionStart and usage_config.py report this file, because nobody reads the log
  printf 'fail() { echo "$1" >> %q; echo "$1" > %q; exit 1; }\n' "$LOG" "$FAILED"
  printf 'cd %q || fail "the project folder is missing"\n' "$PWD"
  printf '%q -p --resume %q %q --output-format stream-json --verbose < /dev/null 2>&1 | python3 %q stream >> %q\n' "$CLAUDE" "$SID" "$PROMPT" "$DIR/usage_hook.py" "$LOG"
  printf 'RC=${PIPESTATUS[0]}; [ "$RC" = 0 ] || fail "claude exited $RC"\necho "claude exited 0" >> %q\n' "$LOG"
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
  if [ -n "$USAGE_WATCH_DRY_RUN" ]; then trap - EXIT; exit 0; fi
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true  # the same restart scheduled twice
  launchctl bootstrap "gui/$(id -u)" "$PLIST"
elif [ -n "$USAGE_WATCH_DRY_RUN" ]; then trap - EXIT; exit 0
elif command -v at >/dev/null 2>&1; then
  printf '[ ! -f %q ] || bash %q\n' "$JOB" "$JOB" | at -t "$(fmt +%Y%m%d%H%M)"
else
  # anything but "no crontab" is a real error: going on would replace the user's crontab with an empty one
  CRON=$(LC_ALL=C crontab -l 2>"$DIR/cron.err") || grep -qiE "no crontab|no such file" "$DIR/cron.err" || { echo "cannot read the crontab: $(cat "$DIR/cron.err")" >&2; exit 1; }
  printf '%s%s * [ ! -f %q ] || bash %q # usage-watch one-shot: remove after it runs\n' "${CRON:+$CRON
}" "$(fmt '+%M %H %d %m')" "$JOB" "$JOB" | crontab -
  echo "no 'at' found: added a one-shot cron line; remove it after it fires"
fi
trap - EXIT; rm -f "$FAILED"
# this restart replaces the session's other pending ones; one whose time has come may be the job we are running in
for OLD in "$DIR/restart-$SID."*.sh; do
  T=${OLD%.sh}; T=${T##*.}
  if [ "$OLD" = "$JOB" ] || [ "$T" -le "$(date +%s)" ]; then continue; fi
  if [ "$(uname)" = Darwin ]; then launchctl bootout "gui/$(id -u)/claude-usage-restart.$SID.$T" 2>/dev/null || true; fi
  rm -f "$OLD" "$HOME/Library/LaunchAgents/claude-usage-restart.$SID.$T.plist"
done
echo "restart scheduled for $(fmt '+%Y-%m-%d %H:%M') as $LABEL, log: $LOG"
