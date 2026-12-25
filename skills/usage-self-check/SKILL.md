---
name: usage-self-check
description: Let a long-running Claude Code agent check its own Claude plan usage (5-hour and weekly windows) and act before the limit: wrap up in-flight work, push, write a handover, and schedule its own restart for when the window resets. Use whenever an agent runs for hours, works through a queue, is a helper or builder that reports usage, hits or nears a usage limit, or the user asks to monitor usage, auto-restart, resume after the limit, or hand over near the cap, even if they never say "usage".
---

# Claude usage self-check and scheduled restart

A long-running agent that hits the plan limit mid-task loses time or work. Check usage on a schedule, stop starting work early, make everything durable, and put a restart on the calendar for when the binding window resets.

## Hooks (installed with the plugin)
Hooks are never given plan usage, so they act on the last saved reading (`~/.claude/usage-watch.json`):
- **During work:** one warning per window at 85% and again at 95%. When the reading is over 30 minutes old (10 minutes once a window is at 70%), they ask you to take a new one.
- **When you stop after a 95% warning:** they ask once for a resume note at `.usage-resume-<session id>.md` in the project folder. Do not commit it, except in a cloud session: there commit it to the working branch and push, or it is lost if the machine is replaced.
- **When the limit is hit, and on the next start or resume:** they record the hit, then point you at the note and ask you to check for scheduled tasks that were missed (section 5). A new session in the same project is told about a note another session left. Delete the note once you have picked the work up.

Thresholds and behaviour can be changed with `/usage-self-check:usage-config`; the values here are the defaults, and a hook message always wins over them. Subagents are not warned. If only this skill folder was copied, there are no hooks: follow the steps below yourself.

## 1. Read usage (use the first source that exists)
0. **Desktop app:** call `mcp__ccd_session_mgmt__get_usage` (load it with ToolSearch if needed). It returns the 5-hour, weekly and per-model weekly percentages with reset times, and a hook saves the result.
1. **Remote (cloud) session with the session tools:** call `get_session` with no arguments and take the id under `ccr.id` (the `session_…` form; ids from commit trailers or transcript file names give "resource not found"). Then `list_events` with `session_id`, `kinds: ["rate_limit_event"]`, `limit: 100`; the newest is the one with the latest `created_at`, often the last in the list. A small `limit` can return a page with no events, because the filter runs after the page is read. A hook saves the newest reading, so you can then run `scripts/usage_plan.py --file ~/.claude/usage-watch.json`. In `rate_limit_info.unifiedWindows`, `five_hour` and `seven_day` give `utilization` (0.57 means 57%) and `resetsAt` (unix seconds). If `list_events` is not available, `get_session`'s `external_metadata.rate_limit_info` still gives `status` (`allowed`, `allowed_warning`, `rejected`), `rateLimitType` and `resetsAt`, but no percentage.
2. **Terminal Claude Code on a Pro, Max or Ultra plan:** the status line input carries `rate_limits.five_hour` and `.seven_day` with `used_percentage` (0 to 100) and `resets_at` (epoch seconds). It appears only after the first API response, a window can be missing, and a window is dropped once its reset passes. Copy `scripts/statusline-tee.sh` to `~/.claude/`, because the plugin folder moves on every update, and set `bash ~/.claude/statusline-tee.sh` as the status line command (pass an existing status line command as its argument to keep it) so the JSON lands in a file (`~/.claude/usage-watch.json`) the agent can read. That bridge is an inferred pattern, not a documented one.
3. **Headless `claude -p`:** the status line does not run. `--output-format stream-json --verbose` emits `rate_limit_event` lines with both windows; pipe the output through `scripts/usage_hook.py stream` to save them and print only the result.
4. **Nothing scriptable:** `/usage` and `/status` are interactive only. The limit message itself, `Usage limit reached · limit resets 3:45pm`, is the last-resort signal. Reading local transcript files gives tokens and cost, never the plan percentage, and their format is internal and changes between versions.

## 2. Decide
Feed the reading to `scripts/usage_plan.py` (stdin or `--file`; it accepts every shape above; `--model ID` ignores weekly limits on other models; defaults warn 85, stop 95, wait limit 24h, buffer 3 min; it does not read the `usage-config` settings, so pass changed thresholds with `--warn`, `--stop` and `--max-wait-hours`):

| Decision | When | Do |
|---|---|---|
| `continue` | every window under the warning level | carry on, re-check before each new task and about every 30 minutes |
| `wrap_up` | a window at or past warn (or status `allowed_warning`) | finish what is in flight, start nothing new, keep the queue note current |
| `pause_and_restart` | a window at or past stop (or `rejected`) and its reset is within the wait limit | make everything durable (below), schedule the restart at `restart_at_epoch` if running unattended or the user asked for auto-resume, otherwise tell the user the reset time; end the turn |
| `handover` | at the limit and the reset is more than the wait limit away (a weekly window days out), or no reset time is known | hand over with the `usage-handoff` skill; do not sit and wait or schedule a restart |

