"""Portable OpenVAF variants for the repository notebook exporters.

Sampled networks expose previous state as model parameters and next state as
readable operating-point variables. A companion ngspice deck commits state
only after each converged OP, never during Newton iterations.
"""

import re

import numpy as np


class Step:
    def __init__(self, source):
        self.weights = {
            k: np.fromstring(v, sep=",")
            for k, v in re.findall(r"localparam real (\w+)\[.*?\] = '\{ (.*?) \};", source)
        }
        self.header = source.split("  localparam")[0]
        self.body = []
        self.vars = []
        self.delays = []

    def var(self, expr):
        name = f"z{len(self.vars)}"
        self.vars.append(name)
        self.body.append(f"    {name} = {expr};")
        return name

    def history(self, n):
        start = sum(length for _, length in self.delays)
        self.delays.append((None, n))
        return [f"hist{start + i}" for i in range(n)]

    def remember(self, source):
        idx = next(i for i, (s, _) in enumerate(self.delays) if s is None)
        self.delays[idx] = (source, self.delays[idx][1])

    def delay(self, source, n=1):
        values = self.history(n)
        self.remember(source)
        return values

    def affine(self, w, b, x):
        matrix = self.weights[w].reshape(len(self.weights[b]), len(x))
        return [
            self.var(f"({bias:.12e})" + "".join(f" + ({v:.12e})*{arg}" for v, arg in zip(row, x)))
            for row, bias in zip(matrix, self.weights[b])
        ]

    def layer(self, w, b, x, activation="{}"):
        return [self.var(activation.format(v)) for v in self.affine(w, b, x)]

    def render(self, outputs, extra=""):
        declarations = []
        start = 0
        for i, (source, n) in enumerate(self.delays):
            if source is None:
                raise ValueError("unbound state")
            declarations.append(
                f'  (* desc="Next state", units="1" *) real next{i}; // shift {start} {n}'
            )
            declarations.extend(f"  parameter real hist{k} = 0.0;" for k in range(start, start + n))
            self.body.append(f"    next{i} = {source};")
            start += n
        return "\n".join(
            [
                "// One sample per OP. Run with the companion ngspice deck; no internal timer.",
                self.header,
                extra,
                *declarations,
                "  real " + ", ".join(self.vars) + ";",
                "  analog begin",
                *self.body,
                *outputs,
                "  end",
                "endmodule",
                "",
            ]
        )

    def reram(self):
        voltage = self.var("V(p,n)")
        width = self.var("W*1e8")
        vp = self.delay(voltage)[0]
        prev = self.history(1)[0]
        h = [self.history(1)[0] for _ in range(20)]
        a = self.affine("W_ih", "b_ih", [voltage, width, vp, prev, *h])
        b = self.affine("W_hh", "b_hh", h)
        hidden = [self.var(f"tanh({u}+{v})") for u, v in zip(a, b)]
        x = [self.var(f"exp({u})") for u in hidden] + [
            self.var(f"sinh({voltage})"),
            self.var(f"{width}*{width}"),
        ]
        for i, act in enumerate(
            ["tanh({})", "({0} >= 0.0 ? {0} : 0.01*{0})", "({0} >= 0.0 ? {0} : 0.01*{0})", "{}"]
        ):
            x = self.layer(f"W{i}", f"b{i}", x, act)
        self.remember(x[0])
        for u in hidden:
            self.remember(u)
        return self.render([f"    I(p,n) <+ tanh({voltage}/1e-3)*exp({x[0]}*ln_span+ln_min);"])

    def feram(self):
        v = self.var("V(p,n)/v_scale")
        old = self.delay(v)[0]
        vp = self.var(f"(started > 0.5 ? {old} : {v})")
        logf = self.var("ln(freq_hz/100.0)/ln(10.0)")
        h = [self.history(1)[0] for _ in range(16)]
        a = self.affine("W_ih", "b_ih", [v, vp, self.var(f"{v}-{vp}"), logf])
        b = self.affine("W_hh", "b_hh", h)
        gates = [self.var(f"1.0/(1.0+exp(-({u}+{w})))") for u, w in zip(a[:32], b[:32])]
        hidden = []
        for i in range(16):
            cand = self.var(f"tanh({a[32 + i]}+{gates[i]}*{b[32 + i]})")
            z = gates[16 + i]
            hidden.append(self.var(f"(1.0-{z})*{cand}+{z}*{h[i]}"))
            self.remember(hidden[-1])
        x = hidden + [self.var(f"tanh({v})"), v, logf]
        for i, act in enumerate(["tanh({})", "{0}/(1.0+exp(-{0}))", "{}"]):
            x = self.layer(f"W{i}", f"b{i}", x, act)
        prior = self.delay(self.var(f"{x[0]}*p_std+p_mean"))[0]
        return self.render(
            [
                f"    pol = {x[0]}*p_std + p_mean;",
                f"    I(p,n) <+ (started > 0.5 ? area_cm2*1e-6*(pol-{prior})/dt_step : 0.0);",
            ],
            '  parameter real started = 0.0;\n  (* desc="Polarization", units="uC/cm2" *) real pol;',
        )

    def gan(self):
        i, q = self.var("V(i_in)"), self.var("V(q_in)")
        xi = [i] + self.delay(i, 8)
        xq = [q] + self.delay(q, 8)
        r2 = self.var(f"{i}*{i}+{q}*{q}")
        r = self.var(f"sqrt({r2}+1e-8)")
        h = self.affine("W_in", "b_in", [r, r2, self.var(f"{r}*{r2}"), self.var(f"{r2}*{r2}")])
        for j, d in enumerate([1, 2, 4, 8]):
            taps = []
            for v in h:
                buf = self.delay(v, 2 * d)
                taps.extend([buf[-1], buf[d - 1], v])
            act = "{0}/(1.0+exp(-{0}))"
            a = self.layer(f"W_c{j}", f"b_c{j}", taps, act)
            b = self.layer(f"W_p{j}", f"b_p{j}", a, act)
            h = [self.var(f"{u}+{v}") for u, v in zip(h, b)]
        gains = self.affine("W_head", "b_head", h)
        gr, gi = [
            [self.var(f"{g}+({v:.12e})") for g, v in zip(gs, self.weights[name])]
            for gs, name in [(gains[:9], "fir_re"), (gains[9:], "fir_im")]
        ]
        yi = self.var(" + ".join(f"({a}*{x}-{b}*{y})" for a, b, x, y in zip(gr, gi, xi, xq)))
        yq = self.var(" + ".join(f"({a}*{y}+{b}*{x})" for a, b, x, y in zip(gr, gi, xi, xq)))
        return self.render(
            [f"    V(i_out) <+ G0_re*{yi}-G0_im*{yq};", f"    V(q_out) <+ G0_re*{yq}+G0_im*{yi};"]
        )


