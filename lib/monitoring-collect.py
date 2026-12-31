#!/usr/bin/python3
"""Read-only Linux measurements with bounded monitoring handoff state."""
import grp
import datetime as dt
import hashlib
import math
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from monitoring import category, interval, violations, configured_services, configured_paths, configured_path_users, configured_smart_devices
import config as cfg
import monitoring_inventory as inv
import monitoring_io_events as io_events

PROC = Path("/proc")
CG = Path("/sys/fs/cgroup")
LOCAL = Path("/etc/server-tools/jobs")
DEFAULTS = ROOT / "config/monitoring.conf"
class ConfigurationError(ValueError):
    pass


NETWORK_FS = {"nfs", "nfs4", "cifs", "smb3", "sshfs", "fuse.sshfs", "ceph", "9p"}


def cmd(args, timeout=3):
    return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)


def scope():
    rc = cmd(["/usr/bin/systemd-detect-virt", "--container", "--quiet"], 1).returncode
    if rc == 1:
        return "system"
    if rc == 0 and any(x in ("0::/", "0::/init.scope")
                       for x in (PROC / "1/cgroup").read_text().splitlines()):
        return "cgroup-v2-visible-root"
    return "unknown"


def pairs(text):
    return {k.rstrip(":"): int(v[0]) for k, *v in (line.split() for line in text.splitlines()) if v}


def meminfo(text):
    return {k: v * 1024 for k, v in pairs(text).items()}


def limit(path):
    value = path.read_text().strip()
    return None if value == "max" else int(value)


def optional(fn):
    try:
        return fn()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


def pressure(path):
    return {kind: {k: int(v) if k == "total" else float(v)
                   for k, v in (x.split("=") for x in items)}
            for kind, *items in (line.split() for line in path.read_text().splitlines())}


def pct(used, total):
    return 100 * used / total if used is not None and total is not None and total > 0 else None


def lxcfs_meminfo_mount(text):
    """Only trust a separately mounted, explicitly virtualized meminfo."""
    matches = []
    for line in text.splitlines():
        left, right = line.split(" - ", 1)
        fields, fs = left.split(), right.split()
        if fields[4] == "/proc/meminfo":
            matches.append(fs[0] == "fuse.lxcfs")
    # Ambiguous stacked mounts are not accepted.
    return matches == [True]


def memory_capacity(total, swap_total, virtual_meminfo):
    ram_source = "cgroup" if total is not None else None
    swap_source = "cgroup" if swap_total is not None else None
    if virtual_meminfo is not None:
        if total is None and virtual_meminfo.get("MemTotal", 0) > 0:
            total, ram_source = virtual_meminfo["MemTotal"], "lxcfs"
        if swap_total is None and virtual_meminfo.get("SwapTotal", -1) >= 0:
            swap_total, swap_source = virtual_meminfo["SwapTotal"], "lxcfs"
    return total, swap_total, ram_source, swap_source


def memory(sc, settings, thresholds):
    if sc == "system":
        m = meminfo((PROC / "meminfo").read_text())
        vm = pairs((PROC / "vmstat").read_text())
        total, available = m["MemTotal"], m["MemAvailable"]
        used = total - available
        swap_total, swap_used = m["SwapTotal"], m["SwapTotal"] - m["SwapFree"]
        oom = vm.get("oom_kill")
        extra = {"ram_free_bytes": m.get("MemFree"), "ram_cache_bytes": m.get("Cached"),
                 "ram_buffer_bytes": m.get("Buffers"), "swap_in_pages": vm.get("pswpin"),
                 "swap_out_pages": vm.get("pswpout")}
        psi = optional(lambda: pressure(PROC / "pressure/memory"))
        method = "memavailable"
        ram_source = swap_source = "proc-meminfo"
    elif sc == "cgroup-v2-visible-root":
        total = limit(CG / "memory.max")
        current = int((CG / "memory.current").read_text())
        m = pairs((CG / "memory.stat").read_text())
        # file includes swap-backed shared memory (e.g. tmpfs and memfd).
        # Exclude only the regular file cache, not application shared memory.
        file_bytes, shmem = m.get("file"), m.get("shmem")
        inactive_file = m.get("inactive_file")
        file_cache = (file_bytes - shmem if file_bytes is not None and
                      shmem is not None and 0 <= shmem <= file_bytes else None)
        working_set = (max(0, current - inactive_file) if inactive_file is not None
                       and inactive_file >= 0 else None)
        if file_cache is not None:
            used = max(0, current - file_cache)
            method = "cgroup-file-minus-shmem-estimate"
        elif working_set is not None:
            # Missing or inconsistent cache counters: keep the previous
            # estimate, explicitly labelled; never assume shmem is zero.
            used = working_set
            method = "cgroup-inactive-file-estimate"
        else:
            used = None
            method = "cgroup-memory-unknown"
        swap_total = optional(lambda: limit(CG / "memory.swap.max"))
        virtual_meminfo = None
        if (total is None or swap_total is None) and optional(
                lambda: lxcfs_meminfo_mount((PROC / "self/mountinfo").read_text())):
            virtual_meminfo = optional(lambda: meminfo((PROC / "meminfo").read_text()))
        total, swap_total, ram_source, swap_source = memory_capacity(total, swap_total, virtual_meminfo)
        available = max(0, total - used) if total is not None and used is not None else None
        swap_used = optional(lambda: int((CG / "memory.swap.current").read_text()))
        events = optional(lambda: pairs((CG / "memory.events").read_text()))
        oom = events.get("oom_kill") if events is not None else None
        extra = {"ram_current_bytes": current, "ram_cache_bytes": file_bytes,
                 "ram_shmem_bytes": shmem, "ram_file_cache_bytes": file_cache,
                 "ram_working_set_bytes": working_set, "ram_inactive_file_bytes": inactive_file,
                 "ram_active_file_bytes": m.get("active_file"),
                 "ram_swap_cached_bytes": m.get("swapcached"),
                 "swap_in_pages": m.get("pswpin"), "swap_out_pages": m.get("pswpout"),
                 "memory_events": events}
        psi = optional(lambda: pressure(CG / "memory.pressure"))
    else:
        return {}, [], "unknown"
    values = {"ram_used_percent": pct(used, total), "swap_used_percent": pct(swap_used, swap_total)}
    data = dict(ram_total_bytes=total, ram_available_bytes=available, ram_used_bytes=used,
                swap_total_bytes=swap_total, swap_used_bytes=swap_used, oom_kill_count=oom,
                memory_psi=psi, memory_method=method, ram_capacity_source=ram_source,
                swap_capacity_source=swap_source, **extra)
    return data, violations(values, thresholds), "ok" if total is not None and used is not None and oom is not None else "partial"


