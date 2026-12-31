#!/usr/bin/python3
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "jobs/monitoring-proxmox/collect.py"
spec = importlib.util.spec_from_file_location("pve", path)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class Proxmox(unittest.TestCase):
    def fixtures(self):
        return {
            "/cluster/status": [
                {"type": "cluster", "name": "example", "quorate": 1},
                {"type": "node", "name": "node-a", "online": 1, "local": 1},
                {"type": "node", "name": "node-b", "online": 1}],
            "/cluster/resources": [
                {"type": "lxc", "vmid": 100, "node": "node-b", "status": "running"},
                {"type": "node", "node": "node-a", "cpu": .2},
                {"type": "storage", "storage": "shared", "node": "node-b", "status": "available"}],
            "/cluster/ha/status/current": [
                {"type": "lrm", "node": "removed"},
                {"type": "service", "sid": "ct:100", "node": "node-b", "state": "error",
                 "request_state": "started"}],
            "/cluster/tasks": [],
            "/cluster/backup": [],
            "/cluster/replication": [],
        }

    def test_topology(self):
        f = self.fixtures()
        result = p.observation("fast", get=lambda path, *_: f.get(path))
        self.assertEqual(result["cluster_id"], "example")
        self.assertTrue(result["quorate"])
        self.assertEqual(result["guests"][0]["node"], "node-b")
        self.assertEqual(len(result["ha"]), 1)
        self.assertEqual(result["violations"][0]["node"], "node-b")
        self.assertEqual(result["category"], "error")
        self.assertEqual(result["component_status"]["ceph_status"], "not_applicable")

    def test_partial(self):
        f = self.fixtures()
        f["/cluster/resources"] = None
        result = p.observation("fast", get=lambda path, *_: f.get(path))
        self.assertEqual(result["collection_status"], "partial")
        self.assertIsNone(result["guests"])
        self.assertEqual(result["component_status"]["resources"], "unknown")

    def test_quorum(self):
        f = self.fixtures()
        f["/cluster/status"][0]["quorate"] = 0
        result = p.observation("fast", get=lambda path, *_: f.get(path))
        self.assertEqual(result["category"], "critical")

    def test_storage(self):
        f = self.fixtures()
        result = p.observation("storage", get=lambda path, *_: f.get(path))
        self.assertEqual(result["collection_status"], "ok")
        self.assertEqual(result["backup_jobs"], [])
        self.assertEqual(result["replication"], [])
        self.assertEqual(result["storages"][0]["storage"], "shared")
        self.assertNotIn("tasks", result)

    def test_ha_configuration_hourly_projection(self):
        f = self.fixtures()
        f["/cluster/ha/resources"] = [{"sid": "ct:100", "state": "started", "group": "example"}]
        f["/cluster/ha/rules"] = [
            {"rule": "r1", "type": "node-affinity", "resources": "ct:100", "nodes": "node-a:2,node-b:1",
             "strict": 1, "disable": 0, "comment": "example"},
            {"rule": "r2", "type": "resource-affinity", "resources": "ct:100", "affinity": "negative", "disable": 1}]
        result = p.observation("storage", get=lambda path, *_: f.get(path), now=1000, collect_ha=True)
        self.assertEqual(result["ha_config_observed_epoch_s"], 1000)
        self.assertEqual(result["ha_configuration"]["status"], "ok")
        self.assertEqual(result["ha_configuration"]["resources"][0]["node"], "node-b")
        self.assertTrue(result["ha_configuration"]["rules"][0]["strict"])
        self.assertTrue(result["ha_configuration"]["rules"][1]["disabled"])
        self.assertEqual(result["violations"], [])
        f["/cluster/ha/rules"] = None
        result = p.observation("storage", get=lambda path, *_: f.get(path), now=1000, collect_ha=True)
        self.assertEqual(result["ha_configuration"]["status"], "partial")
        self.assertIsNone(result["ha_configuration"]["rules"])
        with patch.object(p.cfg, "read_secure", return_value=("1000", None)):
            self.assertFalse(p.ha_due(4599))
            self.assertTrue(p.ha_due(4600))

    def test_tasks(self):
        rows = [
            {"upid": "one", "starttime": 100, "type": "qmigrate", "node": "node-a",
             "id": "100", "saved": "0"},
            {"upid": "one", "starttime": 100, "endtime": 200, "type": "qmigrate",
             "node": "node-a", "id": "100", "status": "OK"},
            {"upid": "two", "starttime": 300, "endtime": 400, "type": "vzmigrate",
             "id": "101", "status": "failure"},
            {"upid": "ignored", "starttime": 500, "type": "vncshell"},
        ]
        tasks, truncated = p.task_rows(rows, 600)
        self.assertFalse(truncated)
        self.assertEqual([x["outcome"] for x in tasks], ["error", "ok"])
        self.assertEqual(tasks[1]["task_node"], "node-a")
        self.assertNotIn("target_node", tasks[1])
        self.assertEqual(p.task_rows(None, 600), (None, False))
        tasks, truncated = p.task_rows([dict(rows[1], upid=str(i)) for i in range(101)], 600)
        self.assertTrue(truncated)
        self.assertEqual(len(tasks), 100)

    def test_ceph(self):
        raw = {"health": {"status": "HEALTH_WARN", "checks": {
            "SLOW": {"severity": "HEALTH_WARN", "muted": False,
                     "detail": [{"message": "osd.1 slow"}, {"message": "osd.2 slow"}]},
            "MUTED": {"severity": "HEALTH_WARN", "muted": True,
                      "detail": [{"message": "osd.2 slow"}]}}}}
        tree = {"nodes": [
            {"type": "host", "name": "node-a", "children": [1]},
            {"type": "host", "name": "node-b", "children": [2]},
            {"type": "osd", "id": 1}, {"type": "osd", "id": 2}]}
        perf = {"osdstats": {"osd_perf_infos": [
            {"id": 2, "perf_stats": {"commit_latency_ms": 3, "apply_latency_ms": 4}}]}}
        data, issues, states = p.ceph_observation(raw, tree, perf)
        self.assertEqual(states, {})
        self.assertEqual([i["node"] for i in issues], ["node-a", "node-b"])
        self.assertEqual(data["osds"][1]["commit_latency_ms"], 3)
        self.assertEqual(len(data["checks"]), 2)
        _, issues, states = p.ceph_observation(raw, None, None)
        self.assertIsNone(issues[0]["node"])
        self.assertEqual(states["ceph_tree"], "unknown")


if __name__ == "__main__":
    unittest.main()
