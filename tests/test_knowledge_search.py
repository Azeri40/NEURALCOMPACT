"""Fizi retrieval: ranking, citations and what reaches the model. No Ollama needed."""

import json

import pytest
from fastapi.testclient import TestClient

from backend.knowledge import ingest, search
from backend.lab import app as lab


def _notebook(*cells):
    return json.dumps(
        {
            "cells": [
                {"cell_type": "markdown", "source": [text]}
                if output is None
                else {
                    "cell_type": "code",
                    "source": [text],
                    "outputs": [{"output_type": "stream", "text": [output]}],
                }
                for text, output in cells
            ]
        }
    )


@pytest.fixture(autouse=True)
def index(tmp_path, monkeypatch):
    rram, gaa = tmp_path / "PiRNN_final.ipynb", tmp_path / "PiMLP_GAA.ipynb"
    rram.write_text(
        _notebook(
            ("## PiRNN architecture\nThe recurrent cell evolves the filament gap state.", None),
            ("## Transfer learning\nFine-tune on other widths.", None),
            ("print(r)", "Target W = 10 nm transfer Test R²: 0.5 RMSE 0.25"),
        ),
        encoding="utf-8",
    )
    gaa.write_text(
        _notebook(("## Transfer", None), ("print(r)", "GAA transfer W 10 Test R²: 0.75")),
        encoding="utf-8",
    )
    (tmp_path / "private.txt").write_text("transfer Test R² secret", encoding="utf-8")
    monkeypatch.setattr(search, "DB", tmp_path / "k/knowledge.db")
    stats = ingest.index(tmp_path, search.DB, log=lambda *_: None, files=[rram, gaa])
    assert (stats["indexed"], stats["failed"]) == (2, 0)  # private.txt was not registered


def test_results_of_the_named_device_come_first():
    question = "What R2 did the ReRAM model reach after transfer to W = 10 nm?"
    best = search.search(question)[0]
    assert (best["ref"], best["kind"], best["device"]) == ("S1", "recorded_result", "rram")
    assert search.search("transfer W 10 test results", "the GAA one")[0]["device"] == "gaa_fet"


def test_architecture_small_talk_and_query_syntax():
    assert "filament" in search.search("Describe the PiRNN architecture for RRAM")[0]["text"]
    assert search.terms('What is the R² of "PiRNN" (W=10 nm)?') == ["r²", "pirnn", "10", "nm"]
    for text in ("how are you", "thanks, great job", '" OR * NEAR( ) -'):
        assert search.search(text) == []


def test_missing_index_returns_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(search, "DB", tmp_path / "none.db")
    assert search.search("ReRAM transfer R2") == []


def test_only_given_passages_can_be_cited():
    assert search.keep_known_citations("a [S1] b [S5] c [S1-S2] d [S2-S9].", 2) == (
        "a [S1] b c [S1-S2] d."
    )


def test_chat_sends_passages_and_returns_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "CHAT", tmp_path / "chat")
    seen = []

    async def model(messages, tools):
        seen.append(messages)
        return {"content": "It reached 0.5 [S1], see [S9]."}

    monkeypatch.setattr(lab, "gemma", model)
    client = TestClient(lab.app, headers={"X-Fizi-Client": "test-client-123456789"})
    url = f"{lab.BASE}/{client.post(lab.BASE, json={}).json()['id']}"
    question = "What R2 did the ReRAM transfer reach?"
    assert "event: done" in client.post(url + "/messages", json={"content": question}).text
    sent = seen[0][-1]["content"]
    assert "[S1] PiRNN_final.ipynb" in sent and sent.endswith(question)
    user, reply = client.get(url).json()["messages"]
    assert user["content"] == question  # passages are not stored as the user's words
    assert reply["content"] == "It reached 0.5 [S1], see."
    assert reply["meta"]["sources"][0]["path"] == "PiRNN_final.ipynb"
    assert "text" not in reply["meta"]["sources"][0]
