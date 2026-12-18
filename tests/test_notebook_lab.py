"""Exercise Fizi's upload boundary without needing Ollama or starting a training job."""

import pytest
from fastapi.testclient import TestClient

from backend.lab import app as lab
from backend.lab import jobs
from backend.lab.catalog import FILES, normalize, notebook

# The notebooks over 1 MB and the dataset CSVs are kept out of git (repo size and data rules),
# so these tests only run in a full local copy of the project archive.
pytestmark = pytest.mark.skipif(
    not all(notebook(k).exists() and FILES[k] for k in FILES),
    reason="device notebooks and datasets/ CSVs are not in the repo",
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "CHAT", tmp_path / "chat")
    monkeypatch.setattr(lab, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(jobs, "RUNS", tmp_path / "runs")
    return TestClient(lab.app, headers={"X-Fizi-Client": "test-client-123456789"})


@pytest.mark.parametrize("key", FILES)
def test_catalog(client, key):
    root = f"/api/lab/templates/{key}/"
    assert client.get(root + notebook(key).name).content == notebook(key).read_bytes()
    assert client.get(root + "architecture").content.startswith(b"\x89PNG")
    assert client.get(root + "code").json()
    for p in FILES[key]:
        assert normalize(p.read_text())[0:2] == (key, p.name)
    assert client.get(root + "worker.log").status_code == 404


def test_bad_data():
    for text in ("", "foo,bar\n1,2", "I,V,W\nnan,0,5e-9", "I,V,W\n1,0,5e-9"):
        with pytest.raises(ValueError):
            normalize(text)


def test_chat_tool_and_isolation(client, monkeypatch):
    cid = client.post(lab.BASE, json={}).json()["id"]
    url = f"{lab.BASE}/{cid}"
    assert client.get(url, headers={"X-Fizi-Client": "different-owner-1234"}).status_code == 404
    assert (
        client.post(
            url + "/messages", json={}, headers={"origin": "https://example.org"}
        ).status_code
        == 403
    )
    source = FILES["reram"][0]
    before = source.read_bytes()
    payload = {
        "content": "Retrain",
        "files": [{"name": "../different.txt", "data": source.read_text().replace(",", "\t")}],
    }
    assert client.post(url + "/messages", json={**payload, "device": "gaa"}).status_code == 422

    async def model(messages, tools):
        assert tools[0]["function"]["name"] == "retrain_notebook"
        assert payload["files"][0]["data"] not in str(messages)
        return {"tool_calls": [{"function": {"name": "retrain_notebook", "arguments": {}}}]}

    def train(record):
        assert record["inputs"][0]["source"] == "upload"
        assert (lab.RUNS / record["id"] / "datasets/reram" / source.name).exists()
        return dict(record, status="complete", metrics={"r2": 0.91}, seconds=1)

    monkeypatch.setattr(lab, "gemma", model)
    monkeypatch.setattr(lab, "train", train)
    answer = client.post(url + "/messages", json=payload).text
    assert "event: tool" in answer and "0.91" in answer and "event: done" in answer
    assert source.read_bytes() == before
    assert client.get(url).json()["conversation"]["message_count"] == 2
    assert client.delete(url).is_success


def test_lab_simulation_selection(client, tmp_path, monkeypatch):
    import json

    from backend.lab import simulator

    monkeypatch.setattr(simulator, "RUNS", lab.RUNS)
    monkeypatch.setattr(simulator, "jobs", {})
    monkeypatch.setattr(simulator, "available", lambda: True)
    rid = "a" * 32
    folder = lab.RUNS / rid
    source = folder / "runs/pirnn_verilog_a/model.va"
    source.parent.mkdir(parents=True)
    source.write_text("module model; endmodule")
    record = folder / "record.json"
    record.write_text(json.dumps({"status": "complete", "files": ["model.va"]}))
    root = f"/api/lab/simulate/{rid}/"
    dest = tmp_path / "spice-checks" / rid / "model"
    dest.mkdir(parents=True)
    (dest / "report.json").write_text(json.dumps({"passed": True, "device": "reram"}))
    (dest / "samples.txt").write_text("0 0\n1 -0.25\n")
    response = client.get(root + "model.va").json()
    assert response["charts"][0]["series"][0]["points"] == [[0, 0], [1, 0.25]]
    for name in ("other.va", "model.cir", "model*.va"):
        assert client.post(root + name, json={}).status_code == 404
    captured = []
    monkeypatch.setattr(simulator.executor, "submit", lambda fn, path: captured.append(path))
    assert client.post(root + "model.va", json={}).status_code == 202
    assert captured == [source]
    assert client.post(root + "model.va", json={}).status_code == 409
    record.write_text(json.dumps({"status": "running", "files": ["model.va"]}))
    assert client.post(root + "model.va", json={}).status_code == 404