def parse_net(text):
    result = []
    for line in text.splitlines()[2:]:
        name, raw = line.rsplit(":", 1)
        if name.strip() == "lo":
            continue
        v = list(map(int, raw.split()))
        keys = ("rx_bytes", "rx_packets", "rx_errors", "rx_drops",
                "tx_bytes", "tx_packets", "tx_errors", "tx_drops")
        result.append(dict(name=name.strip(), **dict(zip(keys, v[:4] + v[8:12]))))
    return result


def parse_disks(text, names):
    result = []
    for line in text.splitlines():
        major, minor, name, *raw = line.split()
        if name not in names or len(raw) < 11:
            continue
        v = list(map(int, raw))
        result.append(dict(name=name, major=int(major), minor=int(minor),
                           read_ops=v[0], read_bytes=v[2]*512, read_ms=v[3],
                           write_ops=v[4], write_bytes=v[6]*512, write_ms=v[7],
                           in_flight=v[8], io_ms=v[9], weighted_io_ms=v[10]))
    return result


RBD_FIELDS = {
    "cluster_fsid": "cluster_fsid",
    "pool": "pool",
    "pool_id": "pool_id",
    "namespace": "pool_ns",
    "image": "name",
    "image_id": "image_id",
    "snapshot": "current_snap",
    "snapshot_id": "snap_id",
}


def sysfs_text(path, allow_empty=False):
    value = optional(lambda: path.read_text().rstrip("\n"))
    if value is None or value == "(unknown)" or (value and not value.isprintable()):
        return None
    return value if value or allow_empty else None


def sysfs_uint(path):
    # Keep kernel identifiers lossless through JSON/JavaScript consumers.
    value = sysfs_text(path)
    return value if value is not None and re.fullmatch(r"[0-9]+", value) else None


def disk_token(path):
    dev = sysfs_text(path / "dev")
    if dev is None or not re.fullmatch(r"[0-9]+:[0-9]+", dev):
        return None
    return dev, sysfs_uint(path / "diskseq")


def empty_rbd():
    return dict.fromkeys((*RBD_FIELDS, "diskseq", "vmid_hint")) | {
        "source": "node", "status": "unknown"}


def read_rbd(path):
    token = disk_token(path)
    metadata = empty_rbd()
    if token is not None:
        for key, filename in RBD_FIELDS.items():
            attribute = path / "device" / filename
            metadata[key] = (sysfs_uint(attribute) if key in ("pool_id", "snapshot_id")
                             else sysfs_text(attribute, allow_empty=key == "namespace"))
        metadata["diskseq"] = token[1]
        # A conventional Proxmox image name is a hint, not proof of guest ownership.
        match = re.fullmatch(r"vm-([1-9][0-9]{0,8})-disk-[0-9]+", metadata["image"] or "")
        if match:
            metadata["vmid_hint"] = int(match.group(1))
    return token, metadata


def system_io_layer(name, profile, metadata):
    if metadata is not None and profile in ("proxmox", "unknown"):
        # A local RBD mapping is only a candidate guest device. The metadata
        # does not establish guest ownership; keep snapshots separate.
        if (metadata["status"] in ("ok", "partial") and
                metadata["snapshot"] not in (None, "-")):
            return "snapshot_io"
        return "proxmox_guest_io"
    if re.fullmatch(r"(?:dm-|md)[0-9]+", name):
        return "logical_io"
    return "device_io"


def device_number(value):
    if value is None or not re.fullmatch(r"[0-9]+:[0-9]+", value):
        return None
    major, minor = map(int, value.split(":"))
    return f"{major}:{minor}"


def stat_device(number):
    return f"{os.major(number)}:{os.minor(number)}"


def swap_backings(proc):
    """Only call at system scope; never infer host swap from inside a container."""
    text = optional(lambda: (proc / "swaps").read_text())
    if text is None:
        return None, False
    lines = text.splitlines()
    if not lines or lines[0].split()[:2] != ["Filename", "Type"]:
        return None, False
    found, complete = {}, True
    for line in lines[1:]:
        fields = line.split()
        if len(fields) != 5:
            complete = False
            continue
        path, kind = unescape_mount(fields[0]), fields[1]
        entry = optional(lambda: Path(path).stat()) if path.startswith("/") else None
        if entry is None:
            complete = False
            continue
        if kind == "partition" and stat.S_ISBLK(entry.st_mode):
            dev, role = stat_device(entry.st_rdev), "device"
        elif kind == "file" and stat.S_ISREG(entry.st_mode):
            dev, role = stat_device(entry.st_dev), "file_backing"
        else:
            complete = False
            continue
        found.setdefault(dev, set()).add(role)
    return found, complete


def mount_roles(proc):
    """Match only the mount's actual kernel device number, not its source name."""
    text = optional(lambda: (proc / "self/mountinfo").read_text())
    if text is None:
        return None
    result, roots = {}, set()
    for line in text.splitlines():
        fields = line.split(" - ", 1)[0].split()
        if len(fields) < 6 or device_number(fields[2]) is None:
            return None
        dev = device_number(fields[2])
        if fields[4] == "/":
            roots.add(dev)
        result[dev] = "mounted"
    if len(roots) != 1:
        return None
    result[roots.pop()] = "root"
    return result


def mount_role(roles, dev):
    return roles.get(dev, "none") if roles is not None else None


def block_path_identity(path):
    resolved = path.resolve(strict=True)
    st = resolved.stat()
    dev = device_number(sysfs_text(resolved / "dev"))
    if dev is None:
        raise ValueError("Block device number unavailable")
    return resolved, st.st_dev, st.st_ino, dev, sysfs_uint(resolved / "diskseq")


def backing_devices(path, partition):
    """Immediate dependencies only; never guess relationships from names."""
    if partition:
        dev = device_number(sysfs_text(path.parent / "dev"))
        return [dev] if dev is not None else None
    try:
        children = list((path / "slaves").iterdir())
    except OSError:
        return None
    values = [device_number(sysfs_text(child / "dev")) for child in children]
    return sorted(set(values)) if all(v is not None for v in values) else None


def block_metadata(path, expected, swaps=None, complete=False):
    """Best-effort identity/topology, independent of successful counter capture."""
    empty = dict(kernel_name=None, dm_name=None, device_kind=None,
                 backing_devices=None, swap_role=None)
    before = optional(lambda: block_path_identity(path))
    if before is None or before[3] != expected:
        return empty
    resolved = before[0]
    partition = sysfs_uint(resolved / "partition") is not None
    backing = backing_devices(resolved, partition)
    dm_name = sysfs_text(resolved / "dm/name")
    after = optional(lambda: block_path_identity(path))
    if before != after:
        return empty
    role = None
    if swaps is not None:
        roles = swaps.get(expected, set())
        if roles == {"device"}:
            role = "device"
        elif roles == {"file_backing"}:
            role = "file_backing"
        elif roles:
            role = "mixed"
        elif complete:
            role = "none"
    return dict(kernel_name=resolved.name, dm_name=dm_name,
                device_kind="partition" if partition else
                            ("stacked" if backing else "disk" if backing == [] else None),
                backing_devices=backing, swap_role=role)


