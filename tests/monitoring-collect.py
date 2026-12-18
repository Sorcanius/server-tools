#!/usr/bin/python3
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import subprocess

path = Path(__file__).resolve().parents[1] / "lib/monitoring-collect.py"
spec = importlib.util.spec_from_file_location("collect", path)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class Collect(unittest.TestCase):
    def test_memory(self):
        self.assertEqual(c.meminfo("MemTotal: 1024 kB\nMemAvailable: 256 kB\n")["MemTotal"], 1048576)
        self.assertEqual(c.pct(3, 4), 75)
        self.assertIsNone(c.pct(0, 0))

    def test_lxcfs_capacity(self):
        mounted = "1 0 0:42 /proc/meminfo /proc/meminfo rw - fuse.lxcfs lxcfs rw"
        self.assertTrue(c.lxcfs_meminfo_mount(mounted))
        self.assertFalse(c.lxcfs_meminfo_mount("1 0 0:42 / /proc rw - proc proc rw"))
        self.assertFalse(c.lxcfs_meminfo_mount(mounted + "\n" + mounted))
        info = {"MemTotal": 536870912, "SwapTotal": 0}
        self.assertEqual(c.memory_capacity(None, None, info),
                         (536870912, 0, "lxcfs", "lxcfs"))
        self.assertEqual(c.memory_capacity(123, 456, info),
                         (123, 456, "cgroup", "cgroup"))
        self.assertEqual(c.memory_capacity(None, None, None), (None, None, None, None))

    def test_failed_units_disabled(self):
        with patch.dict(c.os.environ, {'SERVER_TOOLS_FAILED_UNITS':'false'}), patch.object(c, 'cmd') as command:
            data, problems, status = c.system('cgroup-v2-visible-root', {}, {})
        command.assert_not_called()
        self.assertIsNone(data['failed_units'])
        self.assertIsNone(data['failed_unit_names'])
        self.assertIsNone(data['systemd_state'])
        self.assertIsInstance(data['uptime_s'], int)
        self.assertFalse(any(p['metric'] == 'failed_units' for p in problems))
        self.assertEqual(status, 'ok')

    def test_failed_units_enabled(self):
        results = [subprocess.CompletedProcess([], 1, 'degraded'),
                   subprocess.CompletedProcess([], 0, 'test.service loaded failed failed test')]
        with patch.dict(c.os.environ, {'SERVER_TOOLS_FAILED_UNITS':'true'}), patch.object(c, 'cmd', side_effect=results):
            data, problems, status = c.system('cgroup-v2-visible-root', {}, {})
        self.assertEqual(data['failed_units'], 1)
        self.assertTrue(any(p.get('target') == 'test.service' for p in problems))
        self.assertEqual(status, 'ok')

    def test_failed_units(self):
        self.assertEqual(c.failed_unit_names("example.timer not-found failed failed example\n"
                                            "another.service loaded failed failed Another\n"),
                         ["another.service", "example.timer"])
        self.assertEqual(c.failed_unit_names(""), [])

    def test_network(self):
        rows = c.parse_net("header\nheader\n eth0: 123 2 3 4 0 0 0 0 567 6 7 8 0 0 0 0\n lo: 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["rx_bytes"], 123)
        self.assertEqual(rows[0]["tx_drops"], 8)

    def test_disk(self):
        row = c.parse_disks("8 0 sda 1 0 3 4 5 0 7 8 9 10 11", {"sda"})[0]
        self.assertEqual(row["read_bytes"], 1536)
        self.assertEqual(row["write_bytes"], 3584)

    def test_mount(self):
        self.assertEqual(list(c.mounts(r"1 0 8:1 / /foo\040bar rw - ext4 /dev/sda rw", {"ext4"})),
                         [("/foo bar", "ext4", "/dev/sda", False)])

    def test_service(self):
        for sub in ("running", "exited"):
            self.assertIsNone(c.service_severity("active", "active", sub, "loaded"))
        self.assertEqual(c.service_severity("active", "inactive", "dead", "loaded"), "error")
        self.assertEqual(c.service_severity("inactive", "failed", "failed", "loaded"), "error")
        self.assertIsNone(c.service_severity("inactive", "inactive", "dead", "loaded"))
        self.assertEqual(c.service_severity("inactive", "active", "running", "loaded"), "warning")
        self.assertEqual(c.service_severity("active", "activating", "start", "loaded"), "unknown")

    def test_defaults(self):
        d = c.cfg.effective(c.DEFAULTS.read_text())
        self.assertEqual(c.json.loads(d["services"]), {})
        self.assertEqual(c.json.loads(d["smart_devices"]), [])
        self.assertIn("ext4", c.json.loads(d["filesystem_types"]))

    def test_hardware_not_configured(self):
        self.assertEqual(c.smart("system", {"smart_devices":"[]"}, {})[2], "not_configured")
        self.assertEqual(c.raid("cgroup-v2-visible-root", {}, {})[2], "not_applicable")


if __name__ == "__main__":
    unittest.main()
