#!/usr/bin/python3
"""Offline deterministic tests; no production files or network."""
import fcntl
import importlib.util
import io
import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "jobs/monitoring-cpu/collect.py"
spec = importlib.util.spec_from_file_location("collector", path)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class CPU(unittest.TestCase):
    def test_proc(self):
        a = c.proc_cpu("cpu 10 0 10 80 0 0 0 0 10 0")
        b = c.proc_cpu("cpu 30 0 20 140 5 0 0 5 20 0")
        self.assertEqual(c.proc_usage(a, b), (30, 5, 5))
        with self.assertRaises(ValueError):
            c.proc_usage(b, a)

    def test_capacity(self):
        self.assertEqual(c.cpuset_count("0-3,6,8-9"), 7)
        self.assertEqual(c.cgroup_capacity("0-3", "150000 100000"), 1.5)
        self.assertEqual(c.cgroup_capacity("0-3", "max 100000"), 4)
        self.assertEqual(c.cgroup_usage(0, 750000, 1, 1.5), 50)
        with self.assertRaises(ValueError):
            c.cgroup_usage(100, 0, 1, 1)

    def test_severity(self):
        limits = {"cpu": {"warning": 90, "error": 97, "critical": None}}
        self.assertEqual(c.violations({"cpu": 100}, limits),
                         [{"metric": "cpu", "severity": "error", "value": 100, "threshold": 97}])
        self.assertEqual(c.violations({"cpu": 90}, limits),
                         [{"metric": "cpu", "severity": "warning", "value": 90, "threshold": 90}])
        limits_with_critical = {"ram": {"warning": 80, "error": 90, "critical": 95}}
        self.assertEqual(c.violations({"ram": 95}, limits_with_critical),
                         [{"metric": "ram", "severity": "critical", "value": 95, "threshold": 95}])
        self.assertEqual(c.violations({"ram": 79}, limits_with_critical), [])
        self.assertEqual(c.category(c.violations({"cpu": 97}, limits), "ok"), "error")
        self.assertEqual(c.category(c.violations({"cpu": 90}, limits), "unknown"), "warning")
        self.assertEqual(c.category(c.violations({"cpu": None}, limits), "unknown"), "unknown")
        self.assertEqual(c.category(c.violations({"cpu": 5}, limits), "ok"), "info")
        self.assertEqual(c.interval("60"), 60)
        self.assertIsNone(c.interval("null"))
        self.assertIsNone(c.interval("86401"))


