"""DirectGateway contract tests against a TEST DOUBLE of Ruslan's ``slurm.gateway``.

The fake modules below implement only the interface named in PDF §8.5 item 11;
they never run Slurm. Real-module verification is pending (docs/ali/implementation_status.md).
"""

from __future__ import annotations

import sqlite3
import sys
import types

import pytest

from backend.app.adapters.job_gateway import (
    DirectGateway,
    JobsDbReader,
    JobsDbUnavailable,
    build_gateway,
)
from backend.app.exceptions import GatewayRejectedError, GatewayUnavailableError
from tests.conftest import RUNNING


class FakeGateway:
    def __init__(self, db_path):
        self.db_path = db_path
        self.cancelled: list[tuple] = []
        self.submitted: list[dict] = []

    def cancel(self, job_id, requester):
        if requester != "ah":
            raise PermissionError("not your job")
        self.cancelled.append((job_id, requester))
        return True

    def submit(self, spec):
        if spec["validation_token"] == "val-bad":
            raise ValueError("budget exhausted")
        self.submitted.append(spec)
        return types.SimpleNamespace(job_id="900099", run_id="finfet_n-pcnn_hard-20261215-010000-1234567")

    def budget_remaining_minutes(self):
        return 4321

    def open_jobs(self):
        return 3

    def log_tail(self, job_id, n):
        return [f"line {i} token=abcdefabcdefabcdef" for i in range(n + 5)]


@pytest.fixture()
def fake_slurm(monkeypatch):
    module = types.ModuleType("slurm.gateway")
    holder = {}

    def get_gateway(db_path):
        holder["gw"] = FakeGateway(db_path)
        return holder["gw"]

    module.get_gateway = get_gateway
    package = types.ModuleType("slurm")
    package.gateway = module
    monkeypatch.setitem(sys.modules, "slurm", package)
    monkeypatch.setitem(sys.modules, "slurm.gateway", module)
    return holder


def test_build_gateway_modes(tmp_path):
    assert build_gateway("disabled", tmp_path / "j.db").mode == "disabled"
    assert build_gateway("direct", tmp_path / "j.db").mode == "direct"


def test_missing_module_is_unavailable_not_fail_open(tmp_path):
    gw = DirectGateway(tmp_path / "jobs.db", module_name="no_such_module_for_compactai")
    assert gw.is_available() is False
    assert gw.budget().available is False
    assert gw.log_tail("1") is None
    with pytest.raises(GatewayUnavailableError):
        gw.cancel("1", "ah", "test")
    with pytest.raises(GatewayUnavailableError):
        gw.submit({}, "val-0000000000000000", "ah")


def test_direct_gateway_calls_inspected_signatures(fake_slurm, tmp_path):
    gw = DirectGateway(tmp_path / "jobs.db")
    assert gw.is_available()
    assert fake_slurm["gw"].db_path == tmp_path / "jobs.db"
    assert gw.cancel("900003", "ah", "wrong config") is True
    assert fake_slurm["gw"].cancelled == [("900003", "ah")]
    with pytest.raises(GatewayRejectedError):
        gw.cancel("900003", "pi", "not mine")
    budget = gw.budget()
    assert budget.available and budget.remaining_minutes == 4321 and budget.open_jobs == 3
    tail = gw.log_tail("900003", 10)
    assert len(tail) <= 50
    record = gw.submit({"template": "finfet_n"}, "val-0123456789abcdef", "ah")
    assert record["job_id"] == "900099"
    assert fake_slurm["gw"].submitted[0]["owner"] == "ah"
    with pytest.raises(GatewayRejectedError, match="budget exhausted"):
        gw.submit({}, "val-bad", "ah")


def test_gateway_without_budget_function(monkeypatch, tmp_path):
    module = types.ModuleType("slurm.gateway")

    class Gateway:
        def __init__(self, jobs_db):
            pass

        def submit(self, spec):
            return {"no_job_id": True}

    module.Gateway = Gateway
    monkeypatch.setitem(sys.modules, "slurm.gateway", module)
    gw = DirectGateway(tmp_path / "jobs.db")
    assert gw.budget().available is False
    assert gw.log_tail("1") is None
    with pytest.raises(GatewayRejectedError, match="no job id"):
        gw.submit({}, "val-0123456789abcdef", "ah")


def test_failing_budget_query_reported(monkeypatch, tmp_path):
    module = types.ModuleType("slurm.gateway")

    class Gateway:
        def budget_remaining_minutes(self):
            raise RuntimeError("sacct down")

    module.Gateway = Gateway
    monkeypatch.setitem(sys.modules, "slurm.gateway", module)
    status = DirectGateway(tmp_path / "jobs.db").budget()
    assert status.available is False and "RuntimeError" in status.message


def test_validate_uses_tool_registry_when_present(monkeypatch, tmp_path):
    gw = DirectGateway(tmp_path / "jobs.db")
    monkeypatch.delitem(sys.modules, "tools.registry", raising=False)
    monkeypatch.setitem(sys.modules, "tools", types.ModuleType("tools"))
    assert gw.validate({"template": "x"}) is None  # tools.registry not importable
    registry = types.ModuleType("tools.registry")
    registry.call = lambda name, cfg: {"valid": name == "validate_experiment_config", "normalized_config": cfg, "errors": []}
    monkeypatch.setitem(sys.modules, "tools.registry", registry)
    assert gw.validate({"template": "x"})["valid"] is True


def test_api_cancel_and_budget_through_direct_gateway(fake_slurm, make_client, team):
    client = make_client(gateway=DirectGateway(team["jobs_db"]))
    response = client.post(f"/runs/{RUNNING}/cancel", json={"reason": "wrong sweep config"})
    assert response.status_code == 200, response.text
    assert fake_slurm["gw"].cancelled == [("900003", "ah")]
    assert client.get("/jobs/budget").json()["remaining_minutes"] == 4321


def test_jobs_db_reader_errors(tmp_path):
    missing = JobsDbReader(tmp_path / "missing.db")
    with pytest.raises(JobsDbUnavailable):
        missing.rows()
    bad = tmp_path / "bad.db"
    conn = sqlite3.connect(bad)
    conn.execute("CREATE TABLE unrelated (x INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(JobsDbUnavailable):
        JobsDbReader(bad).rows()


def test_jobs_db_reader_is_read_only(team):
    reader = JobsDbReader(team["jobs_db"])
    rows = reader.rows()
    assert any(r.get("run_id") == RUNNING for r in rows) or rows
    conn = reader._connect()
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM jobs")
    conn.close()
