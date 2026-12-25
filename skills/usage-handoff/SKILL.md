---
name: usage-handoff
description: "Write a handoff note when a Claude plan usage limit stops the work and the reset is too far away to wait for, so another account, another tool or the user can continue. Use when the usage self-check hook says handover, when the weekly limit is reached or close, or when the user asks to hand work over because of usage limits."
argument-hint: "Who or what takes over?"
---

# Usage handoff

You are nearly out of usage and may be cut off mid-sentence. Write the note first, in one go, from what you already know. Do not explore, run long checks or start new work.

## 1. Write the note
Save it to the path the usage hook gave you, else `.usage-resume-${CLAUDE_SESSION_ID}.md` in the project folder. Not the temp folder: it may be cleared before the reset. Do not commit it, except in a cloud session: there commit it to the working branch and push, because the machine can be replaced.

Write for a reader who has none of this conversation and may not be Claude:

- **Written at:** date and time, and why the work stopped (which limit, when it resets). Say that every claim was true then, and that branches, PRs and issues should be checked before acting on them.
- **Goal:** what the user asked for, and what done looks like.
- **State:** done, in flight, not started. Give the folder, branch, last commit, and anything uncommitted or unpushed.
- **Decisions:** choices already made and why, what was tried and failed, and anything the user ruled out.
- **Next step:** the single next action, then the rest in order.
- **How to check:** the exact commands, and which of them passed.
- **Needs the user:** open questions, and approvals the next agent must ask for again. Permission given here does not carry over.
- **Suggested skills:** only if useful, with a few words on what each does, since the next tool may not have them.

Point to specs, plans, issues, commits and diffs by path or URL instead of copying them. Leave out API keys, passwords and personal information.

If arguments were passed, they say who takes over: tailor the note to them.

## 2. Make the work durable
Save files. Commit to the working branch if you are already allowed to, and push only if the user has allowed pushing. Otherwise list what is uncommitted in the note.

## 3. Tell the user, then stop
Give the reset time, the path to the note, and who can take over:

- **Only one model's weekly limit is reached:** switch model and continue in this session. No handoff is needed.
- **The whole plan's limit is reached:** another account, another tool (Codex, for example) or the user. Other Claude agents on this account share the limit.

Finish with a line they can paste to whoever takes over: `Read <full path to the note>, check its claims against the current state, then continue from the next step.` If that is on another machine, say that the note and any unpushed work must be copied there.

Do not schedule a restart or wait for the reset.
