"""Hard physics-constrained neural compact model (Hard-PCNN, model M4 in the team plan).

The drain current is built so that three physical laws hold *exactly*, by construction:

    a = (Vgs - mu) / sigma,   b = (Vgd - mu) / sigma,   Vgd = Vgs - Vds
    g(a, b)     = MLP_theta(a, b)                         (smooth: tanh or SiLU)
    h_sym(a, b) = z_mean + z_std * 1/2 [ g(a, b) + g(b, a) ]
    Ids         = Vds * exp( h_sym(a, b) )

1. Zero current at zero drain bias: Vds = 0  ->  Ids = 0 * exp(...) = 0, for every Vgs.
2. Source/drain (Gummel) symmetry: swapping source and drain maps Vgs -> Vgd, Vgd -> Vgs and
   Vds -> -Vds. Then a and b swap, h_sym does not change, so Ids -> -Ids:
       Ids(Vgs, Vds) = -Ids(Vgs - Vds, -Vds)
   This is why mu and sigma must be the SAME for Vgs and Vgd: otherwise a <-> b would not be
   a pure swap and the symmetry would break.
3. Sign / passivity: exp(.) > 0, so Ids has the sign of Vds (Ids * Vds >= 0).

The network learns h = ln(Ids / Vds), so its target spans a few units instead of the 8+
decades of Ids itself: the squared error on h is (approximately) the squared *relative*
error of Ids, which weights subthreshold and on-state currents equally.

g is bounded (tanh hidden layers, linear output), so exp(h_sym) cannot overflow at any bias
and no clamp is needed (a clamp would make the derivatives discontinuous).

Outputs other than the current (e.g. terminal charges qg, qd, qs) are predicted by an
ordinary ``CompactMLP`` "aux" network on the same inputs, so the model still serves every
output of a template. Charge-specific hard constraints are planned for P1.

Export: :meth:`PCNNHard.export_params` -> ``{"type": "pcnn_hard", ...}``. The torch-free
forward pass is :func:`neuralcompact.inference.numpy_predict`, the Verilog-A writer is
:func:`neuralcompact.export.verilog_a.to_verilog_a`.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import torch
from torch import nn

from .models import ACTIVATIONS, CompactMLP


def _mlp(n_in: int, hidden: list[int], activation: str) -> nn.Sequential:
    layers: list[nn.Module] = []
    width = n_in
    for h in hidden:
        layers += [nn.Linear(width, h), ACTIVATIONS[activation]()]
        width = h
    layers.append(nn.Linear(width, 1))
    net = nn.Sequential(*layers)
    for m in net:  # Glorot/Xavier init suits tanh (plan section 13.2, textbook 19.7)
        if isinstance(m, nn.Linear):
            nn.init.xavier_normal_(m.weight)
            nn.init.zeros_(m.bias)
    return net


def current_log_target(vds: np.ndarray, ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (h, mask) with h = ln(Ids / Vds) where it is defined.

    Rows with Vds = 0 (Ids is exactly 0 there, which the architecture already guarantees)
    and rows where Ids has the wrong sign (simulator noise) carry no information about h and
    are masked out of the loss.
    """
    vds = np.asarray(vds, dtype=float)
    ids = np.asarray(ids, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(vds != 0, ids / np.where(vds != 0, vds, 1.0), 0.0)
        mask = (vds != 0) & (ratio > 0) & np.isfinite(ratio)
        h = np.where(mask, np.log(np.where(mask, ratio, 1.0)), 0.0)
    return h, mask


class PCNNHard(nn.Module):
    def __init__(self, input_names: list[str], output_names: list[str], hidden: list[int],
                 activation: str = "tanh", current_output: str = "ids", vgs: str = "vgs",
                 vds: str = "vds", symmetric: bool = True,
                 aux_transforms: dict[str, str] | None = None, asinh_floor_rel: float = 1e-9):
        super().__init__()
        if activation not in ACTIVATIONS:
            raise ValueError(f"activation must be one of {list(ACTIVATIONS)}")
        for name, names in ((vgs, input_names), (vds, input_names),
                            (current_output, output_names)):
            if name not in names:
                raise ValueError(f"'{name}' not found in {names}")
        if len(input_names) != 2:
            raise ValueError("PCNNHard currently supports exactly two inputs (Vgs, Vds); "
                             "geometry/temperature inputs are planned for P1")

        self.input_names = list(input_names)
        self.output_names = list(output_names)
        self.activation = activation
        self.symmetric = symmetric  # False = ablation A3: hard I(0)=0 without symmetrisation
        self.i_vgs = input_names.index(vgs)
        self.i_vds = input_names.index(vds)
        self.j_cur = output_names.index(current_output)
        self.aux_outputs = [j for j in range(len(output_names)) if j != self.j_cur]

        self.net = _mlp(2, list(hidden), activation)
        for name in ("v_mean", "z_mean"):
            self.register_buffer(name, torch.zeros(()))
        for name in ("v_std", "z_std", "y_mag"):
            self.register_buffer(name, torch.ones(()))

        self.aux: CompactMLP | None = None
        if self.aux_outputs:
            transforms = aux_transforms or {}
            self.aux = CompactMLP(
                n_in=len(input_names), n_out=len(self.aux_outputs), hidden=list(hidden),
                activation=activation,
                output_transforms=[transforms.get(output_names[j], "linear")
                                   for j in self.aux_outputs],
                asinh_floor_rel=asinh_floor_rel)

    # ---- normalisation (fitted on the TRAINING split only) ---------------------------------
    def fit_normalisation(self, X: np.ndarray, Y: np.ndarray) -> None:
        X = np.asarray(X, dtype=float)
        Y = np.asarray(Y, dtype=float)
        vgs, vds = X[:, self.i_vgs], X[:, self.i_vds]
        # One shared scaler for Vgs and Vgd: required for the exact symmetry (see module doc).
        both = np.concatenate([vgs, vgs - vds])
        self.v_mean.fill_(float(both.mean()))
        self.v_std.fill_(max(float(both.std(ddof=1)), 1e-12))
        h, mask = current_log_target(vds, Y[:, self.j_cur])
        if mask.sum() < 2:
            raise ValueError("need at least two rows with Vds != 0 to fit the current model")
        self.z_mean.fill_(float(h[mask].mean()))
        self.z_std.fill_(max(float(h[mask].std(ddof=1)), 1e-12))
        self.y_mag.fill_(max(float(np.abs(Y[:, self.j_cur]).max()), 1e-30))
        if self.aux is not None:
            self.aux.fit_normalisation(X, Y[:, self.aux_outputs])

    # ---- forward ---------------------------------------------------------------------------
    def _ab(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        vgs, vds = x[:, self.i_vgs], x[:, self.i_vds]
        return (vgs - self.v_mean) / self.v_std, (vgs - vds - self.v_mean) / self.v_std

    def current_latent(self, x: torch.Tensor) -> torch.Tensor:
        """Standardised h_sym: what the data loss compares with the standardised ln(Ids/Vds)."""
        a, b = self._ab(x)
        g_ab = self.net(torch.stack([a, b], 1))[:, 0]
        if not self.symmetric:
            return g_ab
        g_ba = self.net(torch.stack([b, a], 1))[:, 0]
        return 0.5 * (g_ab + g_ba)

    def current(self, x: torch.Tensor) -> torch.Tensor:
        h = self.current_latent(x) * self.z_std + self.z_mean
        return x[:, self.i_vds] * torch.exp(h)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        cols: list[torch.Tensor | None] = [None] * len(self.output_names)
        cols[self.j_cur] = self.current(x)
        if self.aux is not None:
            y_aux = self.aux(x)
            for k, j in enumerate(self.aux_outputs):
                cols[j] = y_aux[:, k]
        return torch.stack(cols, 1)  # type: ignore[arg-type]

    def scaled(self, x: torch.Tensor) -> torch.Tensor:
        """Outputs divided by their max magnitude (O(1)): what the physics penalties use."""
        y = self(x)
        mag = torch.ones(len(self.output_names), dtype=y.dtype, device=y.device)
        mag[self.j_cur] = self.y_mag
        if self.aux is not None:
            mag[self.aux_outputs] = self.aux.y_mag
        return y / mag

    # ---- training interface (shared with CompactMLP) ---------------------------------------
    def latent_targets(self, X: torch.Tensor, Y: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Standardised targets and a 0/1 mask of which entries enter the data loss."""
        h, mask = current_log_target(X[:, self.i_vds].detach().cpu().numpy(),
                                     Y[:, self.j_cur].detach().cpu().numpy())
        Z = torch.zeros_like(Y)
        M = torch.ones_like(Y)
        Z[:, self.j_cur] = (torch.as_tensor(h, dtype=Y.dtype) - self.z_mean) / self.z_std
        M[:, self.j_cur] = torch.as_tensor(mask, dtype=Y.dtype)
        if self.aux is not None:
            Z[:, self.aux_outputs] = self.aux.to_latent(Y[:, self.aux_outputs])
        return Z, M

    def latent(self, x: torch.Tensor) -> torch.Tensor:
        cols: list[torch.Tensor | None] = [None] * len(self.output_names)
        cols[self.j_cur] = self.current_latent(x)
        if self.aux is not None:
            z_aux = self.aux.latent(x)
            for k, j in enumerate(self.aux_outputs):
                cols[j] = z_aux[:, k]
        return torch.stack(cols, 1)  # type: ignore[arg-type]

    # ---- export ----------------------------------------------------------------------------
    def export_params(self) -> dict[str, Any]:
        linears = [m for m in self.net if isinstance(m, nn.Linear)]
        return {
            "type": "pcnn_hard",
            "activation": self.activation,
            "n_inputs": len(self.input_names),
            "n_outputs": len(self.output_names),
            "current": {
                "output_index": self.j_cur, "vgs_index": self.i_vgs, "vds_index": self.i_vds,
                "symmetric": self.symmetric,
                "layers": [{"W": m.weight.detach().cpu().numpy().tolist(),
                            "b": m.bias.detach().cpu().numpy().tolist()} for m in linears],
                "v_mean": float(self.v_mean), "v_std": float(self.v_std),
                "z_mean": float(self.z_mean), "z_std": float(self.z_std),
            },
            "aux_outputs": list(self.aux_outputs),
            "aux": self.aux.export_params() if self.aux is not None else None,
        }