The binding window is the one that must reset before work can resume: when both are stopped, the later reset wins. Percentages from different readings are estimates; stop earlier, not later.

## 3. Make it durable before pausing
Save files, and commit to the working branch if you are already allowed to. Push only if the user has allowed pushing; otherwise list what is uncommitted or unpushed in the note. For a `handover`, the `usage-handoff` skill says where the note goes and what is in it. For a restart, write a short resume note where the restart will find it: `.usage-resume-<session id>.md` in the project folder on a local machine (the hooks look there), or a file on a pushed branch or the scheduled message for a remote session: what is pushed with head SHAs read back from the remote, what is in flight, the next item, the lesson list. A restart is a fresh start of attention, not of state.

## 4. Schedule the restart (pick by environment)
- **Remote session with `send_later`:** `send_later` with `at` set to `restart_at_utc` and a message that says "usage window reset: read the resume note and continue". It delivers into this same session and survives container restarts. Use `create_trigger` to wake a different session. Confirm it with `list_triggers`. A reminder is dropped if its session is archived or deleted first, so tell the user to keep the session.
- **Local, session stays open:** interactive Claude Code on a subscription waits and continues by itself at a reset under 24 hours away (`Continuing automatically at 3:45pm · Esc to cancel`; setting `autoContinueAtUsageLimit`); it does not start a wait longer than 24 hours. For a longer wait, or to be explicit, use `CronCreate` with a one-shot cron at the restart time (session-scoped, restored on `--resume`, may fire up to 90 seconds early at :00 or :30) or `ScheduleWakeup` for a delay of an hour or less.
- **Local, session closed or headless:** `scripts/restart_at.sh EPOCH SESSION_ID "prompt"` schedules `claude -p --resume SESSION_ID "prompt"` with launchd on macOS, `at` or one-shot cron elsewhere. Run it from the project directory. The machine must be on, and nobody is there to approve permission prompts, so the resumed session can only use tools that are already allowed. Output goes to `~/.claude/usage-watch/restart.log`. A new restart replaces the session's earlier pending one. If a restart fails, the next session that starts is told.
- **Cloud scheduled tasks** (routines) run in a fresh clone, have a one-hour minimum, and are rejected while the usage limit is hit; use them only for a restart at least an hour after the reset.

**Always confirm the restart exists** before saying it is set: read it back from the scheduler (`launchctl print gui/$(id -u)/LABEL` with the label that `restart_at.sh` printed, `atq`, `CronList`, or the tool's own list).

**If scheduling is refused or fails**, for example because the account needs a trusted device, sign-in or approval, do not retry the same call and do not try to get around the check. Use the next one that this session has:
1. Another scheduler from the list above that does not need it: on the user's own computer `scripts/restart_at.sh`; in an open session `CronCreate` or `ScheduleWakeup`, which only work while that session stays alive, so say so.
2. If none is left, there is no restart. Say plainly **"No restart is set"**, why, and what would fix it (approving this device, for example). Give the reset time in the user's local time, the path to the resume note, and one line to paste: `Read <path to the note> and continue from the next step.` Send a push notification as well if a tool for it is available.

On restart: read usage again first. If the window has not actually reset (status still rejected, reset time moved), schedule again from the new reading; never loop faster than every few minutes.

## 5. After a limit, check for missed scheduled tasks
Tasks due while usage was out may have failed or never started. Look at what was due between the limit and now, using the sources this session has:
- **Desktop app tasks:** `mcp__scheduled-tasks__list_scheduled_tasks`, then `list_task_runs` for each enabled task that was due. Look for `failed`, `stopped` and `incomplete` runs and for `skipped` entries. A task whose `waiting` says it will be retried is handled by the app: leave it.
- **This session's own jobs:** `CronList`. A one-shot job that is gone may have fired into the limit; a past one that is still listed did not run.
- **Cloud tasks and `send_later` reminders:** `list_triggers` in a cloud session, or `RemoteTrigger` with `list` and `list_runs`. Compare `last_fired_at` and `last_run.status` with the schedule. An `ended_reason` such as `auto_disabled_session_gone` means a reminder was dropped because its session no longer existed. A run refused before it started leaves no row, so compare against the schedule.

Tell the user what was missed, when it was due and why. Run a missed task again only if it is still useful, nothing will retry it, and it only reads or writes local files. Ask first if it sends, posts, publishes, buys or deletes anything, or if its next run is soon enough to cover it. Run each task once, however many times it was missed. If nothing was missed, say so in one line.

## Limits
- Headless `claude -p` behaviour at a limit is not documented: treat a non-zero exit with a limit message as the signal and parse the reset time from the text if present.
- Team and Enterprise plans may not populate `rate_limits`; fall back to the status text or the limit message.
- A usage reading is a snapshot; between checks the agent can burn several percent, which is why wrap-up starts at 85, not 95.
