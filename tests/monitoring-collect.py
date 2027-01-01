#!/usr/bin/python3
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import subprocess
import tempfile
import stat
from types import SimpleNamespace

path = Path(__file__).resolve().parents[1] / "lib/monitoring-collect.py"
spec = importlib.util.spec_from_file_location("collect", path)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class Collect(unittest.TestCase):
    def test_memory(self):
        self.assertEqual(c.meminfo("MemTotal: 1024 kB\nMemAvailable: 256 kB\n")["MemTotal"], 1048576)
        self.assertEqual(c.pct(3, 4), 75)
        self.assertIsNone(c.pct(0, 0))

    def cgroup_memory(self, total, current, stats, thresholds=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in {
                "memory.max": total, "memory.current": current,
                "memory.swap.max": total, "memory.swap.current": 123,
                "memory.stat": "\n".join(f"{key} {value}" for key, value in stats.items()),
                "memory.events": "high 5\nmax 0\noom 0\noom_kill 0",
                "memory.pressure": "some avg10=0.00 avg60=0.00 avg300=0.00 total=42",
            }.items():
                (root / name).write_text(f"{value}\n")
            with patch.object(c, "CG", root):
                return c.memory("cgroup-v2-visible-root", {}, thresholds or {})

    def test_cgroup_memory_cache_and_shared_heap(self):
        mib = 1024 ** 2
        thresholds = {"ram_used_percent": {"warning": 80, "error": 90, "critical": None}}
        # Synthetic cache-heavy, shared-heap and swap-heavy containers.
        cases = [
            (1024, 960, 768, 0, 96, 192, 864),
            (8192, 3840, 3072, 2048, 768, 2816, 3072),
            (4096, 1200, 480, 4, 460, 724, 740),
            # A large shared-memory heap must still trigger a RAM warning.
            (1024, 960, 800, 700, 100, 860, 860),
        ]
        for total, current, file, shmem, inactive, used, working in cases:
            with self.subTest(total=total, current=current, shmem=shmem):
                stats = {key: value * mib for key, value in {
                    "file": file, "shmem": shmem, "inactive_file": inactive,
                    "active_file": file - shmem - inactive, "swapcached": 3,
                }.items()}
                stats.update(pswpin=100, pswpout=200)
                data, problems, status = self.cgroup_memory(total * mib, current * mib, stats, thresholds)
                self.assertEqual(status, "ok")
                self.assertEqual(data["memory_method"], "cgroup-file-minus-shmem-estimate")
                self.assertEqual(data["ram_used_bytes"], used * mib)
                self.assertEqual(data["ram_available_bytes"], (total - used) * mib)
                self.assertEqual(data["ram_current_bytes"], current * mib)
                self.assertEqual(data["ram_cache_bytes"], file * mib)
                self.assertEqual(data["ram_shmem_bytes"], shmem * mib)
                self.assertEqual(data["ram_file_cache_bytes"], (file - shmem) * mib)
                self.assertEqual(data["ram_working_set_bytes"], working * mib)
                self.assertEqual(data["ram_inactive_file_bytes"], stats["inactive_file"])
                self.assertEqual(data["ram_active_file_bytes"], stats["active_file"])
                self.assertEqual(data["ram_swap_cached_bytes"], 3 * mib)
                self.assertEqual(data["swap_in_pages"], 100)
                self.assertEqual(data["swap_out_pages"], 200)
                self.assertEqual(data["swap_used_bytes"], 123)
                self.assertEqual(data["oom_kill_count"], 0)
                self.assertEqual(data["memory_events"]["high"], 5)
                self.assertEqual(data["memory_psi"]["some"]["total"], 42)
                if 100 * used / total >= 80:
                    self.assertEqual(problems, [{"metric": "ram_used_percent", "severity": "warning",
                                                "value": 100 * used / total, "threshold": 80}])
                else:
                    self.assertEqual(problems, [])

    def test_cgroup_memory_missing_or_inconsistent_stats(self):
        for stats in ({"file": 600, "inactive_file": 100},
                      {"shmem": 50, "inactive_file": 100},
                      {"file": 600, "shmem": 700, "inactive_file": 100}):
            with self.subTest(stats=stats):
                data, _, status = self.cgroup_memory(1000, 900, stats)
                self.assertEqual(status, "ok")
                self.assertEqual(data["memory_method"], "cgroup-inactive-file-estimate")
                self.assertEqual(data["ram_used_bytes"], 800)
                self.assertIsNone(data["ram_file_cache_bytes"])
                self.assertIsNone(data["swap_in_pages"])
                self.assertIsNone(data["swap_out_pages"])
        data, problems, status = self.cgroup_memory(1000, 900, {"file": 600})
        self.assertEqual(status, "partial")
        self.assertEqual(data["memory_method"], "cgroup-memory-unknown")
        self.assertIsNone(data["ram_used_bytes"])
        self.assertIsNone(data["ram_available_bytes"])
        self.assertIsNone(data["ram_working_set_bytes"])
        self.assertEqual(problems, [])
        # A concurrent decrease in current RAM can make the cache larger than
        # current; never publish negative usage.
        data, _, _ = self.cgroup_memory(1000, 100, {"file": 200, "shmem": 0})
        self.assertEqual(data["ram_used_bytes"], 0)

    def test_system_memory_keeps_memavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "meminfo").write_text("MemTotal: 1024 kB\nMemAvailable: 256 kB\n"
                                         "MemFree: 64 kB\nCached: 512 kB\nBuffers: 16 kB\n"
                                         "SwapTotal: 512 kB\nSwapFree: 128 kB\n")
            (root / "vmstat").write_text("oom_kill 0\npswpin 5\npswpout 7\n")
            with patch.object(c, "PROC", root):
                data, _, status = c.memory("system", {}, {})
        self.assertEqual(status, "ok")
        self.assertEqual(data["memory_method"], "memavailable")
        self.assertEqual(data["ram_used_bytes"], 768 * 1024)
        self.assertEqual(data["ram_available_bytes"], 256 * 1024)
        self.assertEqual(data["swap_in_pages"], 5)
        self.assertEqual(data["swap_out_pages"], 7)
        self.assertNotIn("ram_shmem_bytes", data)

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

    def rbd_fixture(self, root):
        sys_block = root / "sys/block"
        proc = root / "proc"
        proc.mkdir()
        diskstats = ("8 0 sda 1 0 3 4 5 0 7 8 9 10 11\n"
                     "252 0 rbd0 2 0 4 6 8 0 10 12 0 14 16\n"
                     "252 16 rbd1 3 0 5 7 9 0 11 13 0 15 17\n"
                     "7 0 loop0 0 0 1 0 0 0 0 0 0 0 0\n")
        (proc / "diskstats").write_text(diskstats)
        for name in ("sda", "rbd0", "rbd1", "loop0"):
            (sys_block / name).mkdir(parents=True)
        (sys_block / "sda/dev").write_text("8:0\n")
        (sys_block / "sda/diskseq").write_text("34\n")
        path = sys_block / "rbd0"
        (path / "dev").write_text("252:0\n")
        (path / "diskseq").write_text("901\n")
        (path / "device").mkdir()
        for key, value in {
            "cluster_fsid": "c141c6a5-3909-4176-9f31-d0fd75a2bf28",
            "pool": "example", "pool_id": "7", "pool_ns": "",
            "name": "vm-123-disk-0", "image_id": "abc123",
            "current_snap": "-", "snap_id": "18446744073709551614",
        }.items():
            (path / "device" / key).write_text(value + "\n")
        return proc, sys_block, path, diskstats

    def test_rbd_metadata_preserves_all_disks_and_counters(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, sys_block, path, diskstats = self.rbd_fixture(Path(tmp))
            rows = c.collect_block_io(proc, sys_block)
            self.assertEqual(
                [{k: v for k, v in row.items() if k not in ("rbd", "io_layer", "counter_generation", "storage")} for row in rows],
                c.parse_disks(diskstats, {"sda", "rbd0", "rbd1"}))
            self.assertNotIn("rbd", rows[0])
            self.assertEqual(rows[0]["io_layer"], "device_io")
            self.assertEqual(rows[0]["counter_generation"], "diskseq:34")
            self.assertEqual(rows[1]["counter_generation"], "diskseq:901")
            self.assertIsNone(rows[2]["counter_generation"])
            self.assertEqual(rows[1]["io_layer"], "proxmox_guest_io")
            self.assertEqual(c.collect_block_io(proc, sys_block, "enabled")[1]["io_layer"], "device_io")
            (path / "device/current_snap").write_text("backup\n")
            self.assertEqual(c.collect_block_io(proc, sys_block, "proxmox")[1]["io_layer"], "snapshot_io")
            (path / "device/current_snap").write_text("-\n")
            self.assertEqual(c.system_io_layer("dm-0", "enabled", None), "logical_io")
            self.assertEqual(c.system_io_layer("md0", "proxmox", None), "logical_io")
            self.assertEqual(rows[1]["rbd"], {
                "cluster_fsid": "c141c6a5-3909-4176-9f31-d0fd75a2bf28",
                "pool": "example", "pool_id": "7", "namespace": "",
                "image": "vm-123-disk-0", "image_id": "abc123",
                "snapshot": "-", "snapshot_id": "18446744073709551614",
                "diskseq": "901", "vmid_hint": 123, "source": "node", "status": "ok",
            })
            self.assertEqual(rows[2]["rbd"], c.empty_rbd())
            (path / "device/name").write_text("arbitrary-image\n")
            (path / "device/pool_ns").write_text("example-namespace\n")
            metadata = c.collect_block_io(proc, sys_block)[1]["rbd"]
            self.assertEqual(metadata["namespace"], "example-namespace")
            self.assertIsNone(metadata["vmid_hint"])

    def test_native_partition_and_topology(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc, sys_block, _, diskstats = self.rbd_fixture(root)
            disk = sys_block / "sda"
            (disk / "slaves").mkdir()
            partition = disk / "sda1"
            partition.mkdir()
            (partition / "dev").write_text("8:1")
            (partition / "partition").write_text("1")
            dm = sys_block / "dm-0"
            (dm / "slaves").mkdir(parents=True)
            (dm / "slaves/sda1").symlink_to(partition)
            (dm / "dm").mkdir()
            (dm / "dm/name").write_text("example-swap")
            (dm / "dev").write_text("253:0")
            (dm / "diskseq").write_text("35")
            (proc / "diskstats").write_text(diskstats +
                "8 1 sda1 1 0 3 4 5 0 7 8 9 10 11\n"
                "253 0 dm-0 1 0 3 4 5 0 7 8 9 10 11\n")
            with patch.object(c, "swap_backings", return_value=({"253:0": {"device"}}, True)):
                rows = {r["name"]: r for r in c.collect_block_io(proc, sys_block)}
            self.assertEqual(rows["sda"]["io_layer"], "device_io")
            self.assertEqual(rows["sda"]["storage"]["backing_devices"], [])
            self.assertEqual(rows["sda"]["storage"]["swap_role"], "none")
            self.assertEqual(rows["sda1"]["io_layer"], "logical_io")
            self.assertEqual(rows["sda1"]["storage"]["backing_devices"], ["8:0"])
            self.assertEqual(rows["sda1"]["storage"]["device_kind"], "partition")
            self.assertTrue(rows["sda1"]["counter_generation"].startswith("partition:34:"))
            self.assertEqual(rows["dm-0"]["storage"], dict(kernel_name="dm-0",
                dm_name="example-swap", device_kind="stacked",
                backing_devices=["8:1"], swap_role="device", mount_role=None))
            self.assertEqual(rows["dm-0"]["read_bytes"], 1536)
            self.assertEqual(c.block_metadata(dm, "253:0", {"253:0": {"file_backing"}}, True)["swap_role"], "file_backing")
            self.assertEqual(c.block_metadata(dm, "253:0", {"253:0": {"device", "file_backing"}}, True)["swap_role"], "mixed")
            self.assertIsNone(c.block_metadata(dm, "253:0", {}, False)["swap_role"])
            self.assertIsNone(c.block_metadata(dm, "253:1", {}, True)["kernel_name"])

    def test_active_zram_swap_is_additional_logical_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, sys_block, _, diskstats = self.rbd_fixture(Path(tmp))
            zram = sys_block / "zram0"
            zram.mkdir()
            (zram / "dev").write_text("254:0")
            (zram / "diskseq").write_text("50")
            (zram / "slaves").mkdir()
            (proc / "diskstats").write_text(diskstats +
                "254 0 zram0 1 0 3 4 5 0 7 8 9 10 11\n")
            with patch.object(c, "swap_backings", return_value=({}, True)):
                self.assertNotIn("zram0", [r["name"] for r in c.collect_block_io(proc, sys_block)])
            with patch.object(c, "swap_backings", return_value=({"254:0": {"device"}}, True)):
                row = next(r for r in c.collect_block_io(proc, sys_block) if r["name"] == "zram0")
            self.assertEqual(row["io_layer"], "logical_io")
            self.assertEqual(row["storage"]["swap_role"], "device")

    def test_swap_backing_roles_and_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / "swaps").write_text("Filename Type Size Used Priority\n"
                "/dev/example partition 10 2 -2\n"
                "/swap\\040file file 10 1 -3\n"
                "/unreadable partition 10 0 -4\n")
            original_stat = Path.stat
            def mock_stat(path, *args, **kwargs):
                if str(path) == "/dev/example":
                    return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=c.os.makedev(253, 0))
                if str(path) == "/swap file":
                    return SimpleNamespace(st_mode=stat.S_IFREG, st_dev=c.os.makedev(8, 1))
                if str(path) == "/unreadable":
                    raise PermissionError()
                return original_stat(path, *args, **kwargs)
            with patch.object(Path, "stat", mock_stat):
                self.assertEqual(c.swap_backings(proc), ({"253:0": {"device"}, "8:1": {"file_backing"}}, False))
            (proc / "swaps").write_text("Filename Type Size Used Priority\n")
            self.assertEqual(c.swap_backings(proc), ({}, True))
            (proc / "swaps").unlink()
            self.assertEqual(c.swap_backings(proc), (None, False))

    def test_cgroup_topology_keeps_local_scope_and_counters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cg = root / "cg"
            cg.mkdir()
            (cg / "io.stat").write_text("253:0 rbytes=1 wbytes=2 rios=3 wios=4\n"
                                        "8:0 rbytes=0 wbytes=0 rios=0 wios=0")
            sysdev = root / "dev"
            sysdev.mkdir()
            dm = root / "dm-0"
            (dm / "slaves").mkdir(parents=True)
            (dm / "dev").write_text("253:0")
            (dm / "dm").mkdir()
            (dm / "dm/name").write_text("example")
            disk = root / "sda"
            disk.mkdir()
            (disk / "dev").write_text("8:0")
            (dm / "slaves/sda").symlink_to(disk)
            (sysdev / "253:0").symlink_to(dm)
            (root / "proc/self").mkdir(parents=True)
            (root / "proc/self/mountinfo").write_text("1 0 253:0 / / rw - ext4 /dev/example rw\n")
            with patch.object(c, "swap_backings") as swaps:
                rows = c.collect_cgroup_io(cg, sysdev, root / "proc")
            swaps.assert_not_called()
            self.assertEqual(rows[0]["name"], "253:0")
            self.assertEqual(rows[0]["storage"]["kernel_name"], "dm-0")
            self.assertEqual(rows[0]["storage"]["backing_devices"], ["8:0"])
            self.assertIsNone(rows[0]["storage"]["swap_role"])
            self.assertEqual(rows[0]["storage"]["mount_role"], "root")
            self.assertEqual(rows[1]["storage"]["mount_role"], "none")
            self.assertEqual(rows[0]["io_layer"], "device_io")
            self.assertEqual(rows[0]["read_bytes"], 1)
            self.assertIsNone(rows[1]["storage"]["kernel_name"])
            self.assertEqual(rows[1]["read_bytes"], 0)

    def test_rbd_partial_unverified_and_race(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, sys_block, path, _ = self.rbd_fixture(Path(tmp))
            (path / "device/image_id").unlink()
            metadata = c.collect_block_io(proc, sys_block)[1]["rbd"]
            self.assertEqual(metadata["status"], "partial")
            self.assertIsNone(metadata["image_id"])
            self.assertEqual(metadata["image"], "vm-123-disk-0")
            (path / "diskseq").unlink()
            metadata = c.collect_block_io(proc, sys_block)[1]["rbd"]
            self.assertEqual(metadata["status"], "unverified")
            self.assertIsNone(metadata["diskseq"])
            (path / "diskseq").write_text("901\n")

            # Simulate unmap/remap with the same name and device number during diskstats.
            original_read = Path.read_text
            def read_with_remap(file, *args, **kwargs):
                if file == proc / "diskstats":
                    (path / "diskseq").write_text("902\n")
                    (path / "device/name").write_text("vm-456-disk-0\n")
                return original_read(file, *args, **kwargs)

            with patch.object(Path, "read_text", read_with_remap):
                row = c.collect_block_io(proc, sys_block)[1]
            self.assertEqual(row["rbd"], c.empty_rbd())
            self.assertIsNone(row["counter_generation"])
            self.assertEqual(row["read_bytes"], 2048)
            self.assertEqual(c.collect_block_io(proc, sys_block)[1]["rbd"]["vmid_hint"], 456)
            (path / "dev").write_text("252:99\n")
            self.assertEqual(c.collect_block_io(proc, sys_block)[1]["rbd"], c.empty_rbd())

    def test_rbd_attribute_permission_failure_and_container_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, sys_block, path, _ = self.rbd_fixture(Path(tmp))
            original_read = Path.read_text
            def read_denied(file, *args, **kwargs):
                if file == path / "device/name":
                    raise PermissionError()
                return original_read(file, *args, **kwargs)
            with patch.object(Path, "read_text", read_denied):
                metadata = c.collect_block_io(proc, sys_block)[1]["rbd"]
            self.assertEqual(metadata["status"], "partial")
            self.assertIsNone(metadata["image"])
            self.assertIsNone(metadata["vmid_hint"])
        with patch.object(c, "parse_net", return_value=[]), \
                patch.object(Path, "read_text", return_value=""), \
                patch.object(c, "cmd", return_value=subprocess.CompletedProcess([], 1)), \
                patch.object(c, "collect_block_io") as collect, \
                patch.object(c, "collect_cgroup_io", side_effect=PermissionError), \
                patch.dict(c.os.environ, {"SERVER_TOOLS_MONITORING_PROFILE": "lxc"}):
            result, _, status = c.io("cgroup-v2-visible-root", {}, {})
        self.assertEqual(status, "ok")
        self.assertIsNone(result["block_io"])
        collect.assert_not_called()

    def test_cgroup_io_same_counter_contract(self):
        text = ("252:16 rbytes=1024 wbytes=4096 rios=2 wios=3 dbytes=5 dios=1\n"
                "8:0 wios=0 rios=0 wbytes=0 rbytes=18446744073709551615\n")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "io.stat").write_text(text)
            rows = c.collect_cgroup_io(root, root / "missing-sysfs", root / "missing-proc")
            st = root.stat()
            generation = f"cgroup:{st.st_dev}:{st.st_ino}"
            self.assertEqual(rows[0], {
                "name": "252:16", "major": 252, "minor": 16,
                "read_bytes": 1024, "write_bytes": 4096,
                "read_ops": 2, "write_ops": 3,
                "read_ms": None, "write_ms": None, "in_flight": None,
                "io_ms": None, "weighted_io_ms": None, "io_layer": "device_io",
                "counter_generation": generation,
                "storage": dict(kernel_name=None, dm_name=None, device_kind=None, backing_devices=None, swap_role=None, mount_role=None),
            })
            self.assertEqual(rows[1]["read_bytes"], 2**64 - 1)
            self.assertEqual(rows[1]["write_ops"], 0)
            self.assertEqual(rows[1]["counter_generation"], generation)
            (root / "io.stat").write_text("")
            self.assertEqual(c.collect_cgroup_io(root), [])
            (root / "io.stat").unlink()
            self.assertIsNone(c.optional(lambda: c.collect_cgroup_io(root)))

    def test_cgroup_io_invalid_and_duplicate_rows(self):
        valid = "8:0 rbytes=0 wbytes=0 rios=0 wios=0"
        for text in (
                valid + "\n" + valid,
                "bad:0 rbytes=0 wbytes=0 rios=0 wios=0",
                "8:0 rbytes=-1 wbytes=0 rios=0 wios=0",
                "8:0 rbytes=18446744073709551616 wbytes=0 rios=0 wios=0",
                "8:0 rbytes=1 wbytes=0 rios=0",
                valid + " rbytes=1"):
            with self.subTest(text=text):
                self.assertIsNone(c.optional(lambda: c.parse_cgroup_io(text)))

    def test_cgroup_io_root_replaced_during_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "old"
            root.mkdir()
            (root / "io.stat").write_text("8:0 rbytes=1 wbytes=2 rios=3 wios=4")
            original_read = Path.read_text
            def change(file, *args, **kwargs):
                result = original_read(file, *args, **kwargs)
                root.rename(root.parent / "previous")
                root.mkdir()
                return result
            with patch.object(Path, "read_text", change):
                self.assertIsNone(c.optional(lambda: c.collect_cgroup_io(root)))

    def test_io_profile_guard_and_source(self):
        cases = [
            ("lxc", "cgroup-v2-visible-root", "cgroup"),
            ("unknown", "cgroup-v2-visible-root", "cgroup"),
            ("enabled", "system", "native"),
            ("proxmox", "system", "native"),
            ("unknown", "system", "native"),
            ("lxc", "system", None),
            ("enabled", "cgroup-v2-visible-root", None),
            ("proxmox", "cgroup-v2-visible-root", None),
            ("disabled", "system", None),
            ("invalid", "system", None),
        ]
        for profile, scope, source in cases:
            with self.subTest(profile=profile, scope=scope), \
                    patch.dict(c.os.environ, {"SERVER_TOOLS_MONITORING_PROFILE": profile}), \
                    patch.object(Path, "read_text", return_value=""), \
                    patch.object(c, "cmd", return_value=subprocess.CompletedProcess([], 1)), \
                    patch.object(c, "collect_block_io", return_value=["native"]) as native, \
                    patch.object(c, "collect_cgroup_io", return_value=["cgroup"]) as cgroup:
                data, _, status = c.io(scope, {}, {})
                self.assertEqual(status, "ok")
                self.assertEqual(data["block_io"], [source] if source else None)
                if source == "native":
                    native.assert_called_once_with(c.PROC, Path("/sys/block"), profile)
                else:
                    native.assert_not_called()
                if source == "cgroup":
                    cgroup.assert_called_once_with(c.CG)
                else:
                    cgroup.assert_not_called()

    def test_mount(self):
        self.assertEqual(list(c.mounts(r"1 0 8:1 / /foo\040bar rw - ext4 /dev/sda rw", {"ext4"})),
                         [("/foo bar", "ext4", "/dev/sda", False, 8, 1)])

    def test_filesystem_violation_threshold_and_target(self):
        mount = "1 0 8:1 / /example rw - ext4 /dev/sda rw"
        limits = {"filesystem_used_percent": {"warning": 80, "error": 90, "critical": 95},
                  "inode_used_percent": {"warning": 80, "error": 90, "critical": 95}}
        result = subprocess.CompletedProcess([], 0, "4096 100 8 8 100 3")
        with patch.object(Path, 'read_text', return_value=mount), patch.object(c, 'cmd', return_value=result):
            data, problems, status = c.filesystem('system', {'filesystem_types': '["ext4"]'}, limits)
        self.assertEqual(status, 'ok')
        self.assertEqual((data['filesystems'][0]['major'], data['filesystems'][0]['minor']), (8, 1))
        self.assertEqual(problems, [
            dict(metric='filesystem_used_percent', severity='error', value=92, threshold=90, target='/example'),
            dict(metric='inode_used_percent', severity='critical', value=97, threshold=95, target='/example')])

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
        self.assertEqual(c.json.loads(d["paths"]), {})
        self.assertEqual(c.json.loads(d["path_users"]), {})
        self.assertEqual(c.json.loads(d["smart_devices"]), [])
        self.assertIn("ext4", c.json.loads(d["filesystem_types"]))
        self.assertEqual(d["io_kernel_events"], "auto")
        for override in ("enabled", "disabled"):
            self.assertEqual(c.cfg.effective(c.DEFAULTS.read_text(),
                                             f'io_kernel_events="{override}"')["io_kernel_events"], override)

    def test_paths_configuration(self):
        self.assertEqual(c.configured_paths('["/a","/b"]'), {"/a": "warning", "/b": "warning"})
        self.assertEqual(c.configured_paths('{"/a":"critical","/b":"error"}'),
                         {"/a": "critical", "/b": "error"})
        self.assertEqual(c.configured_paths('["/x","/x"]'), {"/x": "warning"})
        self.assertEqual(c.configured_paths('{"/x":"warning","/x":"warning"}'), {"/x":"warning"})
        self.assertEqual(c.configured_services('{"test.service":"active","test.service":"active"}'),
                         {"test.service":"active"})
        self.assertEqual(c.configured_smart_devices('["/dev/sda","/dev/sda"]'), ["/dev/sda"])
        for value in ('null', 'true', '["relative"]', '[1]',
                      '{"/x":"warning","/x":"error"}', '{"/x":"info"}',
                      '{"/x":null}', '{"": "error"}', 'not json',
                      c.json.dumps(["/a\n"]), c.json.dumps(["/" + "x" * 1024]),
                      c.json.dumps(["/" + str(i) for i in range(33)])):
            with self.subTest(value=value), self.assertRaises((ValueError, c.ConfigurationError)):
                c.paths("system", {"paths": value}, {})

    def test_paths_exist_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder, file, absent = root / "directory", root / "file with spaces", root / "missing"
            folder.mkdir()
            file.touch()
            settings = {"paths": c.json.dumps({str(folder): "warning", str(file): "error",
                                                str(absent): "critical"})}
            data, problems, status = c.paths("cgroup-v2-visible-root", settings, {})
            self.assertEqual(status, "ok")
            self.assertEqual([r["exists"] for r in data["paths"]], [True, True, False])
            self.assertEqual(problems, [dict(metric="path_exists", target=str(absent),
                                             severity="critical", value="missing")])
            self.assertEqual(c.category(problems, status), "critical")
            self.assertFalse(absent.exists())
            absent.mkdir()
            data, problems, status = c.paths("system", settings, {})
            self.assertEqual([r["status"] for r in data["paths"]], ["ok"] * 3)
            self.assertEqual(c.category(problems, status), "info")
            link = root / "link"
            link.symlink_to(folder)
            self.assertEqual(c.path_status(str(link)), "ok")
            link.unlink()
            link.symlink_to(root / "absent")
            self.assertEqual(c.path_status(str(link)), "missing")
            self.assertEqual(c.path_status(str(file / "child")), "missing")

    def test_paths_failure_and_severity(self):
        settings = {"paths": '{"/warn":"warning","/err":"error","/crit":"critical","/healthy":"warning","/unknown":"error"}'}
        responses = [subprocess.CompletedProcess([], 10), subprocess.CompletedProcess([], 11),
                     subprocess.TimeoutExpired([], 2), subprocess.CompletedProcess([], 0),
                     subprocess.CompletedProcess([], 1)]
        with patch.object(c, "cmd", side_effect=responses) as command:
            data, problems, status = c.paths("system", settings, {})
        self.assertEqual(status, "partial")
        self.assertEqual([r["status"] for r in data["paths"]],
                         ["missing", "inaccessible", "timeout", "ok", "unknown"])
        self.assertEqual([r["exists"] for r in data["paths"]], [False, None, None, True, None])
        self.assertEqual([p["severity"] for p in problems], ["warning", "error", "critical"])
        self.assertEqual(c.category(problems, status), "critical")
        self.assertEqual(c.category(problems[:1], status), "warning")
        self.assertEqual(c.category(problems[:2], status), "error")
        self.assertTrue(all(call.args[1] == 2 for call in command.call_args_list))
        with patch.object(c, "cmd") as command:
            for value in ("{}", "[]"):
                data, problems, status = c.paths("system", {"paths": value}, {})
                self.assertEqual((data, problems, status), ({"paths": []}, [], "ok"))
                self.assertEqual(c.category(problems, status), "info")
        command.assert_not_called()

    def test_path_users_configuration(self):
        expected = {"/x": "error", "/y": "warning"}
        self.assertEqual(c.configured_path_users('{"/x":"appuser","/x":"appuser"}', expected),
                         {"/x": "appuser"})
        self.assertEqual(c.configured_path_users('{"/x":"appuser"}', expected),
                         {"/x": "appuser"})
        local = """path_users='{"/x":"#12345","/y":"appuser"}'"""
        effective = c.cfg.effective(c.DEFAULTS.read_text(), local)
        self.assertEqual(c.configured_path_users(effective["path_users"], expected),
                         {"/x": "#12345", "/y": "appuser"})
        for uid in ("#1", "#4294967294"):
            self.assertEqual(c.configured_path_users(c.json.dumps({"/x": uid}), expected),
                             {"/x": uid})
        for value in ('null', '[]', '{"/z":"appuser"}', '{"/x":"root"}',
                      '{"/x":"#0"}', '{"/x":"#0000"}', '{"/x":"#01"}',
                      '{"/x":"#-1"}', '{"/x":"#+1"}', '{"/x":"#4294967295"}',
                      '{"/x":"#4294967296"}', '{"/x":"#12345678901234567890"}',
                      '{"/x":"#１２３"}', '{"/x":"#123:#123"}', '{"/x":"#123 "}',
                      '{"/x":"12345"}', '{"/x":12345}', '{"/x":"0"}', '{"/x":"-u"}',
                      '{"/x":"user name"}', '{"/x":null}', '{"/x":["appuser"]}',
                      '{"/x":"one","/x":"two"}', '{"/x":""}'):
            with self.subTest(value=value), self.assertRaises(c.ConfigurationError):
                c.paths("system", {"paths": c.json.dumps(expected), "path_users": value}, {})

    def test_delegated_path_probe(self):
        target = "/configured marker with spaces"
        settings = {"paths": c.json.dumps({target: "error", "/ordinary": "warning"}),
                    "path_users": c.json.dumps({target: "appuser"})}
        direct = [str(c.PATH_PROBE), "/ordinary"]
        delegated = ["/usr/bin/sudo", "-n", "-u", "appuser", "--",
                     str(c.PATH_PROBE), "--unprivileged", target]
        for outcome, expected, exists in (
                (0, "ok", True), (10, "missing", False),
                (11, "inaccessible", None), (1, "inaccessible", None),
                (2, "inaccessible", None), (127, "inaccessible", None),
                (FileNotFoundError(), "inaccessible", None),
                (PermissionError(), "inaccessible", None),
                (subprocess.TimeoutExpired(delegated, 2), "timeout", None)):
            response = subprocess.CompletedProcess(delegated, outcome) if isinstance(outcome, int) else outcome
            with self.subTest(outcome=outcome), patch.object(c, "cmd", side_effect=[
                    response, subprocess.CompletedProcess(direct, 0)]) as command:
                data, problems, status = c.paths("system", settings, {})
                self.assertEqual([call.args for call in command.call_args_list],
                                 [(delegated, 2), (direct, 2)])
                self.assertEqual(data["paths"], [
                    dict(path=target, configured_severity="error", status=expected, exists=exists),
                    dict(path="/ordinary", configured_severity="warning", status="ok", exists=True)])
                self.assertEqual(problems, [] if expected == "ok" else [
                    dict(metric="path_exists", target=target, severity="error", value=expected)])
                self.assertEqual(status, "ok" if expected in ("ok", "missing") else "partial")

    def test_delegated_numeric_uid_path_probe(self):
        target = "/configured marker"
        settings = {"paths": c.json.dumps({target: "error"}),
                    "path_users": c.json.dumps({target: "#12345"})}
        delegated = ["/usr/bin/sudo", "-n", "-u", "#12345", "--",
                     str(c.PATH_PROBE), "--unprivileged", target]
        for outcome, expected, exists in ((0, "ok", True), (1, "inaccessible", None)):
            with self.subTest(outcome=outcome), patch.object(c, "cmd", return_value=
                    subprocess.CompletedProcess(delegated, outcome)) as command:
                data, problems, status = c.paths("system", settings, {})
                command.assert_called_once_with(delegated, 2)
                self.assertEqual(data["paths"], [
                    dict(path=target, configured_severity="error", status=expected, exists=exists)])
                self.assertEqual(problems, [] if outcome == 0 else [
                    dict(metric="path_exists", target=target, severity="error", value=expected)])
                self.assertEqual(status, "ok" if outcome == 0 else "partial")

    def test_path_probe_argument_and_uid_guard(self):
        probe_spec = importlib.util.spec_from_file_location("path_probe", c.PATH_PROBE)
        probe = importlib.util.module_from_spec(probe_spec)
        probe_spec.loader.exec_module(probe)
        with patch.object(probe.os, "geteuid", return_value=0), patch.object(probe.os, "stat") as lookup:
            self.assertEqual(probe.main(["--unprivileged", "/marker"]), 11)
            self.assertEqual(probe.main(["relative"]), 2)
            self.assertEqual(probe.main(["/marker", "/another"]), 2)
            lookup.assert_not_called()
        with patch.object(probe.os, "geteuid", return_value=621), patch.object(probe.os, "stat") as lookup:
            self.assertEqual(probe.main(["--unprivileged", "/marker"]), 0)
            lookup.assert_called_once_with("/marker")

    def smart_sample(self, **overrides):
        data = {
            "smart_status": {"passed": True},
            "temperature": {"current": 57},
            "nvme_smart_health_information_log": {
                "temperature": 57, "temperature_sensors": [57, None, 72],
                "critical_warning": 0, "percentage_used": 64,
                "warning_temp_time": 5999, "critical_comp_time": 1839,
                "media_errors": 0, "num_err_log_entries": 12,
                "unsafe_shutdowns": 2, "available_spare": 100,
                "available_spare_threshold": 10, "power_on_hours": 1234},
            "smartctl": {"output": ["Warning  Comp. Temp. Threshold:     70 Celsius",
                                     "Critical Comp. Temp. Threshold:     80 Celsius"]},
            "serial_number": "not-published"}
        data.update(overrides)
        return data

    def test_smart_nvme_projection_and_active_warnings(self):
        for health, warning, code, severity in ((True, 0, 0, None),
                (False, 2, 8, "critical"), (True, 2, 0, "critical"),
                (True, 0, 16, "warning"), (False, 0, 12, "critical")):
            data = self.smart_sample(smart_status={"passed": health})
            data["nvme_smart_health_information_log"]["critical_warning"] = warning
            row = {"device": "/dev/nvme0n1"}
            problems, partial = c.smart_observation(data, row, code)
            self.assertEqual(row["temperature_c"], 57)
            self.assertEqual(row["temperature_sensors_c"], [57, None, 72])
            self.assertEqual(row["temperature_warning_threshold_c"], 70)
            self.assertEqual(row["temperature_critical_threshold_c"], 80)
            self.assertEqual(row["percentage_used"], 64)
            self.assertEqual(row["warning_temperature_minutes"], 5999)
            self.assertEqual(row["critical_temperature_minutes"], 1839)
            self.assertEqual(row["media_errors"], 0)
            self.assertEqual(row["error_log_entries"], 12)
            self.assertNotIn("serial_number", row)
            self.assertEqual(partial, bool(code & 7))
            self.assertEqual([p["severity"] for p in problems], [severity] if severity else [])
        data = self.smart_sample(nvme_composite_temperature_threshold={"warning": 75, "critical": 85})
        row = {"device": "/dev/nvme0"}
        c.smart_observation(data, row, 0)
        self.assertEqual((row["temperature_warning_threshold_c"], row["temperature_critical_threshold_c"]), (75, 85))

    def test_smart_structured_identify_temperature_limits(self):
        data = self.smart_sample(temperature={"current": 42, "op_limit_max": 65,
                                              "critical_limit_max": 75})
        row = {"device": "/dev/nvme0n1"}
        problems, partial = c.smart_observation(data, row, 0)
        self.assertEqual(row["temperature_c"], 42)
        self.assertEqual(row["temperature_warning_threshold_c"], 65)
        self.assertEqual(row["temperature_critical_threshold_c"], 75)
        self.assertEqual(problems, [])
        self.assertFalse(partial)

    def test_smart_ata_and_missing_fields(self):
        data = {"smart_status": {"passed": True},
                "temperature": {"current": 32, "op_limit_max": 60, "op_limit_min": 0,
                                "lifetime_over_limit_minutes": 5},
                "endurance_used": {"current_percent": 8},
                "ata_smart_attributes": {"table": [
                    {"id": 5, "raw": {"value": 4}}, {"id": 197, "raw": {"value": 1}},
                    {"id": 198, "raw": {"value": 0}}, {"id": 199, "raw": {"value": 3}},
                    {"id": 190, "name": "Airflow_Temperature_Cel", "raw": {"string": "31 (Min/Max 20/42)", "value": 999}},
                    {"id": 194, "name": "Temperature_Celsius", "raw": {"string": "32", "value": 123456}}]}}
        row = {"device": "/dev/sda"}
        problems, partial = c.smart_observation(data, row, 0)
        self.assertFalse(partial)
        self.assertEqual(row["ata_temperature_sensors_c"], {"190": 31, "194": 32})
        self.assertEqual(row["percentage_used"], 8)
        self.assertEqual(row["temperature_warning_threshold_c"], 60)
        self.assertIsNone(row["temperature_critical_threshold_c"])
        self.assertIsNone(row["temperature_sensors_c"])
        self.assertIsNone(row["warning_temperature_minutes"])
        self.assertEqual(row["temperature_lifetime_over_limit_minutes"], 5)
        self.assertEqual(row["interface_crc_errors"], 3)
        self.assertEqual(problems[0]["metric"], "smart_sectors")
        row = {"device": "/dev/sdb"}
        problems, partial = c.smart_observation({"smart_status": {"passed": True},
                                                "temperature": {"current": False}}, row, 0)
        self.assertFalse(partial)
        self.assertEqual(problems, [])
        self.assertIsNone(row["temperature_c"])
        self.assertIsNone(row["percentage_used"])
        self.assertIsNone(row["reallocated"])
        self.assertIsNone(row["media_errors"])
        for data, code in (({}, 0), ([], 0), ({}, -9)):
            self.assertEqual(c.smart_observation(data, {"device": "/dev/sdb"}, code), ([], True))

    def test_smart_hardware_identification(self):
        nvme = self.smart_sample(device={"protocol": "NVMe"}, model_name=" Example NVMe ",
                                 firmware_version="1.0", user_capacity={"bytes": 1000000000000},
                                 nvme_total_capacity=2000000000000, model_family="Not a manufacturer")
        row = {"device": "/dev/nvme0n1"}
        c.smart_observation(nvme, row, 0)
        self.assertEqual(row["model"], "Example NVMe")
        self.assertIsNone(row["manufacturer"])
        self.assertEqual(row["drive_type"], "nvme")
        self.assertEqual(row["protocol"], "NVMe")
        self.assertEqual(row["capacity_bytes"], 1000000000000)
        self.assertEqual(row["nvme_total_capacity_bytes"], 2000000000000)
        self.assertEqual(row["firmware_version"], "1.0")
        self.assertEqual(row["temperature_c"], 57)
        self.assertNotIn("serial_number", row)
        for rate, sata, expected in ((7200, {}, "hdd"), (0, {"string": "SATA 3.3"}, "sata_ssd"),
                                     (0, {}, "ssd"), (None, {}, None)):
            data = {"smart_status": {"passed": True}, "device": {"protocol": "ATA"},
                    "rotation_rate": rate, "sata_version": sata, "model_name": "Example drive",
                    "firmware_version": "2", "user_capacity": {"bytes": 500000000000}}
            row = {"device": "/dev/sda"}
            c.smart_observation(data, row, 0)
            self.assertEqual(row["drive_type"], expected)
            self.assertEqual(row["capacity_bytes"], 500000000000)
        data = {"smart_status": {"passed": True}, "device": {"protocol": "SCSI"},
                "vendor": "Example Vendor", "product": "Example Disk", "revision": "A1"}
        row = {"device": "/dev/sdb"}
        c.smart_observation(data, row, 0)
        self.assertEqual((row["manufacturer"], row["model"], row["firmware_version"]),
                         ("Example Vendor", "Example Disk", "A1"))
        for vendor in ("ATA", "NVMe", None):
            row = {"device": "/dev/sdb"}
            c.smart_observation({"smart_status": {"passed": True}, "vendor": vendor,
                                 "model_name": "bad\nmodel", "rotation_rate": False,
                                 "user_capacity": {"bytes": True}, "firmware_version": "x" * 257}, row, 0)
            for key in ("manufacturer", "model", "drive_type", "capacity_bytes", "firmware_version"):
                self.assertIsNone(row[key])
        row = {"device": "/dev/sdb"}
        c.smart_observation({"model_name": "Standby device"}, row, 0)
        self.assertNotIn("model", row)

    def test_smart_device_probe_selection_and_no_wakeup(self):
        settings = {"smart_devices": '["/dev/nvme0","/dev/sda","/dev/tty0"]'}
        modes = [SimpleNamespace(st_mode=stat.S_IFCHR), SimpleNamespace(st_mode=stat.S_IFBLK),
                 SimpleNamespace(st_mode=stat.S_IFCHR)]
        replies = [subprocess.CompletedProcess([], 0, c.json.dumps(self.smart_sample())),
                   subprocess.CompletedProcess([], 0, "{}")]
        # Synthetic devices have no host-specific by-id/by-path aliases.
        # Do not let real alias lookups consume the mocked device stat calls.
        with patch.object(c.shutil, "which", return_value="/usr/sbin/smartctl"), \
                patch.object(c.Path, "iterdir", return_value=[]), \
                patch.object(c.os, "stat", side_effect=modes), \
                patch.object(c.os.path, "realpath", side_effect=lambda p: p), \
                patch.object(c, "cmd", side_effect=replies) as command:
            data, problems, status = c.smart("system", settings, {})
        self.assertEqual(status, "partial")
        self.assertEqual([r["status"] for r in data["disks"]], ["ok", "skipped_or_unknown", "unknown"])
        self.assertEqual(data["disks"][0]["identity_quality"], "device_path")
        self.assertEqual(problems, [])
        self.assertEqual(command.call_count, 2)
        # smartctl 7.5 rejects the equals sign in the short form -j=o.
        for call, device in zip(command.call_args_list, ("/dev/nvme0", "/dev/sda")):
            self.assertEqual(call.args, (["/usr/sbin/smartctl", "--json=o", "-x", "-n", "standby,0", device], 8))
        with patch.object(c, "cmd") as command:
            self.assertEqual(c.smart("system", {"smart_devices": "[]"}, {}), ({"disks": []}, [], "not_configured"))
            command.assert_not_called()
        for value in ("null", "true", '["/tmp/test"]', '["/dev/../etc"]', "[3]", "{", '["bad"]'):
            with self.subTest(value=value), self.assertRaises(c.ConfigurationError):
                c.smart("system", {"smart_devices": value}, {})

    def test_temperature_precedence_and_exact_thresholds(self):
        defaults = c.SMART_DEFAULTS
        row = dict(device="/dev/sda", drive_type="hdd", temperature_warning_threshold_c=68,
                   temperature_critical_threshold_c=71)
        limits, source = c.effective_temperature(row, {}, defaults)
        self.assertEqual((limits, source), (dict(warning=58, error=68, critical=71), "manufacturer_two_limits"))
        row["temperature_warning_threshold_c"] = None
        self.assertEqual(c.effective_temperature(row, {}, defaults)[0], dict(warning=51, error=61, critical=71))
        row["temperature_critical_threshold_c"] = None
        self.assertEqual(c.effective_temperature(row, {}, defaults)[0], defaults["hdd"])
        row["drive_type"] = None
        self.assertEqual(c.effective_temperature(row, {}, defaults), (None, "unknown"))
        override = dict(warning=48, error=58, critical=68)
        self.assertEqual(c.effective_temperature(row, {"/dev/sda": override}, defaults), (override, "local_override"))
        for value, level in ((47, None), (48, "warning"), (58, "error"), (68, "critical")):
            problems = c.violations({"smart_temperature_c": value}, {"smart_temperature_c": override})
            self.assertEqual(problems[0]["severity"] if problems else None, level)
        for invalid in (dict(warning=50, error=40, critical=70), dict(warning=True, error=60, critical=70)):
            with self.assertRaises(ValueError):
                c.validate_temperature_limits(invalid)
        self.assertEqual(c.validate_temperature_limits(dict(warning=None, error=None, critical=None)),
                         dict(warning=None, error=None, critical=None))

    def test_smart_identity_and_snapshot(self):
        row = dict(device="/dev/sda", model="Disk example", manufacturer="Vendor", status="ok")
        a = c.stable_disk_identity({"wwn": {"naa": 5, "oui": 123, "id": 456}, "serial_number": "SN-example"}, row)
        b = c.stable_disk_identity({"wwn": {"naa": 5, "oui": 123, "id": 456}}, dict(row, device="/dev/sdb"))
        self.assertEqual(a[:2], b[:2])
        self.assertEqual(a[1], "hardware")
        row.update(disk_identity=a[0], identity_quality=a[1], _inventory={"serial_number": a[2]})
        data = c.smart_metadata([row], ["/dev/sda"], "ok")
        self.assertEqual(data["disks"][0]["serial_number"], "SN-example")
        self.assertEqual(data["disks"][0]["disk_metadata_id"], row["disk_metadata_id"])
        self.assertNotIn("_inventory", row)
        self.assertNotIn("serial_number", row)
        with patch.object(c.inv, "read_state", return_value=data):
            self.assertEqual(c.cached_smart_inventory(["/dev/sda"])["status"], "ok")
            self.assertEqual(c.cached_smart_inventory(["/dev/sdb"])["status"], "unknown")

    def test_reboot_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker, pkgs = Path(tmp) / "marker", Path(tmp) / "pkgs"
            marker.touch()
            pkgs.write_text("libc6\nlinux-image-amd64\nlibc6\n")
            result = c.reboot_evidence(marker, pkgs)
            self.assertEqual(result["packages"], ["libc6", "linux-image-amd64"])
            self.assertIsNotNone(result["marker_mtime"])
            pkgs.write_text("private arbitrary text")
            self.assertIsNone(c.reboot_evidence(marker, pkgs)["packages"])
            pkgs.unlink()
            self.assertIsNone(c.reboot_evidence(marker, pkgs)["packages"])

    def test_launcher_observation_freshness(self):
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp)
            (public / "revision").write_text("abc")
            (public / "branch").write_text("development")
            value = dict(status="current", revision="abc", branch="development",
                         boot_id="boot", observed_epoch_s=100)
            with patch.object(c.inv, "read_state", return_value=value), patch.object(c.inv, "boot_id", return_value="boot"):
                self.assertEqual(c.inv.current_launcher(public, 101)["status"], "current")
                self.assertEqual(c.inv.current_launcher(public, 7301)["status"], "unknown")
                (public / "branch").write_text("testing")
                self.assertEqual(c.inv.current_launcher(public, 101)["status"], "unknown")

    def test_io_journal_unavailable_warns_without_losing_counters(self):
        m = c.io_events
        denied = m.collect(access=lambda: False)
        cases = [
            (denied, "enabled", "system", "enabled", True),
            (dict(io_event_status="unknown", io_event_reason="journal_or_checkpoint_unavailable",
                  io_events=None), "enabled", "system", "enabled", True),
            (dict(io_event_status="unknown", io_event_reason="no_visible_kernel_records",
                  io_events=None), "enabled", "system", "proxmox", True),
            (dict(io_event_status="ok", io_event_reason=None, io_events=[]),
             "enabled", "system", "enabled", False),
            (dict(io_event_status="partial", io_event_reason="event_batch_limit", io_events=[]),
             "enabled", "system", "enabled", False),
            (denied, "disabled", "system", "enabled", False),
            (denied, "enabled", "cgroup-v2-visible-root", "lxc", False),
        ]
        for result, enabled, scope, profile, warn in cases:
            with self.subTest(result=result, enabled=enabled, scope=scope, profile=profile), \
                    patch.dict(c.os.environ, {"SERVER_TOOLS_MONITORING_PROFILE": profile,
                                              "SERVER_TOOLS_COLLECT_IO_EVENTS": "1"}), \
                    patch.object(Path, "read_text", return_value=""), \
                    patch.object(c, "cmd", return_value=subprocess.CompletedProcess([], 1)), \
                    patch.object(c, "collect_block_io", return_value=["native"]), \
                    patch.object(c, "collect_cgroup_io", return_value=["cgroup"]), \
                    patch.object(m, "collect", return_value=result) as collect, \
                    patch.object(m, "deactivate", return_value=True):
                data, problems, status = c.io(scope, {"io_kernel_events": enabled}, {})
                self.assertEqual(status, "ok")
                self.assertEqual(data["block_io"], ["native" if scope == "system" else "cgroup"])
                self.assertEqual(c.category(problems, status), "warning" if warn else "info")
                if warn:
                    self.assertEqual(problems, [{"metric": "io_event_coverage", "target": "kernel_journal",
                                                 "severity": "warning", "value": result["io_event_reason"]}])
                    self.assertIsNone(data["io_events"])
                else:
                    self.assertEqual(problems, [])
                if enabled == "disabled" or scope != "system":
                    collect.assert_not_called()
                    self.assertEqual(data["io_event_status"], "not_applicable")

    def test_io_journal_auto_policy(self):
        m = c.io_events
        # mode, profile, collector scope, VM detection, probe, skip reason
        cases = [
            (None, "enabled", "system", True, True, "virtual_machine"),
            ("auto", "enabled", "system", False, True, None),
            ("auto", "unknown", "system", None, True, None),
            ("auto", "proxmox", "system", True, False, None),
            ("enabled", "enabled", "system", True, False, None),
            ("disabled", "enabled", "system", False, False, "disabled_by_config"),
            ("disabled", "proxmox", "system", False, False, "disabled_by_config"),
            ("auto", "lxc", "cgroup-v2-visible-root", True, False, "container_scope"),
            ("enabled", "enabled", "cgroup-v2-visible-root", True, False, "container_scope"),
            ("enabled", "lxc", "system", False, False, "container_scope"),
        ]
        observed = dict(io_event_status="ok", io_event_reason=None, io_events=[])
        for mode, profile, scope, vm, probe, reason in cases:
            with self.subTest(mode=mode, profile=profile, scope=scope, vm=vm), \
                    patch.dict(c.os.environ, {"SERVER_TOOLS_MONITORING_PROFILE": profile,
                                              "SERVER_TOOLS_COLLECT_IO_EVENTS": "1"}), \
                    patch.object(Path, "read_text", return_value=""), \
                    patch.object(c, "cmd", return_value=subprocess.CompletedProcess([], 1)), \
                    patch.object(c, "collect_block_io", return_value=["native"]), \
                    patch.object(c, "collect_cgroup_io", return_value=["cgroup"]), \
                    patch.object(c, "pressure", return_value={"some": {"total": 42}}), \
                    patch.object(m, "virtual_machine", return_value=vm) as detect, \
                    patch.object(m, "collect", return_value=observed) as collect, \
                    patch.object(m, "deactivate", return_value=True) as deactivate:
                data, problems, status = c.io(scope, {} if mode is None else {"io_kernel_events": mode}, {})
                self.assertEqual((status, problems), ("ok", []))
                self.assertEqual(data["block_io"], ["native"] if scope == "system" and profile != "lxc"
                                 else ["cgroup"] if scope != "system" and profile == "lxc" else None)
                self.assertEqual(data["io_psi"], {"some": {"total": 42}})
                self.assertEqual(data["interfaces"], [])
                self.assertEqual(detect.call_count, int(probe))
                self.assertEqual(collect.call_count, int(reason is None))
                self.assertEqual(deactivate.call_count, int(reason in ("virtual_machine", "disabled_by_config")))
                self.assertEqual(data["io_event_status"], "ok" if reason is None else "not_applicable")
                self.assertEqual(data["io_event_reason"], reason)
                self.assertEqual(data["io_events"], [] if reason is None else None)

    def test_io_journal_auto_failure_and_manual_collection(self):
        m = c.io_events
        with patch.dict(c.os.environ, {"SERVER_TOOLS_MONITORING_PROFILE": "enabled",
                                        "SERVER_TOOLS_COLLECT_IO_EVENTS": "1"}), \
                patch.object(Path, "read_text", return_value=""), \
                patch.object(c, "cmd", return_value=subprocess.CompletedProcess([], 1)), \
                patch.object(c, "collect_block_io", return_value=["native"]), \
                patch.object(m, "virtual_machine", return_value=None) as detect, \
                patch.object(m, "collect", return_value=m.collect(access=lambda: False)) as collect, \
                patch.object(m, "deactivate", return_value=False) as deactivate:
            data, problems, status = c.io("system", {}, {})
            self.assertEqual((status, data["io_event_reason"]), ("ok", "journal_access_unverified"))
            self.assertEqual(problems[0]["severity"], "warning")
            collect.assert_called_once()
            deactivate.assert_not_called()
            detect.return_value = True
            data, problems, status = c.io("system", {}, {})
            self.assertEqual((status, data["io_event_status"], data["io_events"]), ("ok", "unknown", None))
            self.assertEqual(problems, [dict(metric="io_event_coverage", target="kernel_journal",
                                             severity="warning", value="checkpoint_deactivation_failed")])
            collect.assert_called_once()
            deactivate.assert_called_once()
            with self.assertRaises(c.ConfigurationError):
                c.io("system", {"io_kernel_events": "invalid"}, {})
            with patch.dict(c.os.environ, {"SERVER_TOOLS_COLLECT_IO_EVENTS": "0"}):
                data, problems, status = c.io("system", {}, {})
                self.assertNotIn("io_event_status", data)
                self.assertEqual((status, problems), ("ok", []))
            self.assertEqual(detect.call_count, 2)

    def test_virtual_machine_probe(self):
        m = c.io_events
        cases = [(0, "kvm\n", "", True), (0, "vm-other\n", "", True),
                 (1, "none\n", "", False), (1, "", "", None),
                 (0, "none\n", "", None), (0, "kvm\n", "error", None),
                 (2, "none\n", "", None)]
        for rc, stdout, stderr, expected in cases:
            with self.subTest(rc=rc, stdout=stdout, stderr=stderr), \
                    patch.object(m.subprocess, "run",
                                 return_value=subprocess.CompletedProcess([], rc, stdout, stderr)) as run:
                self.assertIs(m.detect_virtual_machine(), expected)
                self.assertEqual(run.call_args.args[0], ["/usr/bin/systemd-detect-virt", "--vm"])
                self.assertEqual(run.call_args.kwargs["timeout"], 1)
        for error in (OSError("missing"), subprocess.TimeoutExpired("probe", 1)):
            with patch.object(m.subprocess, "run", side_effect=error):
                self.assertIsNone(m.detect_virtual_machine())

    def test_virtual_machine_boot_cache_and_deactivation(self):
        m = c.io_events
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            boot = root / "boot"
            boot.write_text("first")
            cache = root / "virtualization.json"
            # Keep tests independent of root ownership of the temporary directory.
            def save(path, value):
                path.write_text(c.json.dumps(value))
                path.chmod(0o600)
            with patch.object(m, "write_private", side_effect=save) as write, \
                    patch.object(m.subprocess, "run",
                                 return_value=subprocess.CompletedProcess([], 0, "kvm\n", "")) as run:
                def check():
                    return m.virtual_machine(runtime=root, boot_path=boot)
                self.assertIs(check(), True)
                self.assertIs(check(), True)
                run.assert_called_once()
                write.assert_called_once()
                save(root / "cursor.json", {"cursor": "old"})
                save(root / "activation.json", {"boot": "first"})
                self.assertTrue(m.deactivate(runtime=root, persistent=root))
                self.assertFalse((root / "cursor.json").exists())
                self.assertFalse((root / "activation.json").exists())
                self.assertTrue(cache.exists())
                self.assertIs(check(), True)
                run.assert_called_once()
                boot.write_text("second")
                run.return_value = subprocess.CompletedProcess([], 1, "none\n", "")
                self.assertIs(check(), False)
                self.assertIs(check(), False)
                self.assertEqual(run.call_count, 2)
                self.assertEqual(write.call_count, 2)
                # Broken cache and failed probe must not disable coverage.
                save(cache, {"boot": "second", "vm": "true"})
                run.side_effect = OSError("probe unavailable")
                self.assertIsNone(check())
                self.assertIsNone(check())
                self.assertEqual(write.call_count, 2)
                run.side_effect = None
                write.side_effect = OSError("cache unavailable")
                self.assertIs(check(), False)

    def test_io_journal_cursor_and_events(self):
        m = c.io_events
        boot = "a" * 32
        def row(cursor, message, ts):
            return {"__CURSOR": cursor, "__REALTIME_TIMESTAMP": str(ts), "_BOOT_ID": boot,
                    "MESSAGE": message}
        old = row("old", "I/O error, dev sda", 1000000)
        first = row("one", "I/O error, dev sdb", 2000000)
        second = row("two", "EXT4-fs (sdb): Remounting filesystem read-only", 2000000)
        state = dict(boot=boot, since=1500000, cursor=None, gap=False)
        events, checkpoint, status, reason = m.scan(state, [old, first, second], boot)
        self.assertEqual((status, reason, checkpoint["cursor"]), ("ok", None, "two"))
        self.assertEqual([x["target"] for x in events], ["sdb", "sdb"])
        self.assertNotEqual(events[0]["event_id"], events[1]["event_id"])
        self.assertEqual(events[0]["started_at"], events[0]["ended_at"])
        self.assertEqual(events[0]["severity"], "warning")
        self.assertEqual(m.scan(state, [old, first, second], boot)[0], events)
        self.assertEqual(m.scan(checkpoint, [second], boot)[0], [])
        self.assertEqual(m.scan(checkpoint, [first], boot)[2:], ("partial", "journal_gap"))
        with patch.object(m, "MAX_EVENTS", 1):
            partial = m.scan(state, [first, second], boot)
            self.assertEqual(partial[1]["cursor"], "one")
            self.assertEqual(partial[2:], ("partial", "event_batch_limit"))
        self.assertIsNone(m.classify("EXT4-fs (sda): mounted filesystem read-only")[0])
        self.assertEqual(m.collect(access=lambda: False)["io_event_status"], "unknown")
        ro = lambda _: ("8:16", {"10": "ro"})
        faults, active, status = m.read_only_faults(events, {}, lookup=ro, now="now")
        self.assertEqual((faults[0]["status"], faults[0]["severity"]), ("active", "error"))
        unknown, kept, _ = m.read_only_faults([], active, lookup=lambda _: None, now="later")
        self.assertEqual(unknown[0]["status"], "unknown")
        self.assertEqual(kept, active)
        resolved, remaining, _ = m.read_only_faults([], active, lookup=lambda _: ("8:16", {"10": "rw"}), now="later")
        self.assertEqual(resolved[0]["ended_observed_at"], "later")
        self.assertIsNone(resolved[0]["ended_at"])
        self.assertEqual(remaining, {})

    def test_hardware_not_configured(self):
        self.assertEqual(c.smart("system", {"smart_devices":"[]"}, {})[2], "not_configured")
        self.assertEqual(c.raid("cgroup-v2-visible-root", {}, {})[2], "not_applicable")


if __name__ == "__main__":
    unittest.main()
