#!/usr/bin/python3
"""Read-only PVE observations with an acknowledgement-bound HA cadence."""
import grp
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib"))
from monitoring import category, interval
import config as cfg

PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
TASK_LIMIT = 100
TASK_WINDOW = 7 * 86400
MAX_OUTPUT = 80000
HA_STAMP = Path("/run/server-tools/locks/proxmox-ha-observed")


def query(args, expected):
    try:
        p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=6, check=True, env={"PATH": PATH, "LC_ALL": "C"})
        value = json.loads(p.stdout)
        if isinstance(value, expected) and (not isinstance(value, list) or
                                            all(isinstance(row, dict) for row in value)):
            return value
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def api(path, expected=list):
    return query(["/usr/bin/pvesh", "get", path, "--output-format", "json"], expected)


def ceph(*args):
    return query(["ceph", *args, "-f", "json"], dict)


def pick(row, fields):
    return {key: row.get(key) for key in fields.split()}


def flag(value):
    if value in (0, 1, False, True):
        return bool(value)
    return None


def bounded_text(value, size=512):
    if isinstance(value, str) and len(value) <= size and not any(ord(c) < 32 or ord(c) == 127 for c in value):
        return value
    return None


def ha_configuration(resources, get):
    """Structured, read-only HA configuration; no affinity evaluation."""
    configured = get("/cluster/ha/resources")
    raw_rules = get("/cluster/ha/rules")
    status = "ok" if configured is not None and raw_rules is not None and resources is not None else "partial"
    guest_map = {}
    for guest in resources or []:
        kind, vmid = guest.get("type"), guest.get("vmid")
        if kind in ("qemu", "lxc") and type(vmid) is int:
            sid = ("vm:" if kind == "qemu" else "ct:") + str(vmid)
            guest_map[sid] = guest if sid not in guest_map else {}
    ha_resources = None if configured is None else []
    for row in configured or []:
        sid = bounded_text(row.get("sid"), 64)
        if not sid or not re.fullmatch(r"(?:vm|ct):[0-9]+", sid):
            status = "partial"
            continue
        guest = guest_map.get(sid, {})
        if not guest:
            status = "partial"
        ha_resources.append(dict(sid=sid, vmid=guest.get("vmid"), type=guest.get("type"),
                                 name=bounded_text(guest.get("name")), node=bounded_text(guest.get("node")),
                                 status=bounded_text(guest.get("status")), state=bounded_text(row.get("state")),
                                 group=bounded_text(row.get("group"))))
    rules = None if raw_rules is None else []
    for row in raw_rules or []:
        name = bounded_text(row.get("rule") or row.get("id"), 128)
        members = bounded_text(row.get("resources"), 4096)
        kind = bounded_text(row.get("type"), 64)
        if name is None or members is None or kind is None:
            status = "partial"
            continue
        members = members.split(",") if members else []
        if any(not re.fullmatch(r"(?:vm|ct):[0-9]+", member) for member in members):
            status = "partial"
            continue
        def rule_flag(value):
            return value == "1" if value in ("0", "1") else flag(value)
        disabled = rule_flag(row.get("disable", 0))
        strict = rule_flag(row.get("strict", 0)) if kind == "node-affinity" else None
        nodes = bounded_text(row.get("nodes"), 4096)
        affinity = bounded_text(row.get("affinity"), 128)
        if (disabled is None or (kind == "node-affinity" and (strict is None or nodes is None))
                or (kind == "resource-affinity" and affinity is None)):
            status = "partial"
        rules.append(dict(rule=name, type=kind, resources=members, disabled=disabled,
                          strict=strict, nodes=nodes, affinity=affinity,
                          comment=bounded_text(row.get("comment"))))
    if configured is None and raw_rules is None:
        status = "unknown"
    return dict(status=status, resources=ha_resources, rules=rules)


def ha_due(now, path=HA_STAMP):
    try:
        raw, _ = cfg.read_secure(path, optional=True, gid=0, mode=0o600)
        if raw is not None and raw.strip().isdigit():
            elapsed = now - int(raw.strip())
            return not 0 <= elapsed < 3600
    except cfg.ConfigError:
        pass
    return True


