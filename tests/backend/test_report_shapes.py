"""Alternative report shapes accepted by MetricsService (until teammates' schemas are final).

Each test writes a tiny run folder in tmp_path; nothing touches a real runs/ directory.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.services.metrics_service import MetricsService, _status_from
from backend.app.storage import RunStore

RUN = "finfet_n-pcnn_hard-20261210-100000-abcdef1"
RRAM = "rram_qs-pcnn_hard-20261210-100000-abcdef2"


def make_run(root: Path, run_id: str, files: dict[str, object]) -> None:
    run = root / run_id
    run.mkdir(parents=True)
    (run / "meta.json").write_text(json.dumps({"run_id": run_id, "status": "completed"}), encoding="utf-8")
    for rel, content in files.items():
        path = run / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def service(root: Path) -> MetricsService:
    return MetricsService(RunStore(root, cache_ttl_s=0))


def by_name(metrics):
    return {m.name: m for m in metrics}


def test_fom_per_metric_shape_and_relative_error_rules(tmp_path):
    make_run(tmp_path, RUN, {"benchmark.json": {
        "reference_model": "BSIM-CMG",
        "accuracy": {"rmse": {"value": 1e-6, "unit": "A"}, "custom_metric": 3.0},
        "fom": {"vth_lin": {"predicted": 0.31, "reference": 0.30, "unit": "V"}, "ss": {"predicted": 66.0, "reference": 64.0}, "ion": 1e-4},
    }})
    bench = service(tmp_path).benchmark(RUN)
    fom = by_name(bench.figures_of_merit)
    assert fom["vth_lin"].abs_error == pytest.approx(0.01)
    assert fom["vth_lin"].rel_error is None  # not meaningful for a voltage
    assert fom["ss"].rel_error == pytest.approx(2 / 64)
    assert fom["ion"].value == 1e-4 and fom["ion"].reference_value is None
    assert fom["dibl"].status == "not_available" and fom["dibl"].value is None
    acc = by_name(bench.accuracy)
    assert acc["rmse"].value == 1e-6 and acc["rmse"].provenance.key.endswith("rmse")


def test_rram_marks_finfet_fom_not_applicable(tmp_path):
    make_run(tmp_path, RRAM, {"benchmark.json": {"device_family": "rram", "fom": {"r_lrs": 1e3}}})
    bench = service(tmp_path).benchmark(RRAM)
    names = {m.name: m for m in bench.figures_of_merit}
    assert "vth_lin" not in names or names["vth_lin"].status == "not_applicable"


@pytest.mark.parametrize("content", ["[1, 2, 3]", "{not json"])
def test_benchmark_not_object_or_corrupt(tmp_path, content):
    make_run(tmp_path, RUN, {"benchmark.json": content})
    bench = service(tmp_path).benchmark(RUN)
    assert bench.available is False and bench.error


def test_physics_list_shape_with_string_status(tmp_path):
    make_run(tmp_path, RUN, {"physics_report.json": {"checks": [
        {"name": "zero_current", "passed": "PASS", "value": 1e-16, "tolerance": 1e-12},
        {"name": "passivity", "status": "violation", "measured": 0.2, "threshold": 0.0, "message": "negative conductance"},
        {"name": "charge_conservation", "applicable": False},
        "garbage",
    ]}})
    phys = service(tmp_path).physics(RUN)
    rows = {r.name: r for r in phys.checks}
    assert rows["zero_current"].status == "pass"
    assert rows["passivity"].status == "fail" and rows["passivity"].explanation == "negative conductance"
    assert rows["charge_conservation"].status == "not_applicable"
    assert phys.overall_status == "fail"  # derived, since no overall flag


def test_physics_top_level_dict_shape_and_overall_flag(tmp_path):
    make_run(tmp_path, RUN, {"physics_report.json": {"overall_pass": True, "smoothness": {"ok": True, "value": 0.01}}})
    phys = service(tmp_path).physics(RUN)
    assert phys.overall_status == "pass" and phys.checks[0].provenance.key == "smoothness"


def test_physics_missing_and_not_object(tmp_path):
    make_run(tmp_path, RUN, {"physics_report.json": "[]"})
    assert service(tmp_path).physics(RUN).available is False
    make_run(tmp_path, RRAM, {})
    phys = service(tmp_path).physics(RRAM)
    assert phys.available is False and phys.error is None


def test_simulation_errors_are_reported_not_hidden(tmp_path):
    make_run(tmp_path, RUN, {"export/export_report.json": "[]", "spice/spice_report.json": {"no_circuits": True}})
    sim = service(tmp_path).simulation(RUN)
    assert "export_report.json is not a JSON object." in sim.errors
    assert any("no 'circuits'" in e for e in sim.errors)
    assert sim.spice_rows == [] and sim.verilog_a_path is None


def test_simulation_corrupt_spice_report(tmp_path):
    make_run(tmp_path, RUN, {"spice/spice_report.json": "{broken", "export/model.va": "module x; endmodule"})
    sim = service(tmp_path).simulation(RUN)
    assert sim.errors and sim.verilog_a_path == "export/model.va"


@pytest.mark.parametrize(("raw", "expected"), [
    (True, "pass"), (False, "fail"), ("ok", "pass"), ("FAILED", "fail"), ("n/a", "not_applicable"), ("maybe", None), (1, None),
])
def test_status_parsing(raw, expected):
    assert _status_from(raw) == expected
