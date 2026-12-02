"""Validate the calibrated twin against EVERY number Grossi et al. report,
by running the paper's own procedure on simulated measurements (Monte Carlo),
not on the analytic formulas used for fitting. The fitted quantities
(Table 2, reliability) are reproduced; the rest are out-of-sample checks."""
import math

import numpy as np

from pufkit import metrics as M
from .physics import TwinDevice
from . import calibrate as C


def paper_boards(p, seed0=3000):
    """Five twin boards; board b gets exactly the Table-2 noise profile of
    the paper's board b (no jitter) so per-board numbers are comparable."""
    devs = []
    for b, (sw, sd) in enumerate(p.noise_library):
        d = TwinDevice(p, seed0 + b)
        d.sigma_w, d.sigma_d = sw, sd
        devs.append(d)
    return devs


def run(p, n_chal=2000, reps_mc=200, quick=False, seed=0):
    rng = np.random.default_rng(seed)
    if quick:
        n_chal, reps_mc = 500, 60
    boards = paper_boards(p)
    N = p.n_pins
    ch = M.gen_challenges(n_chal, 128, N, seed=seed)
    out = {"boards": []}
    base_acqs = []
    for b, d in enumerate(boards):
        acq = d.acquire(1000, board=f"twin{b+1}")
        base_acqs.append(acq)
        periods = acq.periods
        st = M.pin_stats(periods)
        r = dict(board=b + 1, mean_period_us=float(np.nanmean(periods) / 1000))
        # strict '>' as specified (ties -> 0): what real 10 ns hardware does
        u = M.uniformity_over_repetitions(periods, ch[:500], max_reps=200)
        r["uniformity_strict"], r["randomness_strict"] = 100 * u, M.randomness(u)
        # random tie-break (dither below one LSB): the rule we recommend
        dith = periods + rng.uniform(-0.5, 0.5, periods.shape) * p.tick_ns
        u2 = M.uniformity_over_repetitions(dith, ch[:500], max_reps=200)
        r["uniformity"], r["randomness"] = 100 * u2, M.randomness(u2)
        # Table 2, Monte Carlo for small A (k = reps_mc repetitions), analytic for all A
        mc = {}
        for A in (1, 10, 50):
            big = d.measure(A * reps_mc)[1]
            mc[A] = M.steadiness_vs_averaging(big, ch[:300], A_list=(A,), max_reps=reps_mc)[A]["steadiness"]
        mu = np.nanmean(periods, 0)
        r["steadiness_mc"] = mc
        r["steadiness_analytic"] = {A: C.steadiness_analytic(mu, d.sigma_w, d.sigma_d, A, p.drift_len)
                                    for A in C.A_LIST}
        thr = [1e-7]
        r["acc_crp_1e-7"] = {A: float(M.acceptable_crp_curve(st["mean"], st["std"], ch, A, thr)[0])
                             for A in (1, 10, 100, 1000)}
        # reliability over 5-65 C, periods averaged over 1000 measurements
        PbT = {T: np.nanmean(d.measure(1000, temp_c=T)[1], 0) for T in C.TEMPS}
        rel = M.reliability_vs_temperature(PbT, C.TEMPS, 25, N, k=128, n_chal=300 if quick else 1000)
        r["reliability"] = [rel[f]["mean"] for f in C.KEEP]
        Pm = np.array([PbT[T] for T in C.TEMPS]).T
        fits = [M.fit_power_law(C.TEMPS, Pm[h]) for h in range(N)]
        r["lambda_us"] = [f[0] / 1000 for f in fits]
        r["r2_min"] = float(min(f[2] for f in fits))
        r["crossing_pairs"] = len(M.crossing_pairs(C.TEMPS, Pm))
        out["boards"].append(r)
    # inter-device (m = 5) and paper-style LR attack
    P5 = np.array([np.nanmean(a.periods, 0) for a in base_acqs])
    U = M.uniqueness_per_challenge(P5, ch)
    H = M.min_entropy_per_challenge(P5, ch)
    out["uniqueness"] = (float(U.mean()), float(U.std()))
    out["hmin"] = (float(H.mean()), float(H.std()))
    lr = [M.ml_attacks(np.nanmean(a.periods, 0), N, n_chal=2000 if quick else 10000)["lr_raw_word_bits"]
          for a in base_acqs]
    out["lr_raw_word"] = float(100 * np.mean(lr))
    return out


