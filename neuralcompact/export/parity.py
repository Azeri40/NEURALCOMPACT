"""Verilog-A vs Python parity check.

Evaluates the ``analog`` block of a module written by :func:`to_verilog_a` directly in numpy and
compares the result with :func:`numpy_predict` on the same bias points. A mismatch means the
exporter emitted a different function than the model that was trained and benchmarked.

This checks the generated text and needs no simulator; ``spice.dc_parity`` repeats the comparison
on the OpenVAF-compiled model in ngspice when those tools are installed.
"""

from __future__ import annotations

import ast
import re
from typing import Any

import numpy as np

from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.inference import numpy_predict

# Any `name = expr;` line: MLP exports use x*/h*/y*, hard-PCNN exports also pc_*, ab*, ba*, ax*.
_ASSIGN = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*(.+?);\s*(//.*)?$")
_PROBE = re.compile(r"V\([^)]*\)")
_FUNCS = {"tanh": np.tanh, "exp": np.exp, "ln": np.log, "sinh": np.sinh,
          "max": np.maximum}  # max: ReLU, ablation A7 only


def _key(probe: str) -> str:
    return re.sub(r"\s", "", probe)


def eval_verilog_a(va_text: str, probes: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Evaluate every ``name = expr;`` assignment of a generated module, in order.

    ``probes`` maps a branch voltage as written in the module, e.g. ``"V(g,s)"``, to its values.
    Returns ``{"y0": ..., "y1": ...}``.
    """
    p = {_key(k): np.asarray(v, dtype=float) for k, v in probes.items()}
    env: dict[str, Any] = {"__builtins__": {}, **_FUNCS, "_p": p}
    with np.errstate(over="ignore"):
        for line in va_text.splitlines():
            m = _ASSIGN.match(line)
            if m:
                expr = _PROBE.sub(lambda g: f"_p[{_key(g.group(0))!r}]", m.group(2))
                tree = ast.parse(expr, mode="eval")
                _check_arithmetic(tree, env)
                env[m.group(1)] = eval(compile(tree, "<verilog-a>", "eval"), env)
    return {k: v for k, v in env.items() if re.fullmatch(r"y\d+", k)}


_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant,
            ast.Subscript, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd)


def _check_arithmetic(tree: ast.AST, env: dict[str, Any]) -> None:
    """Only arithmetic on known names gets evaluated, so foreign .va text can't run code."""
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED) or (isinstance(node, ast.Name) and node.id not in env):
            raise ValueError(f"unsupported Verilog-A expression: {ast.dump(node)[:80]}")


def check_parity(params: dict[str, Any], input_names: list[str], output_names: list[str],
                 export_cfg: dict[str, Any], X: np.ndarray, rtol: float = 1e-9,
                 va_text: str | None = None) -> dict[str, Any]:
    """Compare the Verilog-A module against ``numpy_predict`` at bias points ``X`` (n, n_inputs).

    The error per output is max |y_va - y_py| divided by the output's peak |y_py|, so tiny
    off-state currents don't inflate it.
    """
    X = np.atleast_2d(np.asarray(X, dtype=float))
    va = va_text or to_verilog_a(params, input_names, output_names, export_cfg)
    y_va = eval_verilog_a(va, {export_cfg["inputs"][n]: X[:, i] for i, n in enumerate(input_names)})
    y_py = numpy_predict(params)(X)

    errors = {}
    for j, name in enumerate(output_names):
        scale = max(float(np.max(np.abs(y_py[:, j]))), np.finfo(float).tiny)
        errors[name] = float(np.max(np.abs(y_va[f"y{j}"] - y_py[:, j])) / scale)
    return {"max_rel_error": errors, "rtol": rtol, "n_points": len(X),
            "passed": all(e <= rtol for e in errors.values())}
