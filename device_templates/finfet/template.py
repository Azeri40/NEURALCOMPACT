"""FinFET device template: data sources + benchmark (I-V/C-V fit, Vth, SS, DIBL, Ion/Ioff)."""

from __future__ import annotations

from typing import Any

import numpy as np

from neuralcompact.benchmark import metrics
from neuralcompact.data.sources import load_csv, run_ngspice
from neuralcompact.physics import checks
from neuralcompact.templates.base import DeviceData, DeviceTemplate, PredictFn

UT = 0.025852  # thermal voltage at 300 K


def synthetic_finfet(vgs: np.ndarray, vds: np.ndarray, vth0: float = 0.30, n: float = 1.3,
                     eta: float = 0.05, i_spec: float = 2e-6, lam: float = 0.1,
                     c_g: float = 1e-16) -> dict[str, np.ndarray]:
    """EKV-style analytic FinFET (smooth in every region). NOT a calibrated device model."""
    vth = vth0 - eta * vds                               # DIBL
    vp = (vgs - vth) / n
    i_f = np.log1p(np.exp(vp / (2 * UT))) ** 2           # forward inversion level
    i_r = np.log1p(np.exp((vp - vds) / (2 * UT))) ** 2   # reverse inversion level
    ids = i_spec * (i_f - i_r) * (1 + lam * vds)
    qg = c_g * 2 * n * UT * 0.5 * (np.sqrt(i_f) + np.sqrt(i_r))
    qd = -qg * (0.4 + 0.1 * np.tanh(vds / 0.2))          # smooth 50/50 -> 40/60 partition
    qs = -qg - qd
    return {"ids": ids, "qg": qg, "qd": qd, "qs": qs}


