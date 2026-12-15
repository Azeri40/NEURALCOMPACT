"""Integration with the team's real modules (no stand-ins for teammates' code).

* Runs are produced by ``neuralcompact.pipeline.run_experiment`` (synthetic data source,
  a few CPU epochs, temporary directory) and read back through the CompactAI API.
* Chat goes through the real agent loop ``backend.app.agent.orchestrator.run_agent`` and
  its real tools; only the LLM client (``anthropic.Anthropic``) is replaced by a scripted
  stand-in, because no API key is available in tests.

The synthetic runs are smoke-test data for the integration, NOT scientific results.
"""

from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("torch")

from backend.app.adapters.agent import DirectAgent
from backend.app.main import create_app
from backend.app.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
EPOCHS = 30


@pytest.fixture(scope="module")
def team_runs(tmp_path_factory) -> dict[str, object]:
    from neuralcompact.pipeline import run_experiment

    runs_dir = tmp_path_factory.mktemp("team_runs")
    previous = os.environ.get("NC_RUNS_DIR")
    os.environ["NC_RUNS_DIR"] = str(runs_dir)
    try:
        finfet = run_experiment("finfet", train_overrides={"epochs": EPOCHS})
        rram = run_experiment("rram", train_overrides={"epochs": EPOCHS})
    finally:
        if previous is None:
            os.environ.pop("NC_RUNS_DIR", None)
        else:
            os.environ["NC_RUNS_DIR"] = previous
    assert finfet["status"] == "completed", finfet.get("error")
    assert rram["status"] == "completed", rram.get("error")
    return {"dir": runs_dir, "finfet": finfet["id"], "rram": rram["id"]}


def _client(runs_dir: Path, **kwargs) -> TestClient:
    settings = Settings(_env_file=None, RUNS_DIR=str(runs_dir), DEVICE_TEMPLATES_DIR=str(ROOT / "device_templates"))
    return TestClient(create_app(settings, **kwargs))


def _record(runs_dir: Path, run_id: str) -> dict:
    return json.loads((runs_dir / run_id / "run.json").read_text())


def _lookup(record: dict, key: str):
    """Follow a provenance key such as ``metrics.physics[2]`` or ``metrics.fit.x``."""
    value = record
    for part in key.replace("[", ".[").split("."):
        if not part:
            continue
        value = value[int(part[1:-1])] if part.startswith("[") else value[part]
    return value


def test_runs_listed_with_real_status_and_config(team_runs):
    client = _client(team_runs["dir"])
    items = {r["run_id"]: r for r in client.get("/runs").json()["items"]}
    assert set(items) == {team_runs["finfet"], team_runs["rram"]}
    finfet = items[team_runs["finfet"]]
    assert finfet["template"] == "finfet" and finfet["status"] == "completed"
    assert finfet["availability"]["benchmark"] and finfet["availability"]["verilog_a"]
    assert finfet["is_fixture"] is False
    config = client.get(f"/runs/{team_runs['finfet']}/config").json()
    assert config["available"] and config["config"]["training"]["epochs"] == EPOCHS
    assert config["provenance"]["artifact"] == "run.json"


def test_every_benchmark_value_is_traceable_to_run_json(team_runs):
    client = _client(team_runs["dir"])
    for key in ("finfet", "rram"):
        run_id = team_runs[key]
        record = _record(team_runs["dir"], run_id)
        body = client.get(f"/runs/{run_id}/benchmark").json()
        assert body["available"] and body["provenance"]["artifact"] == "run.json"
        shown = [m for m in body["accuracy"] + body["figures_of_merit"] if m["status"] == "available"]
        assert shown, "no values read from the team report"
        for metric in shown:
            source = _lookup(record, metric["provenance"]["key"])
            recorded = source["model"] if isinstance(source, dict) else source
            assert metric["value"] == pytest.approx(recorded, rel=0, abs=0), metric["name"]


def test_finfet_figures_of_merit_and_rram_not_applicable(team_runs):
    client = _client(team_runs["dir"])
    finfet = {m["name"]: m for m in client.get(f"/runs/{team_runs['finfet']}/benchmark").json()["figures_of_merit"]}
    record = _record(team_runs["dir"], team_runs["finfet"])["metrics"]["figures_of_merit"]
    for name, key in (("vth_lin", "vth_lin_V"), ("ss", "ss_mV_per_dec"), ("dibl", "dibl_mV_per_V"), ("ion_ioff", "ion_ioff")):
        recorded = record[key]["model"]
        if recorded is None:  # the team benchmark may yield NaN (stored as null) after few epochs
            assert finfet[name]["status"] == "not_available"
            continue
        assert finfet[name]["value"] == recorded
        assert finfet[name]["reference_value"] == record[key]["reference"]
        assert finfet[name]["provenance"]["key"] == f"metrics.figures_of_merit.{key}"
    rram = {m["name"]: m for m in client.get(f"/runs/{team_runs['rram']}/benchmark").json()["figures_of_merit"]}
    assert rram["vth_lin"]["status"] == "not_applicable" and rram["vth_lin"]["value"] is None


