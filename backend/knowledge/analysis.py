"""Deterministic analyses of the measured / simulated datasets in materials/.

Every number returned here is computed from the rows of a materials file. Each analysis states its
definition and whether it comes from a lab notebook (e.g. ``PiMLP_GAA.ipynb · extract_foms``) or is a
standard textbook extraction implemented here. Nothing is fitted, predicted or invented.
"""

from __future__ import annotations

import csv
import io
import json
import math
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import ingest


class AnalysisError(ValueError):
    """Bad request: unknown dataset/group or a parameter outside the data."""


# ----------------------------------------------------------------------------------------------
# data access


def _dataset(db: Path, dataset_id: str) -> tuple[Path, dict[str, Any]]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT path, profile FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        base = con.execute("SELECT value FROM meta WHERE key = 'materials_dir'").fetchone()
    finally:
        con.close()
    if not row or not base:
        raise AnalysisError(f"unknown dataset '{dataset_id}'")
    root = Path(base[0]).resolve()
    path = (root / row[0]).resolve()
    if root not in path.parents or path.suffix.lower() != ".csv":
        raise AnalysisError("dataset file is not a CSV inside the materials folder")
    return path, json.loads(row[1])


@lru_cache(maxsize=16)
def _load(path: str, mtime: float) -> tuple[list[str], list[list[str]]]:
    return ingest.read_csv(Path(path))


def rows_of(db: Path, dataset_id: str, group: str) -> tuple[list[str], list[list[str]], dict[str, Any], Path]:
    path, profile = _dataset(db, dataset_id)
    header, rows = _load(str(path), path.stat().st_mtime)
    by = profile.get("group_by") or []
    if by and group not in ("", "all"):
        idx = [header.index(c) for c in by]
        rows = [r for r in rows if ingest.key_of(ingest.num_label(r[i]) for i in idx) == group]
        if not rows:
            raise AnalysisError(f"no rows for group '{group}'")
    return header, rows, profile, path


def col(header: list[str], rows: list[list[str]], name: str) -> np.ndarray:
    i = header.index(name)
    return np.array([float(r[i]) if r[i] not in ("", "nan") else np.nan for r in rows], dtype=float)


def num(params: dict[str, Any], key: str, default: float, lo: float, hi: float) -> float:
    raw = params.get(key, default)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise AnalysisError(f"'{key}' must be a number") from None
    if not (lo <= v <= hi) or not math.isfinite(v):
        raise AnalysisError(f"'{key}' must be between {lo:g} and {hi:g}")
    return v


def pick(params: dict[str, Any], key: str, options: list[float], default: float) -> float:
    v = num(params, key, default, -1e12, 1e12)
    match = [o for o in options if abs(o - v) <= 1e-9 * max(1.0, abs(o))]
    if not match:
        raise AnalysisError(f"'{key}' = {v:g} is not in the data; available: {', '.join(f'{o:g}' for o in options)}")
    return match[0]


def sig(v: float, n: int = 4) -> float | None:
    return None if v is None or not math.isfinite(v) else float(f"{v:.{n}g}")


def crossings(x: np.ndarray, y: np.ndarray, level: float) -> list[float]:
    """y interpolated where x crosses ``level`` between consecutive samples (file order)."""
    out = []
    for i in range(len(x) - 1):
        a, b = x[i] - level, x[i + 1] - level
        if a == 0:
            out.append(float(y[i]))
        elif a * b < 0:
            t = a / (a - b)
            out.append(float(y[i] + t * (y[i + 1] - y[i])))
    return out


# ----------------------------------------------------------------------------------------------
# analyses


