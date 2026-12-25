#!/usr/bin/env python3
"""Hook side of the usage self-check. Hook JSON on stdin; prints hook output JSON, or nothing.

  PostToolUse (usage tools) save the reading the agent just took
  PostToolBatch            warn once per window and level; ask for a new reading when the last one is old
  Stop                     after a pause or handover warning, ask once for a resume note
  StopFailure              remember that the limit was hit, so that missed scheduled tasks are checked afterwards
  SessionStart             point a resumed session at its resume note, or a new one at a note left in the project

Hooks are never given plan usage, so they act on the last saved reading.
`usage_hook.py stream` instead filters `claude -p --output-format stream-json`, saving each rate_limit_event.
Any error exits 0 silently: a usage helper must never break a session.
"""
import glob, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import usage_config, usage_plan as up

WATCH = os.path.expanduser(os.environ.get("USAGE_WATCH_FILE") or "~/.claude/usage-watch.json")
STATE_DIR = os.path.splitext(WATCH)[0]
CLOUD = os.environ.get("CLAUDE_CODE_REMOTE") == "true"
# files that exist only on a cloud machine are lost when it is replaced
KEEP_NOTE = "commit it to the working branch and push, because this cloud machine can be replaced" if CLOUD else "do not commit it"

def save(path, data):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)

def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0

def find_readings(x, created=None):
    """Every usage reading in a tool response as (time taken or None, reading), however the response wraps it."""
    if isinstance(x, str):
        try:
            x = json.loads(x)
        except ValueError:
            return []
    if isinstance(x, dict):
        created = x.get("created_at") or created
        for key in ("plan", "rate_limit_info"):
            if isinstance(x.get(key), dict):
                return [(created, {key: x[key]})]
        x = list(x.values())
    return [r for v in x for r in find_readings(v, created)] if isinstance(x, list) else []

def record(response, now):
    best = None
    for created, reading in find_readings(response):
        # a bare "allowed" has no percentage: it says nothing about how close the limit is
        if any(w["pct"] is not None or w["status"] in ("rejected", "allowed_warning") for w in up.windows_from(reading).values()):
            at = min(up.epoch(created) if isinstance(created, str) else now, now)
            if not best or at > best[0]:
                best = (at, reading)
    if best and best[0] >= int(mtime(WATCH)):
        save(WATCH, best[1])
        os.utime(WATCH, (best[0], best[0]))  # an old event must not look like a fresh reading

def context(event, text):
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}

def missed(since, conf):
    return "" if not conf["missed_tasks"] else (f"Then check for scheduled tasks that failed or were skipped since {up.utc(since)}, as section 5 of the usage-self-check skill "
            "describes, and tell the user what was missed. ")