def test_physics_rows_match_recorded_checks(team_runs):
    client = _client(team_runs["dir"])
    record = _record(team_runs["dir"], team_runs["finfet"])["metrics"]["physics"]
    body = client.get(f"/runs/{team_runs['finfet']}/physics").json()
    assert body["available"] and len(body["checks"]) == len(record)
    for row, recorded in zip(body["checks"], record, strict=True):
        assert row["status"] == ("pass" if recorded["passed"] else "fail")
        assert row["provenance"]["artifact"] == "run.json"
    labels = [row["label"] for row in body["checks"]]
    assert "Derivative smoothness (along vgs)" in labels and "Charge conservation" in labels


def test_loss_history_simulation_and_replay(team_runs):
    client = _client(team_runs["dir"])
    run_id = team_runs["finfet"]
    loss = client.get(f"/runs/{run_id}/loss").json()
    history = _record(team_runs["dir"], run_id)["training"]["history"]
    assert loss["available"] and [p["epoch"] for p in loss["points"]] == [h["epoch"] for h in history]
    assert loss["total_epochs"] == EPOCHS and loss["progress"] == 1.0  # last index EPOCHS-1 is 0-based
    sim = client.get(f"/runs/{run_id}/simulation").json()
    assert sim["verilog_a_path"] == "model.va"
    va = client.get(f"/runs/{run_id}/artifacts/model.va")
    assert va.status_code == 200 and b"module nc_finfet" in va.content
    assert client.get(f"/runs/{run_id}/artifacts/model.json").status_code == 200
    replay = client.get(f"/runs/{run_id}/replay").json()
    assert replay["run_id"] == run_id and replay["events"]


def test_templates_from_team_registry(team_runs):
    client = _client(team_runs["dir"])
    body = client.get("/templates").json()
    items = {t["template_id"]: t for t in (body["items"] if isinstance(body, dict) else body)}
    assert items["finfet"]["status"] == "available" and "ngspice" in items["finfet"]["data_sources"]
    assert "_template" not in items


# ---------------------------------------------------------------------------
# Real agent loop with a scripted LLM client
# ---------------------------------------------------------------------------
def _scripted_anthropic(run_id: str, answer: str) -> types.ModuleType:
    """A stand-in for the ``anthropic`` package: first a get_run tool call, then ``answer``."""

    def block(**kw):
        return types.SimpleNamespace(**kw)

    class Messages:
        def __init__(self):
            self.calls = 0

        def create(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                content = [block(type="tool_use", id="toolu_1", name="get_run", input={"run_id": run_id})]
                return types.SimpleNamespace(stop_reason="tool_use", content=content)
            return types.SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text=answer)])

    class Client:
        def __init__(self, *args, **kwargs):
            self.beta = types.SimpleNamespace(messages=Messages())

    return types.SimpleNamespace(Anthropic=Client)


@pytest.fixture()
def team_agent(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder-not-a-key")

    def factory(fake_module, runs_dir):
        monkeypatch.setenv("NC_RUNS_DIR", str(runs_dir))
        monkeypatch.setitem(sys.modules, "anthropic", fake_module)
        monkeypatch.delitem(sys.modules, "backend.app.agent.orchestrator", raising=False)
        return DirectAgent(30, "backend.app.agent.orchestrator", ("ANTHROPIC_API_KEY",))

    return factory


def test_chat_through_real_agent_loop_is_grounded(team_runs, team_agent):
    run_id = team_runs["finfet"]
    ratio = _record(team_runs["dir"], run_id)["metrics"]["figures_of_merit"]["ion_ioff"]["model"]
    agent = team_agent(_scripted_anthropic(run_id, f"The model Ion/Ioff is {ratio} (run {run_id})."), team_runs["dir"])
    client = _client(team_runs["dir"], agent=agent)
    body = client.post("/chat", json={"question": "What is Ion/Ioff of the latest FinFET run?"}).json()
    assert body["status"] == "completed"
    assert body["run_ids"] == [run_id]
    assert [step["tool"] for step in body["tool_trace"]] == ["get_run"]
    assert body["answer_trust"] == "grounded", body.get("grounding")
    card = body["result_cards"][0]
    assert card["run_id"] == run_id


def test_fabricated_number_from_real_agent_loop_is_unverified(team_runs, team_agent):
    run_id = team_runs["finfet"]
    agent = team_agent(_scripted_anthropic(run_id, f"Vth is 0.4321 V (run {run_id})."), team_runs["dir"])
    client = _client(team_runs["dir"], agent=agent)
    body = client.post("/chat", json={"question": "What is Vth?"}).json()
    assert body["answer_trust"] != "grounded"
    assert "0.4321" in json.dumps(body["grounding"])


def test_team_agent_without_api_key_is_unavailable(team_runs, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    agent = DirectAgent(5, "backend.app.agent.orchestrator", ("ANTHROPIC_API_KEY",))
    client = _client(team_runs["dir"], agent=agent)
    response = client.post("/chat", json={"question": "hello"})
    assert response.status_code == 503
    assert "Agent unavailable" in response.json()["error"]["message"]


def test_summary_labels_come_from_run_json(team_runs):
    client = _client(team_runs["dir"])
    detail = client.get(f"/runs/{team_runs['finfet']}").json()
    assert detail["status_source"] == "run.json"
    assert detail["config_source"] == "run.json"
    physics = client.get(f"/runs/{team_runs['finfet']}/physics").json()
    assert physics["checks"][0]["label"] == "Zero current at zero bias"