def portable(source):
    if "localparam real" in source:
        step = Step(source)
        if "pirnn_reram" in source:
            return step.reram()
        if "pigru_feram" in source:
            return step.feram()
        if "tcn_gan" in source:
            return step.gan()
    if "electrical mx_n" in source:
        # For this axial field, z=tanh(u) gives du/dt=-tau, dphi/dt=-omega.
        # Node voltages store displacements from the initial state.
        source = source.replace("electrical mx_n, my_n, mz_n;", "electrical polar, phase_n;")
        source = source.replace("mx, my, mz, mnorm,", "mz,").replace("dmx_dt, dmy_dt, dmz_dt,", "")
        source = (
            source[: source.index("    // Read normalized")]
            + """    // Unit-sphere coordinates. DC establishes the initial angle.
    mz = tanh(V(polar) + ln(tan(0.5*theta0)));

"""
            + source[source.index("    // Tunneling") :]
        )
        source = (
            source[: source.index("    // SO(2)")]
            + """    I(polar) <+ 1e-9*ddt(V(polar));
    I(phase_n) <+ 1e-9*ddt(V(phase_n));
    if ($abstime > 0.0) begin
      I(polar) <+ 1e-9*tau;
      I(phase_n) <+ 1e-9*omega;
    end else begin
      I(polar) <+ V(polar);
      I(phase_n) <+ V(phase_n);
    end
  end
endmodule
"""
        )
    if "pimlp_cmos" in source and "ddt(qg)" in source:
        source = (
            source[: source.index("    // Charge-conserving Meyer")]
            + """    // Differential Cgg, with symmetric drain/source partition.
    // This is a Meyer approximation, not a learned terminal charge surface.
    I(g,s) <+ cgg * ddt(V(g,s)-0.5*V(d,s));
    I(d,s) <+ ids - 0.5*cgg * ddt(V(g,s)-0.5*V(d,s));
  end
endmodule
"""
        )
    return source
