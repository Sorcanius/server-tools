#!/usr/bin/python3
"""Measure CPU utilization between runs using one volatile reference."""
import fcntl
import json
import math
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from monitoring import category, interval, violations

PROC = Path("/proc")
CG = Path("/sys/fs/cgroup")
RUNTIME = Path("/run/server-tools/monitoring-cpu")
REFERENCE = "reference.json"
CPU_FIELDS = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")


def proc_cpu(text):
    rows = text.splitlines()
    if not rows:
        raise ValueError("Missing CPU counters")
    fields = rows[0].split()
    if fields[0] != "cpu" or len(fields) < 9:
        raise ValueError("Invalid aggregate CPU counters")
    # guest and guest_nice are already included in user/nice.
    result = dict(zip(CPU_FIELDS, map(int, fields[1:9])))
    if min(result.values()) < 0:
        raise ValueError("Negative counter")
    return result


def proc_usage(before, after):
    delta = {k: after[k] - before[k] for k in before}
    total = sum(delta.values())
    if total <= 0 or min(delta.values()) < 0:
        raise ValueError("CPU counter reset or no progress")
    return (
        100 * (total - delta["idle"] - delta["iowait"] - delta["steal"]) / total,
        100 * delta["iowait"] / total,
        100 * delta["steal"] / total,
    )


def cpuset_count(text):
    cpus = set()
    for part in text.strip().split(","):
        bounds = part.split("-")
        lo, hi = int(bounds[0]), int(bounds[-1])
        if len(bounds) > 2 or not 0 <= lo <= hi <= 1048575:
            raise ValueError("Invalid cpuset")
        cpus.update(range(lo, hi + 1))
    return len(cpus)


def cgroup_capacity(cpuset, quota):
    count = cpuset_count(cpuset)
    limit, period = quota.split()
    if limit == "max":
        return float(count)
    capacity = int(limit) / int(period)
    if capacity <= 0:
        raise ValueError("Invalid CPU quota")
    return min(count, capacity)


def cgroup_usage(before, after, elapsed, capacity):
    if after < before or elapsed <= 0 or capacity <= 0:
        raise ValueError("Invalid cgroup sample")
    return 100 * (after - before) / (elapsed * 1000000 * capacity)


def read_cgroup():
    values = dict(line.split() for line in (CG / "cpu.stat").read_text().splitlines())
    return int(values["usage_usec"])


def read_psi(path):
    try:
        result = {}
        for line in path.read_text().splitlines():
            kind, *items = line.split()
            result[kind] = {
                k: int(v) if k == "total" else float(v)
                for k, v in (item.split("=") for item in items)
            }
        return result or None
    except (OSError, ValueError):
        return None


def valid_reference(sample):
    """Treat the runtime file as untrusted input, including after corruption."""
    if not isinstance(sample, dict):
        return False
    capacity = sample.get("capacity")
    if (sample.get("version") != 1
            or not isinstance(sample.get("boot_id"), str)
            or not sample["boot_id"]
            or type(sample.get("monotonic_ns")) is not int
            or sample["monotonic_ns"] < 0
            or type(capacity) not in (int, float)
            or not 0 < capacity <= 1048576):
        return False
    counters = sample.get("counters")
    if sample.get("scope") == "system":
        return (isinstance(counters, dict) and set(counters) == set(CPU_FIELDS)
                and all(type(v) is int and v >= 0 for v in counters.values()))
    return (sample.get("scope") == "cgroup-v2-visible-root"
            and type(counters) is int and counters >= 0)


def read_reference(directory_fd):
    try:
        # Never follow a symlink or block on a FIFO, even in a manual root run.
        fd = os.open(REFERENCE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=directory_fd)
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None
            raw = f.read(4097)
        if len(raw) > 4096:
            return None
        sample = json.loads(raw)
        return sample if valid_reference(sample) else None
    except (OSError, ValueError, RecursionError):
        return None


