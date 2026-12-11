"""Rule-based health status from each machine's operating limits.

This is the week-1 baseline. In week 2 the Monitor agent adds statistical
anomaly detection (trends, stuck sensors) on top of these hard limits.
"""

from __future__ import annotations

LEVELS = ("normal", "warning", "critical")

# metric name -> (warn column, crit column) in the machines table
LIMIT_COLUMNS = {
    "temperature": ("temp_warn", "temp_crit"),
    "vibration": ("vib_warn", "vib_crit"),
    "current": ("current_warn", "current_crit"),
}


def metric_levels(reading: dict, machine: dict) -> dict[str, str]:
    levels: dict[str, str] = {}
    for metric, (warn_col, crit_col) in LIMIT_COLUMNS.items():
        value = reading.get(metric)
        if value is None:
            levels[metric] = "unknown"
        elif value >= machine[crit_col]:
            levels[metric] = "critical"
        elif value >= machine[warn_col]:
            levels[metric] = "warning"
        else:
            levels[metric] = "normal"
    return levels


def overall_status(levels: dict[str, str]) -> str:
    worst = 0
    for level in levels.values():
        if level in LEVELS:
            worst = max(worst, LEVELS.index(level))
    return LEVELS[worst]
