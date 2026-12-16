"""Hard-PCNN: exact physics constraints, gradients, and export equivalence (float64)."""

import re

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.inference import numpy_predict
from neuralcompact.physics import checks
from neuralcompact.templates import get_template
from neuralcompact.training.pcnn import PCNNHard, current_log_target
from neuralcompact.training.splits import split_for_training
from neuralcompact.training.trainer import build_model, masked_mse, train


@pytest.fixture(scope="module")
def tpl():
    return get_template("finfet")


@pytest.fixture(scope="module")
def data(tpl):
    return tpl.load_data("synthetic")


def _model(tpl, data, symmetric=True, seed=0, hidden=(16, 16)):
    torch.manual_seed(seed)
    m = build_model(tpl, {**tpl.config("model"), "type": "pcnn_hard", "hidden": list(hidden),
                          "pcnn": {"symmetric": symmetric}})
    m.fit_normalisation(data.X, data.Y)
    return m.eval()


def _random_bias(n=2000, seed=1, lo=-1.0, hi=1.0):
    return torch.as_tensor(np.random.default_rng(seed).uniform(lo, hi, (n, 2)),
                           dtype=torch.float64)


# ---- exact constraints -----------------------------------------------------------------------
def test_current_is_exactly_zero_at_zero_vds_for_every_vgs(tpl, data):
    m = _model(tpl, data)
    x = torch.stack([torch.linspace(-1.5, 1.5, 301, dtype=torch.float64),
                     torch.zeros(301, dtype=torch.float64)], 1)
    with torch.no_grad():
        assert torch.all(m(x)[:, 0] == 0.0)


def test_gummel_symmetry_holds_to_rounding_error(tpl, data):
    m = _model(tpl, data)
    x = _random_bias()
    xs = torch.stack([x[:, 0] - x[:, 1], -x[:, 1]], 1)  # swap source and drain
    with torch.no_grad():
        i, i_sw = m(x)[:, 0], m(xs)[:, 0]
    assert float((i + i_sw).abs().max() / i.abs().max()) < 1e-12


def test_current_has_the_sign_of_vds(tpl, data):
    m = _model(tpl, data)
    x = _random_bias()
    with torch.no_grad():
        assert torch.all(m(x)[:, 0] * x[:, 1] >= 0)


def test_no_overflow_far_outside_the_training_range(tpl, data):
    m = _model(tpl, data)
    with torch.no_grad():
        y = m(_random_bias(lo=-20.0, hi=20.0))
    assert torch.isfinite(y).all()


def test_unsymmetrised_variant_keeps_zero_current_but_not_symmetry(tpl, data):
    """Ablation A3: hard I(Vds=0)=0 only. Symmetry is no longer guaranteed."""
    m = _model(tpl, data, symmetric=False)
    x = _random_bias()
    xs = torch.stack([x[:, 0] - x[:, 1], -x[:, 1]], 1)
    with torch.no_grad():
        assert torch.all(m(torch.stack([x[:, 0], 0 * x[:, 1]], 1))[:, 0] == 0.0)
        err = float((m(x)[:, 0] + m(xs)[:, 0]).abs().max() / m(x)[:, 0].abs().max())
    assert err > 1e-6


# ---- normalisation and loss -----------------------------------------------------------------
def test_vgs_and_vgd_share_one_scaler_fitted_on_train_rows(tpl, data):
    train_d, _, _, _ = split_for_training(data, tpl.config("training"))
    m = _model(tpl, train_d)
    vgs, vds = train_d.col("vgs"), train_d.col("vds")
    both = np.concatenate([vgs, vgs - vds])
    assert float(m.v_mean) == pytest.approx(both.mean(), rel=1e-12)
    assert float(m.v_std) == pytest.approx(both.std(ddof=1), rel=1e-12)


def test_log_target_masks_zero_vds_and_wrong_sign():
    h, mask = current_log_target(np.array([0.0, 0.1, 0.1, -0.1]),
                                 np.array([0.0, 1e-6, -1e-9, -2e-6]))
    assert mask.tolist() == [False, True, False, True]
    assert h[1] == pytest.approx(np.log(1e-5))
    assert h[3] == pytest.approx(np.log(2e-5))


def test_masked_mse_equals_plain_mse_with_full_mask():
    p, t = torch.randn(50, 3, dtype=torch.float64), torch.randn(50, 3, dtype=torch.float64)
    assert torch.allclose(masked_mse(p, t, torch.ones_like(p)), torch.mean((p - t) ** 2))


def test_masked_rows_do_not_affect_the_loss():
    p, t = torch.randn(10, 1, dtype=torch.float64), torch.randn(10, 1, dtype=torch.float64)
    mask = torch.ones_like(p)
    mask[:3] = 0
    p2 = p.clone()
    p2[:3] += 100.0
    assert torch.equal(masked_mse(p, t, mask), masked_mse(p2, t, mask))


