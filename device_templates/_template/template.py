"""Skeleton device template. Copy the folder, rename, and implement the two methods."""

from __future__ import annotations

from typing import Any

import numpy as np

from neuralcompact.benchmark import metrics
from neuralcompact.physics import checks
from neuralcompact.templates.base import DeviceData, DeviceTemplate, PredictFn


class Template(DeviceTemplate):
    def load_data(self, source: str | None = None, **options: Any) -> DeviceData:
        source = source or self.spec["data"]["default_source"]
        if source == "synthetic":
            v = np.linspace(-1, 1, 201)
            i = 1e-6 * np.sinh(3 * v)  # replace with a meaningful analytic stand-in
            return DeviceData(v[:, None], i[:, None], self.inputs, self.outputs, source)
        raise ValueError(f"unknown source '{source}'")

    def benchmark(self, predict: PredictFn, data: DeviceData) -> dict[str, Any]:
        y = predict(data.X)[:, 0]
        v = np.linspace(data.X.min(), data.X.max(), 400)[:, None]
        return {
            "fit": {"i_log_rmse_decades": metrics.log_rmse(y, data.Y[:, 0])},
            "physics": [
                checks.zero_current_at_zero_bias(predict, 1, [0]),
                checks.smoothness(predict, v, 0, 0),
            ],
            "figures_of_merit": {},  # device-specific FoMs: metrics.fom_error(ref, model)
        }
