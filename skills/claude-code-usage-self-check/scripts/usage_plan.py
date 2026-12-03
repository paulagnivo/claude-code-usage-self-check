#!/usr/bin/env python3
"""Turn a Claude plan-usage reading into a decision: continue, wrap_up, pause_and_restart or handover.

Reads JSON on stdin (or --file) in any of three shapes and prints one JSON object.
  1. Remote-session event (newest rate_limit_event): {"rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": 0.57, "resetsAt": 1796299200}, "seven_day": {...}}}}
     (the event may sit inside {"events": [...]}; the first one is the newest)
  2. Status line input: {"rate_limits": {"five_hour": {"used_percentage": 57, "resets_at": 1796299200}, "seven_day": {...}}}
  3. Minimal get_session reading (no percentage): {"rate_limit_info": {"status": "allowed_warning", "rateLimitType": "five_hour", "resetsAt": 1796299200}}
Usage: usage_plan.py [--file F] [--warn 85] [--stop 95] [--max-wait-hours 24] [--buffer-min 3] [--now EPOCH]
"""
import argparse, json, sys, time

def pct_of(w):
    if "used_percentage" in w:
        return float(w["used_percentage"])
    if "utilization" in w:
        u = float(w["utilization"])
        return u * 100 if u <= 1.0 else u
    return None

def windows_from(data):
    """Return {name: {"pct": float|None, "resets_at": int|None, "status": str|None}}."""
    if isinstance(data, dict) and isinstance(data.get("events"), list) and data["events"]:
        data = data["events"][0]
    if isinstance(data, dict) and "payload" in data and isinstance(data["payload"], dict):
        data = data["payload"]
    out = {}
    info = data.get("rate_limit_info") if isinstance(data, dict) else None
    unified = (info or {}).get("unifiedWindows") if isinstance(info, dict) else None
    if isinstance(unified, dict):
        for name, w in unified.items():
            out[name] = {"pct": pct_of(w), "resets_at": w.get("resetsAt"), "status": w.get("status")}
        return out
    limits = data.get("rate_limits") if isinstance(data, dict) else None
    if isinstance(limits, dict):
        for name in ("five_hour", "seven_day"):
            w = limits.get(name)
            if isinstance(w, dict):
                out[name] = {"pct": pct_of(w), "resets_at": w.get("resets_at"), "status": None}
        return out
    if isinstance(info, dict) and info.get("resetsAt"):
        name = info.get("rateLimitType") or "five_hour"
        out[name] = {"pct": None, "resets_at": info.get("resetsAt"), "status": info.get("status")}
    return out

def utc(ts):
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts))

def decide(windows, now, warn=85.0, stop=95.0, max_wait_h=24.0, buffer_min=3.0):
    live = {n: w for n, w in windows.items() if not w["resets_at"] or w["resets_at"] > now}
    if not live:
        return {"decision": "continue", "reason": "no usable window (none reported, or all already reset)"}
    def level(w):
        st = (w["status"] or "").lower()
        if st == "rejected" or (w["pct"] is not None and w["pct"] >= stop):
            return 2
        if st == "allowed_warning" or (w["pct"] is not None and w["pct"] >= warn):
            return 1
        return 0
    stops = {n: w for n, w in live.items() if level(w) == 2}
    warns = {n: w for n, w in live.items() if level(w) == 1}
    snapshot = {n: {"pct": None if w["pct"] is None else round(w["pct"], 1), "resets_at_utc": utc(w["resets_at"]) if w["resets_at"] else None,
                    "minutes_to_reset": round((w["resets_at"] - now) / 60) if w["resets_at"] else None, "status": w["status"]} for n, w in live.items()}
    if stops:
        # every stopped window must have reset before work can resume, so wait for the latest
        name, w = max(stops.items(), key=lambda kv: kv[1]["resets_at"] or 0)
        restart = (w["resets_at"] + buffer_min * 60) if w["resets_at"] else None
        res = {"decision": "pause_and_restart", "binding_window": name, "windows": snapshot}
        if restart is None:
            res.update(decision="handover", reason=f"{name} is at its limit and no reset time is known")
            return res
        res.update(restart_at_epoch=int(restart), restart_at_utc=utc(restart))
        if (restart - now) / 3600.0 > max_wait_h:
            res.update(decision="handover", reason=f"{name} is at its limit and resets in {round((restart-now)/3600,1)}h, longer than the {max_wait_h}h wait limit: hand the work to another agent or the owner")
        else:
            res.update(reason=f"{name} is at its limit: push everything, then restart at {res['restart_at_utc']}")
        return res
    if warns:
        name, w = max(warns.items(), key=lambda kv: (kv[1]["pct"] or 0))
        return {"decision": "wrap_up", "binding_window": name, "windows": snapshot,
                "reason": f"{name} is past the warning level: finish what is in flight, start nothing new"}
    return {"decision": "continue", "windows": snapshot, "reason": "all windows under the warning level"}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file"); ap.add_argument("--warn", type=float, default=85.0); ap.add_argument("--stop", type=float, default=95.0)
    ap.add_argument("--max-wait-hours", type=float, default=24.0); ap.add_argument("--buffer-min", type=float, default=3.0)
    ap.add_argument("--now", type=int, default=int(time.time()))
    a = ap.parse_args()
    raw = open(a.file).read() if a.file else sys.stdin.read()
    try:
        data = json.loads(raw)
    except ValueError:
        print(json.dumps({"decision": "continue", "reason": "input was not JSON: treat usage as unknown and keep going carefully"})); return 0
    print(json.dumps(decide(windows_from(data), a.now, a.warn, a.stop, a.max_wait_hours, a.buffer_min), indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