def native_block_paths(sys_block, swaps):
    """Preserve existing whole-device selection; add partition counters separately."""
    paths, extra = {}, set()
    for path in sys_block.iterdir():
        name = path.name
        if name.startswith(("loop", "ram", "zram")):
            # RAM-backed swap is not normal disk I/O, but its own counters are useful.
            if not swaps or "device" not in swaps.get(sysfs_text(path / "dev"), set()):
                continue
            extra.add(name)
        paths[name] = path
        # The kernel exposes partitions as children of the whole-device directory.
        children = optional(lambda: list(path.iterdir())) or []
        for child in children:
            if sysfs_uint(child / "partition") is not None:
                paths[child.name] = child
                extra.add(child.name)
    return paths, extra


def native_generation(path, partition=False):
    if not partition:
        token = disk_token(path)
        if token is None:
            return None
        return token[0], "diskseq:" + token[1] if token[1] is not None else None
    # A parent disk sequence alone cannot identify a deleted/recreated partition.
    identity = optional(lambda: block_path_identity(path))
    if identity is None:
        return None
    parent_seq = sysfs_uint(identity[0].parent / "diskseq")
    generation = (f"partition:{parent_seq}:{identity[1]}:{identity[2]}"
                  if parent_seq is not None else None)
    return identity[3], generation


def collect_block_io(proc, sys_block, profile="unknown"):
    swaps, complete = swap_backings(proc)
    mount_info = mount_roles(proc)
    paths, extra = native_block_paths(sys_block, swaps)
    # Bracket counter capture with generation checks; metadata is optional.
    rbd = {name: read_rbd(path) for name, path in paths.items()
           if re.fullmatch(r"rbd[0-9]+", name)}
    partitions = {name for name in extra if sysfs_uint(paths[name] / "partition") is not None}
    tokens = {name: native_generation(path, name in partitions)
              for name, path in paths.items()}
    metadata = {name: block_metadata(path, tokens[name][0], swaps, complete)
                for name, path in paths.items() if tokens[name] is not None}
    disks = parse_disks((proc / "diskstats").read_text(), paths)
    for row in disks:
        name = row["name"]
        path = paths[name]
        expected = f'{row["major"]}:{row["minor"]}'
        token = tokens[name]
        current = native_generation(path, name in partitions)
        matched = token is not None and token == current and token[0] == expected
        row["counter_generation"] = token[1] if matched else None
        row["storage"] = metadata.get(name) if matched else None
        if row["storage"] is not None:
            row["storage"]["mount_role"] = mount_role(mount_info, expected)
        rbd_metadata = None
        if name in rbd:
            rbd_token, rbd_metadata = rbd[name]
            # RBD mapping attributes must describe the same generation as counters.
            if not matched or rbd_token is None or (
                    rbd_token[0], "diskseq:" + rbd_token[1] if rbd_token[1] is not None else None) != token:
                rbd_metadata = empty_rbd()
            elif not any(rbd_metadata[key] is not None for key in RBD_FIELDS):
                pass
            elif token[1] is None:
                rbd_metadata["status"] = "unverified"
            elif all(rbd_metadata[key] is not None for key in RBD_FIELDS):
                rbd_metadata["status"] = "ok"
            else:
                rbd_metadata["status"] = "partial"
            row["rbd"] = rbd_metadata
        row["io_layer"] = "logical_io" if name in extra else system_io_layer(name, profile, rbd_metadata)

    return disks


CG_IO_FIELDS = {"rbytes": "read_bytes", "wbytes": "write_bytes",
                "rios": "read_ops", "wios": "write_ops"}


def parse_cgroup_io(text):
    """Normalize cgroup-v2 io.stat without inventing unsupported counters."""
    result, seen = [], set()
    for line in text.splitlines():
        if not line.strip():
            continue
        dev, *items = line.split()
        if not re.fullmatch(r"[0-9]+:[0-9]+", dev):
            raise ValueError("Invalid cgroup block device")
        major, minor = map(int, dev.split(":"))
        if (major, minor) in seen:
            raise ValueError("Duplicate cgroup block device")
        seen.add((major, minor))
        counters = {}
        for item in items:
            key, value = item.split("=", 1)
            if key not in CG_IO_FIELDS:
                continue
            if (key in counters or not re.fullmatch(r"[0-9]{1,20}", value)
                    or int(value) > 2**64 - 1):
                raise ValueError("Invalid cgroup I/O counter")
            counters[key] = int(value)
        if counters.keys() != CG_IO_FIELDS.keys():
            raise ValueError("Incomplete cgroup I/O counters")
        result.append(dict(name=f"{major}:{minor}", major=major, minor=minor,
                           **{field: counters[key] for key, field in CG_IO_FIELDS.items()},
                           read_ms=None, write_ms=None, in_flight=None, io_ms=None,
                           weighted_io_ms=None, io_layer="device_io"))
    return result


def collect_cgroup_io(cgroup, sys_dev_block=Path("/sys/dev/block"), proc=PROC):
    # The visible cgroup root identifies the container's aggregate accounting,
    # not the host block device. Check that the root survives the measurement.
    before = cgroup.stat()
    rows = parse_cgroup_io((cgroup / "io.stat").read_text())
    mount_info = mount_roles(proc)
    for row in rows:
        row["storage"] = block_metadata(sys_dev_block / row["name"], row["name"])
        row["storage"]["mount_role"] = mount_role(mount_info, row["name"])
    after = cgroup.stat()
    if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
        raise ValueError("Cgroup changed during I/O collection")
    for row in rows:
        row["counter_generation"] = f"cgroup:{before.st_dev}:{before.st_ino}"
    return rows


