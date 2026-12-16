"""Classical baselines M1a (Polynomial Ridge) and M1b (LightGBM), team plan 13.2.

They show how far plain regression gets on the same data, split and metrics as the neural
models: a lower bound that the deep-learning models have to beat.

Targets (plan 13.1)
    The drain current spans 8+ decades, so the current output is fitted as ``log10(Ids)`` on
    the rows where Ids can be logged (Vds > 0 and Ids > 0). The prediction is ``10**f(x)``.
    Other outputs (terminal charges) are fitted on standardised linear values.
    There are no physics constraints: the prediction at Vds = 0 is ``10**f > 0``, not 0. That
    is the point of a baseline; the physics checks report it.

M1a Polynomial Ridge (textbook Ch. 4.8, 5.1, 5.5, 3.2)
    inputs -> standardise (train mean/std) -> all monomials up to ``degree``
           -> standardise features -> Ridge(alpha)
    ``degree`` (3-7) and ``alpha`` are chosen per output by *grouped* K-fold cross-validation
    on the training curves only: a fold holds out whole curves (all rows with one Vgs), the
    same idea as the curve-holdout split, so the CV score is not flattered by neighbouring
    bias points. The validation and test splits are never seen while choosing.
    Export is plain numpy (monomial powers + coefficients), so prediction needs no sklearn.

M1b LightGBM (textbook Ch. 11.3, 11.6)
    One gradient-boosted tree ensemble per output. Trees are piecewise constant, so gm and
    gds are zero or undefined almost everywhere: LightGBM is an accuracy reference only and is
    never exported to Verilog-A (plan 13.2). The number of trees is set by early stopping on
    the validation split, the same role validation plays for the neural models (best epoch).

Fitting needs scikit-learn and lightgbm (``pip install -e ".[baselines]"``); prediction of a
Poly Ridge model needs only numpy. Nothing here imports torch.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from neuralcompact.templates.base import DeviceData

BASELINE_TYPES = ("poly_ridge", "lgbm")
DEFAULT_DEGREES = (3, 4, 5, 6, 7)
DEFAULT_ALPHAS = tuple(10.0 ** k for k in range(-8, 3))  # 1e-8 ... 1e2
DEFAULT_LGBM = {"n_estimators": 3000, "learning_rate": 0.05, "num_leaves": 15,
                "min_child_samples": 5, "early_stopping_rounds": 200}


# ----------------------------------------------------------------------------- targets
def _current_mask(data: DeviceData, current: str, vds: str | None) -> np.ndarray:
    """Rows where log10(Ids) is defined: Ids > 0 and (if the device has it) Vds != 0."""
    keep = data.col(current) > 0
    if vds and vds in data.input_names:
        keep &= data.col(vds) != 0
    return keep


def _targets(data: DeviceData, model_cfg: dict[str, Any]
             ) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Per output: (transform, row mask, latent target on those rows)."""
    current = model_cfg.get("current_output", "ids")
    vds = model_cfg.get("vds", "vds")
    out = []
    for j, name in enumerate(data.output_names):
        if name == current:
            keep = _current_mask(data, current, vds)
            out.append(("log10", keep, np.log10(data.Y[keep, j])))
        else:
            out.append(("linear", np.ones(len(data.X), bool), data.Y[:, j]))
    return out


def _curve_groups(data: DeviceData, train_cfg: dict[str, Any]) -> np.ndarray:
    """Group id per row = the curve it belongs to (same input as the curve-holdout split)."""
    split = train_cfg.get("split") or {}
    name = split.get("curve_input", data.input_names[0])
    return np.round(data.col(name), split.get("decimals", 9))


# ----------------------------------------------------------------------------- Poly Ridge
def _poly_design(Xs: np.ndarray, powers: np.ndarray) -> np.ndarray:
    """Monomials prod_i x_i**p_i for every row of ``powers`` (no bias column)."""
    return np.prod(Xs[:, None, :] ** powers[None, :, :], axis=2)


