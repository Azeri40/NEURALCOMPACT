"""Materials analyses against the real materials folder.

The expected values are the ones the notebooks themselves recorded (PiMLP_GAA.ipynb extract_foms), so the
platform computation is checked against the source, not against itself. Skipped when materials/ is absent.
"""

from pathlib import Path

import pytest

from backend.knowledge import analysis, ingest

MATERIALS = Path(__file__).resolve().parents[1] / "materials"
pytestmark = pytest.mark.skipif(not (MATERIALS / "gaa_fet_tcad_data.csv").exists(), reason="materials folder not present")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    d = tmp_path_factory.mktemp("k") / "k.db"
    before = {p: p.stat().st_mtime_ns for p in MATERIALS.rglob("*") if p.is_file()}
    stats = ingest.index(MATERIALS, d, log=lambda *_: None)
    assert stats["failed"] == 0
    # Source materials are never modified.
    assert {p: p.stat().st_mtime_ns for p in MATERIALS.rglob("*") if p.is_file()} == before
    return d


def _table(res):
    return {r[0]: r[1] for r in res["table"]["rows"]}


def test_gaa_foms_match_the_notebook_record(db):
    t = _table(analysis.analyze(db, "gaa_fet_tcad_data", "15, 3, 1", {}))
    assert t["Vth,sat"] == pytest.approx(0.1288, abs=5e-4)
    assert t["DIBL"] == pytest.approx(2.888, abs=0.01)
    assert t["SS"] == pytest.approx(61.52, abs=0.05)
    assert t["Ion"] == pytest.approx(23.62, abs=0.01)


def test_parameters_are_validated_against_the_data(db):
    with pytest.raises(ValueError):
        analysis.analyze(db, "gaa_fet_tcad_data", "15, 3, 1", {"vd_sat": "0.33"})
    with pytest.raises(ValueError):
        analysis.analyze(db, "gaa_fet_tcad_data", "no such group", {})


def test_rram_read_window_and_export(db):
    res = analysis.analyze(db, "reram_iv_data_1_1", "all", {})
    ratios = [r[3] for r in res["table"]["rows"]]
    assert ratios == sorted(ratios) and all(x > 1 for x in ratios)
    name, csv = analysis.export_csv(db, "tft_iv_data", "A1, 20")
    assert name.endswith(".csv") and csv.splitlines()[0].startswith("die,sweep_type,Vgs,Vds,Ids")