def io(sc, settings, thresholds):
    if sc == "unknown":
        return {}, [], "unknown"
    net = parse_net((PROC / "net/dev").read_text())
    for item in net:
        p = Path("/sys/class/net") / item["name"]
        for key, filename, convert in (("mac", "address", str), ("link_state", "operstate", str),
                                       ("mtu", "mtu", int), ("speed_mbit_s", "speed", int)):
            item[key] = optional(lambda: convert((p / filename).read_text().strip()))
        if item["speed_mbit_s"] is not None and item["speed_mbit_s"] < 0:
            item["speed_mbit_s"] = None
    ip_result = optional(lambda: cmd(["/usr/sbin/ip", "-j", "address", "show"]))
    if ip_result is not None and ip_result.returncode == 0:
        addresses = {x["ifname"]: [a["local"] for a in x.get("addr_info", []) if "local" in a]
                     for x in json.loads(ip_result.stdout)}
        for item in net:
            item["addresses"] = addresses.get(item["name"])
    disks = None
    profile = os.environ.get("SERVER_TOOLS_MONITORING_PROFILE", "unknown")
    if sc == "system" and profile in ("enabled", "proxmox", "unknown"):
        disks = collect_block_io(PROC, Path("/sys/block"), profile)
    elif sc == "cgroup-v2-visible-root" and profile in ("lxc", "unknown"):
        # Unavailable/malformed controller data must not erase network or PSI,
        # and must never trigger a fallback to host-wide diskstats.
        disks = optional(lambda: collect_cgroup_io(CG))
    psi = optional(lambda: pressure((CG / "io.pressure") if sc != "system" else PROC / "pressure/io"))
    data = {"interfaces": net, "block_io": disks, "io_psi": psi}
    mode = settings.get("io_kernel_events", "auto")
    if mode not in ("auto", "enabled", "disabled"):
        raise ConfigurationError("Invalid io_kernel_events")
    problems = []
    if os.environ.get("SERVER_TOOLS_COLLECT_IO_EVENTS") == "1":
        if sc != "system" or profile == "lxc":
            data.update(io_event_status="not_applicable", io_event_reason="container_scope", io_events=None)
        else:
            reason = None
            if mode == "disabled":
                reason = "disabled_by_config"
            elif mode == "auto" and profile != "proxmox" and io_events.virtual_machine() is True:
                reason = "virtual_machine"
            if reason is None:
                # Unknown virtualization is not evidence that monitoring is unnecessary.
                data.update(io_events.collect())
            elif io_events.deactivate():
                data.update(io_event_status="not_applicable", io_event_reason=reason, io_events=None)
            else:
                data.update(io_event_status="unknown", io_event_reason="checkpoint_deactivation_failed",
                            io_events=None)
            if data["io_event_status"] == "unknown":
                problems.append({"metric": "io_event_coverage", "target": "kernel_journal",
                                 "severity": "warning", "value": data["io_event_reason"]})
    # Keep performance collection valid even when kernel event coverage is unknown.
    return data, problems, "ok"


def unescape_mount(value):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), value)


def mounts(text, types):
    for line in text.splitlines():
        left, right = line.split(" - ", 1)
        a, b = left.split(), right.split()
        if b[0] in types:
            dev = device_number(a[2])
            major, minor = map(int, dev.split(":")) if dev is not None else (None, None)
            yield unescape_mount(a[4]), b[0], unescape_mount(b[1]), "ro" in a[5].split(","), major, minor


def filesystem(sc, settings, thresholds):
    types = json.loads(settings["filesystem_types"])
    if not isinstance(types, list) or not all(isinstance(t, str) and re.fullmatch(r"[a-zA-Z0-9._-]+", t) for t in types):
        raise ConfigurationError("Invalid filesystem_types")
    rows, problems, partial = [], [], False
    for target, fstype, source, readonly, major, minor in mounts((PROC / "self/mountinfo").read_text(), set(types)):
        # No source paths for network filesystems (may contain credentials).
        row = dict(mountpoint=target, fstype=fstype, source=source if fstype not in NETWORK_FS else None,
                   read_only=readonly, major=major, minor=minor, status="unknown")
        try:
            # Separate bounded process: a remote or broken mount must not stall other jobs.
            result = cmd(["/usr/bin/stat", "-f", "-c", "%S %b %f %a %c %d", "--", target], 2)
            if result.returncode:
                raise ValueError("stat failed")
            size, blocks, free, avail, nodes, nfree = map(int, result.stdout.split())
            used, available = (blocks-free)*size, avail*size
            row.update(total_bytes=blocks*size, used_bytes=used, available_bytes=available,
                       inodes_total=nodes, inodes_used=nodes-nfree, inodes_available=nfree,
                       status="ok")
            vals = {"filesystem_used_percent": pct(used, used+available),
                    "inode_used_percent": pct(nodes-nfree, nodes)}
            problems.extend(dict(p, target=target) for p in violations(vals, thresholds))
        except (OSError, ValueError, subprocess.SubprocessError):
            partial = True
        rows.append(row)
    return {"filesystems": rows}, problems, "partial" if partial else ("ok" if rows else "not_applicable")



# Use a separate process to bound metadata lookups at unavailable network paths.
# stat follows symlinks; no data is opened, read or modified.
PATH_PROBE = ROOT / "lib/monitoring-path-probe.py"


def path_status(path, user=None):
    args = [str(PATH_PROBE), path]
    if user is not None:
        # Exact command/arguments must be authorised locally by sudoers.
        # Never retry with the ordinary job identity after delegated failure.
        args = ["/usr/bin/sudo", "-n", "-u", user, "--",
                str(PATH_PROBE), "--unprivileged", path]
    try:
        result = cmd(args, 2)
    except subprocess.TimeoutExpired:
        return "timeout"
    except (OSError, ValueError, subprocess.SubprocessError):
        return "inaccessible" if user is not None else "unknown"
    return {0: "ok", 10: "missing", 11: "inaccessible"}.get(
        result.returncode, "inaccessible" if user is not None else "unknown")

def paths(sc, settings, thresholds):
    try:
        expected = configured_paths(settings["paths"])
        users = configured_path_users(settings.get("path_users", "{}"), expected)
    except (ValueError, KeyError) as exc:
        raise ConfigurationError("Invalid paths") from exc
    if not expected:
        return {"paths": []}, [], "ok"
    rows, problems, partial = [], [], False
    for target, severity in expected.items():
        status = path_status(target, users.get(target))
        exists = True if status == "ok" else False if status == "missing" else None
        rows.append(dict(path=target, configured_severity=severity, status=status, exists=exists))
        if status != "ok":
            partial |= status != "missing"
            if status != "unknown":
                problems.append(dict(metric="path_exists", target=target, severity=severity, value=status))
    return {"paths": rows}, problems, "partial" if partial else "ok"


def service_severity(expected, active, sub, load):
    if load != "loaded" or active == "failed":
        return "error"
    if active in ("activating", "deactivating", "reloading", "refreshing"):
        return "unknown"
    if expected == "active":
        return None if active == "active" and sub in ("running", "exited") else ("error" if active == "inactive" else "unknown")
    if active == "inactive":
        return None
    return "warning" if active == "active" else "unknown"


