#!/usr/bin/python3
"""Read CPU counters without writing local history."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
from monitoring import category, interval, violations

PROC = Path("/proc")
CG = Path("/sys/fs/cgroup")


def proc_cpu(text):
    rows = text.splitlines()
    fields = rows[0].split()
    if fields[0] != "cpu" or len(fields) < 9:
        raise ValueError("Invalid aggregate CPU counters")
    # guest and guest_nice are already included in user/nice.
    names = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
    result = dict(zip(names, map(int, fields[1:9])))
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


def collect():
    data = dict.fromkeys((
        "scope", "boot_id", "cpu_capacity_cores", "sample_duration_s",
        "cpu_usage_percent", "cpu_iowait_percent", "cpu_steal_percent",
        "load_1m", "load_5m", "load_15m", "cpu_ticks", "cpu_usage_usec",
        "cpu_psi",
    ))
    data["collection_status"] = "unknown"
    try:
        data["boot_id"] = (PROC / "sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        pass
    try:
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
            data["cpu_capacity_cores"] = capacity
            start = time.monotonic()
            before = read_cgroup()
            time.sleep(0.5)
            after = read_cgroup()
            duration = time.monotonic() - start
            data["sample_duration_s"] = duration
            data["cpu_usage_usec"] = after
            data["cpu_usage_percent"] = cgroup_usage(before, after, duration, capacity)
            data["cpu_psi"] = read_psi(CG / "cpu.pressure")
        elif detection == 1:
            data["scope"] = "system"
            text = (PROC / "stat").read_text()
            before = proc_cpu(text)
            capacity = sum(line.split()[0][3:].isdigit() for line in text.splitlines()
                           if line.startswith("cpu") and line.split())
            if not capacity:
                raise ValueError("No online CPU count")
            data["cpu_capacity_cores"] = capacity
            start = time.monotonic()
            time.sleep(0.5)
            text = (PROC / "stat").read_text()
            after = proc_cpu(text)
            if capacity != sum(line.split()[0][3:].isdigit() for line in text.splitlines()
                               if line.startswith("cpu") and line.split()):
                raise ValueError("Online CPU count changed during sample")
            data["sample_duration_s"] = time.monotonic() - start
            data["cpu_ticks"] = after
            (data["cpu_usage_percent"], data["cpu_iowait_percent"],
             data["cpu_steal_percent"]) = proc_usage(before, after)
            data["load_1m"], data["load_5m"], data["load_15m"] = os.getloadavg()
            data["cpu_psi"] = read_psi(PROC / "pressure/cpu")
        else:
            raise ValueError("Container detection unavailable")
        data["collection_status"] = "ok"
    except (OSError, ValueError, KeyError, ZeroDivisionError, subprocess.SubprocessError):
        # Unsupported or inaccessible scope is never reported as zero/healthy.
        data["collection_status"] = "unknown"
    return data


def main():
    thresholds = json.load(sys.stdin)
    data = collect()
    values = {k: data[k] for k in ("cpu_usage_percent", "cpu_iowait_percent", "cpu_steal_percent")}
    if data["load_5m"] is not None and data["cpu_capacity_cores"]:
        values["cpu_load_normalized_5m"] = data["load_5m"] / data["cpu_capacity_cores"]
    problems = violations(values, thresholds)
    data.update(
        interval_seconds=interval(os.environ.get("SERVER_TOOLS_JOB_INTERVAL_SECONDS")),
        violations=problems, effective_thresholds=thresholds,
        category=category(problems, data["collection_status"]),
    )
    print(json.dumps(data, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