def on_batch(d, st, note, now, conf):
    hit = st.pop("limit_hit", None)
    if hit:  # the session stayed open and carried on after the reset, so there was no SessionStart
        return context("PostToolBatch", f"Usage self-check: this session hit a usage limit at {up.utc(hit)} and is running again. "
                       "Take a new usage reading. " + missed(hit, conf))
    st.setdefault("asked_at", now)  # the first request for a reading comes one interval into the session
    windows = up.windows_from(load(WATCH))
    live = {n: w for n, w in windows.items() if w["resets_at"] and w["resets_at"] > now}
    # readings go out of date faster near the limit
    max_age = conf["check_minutes"] * (20 if any((w["pct"] or 0) >= 70 for w in live.values()) else 60)
    r = up.decide(live, now, conf["warn"], conf["stop"], conf["max_wait_hours"], model=str(d.get("model") or ""))
    key = None
    if r["decision"] != "continue":
        w = live[r["binding_window"]]
        key = f"{r['decision']}:{r['binding_window']}:{round(w['resets_at'] / 3600)}"
    stale = not live or now - mtime(WATCH) > max_age
    # usage cannot fall before the reset, so an old reading over a threshold still counts
    if stale and (not key or key in st.get("warned", [])):
        # two requests without a reading: this session has no source, so stop asking
        if now - st["asked_at"] < max_age or st.get("asks", 0) >= 2:
            return None
        st["asked_at"] = now
        st["asks"] = st.get("asks", 0) + 1
        return context("PostToolBatch", "Usage self-check: there is no recent plan usage reading. Before starting new work, take one: "
            + ("call get_session with no arguments for this session's id, then list_events with that session_id, kinds [\"rate_limit_event\"] and limit 100 (a hook records the newest); otherwise " if CLOUD else "in the desktop app call mcp__ccd_session_mgmt__get_usage (load it with ToolSearch if needed; a hook records the result); elsewhere ")
            + "follow section 1 of the usage-self-check skill. If no source is available here, carry on.")
    if not stale:
        st.pop("asks", None)
    if not key or key in st.setdefault("warned", []):
        return None
    st["warned"].append(key)
    if r["decision"] == "wrap_up":
        todo = "Finish what is in flight, start nothing new, and tell the user."
    else:
        # a cloud machine runs on UTC, which is not the user's local time
        local = "" if CLOUD or "restart_at_epoch" not in r else time.strftime("%Y-%m-%d %H:%M local time, ", time.localtime(r["restart_at_epoch"]))
        st["pause"] = {"at": now, "until": w["resets_at"]}
        todo = (f"Start nothing new. If work is unfinished, make it durable and write a resume note to {note} (what is done, what is in flight, "
                f"the next step; {KEEP_NOTE}). Tell the user when the window resets, then end the turn. "
                + ("Do not schedule a restart: the user has switched that off." if r["decision"] == "pause_and_restart" and conf["auto_restart"] == "never" else
                   ("Before ending, " if conf["auto_restart"] == "always" else "Only if you are running unattended or the user asked for auto-resume, ")
                   + f"schedule a restart for {r['restart_at_utc']} ({local}epoch {r['restart_at_epoch']}) as section 4 of the usage-self-check skill describes."
                   if r["decision"] == "pause_and_restart" else
                   "The reset is too far away to wait for, so do not schedule a restart: hand unfinished work over with the usage-self-check:usage-handoff skill. "
                   + f"It is now {up.utc(now)}. "
                   + ("Only this model is at its limit, so suggest that the user switches model and continues here."
                      if r["other_model_can_continue"] else "Another limit is reached too, so switching model only helps once that one has reset."
                      if w.get("model") else "Other Claude agents on this account share the limit, so ask the user who takes over: "
                      "another account, another tool, or themselves.")))
    pct = ("near" if r["decision"] == "wrap_up" else "at") + " its limit" if w["pct"] is None else f"{w['pct']:.0f}% used"
    return context("PostToolBatch", f"Usage self-check: {r['decision']}. {r['binding_window']} is {pct}, resets {up.utc(w['resets_at'])}. {todo}")

def on_stop(d, st, note, now):
    p = st.get("pause")
    if d.get("stop_hook_active") or not p or p["until"] <= now or mtime(note) >= p["at"]:
        return None
    del st["pause"]  # ask once only
    return {"decision": "block", "reason": f"Usage is at the limit and there is no resume note. If work is unfinished, write one to {note} "
            f"(what is done, what is in flight, the next step; {KEEP_NOTE}), then stop. If nothing is unfinished, just stop."}

def prune(now):
    for name in os.listdir(STATE_DIR) if os.path.isdir(STATE_DIR) else []:
        p = os.path.join(STATE_DIR, name)
        if name.endswith(".json") and now - mtime(p) > 14 * 86400:  # past the longest window
            os.remove(p)

