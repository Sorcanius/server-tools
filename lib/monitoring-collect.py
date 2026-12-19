#!/usr/bin/python3
"""Read-only, stateless collectors for ordinary Linux systems."""
import grp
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
from monitoring import category, interval, violations, configured_services, configured_paths
import config as cfg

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
        # Approximation: inactive file cache is potentially reclaimable.
        used = max(0, current - m.get("inactive_file", 0))
        swap_total = optional(lambda: limit(CG / "memory.swap.max"))
        virtual_meminfo = None
        if (total is None or swap_total is None) and optional(
                lambda: lxcfs_meminfo_mount((PROC / "self/mountinfo").read_text())):
            virtual_meminfo = optional(lambda: meminfo((PROC / "meminfo").read_text()))
        total, swap_total, ram_source, swap_source = memory_capacity(total, swap_total, virtual_meminfo)
        available = max(0, total - used) if total is not None else None
        swap_used = optional(lambda: int((CG / "memory.swap.current").read_text()))
        oom = optional(lambda: pairs((CG / "memory.events").read_text())["oom_kill"])
        extra = {"ram_current_bytes": current, "ram_cache_bytes": m.get("file")}
        psi = optional(lambda: pressure(CG / "memory.pressure"))
        method = "cgroup-inactive-file-estimate"
    else:
        return {}, [], "unknown"
    values = {"ram_used_percent": pct(used, total), "swap_used_percent": pct(swap_used, swap_total)}
    data = dict(ram_total_bytes=total, ram_available_bytes=available, ram_used_bytes=used,
                swap_total_bytes=swap_total, swap_used_bytes=swap_used, oom_kill_count=oom,
                memory_psi=psi, memory_method=method, ram_capacity_source=ram_source,
                swap_capacity_source=swap_source, **extra)
    return data, violations(values, thresholds), "ok" if total is not None and oom is not None else "partial"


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
    if sc == "system":
        names = {p.name for p in Path("/sys/block").iterdir()
                 if not p.name.startswith(("loop", "ram", "zram"))}
        disks = parse_disks((PROC / "diskstats").read_text(), names)
    psi = optional(lambda: pressure((CG / "io.pressure") if sc != "system" else PROC / "pressure/io"))
    return {"interfaces": net, "block_io": disks, "io_psi": psi}, [], "ok"


def unescape_mount(value):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), value)


def mounts(text, types):
    for line in text.splitlines():
        left, right = line.split(" - ", 1)
        a, b = left.split(), right.split()
        if b[0] in types:
            yield unescape_mount(a[4]), b[0], unescape_mount(b[1]), "ro" in a[5].split(",")


def filesystem(sc, settings, thresholds):
    types = json.loads(settings["filesystem_types"])
    if not isinstance(types, list) or not all(isinstance(t, str) and re.fullmatch(r"[a-zA-Z0-9._-]+", t) for t in types):
        raise ConfigurationError("Invalid filesystem_types")
    rows, problems, partial = [], [], False
    for target, fstype, source, readonly in mounts((PROC / "self/mountinfo").read_text(), set(types)):
        # No source paths for network filesystems (may contain credentials).
        row = dict(mountpoint=target, fstype=fstype, source=source if fstype not in NETWORK_FS else None,
                   read_only=readonly, status="unknown")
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
PATH_PROBE = """
import os
import sys
try:
    os.stat(sys.argv[1])
except (FileNotFoundError, NotADirectoryError):
    sys.exit(10)
except OSError:
    sys.exit(11)
"""


def path_status(path):
    try:
        result = cmd([sys.executable, "-I", "-B", "-c", PATH_PROBE, path], 2)
    except subprocess.TimeoutExpired:
        return "timeout"
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unknown"
    return {0: "ok", 10: "missing", 11: "inaccessible"}.get(result.returncode, "unknown")


def paths(sc, settings, thresholds):
    try:
        expected = configured_paths(settings["paths"])
    except (ValueError, KeyError) as exc:
        raise ConfigurationError("Invalid paths") from exc
    if not expected:
        return {"paths": []}, [], "not_configured"
    rows, problems, partial = [], [], False
    for target, severity in expected.items():
        status = path_status(target)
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
    if data["reboot_required"]:
        problems.append(dict(metric="reboot_required", severity="warning", value=True))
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


def smart(sc, settings, thresholds):
    devices = json.loads(settings["smart_devices"])
    if not isinstance(devices, list) or len(devices) > 32 or any(
        not isinstance(d, str) or not re.fullmatch(r"/dev/[A-Za-z0-9_.+:/-]+", d) or ".." in d.split("/")
        for d in devices
    ):
        raise ConfigurationError("Invalid smart_devices")
    if not devices:
        return {"disks": []}, [], "not_configured"
    binary = shutil.which("smartctl")
    if sc != "system" or not binary:
        return {"disks": None}, [], "unknown"
    rows, problems, partial = [], [], False
    for device in devices:
        row = dict(device=device, status="unknown")
        try:
            if not stat.S_ISBLK(os.stat(device).st_mode):
                raise ValueError("Not a block device")
            # No tests, scans, or wakeups; standby result is distinguished
            # from an actual health observation by absence of health fields.
            r = cmd([binary, "-j", "-H", "-A", "-n", "standby,0", device], 8)
            data = json.loads(r.stdout)
            health = data.get("smart_status", {}).get("passed")
            if health is not True and health is not False:
                row["status"] = "skipped_or_unknown"
                partial = True
            else:
                row.update(status="ok" if not r.returncode & 7 else "partial", passed=health,
                           temperature_c=data.get("temperature", {}).get("current"),
                           power_on_hours=data.get("power_on_time", {}).get("hours"))
                attrs = {a["id"]: a.get("raw", {}).get("value")
                         for a in data.get("ata_smart_attributes", {}).get("table", [])}
                row.update(reallocated=attrs.get(5), pending=attrs.get(197), uncorrectable=attrs.get(198))
                nvme = data.get("nvme_smart_health_information_log", {})
                row.update(nvme_critical_warning=nvme.get("critical_warning"), media_errors=nvme.get("media_errors"))
                if health is False or r.returncode & 8 or nvme.get("critical_warning", 0):
                    problems.append(dict(metric="smart_health", target=device, severity="critical", value=False))
                elif (row["pending"] or 0) > 0 or (row["uncorrectable"] or 0) > 0:
                    problems.append(dict(metric="smart_sectors", target=device, severity="warning", value=True))
                if row["status"] != "ok":
                    partial = True
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            partial = True
        rows.append(row)
    return {"disks": rows}, problems, "partial" if partial else "ok"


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
    return data, [], "ok" if sc != "unknown" else "partial"


COLLECTORS = {"memory": memory, "io": io, "filesystem": filesystem, "services": services,
              "system": system, "raid": raid, "smart": smart, "inventory": inventory, "paths": paths}


def settings_for(name):
    if name not in ("services", "filesystem", "smart", "paths"):
        return {}
    local = LOCAL / "monitoring.conf"
    defaults, _ = cfg.read_secure(DEFAULTS)
    values, _ = cfg.read_secure(local, optional=True, gid=grp.getgrnam("server-tools").gr_gid, mode=0o640)
    return cfg.effective(defaults, values or "", DEFAULTS, local)


def main():
    name = sys.argv[1]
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
