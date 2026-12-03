# claude-code-usage-self-check

A Claude Code skill for agents that run for hours: check your own plan usage (the 5-hour and weekly windows), stop starting work before the limit, make everything durable, and schedule your own restart for when the window resets.

## Why
A long-running agent that hits the usage limit mid-task wastes time or loses work. This skill gives it a routine: read usage, decide (continue, wrap up, pause and restart, or hand over), save its state, and put a restart on the calendar at the window's reset time.

## Install
- As a plugin: `/plugin marketplace add paulagnivo/claude-code-usage-self-check`, then `/plugin install claude-code-usage-self-check@claude-code-usage-self-check`.
- Or copy `skills/claude-code-usage-self-check/` into your agent's skills directory.
- Needs `bash`, `python3`, and for local restarts `at` (or cron). Check it works: `python3 skills/claude-code-usage-self-check/tests/test_usage_plan.py`.

## How an agent uses it
1. **Read usage.** Remote (cloud) sessions: `get_session` then `list_events` for `rate_limit_event` gives utilization and reset times per window. Local Claude Code on Pro, Max or Ultra: set `scripts/statusline-tee.sh` as the status line command so `rate_limits` lands in `~/.claude/usage-watch.json`. `/usage` is interactive only.
2. **Decide.** `python3 scripts/usage_plan.py < reading.json` prints `continue`, `wrap_up`, `pause_and_restart` (with the restart time) or `handover`. Defaults: warn at 85%, stop at 95%, wait at most 24 hours, 3 minute buffer after the reset. All are flags.
3. **Make it durable.** Push everything and write a short resume note before pausing.
4. **Schedule the restart.** Remote sessions: `send_later` at the restart time. Local, session open: Claude Code waits by itself under 24 hours, or use `CronCreate` / `ScheduleWakeup`. Local, closed: `scripts/restart_at.sh EPOCH SESSION_ID "prompt"` runs `claude -p --resume` with `at`.
5. **On restart,** read usage again; if the window has not actually reset, schedule again.

Example:
```
echo '{"rate_limits":{"five_hour":{"used_percentage":97,"resets_at":1796299200}}}' | python3 skills/claude-code-usage-self-check/scripts/usage_plan.py
```

## What it relies on, and what it does not
- The status line `rate_limits` object (`five_hour` and `seven_day`, `used_percentage`, `resets_at`) is the only documented machine-readable source for the percentages. It appears for Pro, Max and Ultra subscribers after the first API response, a window can be missing, and a window disappears once it resets.
- Piping the status line JSON into a file for an agent to read is an inferred pattern, not a documented one.
- `/usage` and `/status` are not scriptable. Local transcript files give tokens and cost, not the plan percentage.
- Behaviour of headless `claude -p` at a limit is not documented here: treat a non-zero exit with a limit message as the signal.
- Team and Enterprise plans may not populate `rate_limits`.

## License
MIT, see `LICENSE`.