def acknowledge_ha(timestamp, path=HA_STAMP):
    if not timestamp.isascii() or not timestamp.isdecimal() or len(timestamp) > 12:
        raise ValueError("Invalid HA timestamp")
    cfg.secure_dir(path.parent)
    _, old = cfg.read_secure(path, optional=True, gid=0, mode=0o600)
    with cfg.staged(path, timestamp + "\n", 0, 0o600) as temporary:
        if not cfg.current_matches(path, old):
            raise OSError("HA timestamp changed")
        os.replace(temporary, path)


def observation(mode, get=api, get_ceph=ceph, ceph_enabled=False, cluster_id="", now=None, collect_ha=False):
    now = int(time.time()) if now is None else now
    statuses, problems = {}, []

    def mark(name, value):
        statuses[name] = "unknown" if value is None else "ok"
        return value

    def problem(metric, target, severity, value, node=None):
        problems.append(dict(metric=metric, target=target, severity=severity,
                             value=value, node=node))

    raw = mark("cluster", get("/cluster/status"))
    clusters = [row for row in raw or [] if row.get("type") == "cluster"]
    cluster = clusters[0] if len(clusters) == 1 else {}
    members = [row for row in raw or [] if row.get("type") == "node"]
    if raw is not None and (len(clusters) > 1 or not members or
                            any(not isinstance(row.get("name"), str) for row in members)):
        statuses["cluster"] = "unknown"
        members = []
    member_names = {row["name"] for row in members}
    local_names = [row["name"] for row in members if flag(row.get("local")) is True]
    cluster_name = cluster.get("name")
    identity = cluster_id or cluster_name or (local_names[0] if len(local_names) == 1 and not clusters else None)
    if not identity:
        statuses["cluster"] = "unknown"
    quorum = flag(cluster.get("quorate"))
    if clusters and quorum is None:
        statuses["cluster"] = "unknown"
    if quorum is False:
        problem("quorum", identity, "critical", False)
    data = {"scope": "cluster" if clusters else "system", "cluster_id": identity,
            "cluster_name": cluster_name, "quorate": quorum}

    resources = mark("resources", get("/cluster/resources"))
    if mode == "storage":
        stores = None if resources is None else [
            pick(row, "storage node status shared plugintype disk maxdisk content")
            for row in resources if row.get("type") == "storage"]
        for row in stores or []:
            if row["node"] in member_names and row["status"] in ("unavailable", "offline", "error"):
                problem("storage_availability", row["storage"], "error", row["status"], row["node"])
        backups = mark("backup_jobs", get("/cluster/backup"))
        replication = mark("replication", get("/cluster/replication"))
        data.update(storages=stores,
                    backup_jobs=None if backups is None else [
                        pick(row, "id enabled schedule node storage all vmid exclude pool mode next-run repeat-missed")
                        for row in backups],
                    replication=None if replication is None else [
                        pick(row, "id guest node target type schedule disable")
                        for row in replication])
        if collect_ha:
            data["ha_configuration"] = ha_configuration(resources, get)
            data["ha_config_observed_epoch_s"] = now
    else:
        nodes = None if raw is None or statuses["cluster"] != "ok" else [
            pick(row, "name nodeid online") for row in members]
        by_node = {row.get("node"): row for row in resources or [] if row.get("type") == "node"}
        for row in nodes or []:
            name = row["name"]
            row["online"] = flag(row["online"])
            row.update(pick(by_node.get(name, {}), "cpu maxcpu mem maxmem disk maxdisk uptime status"))
            if row["online"] is False:
                problem("node_online", name, "error", False, name)
            elif row["online"] is None:
                statuses["cluster"] = "unknown"
        guests = None if resources is None else [
            pick(row, "vmid type name node status template hastate uid cpu maxcpu mem maxmem memhost disk maxdisk diskread diskwrite netin netout uptime")
            for row in resources if row.get("type") in ("qemu", "lxc")]
        ha = mark("ha", get("/cluster/ha/status/current"))
        # LRM entries can remain after a node has been removed. Membership is authoritative.
        ha_rows = None if ha is None else [
            pick(row, "type id node sid state request_state crm_state status timestamp maintenance-requested maintenance-request-queued")
            for row in ha if row.get("type") in ("quorum", "master", "fencing", "lrm", "service")
            and (row.get("type") != "lrm" or row.get("node") in member_names)]
        for row in ha_rows or []:
            if row["type"] == "service":
                if row["state"] == "error":
                    problem("ha_service", row["sid"], "error", "error", row["node"])
                elif row["request_state"] == "started" and row["state"] == "stopped":
                    problem("ha_service", row["sid"], "warning", "stopped", row["node"])
        tasks = mark("tasks", get("/cluster/tasks"))
        selected, truncated = task_rows(tasks, now)
        if truncated:
            statuses["tasks"] = "partial"
        data.update(nodes=nodes, guests=guests, ha=ha_rows, tasks=selected, tasks_truncated=truncated)
        if ceph_enabled:
            health = mark("ceph_status", get("/cluster/ceph/status", dict))
            tree = mark("ceph_tree", get_ceph("osd", "tree"))
            perf = mark("ceph_perf", get_ceph("osd", "perf"))
            ceph_data, ceph_issues, ceph_states = ceph_observation(health, tree, perf)
            data["ceph"] = ceph_data
            problems.extend(ceph_issues)
            statuses.update(ceph_states)
        else:
            statuses.update(ceph_status="not_applicable", ceph_tree="not_applicable",
                            ceph_perf="not_applicable")
            data["ceph"] = None
    good = any(v == "ok" for v in statuses.values())
    status = ("ok" if all(v in ("ok", "not_applicable") for v in statuses.values())
              else "partial" if good else "unknown")
    if not identity:
        status = "unknown"
    data.update(component_status=statuses, collection_status=status, violations=problems,
                category=category(problems, status))
    return data