# ---- gradients (textbook 20.9) ---------------------------------------------------------------
def test_gradcheck_current_wrt_bias(tpl, data):
    """Autograd gm = dI/dVgs and gds = dI/dVds match finite differences (float64)."""
    m = _model(tpl, data, hidden=(8, 8))
    x = _random_bias(n=12).requires_grad_(True)
    assert torch.autograd.gradcheck(lambda v: m.current(v), (x,), eps=1e-6, atol=1e-9 * 1e-4)


def test_gradcheck_masked_loss():
    p = torch.randn(8, 2, dtype=torch.float64, requires_grad=True)
    t = torch.randn(8, 2, dtype=torch.float64)
    mask = (torch.rand(8, 2) > 0.3).double()
    assert torch.autograd.gradcheck(lambda q: masked_mse(q, t, mask), (p,))


# ---- training --------------------------------------------------------------------------------
def test_training_reduces_validation_loss(tpl, data):
    train_d, val_d, _, _ = split_for_training(data, tpl.config("training"))
    cfg = {**tpl.config("model"), "type": "pcnn_hard", "hidden": [32, 32]}
    _, info = train(tpl, train_d, val_d, cfg, {"epochs": 60, "lr": 3e-3, "seed": 0,
                                               "batch_size": 256, "log_every": 10})
    hist = [h["val_latent_mse"] for h in info["history"]]
    assert hist[-1] < 0.5 * hist[0]


def test_unknown_model_type_is_rejected(tpl):
    with pytest.raises(ValueError, match="unknown model type"):
        build_model(tpl, {"type": "transformer"})


def test_pcnn_rejects_missing_inputs(tpl):
    with pytest.raises(ValueError, match="not found"):
        PCNNHard(["vg", "vd"], tpl.outputs, [8])


# ---- export equivalence: PyTorch == numpy == Verilog-A ---------------------------------------
def test_numpy_inference_matches_torch(tpl, data):
    m = _model(tpl, data)
    x = _random_bias()
    with torch.no_grad():
        y_t = m(x).numpy()
    y_n = numpy_predict(m.export_params())(x.numpy())
    scale = np.abs(y_t).max(0)
    assert np.max(np.abs(y_n - y_t) / scale) < 1e-12


def _eval_verilog_a(va: str, vgs: np.ndarray, vds: np.ndarray, n_out: int) -> np.ndarray:
    """Evaluate the analog block's assignments in Python (stands in for OpenVAF + ngspice)."""
    env = {"tanh": np.tanh, "exp": np.exp, "sinh": np.sinh, "ln": np.log,
           "VGS": vgs, "VDS": vds}
    body = va.split("analog begin", 1)[1]
    for line in body.splitlines():
        line = line.split("//", 1)[0].strip()
        match = re.fullmatch(r"(\w+) = (.+);", line)
        if not match:
            continue
        expr = match.group(2).replace("V(g,s)", "VGS").replace("V(d,s)", "VDS")
        env[match.group(1)] = eval(expr, {"__builtins__": {}}, env)
    return np.stack([np.broadcast_to(env[f"y{j}"], vgs.shape) for j in range(n_out)], 1)


@pytest.mark.parametrize("model_type", ["pcnn_hard", "mlp"])
def test_verilog_a_matches_numpy(tpl, data, model_type):
    torch.manual_seed(0)
    m = build_model(tpl, {**tpl.config("model"), "type": model_type, "hidden": [8, 8]})
    m.fit_normalisation(data.X, data.Y)
    params = m.export_params()
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    x = _random_bias(n=500, lo=-0.2, hi=0.9).numpy()
    y_va = _eval_verilog_a(va, x[:, 0], x[:, 1], len(tpl.outputs))
    y_np = numpy_predict(params)(x)
    # 12 significant digits are written to the .va file
    assert np.max(np.abs(y_va - y_np) / np.abs(y_np).max(0)) < 1e-9


def test_pcnn_verilog_a_declares_every_variable(tpl, data):
    m = _model(tpl, data, hidden=(4,))
    va = to_verilog_a(m.export_params(), tpl.inputs, tpl.outputs, tpl.spec["export"])
    declared = set(re.search(r"real (.+);", va).group(1).split(", "))
    assigned = set(re.findall(r"^\s*(\w+) = ", va, flags=re.MULTILINE))
    assert assigned <= declared
    assert "I(d,s) <+ y0;" in va and "exp(pc_h)" in va


# ---- physics checks used in the benchmark -----------------------------------------------------
def test_physics_checks_pass_for_pcnn_and_catch_violations(tpl, data):
    m = _model(tpl, data)
    predict = numpy_predict(m.export_params())
    vg = np.linspace(-0.2, 0.9, 100)
    assert checks.zero_current_at_zero_vds(predict, vg, 0, 1, 2, 0)["passed"]
    x = _random_bias().numpy()
    assert checks.gummel_symmetry(predict, x, 0, 1, 0, rel_tol=1e-12)["passed"]

    def broken(X):  # current with an offset at Vds = 0 and no symmetry
        return np.stack([1e-6 + 0 * X[:, 0] + 1e-5 * X[:, 1]], 1)

    assert not checks.zero_current_at_zero_vds(broken, vg, 0, 1, 2, 0, tol=1e-9)["passed"]
    assert not checks.gummel_symmetry(broken, x, 0, 1, 0)["passed"]