def services(sc, settings, thresholds):
    try:
        units = configured_services(settings["services"])
    except (ValueError, KeyError) as exc:
        raise ConfigurationError("Invalid services") from exc
    if not units:
        return {"services": []}, [], "not_configured"
    props = "Id,LoadState,ActiveState,SubState,UnitFileState,MainPID,NRestarts,Result,ActiveEnterTimestampMonotonic"
    result = cmd(["/usr/bin/systemctl", "show", "--property="+props, "--", *units], 5)
    records = {}
    for block in result.stdout.strip().split("\n\n"):
        values = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if "Id" in values:
            records[values["Id"]] = values
    rows, problems, partial = [], [], False
    for unit, expected in units.items():
        v = records.get(unit)
        if not v:
            rows.append(dict(name=unit, expected=expected, status="unknown"))
            partial = True
            continue
        severity = service_severity(expected, v.get("ActiveState"), v.get("SubState"), v.get("LoadState"))
        row = dict(name=unit, expected=expected, active=v.get("ActiveState"), sub=v.get("SubState"),
                   load=v.get("LoadState"), unit_file_state=v.get("UnitFileState"), result=v.get("Result"),
                   pid=optional(lambda: int(v["MainPID"])), restarts=optional(lambda: int(v["NRestarts"])),
                   active_enter_monotonic_usec=optional(lambda: int(v["ActiveEnterTimestampMonotonic"])),
                   status="unknown" if severity == "unknown" else "ok")
        rows.append(row)
        if severity == "unknown":
            partial = True
        elif severity:
            problems.append(dict(metric="service_state", target=unit, severity=severity, value=row["active"]))
    return {"services": rows}, problems, "partial" if partial else "ok"


def failed_unit_names(text):
    return sorted({line.split()[0] for line in text.splitlines() if line.strip()})


def reboot_evidence(marker=Path("/run/reboot-required"), packages=Path("/run/reboot-required.pkgs")):
    try:
        info = marker.lstat()
        if not stat.S_ISREG(info.st_mode):
            return {"marker_mtime": None, "packages": None}
        when = dt.datetime.fromtimestamp(info.st_mtime, dt.timezone.utc).isoformat(timespec="seconds")
    except (OSError, ValueError, OverflowError):
        return {"marker_mtime": None, "packages": None}
    names = None
    try:
        fd = os.open(packages, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            if stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raw = f.read(16385)
                if len(raw) <= 16384:
                    lines = [line.strip() for line in raw.splitlines() if line.strip()]
                    if len(lines) <= 128 and all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9][a-z0-9-]*)?", name) for name in lines):
                        names = sorted(set(lines))
    except (OSError, UnicodeError):
        pass
    return {"marker_mtime": when, "packages": names}


def system(sc, settings, thresholds):
    value = os.environ.get("SERVER_TOOLS_FAILED_UNITS", "true").lower()
    if value not in ("true", "false", "1", "0", "yes", "no", "on", "off", "enabled", "disabled"):
        raise ConfigurationError("Invalid failed units setting")
    collect_failed = value in ("true", "1", "yes", "on", "enabled")
    state, names = None, None
    if collect_failed:
        state = optional(lambda: cmd(["/usr/bin/systemctl", "is-system-running"], 2).stdout.strip())
        failed = optional(lambda: cmd(["/usr/bin/systemctl", "list-units", "--state=failed", "--no-legend", "--plain", "--no-pager", "--full"], 3))
        names = failed_unit_names(failed.stdout) if failed is not None and failed.returncode == 0 else None
    count = len(names) if names is not None else None
    ntp = None
    if sc == "system":
        res = optional(lambda: cmd(["/usr/bin/timedatectl", "show", "-p", "NTPSynchronized", "--value"], 2))
        if res is not None and res.returncode == 0 and res.stdout.strip() in ("yes", "no"):
            ntp = res.stdout.strip() == "yes"
    data = dict(systemd_state=state or None, failed_units=count, failed_unit_names=names, time_synchronized=ntp,
                reboot_required=Path("/run/reboot-required").exists(),
                uptime_s=optional(lambda: int(float((PROC / "uptime").read_text().split()[0]))))
    problems = []
    if names:
        problems.extend(dict(metric="failed_units", target=name, severity="error", value="failed")
                        for name in names)
    elif state == "degraded":
        problems.append(dict(metric="failed_units", severity="error", value=count))
    data["reboot_evidence"] = reboot_evidence() if data["reboot_required"] else None
    if data["reboot_required"]:
        problems.append(dict(metric="reboot_required", severity="warning", value=True,
                             evidence=data["reboot_evidence"]))
    complete = (state in ("running", "degraded") and count is not None) if collect_failed else data["uptime_s"] is not None
    return data, problems, "ok" if complete else "partial"


def raid(sc, settings, thresholds):
    if sc != "system":
        return {"arrays": None}, [], "not_applicable"
    rows, problems, partial = [], [], False
    for p in sorted(Path("/sys/block").glob("md*/md")):
        row = dict(name=p.parent.name)
        for key in ("level", "array_state", "sync_action"):
            row[key] = optional(lambda: (p / key).read_text().strip())
        for key in ("degraded", "raid_disks"):
            row[key] = optional(lambda: int((p / key).read_text()))
        if row["degraded"] is None or row["array_state"] is None:
            partial = True
        elif row["degraded"] > 0 or row["array_state"] in ("inactive", "clear", "suspended"):
            problems.append(dict(metric="raid_state", severity="error", target=row["name"], value=row["array_state"]))
        rows.append(row)
    return {"arrays": rows}, problems, "partial" if partial else ("ok" if rows else "not_applicable")


def smart_number(value, *, counter=False):
    # JSON booleans are not measurements. Negative temperatures are valid.
    return value if type(value) is int and (not counter or value >= 0) else None


def smart_dict(value):
    return value if isinstance(value, dict) else {}


def smart_first(*values, counter=False):
    return next((v for value in values if (v := smart_number(value, counter=counter)) is not None), None)


def smart_text(value):
    """Bound explicit identification strings; do not transmit raw logs."""
    if isinstance(value, str):
        value = value.strip()
        if 0 < len(value) <= 256 and not any(ord(c) < 32 or ord(c) == 127 for c in value):
            return value
    return None


