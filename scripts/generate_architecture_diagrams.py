"""Generate publication-quality architecture diagrams matching the PiRNN reference style
for all 7 physics-informed compact models in NEURALCOMPACT.

Usage:
    python scripts/generate_architecture_diagrams.py
"""

from pathlib import Path
import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Rectangle, FancyArrowPatch

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "architectures"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Consistent visual style matching the reference PiRNN schematic
# ---------------------------------------------------------------------------
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["DejaVu Serif", "Times New Roman", "Liberation Serif"],
    "mathtext.fontset": "stix",
    "axes.edgecolor": "none",
})

C_WHITE  = "#FFFFFF"
C_GREY   = "#7F7F7F"
C_BLUE   = "#8BBCE6"
C_YELLOW = "#FFD966"
C_ORANGE = "#ED7D31"
C_LOSS   = "#6B9AC4"
C_BLACK  = "#000000"

DASHDOT = (0, (6, 2.2, 1.4, 2.2))


def new_canvas(figsize=(14.0, 5.8), xlim=(0, 16.8), ylim=(0, 7.0), title=None):
    fig, ax = plt.subplots(figsize=figsize, dpi=300)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.axis("off")
    if title:
        ax.text(
            0.5 * (xlim[0] + xlim[1]),
            ylim[1] - 0.14,
            title,
            ha="center",
            va="top",
            fontsize=12.5,
            fontweight="bold",
            color="#111111",
        )
    return fig, ax


def draw_dashdot_box(ax, x, y, w, h, label=None, label_pos="top", label_x=None, fontsize=11.0, lw=1.1):
    rect = Rectangle(
        (x, y), w, h,
        fill=False, edgecolor=C_BLACK, linewidth=lw, linestyle=DASHDOT, zorder=1
    )
    ax.add_patch(rect)
    if label:
        lx = label_x if label_x is not None else (x + w / 2)
        if label_pos == "top":
            ax.text(lx, y + h + 0.10, label, ha="center", va="bottom",
                    fontsize=fontsize, color=C_BLACK, linespacing=1.12)
        elif label_pos == "bottom":
            ax.text(lx, y - 0.12, label, ha="center", va="top",
                    fontsize=fontsize, color=C_BLACK, linespacing=1.12)
        elif label_pos == "top_left":
            ax.text(x + 0.12, y + h + 0.10, label, ha="left", va="bottom",
                    fontsize=fontsize, color=C_BLACK)


def draw_node(ax, x, y, r=0.38, label="", fc=C_WHITE, tc=C_BLACK, fontsize=9.5, lw=1.15, bold=True):
    circ = Circle((x, y), r, facecolor=fc, edgecolor=C_BLACK, linewidth=lw, zorder=4)
    ax.add_patch(circ)
    if label:
        ax.text(
            x, y, label, ha="center", va="center",
            fontsize=fontsize, color=tc,
            fontweight="bold" if bold else "normal",
            zorder=5, linespacing=1.08,
        )
    return (x, y, r)


def draw_box_node(ax, x, y, w, h, label="", fc=C_LOSS, tc=C_BLACK, fontsize=10.0, lw=1.15,
                  rounded=False, bold=False, linespacing=1.22):
    if rounded:
        patch = FancyBboxPatch(
            (x - w / 2, y - h / 2), w, h,
            boxstyle="round,pad=0.04,rounding_size=0.14",
            facecolor=fc, edgecolor=C_BLACK, linewidth=lw, zorder=4
        )
    else:
        patch = Rectangle(
            (x - w / 2, y - h / 2), w, h,
            facecolor=fc, edgecolor=C_BLACK, linewidth=lw, zorder=4
        )
    ax.add_patch(patch)
    if label:
        ax.text(
            x, y, label, ha="center", va="center",
            fontsize=fontsize, color=tc,
            fontweight="bold" if bold else "normal",
            zorder=5, linespacing=linespacing,
        )
    return (x, y, w, h)


def arrow_c2c(ax, n1, n2, lw=0.92, shrink=0.02, rad=0.0):
    x1, y1, r1 = n1
    x2, y2, r2 = n2
    dx, dy = x2 - x1, y2 - y1
    d = math.hypot(dx, dy)
    if d < 1e-6:
        return
    ux, uy = dx / d, dy / d
    p1 = (x1 + ux * (r1 + shrink), y1 + uy * (r1 + shrink))
    p2 = (x2 - ux * (r2 + shrink), y2 - uy * (r2 + shrink))
    arr = FancyArrowPatch(
        p1, p2,
        arrowstyle="-|>,head_length=5.0,head_width=3.0",
        connectionstyle=f"arc3,rad={rad}",
        color=C_BLACK, linewidth=lw, zorder=3,
    )
    ax.add_patch(arr)


def arrow_pts(ax, p1, p2, lw=0.95, rad=0.0):
    arr = FancyArrowPatch(
        p1, p2,
        arrowstyle="-|>,head_length=5.0,head_width=3.0",
        connectionstyle=f"arc3,rad={rad}",
        color=C_BLACK, linewidth=lw, zorder=3,
    )
    ax.add_patch(arr)


def polyline_arrow(ax, pts, lw=0.95):
    xs = [p[0] for p in pts[:-1]]
    ys = [p[1] for p in pts[:-1]]
    ax.plot(xs, ys, color=C_BLACK, linewidth=lw, zorder=3)
    arr = FancyArrowPatch(
        pts[-2], pts[-1],
        arrowstyle="-|>,head_length=5.0,head_width=3.0",
        color=C_BLACK, linewidth=lw, zorder=3,
    )
    ax.add_patch(arr)


def draw_neuron_column(ax, x, ys, r=0.33, fc=C_ORANGE, top_label="tanh", dots_y=None,
                       bottom_label=None, bottom_label_y=None, fontsize=8.8):
    nodes = []
    for idx, y in enumerate(ys):
        lbl = top_label if idx == 0 else ""
        nodes.append(draw_node(ax, x, y, r=r, label=lbl, fc=fc, tc=C_BLACK, fontsize=fontsize))
    if dots_y is not None:
        for dy in (-0.15, 0.0, 0.15):
            ax.add_patch(Circle((x, dots_y + dy), 0.035, facecolor=C_BLACK, edgecolor=C_BLACK, zorder=5))
    if bottom_label:
        ly = bottom_label_y if bottom_label_y is not None else (min(ys) - r - 0.30)
        ax.text(x, ly, bottom_label, ha="center", va="top",
                fontsize=9.8, fontweight="bold", color=C_BLACK)
    return nodes


def connect_fully(ax, col1, col2, lw=0.68):
    for n1 in col1:
        for n2 in col2:
            arrow_c2c(ax, n1, n2, lw=lw)


def draw_vector_slash(ax, x, y, label, fontsize=8.6):
    ax.plot([x - 0.11, x + 0.11], [y - 0.17, y + 0.17], color=C_BLACK, linewidth=1.1, zorder=5)
    ax.text(x, y + 0.24, label, ha="center", va="bottom", fontsize=fontsize, fontweight="bold", color=C_BLACK)


