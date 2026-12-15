"""DoD (PDF §8.2 item 15): no hardcoded or mock scientific numbers in the UI.

An automated version of the "grep check": every non-integer numeric literal in
frontend/ must be a reviewed presentation constant (layout, opacity, SI prefix,
timeouts). A new literal such as ``66.9`` (an SS value) fails this test.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

ALLOWED_FLOATS = {
    "charts/__init__.py": {0.3, 0.5, 1.0},  # annotation position, centred empty-state text, legend anchor
    "charts/comparison.py": {0.35},  # bar gap
    "charts/iv_curves.py": {0.18, 0.7, 1.0, 2.5},  # opacity steps, line width
    "charts/physics.py": {0.4},  # note position
    "charts/spice.py": {0.3},  # bar gap
    "formatting.py": {1e-15, 1e-12, 1e-09, 1e-06, 0.001, 1.0, 1000.0, 100000.0, 1000000.0},  # SI prefixes / thresholds
    "settings.py": {1.0, 2.0, 5.0, 10.0, 60.0, 120.0, 150.0, 900.0},  # polling and timeout bounds (seconds)
}
SCIENTIFIC_WORDS = re.compile(r"\b(rmse|mae|nrmse|vth|dibl|ion|ioff|ss|loss|accuracy|convergence)\b\s*[=:]\s*[0-9]", re.IGNORECASE)


def test_only_reviewed_float_literals_in_frontend():
    unexpected = {}
    for path in FRONTEND.rglob("*.py"):
        rel = path.relative_to(FRONTEND).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        floats = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, float)}
        extra = floats - ALLOWED_FLOATS.get(rel, set())
        if extra:
            unexpected[rel] = sorted(extra)
    assert unexpected == {}, f"Unreviewed numeric literals (possible hardcoded metrics): {unexpected}"


def test_no_metric_assignments_in_strings():
    offenders = []
    for path in FRONTEND.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and SCIENTIFIC_WORDS.search(node.value):
                offenders.append((path.name, node.value[:60]))
    assert offenders == []


def test_frontend_reads_data_only_through_the_api():
    """No mock files, no direct filesystem reads, no backend imports: every value comes via ApiClient."""
    for path in FRONTEND.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = getattr(node, "module", None) or ""
                names = [a.name for a in node.names]
                assert not module.startswith("backend") and not any(n.startswith("backend") for n in names), path
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else "")
                assert name not in {"open", "read_text", "read_bytes", "loads"} or path.name == "settings.py", (path, name)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "mocks/" not in node.value, path