def task_rows(tasks, now):
    if tasks is None:
        return None, False
    result = {}
    for row in tasks:
        upid, started, kind = row.get("upid"), row.get("starttime"), row.get("type")
        if not isinstance(upid, str) or not isinstance(started, int) or not isinstance(kind, str):
            continue
        end, status = row.get("endtime"), row.get("status")
        running = end is None and (str(row.get("saved")) == "0" or status == "running")
        if not running and (end if isinstance(end, int) else started) < now - TASK_WINDOW:
            continue
        if not (re.search(r"migrat|replicat|vzdump", kind, re.I) or
                kind in ("qmstart", "qmstop", "qmshutdown", "qmreboot", "vzstart", "vzstop",
                         "vzshutdown", "vzreboot", "hastart", "hastop", "qmcreate", "vzcreate",
                         "qmdestroy", "vzdestroy")):
            continue
        outcome = ("running" if running else "ok" if status == "OK" else
                   "error" if isinstance(status, str) and status != "running" and isinstance(end, int)
                   else "unknown")
        item = dict(upid=upid, task_node=row.get("node"), task_type=kind,
                    guest_id=row.get("id") or None, start_epoch_s=started,
                    end_epoch_s=end if isinstance(end, int) else None, outcome=outcome)
        if upid not in result or (result[upid]["end_epoch_s"] is None and item["end_epoch_s"] is not None):
            result[upid] = item
    ordered = sorted(result.values(), key=lambda row: (row["start_epoch_s"], row["upid"]), reverse=True)
    return ordered[:TASK_LIMIT], len(ordered) > TASK_LIMIT


