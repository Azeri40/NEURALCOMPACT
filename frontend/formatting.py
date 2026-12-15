"""Display formatting for scientific values. Missing values are never shown as 0."""

from __future__ import annotations

import math
from typing import Any

NOT_AVAILABLE = "Not available"
NOT_APPLICABLE = "Not applicable"
_SI = [(1e-15, "f"), (1e-12, "p"), (1e-9, "n"), (1e-6, "µ"), (1e-3, "m"), (1.0, ""), (1e3, "k"), (1e6, "M")]
SI_UNITS = {"A", "V", "s", "Ω", "F"}


def fmt_number(value: float | None, digits: int = 4) -> str:
    if value is None or not math.isfinite(value):
        return NOT_AVAILABLE
    if value == 0:
        return "0"
    if 1e-3 <= abs(value) < 1e5:
        return f"{value:.{digits}g}"
    return f"{value:.{max(digits - 1, 1)}e}"


def fmt_value(value: float | None, unit: str | None, digits: int = 4) -> str:
    """Engineering prefixes for SI units; fractions are rendered as percent (×100, labelled)."""
    if value is None or not math.isfinite(value):
        return NOT_AVAILABLE
    if unit == "fraction":
        return f"{value * 100:.{digits - 1}g} %"
    if unit in SI_UNITS and value != 0:
        for scale, prefix in reversed(_SI):
            if abs(value) >= scale:
                return f"{value / scale:.{digits}g} {prefix}{unit}"
        return f"{value:.{digits - 1}e} {unit}"
    if unit in (None, "", "ratio"):
        return fmt_number(value, digits)
    return f"{fmt_number(value, digits)} {unit}"


def fmt_metric(metric: dict[str, Any]) -> str:
    status = metric.get("status")
    if status == "not_applicable":
        return NOT_APPLICABLE
    return fmt_value(metric.get("value"), metric.get("unit"))


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return NOT_AVAILABLE
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m {secs:02d}s"


def fmt_dt(value: str | None) -> str:
    if not value:
        return NOT_AVAILABLE
    return value.replace("T", " ").split(".")[0].replace("+00:00", " UTC").replace("Z", " UTC")


STATUS_ICON = {
    "completed": ":material/check_circle:",
    "running": ":material/progress_activity:",
    "queued": ":material/schedule:",
    "pending": ":material/hourglass_empty:",
    "failed": ":material/error:",
    "cancelled": ":material/cancel:",
    "timeout": ":material/timer_off:",
    "out_of_memory": ":material/memory:",
    "unknown": ":material/help:",
}
STATUS_COLOR = {
    "completed": "green", "running": "blue", "queued": "orange", "pending": "gray", "failed": "red",
    "cancelled": "gray", "timeout": "red", "out_of_memory": "red", "unknown": "gray",
}
CHECK_BADGE = {"pass": ("PASS", "green"), "fail": ("FAIL", "red"), "not_available": ("Not available", "gray"), "not_applicable": ("N/A", "gray")}
