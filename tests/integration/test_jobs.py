"""Job ledger reading, state mapping, budget and authorised cancellation."""

from __future__ import annotations

import sqlite3

import pytest

from backend.app.adapters.job_gateway import DirectGateway, JobsDbReader
from backend.app.schemas import BudgetStatus
from tests.conftest import COMPLETED, FAILED, RUNNING


class FakeGateway:
    """Labelled test double of Ruslan's Gateway: records calls, applies its own owner rule."""

    mode = "direct"

    def __init__(self, budget_minutes=1234.0, refuse=False):
        self.cancelled = []
        self.budget_minutes = budget_minutes
        self.refuse = refuse

    def is_available(self):
        return True

    def cancel(self, job_id, requester, reason):
        if self.refuse:
            from backend.app.exceptions import GatewayRejectedError

            raise GatewayRejectedError("not your job")
        self.cancelled.append((job_id, requester, reason))
        return True

    def budget(self):
        if self.budget_minutes is None:
            return BudgetStatus(available=True, remaining_minutes=0.0, open_jobs=8, max_open_jobs=8, source="fake")
        return BudgetStatus(available=True, remaining_minutes=self.budget_minutes, open_jobs=2, max_open_jobs=8, source="fake")

    def log_tail(self, job_id, n_lines=50):
        return ["epoch 120 loss 0.01", "token=abcdef0123456789 leaked"]

    def submit(self, normalized_config, validation_token, requester):
        return {"job_id": "900010", "run_id": "finfet_n-pcnn-20261215-100000-abc1234"}

    def validate(self, config):
        return {"valid": True, "errors": [], "normalized_config": config, "validation_token": "val-0123456789abcdef"}


def test_list_jobs_maps_states_and_reasons(client):
    items = {j["job_id"]: j for j in client.get("/jobs").json()["items"]}
    assert items["900003"]["state"] == "running" and items["900003"]["is_active"]
    assert items["900004"]["state"] == "queued"
    assert "slice of this type" in items["900004"]["reason_explanation"]
    assert items["900005"]["state"] == "failed"
    assert items["900006"]["state"] == "timeout"
    assert items["900001"]["duration_s"] == pytest.approx(41.5 * 60)


def test_job_filters(client):
    assert [j["job_id"] for j in client.get("/jobs", params={"active": True}).json()["items"]] == ["900004", "900003"]
    assert [j["job_id"] for j in client.get("/jobs", params={"run_id": FAILED}).json()["items"]] == ["900005"]
    assert client.get("/jobs", params={"state": "timeout"}).json()["total"] == 1


def test_job_detail_progress_from_metrics(client):
    body = client.get("/jobs/900003").json()
    assert body["progress"]["current_epoch"] == 120 and body["progress"]["total_epochs"] == 400
    assert body["requested_resources"]["cpus"] == 4
    assert body["cancellable"] is False and "Gateway" in body["cancel_blocked_reason"]


def test_gateway_unavailable_when_ledger_missing(make_client, team):
    team["jobs_db"].unlink()
    client = make_client()
    response = client.get("/jobs")
    assert response.status_code == 503 and response.json()["error"]["code"] == "gateway_unavailable"
    assert client.get("/runs").status_code == 200


def test_ledger_is_opened_read_only(team):
    reader = JobsDbReader(team["jobs_db"])
    conn = reader._connect()
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM jobs")
    conn.close()


def test_schema_inspection_with_different_column_names(tmp_path):
    db = tmp_path / "jobs.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE gateway_jobs (slurm_job_id INTEGER, status TEXT, run TEXT, submit_time REAL)")
    conn.execute("INSERT INTO gateway_jobs VALUES (42, 'OUT_OF_MEMORY', 'r1', 1765000000)")
    conn.commit()
    conn.close()
    rows = JobsDbReader(db).rows()
    assert rows == [{"job_id": "42", "state": "OUT_OF_MEMORY", "run_id": "r1", "submitted_at": 1765000000}]