def smart_hardware(data):
    protocol = smart_text(smart_dict(data.get("device")).get("protocol"))
    rotation = smart_number(data.get("rotation_rate"), counter=True)
    sata = smart_text(smart_dict(data.get("sata_version")).get("string"))
    if protocol == "NVMe":
        drive_type = "nvme"
    elif rotation is not None and rotation > 0:
        drive_type = "hdd"
    elif rotation == 0:
        drive_type = "sata_ssd" if sata and sata.startswith("SATA") else "ssd"
    else:
        drive_type = None
    manufacturer = smart_text(data.get("manufacturer"))
    vendor = smart_text(data.get("vendor"))
    # Generic SCSI bridge/protocol labels are not a manufacturer's identity.
    if manufacturer is None and vendor and vendor.upper() not in ("ATA", "SATA", "SCSI", "NVME", "USB"):
        manufacturer = vendor
    return dict(model=smart_text(data.get("model_name")) or smart_text(data.get("product")),
                manufacturer=manufacturer, drive_type=drive_type, protocol=protocol,
                capacity_bytes=smart_number(smart_dict(data.get("user_capacity")).get("bytes"), counter=True) or None,
                nvme_total_capacity_bytes=smart_number(data.get("nvme_total_capacity"), counter=True) or None,
                firmware_version=smart_text(data.get("firmware_version")) or smart_text(data.get("revision")))


def smart_temperature_threshold(data, name):
    """Older smartctl versions expose NVMe Identify limits only in text."""
    limits = smart_dict(data.get("nvme_composite_temperature_threshold"))
    temp = smart_dict(data.get("temperature"))
    value = smart_first(limits.get(name), temp.get(
        "op_limit_max" if name == "warning" else "critical_limit_max"))
    if value is not None:
        return value
    lines = smart_dict(data.get("smartctl")).get("output")
    if not isinstance(lines, list):
        return None
    pattern = re.compile(r"^" + name + r"\s+Comp\. Temp\. Threshold:\s*(-?\d+)\s+Celsius\s*$", re.I)
    for line in lines:
        match = pattern.fullmatch(line.strip()) if isinstance(line, str) else None
        if match:
            return int(match.group(1))
    return None


def smart_observation(data, row, returncode):
    """Project only typed SMART measurements, never the raw command output."""
    if not isinstance(data, dict) or returncode < 0:
        return [], True
    health = smart_dict(data.get("smart_status")).get("passed")
    nvme = smart_dict(data.get("nvme_smart_health_information_log"))
    temp = smart_dict(data.get("temperature"))
    attrs = smart_dict(data.get("ata_smart_attributes")).get("table")
    attrs = {a["id"]: a for a in attrs if isinstance(a, dict) and type(a.get("id")) is int} if isinstance(attrs, list) else {}
    def attribute(code):
        return smart_number(smart_dict(attrs.get(code, {}).get("raw")).get("value"), counter=True)
    warning = smart_number(nvme.get("critical_warning"), counter=True)
    # Preserve a device-reported active failure even when ancillary data is missing.
    problems = []
    if health is False or returncode & 8 or warning:
        problems.append(dict(metric="smart_health", target=row["device"], severity="critical", value=False))
    elif returncode & 16:
        problems.append(dict(metric="smart_health", target=row["device"], severity="warning", value=False))
    if type(health) is not bool:
        row["status"] = "skipped_or_unknown"
        return problems, True

    row.update(smart_hardware(data))
    sensors = nvme.get("temperature_sensors")
    # Keep positional NVMe sensor numbers, including absent intermediate sensors.
    sensors = [smart_number(v) for v in sensors[:8]] if isinstance(sensors, list) else None
    # ATA SMART raw values can be packed; only known temperature attributes
    # with a plainly rendered Celsius value are interpreted, not arbitrary IDs.
    ata_sensors = {}
    for code, attr in attrs.items():
        name = attr.get("name")
        raw = smart_dict(attr.get("raw")).get("string")
        if isinstance(name, str) and name in ("Temperature_Celsius", "Airflow_Temperature_Cel",
                                              "Temperature_Internal") and isinstance(raw, str):
            match = re.fullmatch(r"(-?\d+)(?:\s+\(.*\))?", raw.strip())
            if match:
                ata_sensors[str(code)] = int(match.group(1))
    row.update(status="partial" if returncode & 7 else "ok", passed=health,
               temperature_c=smart_first(temp.get("current"), nvme.get("temperature")),
               temperature_sensors_c=sensors,
               ata_temperature_sensors_c=ata_sensors or None,
               temperature_warning_threshold_c=smart_temperature_threshold(data, "warning"),
               temperature_critical_threshold_c=smart_temperature_threshold(data, "critical"),
               temperature_operating_min_c=smart_number(temp.get("op_limit_min")),
               temperature_drive_trip_c=smart_first(temp.get("drive_trip"),
                   smart_dict(data.get("scsi_temperature")).get("drive_trip")),
               temperature_lifetime_max_c=smart_number(temp.get("lifetime_max")),
               temperature_lifetime_min_c=smart_number(temp.get("lifetime_min")),
               temperature_lifetime_over_limit_minutes=smart_number(temp.get("lifetime_over_limit_minutes"), counter=True),
               temperature_lifetime_under_limit_minutes=smart_number(temp.get("lifetime_under_limit_minutes"), counter=True),
               percentage_used=smart_first(nvme.get("percentage_used"),
                   smart_dict(data.get("endurance_used")).get("current_percent"), counter=True),
               power_on_hours=smart_first(smart_dict(data.get("power_on_time")).get("hours"),
                                         nvme.get("power_on_hours"), counter=True),
               reallocated=attribute(5), pending=attribute(197), uncorrectable=attribute(198),
               interface_crc_errors=attribute(199),
               scsi_grown_defects=smart_number(data.get("scsi_grown_defect_list"), counter=True),
               nvme_critical_warning=warning,
               media_errors=smart_number(nvme.get("media_errors"), counter=True),
               error_log_entries=smart_number(nvme.get("num_err_log_entries"), counter=True),
               unsafe_shutdowns=smart_number(nvme.get("unsafe_shutdowns"), counter=True),
               warning_temperature_minutes=smart_number(nvme.get("warning_temp_time"), counter=True),
               critical_temperature_minutes=smart_number(nvme.get("critical_comp_time"), counter=True),
               available_spare_percent=smart_first(nvme.get("available_spare"),
                   smart_dict(data.get("spare_available")).get("current_percent"), counter=True),
               available_spare_threshold_percent=smart_first(nvme.get("available_spare_threshold"),
                   smart_dict(data.get("spare_available")).get("threshold_percent"), counter=True))
    if not problems and ((row["pending"] or 0) > 0 or (row["uncorrectable"] or 0) > 0):
        problems.append(dict(metric="smart_sectors", target=row["device"], severity="warning", value=True))
    return problems, row["status"] != "ok"


SMART_DEFAULTS = {
    "hdd": {"warning": 45, "error": 55, "critical": 60},
    "sata_ssd": {"warning": 50, "error": 60, "critical": 70},
    "nvme": {"warning": 60, "error": 70, "critical": 80},
}
SMART_STATIC = ("model", "manufacturer", "drive_type", "protocol", "capacity_bytes",
                "nvme_total_capacity_bytes", "firmware_version",
                "temperature_warning_threshold_c", "temperature_critical_threshold_c",
                "temperature_operating_min_c", "temperature_drive_trip_c",
                "available_spare_threshold_percent", "disk_identity", "identity_quality",
                "effective_temperature_thresholds_c", "temperature_threshold_source")