def gaa_foms(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, _, _ = rows_of(db, dataset_id, group)
    vg, vd, ids = col(header, rows, "Vgs"), col(header, rows, "Vds"), col(header, rows, "Ids")
    vds_values = sorted({round(float(v), 9) for v in vd if v > 0})
    icrit = num(params, "icrit", 1e-7, 1e-13, 1e-3)
    vd_lin = pick(params, "vd_lin", vds_values, 0.1)
    vd_sat = pick(params, "vd_sat", vds_values, 0.5)
    if vd_sat <= vd_lin:
        raise AnalysisError("vd_sat must be larger than vd_lin")

    # Same steps as extract_foms() in PiMLP_GAA.ipynb (TCAD data instead of model output).
    def curve_at(v):
        m = np.abs(vd - v) < 1e-6
        order = np.argsort(vg[m])
        return vg[m][order], np.maximum(np.abs(ids[m][order]), 1e-15)

    vg_lin, id_lin = curve_at(vd_lin)
    vg_sat, id_sat = curve_at(vd_sat)
    lo, hi = math.log10(icrit), None
    for arr in (id_lin, id_sat):
        if not (np.log10(arr).min() <= lo <= np.log10(arr).max()):
            raise AnalysisError(f"I_crit = {icrit:g} A is outside the current range of this device")
    vth_lin = float(np.interp(lo, np.log10(id_lin), vg_lin))
    vth_sat = float(np.interp(lo, np.log10(id_sat), vg_sat))
    ss_mask = (vg_sat >= 0.0) & (vg_sat <= 0.15)
    slope = np.polyfit(vg_sat[ss_mask], np.log10(id_sat[ss_mask]), 1)[0]
    return {
        "method": "gaa_foms",
        "source": "PiMLP_GAA.ipynb · extract_foms()",
        "definition": "Vth by constant current I_crit on log10|Ids|(Vgs) at Vd,lin and Vd,sat; DIBL = (Vth,lin − Vth,sat)/(Vd,sat − Vd,lin); "
                      "SS from a linear fit of log10|Ids| over Vgs = 0–0.15 V at Vd,sat; Ion = |Ids| at the highest Vgs, Ioff at the lowest Vgs (Vd,sat).",
        "params": {"icrit": icrit, "vd_lin": vd_lin, "vd_sat": vd_sat},
        "options": {"vd_lin": vds_values, "vd_sat": vds_values},
        "table": {"columns": ["Figure of merit", "Value", "Unit"], "rows": [
            ["Vth,lin", sig(vth_lin), "V"],
            ["Vth,sat", sig(vth_sat), "V"],
            ["DIBL", sig((vth_lin - vth_sat) / (vd_sat - vd_lin) * 1e3), "mV/V"],
            ["SS", sig(1000.0 / slope), "mV/dec"],
            ["Ion", sig(float(id_sat[-1]) * 1e6), "µA"],
            ["Ioff", sig(float(id_sat[0]) * 1e9), "nA"],
            ["Ion/Ioff", sig(float(id_sat[-1] / id_sat[0])), ""],
        ]},
    }


def tft_foms(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, _, _ = rows_of(db, dataset_id, group)
    st = header.index("sweep_type")
    rows = [r for r in rows if r[st] == "transfer"]
    if not rows:
        raise AnalysisError("no transfer sweep for this device")
    vg, vd, ids = col(header, rows, "Vgs"), col(header, rows, "Vds"), col(header, rows, "Ids")
    vds_values = sorted({round(float(v), 9) for v in vd})
    v = pick(params, "vds", vds_values, vds_values[0])
    icrit = num(params, "icrit", 1e-8, 1e-13, 1e-3)
    m = np.abs(vd - v) < 1e-9
    order = np.argsort(vg[m])
    g, i = vg[m][order], np.maximum(np.abs(ids[m][order]), 1e-15)
    ion, ioff = float(i[-1]), float(i.min())
    k0 = int(np.argmin(i))
    gg, li = g[k0:], np.log10(i[k0:])
    above = np.nonzero(li >= math.log10(icrit))[0]
    vth = None
    if len(above) and above[0] > 0:
        k = above[0]
        vth = float(np.interp(math.log10(icrit), li[k - 1:k + 1], gg[k - 1:k + 1]))
    # Steepest subthreshold slope: smallest dVgs/dlog10|Ids| on the rising branch, above 10x the off-current.
    ss_best, ss_at = None, None
    for k in range(len(gg) - 1):
        dl = li[k + 1] - li[k]
        if dl > 0 and li[k] >= math.log10(ioff) + 1:
            ss = (gg[k + 1] - gg[k]) / dl * 1e3
            if ss_best is None or ss < ss_best:
                ss_best, ss_at = ss, (gg[k] + gg[k + 1]) / 2
    return {
        "method": "tft_foms",
        "source": "computed by CompactAI (PiMLP_TFT.ipynb defines no FoM extraction)",
        "definition": "From the measured transfer sweep at the chosen Vds: Ion = |Ids| at the highest Vgs; Ioff = lowest |Ids|; "
                      "Vth = Vgs where |Ids| first reaches I_crit above the minimum (constant-current method); "
                      "SS = smallest ΔVgs/Δlog10|Ids| between adjacent points more than one decade above Ioff.",
        "params": {"vds": v, "icrit": icrit},
        "options": {"vds": vds_values},
        "table": {"columns": ["Figure of merit", "Value", "Unit"], "rows": [
            ["Ion", sig(ion * 1e6), "µA"],
            ["Ioff", sig(ioff * 1e12), "pA"],
            ["Ion/Ioff", sig(ion / ioff), ""],
            ["Vth (I_crit)", sig(vth) if vth is not None else None, "V"],
            ["SS (steepest)", sig(ss_best) if ss_best is not None else None, "mV/dec"],
            ["Vgs at steepest SS", sig(ss_at) if ss_at is not None else None, "V"],
        ]},
    }


def rram_read(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, _, _ = rows_of(db, dataset_id, group)
    V, I, W = col(header, rows, "V"), col(header, rows, "I"), col(header, rows, "W")
    vmin, vmax = float(np.nanmin(V)), float(np.nanmax(V))
    vread = num(params, "vread", 0.2, vmin, vmax)
    out = []
    for w in sorted(set(W.tolist())):
        m = W == w
        cur = [abs(c) for c in crossings(V[m], I[m], vread)]
        if not cur:
            out.append([sig(w * 1e9), None, None, None, 0])
            continue
        hi, lo = max(cur), min(cur)
        out.append([sig(w * 1e9), sig(hi * 1e6), sig(lo * 1e6), sig(hi / lo) if lo > 0 else None, len(cur)])
    return {
        "method": "rram_read",
        "source": "computed by CompactAI",
        "definition": "Every pass of the measured sweep through V_read is interpolated (file order). The larger |I| is the low-resistance "
                      "state branch, the smaller the high-resistance branch; ratio = LRS/HRS at V_read.",
        "params": {"vread": vread},
        "options": {"vread_range": [vmin, vmax]},
        "table": {"columns": ["W (nm)", "|I| LRS (µA)", "|I| HRS (µA)", "LRS/HRS", "Passes"], "rows": out},
    }


def feram_loops(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, profile, _ = rows_of(db, dataset_id, group)
    key = "temp_C" if "temp_C" in header else "freq_Hz"
    V, P, K = col(header, rows, "V"), col(header, rows, "P_uC_cm2"), col(header, rows, key)
    t = col(header, rows, "thickness_m")
    out = []
    for k in sorted(set(K.tolist())):
        m = K == k
        pr = crossings(V[m], P[m], 0.0)
        vc = crossings(P[m], V[m], 0.0)
        thick = float(np.nanmedian(t[m]))
        prp = max((c for c in pr if c > 0), default=None)
        prn = min((c for c in pr if c < 0), default=None)
        pos = [c for c in vc if c > 0]
        neg = [c for c in vc if c < 0]
        vcp = float(np.mean(pos)) if pos else None
        vcn = float(np.mean(neg)) if neg else None
        out.append([
            sig(k),
            sig(prp) if prp is not None else None, sig(prn) if prn is not None else None,
            sig(prp - prn) if prp is not None and prn is not None else None,
            sig(vcp) if vcp is not None else None, sig(vcn) if vcn is not None else None,
            sig(vcp / thick / 1e8) if vcp is not None else None,
        ])
    unit = "°C" if key == "temp_C" else "Hz"
    return {
        "method": "feram_loops",
        "source": "computed by CompactAI",
        "definition": "P–V loops in file order: Pr± = P where V crosses 0 (empty when the recorded loop does not cross V = 0 on that branch); 2Pr = Pr+ − Pr−; Vc± = mean V where P crosses 0 on each side; "
                      "Ec+ = Vc+ / film thickness (thickness_m column).",
        "params": {},
        "options": {},
        "table": {"columns": [f"{key} ({unit})", "Pr+ (µC/cm²)", "Pr− (µC/cm²)", "2Pr (µC/cm²)", "Vc+ (V)", "Vc− (V)", "Ec+ (MV/cm)"],
                  "rows": out},
    }


def mtj_switching(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, _, _ = rows_of(db, dataset_id, group)
    ratio, tsw, sw = col(header, rows, "I_ratio"), col(header, rows, "t_sw_ns"), col(header, rows, "switched")
    switched_t = tsw[sw == 1]
    default = sig(float(np.median(switched_t)), 2) if len(switched_t) else 1.0
    tp = num(params, "t_pulse", default, 0.01, 1000.0)
    out = []
    for r in sorted(set(ratio.tolist())):
        m = ratio == r
        n = int(m.sum())
        ok = (sw[m] == 1) & (tsw[m] <= tp)
        p = ok.sum() / n
        ts = tsw[m][sw[m] == 1]
        out.append([sig(r), n, int((sw[m] == 1).sum()), sig(float(np.median(ts))) if len(ts) else None,
                    sig(float(p)), sig(float(1 - p)) if p < 1 else 0.0])
    return {
        "method": "mtj_switching",
        "source": "computed by CompactAI from the sLLGS Monte-Carlo trials",
        "definition": "Per current ratio I/Ic0: P_sw = fraction of trials switched within the pulse width; WER = 1 − P_sw "
                      "(the write error rate the MTJ notebook models).",
        "params": {"t_pulse": tp},
        "options": {"t_pulse_range": [float(switched_t.min()), float(switched_t.max())] if len(switched_t) else [0.01, 100]},
        "table": {"columns": ["I/Ic0", "Trials", "Switched", "Median t_sw (ns)", "P_sw(t ≤ pulse)", "WER"], "rows": out},
    }


def mtj_trajectory(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, _, _ = rows_of(db, dataset_id, group)
    ratio, t, mz, R = col(header, rows, "I_ratio"), col(header, rows, "t_ns"), col(header, rows, "mz"), col(header, rows, "R_ohm")
    out = []
    for r in sorted(set(ratio.tolist())):
        m = ratio == r
        order = np.argsort(t[m])
        tt, zz, rr = t[m][order], mz[m][order], R[m][order]
        tc = crossings(zz, tt, 0.0)
        done = abs(zz[-1]) > 0.95 and zz[0] * zz[-1] < 0
        r0, r1 = float(rr[0]), float(rr[-1])
        tmr = (max(r0, r1) - min(r0, r1)) / min(r0, r1) * 100 if done else None
        out.append([sig(r), sig(tc[0]) if tc else None, sig(r0), sig(r1), sig(float(zz[-1])), sig(tmr) if tmr is not None else None])
    return {
        "method": "mtj_trajectory",
        "source": "computed by CompactAI",
        "definition": "Switching time = first time mz crosses 0; R at the first and last time step; TMR = (R_AP − R_P)/R_P, "
                      "only for trajectories that end switched (|mz| > 0.95). The notebook sets TMR = 150 %.",
        "params": {},
        "options": {},
        "table": {"columns": ["I/Ic0", "t(mz = 0) (ns)", "R start (Ω)", "R end (Ω)", "mz end", "TMR (%)"], "rows": out},
    }


def pa_amam(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    header, rows, _, _ = rows_of(db, dataset_id, group)
    split = str(params.get("split", "test"))
    if split not in ("train", "test"):
        raise AnalysisError("split must be train or test")
    s = header.index("split")
    rows = [r for r in rows if r[s] == split]
    xin = col(header, rows, "I_in") + 1j * col(header, rows, "Q_in")
    xout = col(header, rows, "I_out") + 1j * col(header, rows, "Q_out")
    a_in, a_out = np.abs(xin), np.abs(xout)
    keep = a_in > 0
    a_in, a_out, xin, xout = a_in[keep], a_out[keep], xin[keep], xout[keep]
    gain = 20 * np.log10(a_out / a_in)
    phase = np.degrees(np.angle(xout / xin))
    edges = np.quantile(a_in, np.linspace(0, 1, 21))
    amam, ampm = [], []
    for k in range(20):
        m = (a_in >= edges[k]) & (a_in <= edges[k + 1])
        if m.any():
            x = float(np.mean(a_in[m]))
            amam.append([sig(x), sig(float(np.mean(gain[m])))])
            ampm.append([sig(x), sig(float(np.mean(phase[m])))])
    return {
        "method": "pa_amam",
        "source": "computed by CompactAI",
        "definition": "Baseband samples binned into 20 equal-count input-amplitude bins: gain = 20·log10(|out|/|in|), "
                      "phase = ∠(out/in); compression = gain(lowest bin) − gain(highest bin).",
        "params": {"split": split},
        "options": {"split": ["train", "test"]},
        "table": {"columns": ["Quantity", "Value", "Unit"], "rows": [
            ["Samples", int(len(a_in)), ""],
            ["Gain, lowest-amplitude bin", amam[0][1], "dB"],
            ["Gain, highest-amplitude bin", amam[-1][1], "dB"],
            ["Gain compression", sig(amam[0][1] - amam[-1][1]), "dB"],
            ["Phase spread (AM/PM)", sig(max(p[1] for p in ampm) - min(p[1] for p in ampm)), "deg"],
        ]},
        "curves": [{"name": "AM/AM gain (dB)", "x": "|in|", "points": amam}, {"name": "AM/PM phase (deg)", "x": "|in|", "points": ampm}],
    }


ANALYSES: dict[str, tuple[str, Callable[..., dict[str, Any]]]] = {
    "gaa_fet_tcad_data": ("Figures of merit", gaa_foms),
    "tft_iv_data": ("Figures of merit", tft_foms),
    "reram_iv_data_1_1": ("Read-out at V_read", rram_read),
    "feram_hfo2_freq_data": ("Hysteresis parameters", feram_loops),
    "feram_hfo2_temp_data": ("Hysteresis parameters", feram_loops),
    "mtj_stochastic_switching": ("Switching probability & WER", mtj_switching),
    "mtj_llgs_trajectories": ("Trajectory parameters", mtj_trajectory),
    "gan_rf_pa_data": ("AM/AM & AM/PM", pa_amam),
}


def analyze(db: Path, dataset_id: str, group: str, params: dict[str, Any]) -> dict[str, Any]:
    if dataset_id not in ANALYSES:
        raise AnalysisError(f"no analysis is defined for '{dataset_id}'")
    title, fn = ANALYSES[dataset_id]
    out = fn(db, dataset_id, group or "all", params or {})
    out.update({"dataset": dataset_id, "group": group or "all", "title": title})
    return out


def export_csv(db: Path, dataset_id: str, group: str) -> tuple[str, str]:
    """The original rows of one group, as they are in the materials file."""
    header, rows, _, path = rows_of(db, dataset_id, group)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    safe = "".join(c if c.isalnum() else "_" for c in (group or "all")).strip("_") or "all"
    return f"{path.stem}_{safe}.csv", buf.getvalue()
