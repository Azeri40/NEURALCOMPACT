"""Train / validation / test splits for device data.

Why not a random row split?
    Device data is a dense grid of bias points. With a random row split, almost every test
    point has train neighbours a few millivolts away, so the model only has to interpolate
    between points it has already seen. The test error then looks better than the model
    really is ("leakage").

Curve holdout (the default for FinFET):
    A *curve* is all rows that share one value of a chosen input, e.g. one Vgs value gives one
    Id-Vds curve. Curves are sorted by that value and numbered k = 0, 1, 2, ... Then

        k % period == val_slot   -> validation   (used for early stopping / tuning)
        k % period == test_slot  -> test         (never used to choose anything)
        otherwise                -> train

    Every curve lands entirely in one split, so no test curve is ever seen in training.
    Interleaving (instead of "the last 20 %") keeps validation and test spread across the
    whole bias range, so we measure interpolation between curves, not extrapolation.
    With period 7 this gives about 5/7 train, 1/7 validation, 1/7 test.

    The split is deterministic: the same data always gives the same split (no seed), so every
    model in the comparison is trained and tested on exactly the same rows.

This module does not import torch, so the API host can use it.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from neuralcompact.templates.base import DeviceData

SPLIT_METHODS = ("curve_holdout", "random")


def _subset(data: DeviceData, rows: np.ndarray, split_info: dict[str, Any]) -> DeviceData:
    return DeviceData(data.X[rows], data.Y[rows], data.input_names, data.output_names,
                      data.source, {**data.meta, "split": split_info})


def curve_holdout_split(data: DeviceData, curve_input: str, period: int = 7, val_slot: int = 3,
                        test_slot: int = 6, decimals: int = 9
                        ) -> tuple[DeviceData, DeviceData, DeviceData]:
    """Split ``data`` into (train, val, test) so that each curve lies in exactly one part.

    ``decimals`` rounds the curve values before grouping, so tiny float noise from a simulator
    (0.30000000001 vs 0.3) does not create separate "curves".
    """
    if curve_input not in data.input_names:
        raise ValueError(f"curve_input '{curve_input}' is not an input of this data "
                         f"(inputs: {data.input_names})")
    if period < 3:
        raise ValueError("period must be at least 3 (train, validation and test slots)")
    for name, slot in (("val_slot", val_slot), ("test_slot", test_slot)):
        if not 0 <= slot < period:
            raise ValueError(f"{name}={slot} must be in [0, {period})")
    if val_slot == test_slot:
        raise ValueError("val_slot and test_slot must differ")

    key = np.round(data.col(curve_input), decimals)
    values, curve_index = np.unique(key, return_inverse=True)
    if len(values) < period:
        raise ValueError(f"only {len(values)} distinct {curve_input} values; curve holdout "
                         f"with period {period} needs at least {period}")

    slot = curve_index.reshape(-1) % period
    is_val = slot == val_slot
    is_test = slot == test_slot
    is_train = ~(is_val | is_test)

    val_values = values[val_slot::period]
    test_values = values[test_slot::period]
    info = {
        "method": "curve_holdout",
        "curve_input": curve_input,
        "period": period, "val_slot": val_slot, "test_slot": test_slot,
        "n_curves": {"train": len(values) - len(val_values) - len(test_values),
                     "val": len(val_values), "test": len(test_values)},
        "val_values": val_values.tolist(),
        "test_values": test_values.tolist(),
    }
    return (_subset(data, is_train, info), _subset(data, is_val, info),
            _subset(data, is_test, info))


def random_split(data: DeviceData, val_fraction: float = 0.2, seed: int = 0
                 ) -> tuple[DeviceData, DeviceData]:
    """Random row split into (train, val). Leaks between neighbouring bias points: pilot use only."""
    if not 0 < val_fraction < 1:
        raise ValueError("val_fraction must be between 0 and 1")
    idx = np.random.default_rng(seed).permutation(len(data.X))
    n_val = int(len(idx) * val_fraction)
    info = {"method": "random", "val_fraction": val_fraction, "seed": seed}
    return _subset(data, idx[n_val:], info), _subset(data, idx[:n_val], info)


def split_for_training(data: DeviceData, train_cfg: dict[str, Any]
                       ) -> tuple[DeviceData, DeviceData, DeviceData | None, dict[str, Any]]:
    """Split according to the ``training`` config of a template (or run overrides).

    ``train_cfg["split"]`` is either a method name or a dict, e.g.::

        split: {method: curve_holdout, curve_input: vgs, period: 7, val_slot: 3, test_slot: 6}

    Without a ``split`` key the old random split is used (kept for RRAM and pilots).
    Returns ``(train, val, test_or_None, split_info)``.
    """
    spec = train_cfg.get("split") or {"method": "random"}
    if isinstance(spec, str):
        spec = {"method": spec}
    method = spec.get("method", "random")

    if method == "curve_holdout":
        if "curve_input" not in spec:
            raise ValueError("curve_holdout split needs 'curve_input' (e.g. vgs)")
        train, val, test = curve_holdout_split(
            data, spec["curve_input"], period=int(spec.get("period", 7)),
            val_slot=int(spec.get("val_slot", 3)), test_slot=int(spec.get("test_slot", 6)))
        return train, val, test, train.meta["split"]
    if method == "random":
        train, val = random_split(data, float(spec.get("val_fraction",
                                                       train_cfg.get("val_fraction", 0.2))),
                                  int(train_cfg.get("seed", 0)))
        return train, val, None, train.meta["split"]
    raise ValueError(f"unknown split method '{method}' (choose from {SPLIT_METHODS})")