def unique_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate key")
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=pairs)


def validate_temperature_limits(value):
    levels = ("warning", "error", "critical")
    if not isinstance(value, dict) or set(value) != set(levels):
        raise ValueError("Incomplete temperature thresholds")
    enabled = [value[level] for level in levels if value[level] is not None]
    if (any(type(v) not in (int, float) or not math.isfinite(v) or not -20 <= v <= 150 for v in enabled)
            or any(a >= b for a, b in zip(enabled, enabled[1:]))):
        raise ValueError("Invalid temperature thresholds")
    return value


def temperature_config(settings, devices):
    overrides = unique_json(settings.get("smart_temperature_overrides", "{}"))
    defaults = unique_json(settings.get("smart_temperature_defaults", json.dumps(SMART_DEFAULTS)))
    if not isinstance(overrides, dict) or not set(overrides) <= set(devices):
        raise ValueError("SMART override must name a configured drive")
    if not isinstance(defaults, dict) or set(defaults) != set(SMART_DEFAULTS):
        raise ValueError("Invalid SMART defaults")
    return ({key: validate_temperature_limits(value) for key, value in overrides.items()},
            {key: validate_temperature_limits(value) for key, value in defaults.items()})


def effective_temperature(row, overrides, defaults):
    if row["device"] in overrides:
        return overrides[row["device"]], "local_override"
    # Identify thresholds, never observed lifetime maxima or unrelated sensors.
    def usable(value):
        return type(value) in (int, float) and math.isfinite(value) and 20 <= value <= 150
    lower, upper = row.get("temperature_warning_threshold_c"), row.get("temperature_critical_threshold_c")
    values = [value for value in (lower, upper) if usable(value)]
    if len(values) == 2 and lower < upper:
        return {"warning": lower - 10, "error": lower, "critical": upper}, "manufacturer_two_limits"
    if not values and usable(row.get("temperature_drive_trip_c")):
        values = [row["temperature_drive_trip_c"]]
    if len(values) == 1:
        critical = values[0]
        return {"warning": critical - 20, "error": critical - 10, "critical": critical}, "manufacturer_one_limit"
    fallback = defaults.get(row.get("drive_type"))
    return fallback, ("fallback_invalid_manufacturer" if len(values) == 2 else "drive_type_fallback") if fallback is not None else "unknown"


def stable_disk_identity(data, row, by_id=Path("/dev/disk/by-id"), by_path=Path("/dev/disk/by-path")):
    def valid_identifier(value):
        text = smart_text(value)
        if not text or text.lower().replace(" ", "") in ("unknown", "none", "n/a", "na", "notavailable", "default", "123456789", "0123456789"):
            return None
        stripped = re.sub(r"[^a-zA-Z0-9]", "", text)
        return text if stripped and len(set(stripped.lower())) > 1 else None
    hardware = None
    for key in ("nvme_nguid", "nguid", "nvme_eui64", "eui64", "wwn"):
        raw = data.get(key)
        if isinstance(raw, dict) and key == "wwn":
            numbers = [raw.get(k) for k in ("naa", "oui", "id")]
            if all(type(n) is int and n >= 0 for n in numbers) and numbers[1] and numbers[2]:
                hardware = "wwn:" + ":".join(format(n, "x") for n in numbers)
                break
        if isinstance(raw, str):
            cleaned = re.sub(r"[ :.-]", "", raw.lower()).removeprefix("0x")
            if re.fullmatch(r"[0-9a-f]{16}|[0-9a-f]{32}", cleaned) and len(set(cleaned)) > 1:
                hardware = ("eui64:" if len(cleaned) == 16 else "nguid:") + cleaned
                break
    serial = valid_identifier(data.get("serial_number"))
    model = valid_identifier(row.get("model"))
    device = row["device"]
    resolved = os.path.realpath(device)
    def matching_alias(directory):
        if device.startswith(str(directory) + "/"):
            return device
        try:
            for index, candidate in enumerate(sorted(directory.iterdir())):
                if index >= 1024:
                    break
                if candidate.is_symlink() and os.path.realpath(candidate) == resolved:
                    return str(candidate)
        except OSError:
            pass
        return None
    if hardware:
        key, quality = hardware, "hardware"
    elif model and serial:
        key, quality = json.dumps([row.get("manufacturer"), model, serial]), "hardware"
    elif (alias := matching_alias(by_id)):
        key, quality = alias, "persistent_id"
    elif (alias := matching_alias(by_path)):
        key, quality = alias, "physical_path"
    else:
        key, quality = resolved, "device_path"
    token = hashlib.sha256((quality + "\0" + key).encode()).hexdigest()
    return token, quality, serial, hardware


