#!/usr/bin/python3
"""Offline deterministic tests; no production files or network."""
import importlib.util
from pathlib import Path
import unittest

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
        self.assertEqual(c.category(c.violations({"cpu": 97}, limits), "ok"), "error")
        self.assertEqual(c.category(c.violations({"cpu": 90}, limits), "unknown"), "warning")
        self.assertEqual(c.category(c.violations({"cpu": None}, limits), "unknown"), "unknown")
        self.assertEqual(c.category(c.violations({"cpu": 5}, limits), "ok"), "info")
        self.assertEqual(c.interval("60"), 60)
        self.assertIsNone(c.interval("null"))
        self.assertIsNone(c.interval("86401"))


if __name__ == "__main__":
    unittest.main()
