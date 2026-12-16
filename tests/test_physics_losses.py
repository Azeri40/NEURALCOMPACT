"""M3 soft-PINN penalties and M5 Sobolev loss (training/physics_losses.py)."""

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from torch.func import functional_call

from neuralcompact.templates import get_template
from neuralcompact.templates.base import DeviceData
from neuralcompact.training.physics_losses import (
    Sobolev,
    SoftPhysics,
    ramp_factor,
    reference_derivatives,
)
from neuralcompact.training.splits import split_for_training
from neuralcompact.training.trainer import build_model, train

TPL = get_template("finfet")


@pytest.fixture(scope="module")
def splits():
    tr, va, _, _ = split_for_training(TPL.load_data("synthetic"), TPL.config("training"))
    return tr, va


class Analytic(torch.nn.Module):
    """Stand-in model with a closed-form current, exposing what the losses read."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.register_buffer("y_scale", torch.tensor([1e-9], dtype=torch.float64))
        self.register_buffer("z_std", torch.tensor([3.0], dtype=torch.float64))
        self.register_buffer("x_std", torch.tensor([0.3, 0.25], dtype=torch.float64))

    def current(self, x):
        return self.fn(x[:, 0], x[:, 1])


BOX = np.array([[-0.2, 0.0], [0.9, 0.8]])  # (Vgs, Vds) min / max rows
ALL_ON = {"zero_vds": 1.0, "symmetry": 1.0, "monotonic": 1.0, "points": 256}


def _soft(cfg=ALL_ON):
    return SoftPhysics(cfg, BOX, j=0, i_vgs=0, i_vds=1)


# ----------------------------------------------------------------------------- M3 penalties
def test_penalties_vanish_for_a_physical_current():
    """I = 1e-6 Vds exp(Vgs - Vds/2): zero at Vds = 0, Gummel-symmetric, rising in Vgs."""
    torch.manual_seed(0)
    terms = _soft().terms(Analytic(lambda vg, vd: 1e-6 * vd * torch.exp(vg - vd / 2)))
    assert set(terms) == {"zero_vds", "symmetry", "monotonic"}
    for name, v in terms.items():
        assert float(v.detach()) < 1e-24, name


@pytest.mark.parametrize("fn, broken, clean", [
    # a leak at Vds = 0 also breaks I(x) = -I(x'), so only monotonicity stays clean
    (lambda vg, vd: 1e-6 * vd * torch.exp(vg - vd / 2) + 1e-7, "zero_vds", ["monotonic"]),
    (lambda vg, vd: 1e-6 * vd * torch.exp(vg), "symmetry", ["zero_vds", "monotonic"]),
    (lambda vg, vd: 1e-6 * vd * torch.exp(-vg + vd / 2), "monotonic", ["zero_vds", "symmetry"]),
])
def test_each_penalty_catches_its_own_violation(fn, broken, clean):
    torch.manual_seed(0)
    terms = {k: float(v.detach()) for k, v in _soft().terms(Analytic(fn)).items()}
    assert terms[broken] > 1e-3
    for name in clean:
        assert terms[name] < 1e-20, (broken, name)


def test_zero_weight_switches_a_penalty_off():
    soft = _soft({"zero_vds": 0.1, "symmetry": 0, "monotonic": 0})
    assert set(soft.terms(Analytic(lambda vg, vd: vd * vg))) == {"zero_vds"}
    assert not _soft({"zero_vds": 0, "symmetry": 0, "monotonic": 0}).active


def test_collocation_points_cover_the_training_box():
    torch.manual_seed(0)
    xc = _soft().collocation()
    assert xc.shape == (256, 2)
    assert torch.all(xc[:, 0] >= -0.2) and torch.all(xc[:, 0] <= 0.9)
    assert torch.all(xc[:, 1] >= 0.0) and torch.all(xc[:, 1] <= 0.8)


# ----------------------------------------------------------------------------- M5 references
def _grid(fn):
    vg, vd = np.linspace(0, 0.8, 9), np.linspace(0, 0.8, 5)
    g, d = np.meshgrid(vg, vd, indexing="ij")
    X = np.stack([g.ravel(), d.ravel()], 1)
    return DeviceData(X, fn(X[:, 0], X[:, 1])[:, None], ["vgs", "vds"], ["ids"], "test", {})


def test_reference_derivatives_are_exact_for_a_bilinear_current():
    data = _grid(lambda vg, vd: 2.0 * vg + 3.0 * vg * vd)
    gm, gds, gm_ok, gds_ok = reference_derivatives(data)
    assert gm_ok.all() and gds_ok.all()
    np.testing.assert_allclose(gm, 2.0 + 3.0 * data.col("vds"), atol=1e-12)
    np.testing.assert_allclose(gds, 3.0 * data.col("vgs"), atol=1e-12)


def test_reference_derivatives_skip_lines_with_one_point():
    data = _grid(lambda vg, vd: vg * vd)
    lone = DeviceData(np.vstack([data.X, [[0.45, 0.3]]]), np.vstack([data.Y, [[0.135]]]),
                      data.input_names, data.output_names, "test", {})
    _, _, gm_ok, gds_ok = reference_derivatives(lone)
    assert not gm_ok[-1] and not gds_ok[-1]   # Vds = 0.3 and Vgs = 0.45 lines have 1 point
    assert gm_ok[:-1].all() and gds_ok[:-1].all()


def test_sobolev_loss_is_zero_when_derivatives_match():
    fn = lambda vg, vd: 1e-4 * (vg + 2.0 * vg * vd)
    data = _grid(fn)
    sob = Sobolev({"weight": 1.0}, data, "ids", "vgs", "vds")
    x = torch.as_tensor(data.X)
    idx = torch.arange(len(x))
    assert float(sob.loss(Analytic(fn), x, idx).detach()) < 1e-20
    assert float(sob.loss(Analytic(lambda vg, vd: 1.1 * fn(vg, vd)), x, idx).detach()) > 1e-3


def test_sobolev_uses_only_the_rows_it_is_given(splits):
    """Reference derivatives come from the training split: held-out curves never enter."""
    tr, _ = splits
    sob = Sobolev({}, tr, "ids", "vgs", "vds")
    assert len(sob.gm) == len(tr.X)


# ----------------------------------------------------------------------------- gradients
def _gradcheck_loss(model, loss_of_model):
    """gradcheck d(loss)/d(last-layer weights) in float64 (plan: custom losses, Sobolev)."""
    params = dict(model.named_parameters())
    name = [k for k in params if k.endswith("weight")][-1]

    def f(w):
        return loss_of_model(lambda: functional_call(model, {**params, name: w}, ()),
                             {**params, name: w})

    return torch.autograd.gradcheck(f, (params[name].detach().clone().requires_grad_(True),))


def test_gradcheck_soft_penalties(splits):
    tr, _ = splits
    model = build_model(TPL, {**TPL.config("model"), "type": "pinn_soft", "hidden": [4]})
    model.fit_normalisation(tr.X, tr.Y)
    soft = SoftPhysics({**ALL_ON, "points": 16}, tr.X, 0, 0, 1)
    torch.manual_seed(0)
    xc = soft.collocation()

    class Bound(torch.nn.Module):  # current/y_scale/z_std/x_std of the model, given params
        def __init__(self, p):
            super().__init__()
            self.p = p
            self.y_scale, self.z_std, self.x_std = model.y_scale, model.z_std, model.x_std

        def current(self, x):
            return functional_call(model, self.p, (x,))[:, 0]

    assert _gradcheck_loss(model, lambda _, p: sum(soft.terms(Bound(p), xc).values()))


def test_gradcheck_sobolev(splits):
    tr, _ = splits
    model = build_model(TPL, {**TPL.config("model"), "type": "pcnn_sobolev", "hidden": [4]})
    model.fit_normalisation(tr.X, tr.Y)
    sob = Sobolev({}, tr, "ids", "vgs", "vds")
    idx = torch.arange(0, len(tr.X), 50)
    x = torch.as_tensor(tr.X[idx.numpy()])

    class Bound(torch.nn.Module):
        def __init__(self, p):
            super().__init__()
            self.p = p

        def current(self, x):
            return functional_call(model, self.p, (x,), strict=False)[:, 0]

    assert _gradcheck_loss(model, lambda _, p: sob.loss(Bound(p), x, idx))


# ----------------------------------------------------------------------------- training
SMALL_MLP = {**TPL.config("model"), "hidden": [16, 16]}


def _violations(model, tr):
    torch.manual_seed(123)
    soft = SoftPhysics(ALL_ON, tr.X, 0, 0, 1)
    return {k: float(v.detach()) for k, v in soft.terms(model, soft.collocation()).items()}


@pytest.mark.parametrize("term", ["symmetry", "zero_vds"])
def test_each_soft_penalty_reduces_its_violation(splits, term):
    """Each penalty pushes its own violation down compared with the plain MLP (same seed)."""
    cfg = {"epochs": 60, "lr": 3e-3, "seed": 0, "physics_weights": {"smoothness": 0}}
    only = {"zero_vds": 0.0, "symmetry": 0.0, "monotonic": 0.0, term: 1.0, "start": 0.0}
    mlp, _ = train(TPL, *splits, {**SMALL_MLP, "type": "mlp"}, cfg)
    pinn, _ = train(TPL, *splits, {**SMALL_MLP, "type": "pinn_soft"},
                    {**cfg, "soft_physics": only})
    assert _violations(pinn, splits[0])[term] < 0.5 * _violations(mlp, splits[0])[term]


def test_soft_physics_rejects_the_pcnn(splits):
    with pytest.raises(ValueError, match="built in"):
        train(TPL, *splits, {"type": "pcnn_hard", "hidden": [4]},
              {"epochs": 1, "soft_physics": {"zero_vds": 1.0}})


def test_sobolev_and_soft_runs_resume_exactly(splits, tmp_path):
    for kind in ("pinn_soft", "pcnn_sobolev"):
        model_cfg = {**SMALL_MLP, "type": kind, "hidden": [8]}
        cfg = {"epochs": 12, "lr": 3e-3, "seed": 1, "eval_every": 3, "checkpoint_every": 5}
        straight, info_s = train(TPL, *splits, model_cfg, cfg, checkpoint_dir=tmp_path / kind / "a")
        train(TPL, *splits, model_cfg, {**cfg, "stop_at_epoch": 6},
              checkpoint_dir=tmp_path / kind / "b")
        resumed, info_r = train(TPL, *splits, model_cfg, cfg,
                                checkpoint_dir=tmp_path / kind / "b", resume=True)
        assert info_r["history"] == info_s["history"], kind
        for k, v in straight.state_dict().items():
            assert torch.equal(v, resumed.state_dict()[k]), (kind, k)


# ----------------------------------------------------------------------------- warm start
def test_ramp_factor_warm_start_schedule():
    assert ramp_factor(0, 100, 0.5, 0.1) == 0.0
    assert ramp_factor(49, 100, 0.5, 0.1) == 0.0
    assert ramp_factor(55, 100, 0.5, 0.1) == pytest.approx(0.5)
    assert ramp_factor(60, 100, 0.5, 0.1) == pytest.approx(1.0)
    assert ramp_factor(99, 100, 0.5, 0.1) == 1.0
    assert ramp_factor(0, 100, 0.0, 0.0) == 1.0  # start 0, no ramp: on from the first epoch


@pytest.mark.parametrize("kind", ["pinn_soft", "pcnn_sobolev"])
def test_best_weights_come_from_the_physics_phase(splits, kind):
    """The restored model must have trained with the extra loss on (M5 is not silently M4)."""
    cfg = {"epochs": 20, "lr": 3e-3, "seed": 0, "eval_every": 2,
           "physics_weights": {"smoothness": 0}}
    _, info = train(TPL, *splits, {**SMALL_MLP, "type": kind, "hidden": [8]}, cfg)
    assert info["best_epoch"] >= 10   # default start = 0.5 x 20 epochs