def smart_metadata(rows, configured, status):
    # Snapshot includes the actual observation time, not the later inventory
    # message time. A failed/standby read cannot invent hardware identity.
    if rows is None:
        return {"status": status, "configured_devices": configured, "disks": None,
                "observed_at": inv.stamp()}
    metadata = []
    observed = inv.stamp()
    for row in rows:
        meta = row.pop("_inventory", None)
        if isinstance(meta, dict):
            meta.update({key: row.get(key) for key in SMART_STATIC})
        else:
            meta = {}
        if meta:
            key = hashlib.sha256(json.dumps(meta, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            row["disk_metadata_id"] = key
            meta["disk_metadata_id"] = key
        meta.update(device=row["device"], status=row["status"], observed_at=observed)
        metadata.append(meta)
    return {"status": status, "configured_devices": configured, "disks": metadata,
            "observed_at": observed, "interval_s": interval(os.environ.get("SERVER_TOOLS_JOB_INTERVAL_SECONDS"))}


def cached_smart_inventory(devices):
    if not devices:
        return {"status": "not_configured", "configured_devices": [], "disks": []}
    value = inv.read_state(inv.SMART_STATE)
    if value is None or value.get("configured_devices") != devices:
        return {"status": "unknown", "configured_devices": devices, "disks": None}
    try:
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(value["observed_at"])).total_seconds()
        nominal = value.get("interval_s") or 1800
        if not 0 <= age <= max(3600, nominal * 2):
            return dict(value, status="stale")
    except (KeyError, ValueError, TypeError):
        return {"status": "unknown", "configured_devices": devices, "disks": None}
    return value


def smart(sc, settings, thresholds):
    try:
        devices = configured_smart_devices(settings["smart_devices"])
        overrides, defaults = temperature_config(settings, devices)
    except (ValueError, KeyError) as exc:
        raise ConfigurationError("Invalid smart_devices") from exc
    if not devices:
        return {"disks": []}, [], "not_configured"
    binary = shutil.which("smartctl")
    if sc != "system" or not binary:
        if os.environ.get("SERVER_TOOLS_COLLECT_SMART_INVENTORY") == "1" and sc == "system":
            try:
                inv.write_state(inv.SMART_STATE, smart_metadata(None, devices, "unknown"))
            except (OSError, ValueError, KeyError, cfg.ConfigError):
                pass
        return {"disks": None}, [], "unknown"
    rows, problems, partial = [], [], False
    for device in devices:
        row = dict(device=device, status="unknown")
        try:
            mode = os.stat(device).st_mode
            # Explicit block devices and NVMe controller character devices only.
            if not (stat.S_ISBLK(mode) or (stat.S_ISCHR(mode) and
                    re.fullmatch(r"/dev/nvme[0-9]+", os.path.realpath(device)))):
                raise ValueError("Not a supported disk device")
            # Extended read-only statistics; no tests, scans or disk changes.
            # -n standby,0 preserves the no-wakeup behavior where supported.
            r = cmd([binary, "--json=o", "-x", "-n", "standby,0", device], 8)
            data = json.loads(r.stdout)
            detected, incomplete = smart_observation(data, row, r.returncode)
            problems.extend(detected)
            partial = partial or incomplete
            if row["status"] in ("ok", "partial"):
                identity, quality, serial, hardware_id = stable_disk_identity(data, row)
                row.update(disk_identity=identity, identity_quality=quality)
                limits, source = effective_temperature(row, overrides, defaults)
                row.update(effective_temperature_thresholds_c=limits, temperature_threshold_source=source)
                # Compare only the composite/current temperature with limits
                # of the same semantic scope; other sensors stay informative.
                problems.extend(dict(problem, target=device) for problem in violations(
                    {"smart_temperature_c": row.get("temperature_c")},
                    {"smart_temperature_c": limits} if limits is not None else {}))
                row["_inventory"] = dict(serial_number=serial, hardware_identifier=hardware_id)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            partial = True
        rows.append(row)
    identities = {}
    for row in rows:
        if row.get("disk_identity"):
            identities.setdefault(row["disk_identity"], []).append(row)
    for group in identities.values():
        if len(group) > 1:
            # Aliases or duplicated hardware IDs cannot be distinguished safely.
            for row in group:
                row.update(disk_identity=None, identity_quality="ambiguous")
            partial = True
    status = "partial" if partial else "ok"
    metadata = smart_metadata(rows, devices, status)
    if os.environ.get("SERVER_TOOLS_COLLECT_SMART_INVENTORY") == "1":
        try:
            inv.write_state(inv.SMART_STATE, metadata)
        except (OSError, ValueError, KeyError, cfg.ConfigError):
            # Dynamic observation remains independent of the local handoff.
            return {"disks": rows, "smart_inventory_status": "unknown"}, problems, status
        return {"disks": rows, "smart_inventory_status": "ok"}, problems, status
    return {"disks": rows}, problems, status


def inventory(sc, settings, thresholds):
    cpu_model = None
    if sc == "system":
        for line in (PROC / "cpuinfo").read_text().splitlines():
            if line.split(":", 1)[0].strip() in ("model name", "Hardware") and ":" in line:
                cpu_model = line.split(":", 1)[1].strip()
                break
    data = dict(cpu_model=cpu_model, logical_cpus=len(os.sched_getaffinity(0)),
                page_size_bytes=os.sysconf("SC_PAGE_SIZE"),
                virtualization=optional(lambda: cmd(["/usr/bin/systemd-detect-virt"], 1).stdout.strip()))
    if sc == "system":
        data["hardware_model"] = optional(lambda: (Path("/sys/class/dmi/id/product_name").read_text().strip()))
    launcher_mode = settings.get("launcher_inventory", "enabled")
    if launcher_mode not in ("enabled", "disabled"):
        raise ConfigurationError("Invalid launcher_inventory")
    launcher = inv.current_launcher() if launcher_mode == "enabled" else {"status": "disabled"}
    data["launcher"] = launcher
    problems = []
    if launcher["status"] not in ("current", "disabled"):
        severity = "error" if launcher["status"] in ("missing", "invalid") else "warning"
        problems.append(dict(metric="launcher_version", target="launcher-helper",
                             severity=severity, value=launcher["status"]))
    try:
        devices = configured_smart_devices(settings.get("smart_devices", "[]"))
        data["smart_inventory"] = cached_smart_inventory(devices) if sc == "system" else {
            "status": "not_applicable", "disks": None}
    except ValueError as exc:
        raise ConfigurationError("Invalid smart_devices") from exc
    return data, problems, "ok" if sc != "unknown" else "partial"


COLLECTORS = {"memory": memory, "io": io, "filesystem": filesystem, "services": services,
              "system": system, "raid": raid, "smart": smart, "inventory": inventory, "paths": paths}


def settings_for(name):
    if name not in ("services", "filesystem", "smart", "paths", "inventory", "io"):
        return {}
    local = LOCAL / "monitoring.conf"
    defaults, _ = cfg.read_secure(DEFAULTS)
    values, _ = cfg.read_secure(local, optional=True, gid=grp.getgrnam("server-tools").gr_gid, mode=0o640)
    return cfg.effective(defaults, values or "", DEFAULTS, local)


def main():
    name = sys.argv[1]
    if name == "io-ack":
        try:
            io_events.acknowledge(json.load(sys.stdin))
            return 0
        except (OSError, ValueError, TypeError):
            return 1
    thresholds = json.load(sys.stdin)
    try:
        settings = settings_for(name)
    except cfg.ConfigError:
        print(json.dumps({"collection_status":"unknown","category":"error","error_code":"CONFIG_INVALID_VALUE"}))
        return 2
    sc = optional(scope) or "unknown"
    try:
        data, problems, status = COLLECTORS[name](sc, settings, thresholds)
    except (ConfigurationError, json.JSONDecodeError):
        print(json.dumps({"collection_status":"unknown","category":"error","error_code":"CONFIG_INVALID_VALUE"}))
        return 2
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        data, problems, status = {}, [], "unknown"
    data.update(scope=sc, boot_id=optional(lambda: (PROC / "sys/kernel/random/boot_id").read_text().strip()),
                collection_status=status, interval_seconds=interval(os.environ.get("SERVER_TOOLS_JOB_INTERVAL_SECONDS")),
                violations=problems, category=category(problems, "ok" if status in ("ok","not_configured","not_applicable") else status))
    print(json.dumps(data, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
