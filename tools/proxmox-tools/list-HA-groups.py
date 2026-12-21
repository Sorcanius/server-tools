#!/usr/bin/env python3

import json
import subprocess

def api(path, *args):
    return json.loads(subprocess.check_output(
        ["pvesh", "get", path, *args,
         "--output-format", "json"],
        text=True
    ))

resources = api("/cluster/ha/resources")
guests = api("/cluster/resources", "--type", "vm")
rules = api("/cluster/ha/rules")

guest_map = {
    f"{'ct' if g['type'] == 'lxc' else 'vm'}:{g['vmid']}": g
    for g in guests
    if g.get("type") in ("lxc", "qemu")
}

rows = []

for r in resources:
    sid = r["sid"]
    g = guest_map.get(sid, {})

    node_rules = []
    resource_rules = []
    rule_comments = []

    for rule in rules:
        members = rule.get("resources", "").split(",")

        if sid not in members:
            continue

        name = rule.get("rule", rule.get("id", "?"))

        comment = " ".join(
            (rule.get("comment") or "").split()
        )

        if comment and comment not in rule_comments:
            rule_comments.append(comment)

        if rule.get("disable", 0):
            name += " (disabled)"

        if rule.get("type") == "node-affinity":
            nodes = rule.get("nodes", "")
            strict = "strict" if rule.get("strict") else "soft"
            node_rules.append(f"{name}: {nodes} ({strict})")

        elif rule.get("type") == "resource-affinity":
            affinity = rule.get("affinity", "?")
            resource_rules.append(f"{name} ({affinity})")

    rows.append([
        sid,
        g.get("name", "-"),
        g.get("node", "-"),
        g.get("status", "-"),
        r.get("state", "-"),
        r.get("group", "-"),
        "; ".join(rule_comments) or "-",
        "; ".join(node_rules) or "-",
        "; ".join(resource_rules) or "-"
    ])

rows.sort(key=lambda r: int(r[0].split(":")[1]))

headers = [
    "HA-ID",
    "Name",
    "Aktueller Node",
    "Status",
    "HA-Soll",
    "HA-Gruppe",
    "Regelkommentar",
    "Knotenaffinitaet",
    "Ressourcenaffinitaet"
]

widths = [
    max(len(str(row[i])) for row in [headers] + rows)
    for i in range(len(headers))
]

def print_row(row):
    print(" | ".join(
        str(v).ljust(w) for v, w in zip(row, widths)
    ))

print_row(headers)
print("-+-".join("-" * w for w in widths))

for row in rows:
    print_row(row)

print(f"\nHA-Ressourcen insgesamt: {len(rows)}")
