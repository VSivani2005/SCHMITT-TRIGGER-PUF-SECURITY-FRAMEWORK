"""Independent re-derivation of the noise inconsistency between Table 2 and Figs. 9-12
of Grossi et al. (IEEE Access 2025), WITHOUT the digital twin.

Uses only: the paper's printed numbers (typed below), the paper's bit-error model
p = Phi(-|P_i - P_j| / (sqrt(2) sigma)), and an assumed SHAPE for the distribution of
pin mean periods. Both published quantities depend on sigma only through
sigma / s (s = spread of the pin means), so the RATIO of the two implied sigmas does
not depend on s, the mean period, R, C or any other twin parameter. The shape is
varied (Gaussian, uniform, Student-t 3, and the twin's own population for reference)
to show how much the ratio depends on it.

    python tools/verify_noise_ratio.py            # writes results-independent output to stdout
                                                  # and validation_runs/noise_ratio.json
"""
import json
import math
import os
import sys

import numpy as np
from scipy.optimize import brentq
from scipy.special import ndtr

# ---- the paper's printed numbers ----------------------------------------------------------
TABLE2_A1 = [93.65, 84.08, 89.02, 78.25, 86.59]   # steadiness %, A = 1, boards 1-5 (Table 2)
FIG_ACC_A1 = 15.0                                # % acceptable 128-bit CRPs at A = 1 (Figs. 9-12)
FIG_ACC_A1000_MIN = 92.0                         # % acceptable at A = 1000 (Figs. 9-12, "over 92 %")
N_PINS, CRP_BITS, THR = 30, 128, 1e-7            # pins per device; bits per CRP; acceptable if P(any error) <= THR
N_DEV, N_CRP = 400, 600                          # Monte-Carlo sizes
rng = np.random.default_rng(20251130)

SHAPES = {
    "gaussian": lambda n: rng.standard_normal(n),
    "uniform": lambda n: rng.uniform(-math.sqrt(3), math.sqrt(3), n),
    "student-t3 (heavy tails)": lambda n: rng.standard_t(3, n) / math.sqrt(3.0),
}


def populations(shape):
    return [SHAPES[shape](N_PINS) for _ in range(N_DEV)]


def steadiness(mus, sigma):
    out = []
    for mu in mus:
        i, j = np.triu_indices(len(mu), 1)
        p = ndtr(np.abs(mu[i] - mu[j]) / (math.sqrt(2) * sigma))
        out.append(100 * (1 + np.mean(np.log2(np.maximum(p, 1e-300)))))
    return float(np.mean(out))


def acceptable(mus, sigma, pairs):
    acc = []
    for mu, pr in zip(mus, pairs):
        gap = np.abs(mu[pr[:, :, 0]] - mu[pr[:, :, 1]])
        pe = ndtr(-gap / (math.sqrt(2) * sigma))
        p_crp = -np.expm1(np.sum(np.log1p(-np.minimum(pe, 1 - 1e-16)), 1))
        acc.append(np.mean(p_crp <= THR))
    return 100 * float(np.mean(acc))


def random_pairs(n_dev):
    out = []
    for _ in range(n_dev):
        a = rng.integers(0, N_PINS, (N_CRP, CRP_BITS))
        b = (a + rng.integers(1, N_PINS, (N_CRP, CRP_BITS))) % N_PINS
        out.append(np.stack([a, b], -1))
    return out


def solve(f, target, lo=1e-6, hi=1e3):
    return brentq(lambda ls: f(math.exp(ls)) - target, math.log(lo), math.log(hi), xtol=1e-6)


def analyse(mus):
    pairs = random_pairs(len(mus))
    s_tab = [math.exp(solve(lambda s: steadiness(mus, s), t)) for t in TABLE2_A1]
    s_fig = math.exp(solve(lambda s: acceptable(mus, s, pairs), FIG_ACC_A1))
    # what Figs. 9-12 would show at the Table-2 noise, and Table 2 at the figure noise
    s_med = float(np.median(s_tab))
    return dict(sigma_table2_over_s=s_tab, sigma_figs_over_s=s_fig,
                ratio_per_board=[x / s_fig for x in s_tab], ratio_median=s_med / s_fig,
                acceptable_A1_at_table2_sigma=acceptable(mus, s_med, pairs),
                acceptable_A1000_at_table2_sigma=acceptable(mus, s_med / math.sqrt(1000), pairs),
                steadiness_A1_at_figs_sigma=steadiness(mus, s_fig))


def main():
    out = {}
    for shape in SHAPES:
        out[shape] = analyse(populations(shape))
        r = out[shape]
        print(f"{shape:26s} ratio sigma(Table 2)/sigma(Figs 9-12): median {r['ratio_median']:.0f}, per board "
              + ", ".join(f"{x:.0f}" for x in r["ratio_per_board"])
              + f"; acceptable CRPs at the Table-2 noise: A=1 {r['acceptable_A1_at_table2_sigma']:.2f}%, "
              f"A=1000 (white noise) {r['acceptable_A1000_at_table2_sigma']:.1f}%")
    try:                                                     # the twin's own pin population, for reference only
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from twin import calibrate as C
        p, _ = C.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "calibration.json"))
        mus = [m - m.mean() for m in C._nominal_periods(p, range(500, 500 + 200))]
        sd = float(np.mean([m.std() for m in mus]))
        out["twin population (reference)"] = analyse([m / sd for m in mus])
        r = out["twin population (reference)"]
        print(f"{'twin population (reference)':26s} ratio median {r['ratio_median']:.0f}")
    except Exception as ex:                                  # the independent result does not need the twin
        print("twin reference skipped:", ex)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.makedirs(os.path.join(root, "validation_runs"), exist_ok=True)
    with open(os.path.join(root, "validation_runs", "noise_ratio.json"), "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
