"""Split leakage tests: no held-out curve may reach training (no torch needed)."""

import numpy as np
import pytest

from neuralcompact.templates import get_template
from neuralcompact.templates.base import DeviceData
from neuralcompact.training.splits import curve_holdout_split, random_split, split_for_training


@pytest.fixture(scope="module")
def finfet_data():
    return get_template("finfet").load_data("synthetic")


def _rows(d: DeviceData) -> set[tuple[float, ...]]:
    return {tuple(r) for r in np.round(d.X, 9)}


def test_curves_never_shared_between_splits(finfet_data):
    train, val, test = curve_holdout_split(finfet_data, "vgs")
    vg = {name: set(np.round(d.col("vgs"), 9)) for name, d in
          (("train", train), ("val", val), ("test", test))}
    assert not vg["train"] & vg["val"]
    assert not vg["train"] & vg["test"]
    assert not vg["val"] & vg["test"]


def test_every_row_lands_in_exactly_one_split(finfet_data):
    parts = curve_holdout_split(finfet_data, "vgs")
    assert sum(len(p.X) for p in parts) == len(finfet_data.X)
    assert set.union(*(_rows(p) for p in parts)) == _rows(finfet_data)


def test_held_out_curves_are_complete(finfet_data):
    """A held-out Vgs keeps its whole Id-Vds curve (every Vds point), not just some rows."""
    _, _, test = curve_holdout_split(finfet_data, "vgs")
    n_vds = len(np.unique(np.round(finfet_data.col("vds"), 9)))
    for v in np.unique(np.round(test.col("vgs"), 9)):
        assert np.sum(np.isclose(test.col("vgs"), v)) == n_vds


def test_slots_follow_the_plan(finfet_data):
    """Sorted Vgs index k: k % 7 == 3 -> val, k % 7 == 6 -> test (plan section 13.1)."""
    values = np.unique(np.round(finfet_data.col("vgs"), 9))
    _, val, _test = curve_holdout_split(finfet_data, "vgs", period=7, val_slot=3, test_slot=6)
    info = val.meta["split"]
    assert info["val_values"] == values[3::7].tolist()
    assert info["test_values"] == values[6::7].tolist()
    assert set(np.round(val.col("vgs"), 9)) == set(values[3::7])
    # held-out curves are spread over the whole range, not bunched at one end
    assert min(info["test_values"]) < 0.2 and max(info["test_values"]) > 0.7


def test_split_is_deterministic(finfet_data):
    a = curve_holdout_split(finfet_data, "vgs")
    b = curve_holdout_split(finfet_data, "vgs")
    for pa, pb in zip(a, b):
        np.testing.assert_array_equal(pa.X, pb.X)
        np.testing.assert_array_equal(pa.Y, pb.Y)


def test_float_noise_does_not_create_extra_curves(finfet_data):
    noisy = DeviceData(finfet_data.X + np.array([1e-12, 0.0]), finfet_data.Y,
                       finfet_data.input_names, finfet_data.output_names, "noisy")
    clean_val = curve_holdout_split(finfet_data, "vgs")[1]
    noisy_val = curve_holdout_split(noisy, "vgs")[1]
    assert len(noisy_val.X) == len(clean_val.X)


def test_finfet_template_uses_curve_holdout(finfet_data):
    train_cfg = get_template("finfet").config("training")
    train, _val, test, info = split_for_training(finfet_data, train_cfg)
    assert info["method"] == "curve_holdout" and info["curve_input"] == "vgs"
    assert test is not None and len(test.X) > 0
    assert not set(np.round(test.col("vgs"), 9)) & set(np.round(train.col("vgs"), 9))


def test_random_split_still_available_and_unchanged(finfet_data):
    """Old behaviour, kept for RRAM and pilots: same rows as the previous DeviceData.split."""
    _train, val, test, info = split_for_training(finfet_data, {"split": "random",
                                                              "val_fraction": 0.2, "seed": 0})
    assert test is None and info["method"] == "random"
    idx = np.random.default_rng(0).permutation(len(finfet_data.X))
    np.testing.assert_array_equal(val.X, finfet_data.X[idx[:int(len(idx) * 0.2)]])
    _old_train, old_val = random_split(finfet_data, 0.2, 0)
    np.testing.assert_array_equal(old_val.X, val.X)


def test_no_split_key_means_random(finfet_data):
    _, _, test, info = split_for_training(finfet_data, {"seed": 1})
    assert test is None and info["method"] == "random"


@pytest.mark.parametrize("kwargs, msg", [
    ({"curve_input": "temperature"}, "not an input"),
    ({"curve_input": "vgs", "period": 2}, "at least 3"),
    ({"curve_input": "vgs", "val_slot": 7}, "val_slot"),
    ({"curve_input": "vgs", "val_slot": 2, "test_slot": 2}, "must differ"),
    ({"curve_input": "vgs", "period": 500}, "distinct"),
])
def test_bad_split_settings_are_rejected(finfet_data, kwargs, msg):
    with pytest.raises(ValueError, match=msg):
        curve_holdout_split(finfet_data, **kwargs)


def test_unknown_method_is_rejected(finfet_data):
    with pytest.raises(ValueError, match="unknown split method"):
        split_for_training(finfet_data, {"split": "by_magic"})
