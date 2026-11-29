"""Device template interface.

A device template is a folder under ``device_templates/<name>/`` containing:

- ``template.yaml``  declarative spec: inputs/outputs, data sources, model, constraints,
                     training config, benchmark list
- ``template.py``    a ``Template`` class (subclass of :class:`DeviceTemplate`) that knows how
                     to load data for this device and how to benchmark a trained model
- ``README.md``      what the device is, where the data comes from, known limitations

The benchmark code is model-agnostic: it receives a ``predict`` callable mapping a numpy
input array ``(n, n_inputs)`` to an output array ``(n, n_outputs)``. That keeps every
template benchmarkable without PyTorch and lets other model families be compared fairly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
import yaml

PredictFn = Callable[[np.ndarray], np.ndarray]


@dataclass
class DeviceData:
    """Tabular device data: each row is one bias point."""

    X: np.ndarray  # (n, n_inputs)
    Y: np.ndarray  # (n, n_outputs)
    input_names: list[str]
    output_names: list[str]
    source: str
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.X.ndim != 2 or self.Y.ndim != 2 or len(self.X) != len(self.Y):
            raise ValueError(f"bad shapes X={self.X.shape} Y={self.Y.shape}")
        if self.X.shape[1] != len(self.input_names) or self.Y.shape[1] != len(self.output_names):
            raise ValueError("column count does not match names")

    def col(self, name: str) -> np.ndarray:
        if name in self.input_names:
            return self.X[:, self.input_names.index(name)]
        return self.Y[:, self.output_names.index(name)]

    def split(self, val_fraction: float = 0.2, seed: int = 0) -> tuple["DeviceData", "DeviceData"]:
        rng = np.random.default_rng(seed)
        idx = rng.permutation(len(self.X))
        n_val = int(len(idx) * val_fraction)
        parts = []
        for sel in (idx[n_val:], idx[:n_val]):
            parts.append(
                DeviceData(self.X[sel], self.Y[sel], self.input_names, self.output_names,
                           self.source, dict(self.meta))
            )
        return parts[0], parts[1]


class DeviceTemplate(ABC):
    """Base class for all device templates."""

    def __init__(self, root: Path, spec: dict[str, Any]):
        self.root = Path(root)
        self.spec = spec

    # ---- spec accessors -------------------------------------------------------------------
    @property
    def name(self) -> str:
        return self.spec["name"]

    @property
    def inputs(self) -> list[str]:
        return list(self.spec["inputs"])

    @property
    def outputs(self) -> list[str]:
        return list(self.spec["outputs"])

    @property
    def constraints(self) -> list[dict[str, Any]]:
        """Constraint entries from the spec, e.g. ``{"type": "zero_current_at_zero_bias", ...}``."""
        return list(self.spec.get("constraints", []))

    def config(self, section: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return a spec section merged with user/agent overrides (shallow)."""
        cfg = dict(self.spec.get(section, {}))
        cfg.update(overrides or {})
        return cfg

    def summary(self) -> dict[str, Any]:
        s = self.spec
        return {
            "name": s["name"],
            "display_name": s.get("display_name", s["name"]),
            "device_type": s.get("device_type"),
            "version": s.get("version"),
            "description": s.get("description", "").strip(),
            "inputs": self.inputs,
            "outputs": self.outputs,
            "data_sources": list(s.get("data", {}).get("sources", {}).keys()),
            "constraints": [c["type"] for c in self.constraints],
            "benchmarks": s.get("benchmark", {}).get("metrics", []),
        }

    # ---- to implement per device ----------------------------------------------------------
    @abstractmethod
    def load_data(self, source: str | None = None, **options: Any) -> DeviceData:
        """Load or generate training/reference data from the named source."""

    @abstractmethod
    def benchmark(self, predict: PredictFn, data: DeviceData) -> dict[str, Any]:
        """Compare a model against reference data and return the standard report dict.

        Must include at least ``fit`` (error metrics), ``physics`` (constraint checks) and
        ``figures_of_merit`` (device FoMs, reference vs. model).
        """


def load_spec(path: Path) -> dict[str, Any]:
    with open(path) as f:
        spec = yaml.safe_load(f)
    for key in ("name", "inputs", "outputs"):
        if key not in spec:
            raise ValueError(f"{path}: missing required key '{key}'")
    return spec
