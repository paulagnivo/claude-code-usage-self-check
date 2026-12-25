import json, os, plistlib, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")

def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

class Hook(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.watch = os.path.join(self.dir, "u.json")
        self.note = os.path.join(self.dir, ".usage-resume-s1.md")
        self.reset = int(time.time()) + 7200
    def hook(self, event, cloud="", **kw):
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "usage_hook.py")], capture_output=True, text=True,
                           input=json.dumps(dict({"hook_event_name": event, "session_id": "s1"}, **kw)),
                           env=dict(os.environ, USAGE_WATCH_FILE=self.watch, USAGE_WATCH_DEBUG="1", CLAUDE_CODE_REMOTE=cloud, CLAUDE_PROJECT_DIR=self.dir, USAGE_CONFIG_FILE=os.path.join(self.dir, "conf.json")))
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout) if p.stdout else None
    def batch(self, **kw):
        r = self.hook("PostToolBatch", **kw)
        return r and r["hookSpecificOutput"]["additionalContext"]
    def reading(self, pct, reset=None, age=0):
        with open(self.watch, "w") as f:
            json.dump({"rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": reset or self.reset}}}, f)
        os.utime(self.watch, (time.time() - age,) * 2)
    def state(self, **kw):
        p = os.path.join(self.dir, "u", "s1.json")
        s = json.load(open(p)); s.update(kw); json.dump(s, open(p, "w"))

    def test_silent_when_low(self):
        self.reading(40); self.assertIsNone(self.batch())
    def test_warns_once_per_level_and_again_in_the_next_window(self):
        self.reading(88); self.assertIn("wrap_up", self.batch()); self.assertIsNone(self.batch())
        self.reading(97); self.assertIn(time.strftime("%H:%M local", time.localtime(self.reset + 180)), self.batch()); self.assertIsNone(self.batch())
        self.reading(88, self.reset + 5 * 3600); self.assertIn("wrap_up", self.batch())
    def test_old_or_missing_reading_asks_after_an_interval_then_waits(self):
        self.assertIsNone(self.batch())
        self.state(asked_at=time.time() - 1900); self.assertIn("get_usage", self.batch()); self.assertIsNone(self.batch())
        self.reading(97, age=1900); self.state(asked_at=time.time() - 1900); self.assertIn("get_usage", self.batch())
    def test_far_reset_is_a_handover_without_a_restart(self):
        far = int(time.time()) + 3 * 86400
        self.reading(97, far); r = self.batch()
        self.assertIn("usage-handoff skill", r); self.assertIn("share the limit", r); self.assertIn("It is now 20", r); self.assertNotIn("epoch", r)
        self.assertEqual(self.hook("Stop")["decision"], "block")
        self.hook("PostToolUse", tool_response={"plan": {"windows": [{"label": "Weekly \u00b7 Fable", "percentUsed": 99, "resetsAt": iso(far)}]}})
        self.assertIn("switches model", self.batch(model="claude-fable-5-2"))
    def test_cloud_note_is_pushed(self):
        self.reading(97); self.assertIn("commit it to the working branch and push", r := self.batch(cloud="true")); self.assertNotIn("local time", r)
        self.assertIn("push", self.hook("Stop", cloud="true")["reason"])
    def test_stops_asking_when_no_reading_ever_comes(self):
        self.batch()
        for expected in (True, True, False):
            self.state(asked_at=time.time() - 1900); self.assertEqual(bool(self.batch()), expected)
        self.reading(40); self.batch(); os.remove(self.watch)
        self.state(asked_at=time.time() - 1900); self.assertTrue(self.batch())
    def test_subagents_are_left_alone(self):
        self.reading(97); self.assertIsNone(self.batch(agent_id="a1"))
    def test_get_usage_result_is_recorded_and_other_model_limits_ignored(self):
        plan = {"plan": {"status": "ok", "windows": [{"label": "5-hour limit", "percentUsed": 18, "resetsAt": iso(self.reset)},
                {"label": "Weekly \u00b7 all models", "percentUsed": 51, "resetsAt": iso(self.reset)},
                {"label": "Weekly \u00b7 Fable", "percentUsed": 99, "resetsAt": iso(self.reset)}]}, "context": {}}
        self.hook("PostToolUse", tool_response=[{"type": "text", "text": json.dumps(plan)}])
        self.assertIsNone(self.batch(model="claude-opus-5-6"))
        self.assertIn("Fable", self.batch(model="claude-fable-5-2"))
    def test_cloud_events_keep_their_own_age_and_the_newest_wins(self):
        def event(pct, age, **kw):
            return {"created_at": iso(time.time() - age).replace(".000Z", ".123456789Z"), "rate_limit_event": {"internal_anthropic_catchall": {"rate_limit_info":
                    {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": pct, "resetsAt": self.reset}}}}}}
        self.hook("PostToolUse", tool_response=[{"type": "text", "text": json.dumps({"ccr": {"data": [event(0.4, 900), event(0.88, 60), event(0.2, 3000)]}})}])
        self.assertAlmostEqual(os.path.getmtime(self.watch), time.time() - 60, delta=5)
        self.hook("PostToolUse", tool_response={"events": [event(0.1, 5000)]})
        self.hook("PostToolUse", tool_response={"external_metadata": {"rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": self.reset}}})
        self.assertIn("88% used", self.batch())
    def test_unavailable_usage_does_not_replace_a_reading(self):
        self.reading(97); self.hook("PostToolUse", tool_response=json.dumps({"plan": {"status": "unavailable"}}))
        self.assertIn("pause", self.batch())
    def test_stop_asks_once_for_a_note(self):
        self.assertIsNone(self.hook("Stop"))
        self.reading(97); self.batch()
        self.assertIsNone(self.hook("Stop", stop_hook_active=True))
        self.assertEqual(self.hook("Stop")["decision"], "block"); self.assertIsNone(self.hook("Stop"))
    def test_stop_is_quiet_when_the_note_exists(self):
        self.reading(97); self.batch(); open(self.note, "w").close(); self.assertIsNone(self.hook("Stop"))
    def test_limit_hit_is_reported_once_on_the_next_start(self):
        self.hook("StopFailure", error="server_error"); self.assertIsNone(self.hook("SessionStart"))
        self.hook("StopFailure", error="rate_limit"); self.assertIn("hit a usage limit", str(self.hook("SessionStart")))
        self.assertIsNone(self.hook("SessionStart"))
        open(self.note, "w").close(); self.assertIn(self.note, str(self.hook("SessionStart")))
    def config(self, *args):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "usage_config.py"), *args], capture_output=True, text=True,
                              env=dict(os.environ, HOME=self.dir, USAGE_WATCH_FILE=self.watch, CLAUDE_PROJECT_DIR=self.dir, USAGE_CONFIG_FILE=os.path.join(self.dir, "conf.json")))
    def test_settings_change_the_hooks(self):
        self.reading(75); self.assertIsNone(self.batch())
        p = self.config("warn", "70%", "auto-restart", "never"); self.assertEqual(p.returncode, 0, p.stderr); self.assertIn("75% used", p.stdout)
        self.assertIn("wrap_up", self.batch())
        self.config("--project", "stop", "74"); self.assertIn("Do not schedule a restart", self.batch())
        self.config("reset"); self.config("reset", "--project"); self.config("auto_restart", "always", "max_wait_hours", "1")
        self.reading(97); self.assertIn("usage-handoff", self.batch())
        self.config("max_wait_hours", "24"); self.reading(97, self.reset + 7200); self.assertIn("Before ending, schedule", self.batch())
    def test_off_and_on(self):
        self.reading(97); self.config("off"); self.assertIsNone(self.batch()); self.config("on"); self.assertIn("pause", self.batch())
    def test_bad_settings_are_refused_or_ignored(self):
        for bad in (["warn", "96"], ["warn"], ["nope", "1"], ["stop", "nan"], ["check_minutes", "0"], ["auto_restart", "maybe"], ["warn", "on"]):
            self.assertEqual(self.config(*bad).returncode, 2, bad)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "conf.json")))
        for text in ('{"warn": 99}', "[1]", "{"):
            with open(os.path.join(self.dir, "conf.json"), "w") as f:
                f.write(text)
            self.assertIn("is ignored", self.config().stdout)
        self.reading(88); self.assertIn("wrap_up", self.batch())
        self.assertEqual(self.config("warn", "80").returncode, 2); self.assertEqual(self.config("reset").returncode, 0)
    def test_missed_tasks_are_checked_once_after_a_limit(self):
        self.reading(40); self.hook("StopFailure", error="rate_limit"); self.state(limit_hit=1796290000)
        self.hook("StopFailure", error="rate_limit")  # a repeat keeps the first time
        r = self.batch(); self.assertIn("scheduled tasks", r); self.assertIn("2026-12-03", r); self.assertIsNone(self.batch())
        self.hook("StopFailure", error="rate_limit"); self.assertIn("scheduled tasks", str(self.hook("SessionStart"))); self.assertIsNone(self.batch())
        open(self.note, "w").close(); self.assertEqual(str(self.hook("SessionStart")).count("scheduled tasks"), 1)
    def test_new_session_is_told_about_a_note_left_by_another(self):
        other = os.path.join(self.dir, ".usage-resume-s0.md"); open(other, "w").close()
        r = str(self.hook("SessionStart")); self.assertIn(other, r); self.assertIn("only if they ask", r)
    def test_old_state_files_are_pruned(self):
        self.reading(88); self.batch()
        old = os.path.join(self.dir, "u", "old.json"); open(old, "w").close(); os.utime(old, (0, 0))
        self.hook("SessionStart"); self.assertEqual(os.listdir(os.path.join(self.dir, "u")), ["s1.json"])
    def test_bad_input_is_silent(self):
        env = {k: v for k, v in os.environ.items() if k != "USAGE_WATCH_DEBUG"}
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "usage_hook.py")], input="nope", capture_output=True, text=True, env=env)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
    def test_stream_saves_the_event_and_overall_rejected_wins(self):
        e = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": self.reset,
             "unifiedWindows": {"five_hour": {"utilization": 0.17, "resetsAt": self.reset, "status": "allowed"}}}}
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "usage_hook.py"), "stream"], capture_output=True, text=True,
                           input=json.dumps(e) + "\n" + json.dumps({"type": "result", "result": "done"}) + "\n", env=dict(os.environ, USAGE_WATCH_FILE=self.watch))
        self.assertEqual(p.stdout, "done\n"); self.assertIn("pause_and_restart", self.batch())
    def test_statusline_keeps_the_existing_command_and_the_last_reading(self):
        self.reading(41)
        def tee(d):
            return subprocess.run(["bash", os.path.join(SCRIPTS, "statusline-tee.sh"), "wc -c | tr -d ' '"], input=json.dumps(d),
                                  capture_output=True, text=True, env=dict(os.environ, USAGE_WATCH_FILE=self.watch)).stdout.strip()
        self.assertEqual(tee({"a": 1}), "8"); self.assertIn("41", open(self.watch).read())
        tee({"rate_limits": {}}); self.assertNotIn("41", open(self.watch).read())
    def test_restart_job_quotes_the_prompt_and_resumes(self):
        home, bindir = os.path.join(self.dir, "home"), os.path.join(self.dir, "bin")
        os.makedirs(home); os.makedirs(bindir)
        args = os.path.join(self.dir, "args")
        for name, body in (("claude", f'printf "%s\\n" "$@" > {args}; echo \'{{"type":"result","result":"resumed"}}\''), ("launchctl", "true")):
            with open(os.path.join(bindir, name), "w") as f:
                f.write("#!/bin/bash\n" + body + "\n")
            os.chmod(f.name, 0o755)
        env = dict(os.environ, HOME=home, PATH=bindir + ":" + os.environ["PATH"], USAGE_WATCH_DRY_RUN="1", CLAUDE_CODE_REMOTE="")
        prompt = "it's reset; $(touch pwned) \"go\""
        def schedule(at, sid="s1"):
            return subprocess.run(["bash", os.path.join(SCRIPTS, "restart_at.sh"), str(at), sid, prompt], env=env, cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(schedule(1000).returncode, 2); self.assertEqual(schedule(self.reset, "a;b").returncode, 2)
        p = schedule(self.reset); self.assertEqual(p.returncode, 0, p.stderr)
        if sys.platform == "darwin":
            plist = os.path.join(home, ".claude", "usage-watch", "claude-usage-restart.s1.plist")
            with open(plist, "rb") as f:
                when = plistlib.load(f)["StartCalendarInterval"]
            t = time.localtime((self.reset + 59) // 60 * 60)
            self.assertEqual(when, {"Month": t.tm_mon, "Day": t.tm_mday, "Hour": t.tm_hour, "Minute": t.tm_min})
        job = os.path.join(home, ".claude", "usage-watch", "restart-s1.sh")
        subprocess.run(["bash", job], env=env, check=True)
        self.assertEqual(open(args).read().splitlines()[:4], ["-p", "--resume", "s1", prompt])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "pwned"))); self.assertFalse(os.path.exists(job))
        gone = os.path.join(self.dir, "gone"); os.mkdir(gone)
        subprocess.run(["bash", os.path.join(SCRIPTS, "restart_at.sh"), str(self.reset), "s1", "x"], env=env, cwd=gone, check=True, capture_output=True)
        os.rmdir(gone); self.assertEqual(subprocess.run(["bash", job], env=env, capture_output=True).returncode, 1); self.assertFalse(os.path.exists(job))
        self.assertIn("resumed\nclaude exited 0", open(os.path.join(home, ".claude", "usage-watch", "restart.log")).read())

if __name__ == "__main__":
    unittest.main(warnings="ignore")
