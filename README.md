# usage-self-check

A Claude Code skill for agents that run for hours: check your own plan usage (the 5-hour and weekly windows), stop starting work before the limit, make everything durable, and schedule your own restart for when the window resets.

## Why
A long-running agent that hits the usage limit mid-task wastes time or loses work. This skill gives it a routine: read usage, decide (continue, wrap up, pause and restart, or hand over), save its state, and put a restart on the calendar at the window's reset time.

## Install
- As a plugin: `/plugin marketplace add paulagnivo/claude-code-usage-self-check`, then `/plugin install usage-self-check@usage-self-check`.
- Or copy `skills/usage-self-check/` into your agent's skills directory.
- Needs `bash`, `python3`, and for local restarts launchd (macOS), `at` or cron. Check it works: `python3 -m unittest discover -s skills/usage-self-check/tests`.

## How an agent uses it
1. **Read usage.** Desktop app: the `get_usage` session tool. Remote (cloud) sessions: `get_session` then `list_events` for `rate_limit_event` gives utilization and reset times per window. Local Claude Code on Pro, Max or Ultra: copy `scripts/statusline-tee.sh` to `~/.claude/` and set it as the status line command, so `rate_limits` lands in `~/.claude/usage-watch.json` (see below). Headless: `rate_limit_event` in the `stream-json` output. `/usage` is interactive only.
2. **Decide.** `python3 scripts/usage_plan.py < reading.json` prints `continue`, `wrap_up`, `pause_and_restart` (with the restart time) or `handover`. Defaults: warn at 85%, stop at 95%, wait at most 24 hours, 3 minute buffer after the reset. All are flags.
3. **Make it durable.** Commit, push if you have allowed pushing, and write a short resume note before pausing.
4. **Schedule the restart.** Remote sessions: `send_later` at the restart time. Local, session open: Claude Code waits by itself under 24 hours, or use `CronCreate` / `ScheduleWakeup`. Local, closed: `scripts/restart_at.sh EPOCH SESSION_ID "prompt"` runs `claude -p --resume` with launchd on macOS, `at` or cron elsewhere.
5. **On restart,** read usage again; if the window has not actually reset, schedule again. Then check for scheduled tasks that failed or were skipped while usage was out, and report them. Missed tasks that send, publish or delete anything are never rerun without asking.

## Hooks
Installing the plugin turns these on in every session. They need `python3` and stay silent on any error.

| Event | What happens |
|---|---|
| `PostToolBatch` | Warns the agent once per window at 85% (wrap up) and 95% (pause or hand over). Asks for a new reading when the last one is old. |
| `PostToolUse` on `get_usage`, `get_session` or `list_events` | Saves the newest reading. |
| `Stop` | After a 95% warning, asks once for a resume note, `.usage-resume-<session id>.md` in the project folder. |
| `StopFailure`, `SessionStart` | Records that the limit was hit, then points the resumed session at its note and has it check for scheduled tasks missed in the meantime, or points a new session in the project at a note left there. `SessionStart` also reports a local restart that failed. |

Hooks are not given plan usage. They prompt the agent to look, and the agent's call supplies the number: `get_usage` in the desktop app, `list_events` in a cloud session.

### Cloud sessions
Plugins installed on your computer do not reach cloud sessions. Add this one to your claude.ai account at [claude.ai/customize/plugins](https://claude.ai/customize/plugins), then start a new session. Differences there:
- Resume notes are committed to the working branch and pushed, because a cloud machine can be replaced and unpushed files are lost.
- Your settings in `~/.claude` are not read. Use `--project` and commit `.claude/usage-self-check.json`.
- Restarts use the session tools, never the local script.

### Settings
`/usage-self-check:usage-config` shows current usage, the settings and any local restart that is scheduled. Add values to change them:

| Command | Effect |
|---|---|
| `/usage-self-check:usage-config warn 80 stop 92` | Change the thresholds of the hooks in every project (`usage_plan.py` run by hand takes flags instead) |
| `... auto_restart always` | `ask` (default: only if unattended or requested), `always` or `never` |
| `... max_wait_hours 6 check_minutes 15 missed_tasks off` | Other settings |
| `... --project warn 80` | This project only, in `.claude/usage-self-check.json` |
| `... off`, `... on` | Switch the hooks off or on in this project |
| `... reset` | Remove the settings for every project |
| `... reset --project` | Remove this project's settings, including `off` |

Settings for every project are kept in `~/.claude/usage-self-check.json`. Project settings win, except that a project cannot loosen an `auto_restart` you have set for every project. A file with a mistake in it is ignored, apart from `off` and `auto_restart never`, and the agent tells you about it.

### If a restart cannot be scheduled
Some schedulers refuse, for example until a device is trusted. The agent then tries the next one that works without it, confirms the restart really exists, and otherwise tells you plainly that no restart is set and when to come back.

### Handing off
When the reset is more than 24 hours away, the hooks send the agent to the bundled `usage-handoff` skill. It writes a note that another account, another tool or you can continue from. You can also run it yourself: `/usage-self-check:usage-handoff codex`.

### Terminal status line
Copy the script out of the plugin (its folder moves on every update) and set it in `~/.claude/settings.json`. To keep a status line you already have, pass its command as the argument:
```
"statusLine": {"type": "command", "command": "bash ~/.claude/statusline-tee.sh 'your existing command'"}
```

## Example
```
echo '{"rate_limits":{"five_hour":{"used_percentage":97,"resets_at":1796299200}}}' | python3 skills/usage-self-check/scripts/usage_plan.py --now 1796290000
```

## What it relies on, and what it does not
- The status line `rate_limits` object (`five_hour` and `seven_day`, `used_percentage`, `resets_at`) is the only documented source for the percentages. The desktop `get_usage` tool and the headless `rate_limit_event` were observed working (Claude Code 2.1.353), not found in the docs. It appears for Pro, Max and Ultra subscribers after the first API response, a window can be missing, and a window disappears once it resets.
- Piping the status line JSON into a file for an agent to read is an inferred pattern, not a documented one.
- `/usage` and `/status` are not scriptable. Local transcript files give tokens and cost, not the plan percentage.
- Behaviour of headless `claude -p` at a limit is not documented here: treat a non-zero exit with a limit message as the signal.
- Team and Enterprise plans may not populate `rate_limits`.

## License
MIT, see `LICENSE`. The `usage-handoff` skill is adapted from `handoff` in [mattpocock/skills](https://github.com/mattpocock/skills), also MIT: see `skills/usage-handoff/NOTICE.md`.
