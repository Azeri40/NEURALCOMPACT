"""Neural compact model architecture (PyTorch).

``CompactMLP`` maps physical terminal quantities to physical outputs:

    x_phys -> standardise -> MLP -> de-standardise -> inverse output transform -> y_phys

Output transforms let one network fit quantities spanning many decades:
  - ``linear``: y = z * scale
  - ``asinh``:  y = scale * sinh(z)   (signed log-like; good for currents)

``hard_zero_outputs`` builds I(0) = 0 into the architecture by returning g(x) - g(0) for the
listed outputs, so that constraint holds exactly rather than approximately.

Everything needed for export is in :meth:`CompactMLP.export_params`; the torch-free forward
pass over those params is :func:`neuralcompact.inference.numpy_predict`.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import torch
from torch import nn

# relu is only the ablation negative control (plan A7): its kinked derivative is bad for SPICE
ACTIVATIONS = {"tanh": nn.Tanh, "softplus": nn.Softplus, "silu": nn.SiLU, "relu": nn.ReLU}


class CompactMLP(nn.Module):
    def __init__(self, n_in: int, n_out: int, hidden: list[int], activation: str = "tanh",
                 output_transforms: list[str] | None = None,
                 hard_zero_outputs: list[int] | None = None,
                 asinh_floor_rel: float = 1e-9):
        super().__init__()
        if activation not in ACTIVATIONS:
            raise ValueError(f"activation must be one of {list(ACTIVATIONS)}")
        layers: list[nn.Module] = []
        width = n_in
        for h in hidden:
            layers += [nn.Linear(width, h), ACTIVATIONS[activation]()]
            width = h
        layers.append(nn.Linear(width, n_out))
        self.net = nn.Sequential(*layers)
        self.activation = activation
        self.output_transforms = output_transforms or ["linear"] * n_out
        self.hard_zero_outputs = hard_zero_outputs or []
        self.asinh_floor_rel = asinh_floor_rel
        for name, n in (("x_mean", n_in), ("x_std", n_in), ("z_mean", n_out), ("z_std", n_out),
                        ("y_scale", n_out), ("y_mag", n_out)):
            self.register_buffer(name, torch.zeros(n) if "mean" in name else torch.ones(n))

    # ---- transforms ------------------------------------------------------------------------
    def to_latent(self, y: torch.Tensor) -> torch.Tensor:
        """Physical outputs -> standardised latent targets (used for the data loss)."""
        cols = []
        for j, t in enumerate(self.output_transforms):
            u = y[:, j] / self.y_scale[j]
            cols.append(torch.asinh(u) if t == "asinh" else u)
        z = torch.stack(cols, dim=1)
        return (z - self.z_mean) / self.z_std

    def from_latent(self, z: torch.Tensor) -> torch.Tensor:
        z = z * self.z_std + self.z_mean
        cols = []
        for j, t in enumerate(self.output_transforms):
            u = torch.sinh(z[:, j]) if t == "asinh" else z[:, j]
            cols.append(u * self.y_scale[j])
        return torch.stack(cols, dim=1)

    def latent_targets(self, X: torch.Tensor, Y: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Standardised targets and a 0/1 loss mask (all ones here; see ``PCNNHard``)."""
        Z = self.to_latent(Y)
        return Z, torch.ones_like(Z)

    def fit_normalisation(self, X: np.ndarray, Y: np.ndarray) -> None:
        X_t = torch.as_tensor(X, dtype=self.x_mean.dtype)
        Y_t = torch.as_tensor(Y, dtype=self.x_mean.dtype)
        self.x_mean.copy_(X_t.mean(0))
        self.x_std.copy_(X_t.std(0).clamp_min(1e-12))
        # asinh is linear below y_scale and logarithmic above it, so put the knee near the
        # smallest magnitude that matters (default 1e-9 x max): subthreshold currents then
        # keep their log resolution.
        self.y_mag.copy_(Y_t.abs().amax(0).clamp_min(1e-30))
        for j, t in enumerate(self.output_transforms):
            self.y_scale[j] = self.y_mag[j] * (self.asinh_floor_rel if t == "asinh" else 1.0)
        self.z_mean.zero_()
        self.z_std.fill_(1.0)
        z = self.to_latent(Y_t)
        self.z_mean.copy_(z.mean(0))
        self.z_std.copy_(z.std(0).clamp_min(1e-12))

    # ---- forward ---------------------------------------------------------------------------
    def latent(self, x: torch.Tensor) -> torch.Tensor:
        return self.net((x - self.x_mean) / self.x_std)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = self.from_latent(self.latent(x))
        if self.hard_zero_outputs:
            y0 = self.from_latent(self.latent(torch.zeros_like(x[:1])))
            mask = torch.zeros(y.shape[1], dtype=y.dtype, device=y.device)
            mask[self.hard_zero_outputs] = 1.0
            y = y - y0 * mask
        return y

    def scaled(self, x: torch.Tensor) -> torch.Tensor:
        """Physical outputs divided by their max magnitude (O(1)): what penalties operate on."""
        return self(x) / self.y_mag

    # ---- export ----------------------------------------------------------------------------
    def export_params(self) -> dict[str, Any]:
        linears = [m for m in self.net if isinstance(m, nn.Linear)]
        return {
            "activation": self.activation,
            "layers": [{"W": m.weight.detach().cpu().numpy().tolist(),
                        "b": m.bias.detach().cpu().numpy().tolist()} for m in linears],
            "x_mean": self.x_mean.tolist(), "x_std": self.x_std.tolist(),
            "z_mean": self.z_mean.tolist(), "z_std": self.z_std.tolist(),
            "y_scale": self.y_scale.tolist(),
            "output_transforms": list(self.output_transforms),
            "hard_zero_outputs": list(self.hard_zero_outputs),
        }
