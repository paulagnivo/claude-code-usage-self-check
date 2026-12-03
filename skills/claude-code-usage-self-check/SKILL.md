---
name: claude-code-usage-self-check
description: Let a long-running Claude Code agent check its own Claude plan usage (5-hour and weekly windows) and act before the limit: wrap up in-flight work, push, write a handover, and schedule its own restart for when the window resets. Use whenever an agent runs for hours, works through a queue, is a helper or builder that reports usage, hits or nears a usage limit, or the user asks to monitor usage, auto-restart, resume after the limit, or hand over near the cap, even if they never say "usage".
---

# Claude usage self-check and scheduled restart

A long-running agent that hits the plan limit mid-task loses time or work. Check usage on a schedule, stop starting work early, make everything durable, and put a restart on the calendar for when the binding window resets.

## 1. Read usage (use the first source that exists)
1. **Remote (cloud) session with the session tools:** call `get_session` with no arguments and take the id under `ccr.id` (the `session_…` form; ids from commit trailers or transcript file names give "resource not found"). Then `list_events` with `session_id`, `kinds: ["rate_limit_event"]`, `limit: 100`; the top of the list is the newest, confirm with `created_at`. In `rate_limit_info.unifiedWindows`, `five_hour` and `seven_day` give `utilization` (0.57 means 57%) and `resetsAt` (unix seconds). If `list_events` is not available, `get_session`'s `external_metadata.rate_limit_info` still gives `status` (`allowed`, `allowed_warning`, `rejected`), `rateLimitType` and `resetsAt`, but no percentage.
2. **Local Claude Code on a Pro, Max or Ultra plan:** the status line input carries `rate_limits.five_hour` and `.seven_day` with `used_percentage` (0 to 100) and `resets_at` (epoch seconds). It appears only after the first API response, a window can be missing, and a window is dropped once its reset passes. Use `scripts/statusline-tee.sh` as the status line command so the JSON lands in a file (`~/.claude/usage-watch.json`) the agent can read. That bridge is an inferred pattern, not a documented one.
3. **Nothing scriptable:** `/usage` and `/status` are interactive only. The limit message itself, `Usage limit reached · limit resets 3:45pm`, is the last-resort signal. Reading local transcript files gives tokens and cost, never the plan percentage, and their format is internal and changes between versions.

## 2. Decide
Feed the reading to `scripts/usage_plan.py` (stdin or `--file`; it accepts all three shapes above; defaults warn 85, stop 95, wait limit 24h, buffer 3 min):

| Decision | When | Do |
|---|---|---|
| `continue` | every window under the warning level | carry on, re-check before each new task and about every 30 minutes |
| `wrap_up` | a window at or past warn (or status `allowed_warning`) | finish what is in flight, start nothing new, keep the queue note current |
| `pause_and_restart` | a window at or past stop (or `rejected`) and its reset is within the wait limit | make everything durable (below), schedule the restart at `restart_at_epoch`, end the turn |
| `handover` | at the limit and the reset is more than the wait limit away (a weekly window days out), or no reset time is known | make everything durable and hand over to another agent or the owner; do not sit and wait |

The binding window is the one that must reset before work can resume: when both are stopped, the later reset wins. Percentages from different readings are estimates; stop earlier, not later.

## 3. Make it durable before pausing
Push every branch and commit, nothing unpushed. Write a short resume note somewhere the restart will find it (a file on a pushed branch, a PR comment, or the scheduled message itself): what is pushed with head SHAs read back from the remote, what is in flight, the next item, the lesson list. A restart is a fresh start of attention, not of state.

## 4. Schedule the restart (pick by environment)
- **Remote session with `send_later`:** `send_later` with `at` set to `restart_at_utc` and a message that says "usage window reset: read the resume note and continue". It delivers into this same session and survives container restarts. Use `create_trigger` to wake a different session.
- **Local, session stays open:** interactive Claude Code on a subscription waits and continues by itself at a reset under 24 hours away (`Continuing automatically at 3:45pm · Esc to cancel`; setting `autoContinueAtUsageLimit`); it does not start a wait longer than 24 hours. For a longer wait, or to be explicit, use `CronCreate` with a one-shot cron at the restart time (session-scoped, restored on `--resume`, may fire up to 90 seconds early at :00 or :30) or `ScheduleWakeup` for a delay of an hour or less.
- **Local, session closed or headless:** `scripts/restart_at.sh EPOCH SESSION_ID "prompt"` schedules `claude -p --resume SESSION_ID "prompt"` with `at` (or one-shot cron). The machine must be on.
- **Cloud scheduled tasks** (routines) run in a fresh clone, have a one-hour minimum, and are rejected while the usage limit is hit; use them only for a restart at least an hour after the reset.
On restart: read usage again first. If the window has not actually reset (status still rejected, reset time moved), schedule again from the new reading; never loop faster than every few minutes.

## Limits
- Headless `claude -p` behaviour at a limit is not documented: treat a non-zero exit with a limit message as the signal and parse the reset time from the text if present.
- Team and Enterprise plans may not populate `rate_limits`; fall back to the status text or the limit message.
- A usage reading is a snapshot; between checks the agent can burn several percent, which is why wrap-up starts at 85, not 95.