def write_reference(sample, directory_fd):
    # Same-directory atomic replacement; no persistent history or fsync needed
    # for disposable runtime state. A failed write must not produce a valid rate.
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=RUNTIME, prefix=".reference-",
                                         delete=False) as f:
            name = Path(f.name).name
            json.dump(sample, f, separators=(",", ":"), allow_nan=False)
        os.replace(name, REFERENCE, src_dir_fd=directory_fd,
                   dst_dir_fd=directory_fd)
    finally:
        if name is not None:
            try:
                os.unlink(name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass


def usage_between(before, after):
    if not valid_reference(before) or not valid_reference(after):
        raise ValueError("Missing or invalid CPU reference")
    if any(before[k] != after[k] for k in ("boot_id", "scope", "capacity")):
        raise ValueError("CPU measurement scope or capacity changed")
    duration = (after["monotonic_ns"] - before["monotonic_ns"]) / 1e9
    if duration <= 0 or not math.isfinite(duration):
        raise ValueError("Invalid sample duration")
    if after["scope"] == "system":
        usage, iowait, steal = proc_usage(before["counters"], after["counters"])
    else:
        usage = cgroup_usage(before["counters"], after["counters"],
                             duration, after["capacity"])
        iowait = steal = None
    if not math.isfinite(usage):
        raise ValueError("Invalid CPU usage")
    return duration, usage, iowait, steal


def read_sample(data):
    data["boot_id"] = (PROC / "sys/kernel/random/boot_id").read_text().strip()
    if not data["boot_id"]:
        raise ValueError("Missing boot identity")
    detection = subprocess.run(
        ["/usr/bin/systemd-detect-virt", "--container", "--quiet"],
        timeout=1, check=False,
    ).returncode
    if detection == 0:
        # Do not use global /proc/stat for containers. Only support the
        # visible unified root when PID 1 is rooted there or in init.scope.
        init_paths = (PROC / "1/cgroup").read_text().splitlines()
        if not any(line in ("0::/", "0::/init.scope") for line in init_paths):
            raise ValueError("Unverified container cgroup root")
        data["scope"] = "cgroup-v2-visible-root"
        capacity = cgroup_capacity(
            (CG / "cpuset.cpus.effective").read_text(),
            (CG / "cpu.max").read_text(),
        )
        counters = read_cgroup()
        timestamp = time.monotonic_ns()
        data["cpu_usage_usec"] = counters
        data["cpu_psi"] = read_psi(CG / "cpu.pressure")
    elif detection == 1:
        data["scope"] = "system"
        text = (PROC / "stat").read_text()
        timestamp = time.monotonic_ns()
        counters = proc_cpu(text)
        capacity = sum(line.split()[0][3:].isdigit() for line in text.splitlines()
                       if line.startswith("cpu") and line.split())
        data["cpu_ticks"] = counters
        data["load_1m"], data["load_5m"], data["load_15m"] = os.getloadavg()
        data["cpu_psi"] = read_psi(PROC / "pressure/cpu")
    else:
        raise ValueError("Container detection unavailable")
    data["cpu_capacity_cores"] = capacity
    sample = dict(version=1, boot_id=data["boot_id"], scope=data["scope"],
                  capacity=capacity, monotonic_ns=timestamp, counters=counters)
    if not valid_reference(sample):
        raise ValueError("Invalid CPU sample")
    return sample


def collect():
    data = dict.fromkeys((
        "scope", "boot_id", "cpu_capacity_cores", "sample_duration_s",
        "cpu_usage_percent", "cpu_iowait_percent", "cpu_steal_percent",
        "load_1m", "load_5m", "load_15m", "cpu_ticks", "cpu_usage_usec",
        "cpu_psi",
    ))
    data["collection_status"] = "unknown"
    try:
        # Serialize scheduled and manual calls without waiting or a lock file.
        fd = os.open(RUNTIME, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            before = read_reference(fd)
            after = read_sample(data)
            # Replace even an incompatible baseline so the next run can recover.
            write_reference(after, fd)
            (data["sample_duration_s"], data["cpu_usage_percent"],
             data["cpu_iowait_percent"], data["cpu_steal_percent"]) = usage_between(before, after)
            data["collection_status"] = "ok"
        finally:
            os.close(fd)
    except (OSError, ValueError, KeyError, ZeroDivisionError, OverflowError,
            subprocess.SubprocessError):
        # Missing baseline, unsupported scope or failed sampling is not healthy.
        pass
    return data


def main():
    thresholds = json.load(sys.stdin)
    data = collect()
    values = {k: data[k] for k in ("cpu_usage_percent", "cpu_iowait_percent", "cpu_steal_percent")}
    if data["load_5m"] is not None and data["cpu_capacity_cores"]:
        values["cpu_load_normalized_5m"] = data["load_5m"] / data["cpu_capacity_cores"]
    problems = violations(values, thresholds) if data["collection_status"] == "ok" else []
    data.update(
        interval_seconds=interval(os.environ.get("SERVER_TOOLS_JOB_INTERVAL_SECONDS")),
        violations=problems, effective_thresholds=thresholds,
        category=category(problems, data["collection_status"]),
    )
    print(json.dumps(data, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