class IntervalCPU(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.runtime = base / "runtime"
        self.runtime.mkdir()
        self.proc = base / "proc"
        self.cg = base / "cgroup"
        self.cg.mkdir()
        (self.proc / "sys/kernel/random").mkdir(parents=True)
        (self.proc / "1").mkdir()
        (self.proc / "1/cgroup").write_text("0::/init.scope\n")
        self.boot = self.proc / "sys/kernel/random/boot_id"
        self.boot.write_text("test-boot")
        self.quota = self.cg / "cpu.max"
        self.quota.write_text("max 100000")
        (self.cg / "cpuset.cpus.effective").write_text("0")
        for name, value in (("PROC", self.proc), ("CG", self.cg), ("RUNTIME", self.runtime)):
            mock = patch.object(c, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        detector = patch.object(c.subprocess, "run")
        self.detect = detector.start()
        self.detect.return_value.returncode = 0
        self.addCleanup(detector.stop)
        sleep = patch.object(c.time, "sleep", side_effect=AssertionError("Unexpected sleep"))
        sleep.start()
        self.addCleanup(sleep.stop)
        self.reference = self.runtime / c.REFERENCE

    def observe(self, seconds, usage):
        (self.cg / "cpu.stat").write_text(f"usage_usec {usage}\n")
        with patch.object(c.time, "monotonic_ns", return_value=seconds * 10**9):
            return c.collect()

    def assert_unknown(self, result):
        self.assertEqual(result["collection_status"], "unknown")
        for key in ("cpu_usage_percent", "cpu_iowait_percent", "cpu_steal_percent",
                    "sample_duration_s"):
            self.assertIsNone(result[key])

    def test_cgroup_interval_and_replacement(self):
        self.assert_unknown(self.observe(1, 1000000))
        result = self.observe(61, 7000000)
        self.assertEqual(result["collection_status"], "ok")
        self.assertEqual(result["sample_duration_s"], 60)
        self.assertEqual(result["cpu_usage_percent"], 10)
        self.assertEqual(result["cpu_usage_usec"], 7000000)
        self.assertIsNone(result["cpu_iowait_percent"])
        self.assertEqual(self.observe(181, 19000000)["cpu_usage_percent"], 10)
        self.assertEqual(json.loads(self.reference.read_text())["counters"], 19000000)
        self.assertEqual(self.reference.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.runtime.iterdir()), [self.reference])

    def test_restart_capacity_reset_and_recovery(self):
        self.assert_unknown(self.observe(1, 1000000))
        self.boot.write_text("new-boot")
        self.assert_unknown(self.observe(61, 7000000))
        self.quota.write_text("50000 100000")
        self.assert_unknown(self.observe(121, 13000000))
        self.assertEqual(self.observe(181, 19000000)["cpu_usage_percent"], 20)
        self.assert_unknown(self.observe(241, 1000000))
        self.assertEqual(self.observe(301, 7000000)["cpu_usage_percent"], 20)
        self.assert_unknown(self.observe(301, 8000000))
        self.assert_unknown(self.observe(300, 9000000))
        self.assertEqual(self.observe(360, 15000000)["cpu_usage_percent"], 20)
        self.reference.unlink()
        self.assert_unknown(self.observe(420, 21000000))

    def test_system_and_scope_change(self):
        self.assert_unknown(self.observe(1, 1000000))
        self.detect.return_value.returncode = 1
        (self.proc / "stat").write_text("cpu 10 0 10 80 0 0 0 0 0 0\ncpu0 10 0 10 80 0 0 0 0 0 0\n")
        self.assert_unknown(self.observe(61, 7000000))
        (self.proc / "stat").write_text("cpu 30 0 20 140 5 0 0 5 0 0\ncpu0 30 0 20 140 5 0 0 5 0 0\n")
        r = self.observe(121, 13000000)
        self.assertEqual(r["collection_status"], "ok")
        self.assertEqual((r["cpu_usage_percent"], r["cpu_iowait_percent"],
                          r["cpu_steal_percent"]), (30, 5, 5))
        self.assertEqual(r["sample_duration_s"], 60)
        self.assert_unknown(self.observe(181, 19000000))  # no tick progress
        (self.proc / "stat").write_text("cpu 1 0 1 8 0 0 0 0\ncpu0 1 0 1 8 0 0 0 0\n")
        self.assert_unknown(self.observe(241, 19000000))  # reset

    def test_corrupt_reference_and_symlink(self):
        for raw in ('{', '[]', '{"version":1,"capacity":"bad"}', '"bad"', 'x' * 4097):
            self.reference.write_text(raw)
            self.assert_unknown(self.observe(1, 1000000))
        target = self.runtime.parent / "unrelated"
        target.write_text("unchanged")
        self.reference.unlink()
        self.reference.symlink_to(target)
        self.assert_unknown(self.observe(61, 7000000))
        self.assertFalse(self.reference.is_symlink())
        self.assertEqual(target.read_text(), "unchanged")
        self.assertEqual(self.observe(121, 13000000)["cpu_usage_percent"], 10)

    def test_busy_and_failed_write(self):
        self.observe(1, 1000000)
        old = self.reference.read_text()
        fd = os.open(self.runtime, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assert_unknown(self.observe(61, 7000000))
        finally:
            os.close(fd)
        with patch.object(c.os, "replace", side_effect=OSError("test failure")):
            self.assert_unknown(self.observe(61, 7000000))
        self.assertEqual(self.reference.read_text(), old)
        self.assertEqual(list(self.runtime.iterdir()), [self.reference])
        self.assertEqual(self.observe(121, 13000000)["sample_duration_s"], 120)

    def test_invalid_scope_and_missing_boot(self):
        self.boot.unlink()
        self.assert_unknown(self.observe(1, 1000000))
        self.assertFalse(self.reference.exists())
        self.boot.write_text("test-boot")
        (self.proc / "1/cgroup").write_text("0::/other")
        self.assert_unknown(self.observe(61, 7000000))
        self.assertFalse(self.reference.exists())

    def test_initial_event_is_unknown(self):
        result = self.observe(1, 1000000)
        result["load_5m"] = 100
        thresholds = {"cpu_load_normalized_5m": {"warning": 1, "error": 2, "critical": 3}}
        with patch.object(c, "collect", return_value=result), \
                patch.object(c.sys, "stdin", io.StringIO(json.dumps(thresholds))), \
                patch.object(c.sys, "stdout", io.StringIO()) as out:
            c.main()
            event = json.loads(out.getvalue())
        self.assertEqual(event["category"], "unknown")
        self.assertEqual(event["violations"], [])
        self.assertIsNone(event["cpu_usage_percent"])


if __name__ == "__main__":
    unittest.main()
