"""Tests for LabSentinel core logic. Run: python -m unittest -v"""
import os
import tempfile
import unittest

from labsentinel.models import HostStatus, ServiceState, STATE_OK, STATE_WARN, STATE_CRITICAL, STATE_DOWN
from labsentinel.monitor import Monitor
from labsentinel.store import Store
from labsentinel.config import DEFAULT_THRESHOLDS
from labsentinel.collectors.sample import SampleCollector
from labsentinel.collectors.ssh import parse_remote_output, build_remote_snippet


def make_monitor(collectors=None):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    store = Store(tmp.name)
    return Monitor(collectors or [], DEFAULT_THRESHOLDS, store), tmp.name


class TestEvaluation(unittest.TestCase):
    def setUp(self):
        self.mon, self.db = make_monitor()

    def tearDown(self):
        self.mon.store.close()
        os.unlink(self.db)

    def test_ok(self):
        h = HostStatus(id="a", name="a", os="ubuntu", cpu_pct=10, mem_pct=20, disk_pct=30)
        self.assertEqual(self.mon.evaluate(h).state, STATE_OK)

    def test_warn_on_cpu(self):
        h = HostStatus(id="a", name="a", os="ubuntu", cpu_pct=85, mem_pct=20, disk_pct=30)
        self.assertEqual(self.mon.evaluate(h).state, STATE_WARN)

    def test_critical_on_disk(self):
        h = HostStatus(id="a", name="a", os="ubuntu", cpu_pct=10, mem_pct=20, disk_pct=97)
        self.assertEqual(self.mon.evaluate(h).state, STATE_CRITICAL)

    def test_service_down_is_critical(self):
        h = HostStatus(id="a", name="a", os="ubuntu", cpu_pct=5, mem_pct=5, disk_pct=5,
                       services=[ServiceState("sshd", False)])
        out = self.mon.evaluate(h)
        self.assertEqual(out.state, STATE_CRITICAL)
        self.assertTrue(any("sshd" in r for r in out.reasons))

    def test_unreachable_is_down(self):
        h = HostStatus(id="a", name="a", os="ubuntu", reachable=False)
        self.assertEqual(self.mon.evaluate(h).state, STATE_DOWN)


class TestAlertLifecycle(unittest.TestCase):
    def test_open_and_resolve(self):
        mon, db = make_monitor()
        try:
            bad = HostStatus(id="x", name="x", os="ubuntu", cpu_pct=99, mem_pct=10, disk_pct=10)
            mon.evaluate(bad)
            mon._reconcile_alerts([bad])
            self.assertEqual(len(mon.active_alerts()), 1)
            # Recovered host clears the alert.
            good = HostStatus(id="x", name="x", os="ubuntu", cpu_pct=10, mem_pct=10, disk_pct=10)
            mon.evaluate(good)
            mon._reconcile_alerts([good])
            self.assertEqual(len(mon.active_alerts()), 0)
            self.assertEqual(len(mon.store.recent_alerts()), 1)  # persisted in log
        finally:
            mon.store.close(); os.unlink(db)


class TestSampleCollector(unittest.TestCase):
    def test_bounds_and_fleet(self):
        c = SampleCollector(seed=1)
        for _ in range(50):
            hosts = c.collect()
            for h in hosts:
                if h.reachable:
                    for v in (h.cpu_pct, h.mem_pct, h.disk_pct):
                        self.assertGreaterEqual(v, 0)
                        self.assertLessEqual(v, 100)
        self.assertEqual(len({h.id for h in c.collect()}), 6)

    def test_remediation_clears_state(self):
        c = SampleCollector(seed=2)
        c._stopped["ubuntu-build"].add("docker")
        c._down["rhel-dut-03"] = True
        self.assertIn("restarted", c.remediate("ubuntu-build", "restart-services"))
        self.assertEqual(c._stopped["ubuntu-build"], set())
        c.remediate("rhel-dut-03", "reconnect")
        self.assertFalse(c._down["rhel-dut-03"])


class TestSSHParsing(unittest.TestCase):
    def test_parse(self):
        sample = "osid=ubuntu\ncpu=42\nmem=63\ndisk=70\nload1=0.81\nuptime=12345\nsvc:sshd=active\nsvc:docker=inactive\n"
        p = parse_remote_output(sample)
        self.assertEqual(p["osid"], "ubuntu")
        self.assertEqual(p["cpu"], "42")
        names = {s.name: s.running for s in p["services"]}
        self.assertTrue(names["sshd"])
        self.assertFalse(names["docker"])

    def test_snippet_injects_services(self):
        snip = build_remote_snippet(["sshd", "nginx"])
        self.assertIn("sshd nginx", snip)


class TestStore(unittest.TestCase):
    def test_history_roundtrip(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); tmp.close()
        s = Store(tmp.name)
        try:
            for i in range(5):
                s.record_metric("h1", 10 + i, 20 + i, 30 + i, "ok")
            h = s.history("h1", limit=10)
            self.assertEqual(len(h["cpu"]), 5)
            self.assertEqual(h["cpu"][0], 10)   # oldest first
            self.assertEqual(h["cpu"][-1], 14)
        finally:
            s.close(); os.unlink(tmp.name)


if __name__ == "__main__":
    unittest.main()
