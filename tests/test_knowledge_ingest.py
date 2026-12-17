"""Materials indexer: incremental, read-only on materials/, exact values, duplicates and retries."""

import json
import sqlite3

from backend.knowledge import ingest


def _nb(cells):
    return json.dumps({"cells": cells, "metadata": {}, "nbformat": 4, "nbformat_minor": 5})


def _make(tmp_path):
    m = tmp_path / "materials"
    m.mkdir()
    (m / "tft_iv_data.csv").write_text(
        "die,sweep_type,Vgs,Vds,Ids,W_um,L_um,tox_nm,eps_r\n"
        "A1,transfer,0,0.1,-1e-11,10,20,65,4\n"
        "A1,transfer,5,0.1,2e-6,10,20,65,4\n"
        "A1,output,5,10,9e-6,10,20,65,4\n",
        encoding="utf-8",
    )
    nb = _nb([
        {"cell_type": "markdown", "source": ["## 3. PiMLP Architecture\n", "Smooth MLP with exact zero-bias current."], "metadata": {}},
        {"cell_type": "code", "source": ["print('x')"], "metadata": {}, "outputs": [{"output_type": "stream", "name": "stdout", "text": ["Base A1 Test R²=0.9848\n"]}], "execution_count": 1},
    ])
    (m / "PiMLP_TFT.ipynb").write_text(nb, encoding="utf-8")
    (m / "PiMLP_TFT (1).ipynb").write_text(nb, encoding="utf-8")
    return m


def test_index_is_incremental_and_exact(tmp_path):
    m = _make(tmp_path)
    db = tmp_path / "k.db"
    before = {p.name: p.read_bytes() for p in m.iterdir()}

    first = ingest.index(m, db, log=lambda *_: None)
    assert first["failed"] == 0 and first["duplicates"] == 1 and first["indexed"] == 2
    con = sqlite3.connect(db)
    # The copy "(1)" is the duplicate; the original is indexed.
    assert con.execute("SELECT duplicate_of FROM files WHERE path = 'PiMLP_TFT (1).ipynb'").fetchone()[0] == "PiMLP_TFT.ipynb"
    kinds = {r[0] for r in con.execute("SELECT kind FROM chunks WHERE path = 'PiMLP_TFT.ipynb'")}
    assert {"notebook_text", "recorded_result"} <= kinds
    # Transfer filter keeps only transfer rows; |Ids| is plotted on a log axis, so the negative-zero point is kept as abs.
    series = json.loads(con.execute("SELECT data FROM series WHERE dataset='tft_iv_data' AND plot='transfer' AND grp='A1, 20'").fetchone()[0])
    assert sum(s["n"] for s in series) == 2
    assert max(p[1] for s in series for p in s["points"]) == 2e-6
    profile = json.loads(con.execute("SELECT profile FROM datasets WHERE id='tft_iv_data'").fetchone()[0])
    assert profile["rows"] == 3 and profile["group_by"] == ["die", "L_um"]
    assert {c["name"]: c["unit"] for c in profile["columns"]}["L_um"] == "µm"
    con.close()

    second = ingest.index(m, db, log=lambda *_: None)
    assert second["indexed"] == 0 and second["unchanged"] == 3
    assert {p.name: p.read_bytes() for p in m.iterdir()} == before  # materials/ is never written


def test_changed_removed_and_failed_files(tmp_path):
    m = _make(tmp_path)
    db = tmp_path / "k.db"
    ingest.index(m, db, log=lambda *_: None)
    (m / "broken.ipynb").write_text("{not json", encoding="utf-8")
    (m / "tft_iv_data.csv").write_text("die,sweep_type,Vgs,Vds,Ids,W_um,L_um,tox_nm,eps_r\nB1,output,1,1,1e-6,10,5,65,4\n", encoding="utf-8")
    (m / "PiMLP_TFT (1).ipynb").unlink()
    stats = ingest.index(m, db, log=lambda *_: None)
    assert stats["failed"] == 1 and stats["removed"] == 1 and stats["indexed"] == 1
    con = sqlite3.connect(db)
    assert con.execute("SELECT status FROM files WHERE path='broken.ipynb'").fetchone()[0] == "failed"
    assert con.execute("SELECT COUNT(*) FROM series WHERE dataset='tft_iv_data' AND grp='A1, 20'").fetchone()[0] == 0
    con.close()
    # A failed file is retried on the next run instead of being treated as unchanged.
    (m / "broken.ipynb").write_text(_nb([{"cell_type": "markdown", "source": ["# Fixed"], "metadata": {}}]), encoding="utf-8")
    assert ingest.index(m, db, log=lambda *_: None)["failed"] == 0


def test_split_keeps_short_tails_with_their_chunk():
    text = ("row " * 300).strip() + "\n\nlast row"
    parts = ingest.split_text(text, 1400)
    assert parts[-1].endswith("last row") and len(parts[-1]) > 240
