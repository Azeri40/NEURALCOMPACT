import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from backend.app.agent.orchestrator import ungrounded_numbers  # noqa: E402
from backend.app.main import app  # noqa: E402

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_templates_listed():
    names = {t["name"] for t in client.get("/api/templates").json()}
    assert {"finfet", "rram"} <= names


def test_template_detail_and_404():
    assert client.get("/api/templates/finfet").json()["summary"]["name"] == "finfet"
    assert client.get("/api/templates/nope").status_code == 404


def test_run_not_found_and_traversal(monkeypatch, tmp_path):
    monkeypatch.setenv("NC_RUNS_DIR", str(tmp_path))
    assert client.get("/api/runs/does-not-exist").status_code == 404
    assert client.get("/api/runs/..%2F..%2Fetc").status_code == 404


def test_chat_requires_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert client.post("/api/agent/chat", json={"message": "hi"}).status_code == 503


def test_ungrounded_number_detection():
    tool_out = ['{"vth_lin_V": 0.21121587, "ss_mV_per_dec": 77.5001}']
    ok = "Vth is 0.2112 V and SS is 77.5 mV/dec (run 20261129-071105-eb69d2)."
    bad = "Vth is 0.35 V."
    assert ungrounded_numbers(ok, tool_out) == []
    assert ungrounded_numbers(bad, tool_out) == ["0.35"]
