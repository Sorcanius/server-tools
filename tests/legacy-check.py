#!/usr/bin/python3
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.dont_write_bytecode = True
repo = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("legacy", repo / "tools/legacy-check/legacy-check.py")
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)


class LegacyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.rules = legacy.rules_from(repo / "tools/legacy-check/rules.conf")

    def write(self, name, text):
        p = self.root / name.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def test_rules_and_group_override(self):
        self.assertEqual(len(self.rules), 12)
        data = {"debian-update": {"enabled": False, "script": "/opt/server-tools/jobs/debian-update/run.sh"}}
        jobs = legacy.configured_jobs(data)
        self.assertFalse(legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)[0])
        jobs["debian-update"] = (True, "/opt/server-tools/jobs/debian-update/run.sh")
        self.write(jobs["debian-update"][1], "#!/bin/sh\n")
        self.assertTrue(legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)[0])
        self.assertFalse(legacy.replacement_state("job:debian-update", (jobs, False, None, None), self.root)[0])
        self.assertIsNone(legacy.replacement_state("manual", (jobs, True, True, True), self.root)[0])

    def test_scheduler_inventory_read(self):
        data = {"debian-update": {"enabled": True, "script": "/opt/server-tools/changed.sh",
                                  "future_field": "ignored"}}
        with patch.object(legacy, "run_read", return_value=(0, json.dumps(data))) as read:
            jobs = legacy.read_scheduler_jobs()
            read.assert_called_once_with("/usr/bin/python3", "-I", "-B",
                                         str(repo / "scheduler/configuration.py"), "read-job-inventory")
        self.assertEqual(jobs, {"debian-update": (True, "/opt/server-tools/changed.sh")})
        self.assertFalse(legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)[0])
        self.write(jobs["debian-update"][1], "#!/bin/sh\n")
        self.assertTrue(legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)[0])
        self.assertIsNone(legacy.replacement_state("job:mount-check", (jobs, True, None, None), self.root)[0])
        for response in ((1, json.dumps(data)), (None, ""), (0, "{"), (0, "[]"),
                         (0, '{"debian-update":{"enabled":"true","script":"/x"}}'),
                         (0, '{"debian-update":{"enabled":true}}'),
                         (0, '{"debian-update":{"enabled":true,"script":"relative"}}'),
                         (0, '{"debian-update":{"enabled":true,"script":"/opt/../x"}}')):
            with self.subTest(response=response), patch.object(legacy, "run_read", return_value=response):
                jobs = legacy.read_scheduler_jobs()
                self.assertIsNone(jobs)
                state, _ = legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)
                self.assertEqual(legacy.classify(True, state, [], False), "UNKNOWN")

    def test_references(self):
        self.write("/etc/crontab", "0 0 * * * root /opt/DebUpdate.h\n#0 0 * * * root /opt/DebUpdate.h\n")
        self.write("/etc/cron.d/old.disabled", "0 0 * * * root /opt/DebUpdate.h\n")
        self.write("/opt/DebUpdate.h", "#!/bin/sh\n/opt/send2mqtt.sh secret\n")
        self.write("/opt/server-tools/test.sh", "/opt/DebUpdate.h\n")
        self.write("/mnt/steamcmd/pzserver2/test.sh", "zomboidserver.h\n")
        self.write("/etc/systemd/system/game.service", "ExecStart=/mnt/steamcmd/zomboidserver.h.old\n")
        self.write("/root/test.sh", "echo /opt/send2mqtt.sh\n")
        refs, problems, _ = legacy.locate_references(self.rules, self.root)
        self.assertFalse(problems)
        self.assertEqual({r[2] for r in refs["/opt/DebUpdate.h"]}, {"CRON_ACTIVE", "CRON_DISABLED"})
        self.assertEqual(len(refs["/opt/DebUpdate.h"]), 3)
        self.assertEqual(len(refs["/opt/send2mqtt.sh"]), 2)
        self.assertFalse(refs["/mnt/steamcmd/zomboidserver.h"])
        self.assertEqual(refs["/mnt/steamcmd/zomboidserver.h.old"][0][2], "UNIT_REFERENCE")
        self.assertEqual(legacy.classify(True, True, refs["/opt/DebUpdate.h"], False), "DUPLICATE")
        self.assertEqual(legacy.classify(True, None, refs["/opt/send2mqtt.sh"], False), "IN_USE")

    def test_statuses(self):
        self.assertEqual(legacy.classify(True, True, [], False), "OBSOLETE")
        self.assertEqual(legacy.classify(True, False, [], False), "KEEP")
        self.assertEqual(legacy.classify(True, None, [], False), "UNKNOWN")
        self.assertEqual(legacy.classify(True, True, [], True), "UNKNOWN")
        self.assertEqual(legacy.classify(False, True, [], False), "NOT_FOUND")
        self.assertEqual(legacy.classify(False, False, [("/etc/crontab", 1, "CRON_ACTIVE")], False), "IN_USE")
        self.assertFalse(legacy.replacement_state("zomboid-state", (None, True, True, False), self.root)[0])

    def test_mount_config(self):
        jobs = {"mount-check": (True, "/opt/server-tools/jobs/mount-check/run.sh")}
        self.write(jobs["mount-check"][1], "#!/bin/sh\n")
        self.write("/etc/fstab", "src /mnt/storage ext4 defaults 0 0\n")
        legacy_file = self.write("/opt/mountcheck.inf", "# old list\n/mnt/storage\n/mnt/fileshare\n")
        ctx = (jobs, True, None, None)
        with patch.object(legacy, "run_read", return_value=(0, "/mnt/storage\n/mnt/fileshare\n")):
            self.assertTrue(legacy.replacement_state("mount-config", ctx, self.root)[0])
        with patch.object(legacy, "run_read", return_value=(0, "/mnt/storage\n")):
            ready, reason = legacy.replacement_state("mount-config", ctx, self.root)
            self.assertFalse(ready)
            self.assertIn("1 von 2", reason)
        with patch.object(legacy, "run_read", return_value=(1, "")):
            self.assertIsNone(legacy.replacement_state("mount-config", ctx, self.root)[0])
        self.assertFalse(legacy.replacement_state("mount-config", (jobs, False, None, None), self.root)[0])
        legacy_file.unlink()
        legacy_file.symlink_to("/etc/fstab")
        self.assertIsNone(legacy.replacement_state("mount-config", ctx, self.root)[0])

    def test_mqtt_helper(self):
        jobs = {name: (True, f"/opt/server-tools/jobs/{name}/run.sh")
                for name in ("debian-update", "mount-check")}
        for _, script in jobs.values():
            self.write(script, "#!/bin/sh\n")
        ctx = (jobs, True, None, None)
        self.assertTrue(legacy.replacement_state("mqtt-helper", ctx, self.root, factorio=False)[0])
        self.assertFalse(legacy.replacement_state("mqtt-helper", ctx, self.root, factorio=True)[0])
        self.assertIsNone(legacy.replacement_state("mqtt-helper", ctx, self.root, factorio=None)[0])
        old = self.write("/opt/mountcheck.sh", "SENDER=/opt/send2mqtt.sh\n")
        self.assertFalse(legacy.replacement_state("mqtt-helper", ctx, self.root, factorio=False)[0])
        refs, problems, _ = legacy.locate_references(self.rules, self.root)
        self.assertFalse(problems)
        self.assertEqual(legacy.classify(True, False, refs["/opt/send2mqtt.sh"], False), "IN_USE")
        old.unlink()
        self.assertTrue(legacy.replacement_state("mqtt-helper", ctx, self.root, factorio=False)[0])
        jobs["mount-check"] = (False, jobs["mount-check"][1])
        self.assertFalse(legacy.replacement_state("mqtt-helper", ctx, self.root, factorio=False)[0])

    def test_factorio_indicators(self):
        with patch.object(legacy.os, "uname") as uname, patch.object(legacy, "run_read") as read:
            uname.return_value.nodename = "53-Factorio"
            self.assertTrue(legacy.factorio_presence())
            uname.return_value.nodename = "normal"
            read.side_effect = [(0, "factorio.service enabled\n"), (0, "")]
            self.assertTrue(legacy.factorio_presence())
            read.side_effect = [(0, "other.service enabled\n"), (0, "")]
            self.assertFalse(legacy.factorio_presence())
            read.side_effect = [(1, ""), (0, "")]
            self.assertIsNone(legacy.factorio_presence())

    def test_limit_and_symlink(self):
        self.write("/opt/a.sh", "x" * (legacy.MAX_BYTES + 1))
        self.write("/opt/b.sh", "echo hi")
        self.write("/opt/c.sh", "echo hi")
        p = self.root / "opt/alias.sh"
        p.symlink_to("/opt/DebUpdate.h")
        refs, problems, _ = legacy.locate_references(self.rules, self.root)
        self.assertTrue(problems)
        self.assertEqual(refs["/opt/DebUpdate.h"][0][2], "LINK")
        _, problems, _ = legacy.locate_references(self.rules, self.root, limit=1)
        self.assertTrue(any("Suchlimit" in reason for _, reason in problems))


if __name__ == "__main__":
    unittest.main()