def test_unrecognised_ledger(tmp_path, make_client):
    db = tmp_path / "jobs.db"
    sqlite3.connect(db).execute("CREATE TABLE other (x INTEGER)").connection.commit()
    from backend.app.adapters.job_gateway import JobsDbUnavailable

    with pytest.raises(JobsDbUnavailable):
        JobsDbReader(db).rows()


def test_cancel_own_active_job(make_client):
    gateway = FakeGateway()
    client = make_client(gateway=gateway)
    response = client.post(f"/runs/{RUNNING}/cancel", json={"reason": "demo finished"})
    assert response.status_code == 200 and response.json()["cancelled"] is True
    assert gateway.cancelled == [("900003", "ah", "demo finished")]


def test_cancel_teammates_job_refused(make_client):
    gateway = FakeGateway()
    client = make_client(gateway=gateway, LOCAL_USER="rs")
    response = client.post(f"/runs/{RUNNING}/cancel", json={"reason": "please stop"})
    assert response.status_code == 403
    assert gateway.cancelled == []


def test_cancel_finished_or_unknown(make_client):
    client = make_client(gateway=FakeGateway())
    assert client.post(f"/runs/{COMPLETED}/cancel", json={"reason": "stop it"}).status_code == 409
    assert client.post("/runs/no-jobs-run/cancel", json={"reason": "stop it"}).status_code == 404
    assert client.post(f"/runs/{RUNNING}/cancel", json={"reason": "stop it", "job_id": "900005"}).status_code == 422


def test_gateway_refusal_is_reported(make_client):
    response = make_client(gateway=FakeGateway(refuse=True)).post(f"/runs/{RUNNING}/cancel", json={"reason": "stop it"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "gateway_rejected"


def test_budget_and_log_tail_from_gateway(make_client):
    client = make_client(gateway=FakeGateway())
    assert client.get("/jobs/budget").json()["remaining_minutes"] == 1234.0
    detail = client.get("/jobs/900003").json()
    assert detail["cancellable"] is True
    assert "abcdef0123456789" not in " ".join(detail["log_tail"])


def test_budget_exhausted_reported(make_client):
    body = make_client(gateway=FakeGateway(budget_minutes=None)).get("/jobs/budget").json()
    assert body["remaining_minutes"] == 0.0 and body["open_jobs"] == 8


def test_budget_unavailable_without_gateway(client):
    body = client.get("/jobs/budget").json()
    assert body["available"] is False and body["remaining_minutes"] is None


def test_structured_submission_requires_confirmation(make_client):
    client = make_client(gateway=FakeGateway())
    validated = client.post("/experiments/validate", json={"config": {"template": "finfet_n", "model": "pcnn_hard"}}).json()
    assert validated["valid"] and validated["validation_token"] == "val-0123456789abcdef"
    payload = {"normalized_config": validated["normalized_config"], "validation_token": validated["validation_token"]}
    assert client.post("/experiments/submit", json=payload).status_code == 422
    ok = client.post("/experiments/submit", json={**payload, "confirm_gpu_submission": True})
    assert ok.status_code == 200 and ok.json()["job_id"] == "900010"


def test_validation_without_gateway_gives_no_token(client):
    body = client.post("/experiments/validate", json={"config": {"template": "finfet_n", "model": "pcnn_hard", "epochs": 99999}}).json()
    assert body["valid"] is False and any("epochs" in e for e in body["errors"])
    body = client.post("/experiments/validate", json={"config": {"template": "finfet_n", "model": "pcnn_hard"}}).json()
    assert body["valid"] and body["validation_token"] is None and body["schema_source"] == "compat"
    submit = client.post("/experiments/submit", json={"normalized_config": {}, "validation_token": "val-0123456789abcdef", "confirm_gpu_submission": True})
    assert submit.status_code == 503


def test_direct_gateway_without_module_is_unavailable(team):
    gateway = DirectGateway(team["jobs_db"], module_name="no_such_gateway_module")
    assert gateway.is_available() is False
    assert gateway.budget().available is False
    assert gateway.log_tail("1") is None
