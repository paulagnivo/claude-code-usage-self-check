#!/usr/bin/env python3
"""Show or change the usage self-check settings.

usage_config.py                      show usage, settings and scheduled restarts
usage_config.py warn 80 stop 92      change settings for every project
usage_config.py --project warn 80    change them for this project only (.claude/usage-self-check.json, can be committed)
usage_config.py off | on             switch the hooks off or on in this project
usage_config.py reset [--project]    go back to the defaults
"""
import glob, json, os, re, sys, time

DEFAULTS = {"enabled": True, "warn": 85, "stop": 95, "max_wait_hours": 24, "check_minutes": 30, "auto_restart": "ask", "missed_tasks": True}
HELP = {"warn": "% used at which to wrap up", "stop": "% used at which to pause", "max_wait_hours": "hand off if the reset is further away than this",
        "check_minutes": "ask for a new reading this often (three times as often from 70%)",
        "auto_restart": "ask = only if unattended or requested; always; never", "missed_tasks": "after a limit, check for missed scheduled tasks",
        "enabled": "hooks on or off"}

def project_dir():
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()

def paths():
    return {"user": os.path.expanduser(os.environ.get("USAGE_CONFIG_FILE") or "~/.claude/usage-self-check.json"),
            "project": os.path.join(project_dir(), ".claude", "usage-self-check.json")}

def problem(c):
    num = lambda k: isinstance(c[k], (int, float)) and not isinstance(c[k], bool)
    for k in c:
        if k not in DEFAULTS:
            return f"unknown setting: {k}"
    if not (num("warn") and num("stop") and 0 < c["warn"] < c["stop"] <= 100):
        return "warn must be above 0 and below stop, and stop at most 100"
    if not (num("max_wait_hours") and 0 <= c["max_wait_hours"] <= 168):
        return "max_wait_hours must be from 0 to 168"
    if not (num("check_minutes") and 5 <= c["check_minutes"] <= 300):
        return "check_minutes must be from 5 to 300"
    if c["auto_restart"] not in ("ask", "always", "never"):
        return "auto_restart must be ask, always or never"
    if not all(isinstance(c[k], bool) for k in ("enabled", "missed_tasks")):
        return "enabled and missed_tasks must be on or off"

def read(path):
    """The settings in one file, {} if there is none. Raises ValueError if it is not a JSON object."""
    try:
        with open(path) as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(d, dict):
        raise ValueError("not a JSON object")
    return d

def load():
    """(settings, where each came from, problems). A file with a mistake is ignored as a whole."""
    conf, source, bad = dict(DEFAULTS), dict.fromkeys(DEFAULTS, "default"), []
    for scope, path in paths().items():
        try:
            layer = read(path)
            why = problem({**conf, **layer})
        except (OSError, ValueError) as e:
            layer, why = {}, str(e)
        if why:
            bad.append(f"{path} is ignored: {why}")
        else:
            conf.update(layer); source.update(dict.fromkeys(layer, scope))
    return conf, source, bad

def value(text):
    low = text.lower()
    if low in ("on", "true", "yes"): return True
    if low in ("off", "false", "no"): return False
    try:
        n = float(low.rstrip("%"))
        return int(n) if n == int(n) else n
    except (ValueError, OverflowError):
        return low

def change(args):
    scope = "project" if "--project" in args else "user"
    args = [a for a in args if a != "--project"]
    if args in (["on"], ["off"]):
        scope, args = "project", ["enabled", args[0]]
    path = paths()[scope]
    if args == ["reset"]:
        new = {}
    else:
        if len(args) % 2:
            return "settings come in pairs, for example: warn 80 stop 92"
        new = {**read(path), **{k.replace("-", "_"): value(v) for k, v in zip(args[::2], args[1::2])}}
    # a project file sits on top of the user file, so check it as it will be used
    base = {**DEFAULTS, **(read(paths()["user"]) if scope == "project" else {})}
    why = problem({**base, **new})
    if why:
        return why
    if new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w") as f:
            json.dump(new, f, indent=2); f.write("\n")
        os.replace(path + ".tmp", path)
    elif os.path.exists(path):
        os.remove(path)
    print(f"saved {scope} settings: {path}\n" if new else f"{scope} settings are back to the defaults\n")

def show():
    import usage_hook, usage_plan as up
    conf, source, bad = load()
    now = time.time()
    windows = up.windows_from(usage_hook.load(usage_hook.WATCH))
    print("Usage" + (f" (read {round((now - usage_hook.mtime(usage_hook.WATCH)) / 60)} min ago)" if windows else ": no reading yet"))
    for name, w in windows.items():
        pct = "?" if w["pct"] is None else f"{w['pct']:.0f}%"
        past = w["resets_at"] and w["resets_at"] <= now
        print(f"  {name}: {pct} used, " + ("has reset since" if past else f"resets {up.utc(w['resets_at'])}" if w["resets_at"] else "reset time unknown"))
    print("Settings")
    for k, v in conf.items():
        print(f"  {k} = {({True: 'on', False: 'off'}.get(v, v) if isinstance(v, bool) else v)}  [{source[k]}]  {HELP[k]}")
    for b in bad:
        print("  WARNING " + b)
    jobs = glob.glob(os.path.expanduser("~/.claude/usage-watch/restart-*.sh"))
    print("Local restarts scheduled" + ("" if jobs else ": none"))
    for j in jobs:
        with open(j) as f:
            m = re.search(r"^# restart at (\d+)", f.read(), re.M)
        print(f"  session {os.path.basename(j)[8:-3]}: " + (time.strftime("%Y-%m-%d %H:%M", time.localtime(int(m[1]))) + " local time" + (" (overdue)" if int(m[1]) < now - 120 else "") if m else "time unknown"))

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(__doc__); sys.exit(0)
    if sys.argv[1:]:
        try:
            err = change(sys.argv[1:])
        except ValueError as e:
            err = f"an existing settings file is not valid JSON ({e}); fix it, or use reset"
        if err:
            print("Nothing changed: " + err, file=sys.stderr); sys.exit(2)
    show()
