"""API contract tests: every endpoint's real response is validated against the OpenAPI schema."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from tests.conftest import COMPLETED, COMPLETED_MLP, FAILED, RRAM, RUNNING

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def openapi(client):
    return client.get("/openapi.json").json()


def validate_response(openapi: dict, path: str, method: str, response) -> None:
    """Validate a response body against the documented schema for its status code."""
    operation = openapi["paths"][path][method]
    spec = operation["responses"].get(str(response.status_code))
    assert spec is not None, f"{method.upper()} {path} returned undocumented status {response.status_code}"
    content = spec.get("content", {}).get("application/json")
    if content is None:
        return
    schema = {**content["schema"], "components": openapi["components"]}
    Draft202012Validator(schema).validate(response.json())


CASES = [
    ("get", "/health", "/health", 200),
    ("get", "/ready", "/ready", 200),
    ("get", "/capabilities", "/capabilities", 200),
    ("get", "/runs", "/runs", 200),
    ("get", "/runs/{run_id}", f"/runs/{COMPLETED}", 200),
    ("get", "/runs/{run_id}", "/runs/finfet_n-pcnn-20261218-143005-a1b2c3d", 404),
    ("get", "/runs/{run_id}/config", f"/runs/{COMPLETED}/config", 200),
    ("get", "/runs/{run_id}/loss", f"/runs/{COMPLETED}/loss", 200),
    ("get", "/runs/{run_id}/metrics", f"/runs/{COMPLETED}/metrics", 200),
    ("get", "/runs/{run_id}/physics", f"/runs/{COMPLETED}/physics", 200),
    ("get", "/runs/{run_id}/benchmark", f"/runs/{COMPLETED}/benchmark", 200),
    ("get", "/runs/{run_id}/simulation", f"/runs/{COMPLETED}/simulation", 200),
    ("get", "/runs/{run_id}/artifacts", f"/runs/{COMPLETED}/artifacts", 200),
    ("get", "/runs/{run_id}/table/{path}", f"/runs/{COMPLETED}/table/spice/dc.csv", 200),
    ("get", "/runs/{run_id}/replay", f"/runs/{COMPLETED}/replay", 200),
    ("get", "/runs/{run_id}/replay", f"/runs/{RUNNING}/replay", 409),
    ("get", "/templates", "/templates", 200),
    ("get", "/templates/{template_id}", "/templates/finfet_n", 200),
    ("get", "/templates/{template_id}", "/templates/unknown_tpl", 404),
    ("get", "/jobs", "/jobs", 200),
    ("get", "/jobs/{job_id}", "/jobs/900003", 200),
    ("get", "/jobs/{job_id}", "/jobs/123", 404),
    ("get", "/jobs/budget", "/jobs/budget", 200),
]


@pytest.mark.parametrize("method,template,url,status", CASES)
def test_endpoint_matches_contract(client, openapi, method, template, url, status):
    response = getattr(client, method)(url)
    assert response.status_code == status, response.text
    validate_response(openapi, template, method, response)
    assert response.headers["x-request-id"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_post_endpoints_match_contract(client, openapi):
    response = client.post("/runs/compare", json={"run_ids": [COMPLETED, COMPLETED_MLP]})
    assert response.status_code == 200
    validate_response(openapi, "/runs/compare", "post", response)

    response = client.post("/chat", json={"question": "Build a PCNN"})
    assert response.status_code == 503
    validate_response(openapi, "/chat", "post", response)

    response = client.post(f"/runs/{RUNNING}/cancel", json={"reason": "demo over"})
    assert response.status_code == 503  # no gateway configured
    validate_response(openapi, "/runs/{run_id}/cancel", "post", response)

    response = client.post("/experiments/validate", json={"config": {"template": "finfet_n", "model": "pcnn_hard"}})
    assert response.status_code == 200
    validate_response(openapi, "/experiments/validate", "post", response)


def test_artifact_download_streams_bytes(client, team):
    response = client.get(f"/runs/{COMPLETED}/artifacts/export/model.va")
    assert response.status_code == 200
    assert response.content == (team["runs_dir"] / COMPLETED / "export" / "model.va").read_bytes()
    assert response.headers["content-type"].startswith("text/plain")
    assert "attachment" in response.headers["content-disposition"]
    png = client.get(f"/runs/{COMPLETED}/artifacts/figures/loss.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"


def test_runs_pagination_sorting_filtering(client):
    page = client.get("/runs", params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 5 and len(page["items"]) == 2
    asc = client.get("/runs", params={"sort": "run_id", "order": "asc", "limit": 200}).json()["items"]
    assert [r["run_id"] for r in asc] == sorted(r["run_id"] for r in asc)
    only_failed = client.get("/runs", params={"status": "failed"}).json()
    assert [r["run_id"] for r in only_failed["items"]] == [FAILED]
    templ = client.get("/runs", params={"template": "rram_qs"}).json()
    assert [r["run_id"] for r in templ["items"]] == [RRAM]
    dated = client.get("/runs", params={"since": "2026-12-10T00:00:00Z"}).json()
    assert [r["run_id"] for r in dated["items"]] == [RUNNING]


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 1000}, {"offset": -1}, {"status": "bogus"}, {"template": "../x"}, {"order": "sideways"}]
)
def test_invalid_query_parameters(client, params):
    response = client.get("/runs", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"


def test_missing_optional_metrics_are_null_not_zero(client):
    body = client.get(f"/runs/{RUNNING}/benchmark").json()
    assert body["available"] is False and body["accuracy"] == []
    physics = client.get(f"/runs/{RUNNING}/physics").json()
    assert physics["available"] is False and physics["overall_status"] == "not_available"
    bench = client.get(f"/runs/{COMPLETED}/benchmark").json()
    cv = next(m for m in bench["accuracy"] if m["name"] == "cv_error")
    assert cv["value"] is None and cv["status"] == "not_available"


def test_corrupt_benchmark_returns_explicit_error(client):
    body = client.get(f"/runs/{FAILED}/benchmark").json()
    assert body["available"] is False and "unreadable" in body["error"]


def test_rram_does_not_get_finfet_fom(client):
    body = client.get(f"/runs/{RRAM}/benchmark").json()
    statuses = {m["name"]: m["status"] for m in body["figures_of_merit"]}
    assert statuses["vth_lin"] == "not_applicable" and statuses["dibl"] == "not_applicable"
    assert statuses["r_lrs"] == "available"


def test_fom_errors_and_provenance(client):
    body = client.get(f"/runs/{COMPLETED}/benchmark").json()
    fom = {m["name"]: m for m in body["figures_of_merit"]}
    assert fom["vth_lin"]["abs_error"] == pytest.approx(0.002)
    assert fom["vth_lin"]["rel_error"] is None  # relative error not meaningful for Vth
    assert fom["ion"]["rel_error"] == pytest.approx(0.025)
    assert fom["ss"]["provenance"]["artifact"] == "benchmark.json"
    assert fom["ss"]["provenance"]["key"] == "fom.ss"


def test_loss_progress_only_with_known_total(client):
    body = client.get(f"/runs/{RUNNING}/loss").json()
    assert body["current_epoch"] == 120 and body["total_epochs"] == 400
    assert body["progress"] == pytest.approx(0.3)
    assert body["skipped_lines"] == 1


def test_comparison_warns_about_unfair_runs(client):
    body = client.post("/runs/compare", json={"run_ids": [COMPLETED, COMPLETED_MLP]}).json()
    assert body["comparable"] is False
    text = " ".join(body["warnings"])
    assert "different datasets" in text and "protocols differ" in text and "FIXTURE" in text
    assert all(len(row["values"]) == 2 for row in body["rows"])


@pytest.mark.parametrize(
    "payload", [{"run_ids": [COMPLETED]}, {"run_ids": [COMPLETED, COMPLETED]}, {"run_ids": ["../x", COMPLETED]}, {"run_ids": [COMPLETED, RRAM], "x": 1}]
)
def test_comparison_input_validation(client, payload):
    assert client.post("/runs/compare", json=payload).status_code == 422


def test_replay_uses_recorded_events_only(client):
    body = client.get(f"/runs/{COMPLETED}/replay").json()
    assert body["label"] == "REPLAY — Previously completed experiment."
    assert body["tool_trace_available"] is True
    kinds = [e["kind"] for e in body["events"]]
    assert kinds[0] == "config" and "agent_tool" in kinds and "training" in kinds and "physics" in kinds
    tool_events = [e for e in body["events"] if e["kind"] == "agent_tool"]
    assert tool_events[0]["timestamp"].startswith("2026-12-01T11:58")
    submit = next(e for e in tool_events if e["payload"].get("tool") == "submit_training_job")
    assert "0123456789abcdef" not in json.dumps(submit)  # validation token redacted


def test_replay_without_trace_says_so(client):
    body = client.get(f"/runs/{COMPLETED_MLP}/replay").json()
    assert body["tool_trace_available"] is False
    assert any("No recorded agent tool trace" in n for n in body["notices"])
    assert not any(e["kind"] == "agent_tool" for e in body["events"])


def test_templates_report_real_status(client):
    items = {t["template_id"]: t for t in client.get("/templates").json()}
    assert items["finfet_n"]["status"] == "available" and items["finfet_n"]["has_card"]
    assert items["rram_qs"]["status"] == "incomplete"
    assert items["broken_tpl"]["status"] == "invalid"
    assert client.get("/templates/BAD!").status_code == 422


def test_templates_dir_missing(make_client, team):
    import shutil

    shutil.rmtree(team["templates_dir"])
    client = make_client()
    assert client.get("/templates").json() == []
    assert client.get("/ready").json()["components"]["device_templates"]["status"] == "unavailable"


def test_unknown_route_uses_error_envelope(client):
    body = client.get("/does-not-exist").json()
    assert body["error"]["code"] == "not_found" and body["error"]["request_id"]


def test_openapi_documents_mandatory_endpoints(openapi):
    required = {
        ("/health", "get"), ("/ready", "get"), ("/chat", "post"), ("/runs", "get"), ("/runs/{run_id}", "get"),
        ("/runs/{run_id}/metrics", "get"), ("/runs/{run_id}/config", "get"), ("/runs/{run_id}/loss", "get"),
        ("/runs/{run_id}/physics", "get"), ("/runs/{run_id}/benchmark", "get"), ("/runs/{run_id}/artifacts", "get"),
        ("/runs/{run_id}/artifacts/{path}", "get"), ("/templates", "get"), ("/templates/{template_id}", "get"),
        ("/jobs", "get"), ("/jobs/{job_id}", "get"), ("/runs/{run_id}/cancel", "post"), ("/runs/compare", "post"),
        ("/runs/{run_id}/replay", "get"), ("/capabilities", "get"),
    }
    documented = {(p, m) for p, ops in openapi["paths"].items() for m in ops}
    assert required <= documented


def test_committed_openapi_is_up_to_date(openapi):
    committed = ROOT / "docs" / "api" / "openapi.json"
    if not committed.exists():
        pytest.skip("run scripts/generate_openapi.py first")
    assert json.loads(committed.read_text(encoding="utf-8")) == openapi, "regenerate with scripts/generate_openapi.py"
