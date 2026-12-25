---
name: usage-config
description: "Show or change the usage self-check settings: warning and pause thresholds, how long to wait before handing off, automatic restart, and switching the hooks on or off."
argument-hint: "[warn 80] [stop 92] [auto_restart ask|always|never] [--project] | on | off | reset"
disable-model-invocation: true
---

The user asked to see or change the usage self-check settings. Their arguments: $ARGUMENTS

1. If they gave no arguments and the desktop tool `mcp__ccd_session_mgmt__get_usage` is available, call it first so the usage shown is current.
2. From the project folder, run this script. With no arguments it only shows the settings. Otherwise pass theirs, turning plain words into the setting names it lists ("warn me at 80" is `warn 80`), and add `--project` only if they asked for this project alone:

   `python3 "${CLAUDE_SKILL_DIR}/../usage-self-check/scripts/usage_config.py" [arguments]`
3. Report the result briefly. If it says nothing was changed, give the reason. Do not edit the settings files by hand.

`on` and `off` apply to this project. Project settings live in `.claude/usage-self-check.json`; commit that file if cloud sessions or teammates should use them.