def ceph_observation(raw, tree, perf):
    states, problems = {}, []
    hosts = {}
    if tree is not None and isinstance(tree.get("nodes"), list) and all(isinstance(row, dict) for row in tree["nodes"]):
        for row in tree["nodes"]:
            if row.get("type") == "host":
                for osd in row.get("children") or []:
                    hosts[osd] = row.get("name") if osd not in hosts else None
        osds = [dict(pick(row, "id name status device_class reweight"), node=hosts.get(row.get("id")))
                for row in tree["nodes"] if row.get("type") == "osd"]
    else:
        osds = None
        states["ceph_tree"] = "unknown"
    perf_rows = (perf or {}).get("osdstats", {}).get("osd_perf_infos")
    if not isinstance(perf_rows, list) or not all(isinstance(row, dict) for row in perf_rows):
        states["ceph_perf"] = "unknown"
        perf_rows = []
    latencies = {row.get("id"): row.get("perf_stats") or {} for row in perf_rows}
    for osd in osds or []:
        osd.update(pick(latencies.get(osd["id"], {}), "commit_latency_ms apply_latency_ms"))
    health = (raw or {}).get("health") or {}
    checks = health.get("checks")
    if health.get("status") not in ("HEALTH_OK", "HEALTH_WARN", "HEALTH_ERR") or not isinstance(checks, dict):
        states["ceph_status"] = "unknown"
    clean_checks = None if not isinstance(checks, dict) else []
    for code, check in sorted((checks or {}).items()) if isinstance(checks, dict) else []:
        if not isinstance(check, dict):
            states["ceph_status"] = "unknown"
            continue
        severity = {"HEALTH_WARN": "warning", "HEALTH_ERR": "error"}.get(check.get("severity"))
        muted = flag(check.get("muted"))
        affected = set()
        for detail in check.get("detail") or []:
            if isinstance(detail, dict):
                affected.update(int(n) for n in re.findall(r"\bosd\.(\d+)\b", str(detail.get("message", ""))))
        clean_checks.append(dict(code=code, severity=check.get("severity"), muted=muted,
                                 count=(check.get("summary") or {}).get("count"),
                                 osd_ids=sorted(affected)))
        if severity and muted is not True:
            for osd in sorted(affected) or [None]:
                problems.append(dict(metric="ceph_health", target=code if osd is None else f"osd.{osd}",
                                     severity=severity, value=code, node=hosts.get(osd)))
    if health.get("status") in ("HEALTH_WARN", "HEALTH_ERR") and not problems and not checks:
        problems.append(dict(metric="ceph_health", target="cluster", value=health["status"],
                             severity="warning" if health["status"] == "HEALTH_WARN" else "error", node=None))
    osdmap = (raw or {}).get("osdmap") or {}
    pgmap = (raw or {}).get("pgmap") or {}
    return (dict(fsid=(raw or {}).get("fsid"), health=health.get("status"), checks=clean_checks,
                 osds=osds, osdmap=pick(osdmap, "num_osds num_up_osds num_in_osds num_remapped_pgs"),
                 pgmap=pick(pgmap, "num_pgs pgs_by_state num_pools num_objects data_bytes bytes_total bytes_used bytes_avail read_bytes_sec write_bytes_sec read_op_per_sec write_op_per_sec"),
                 quorum_names=(raw or {}).get("quorum_names")), problems, states)


def main():
    mode = sys.argv[1]
    if mode == "ack-ha" and os.geteuid() == 0:
        try:
            acknowledge_ha(sys.argv[2])
            return 0
        except (OSError, ValueError, IndexError, cfg.ConfigError):
            return 1
    if mode not in ("fast", "storage") or os.geteuid() != 0:
        return 1
    if not Path("/usr/bin/pvesh").is_file() or not Path("/etc/pve").is_dir():
        return 3
    # Guard against accidentally collecting from a guest with PVE packages installed.
    try:
        virt = subprocess.run(["/usr/bin/systemd-detect-virt", "--container", "--quiet"],
                              timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if virt.returncode == 0:
            return 3
        if virt.returncode != 1:
            return 1
    except (OSError, subprocess.SubprocessError):
        return 1
    try:
        defaults = ROOT / "config/monitoring.conf"
        local = Path("/etc/server-tools/jobs/monitoring.conf")
        a, _ = cfg.read_secure(defaults)
        b, _ = cfg.read_secure(local, optional=True, gid=grp.getgrnam("server-tools").gr_gid, mode=0o640)
        settings = cfg.effective(a, b or "", defaults, local)
        cluster_id = settings["proxmox_cluster_id"]
        ceph_mode = settings["proxmox_ceph"]
        ha_mode = settings.get("proxmox_ha_config", "enabled")
        if ha_mode not in ("enabled", "disabled"):
            return 2
        if (cluster_id and not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", cluster_id)) or ceph_mode not in ("auto", "enabled", "disabled"):
            return 2
    except (cfg.ConfigError, KeyError):
        return 2
    now = int(time.time())
    data = observation(mode, ceph_enabled=ceph_mode == "enabled" or
                       (ceph_mode == "auto" and Path("/etc/pve/ceph.conf").is_file()),
                       cluster_id=cluster_id, now=now,
                       collect_ha=mode == "storage" and ha_mode == "enabled" and
                       (os.environ.get("SERVER_TOOLS_MANUAL_CHECK") == "true" or ha_due(now)))
    data["interval_seconds"] = interval(os.environ.get("SERVER_TOOLS_JOB_INTERVAL_SECONDS"))
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False)
    if len(payload.encode()) > MAX_OUTPUT:
        # Never silently publish a truncated topology as a complete snapshot.
        data = dict(scope=data["scope"], cluster_id=data["cluster_id"], collection_status="unknown",
                    category="error", error_code="PAYLOAD_TOO_LARGE",
                    interval_seconds=data["interval_seconds"])
        payload = json.dumps(data, separators=(",", ":"))
    print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
