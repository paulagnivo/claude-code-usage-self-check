import json, os, subprocess, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import usage_plan as up

NOW = 1_796_290_000

def run(data, **kw):
    return up.decide(up.windows_from(data), NOW, **kw)

class Plan(unittest.TestCase):
    def test_event_shape_continue(self):
        d = {"rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": 0.57, "resetsAt": NOW + 3600}, "seven_day": {"utilization": 0.40, "resetsAt": NOW + 86400 * 3}}}}
        self.assertEqual(run(d)["decision"], "continue")
    def test_event_inside_events_list_newest_first(self):
        old = {"rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": 0.99, "resetsAt": NOW + 600}}}}
        new = {"rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": 0.10, "resetsAt": NOW + 600}}}}
        self.assertEqual(run({"events": [new, old]})["decision"], "continue")
    def test_event_list_uses_the_latest_created_at(self):
        old, new = ({"created_at": at, "rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": u, "resetsAt": NOW + 600}}}}
                    for at, u in (("2026-12-25T10:00:00Z", 0.10), ("2026-12-25T19:00:00Z", 0.99)))
        self.assertEqual(run({"events": [old, new]})["decision"], "pause_and_restart")
    def test_wrap_up_at_warn(self):
        d = {"rate_limits": {"five_hour": {"used_percentage": 88, "resets_at": NOW + 7200}}}
        r = run(d); self.assertEqual(r["decision"], "wrap_up"); self.assertEqual(r["binding_window"], "five_hour")
    def test_pause_and_restart_five_hour(self):
        d = {"rate_limits": {"five_hour": {"used_percentage": 97, "resets_at": NOW + 7200}, "seven_day": {"used_percentage": 50, "resets_at": NOW + 86400 * 4}}}
        r = run(d); self.assertEqual(r["decision"], "pause_and_restart"); self.assertEqual(r["restart_at_epoch"], NOW + 7200 + 180)
    def test_handover_when_weekly_reset_is_far(self):
        d = {"rate_limits": {"seven_day": {"used_percentage": 96, "resets_at": NOW + 86400 * 3}}}
        r = run(d); self.assertEqual(r["decision"], "handover"); self.assertIn("restart_at_epoch", r)
    def test_both_stopped_waits_for_the_later_reset(self):
        d = {"rate_limits": {"five_hour": {"used_percentage": 99, "resets_at": NOW + 3600}, "seven_day": {"used_percentage": 97, "resets_at": NOW + 7200}}}
        r = run(d); self.assertEqual(r["binding_window"], "seven_day")
    def test_minimal_reading_status_only(self):
        warn = {"rate_limit_info": {"status": "allowed_warning", "rateLimitType": "five_hour", "resetsAt": NOW + 900}}
        self.assertEqual(run(warn)["decision"], "wrap_up")
        rej = {"rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": NOW + 900}}
        self.assertEqual(run(rej)["decision"], "pause_and_restart")
        ok = {"rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "resetsAt": NOW + 900}}
        self.assertEqual(run(ok)["decision"], "continue")
    def test_stale_window_is_dropped(self):
        d = {"rate_limits": {"five_hour": {"used_percentage": 99, "resets_at": NOW - 10}}}
        self.assertEqual(run(d)["decision"], "continue")
    def test_percent_given_as_whole_number_in_utilization(self):
        d = {"rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": 96, "resetsAt": NOW + 600}}}}
        self.assertEqual(run(d)["decision"], "pause_and_restart")
    def test_no_reset_time_at_limit_is_handover(self):
        d = {"rate_limits": {"five_hour": {"used_percentage": 99}}}
        self.assertEqual(run(d)["decision"], "handover")
    def test_cli_not_json_is_continue(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "usage_plan.py")], input="nope", capture_output=True, text=True)
        self.assertEqual(json.loads(p.stdout)["decision"], "continue")
    def test_cli_round_trip(self):
        d = {"rate_limits": {"five_hour": {"used_percentage": 97, "resets_at": NOW + 1200}}}
        p = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "usage_plan.py"), "--now", str(NOW)], input=json.dumps(d), capture_output=True, text=True)
        self.assertEqual(json.loads(p.stdout)["decision"], "pause_and_restart")
    def test_statusline_tee_writes_file_and_prints(self):
        import tempfile
        f = os.path.join(tempfile.mkdtemp(), "u.json")
        env = dict(os.environ, USAGE_WATCH_FILE=f)
        d = {"rate_limits": {"five_hour": {"used_percentage": 41.6, "resets_at": NOW}, "seven_day": {"used_percentage": 12, "resets_at": NOW}}}
        p = subprocess.run(["bash", os.path.join(HERE, "..", "scripts", "statusline-tee.sh")], input=json.dumps(d), capture_output=True, text=True, env=env)
        self.assertEqual(p.stdout.strip(), "5h 42% | 7d 12%")
        self.assertEqual(json.load(open(f)), d)
        self.assertEqual(oct(os.stat(f).st_mode & 0o777), "0o600")

if __name__ == "__main__":
    unittest.main()
