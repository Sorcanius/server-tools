"""Bounded incremental kernel-journal observations with acknowledgement checkpoints."""
import datetime as dt
import grp
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

RUNTIME = Path("/run/server-tools/monitoring-io")
PERSISTENT = Path("/var/lib/server-tools/monitoring-io")
MAX_ROWS = 1001
MAX_EVENTS = 64
BOOT = Path("/proc/sys/kernel/random/boot_id")
PATTERNS = (
    ("filesystem_read_only", r"remounting filesystem read-only|remounting.*read.only.*error"),
    ("filesystem_error", r"\bEXT[234]-fs error\b|\bXFS .*?(?:corruption|metadata I/O error)|\bBTRFS (?:error|critical)\b"),
    ("media_error", r"\b(?:medium error|media error|uncorrectable (?:read|write|medium|media|sector)|bad sector)\b"),
    ("io_error", r"\b(?:I/O error|Buffer I/O error|blk_update_request:.*error|critical (?:medium|target) error)\b"),
    ("communication_error", r"\b(?:ICRC|CRC error|link communication error|COMRESET failed)\b"),
    ("io_timeout", r"\b(?:nvme\S*:.*(?:I/O .*timeout|controller is down)|ata\d+(?:\.\d+)?:.*(?:command timeout|failed command)|mmc\d+:.*(?:timeout|timed out)|SCSI .*timed out)\b"),
    ("controller_reset", r"\b(?:nvme\S*:.*(?:error|timeout|failed).*resetting controller|ata\d+(?:\.\d+)?:.*(?:failed|error).*hard resetting link)\b"),
)
DEVICE = re.compile(r"\b(?:dev(?:ice)?[ =]+|EXT[234]-fs (?:error )?\(|XFS \(|BTRFS (?:error|critical) \(device )([A-Za-z0-9._:-]{1,64})(?=[,):\s]|$)", re.I)


def classify(message):
    if not isinstance(message, str):
        return None, None
    for kind, pattern in PATTERNS:
        if re.search(pattern, message, re.I):
            devices = set(DEVICE.findall(message))
            return kind, next(iter(devices)) if len(devices) == 1 else None
    return None, None


def read_private(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or info.st_mode & 0o077 or info.st_size > 65536):
            raise OSError("unsafe cursor state")
        return json.load(f)


