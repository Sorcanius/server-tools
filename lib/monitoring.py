"""Shared lightweight monitoring evaluation (no persistent state)."""
import math

LEVELS = ("warning", "error", "critical")


def violations(values, thresholds):
    result = []
    for metric, value in values.items():
        if value is None or metric not in thresholds:
            continue
        if not math.isfinite(value):
            raise ValueError("Non-finite measurement")
        for level in reversed(LEVELS):
            limit = thresholds[metric][level]
            if limit is not None and value >= limit:
                result.append({"metric": metric, "severity": level, "value": value})
                break
    return result


def category(problems, status):
    if problems:
        return max((p["severity"] for p in problems), key=LEVELS.index)
    return "info" if status == "ok" else "unknown"


def interval(value):
    if value and value.isascii() and value.isdecimal() and len(value) <= 5:
        seconds = int(value)
        if 1 <= seconds <= 86400:
            return seconds
    return None