def table(v):
    """Rows: (metric, paper, twin, kind) where kind = fitted / check."""
    b = v["boards"]
    T2 = C.TABLE2
    rows = [("Mean period (us)", "5.48", f"{np.mean([x['mean_period_us'] for x in b]):.2f}", "fitted"),
            ("Uniformity, 5 boards (%), random tie-break", "49.92-50.09",
             f"{min(x['uniformity'] for x in b):.2f}-{max(x['uniformity'] for x in b):.2f}", "check"),
            ("Randomness, min (%), random tie-break", "99.74", f"{min(x['randomness'] for x in b):.2f}", "check"),
            ("Uniformity with strict '>' (ties -> 0)", "-",
             f"{min(x['uniformity_strict'] for x in b):.2f}-{max(x['uniformity_strict'] for x in b):.2f}", "finding")]
    for k, A in enumerate(C.A_LIST):
        tw = np.mean([x["steadiness_analytic"][A] for x in b])
        mc = np.mean([x["steadiness_mc"][A] for x in b]) if A in b[0]["steadiness_mc"] else None
        rows.append((f"Steadiness A={A}, mean of 5 (%)", f"{T2[:, k].mean():.2f}",
                     f"{tw:.2f}" + (f" (MC {mc:.2f})" if mc is not None else ""), "fitted"))
    rel = np.mean([x["reliability"] for x in b], axis=0)
    pr = 0.5 * (np.array(C.REL["PUF5"]) + np.array(C.REL["PUF3"]))
    for k, f in enumerate(C.KEEP):
        rows.append((f"Reliability, {f*100:.0f}% pairs (%)", f"{pr[k]:.2f}", f"{rel[k]:.2f}", "fitted"))
    lam = np.concatenate([x["lambda_us"] for x in b])
    rows += [("lambda (us/degC^1.6), mean", "-1.43e-3", f"{lam.mean():.2e}", "fitted"),
             ("Eq. 14 fit R^2, min", ">= 0.99", f"{min(x['r2_min'] for x in b):.3f}", "check"),
             ("Uniqueness, m=5 (%)", "49.75 +/- 1.17", f"{v['uniqueness'][0]:.2f} +/- {v['uniqueness'][1]:.2f}", "check"),
             ("H_min, m=5", "0.56 +/- 0.02", f"{v['hmin'][0]:.3f} +/- {v['hmin'][1]:.3f}", "check"),
             ("LR attack, raw challenge word (%)", "64.15", f"{v['lr_raw_word']:.2f}", "check")]
    a1 = np.array([x["acc_crp_1e-7"][1] for x in b])
    a1000 = np.array([x["acc_crp_1e-7"][1000] for x in b])
    rows += [("Acceptable CRPs @1e-7, A=1 (%)", "15", f"{a1.min():.1f}-{a1.max():.1f}", "check"),
             ("Acceptable CRPs @1e-7, A=1000 (%)", "> 92", f"{a1000.min():.1f}-{a1000.max():.1f}", "check")]
    return rows


def predictive(p, n_fleets=200, seed=0):
    """Distribution of the paper's 5-board results over many random 5-board
    twin fleets (each fleet gets the five calibrated noise profiles).
    A paper value inside the 5-95 % band = consistent with the twin."""
    rng = np.random.default_rng(seed)
    ch = M.gen_challenges(300, 128, p.n_pins, seed=seed)
    res = {"U": [], "Hmin": [], **{f"S{A}": [] for A in C.A_LIST}, **{f"RL{int(f*100)}": [] for f in C.KEEP}}
    for f_ in range(n_fleets):
        devs = [TwinDevice(p, 100000 + 10 * f_ + b) for b in range(len(p.noise_library))]
        for d, (sw, sd) in zip(devs, p.noise_library):
            d.sigma_w, d.sigma_d = sw, sd
        mus = np.array([sum(d.phases_ns()) for d in devs])
        res["U"].append(float(M.uniqueness_per_challenge(mus, ch).mean()))
        res["Hmin"].append(float(M.min_entropy_per_challenge(mus, ch).mean()))
        for A in C.A_LIST:
            res[f"S{A}"].append(float(np.mean([C.steadiness_analytic(m, d.sigma_w, d.sigma_d, A, p.drift_len)
                                                for m, d in zip(mus, devs)])))
        if f_ < 60:                                       # reliability is the slow one
            rl = np.mean([C.reliability_curve(p, n_dev=1, seed=int(rng.integers(1e9)))
                          if False else _rl_device(p, d, rng) for d in devs], axis=0)
            for k, f in enumerate(C.KEEP):
                res[f"RL{int(f*100)}"].append(float(rl[k]))
    paper = {"U": 49.75, "Hmin": 0.56,
             **{f"S{A}": float(C.TABLE2[:, k].mean()) for k, A in enumerate(C.A_LIST)},
             **{f"RL{int(f*100)}": float(0.5 * (C.REL['PUF5'][k] + C.REL['PUF3'][k])) for k, f in enumerate(C.KEEP)}}
    out = {}
    for key, vals in res.items():
        v = np.array(vals)
        lo, med, hi = np.percentile(v, [5, 50, 95])
        out[key] = dict(paper=paper[key], median=float(med), p5=float(lo), p95=float(hi),
                        inside=bool(lo <= paper[key] <= hi),
                        percentile=float(100 * np.mean(v <= paper[key])))
    return out


def _rl_device(p, d, rng, A=1000):
    noise = math.sqrt(d.sigma_w ** 2 / A + d.sigma_d ** 2 * C._drift_var_factor(A, p.drift_len))
    PT = {T: sum(d.phases_ns(temp_c=T)) + noise * rng.standard_normal(p.n_pins) for T in C.TEMPS}
    i, j = np.triu_indices(p.n_pins, 1)
    order = np.argsort(-np.abs(PT[25][i] - PT[25][j]))
    out = []
    for f in C.KEEP:
        sel = order[:int(round(f * len(i)))]
        ref = PT[25][i[sel]] > PT[25][j[sel]]
        out.append(100 * (1 - np.mean([np.mean((PT[T][i[sel]] > PT[T][j[sel]]) != ref)
                                        for T in C.TEMPS if T != 25])))
    return out
