"""Static figures for the manuscript + a CSV of every plotted series.
Validated categorical palette (fixed order), 2 px lines, distinct markers per
series (identity never by colour alone), legend for >= 2 series."""
import csv
import os

import numpy as np

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]
MARKERS = ["o", "s", "^", "D", "v"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK2,
        "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
        "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
        "grid.color": GRID, "grid.linewidth": 0.8, "legend.frameon": False, "figure.dpi": 150})
    return plt


def available():
    try:
        _plt()
        return True
    except Exception:
        return False


def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def lines(out, name, x, series, xlabel, ylabel, title, logx=False, hline=None,
          hline_label=None, ylim=None):
    """series: {label: y-array} (<= 5)."""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    for n, (lab, y) in enumerate(series.items()):
        ax.plot(x, y, color=SERIES[n % 5], marker=MARKERS[n % 5], ms=6, lw=2, label=lab)
    if hline is not None:
        ax.axhline(hline, color=INK2, lw=1, ls="--", label=hline_label)
    if logx:
        ax.set_xscale("log")
    if ylim:
        ax.set_ylim(*ylim)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", color=INK)
    if len(series) > 1 or hline is not None:
        ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, name + ".png"))
    plt.close(fig)
    write_csv(os.path.join(out, name + ".csv"), ["x"] + list(series),
              [[xv] + [series[k][i] for k in series] for i, xv in enumerate(x)])


def scatter(out, name, x, y, labels, xlabel, ylabel, title):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    ax.plot(x, y, "o", color=SERIES[0], ms=6)
    for xi, yi, lab in zip(x, y, labels):
        ax.annotate(lab, (xi, yi), fontsize=6, color=INK2, xytext=(3, 3), textcoords="offset points")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(os.path.join(out, name + ".png"))
    plt.close(fig)
    write_csv(os.path.join(out, name + ".csv"), ["label", "x", "y"],
              [[l, a, b] for l, a, b in zip(labels, x, y)])


def grouped_scatter(out, name, groups, xlabel, ylabel, title):
    """groups: {label: (x, y)} (<= 5)."""
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    for n, (lab, (x, y)) in enumerate(groups.items()):
        ax.plot(x, y, MARKERS[n % 5], color=SERIES[n % 5], ms=7, label=lab)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", color=INK)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, name + ".png"))
    plt.close(fig)
    write_csv(os.path.join(out, name + ".csv"), ["series", "x", "y"],
              [[lab, a, b] for lab, (x, y) in groups.items() for a, b in zip(x, y)])


def histogram(out, name, values, xlabel, title):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(6, 3.4))
    ax.hist(values, bins=40, color=SERIES[0], edgecolor="white", linewidth=0.5)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Count")
    ax.set_title(title, loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(os.path.join(out, name + ".png"))
    plt.close(fig)
    write_csv(os.path.join(out, name + ".csv"), ["i", "value"], list(enumerate(values)))


def response_image(out, R, name="fig8_responses"):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7, 2.6))
    ax.imshow(R.astype(int), cmap="gray", vmin=0, vmax=1, aspect="auto", interpolation="nearest")
    ax.grid(False)
    ax.set_xlabel("Response bit")
    ax.set_ylabel("Challenge")
    ax.set_title(f"{R.shape[0]} CRPs, {R.shape[1]}-bit responses (white = 1)", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(os.path.join(out, name + ".png"))
    plt.close(fig)