class Template(DeviceTemplate):
    # ------------------------------------------------------------------ data
    def _grid(self) -> tuple[np.ndarray, np.ndarray]:
        sw = self.spec["data"]["sweep"]
        vg = np.linspace(*sw["vgs"][:2], int(sw["vgs"][2]))
        vd = np.round(np.linspace(*sw["vds"][:2], int(sw["vds"][2])), 6)
        return vg, vd

    def load_data(self, source: str | None = None, **options: Any) -> DeviceData:
        source = source or self.spec["data"]["default_source"]
        vg, vd = self._grid()
        if source == "synthetic":
            VG, VD = np.meshgrid(vg, vd, indexing="ij")
            out = synthetic_finfet(VG.ravel(), VD.ravel(), **options)
            X = np.stack([VG.ravel(), VD.ravel()], 1)
            Y = np.stack([out[o] for o in self.outputs], 1)
        elif source == "dataset":
            path = self.root / options.get("path", self.spec["data"]["sources"]["dataset"]["path"])
            cols = load_csv(path, self.inputs + self.outputs)
            X = np.stack([cols[c] for c in self.inputs], 1)
            Y = np.stack([cols[c] for c in self.outputs], 1)
        elif source == "ngspice":
            X, Y = self._ngspice(vg, vd, options)
        else:
            raise ValueError(f"unknown source '{source}'")
        return DeviceData(X, Y, self.inputs, self.outputs, source)

    def _ngspice(self, vg: np.ndarray, vd: np.ndarray, options: dict[str, Any]):
        """Nested DC sweep of BSIM-CMG. Requires options: osdi (compiled bsimcmg.osdi path)
        and modelcard (a .model line/file for the device). Charges come from the OSDI
        operating-point variables qg/qd/qs. UNTESTED end-to-end: verify on your setup."""
        netlist = (self.root / self.spec["data"]["sources"]["ngspice"]["netlist"]).read_text()
        netlist = netlist.format_map({
            "OSDI": options["osdi"], "MODELCARD": options["modelcard"], "OUTFILE": "{OUTFILE}",
            "VG0": vg[0], "VG1": vg[-1], "DVG": vg[1] - vg[0],
            "VD0": vd[0], "VD1": vd[-1], "DVD": vd[1] - vd[0],
        })
        vecs = ["-i(vd)", "@n1[qg]", "@n1[qd]", "@n1[qs]"]
        cols = run_ngspice(netlist, vecs)
        n_vg = len(vg)
        n_seg = len(cols) // n_vg
        vds_col = np.repeat(vd[:n_seg], n_vg)
        X = np.stack([cols[: n_seg * n_vg, 0], vds_col], 1)
        Y = cols[: n_seg * n_vg, 1:]
        return X, Y

    # ------------------------------------------------------------------ benchmark
    def _idvg(self, predict: PredictFn | None, data: DeviceData, vd: float):
        """Id-Vg at fixed Vd: from the model (dense) or from reference data (grid rows)."""
        if predict is None:
            sel = np.isclose(data.col("vds"), vd, atol=1e-6)
            order = np.argsort(data.col("vgs")[sel])
            return data.col("vgs")[sel][order], data.col("ids")[sel][order]
        vg = np.linspace(data.col("vgs").min(), data.col("vgs").max(), 400)
        return vg, predict(np.stack([vg, np.full_like(vg, vd)], 1))[:, 0]

    def _foms(self, predict: PredictFn | None, data: DeviceData) -> dict[str, float]:
        b = self.spec["benchmark"]
        vg_l, id_l = self._idvg(predict, data, b["vd_lin"])
        vg_s, id_s = self._idvg(predict, data, b["vd_sat"])
        vth_lin = metrics.vth_constant_current(vg_l, id_l, b["i_crit"])
        vth_sat = metrics.vth_constant_current(vg_s, id_s, b["i_crit"])
        onoff = metrics.ion_ioff(vg_s, id_s, v_on=b["vdd"], v_off=0.0)
        return {
            "vth_lin_V": vth_lin, "vth_sat_V": vth_sat,
            "ss_mV_per_dec": metrics.subthreshold_swing(vg_l, id_l),
            "dibl_mV_per_V": metrics.dibl(vth_lin, vth_sat, b["vd_lin"], b["vd_sat"]),
            "ion_A": onoff["ion"], "ioff_A": onoff["ioff"], "ion_ioff": onoff["ion_ioff"],
        }

    def benchmark(self, predict: PredictFn, data: DeviceData) -> dict[str, Any]:
        b = self.spec["benchmark"]
        Y = predict(data.X)
        o = self.outputs.index
        on = data.col("vds") != 0  # plan 18.1: log error over Vds > 0 (reference is 0 at Vds = 0)
        fit = {"ids_log_rmse_decades": metrics.log_rmse(Y[on, o("ids")], data.col("ids")[on]),
               "ids_relative_rmse": metrics.relative_rmse(Y[:, o("ids")], data.col("ids"))}
        for q in ("qg", "qd", "qs"):
            fit[f"{q}_relative_rmse"] = metrics.relative_rmse(Y[:, o(q)], data.col(q))

        q_scale = float(np.abs(data.Y[:, [o("qg"), o("qd"), o("qs")]]).max())
        vg_dense = np.linspace(data.col("vgs").min(), data.col("vgs").max(), 400)
        vd_dense = np.linspace(data.col("vds").min(), data.col("vds").max(), 200)
        physics = [
            checks.zero_current_at_zero_bias(predict, 2, [o("ids")],
                                             tol=1e-6 * float(np.abs(data.col("ids")).max())),
            checks.zero_current_at_zero_vds(predict, vg_dense, 0, 1, 2, o("ids"),
                                            tol=1e-6 * float(np.abs(data.col("ids")).max())),
            {**checks.smoothness(predict, np.stack([vg_dense, np.full_like(vg_dense, b["vd_sat"])], 1),
                                 0, o("ids")), "along": "vgs"},
            {**checks.smoothness(predict, np.stack([np.full_like(vd_dense, b["vdd"]), vd_dense], 1),
                                 1, o("ids")), "along": "vds"},
            checks.charge_conservation(predict, data.X, [o("qg"), o("qd"), o("qs")],
                                       tol=1e-2 * q_scale),
        ]
        return {
            "fit": fit,
            "physics": physics,
            "figures_of_merit": metrics.fom_error(self._foms(None, data), self._foms(predict, data)),
        }