# ===========================================================================
# 1. PiRNN (ReRAM) — Exact implementation of PiRNN_final.ipynb
# ===========================================================================
def make_pirnn_reram():
    fig, ax = new_canvas(
        figsize=(14.2, 6.0), xlim=(0.0, 17.0), ylim=(0.0, 7.3),
        title="PiRNN Architecture — ReRAM Resistive Switching Compact Model (PiRNN_final.ipynb)"
    )

    draw_dashdot_box(ax, 0.45, 1.05, 1.30, 3.65, label="Data Input", label_pos="top", fontsize=11.0)
    draw_dashdot_box(ax, 2.05, 0.15, 12.25, 6.50)  # Outer model box
    draw_dashdot_box(ax, 4.45, 2.55, 2.55, 3.25, label="RNN Module", label_pos="top", label_x=5.32, fontsize=11.2)
    draw_dashdot_box(ax, 4.45, 0.72, 1.65, 1.62, label="Data preparation", label_pos="bottom", fontsize=10.2)
    draw_dashdot_box(ax, 9.05, 1.25, 4.15, 3.45, label="MLP Module", label_pos="top", fontsize=11.2)

    # Data Input nodes
    n_vpre = draw_node(ax, 1.10, 4.00, r=0.38, label=r"$V_{\mathrm{pre}}$", fc=C_WHITE, fontsize=10.5)
    n_v    = draw_node(ax, 1.10, 2.85, r=0.38, label=r"$V$", fc=C_WHITE, fontsize=11.0)
    n_w    = draw_node(ax, 1.10, 1.70, r=0.38, label=r"$W$", fc=C_WHITE, fontsize=11.0)

    # Feedback state nodes
    n_h_fb = draw_node(ax, 3.05, 5.55, r=0.36, label=r"$h$", fc=C_GREY, tc=C_BLACK, fontsize=11.0)
    n_i_fb = draw_node(ax, 3.05, 4.65, r=0.36, label=r"$I$", fc=C_GREY, tc=C_BLACK, fontsize=11.0)

    # RNN Module
    rnn_ys = [5.32, 4.52, 3.52, 2.86]
    rnn_col = draw_neuron_column(ax, 5.28, rnn_ys, r=0.32, fc=C_BLUE, top_label="tanh", dots_y=4.02, fontsize=8.8)
    n_h_out = draw_node(ax, 6.48, 4.10, r=0.35, label=r"$h$", fc=C_YELLOW, tc=C_BLACK, fontsize=11.0)

    for src in [n_h_fb, n_i_fb, n_vpre, n_v, n_w]:
        for dst in rnn_col:
            arrow_c2c(ax, src, dst, lw=0.70)
    for src in rnn_col:
        arrow_c2c(ax, src, n_h_out, lw=0.80)

    # Data preparation yellow nodes
    n_vp = draw_node(ax, 5.28, 1.93, r=0.32, label=r"$V$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.5)
    n_wp = draw_node(ax, 5.28, 1.13, r=0.32, label=r"$W$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.5)
    arrow_c2c(ax, n_v, n_vp, lw=0.90)
    arrow_c2c(ax, n_w, n_wp, lw=0.90)

    # Physics feature transform nodes
    n_exph  = draw_node(ax, 8.10, 4.10, r=0.39, label="Exp\n(h)", fc=C_GREY, tc=C_WHITE, fontsize=9.0)
    n_sinhv = draw_node(ax, 8.10, 2.90, r=0.39, label="Sinh\n(V)", fc=C_GREY, tc=C_WHITE, fontsize=9.0)
    n_w2    = draw_node(ax, 8.10, 1.70, r=0.39, label=r"$W^2$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)

    arrow_c2c(ax, n_h_out, n_exph, lw=1.0)
    draw_vector_slash(ax, 7.36, 4.10, "m=20", fontsize=8.6)
    arrow_c2c(ax, n_vp, n_sinhv, lw=0.95)
    arrow_c2c(ax, n_wp, n_w2, lw=0.95)

    # MLP Module (256 -> 64 -> 8)
    mlp_ys = [4.25, 3.45, 2.45, 1.70]
    c1 = draw_neuron_column(ax, 9.80, mlp_ys, r=0.33, fc=C_ORANGE, top_label="tanh", dots_y=2.95,
                            bottom_label=r"$n_1=256$", bottom_label_y=1.08, fontsize=8.5)
    c2 = draw_neuron_column(ax, 11.10, mlp_ys, r=0.33, fc=C_ORANGE, top_label="lrelu", dots_y=2.95,
                            bottom_label=r"$n_2=64$", bottom_label_y=1.08, fontsize=8.5)
    c3 = draw_neuron_column(ax, 12.40, mlp_ys, r=0.33, fc=C_ORANGE, top_label="lrelu", dots_y=2.95,
                            bottom_label=r"$n_3=8$", bottom_label_y=1.08, fontsize=8.5)

    connect_fully(ax, [n_exph, n_sinhv, n_w2], c1, lw=0.70)
    connect_fully(ax, c1, c2, lw=0.68)
    connect_fully(ax, c2, c3, lw=0.68)

    # Output node I
    n_i_out = draw_node(ax, 13.70, 2.95, r=0.36, label=r"$I$", fc=C_GREY, tc=C_WHITE, fontsize=11.5)
    for src in c3:
        arrow_c2c(ax, src, n_i_out, lw=0.80)

    # Feedback loops cleanly clearing "RNN Module" text
    polyline_arrow(ax, [(6.48, 4.46), (6.48, 6.24), (3.05, 6.24), (3.05, 5.93)], lw=0.95)
    polyline_arrow(ax, [(13.70, 3.32), (13.70, 6.46), (2.40, 6.46), (2.40, 4.65), (2.67, 4.65)], lw=0.95)

    # Loss box
    draw_box_node(ax, 15.65, 2.95, 1.55, 1.05, label="Loss\nMSE", fc=C_LOSS, tc=C_BLACK, fontsize=11.0)
    arrow_pts(ax, (14.08, 2.95), (14.85, 2.95), lw=1.0)

    fig.savefig(OUT_DIR / "01_PiRNN_ReRAM.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


# ===========================================================================
# 2. PiGRU (HfO2 FeRAM) — PiGRU_FeRAM.ipynb
# ===========================================================================
def make_pigru_feram():
    fig, ax = new_canvas(
        figsize=(14.6, 6.1), xlim=(0.0, 17.8), ylim=(0.0, 7.4),
        title=r"PiGRU Architecture — $\mathrm{HfO_2}$ MFM FeRAM Hysteresis & Switching Current (PiGRU_FeRAM.ipynb)"
    )

    draw_dashdot_box(ax, 0.40, 0.90, 1.35, 4.25, label="Data Input", label_pos="top", fontsize=11.0)
    draw_dashdot_box(ax, 2.05, 0.15, 13.20, 6.60)  # Outer model box
    draw_dashdot_box(ax, 4.15, 2.60, 2.62, 3.35, label="GRU Module", label_pos="top", label_x=5.05, fontsize=11.2)
    draw_dashdot_box(ax, 4.15, 0.72, 1.75, 1.68, label="Data preparation", label_pos="bottom", fontsize=10.2)
    draw_dashdot_box(ax, 8.85, 1.40, 3.05, 3.65, label="MLP Head", label_pos="top", fontsize=11.2)
    draw_dashdot_box(ax, 12.25, 1.40, 2.75, 3.65, label="Physics Coupling", label_pos="top", fontsize=11.0)

    # Inputs: V, V_pre, dV, log f
    n_v    = draw_node(ax, 1.08, 4.55, r=0.36, label=r"$V$", fc=C_WHITE, fontsize=10.5)
    n_vpre = draw_node(ax, 1.08, 3.55, r=0.36, label=r"$V_{\mathrm{pre}}$", fc=C_WHITE, fontsize=9.8)
    n_dv   = draw_node(ax, 1.08, 2.55, r=0.36, label=r"$\Delta V$", fc=C_WHITE, fontsize=10.2)
    n_logf = draw_node(ax, 1.08, 1.55, r=0.36, label=r"$\log f$", fc=C_WHITE, fontsize=9.8)

    # Recurrent hidden state feedback
    n_h_fb = draw_node(ax, 2.95, 5.55, r=0.36, label=r"$h_{t-1}$", fc=C_GREY, tc=C_WHITE, fontsize=9.8)

    # GRU Module (properly spaced circles!)
    gru_ys = [5.48, 4.68, 3.68, 2.95]
    gru_col = draw_neuron_column(ax, 5.02, gru_ys, r=0.31, fc=C_BLUE, top_label="GRU", dots_y=4.18, fontsize=8.6)
    n_h_out = draw_node(ax, 6.26, 4.25, r=0.34, label=r"$h_t$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.8)

    for src in [n_h_fb, n_v, n_vpre, n_dv, n_logf]:
        for dst in gru_col:
            arrow_c2c(ax, src, dst, lw=0.68)
    for src in gru_col:
        arrow_c2c(ax, src, n_h_out, lw=0.80)

    # Feedback loop h_t -> h_{t-1} cleanly clearing "GRU Module"
    polyline_arrow(ax, [(6.26, 4.60), (6.26, 6.45), (2.95, 6.45), (2.95, 5.93)], lw=0.95)

    # Data preparation yellow pass-through nodes
    n_vp   = draw_node(ax, 5.02, 1.96, r=0.32, label=r"$V$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.5)
    n_lfp  = draw_node(ax, 5.02, 1.14, r=0.32, label=r"$\log f$", fc=C_YELLOW, tc=C_BLACK, fontsize=9.5)
    arrow_c2c(ax, n_v, n_vp, lw=0.85, rad=0.14)
    arrow_c2c(ax, n_logf, n_lfp, lw=0.90)

    # Physics feature transforms
    n_f_h    = draw_node(ax, 7.95, 4.60, r=0.37, label=r"$h_t$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)
    n_f_tanh = draw_node(ax, 7.95, 3.60, r=0.37, label="tanh\n(V)", fc=C_GREY, tc=C_WHITE, fontsize=8.5)
    n_f_v    = draw_node(ax, 7.95, 2.60, r=0.37, label=r"$V$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)
    n_f_lf   = draw_node(ax, 7.95, 1.60, r=0.37, label=r"$\log f$", fc=C_GREY, tc=C_WHITE, fontsize=9.2)

    arrow_c2c(ax, n_h_out, n_f_h, lw=0.95)
    draw_vector_slash(ax, 7.18, 4.44, "m=16", fontsize=8.5)
    arrow_c2c(ax, n_vp, n_f_tanh, lw=0.90)
    arrow_c2c(ax, n_vp, n_f_v, lw=0.90)
    arrow_c2c(ax, n_lfp, n_f_lf, lw=0.90)

    # MLP Head (48 -> 24)
    mlp_ys = [4.50, 3.70, 2.70, 1.95]
    c1 = draw_neuron_column(ax, 9.65, mlp_ys, r=0.33, fc=C_ORANGE, top_label="tanh", dots_y=3.20,
                            bottom_label=r"$n_1=48$", bottom_label_y=1.22, fontsize=8.5)
    c2 = draw_neuron_column(ax, 11.05, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=3.20,
                            bottom_label=r"$n_2=24$", bottom_label_y=1.22, fontsize=8.5)

    connect_fully(ax, [n_f_h, n_f_tanh, n_f_v, n_f_lf], c1, lw=0.66)
    connect_fully(ax, c1, c2, lw=0.68)

    # Physics Coupling: P_norm -> I = A_eff * dP/dt
    n_p_out = draw_node(ax, 12.85, 3.88, r=0.37, label=r"$P(t)$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.2)
    for src in c2:
        arrow_c2c(ax, src, n_p_out, lw=0.80)

    draw_box_node(ax, 13.62, 2.30, 1.98, 0.90, label=r"$I = A_{\mathrm{eff}}\,\frac{dP}{dt}$",
                  fc=C_GREY, tc=C_WHITE, fontsize=9.8, rounded=True, bold=True)
    n_p_fin = draw_node(ax, 14.45, 3.88, r=0.35, label=r"$P$", fc=C_GREY, tc=C_WHITE, fontsize=11.0)

    arrow_c2c(ax, n_p_out, n_p_fin, lw=1.0)
    arrow_pts(ax, (12.85, 3.49), (12.85, 2.77), lw=0.95)

    # Loss box
    draw_box_node(ax, 16.50, 3.10, 1.85, 1.30,
                  label="Loss\n" + r"$\mathrm{MSE}(P)$" + "\n" + r"$+\lambda\,\mathrm{MSE}(I)$",
                  fc=C_LOSS, tc=C_BLACK, fontsize=9.5)
    arrow_pts(ax, (14.82, 3.88), (15.56, 3.40), lw=0.95)
    arrow_pts(ax, (14.63, 2.30), (15.56, 2.80), lw=0.95)

    fig.savefig(OUT_DIR / "02_PiGRU_FeRAM.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


# ===========================================================================
# 3. PiMLP_TFT (Oxide TFT) — PiMLP_TFT.ipynb
# ===========================================================================
def make_pimlp_tft():
    fig, ax = new_canvas(
        figsize=(14.5, 5.9), xlim=(0.0, 17.6), ylim=(0.0, 7.0),
        title="PiMLP_TFT Architecture — Oxide Thin-Film Transistor Compact Model (PiMLP_TFT.ipynb)"
    )

    draw_dashdot_box(ax, 0.40, 1.45, 1.35, 3.85, label="Data Input", label_pos="top", fontsize=11.0)
    draw_dashdot_box(ax, 2.05, 0.20, 13.00, 6.05)  # Outer model
    draw_dashdot_box(ax, 2.38, 1.45, 1.55, 3.85, label="Data\npreparation", label_pos="top", fontsize=10.2)
    draw_dashdot_box(ax, 6.10, 1.65, 4.15, 3.65, label="MLP Module", label_pos="top", fontsize=11.2)
    draw_dashdot_box(ax, 10.65, 1.45, 4.10, 3.85, label="Physics Output Layer", label_pos="top", fontsize=11.0)

    # Data Input
    n_vg = draw_node(ax, 1.08, 4.55, r=0.38, label=r"$V_{\mathrm{gs}}$", fc=C_WHITE, fontsize=10.5)
    n_vd = draw_node(ax, 1.08, 3.35, r=0.38, label=r"$V_{\mathrm{ds}}$", fc=C_WHITE, fontsize=10.5)
    n_wl = draw_node(ax, 1.08, 2.15, r=0.38, label=r"$W/L$", fc=C_WHITE, fontsize=9.8)

    # Data preparation (yellow)
    y_vg = draw_node(ax, 3.12, 4.55, r=0.35, label=r"$V_{\mathrm{gs}}$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.0)
    y_vd = draw_node(ax, 3.12, 3.35, r=0.35, label=r"$V_{\mathrm{ds}}$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.0)
    y_wl = draw_node(ax, 3.12, 2.15, r=0.35, label=r"$W/L$", fc=C_YELLOW, tc=C_BLACK, fontsize=9.5)
    arrow_c2c(ax, n_vg, y_vg, lw=0.95)
    arrow_c2c(ax, n_vd, y_vd, lw=0.95)
    arrow_c2c(ax, n_wl, y_wl, lw=0.95)

    # Physics feature transforms (grey)
    f1 = draw_node(ax, 5.05, 4.92, r=0.41, label=r"$V_{\mathrm{gs}}/20$", fc=C_GREY, tc=C_WHITE, fontsize=8.4)
    f2 = draw_node(ax, 5.05, 3.92, r=0.41, label=r"$|V_{\mathrm{ds}}|/20$", fc=C_GREY, tc=C_WHITE, fontsize=8.2)
    f3 = draw_node(ax, 5.05, 2.92, r=0.41, label="ln(1+\n" + r"$|V_{\mathrm{ds}}|$)", fc=C_GREY, tc=C_WHITE, fontsize=7.6)
    f4 = draw_node(ax, 5.05, 1.92, r=0.41, label=r"$\ln(W/L)$", fc=C_GREY, tc=C_WHITE, fontsize=8.2)

    arrow_c2c(ax, y_vg, f1, lw=0.90)
    arrow_c2c(ax, y_vd, f2, lw=0.90)
    arrow_c2c(ax, y_vd, f3, lw=0.90)
    arrow_c2c(ax, y_wl, f4, lw=0.90)

    # MLP Module (48 -> 32 -> 16)
    mlp_ys = [4.75, 3.95, 2.95, 2.20]
    c1 = draw_neuron_column(ax, 6.85, mlp_ys, r=0.33, fc=C_ORANGE, top_label="tanh", dots_y=3.45,
                            bottom_label=r"$n_1=48$", bottom_label_y=1.50, fontsize=8.5)
    c2 = draw_neuron_column(ax, 8.15, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=3.45,
                            bottom_label=r"$n_2=32$", bottom_label_y=1.50, fontsize=8.5)
    c3 = draw_neuron_column(ax, 9.45, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=3.45,
                            bottom_label=r"$n_3=16$", bottom_label_y=1.50, fontsize=8.5)

    connect_fully(ax, [f1, f2, f3, f4], c1, lw=0.66)
    connect_fully(ax, c1, c2, lw=0.68)
    connect_fully(ax, c2, c3, lw=0.68)

    # Physics Output Layer
    n_logg = draw_node(ax, 11.30, 3.45, r=0.39, label=r"$\log g$", fc=C_YELLOW, tc=C_BLACK, fontsize=9.8)
    for src in c3:
        arrow_c2c(ax, src, n_logg, lw=0.80)

    draw_box_node(
        ax, 13.05, 3.45, 2.20, 1.38,
        label=r"$\frac{W}{L}\,\tanh\!\left(\frac{V_{\mathrm{ds}}}{V_{\mathrm{lin}}}\right)$" + "\n" + r"$\times\,I_0\,\exp(\log g)$",
        fc=C_GREY, tc=C_WHITE, fontsize=9.2, rounded=True, bold=True
    )
    arrow_pts(ax, (11.70, 3.45), (11.92, 3.45), lw=0.95)

    # Skip connections cleanly routed around nodes without crossing any labels!
    polyline_arrow(ax, [(3.48, 3.35), (3.72, 3.35), (3.72, 0.90), (12.65, 0.90), (12.65, 2.74)], lw=0.90)
    ax.text(8.18, 0.96, r"$V_{\mathrm{ds}}$ skip (exact $I_{\mathrm{ds}}(0)=0$ & odd symmetry)", ha="center", va="bottom", fontsize=8.4)
    polyline_arrow(ax, [(3.12, 1.79), (3.12, 0.48), (13.45, 0.48), (13.45, 2.74)], lw=0.90)
    ax.text(8.18, 0.54, r"$W/L$ linear geometry scaling skip", ha="center", va="bottom", fontsize=8.4)

    # Output node Ids + Loss box
    n_ids = draw_node(ax, 14.32, 4.72, r=0.35, label=r"$I_{\mathrm{ds}}$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)
    polyline_arrow(ax, [(13.05, 4.16), (13.05, 4.72), (13.95, 4.72)], lw=0.95)

    draw_box_node(ax, 16.30, 4.72, 1.85, 1.25,
                  label="Loss\nLog-MSE\n" + r"$+\lambda\,\mathrm{Lin}$-MSE",
                  fc=C_LOSS, tc=C_BLACK, fontsize=9.5)
    arrow_pts(ax, (14.69, 4.72), (15.36, 4.72), lw=1.0)

    fig.savefig(OUT_DIR / "03_PiMLP_TFT.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


# ===========================================================================
# 4. PiMLP_GAA (3D TCAD GAA Nanosheet FET) — PiMLP_GAA.ipynb
# ===========================================================================
def make_pimlp_gaa():
    fig, ax = new_canvas(
        figsize=(14.6, 6.4), xlim=(0.0, 17.8), ylim=(0.0, 7.8),
        title="PiMLP_GAA Architecture — 3D TCAD Gate-All-Around Nanosheet FET (PiMLP_GAA.ipynb)"
    )

    draw_dashdot_box(ax, 0.40, 1.40, 1.35, 5.10, label="Data Input", label_pos="top", fontsize=11.0)
    draw_dashdot_box(ax, 2.05, 0.20, 13.15, 6.95)  # Outer model
    draw_dashdot_box(ax, 2.38, 1.40, 1.58, 5.10, label="Data\npreparation", label_pos="top", fontsize=10.2)
    draw_dashdot_box(ax, 6.15, 1.95, 4.15, 4.25, label="MLP Module", label_pos="top", fontsize=11.2)
    draw_dashdot_box(ax, 10.70, 1.95, 4.20, 4.25, label="Physics Output Layer", label_pos="top", fontsize=11.0)

    # Data Input: Vgs, Vds, Lg, Rnw, tox
    in_ys = [5.92, 4.92, 3.92, 2.92, 1.92]
    in_lbls = [r"$V_{\mathrm{gs}}$", r"$V_{\mathrm{ds}}$", r"$L_g$", r"$R_{\mathrm{nw}}$", r"$t_{\mathrm{ox}}$"]
    in_nodes = [draw_node(ax, 1.08, y, r=0.35, label=l, fc=C_WHITE, fontsize=10.0) for y, l in zip(in_ys, in_lbls)]
    dp_nodes = [draw_node(ax, 3.12, y, r=0.34, label=l, fc=C_YELLOW, tc=C_BLACK, fontsize=9.8) for y, l in zip(in_ys, in_lbls)]
    for a, b in zip(in_nodes, dp_nodes):
        arrow_c2c(ax, a, b, lw=0.90)

    # 6 Physics feature transform nodes (grey)
    f_ys = [6.12, 5.24, 4.36, 3.48, 2.60, 1.72]
    f_lbls = [
        r"$V_{\mathrm{gs}}/0.5$",
        r"$|V_{\mathrm{ds}}|/0.5$",
        "ln(1+\n" + r"$|V_{\mathrm{ds}}|$)",
        r"$\tilde{L}_g$",
        r"$\tilde{R}_{\mathrm{nw}}$",
        r"$\tilde{t}_{\mathrm{ox}}$",
    ]
    f_nodes = [
        draw_node(ax, 5.05, y, r=0.38, label=l, fc=C_GREY, tc=C_WHITE, fontsize=7.4 if i == 2 else 8.8)
        for i, (y, l) in enumerate(zip(f_ys, f_lbls))
    ]
    arrow_c2c(ax, dp_nodes[0], f_nodes[0], lw=0.88)
    arrow_c2c(ax, dp_nodes[1], f_nodes[1], lw=0.88)
    arrow_c2c(ax, dp_nodes[1], f_nodes[2], lw=0.88)
    arrow_c2c(ax, dp_nodes[2], f_nodes[3], lw=0.88)
    arrow_c2c(ax, dp_nodes[3], f_nodes[4], lw=0.88)
    arrow_c2c(ax, dp_nodes[4], f_nodes[5], lw=0.88)

    # MLP Module (32 -> 32 -> 16)
    mlp_ys = [5.55, 4.70, 3.55, 2.75]
    c1 = draw_neuron_column(ax, 6.90, mlp_ys, r=0.33, fc=C_ORANGE, top_label="tanh", dots_y=4.12,
                            bottom_label=r"$n_1=32$", bottom_label_y=1.78, fontsize=8.5)
    c2 = draw_neuron_column(ax, 8.20, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=4.12,
                            bottom_label=r"$n_2=32$", bottom_label_y=1.78, fontsize=8.5)
    c3 = draw_neuron_column(ax, 9.50, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=4.12,
                            bottom_label=r"$n_3=16$", bottom_label_y=1.78, fontsize=8.5)

    connect_fully(ax, f_nodes, c1, lw=0.58)
    connect_fully(ax, c1, c2, lw=0.68)
    connect_fully(ax, c2, c3, lw=0.68)

    # Physics Output Layer
    n_logg = draw_node(ax, 11.35, 4.12, r=0.38, label=r"$\log g$", fc=C_YELLOW, tc=C_BLACK, fontsize=9.8)
    for src in c3:
        arrow_c2c(ax, src, n_logg, lw=0.80)

    draw_box_node(
        ax, 13.15, 4.12, 2.28, 1.45,
        label=r"$\frac{R_{\mathrm{nw}}}{3}\,\tanh\!\left(\frac{V_{\mathrm{ds}}}{V_{\mathrm{lin}}}\right)$" + "\n" + r"$\times\,I_0\,\exp(\log g)$",
        fc=C_GREY, tc=C_WHITE, fontsize=9.2, rounded=True, bold=True
    )
    arrow_pts(ax, (11.74, 4.12), (11.98, 4.12), lw=0.95)

    # Bottom skip rails cleanly below all boxes and labels
    polyline_arrow(ax, [(3.48, 4.92), (3.76, 4.92), (3.76, 0.96), (12.75, 0.96), (12.75, 3.38)], lw=0.88)
    ax.text(8.25, 1.02, r"$V_{\mathrm{ds}}$ skip (exact $I_{\mathrm{ds}}(0)=0$)", ha="center", va="bottom", fontsize=8.4)
    polyline_arrow(ax, [(3.48, 2.92), (3.62, 2.92), (3.62, 0.50), (13.55, 0.50), (13.55, 3.38)], lw=0.88)
    ax.text(8.25, 0.56, r"$R_{\mathrm{nw}}$ coaxial perimeter scaling skip", ha="center", va="bottom", fontsize=8.4)

    # Output node + Loss box
    n_ids = draw_node(ax, 14.42, 5.52, r=0.35, label=r"$I_{\mathrm{ds}}$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)
    polyline_arrow(ax, [(13.15, 4.86), (13.15, 5.52), (14.05, 5.52)], lw=0.95)

    draw_box_node(ax, 16.45, 5.52, 1.85, 1.25,
                  label="Loss\nLog-MSE\n" + r"$+\lambda\,\mathrm{Lin}$-MSE",
                  fc=C_LOSS, tc=C_BLACK, fontsize=9.5)
    arrow_pts(ax, (14.79, 5.52), (15.51, 5.52), lw=1.0)

    fig.savefig(OUT_DIR / "04_PiMLP_GAA.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


# ===========================================================================
# 5. MTJ_NeuralODE_NormFlow (STT-MRAM MTJ) — MTJ_NeuralODE_NormFlow.ipynb
# ===========================================================================
def make_mtj_ode_flow():
    fig, ax = new_canvas(
        figsize=(15.2, 8.6), xlim=(0.0, 18.2), ylim=(0.0, 10.6),
        title="STT-MRAM MTJ Architecture — SO(2) Spherical Neural ODE & Conditional Spline Flow (MTJ_NeuralODE_NormFlow.ipynb)"
    )

    # =======================================================================
    # UPPER TRACK: SO(2)-Equivariant Spherical Neural ODE on S^2
    # =======================================================================
    draw_dashdot_box(ax, 0.35, 5.95, 1.40, 3.05, label="ODE Input", label_pos="top", fontsize=10.5)
    draw_dashdot_box(ax, 2.00, 5.20, 13.55, 4.60,
                     label="Track A: SO(2)-Equivariant Spherical Neural ODE (Continuous-Time LLGS)",
                     label_pos="top_left", fontsize=10.2)

    # Track A Inputs
    n_m0 = draw_node(ax, 1.05, 8.10, r=0.37, label=r"$\mathbf{m}_0$", fc=C_WHITE, fontsize=10.5)
    n_ir = draw_node(ax, 1.05, 6.75, r=0.37, label=r"$I/I_{c0}$", fc=C_WHITE, fontsize=9.2)

    # Feedback state m(t)
    n_m_fb = draw_node(ax, 2.85, 8.55, r=0.37, label=r"$\mathbf{m}(t)$", fc=C_GREY, tc=C_WHITE, fontsize=9.5)

    # Invariants data prep
    draw_dashdot_box(ax, 3.72, 6.05, 1.35, 2.90, label="SO(2)\nInvariants", label_pos="bottom", fontsize=9.2)
    y_mz = draw_node(ax, 4.40, 8.10, r=0.34, label=r"$m_z$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.2)
    y_ir = draw_node(ax, 4.40, 6.75, r=0.34, label=r"$\tilde{I}$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.5)
    arrow_c2c(ax, n_m_fb, y_mz, lw=0.90)
    arrow_c2c(ax, n_ir, y_ir, lw=0.90)

    # Parallel MLPs: omega_theta & tau_theta (generous spacing!)
    draw_dashdot_box(ax, 5.45, 7.62, 2.75, 1.48, label=r"$\omega_\theta$ Net (Precession)", label_pos="top", fontsize=9.0)
    draw_dashdot_box(ax, 5.45, 5.45, 2.75, 1.48, label=r"$\tau_\theta$ Net (STT / Damping)", label_pos="top", fontsize=9.0)

    o1 = [draw_node(ax, 6.15, 8.68, r=0.27, label="tanh", fc=C_ORANGE, fontsize=7.2),
          draw_node(ax, 6.15, 8.00, r=0.27, label="", fc=C_ORANGE)]
    o2 = [draw_node(ax, 7.45, 8.68, r=0.27, label="tanh", fc=C_ORANGE, fontsize=7.2),
          draw_node(ax, 7.45, 8.00, r=0.27, label="", fc=C_ORANGE)]
    ax.text(6.80, 7.67, "16 → 16", ha="center", va="bottom", fontsize=8.0, fontweight="bold")

    t1 = [draw_node(ax, 6.15, 6.50, r=0.27, label="tanh", fc=C_ORANGE, fontsize=7.2),
          draw_node(ax, 6.15, 5.82, r=0.27, label="", fc=C_ORANGE)]
    t2 = [draw_node(ax, 7.45, 6.50, r=0.27, label="tanh", fc=C_ORANGE, fontsize=7.2),
          draw_node(ax, 7.45, 5.82, r=0.27, label="", fc=C_ORANGE)]
    ax.text(6.80, 5.49, "16 → 16", ha="center", va="bottom", fontsize=8.0, fontweight="bold")

    connect_fully(ax, [y_mz, y_ir], o1, lw=0.66)
    connect_fully(ax, o1, o2, lw=0.66)
    connect_fully(ax, [y_mz, y_ir], t1, lw=0.66)
    connect_fully(ax, t1, t2, lw=0.66)

    n_om = draw_node(ax, 8.85, 8.34, r=0.33, label=r"$\omega$", fc=C_YELLOW, tc=C_BLACK, fontsize=11.0)
    n_ta = draw_node(ax, 8.85, 6.16, r=0.33, label=r"$\tau$", fc=C_YELLOW, tc=C_BLACK, fontsize=11.0)
    for src in o2:
        arrow_c2c(ax, src, n_om, lw=0.80)
    for src in t2:
        arrow_c2c(ax, src, n_ta, lw=0.80)

    # S^2 Tangent Physics Vector Field
    draw_box_node(
        ax, 10.90, 7.25, 2.55, 1.65,
        label=r"$S^2$ Tangent Dynamics" + "\n" + r"$\frac{d\mathbf{m}}{dt}=\omega(\mathbf{m}\!\times\!\hat{z})$" + "\n" + r"$+\tau(\mathbf{m}\!\times\!(\mathbf{m}\!\times\!\hat{z}))$",
        fc=C_GREY, tc=C_WHITE, fontsize=8.6, rounded=True, bold=True, linespacing=1.30
    )
    arrow_pts(ax, (9.18, 8.20), (9.60, 7.75), lw=0.95)
    arrow_pts(ax, (9.18, 6.30), (9.60, 6.75), lw=0.95)

    # RK4 Integrator
    draw_box_node(ax, 13.35, 7.25, 1.45, 1.30, label="RK4\nSolver\n" + r"($\|\mathbf{m}\|=1$)",
                  fc=C_BLUE, tc=C_BLACK, fontsize=9.0, rounded=True, bold=True)
    arrow_pts(ax, (12.20, 7.25), (12.60, 7.25), lw=0.95)

    # Output m(t), R_MTJ
    n_mout = draw_node(ax, 14.90, 7.25, r=0.39, label=r"$\mathbf{m}, R$", fc=C_GREY, tc=C_WHITE, fontsize=9.5)
    arrow_pts(ax, (14.10, 7.25), (14.49, 7.25), lw=0.95)

    # Feedback m(t) -> m_fb & m0 init cleanly above omega_theta Net label
    polyline_arrow(ax, [(14.90, 7.66), (14.90, 9.56), (2.85, 9.56), (2.85, 8.94)], lw=0.95)
    polyline_arrow(ax, [(1.43, 8.10), (2.25, 8.10), (2.25, 8.55), (2.46, 8.55)], lw=0.90)

    # Track A Loss
    draw_box_node(ax, 16.85, 7.25, 1.95, 1.30,
                  label="Loss\n" + r"$\mathrm{MSE}(\mathbf{m})$" + "\n" + r"$+5\,\mathrm{MSE}(m_z)$",
                  fc=C_LOSS, tc=C_BLACK, fontsize=9.2)
    arrow_pts(ax, (15.31, 7.25), (15.86, 7.25), lw=1.0)

    # =======================================================================
    # LOWER TRACK: Conditional Rational-Quadratic Spline Normalizing Flow
    # =======================================================================
    draw_dashdot_box(ax, 0.35, 0.35, 1.40, 3.90, label="Flow Input", label_pos="top", fontsize=10.5)
    draw_dashdot_box(ax, 2.00, 0.25, 13.55, 4.35,
                     label="Track B: Conditional Rational-Quadratic Spline Normalizing Flow (Stochastic WER)",
                     label_pos="top_left", fontsize=10.2)

    # Track B Inputs: I/Ic0, Delta, T, t_sw
    fi_ys = [3.70, 2.80, 1.90, 0.72]
    fi_lbls = [r"$I/I_{c0}$", r"$\Delta$", r"$T$", r"$t_{\mathrm{sw}}$"]
    fi_nodes = [draw_node(ax, 1.05, y, r=0.33, label=l, fc=C_WHITE, fontsize=9.2) for y, l in zip(fi_ys, fi_lbls)]

    # Conditioner MLP (32 -> 32) comfortably inside Track B box
    draw_dashdot_box(ax, 2.60, 1.65, 3.30, 2.38, label="Conditioner MLP", label_pos="top", fontsize=10.0)
    fc1 = draw_neuron_column(ax, 3.50, [3.55, 2.82, 2.10], r=0.28, fc=C_ORANGE, top_label="SiLU",
                             bottom_label=r"$n_1=32$", bottom_label_y=1.50, fontsize=7.6)
    fc2 = draw_neuron_column(ax, 5.00, [3.55, 2.82, 2.10], r=0.28, fc=C_ORANGE, top_label="SiLU",
                             bottom_label=r"$n_2=32$", bottom_label_y=1.50, fontsize=7.6)
    connect_fully(ax, fi_nodes[:3], fc1, lw=0.68)
    connect_fully(ax, fc1, fc2, lw=0.68)

    # Spline parameters (yellow)
    draw_box_node(
        ax, 7.45, 2.82, 2.15, 1.38,
        label="Spline Params\n" + r"$\mu,\ \sigma,\ (w_k,h_k,d_k)_{k=1}^8$",
        fc=C_YELLOW, tc=C_BLACK, fontsize=8.6, rounded=True, bold=True
    )
    for src in fc2:
        arrow_pts(ax, (src[0] + src[2], src[1]), (6.34, 2.82), lw=0.78)

    # Invertible Bijection (blue)
    draw_box_node(
        ax, 10.75, 2.55, 3.05, 1.60,
        label="Invertible Bijection\nAffine + 8-Bin RQS Spline\n" + r"$z = f_\theta(t_{\mathrm{sw}} \mid c) \sim \mathcal{N}(0,1)$",
        fc=C_BLUE, tc=C_BLACK, fontsize=8.8, rounded=True, bold=True
    )
    arrow_pts(ax, (8.55, 2.82), (9.20, 2.68), lw=0.95)

    # t_sw direct path cleanly along bottom well below n1=32, n2=32
    polyline_arrow(ax, [(1.39, 0.72), (10.75, 0.72), (10.75, 1.72)], lw=0.95)
    ax.text(6.45, 0.79, r"Observed switching time $t_{\mathrm{sw}}$ (inverse sampling $z \to t_{\mathrm{sw}}$ for WER)",
            ha="center", va="bottom", fontsize=8.3)

    # Density output
    draw_box_node(
        ax, 14.00, 2.55, 2.15, 1.40,
        label=r"$p(t_{\mathrm{sw}}\mid c)$" + "\n" + r"$=\mathcal{N}(z)\left|\frac{\partial z}{\partial t_{\mathrm{sw}}}\right|$",
        fc=C_GREY, tc=C_WHITE, fontsize=8.8, rounded=True, bold=True
    )
    arrow_pts(ax, (12.30, 2.55), (12.90, 2.55), lw=0.95)

    # Track B Loss
    draw_box_node(ax, 16.85, 2.55, 1.95, 1.30,
                  label="Loss\nExact NLL\n" + r"$-\log p(t_{\mathrm{sw}}\!\mid\!c)$",
                  fc=C_LOSS, tc=C_BLACK, fontsize=9.2)
    arrow_pts(ax, (15.10, 2.55), (15.86, 2.55), lw=1.0)

    fig.savefig(OUT_DIR / "05_MTJ_NeuralODE_NormFlow.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


# ===========================================================================
# 6. GaN_RF_TCN_FNO (Wideband 200 MHz RF GaN PA) — GaN_RF_TCN_FNO.ipynb
# ===========================================================================
def make_gan_rf_tcn_fno():
    fig, ax = new_canvas(
        figsize=(15.2, 6.9), xlim=(0.0, 18.4), ylim=(0.0, 8.3),
        title="U(1) Phase-Equivariant RF GaN PA Architecture — Causal TCN & Spectral FNO (GaN_RF_TCN_FNO.ipynb)"
    )

    draw_dashdot_box(ax, 0.35, 1.65, 1.35, 3.85, label="Data Input", label_pos="top", fontsize=11.0)
    draw_dashdot_box(ax, 2.00, 0.15, 13.65, 7.50)  # Outer model
    draw_dashdot_box(ax, 2.35, 2.75, 1.55, 4.00, label="Envelope\nInvariants", label_pos="top", fontsize=10.0)
    draw_dashdot_box(ax, 4.30, 2.50, 4.90, 4.45, label="Phase-Invariant Sequence Operator (TCN or FNO)", label_pos="top", fontsize=10.2)
    draw_dashdot_box(ax, 4.30, 0.72, 4.90, 1.38, label="Data preparation (Causal I/Q Taps)", label_pos="bottom", fontsize=9.8)
    draw_dashdot_box(ax, 9.60, 2.05, 5.75, 4.90, label="U(1)-Equivariant Complex Memory-Tap Head", label_pos="top", fontsize=10.2)

    # Inputs x_I(t), x_Q(t)
    n_xi = draw_node(ax, 1.03, 4.55, r=0.38, label=r"$x_I(t)$", fc=C_WHITE, fontsize=10.0)
    n_xq = draw_node(ax, 1.03, 2.65, r=0.38, label=r"$x_Q(t)$", fc=C_WHITE, fontsize=10.0)

    # Envelope Invariant nodes r, r^2, r^3, r^4
    r_ys = [6.20, 5.20, 4.20, 3.20]
    r_lbls = [r"$r=|x|$", r"$r^2$", r"$r^3$", r"$r^4$"]
    r_nodes = [draw_node(ax, 3.12, y, r=0.36, label=l, fc=C_GREY, tc=C_WHITE, fontsize=9.0 if i == 0 else 10.0)
               for i, (y, l) in enumerate(zip(r_ys, r_lbls))]
    for src in [n_xi, n_xq]:
        for dst in r_nodes:
            arrow_c2c(ax, src, dst, lw=0.66)

    # Sequence Operator Backbone — Upper sub-block: TCN, Lower sub-block: FNO
    draw_box_node(ax, 5.20, 5.65, 1.35, 0.95, label="1×1 Conv\n(C=24)", fc=C_BLUE, tc=C_BLACK, fontsize=8.5, rounded=True, bold=True)
    draw_box_node(ax, 7.62, 5.65, 2.68, 1.25, label="4× Residual TCN Blocks\nCausal Conv1D (k=3)\nd ∈ {1,2,4,8} + SiLU",
                  fc=C_BLUE, tc=C_BLACK, fontsize=8.2, rounded=True, bold=True)
    arrow_pts(ax, (5.90, 5.65), (6.26, 5.65), lw=0.95)
    # Clean residual skip arrow using FancyArrowPatch (matches all other arrowheads!)
    arrow_pts(ax, (6.50, 6.32), (8.75, 6.32), lw=0.90, rad=-0.22)
    ax.text(7.62, 6.64, "+ residual skip", ha="center", va="bottom", fontsize=7.8, fontweight="bold")

    draw_box_node(ax, 5.20, 3.40, 1.35, 0.95, label="1×1 Conv\n(C=16)", fc=C_BLUE, tc=C_BLACK, fontsize=8.5, rounded=True, bold=True)
    draw_box_node(ax, 7.62, 3.40, 2.68, 1.25, label="3× Spectral FNO Layers\nrFFT → 96 Modes → irFFT\n+ 1×1 Conv + SiLU",
                  fc=C_BLUE, tc=C_BLACK, fontsize=8.2, rounded=True, bold=True)
    arrow_pts(ax, (5.90, 3.40), (6.26, 3.40), lw=0.95)
    arrow_pts(ax, (6.50, 4.07), (8.75, 4.07), lw=0.90, rad=-0.22)
    ax.text(7.62, 4.39, "+ residual skip", ha="center", va="bottom", fontsize=7.8, fontweight="bold")

    ax.text(5.20, 4.52, "— or —", ha="center", va="center", fontsize=8.8, style="italic", color="#444444")

    for src in r_nodes[:2]:
        arrow_pts(ax, (src[0] + src[2], src[1]), (4.50, 5.65), lw=0.72)
    for src in r_nodes[2:]:
        arrow_pts(ax, (src[0] + src[2], src[1]), (4.50, 3.40), lw=0.72)

    # Data preparation: Causal tapped delay line (routed cleanly outside x_Q circle!)
    draw_box_node(ax, 5.65, 1.40, 2.15, 0.85, label=r"$x_I(t-\tau),\ \tau=0..8$", fc=C_YELLOW, tc=C_BLACK, fontsize=8.8, rounded=True, bold=True)
    draw_box_node(ax, 8.00, 1.40, 2.02, 0.85, label=r"$x_Q(t-\tau),\ \tau=0..8$", fc=C_YELLOW, tc=C_BLACK, fontsize=8.8, rounded=True, bold=True)
    polyline_arrow(ax, [(0.64, 4.55), (0.50, 4.55), (0.50, 1.45), (4.55, 1.45)], lw=0.88)
    polyline_arrow(ax, [(1.03, 2.26), (1.03, 1.12), (6.97, 1.12)], lw=0.88)

    # Complex Gain Head (orange)
    draw_box_node(ax, 10.70, 4.55, 1.72, 1.45, label="Gain Head\n1×1 Conv\n+ FIR skip\n(2×9 taps)",
                  fc=C_ORANGE, tc=C_BLACK, fontsize=8.5, rounded=True, bold=True)
    arrow_pts(ax, (8.98, 5.65), (9.82, 4.88), lw=0.95)
    arrow_pts(ax, (8.98, 3.40), (9.82, 4.22), lw=0.95)

    # Complex dynamic gains g_re, g_im (yellow)
    n_gre = draw_node(ax, 12.32, 5.40, r=0.39, label=r"$g_{\mathrm{re}}(\tau)$", fc=C_YELLOW, tc=C_BLACK, fontsize=8.8)
    n_gim = draw_node(ax, 12.32, 3.70, r=0.39, label=r"$g_{\mathrm{im}}(\tau)$", fc=C_YELLOW, tc=C_BLACK, fontsize=8.8)
    arrow_pts(ax, (11.58, 4.92), (11.93, 5.28), lw=0.90)
    arrow_pts(ax, (11.58, 4.18), (11.93, 3.82), lw=0.90)

    # Complex FIR Mixer (grey) — crisp non-overlapping inline formula
    draw_box_node(
        ax, 14.12, 4.55, 2.15, 1.65,
        label="Complex FIR Mixer\n" + r"$y(t)=\Sigma_{\tau=0}^{8}\,g_\tau(t)x(t-\tau)$" + "\n(exact U(1) symmetry)",
        fc=C_GREY, tc=C_WHITE, fontsize=8.0, rounded=True, bold=True, linespacing=1.42
    )
    arrow_pts(ax, (12.71, 5.32), (13.02, 4.90), lw=0.92)
    arrow_pts(ax, (12.71, 3.78), (13.02, 4.20), lw=0.92)
    polyline_arrow(ax, [(8.00, 0.96), (8.00, 0.80), (13.65, 0.80), (13.65, 3.70)], lw=0.90)
    polyline_arrow(ax, [(5.65, 0.96), (5.65, 0.80), (13.65, 0.80), (13.65, 3.70)], lw=0.90)

    # Outputs y_I, y_Q + Loss box (symmetric L-bends)
    n_yi = draw_node(ax, 14.92, 6.28, r=0.34, label=r"$y_I$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)
    n_yq = draw_node(ax, 14.92, 2.75, r=0.34, label=r"$y_Q$", fc=C_GREY, tc=C_WHITE, fontsize=10.5)
    polyline_arrow(ax, [(14.12, 5.40), (14.12, 6.28), (14.56, 6.28)], lw=0.92)
    polyline_arrow(ax, [(14.12, 3.70), (14.12, 2.75), (14.56, 2.75)], lw=0.92)

    draw_box_node(ax, 17.00, 4.55, 1.95, 1.35, label="Loss\nI/Q MSE\n(NMSE dB)", fc=C_LOSS, tc=C_BLACK, fontsize=9.8)
    arrow_pts(ax, (15.28, 6.28), (16.20, 5.24), lw=0.95)
    arrow_pts(ax, (15.28, 2.75), (16.20, 3.86), lw=0.95)

    fig.savefig(OUT_DIR / "06_GaN_RF_TCN_FNO.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


# ===========================================================================
# 7. PiMLP_CMOS (45nm / Multi-Node CMOS I-V & C-V) — IV_curve_train_v3_45nmIV_transfer_Opt.ipynb
# ===========================================================================
def make_pimlp_cmos():
    fig, ax = new_canvas(
        figsize=(14.6, 6.2), xlim=(0.0, 17.8), ylim=(0.0, 7.4),
        title="PiMLP_CMOS Architecture — Joint 45nm / Multi-Node CMOS I-V & C-V Compact Model"
    )

    draw_dashdot_box(ax, 0.40, 1.40, 1.35, 3.55, label="Data Input", label_pos="top", fontsize=11.0)
    draw_dashdot_box(ax, 2.05, 0.25, 13.15, 6.45)  # Outer model
    draw_dashdot_box(ax, 2.38, 1.40, 1.55, 3.55, label="Data\npreparation", label_pos="bottom", fontsize=10.2)
    draw_dashdot_box(ax, 6.10, 1.45, 4.15, 3.75, label=r"Shared $C^\infty$ Backbone MLP", label_pos="top", fontsize=10.8)
    draw_dashdot_box(ax, 10.65, 1.00, 4.25, 4.45, label="Dual Physics Heads (I-V & C-V)", label_pos="top", label_x=11.90, fontsize=10.0)

    # Data Input: Vgs, Vds
    n_vg = draw_node(ax, 1.08, 3.95, r=0.39, label=r"$V_{\mathrm{gs}}$", fc=C_WHITE, fontsize=10.5)
    n_vd = draw_node(ax, 1.08, 2.35, r=0.39, label=r"$V_{\mathrm{ds}}$", fc=C_WHITE, fontsize=10.5)

    # Data preparation (yellow)
    y_vg = draw_node(ax, 3.12, 3.95, r=0.36, label=r"$V_{\mathrm{gs}}$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.0)
    y_vd = draw_node(ax, 3.12, 2.35, r=0.36, label=r"$V_{\mathrm{ds}}$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.0)
    arrow_c2c(ax, n_vg, y_vg, lw=0.95)
    arrow_c2c(ax, n_vd, y_vd, lw=0.95)

    # Physics feature transform nodes (grey)
    f1 = draw_node(ax, 5.05, 4.55, r=0.42, label=r"$V_{\mathrm{gs}}/V_{\mathrm{dd}}$", fc=C_GREY, tc=C_WHITE, fontsize=8.0)
    f2 = draw_node(ax, 5.05, 3.30, r=0.42, label=r"$|V_{\mathrm{ds}}|/V_{\mathrm{dd}}$", fc=C_GREY, tc=C_WHITE, fontsize=7.6)
    f3 = draw_node(ax, 5.05, 2.05, r=0.42, label="ln(1+\n" + r"$|V_{\mathrm{ds}}|$)", fc=C_GREY, tc=C_WHITE, fontsize=7.5)
    arrow_c2c(ax, y_vg, f1, lw=0.92)
    arrow_c2c(ax, y_vd, f2, lw=0.92)
    arrow_c2c(ax, y_vd, f3, lw=0.92)

    # Shared Backbone MLP (32 -> 32 -> 16)
    mlp_ys = [4.65, 3.85, 2.85, 2.10]
    c1 = draw_neuron_column(ax, 6.85, mlp_ys, r=0.33, fc=C_ORANGE, top_label="tanh", dots_y=3.35,
                            bottom_label=r"$n_1=32$", bottom_label_y=1.28, fontsize=8.5)
    c2 = draw_neuron_column(ax, 8.15, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=3.35,
                            bottom_label=r"$n_2=32$", bottom_label_y=1.28, fontsize=8.5)
    c3 = draw_neuron_column(ax, 9.45, mlp_ys, r=0.33, fc=C_ORANGE, top_label="SiLU", dots_y=3.35,
                            bottom_label=r"$n_3=16$", bottom_label_y=1.28, fontsize=8.5)

    connect_fully(ax, [f1, f2, f3], c1, lw=0.68)
    connect_fully(ax, c1, c2, lw=0.68)
    connect_fully(ax, c2, c3, lw=0.68)

    # Upper Head: Current Ids
    n_logg = draw_node(ax, 11.30, 4.42, r=0.37, label=r"$\log g$", fc=C_YELLOW, tc=C_BLACK, fontsize=9.6)
    for src in c3:
        arrow_c2c(ax, src, n_logg, lw=0.72)

    draw_box_node(
        ax, 13.00, 4.42, 2.05, 1.25,
        label=r"$\tanh\!\left(\frac{V_{\mathrm{ds}}}{V_{\mathrm{lin}}}\right)$" + "\n" + r"$\times\,I_0\,\exp(\log g)$",
        fc=C_GREY, tc=C_WHITE, fontsize=8.8, rounded=True, bold=True
    )
    arrow_pts(ax, (11.68, 4.42), (11.95, 4.42), lw=0.92)
    n_ids = draw_node(ax, 14.48, 4.42, r=0.34, label=r"$I_{\mathrm{ds}}$", fc=C_GREY, tc=C_WHITE, fontsize=10.2)
    arrow_pts(ax, (14.04, 4.42), (14.13, 4.42), lw=0.92)

    # Lower Head: Gate Capacitance Cgg
    n_hc = draw_node(ax, 11.30, 2.02, r=0.37, label=r"$h_c$", fc=C_YELLOW, tc=C_BLACK, fontsize=10.5)
    for src in c3:
        arrow_c2c(ax, src, n_hc, lw=0.72)

    draw_box_node(
        ax, 13.00, 2.02, 2.05, 1.15,
        label=r"$C_0\,\mathrm{softplus}$" + "\n" + r"$(h_c + 0.5)$",
        fc=C_GREY, tc=C_WHITE, fontsize=8.8, rounded=True, bold=True
    )
    arrow_pts(ax, (11.68, 2.02), (11.95, 2.02), lw=0.92)
    n_cgg = draw_node(ax, 14.48, 2.02, r=0.34, label=r"$C_{\mathrm{gg}}$", fc=C_GREY, tc=C_WHITE, fontsize=9.8)
    arrow_pts(ax, (14.04, 2.02), (14.13, 2.02), lw=0.92)

    # Skip rail from Vds cleanly over top clearing Dual Physics Heads label
    polyline_arrow(ax, [(3.50, 2.35), (3.70, 2.35), (3.70, 6.24), (13.88, 6.24), (13.88, 5.08)], lw=0.90)
    ax.text(8.45, 6.32, r"$V_{\mathrm{ds}}$ skip (exact $I_{\mathrm{ds}}(0)=0$ & odd symmetry)", ha="center", va="bottom", fontsize=8.5)

    # Loss box on right
    draw_box_node(
        ax, 16.45, 3.22, 1.95, 1.48,
        label="Loss\nLog-$I$ MSE\n" + r"$+\lambda_1\,\mathrm{Lin}$-$I$" + "\n" + r"$+\lambda_2\,C_{\mathrm{gg}}$",
        fc=C_LOSS, tc=C_BLACK, fontsize=9.2
    )
    arrow_pts(ax, (14.84, 4.42), (15.46, 3.60), lw=0.95)
    arrow_pts(ax, (14.84, 2.02), (15.46, 2.84), lw=0.95)

    fig.savefig(OUT_DIR / "07_PiMLP_CMOS_45nm.png", bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


if __name__ == "__main__":
    make_pirnn_reram()
    make_pigru_feram()
    make_pimlp_tft()
    make_pimlp_gaa()
    make_mtj_ode_flow()
    make_gan_rf_tcn_fno()
    make_pimlp_cmos()
    print("Generated all 7 architecture diagrams in:", OUT_DIR)