def _fit_ridge(F: np.ndarray, y: np.ndarray, alpha: float):
    """Standardise features, fit Ridge, fold the scaling back into (coef, intercept)."""
    from sklearn.linear_model import Ridge

    mu, sd = F.mean(0), F.std(0)
    sd = np.where(sd > 0, sd, 1.0)
    r = Ridge(alpha=alpha).fit((F - mu) / sd, y)
    coef = r.coef_ / sd
    return coef, float(r.intercept_ - coef @ mu)


def fit_poly_ridge(train: DeviceData, model_cfg: dict[str, Any], train_cfg: dict[str, Any]
                   ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fit M1a; returns (export params, info). See the module docstring."""
    from sklearn.model_selection import GroupKFold
    from sklearn.preprocessing import PolynomialFeatures

    cfg = model_cfg.get("poly_ridge", {})
    degrees = tuple(cfg.get("degrees", DEFAULT_DEGREES))
    alphas = tuple(cfg.get("alphas", DEFAULT_ALPHAS))
    n_folds = int(cfg.get("cv_folds", 5))

    x_mean, x_std = train.X.mean(0), train.X.std(0)
    x_std = np.where(x_std > 0, x_std, 1.0)
    Xs = (train.X - x_mean) / x_std
    groups = _curve_groups(train, train_cfg)
    n_in = Xs.shape[1]
    powers = {d: PolynomialFeatures(d, include_bias=False).fit(Xs[:1]).powers_ for d in degrees}
    design = {d: _poly_design(Xs, powers[d]) for d in degrees}

    outputs, selection = [], {}
    for name, (transform, keep, y) in zip(train.output_names, _targets(train, model_cfg),
                                          strict=True):
        g = groups[keep]
        folds = list(GroupKFold(n_splits=min(n_folds, len(np.unique(g)))).split(y, y, g))
        best = (np.inf, None, None)
        scores: dict[str, float] = {}
        for d in degrees:
            F = design[d][keep]
            for a in alphas:
                mse = 0.0
                for tr, va in folds:
                    coef, b0 = _fit_ridge(F[tr], y[tr], a)
                    mse += float(np.sum((F[va] @ coef + b0 - y[va]) ** 2))
                rmse = float(np.sqrt(mse / len(y)))
                scores[f"degree={d},alpha={a:g}"] = rmse
                if rmse < best[0]:
                    best = (rmse, d, a)
        cv_rmse, d, a = best
        coef, b0 = _fit_ridge(design[d][keep], y, a)
        outputs.append({"name": name, "transform": transform, "degree": d, "alpha": a,
                        "powers": powers[d].tolist(), "coef": coef.tolist(), "intercept": b0})
        selection[name] = {"degree": d, "alpha": a, "cv_rmse": cv_rmse,
                           "cv_rmse_unit": "decades" if transform == "log10" else "output units",
                           "grid": scores}

    params = {"type": "poly_ridge", "n_inputs": n_in, "n_outputs": len(outputs),
              "x_mean": x_mean.tolist(), "x_std": x_std.tolist(), "outputs": outputs}
    return params, {"selection": selection, "cv": f"GroupKFold({n_folds}) over training curves"}


# ----------------------------------------------------------------------------- LightGBM
def fit_lgbm(train: DeviceData, val: DeviceData, model_cfg: dict[str, Any],
             train_cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fit M1b; returns (export params, info). See the module docstring."""
    import lightgbm as lgb

    cfg = {**DEFAULT_LGBM, **model_cfg.get("lgbm", {})}
    stop_rounds = int(cfg.pop("early_stopping_rounds"))
    n_rounds = int(cfg.pop("n_estimators"))
    seed = int(train_cfg.get("seed", 0))
    lgb_params = {"objective": "regression", "metric": "l2", **cfg, "seed": seed,
                  "deterministic": True, "force_row_wise": True, "num_threads": 1,
                  "verbose": -1}
    outputs, selection = [], {}
    for j, ((transform, keep, y), (_, vkeep, vy)) in enumerate(
            zip(_targets(train, model_cfg), _targets(val, model_cfg), strict=True)):
        name = train.output_names[j]
        # linear outputs are standardised so the default tree settings suit every output
        m, s = (0.0, 1.0) if transform == "log10" else (float(y.mean()), float(y.std() or 1.0))
        dtrain = lgb.Dataset(train.X[keep], (y - m) / s)
        dval = lgb.Dataset(val.X[vkeep], (vy - m) / s, reference=dtrain)
        booster = lgb.train(lgb_params, dtrain, num_boost_round=n_rounds, valid_sets=[dval],
                            callbacks=[lgb.early_stopping(stop_rounds, verbose=False)])
        n_trees = int(booster.best_iteration or booster.num_trees())
        outputs.append({"name": name, "transform": transform, "y_mean": m, "y_std": s,
                        "model": booster.model_to_string(num_iteration=n_trees)})
        best_val = float(np.sqrt(booster.best_score["valid_0"]["l2"]) * s)
        selection[name] = {"n_trees": n_trees, "val_rmse": best_val,
                           "val_rmse_unit": "decades" if transform == "log10" else "output units"}

    params = {"type": "lgbm", "n_inputs": train.X.shape[1], "n_outputs": len(outputs),
              "settings": {**cfg, "n_estimators": n_rounds,
                           "early_stopping_rounds": stop_rounds},
              "outputs": outputs}
    return params, {"selection": selection,
                    "early_stopping": f"{stop_rounds} rounds on the validation split"}


# ----------------------------------------------------------------------------- entry point
def fit_baseline(train: DeviceData, val: DeviceData, model_cfg: dict[str, Any],
                 train_cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fit the baseline named by ``model_cfg["type"]``; returns (export params, train info).

    ``train info`` uses the same keys as the neural trainer where they make sense, so run
    records look alike in the dashboard.
    """
    kind = model_cfg.get("type")
    t0 = time.perf_counter()
    if kind == "poly_ridge":
        params, extra = fit_poly_ridge(train, model_cfg, train_cfg)
        n_params = sum(len(o["coef"]) + 1 for o in params["outputs"])
    elif kind == "lgbm":
        params, extra = fit_lgbm(train, val, model_cfg, train_cfg)
        n_params = sum(_n_leaves(o["model"]) for o in params["outputs"])
    else:
        raise ValueError(f"unknown baseline type '{kind}' (expected one of {BASELINE_TYPES})")
    info = {"history": [], "train_seconds": time.perf_counter() - t0, "n_params": n_params,
            "epochs_run": 0, "best_epoch": None, "stopped_early": False, "interrupted": False,
            "resumed_from_epoch": None, "restored_best": False, **extra}
    return params, info


def _n_leaves(model_str: str) -> int:
    """Total leaf count of a LightGBM model string (its "parameter" count)."""
    return sum(int(line.split("=", 1)[1]) for line in model_str.splitlines()
               if line.startswith("num_leaves="))


# ----------------------------------------------------------------------------- prediction
def baseline_predict(params: dict[str, Any]):
    """Numpy prediction function for ``poly_ridge`` / ``lgbm`` export params."""
    kind = params["type"]
    if kind == "lgbm":
        import lightgbm as lgb

        boosters = [lgb.Booster(model_str=o["model"]) for o in params["outputs"]]
    elif kind == "poly_ridge":
        xm, xs = np.asarray(params["x_mean"]), np.asarray(params["x_std"])
        terms = [(np.asarray(o["powers"]), np.asarray(o["coef"]), o["intercept"])
                 for o in params["outputs"]]
    else:
        raise ValueError(f"not a baseline: {kind}")

    def predict(X: np.ndarray) -> np.ndarray:
        X = np.atleast_2d(np.asarray(X, dtype=float))
        y = np.empty((len(X), params["n_outputs"]))
        for j, o in enumerate(params["outputs"]):
            if kind == "poly_ridge":
                P, coef, b0 = terms[j]
                z = _poly_design((X - xm) / xs, P) @ coef + b0
            else:
                z = boosters[j].predict(X) * o["y_std"] + o["y_mean"]
            y[:, j] = 10.0 ** z if o["transform"] == "log10" else z
        return y

    predict.zero_offsets = {}
    return predict
