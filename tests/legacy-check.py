#!/usr/bin/python3
import importlib.util
from pathlib import Path
import tempfile
import unittest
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
        self.assertEqual(len(self.rules), 10)
        data = {"groups": {"base": "enabled"}, "jobs": {"debian-update.enabled": "false"}}
        jobs = legacy.configured_jobs(data, "debian-update|base|0 4 * * *|0|0|root|/opt/server-tools/jobs/debian-update/run.sh\n")
        self.assertFalse(legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)[0])
        data["jobs"]["debian-update.enabled"] = "true"
        data["groups"]["base"] = "disabled"
        jobs = legacy.configured_jobs(data, "debian-update|base|0 4 * * *|0|0|root|/opt/server-tools/jobs/debian-update/run.sh\n")
        self.assertFalse(jobs["debian-update"][0])
        jobs["debian-update"] = (True, "/opt/server-tools/jobs/debian-update/run.sh")
        self.write(jobs["debian-update"][1], "#!/bin/sh\n")
        self.assertTrue(legacy.replacement_state("job:debian-update", (jobs, True, None, None), self.root)[0])
        self.assertFalse(legacy.replacement_state("job:debian-update", (jobs, False, None, None), self.root)[0])
        self.assertIsNone(legacy.replacement_state("manual", (jobs, True, True, True), self.root)[0])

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