def on_session_start(st, note, conf):
    hit = st.pop("limit_hit", None)
    if not hit and not os.path.exists(note):
        # the name goes into the agent's context and may come from a cloned repository: accept only names the hooks write
        others = [p for p in glob.glob(os.path.join(glob.escape(os.path.dirname(note)), ".usage-resume-*.md"))
                  if re.fullmatch(r"\.usage-resume-[A-Za-z0-9_-]+\.md", os.path.basename(p))]
        if not others:
            return None
        other = max(others, key=mtime)
        return context("SessionStart", f"Usage self-check: another session stopped at a usage limit and left a handoff note from {up.utc(mtime(other))} at {other}. "
                       "Mention it to the user. Continue from it only if they ask, and delete it once you have picked the work up.")
    text = "Usage self-check: "
    if hit:
        text += f"this session hit a usage limit at {up.utc(hit)}. Take a new usage reading before continuing. "
        text += missed(hit, conf)
    if os.path.exists(note):
        text += f"A resume note from {up.utc(mtime(note))} is at {note}. Read it, and delete it once you have picked the work up. "
        if not hit:
            text += missed(mtime(note), conf)
    return context("SessionStart", text)

def notices(event, st, bad):
    """Things that went wrong out of sight, for the agent to pass on: (text, files to delete once told)."""
    text, told = "", []
    # only the path: the problem can quote a project file, which may come from a cloned repository
    new = [path for path, _ in bad if path not in st.get("told_bad", [])]
    if new:
        st["told_bad"] = st.get("told_bad", []) + new
        text += f"Usage self-check: {' and '.join(new)} has a mistake, so its thresholds are ignored. Tell the user, and that /usage-self-check:usage-config shows what is wrong. "
    for sid, when, why, path in usage_config.failed_restarts() if event == "SessionStart" else []:
        text += f"Usage self-check: the scheduled restart of session {sid} failed at {up.utc(when)} ({why}). Tell the user; details are in {usage_config.JOBS}/restart.log. "
        told.append(path)
    return text, told

def handle(d, now):
    event, sid = d.get("hook_event_name"), d.get("session_id") or ""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", sid):
        return None
    if event == "PostToolUse":
        record(d.get("tool_response"), now)
        return None
    if d.get("agent_id"):  # the main session decides when to pause, not its subagents
        return None
    conf, _, bad = usage_config.load()
    if not conf["enabled"]:
        return None
    path = os.path.join(STATE_DIR, sid + ".json")
    # in the project, because writing under ~/.claude needs approval even in accept-edits mode
    note = os.path.join(os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd") or STATE_DIR, f".usage-resume-{sid}.md")
    st = load(path)
    before = json.dumps(st)
    out = None
    if event == "PostToolBatch":
        out = on_batch(d, st, note, now, conf)
    elif event == "Stop":
        out = on_stop(d, st, note, now)
    elif event == "SessionStart":
        out = on_session_start(st, note, conf)
        prune(now)
    elif event == "StopFailure" and d.get("error") == "rate_limit":
        st.setdefault("limit_hit", now)  # keep the first: tasks may have been missed since then
    told = []
    if event in ("SessionStart", "PostToolBatch"):
        text, told = notices(event, st, bad)
        if text and out:
            out["hookSpecificOutput"]["additionalContext"] += " " + text
        elif text:
            out = context(event, text)
    # print first: a message that was not delivered must be sent again
    if out:
        print(json.dumps(out), flush=True)
    if json.dumps(st) != before:
        save(path, st)
    for p in told:
        os.remove(p)

def stream():
    for line in sys.stdin:
        try:
            e = json.loads(line)
        except ValueError:
            print(line, end="", flush=True)
            continue
        if e.get("type") == "rate_limit_event":
            save(WATCH, e)
        elif e.get("type") == "result":
            print(e.get("result") or json.dumps(e), flush=True)

if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["stream"]:
            stream()
        else:
            handle(json.load(sys.stdin), int(time.time()))
    except Exception as e:
        if os.environ.get("USAGE_WATCH_DEBUG"):
            print(repr(e), file=sys.stderr)
    sys.exit(0)