def write_private(path, value):
    directory = path.parent.lstat()
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != 0 or directory.st_mode & 0o007:
        raise OSError("unsafe cursor directory")
    read_private(path)
    fd, tmp = tempfile.mkstemp(prefix=".cursor-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(value, f, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def detect_virtual_machine():
    """True for a detected VM, False for a confirmed non-VM, None on failure."""
    try:
        p = subprocess.run(["/usr/bin/systemd-detect-virt", "--vm"],
                           capture_output=True, text=True, timeout=1,
                           env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        kind = p.stdout.strip()
        if not p.stderr and p.returncode == 0 and kind != "none" and re.fullmatch(r"[a-z0-9_-]+", kind):
            return True
        if not p.stderr and p.returncode == 1 and kind == "none":
            return False
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def virtual_machine(*, runtime=RUNTIME, boot_path=BOOT, detect=detect_virtual_machine):
    """Reuse a confirmed result within the current boot, not across boots."""
    path = runtime / "virtualization.json"
    try:
        boot = boot_path.read_text().strip()
    except (OSError, ValueError):
        boot = ""
    if boot:
        try:
            cached = read_private(path)
            if (isinstance(cached, dict) and cached.get("boot") == boot
                    and type(cached.get("vm")) is bool):
                return cached["vm"]
        except (OSError, ValueError):
            pass
    result = detect()
    if boot and type(result) is bool:
        try:
            write_private(path, {"boot": boot, "vm": result})
        except (OSError, ValueError):
            # The cache is optional; the direct probe remains authoritative.
            pass
    return result


def trusted_journal_access():
    # An empty unprivileged journal is not evidence that the kernel is healthy.
    if os.geteuid() == 0:
        return True
    groups = set(os.getgroups()) | {os.getegid()}
    for name in ("systemd-journal", "adm"):
        try:
            if grp.getgrnam(name).gr_gid in groups:
                return True
        except KeyError:
            pass
    return False


def query(state):
    args = ["/usr/bin/journalctl", "--dmesg", "--boot=0", "--no-pager",
            "--output=json", "--output-fields=MESSAGE,_BOOT_ID",
            "--lines=" + str(MAX_ROWS)]
    if state.get("cursor"):
        # Inclusive seek: if the first record is not the previous cursor, the
        # journal may have rotated or the bounded tail omitted earlier records.
        args.append("--cursor=" + state["cursor"])
    # First activation anchors to the existing bounded visible tail without
    # reporting entries older than activation. This verifies visibility even
    # when nothing has been logged since activation.
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=4, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    if p.returncode or p.stderr or len(p.stdout) > 5_000_000:
        raise OSError("kernel journal unavailable")
    return [json.loads(line) for line in p.stdout.splitlines()]


def event(row, boot):
    cursor = row.get("__CURSOR")
    microseconds = row.get("__REALTIME_TIMESTAMP")
    if (not isinstance(cursor, str) or not re.fullmatch(r"[!-~]{1,2048}", cursor)
            or not isinstance(microseconds, str) or not re.fullmatch(r"[0-9]{1,18}", microseconds)
            or row.get("_BOOT_ID") != boot.replace("-", "")):
        raise ValueError("invalid journal identity")
    kind, device = classify(row.get("MESSAGE"))
    if kind is None:
        return None
    when = dt.datetime.fromtimestamp(int(microseconds) / 1e6, dt.timezone.utc).isoformat(timespec="microseconds")
    return dict(event_id=hashlib.sha256((boot + "\0" + cursor).encode()).hexdigest(),
                started_at=when, ended_at=when, severity="warning",
                kind=kind, target=device)


def scan(state, rows, boot):
    gap = bool(state.get("gap"))
    previous = state.get("cursor")
    if previous:
        if rows and rows[0].get("__CURSOR") == previous:
            rows = rows[1:]
        else:
            gap = True
    if len(rows) >= MAX_ROWS - 1 and (previous or not state["since"] or
            int(rows[0].get("__REALTIME_TIMESTAMP", "0")) >= state["since"]):
        gap = True
    seen, events = set(), []
    candidate = dict(state)
    for row in rows:
        item = event(row, boot)  # validate all consumed cursors, including non-errors
        cursor = row["__CURSOR"]
        if cursor in seen:
            continue
        if int(row["__REALTIME_TIMESTAMP"]) < state["since"]:
            item = None
        if item is not None and len(events) >= MAX_EVENTS:
            # Do not commit past an unsent event.
            candidate["gap"] = gap
            return events, candidate, "partial", "event_batch_limit"
        seen.add(cursor)
        if item is not None:
            events.append(item)
        candidate["cursor"] = cursor
    candidate["gap"] = False
    return events, candidate, "partial" if gap else "ok", "journal_gap" if gap else None


def collect(*, runtime=RUNTIME, persistent=PERSISTENT, get=query, access=trusted_journal_access):
    if not access():
        return {"io_event_status": "unknown", "io_event_reason": "journal_access_unverified", "io_events": None}
    try:
        boot = BOOT.read_text().strip()
        state = read_private(runtime / "cursor.json")
        activation = read_private(persistent / "activation.json")
        if not isinstance(state, dict) or state.get("boot") != boot:
            # Persistent activation marker is written only once per boot.
            # First-ever activation is not a historical backfill; a reboot is.
            since = time.time_ns() // 1000 if activation is None else 0
            gap = bool(activation and activation.get("boot") == boot)
            if gap:
                since = activation["since"]
            state = {"boot": boot, "cursor": None, "since": since, "gap": gap,
                     "active": {}}
            write_private(runtime / "cursor.json", state)
            write_private(persistent / "activation.json", {"boot": boot, "since": since})
        previous_state = state
        try:
            rows = get(state)
        except (OSError, ValueError, subprocess.SubprocessError):
            if not state.get("cursor"):
                raise
            # A failed seek must never silently discard the gap. Recover
            # against the bounded current-boot journal, retaining event IDs.
            state = dict(state, cursor=None, gap=True)
            rows = get(state)
        if not rows:
            # No visible kernel records is not a positive observation.
            return {"io_event_status": "unknown", "io_event_reason": "no_visible_kernel_records", "io_events": None}
        events, candidate, status, reason = scan(state, rows, boot)
        faults, active, fault_status = read_only_faults(events, state.get("active", {}))
        candidate["active"] = active
        result = {"io_event_status": status, "io_event_reason": reason, "io_events": events,
                  "io_active_faults": faults, "io_active_fault_status": fault_status}
        if candidate != previous_state or events:
            result["_io_checkpoint"] = candidate
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError, subprocess.SubprocessError):
        return {"io_event_status": "unknown", "io_event_reason": "journal_or_checkpoint_unavailable", "io_events": None}


def mounts_for_device(device):
    # Only explicit kernel block names, resolved by major:minor. No inference
    # about the physical disk underlying an md/dm/RBD device.
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", device):
        return None
    try:
        devnum = (Path("/sys/class/block") / device / "dev").read_text().strip()
        if not re.fullmatch(r"[0-9]+:[0-9]+", devnum):
            return None
        result = {}
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            fields, fs = left.split(), right.split()
            if fields[2] == devnum:
                # The filesystem superblock, not a deliberately read-only bind
                # mount, must be read-only.
                options = set(fs[2].split(","))
                result[fields[0]] = "ro" if "ro" in options else "rw" if "rw" in options else None
        return devnum, result
    except (OSError, ValueError, IndexError):
        return None


def read_only_faults(events, active, lookup=mounts_for_device, now=None):
    """Confirm sustained RO only after explicit kernel failure + current superblock RO.

    An observed recovery is not an exact transition timestamp; do not infer the
    end from a removed/replaced mount or a loss of visibility.
    """
    now = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")
    next_active = dict(active)
    faults = []
    partial = False
    for item in events:
        device = item["target"]
        if item["kind"] != "filesystem_read_only" or device is None or device in next_active:
            continue
        evidence = lookup(device)
        if evidence is None:
            partial = True
            continue
        devnum, mounts = evidence
        ro = sorted(key for key, value in mounts.items() if value == "ro")
        if ro and len(next_active) < 32:
            next_active[device] = {"event_id": item["event_id"], "started_at": item["started_at"],
                                   "devnum": devnum, "mount_ids": ro}
        elif ro:
            partial = True
    for device, entry in list(next_active.items()):
        evidence = lookup(device)
        observation = dict(event_id=entry["event_id"], target=device, kind="error_remount_read_only",
                           started_at=entry["started_at"], ended_at=None,
                           observed_at=now, severity="error")
        if evidence is None or evidence[0] != entry["devnum"]:
            observation["status"] = "unknown"
            partial = True
        else:
            states = [evidence[1].get(key) for key in entry["mount_ids"]]
            if "ro" in states:
                observation["status"] = "active"
            elif states and all(state == "rw" for state in states):
                observation.update(status="resolved_observed", ended_observed_at=now)
                del next_active[device]
            else:
                observation["status"] = "unknown"
                partial = True
        faults.append(observation)
    return faults, next_active, "partial" if partial else "ok"


def deactivate(runtime=RUNTIME, persistent=PERSISTENT):
    for path in (runtime / "cursor.json", persistent / "activation.json"):
        try:
            if read_private(path) is not None:
                path.unlink()
        except (OSError, ValueError):
            return False
    return True


def acknowledge(value, runtime=RUNTIME):
    if not isinstance(value, dict) or value.get("boot") != BOOT.read_text().strip():
        raise ValueError("invalid checkpoint")
    cursor = value.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or not re.fullmatch(r"[!-~]{1,2048}", cursor)):
        raise ValueError("invalid cursor")
    write_private(runtime / "cursor.json", value)
