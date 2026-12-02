"""Run the whole software-only study, stage by stage, and write results/.

    python -m twin.run_all --smoke          # ~2 min: every stage, tiny samples (installation check)
    python -m twin.run_all --quick          # ~6 min: small samples
    python -m twin.run_all                  # ~20-30 min: the numbers in the paper
    python -m twin.run_all --resume         # skip stages whose results exist for this profile
    python -m twin.run_all --only n3,apps   # run some stages (others are read from results/)
    python -m twin.run_all --recalibrate    # refit the twin to the paper first

Every stage writes results/stage_<name>.json, so a run can be done in pieces
(useful where each execution window is short) and resumed. The report stage
writes results/REPORT.md, results/numbers.tex (every number quoted in the
paper's prose, as a LaTeX macro), results/tables.tex, results/claims.md and
results/MANIFEST.json (versions, timings, SHA-256 of every output).
"""
import os as _os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    _os.environ.setdefault(_v, "1")     # V9 runs model fits in parallel processes; threaded BLAS/OpenMP oversubscribes
import argparse
import hashlib
import json
import math
import os
import platform
import random
import sys
import time

import numpy as np

from pufkit import plots, keygen as K
from . import calibrate as C, validate as V, experiments as E, applications as A, validation_plus as VP
from . import run_extra as RX
from .physics import TwinDevice

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(os.environ.get("PUF_TWIN_RESULTS", os.path.join(ROOT, "results")))
STAGES = ["calibration", "validation", "n1", "n2", "n3", "n4", "robust", "enrol", "keyfinal", "vstats", "apps",
          "embedded"] + RX.NEW_STAGES + ["report"]

# sample sizes per profile: smoke (installation check), quick, full
PROF = {
    "smoke": dict(v8n=3, val_quick=True, fleets=10, n1m=4, n1rounds=(100,), n2m=4, n3q=True, hm_reps=2, n4m=2,
                  n4G=(4, 5), n4t=(1, 2), n4tr=4, n4modes=(0,), n4margins=(2.0, 3.0), ncand=2, v6n=4, v6m=3,
                  v6tr=4, kf_m=2, kf_tr=4, v1dev=20, v3cases=2, v3reps=8, v4f=(0.5, 1.0), v5f=8, v5lr=3,
                  v7df=(0, 3), v7q=True, a1q=40, a1fleet=(100,), a2m=2, a2s=10, a3m=2, a3tr=8, emb=2),
    "quick": dict(v8n=8, val_quick=True, fleets=60, n1m=8, n1rounds=(100, 1000), n2m=15, n3q=True, hm_reps=5, n4m=4,
                  n4G=(3, 4, 5), n4t=(1, 2, 4), n4tr=12, n4modes=(0, 1), n4margins=(1.0, 2.0, 3.0), ncand=3,
                  v6n=16, v6m=4, v6tr=10, kf_m=4, kf_tr=12, v1dev=30, v3cases=3, v3reps=12, v4f=(0.5, 1.0, 2.0),
                  v5f=40, v5lr=15, v7df=(0, 3), v7q=True, a1q=150, a1fleet=(100, 1000), a2m=4, a2s=50, a3m=4,
                  a3tr=30, emb=3),
    "full": dict(v8n=24, val_quick=False, fleets=200, n1m=10, n1rounds=(100, 1000, 10000), n2m=40, n3q=False, hm_reps=20,
                 n4m=10, n4G=(3, 4, 5), n4t=(1, 2, 3, 4, 6), n4tr=40, n4modes=(0, 1), n4margins=(1.0, 2.0, 3.0),
                 ncand=4, v6n=96, v6m=6, v6tr=20, kf_m=8, kf_tr=30, v1dev=60, v3cases=12, v3reps=24,
                 v4f=(0.5, 0.75, 1.0, 1.5, 2.0), v5f=200, v5lr=60, v7df=(0, 10, 5, 3), v7q=False, a1q=500,
                 a1fleet=(100, 1000), a2m=10, a2s=200, a3m=10, a3tr=60, emb=8),
}


# ------------------------------------------------------------------ io helpers
def _conv(o):
    if isinstance(o, (np.floating, np.integer, np.bool_)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, bytes):
        return o.hex()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(type(o))


def save_stage(name, profile, data, secs, params=None):
    fp = os.path.join(OUT, f"stage_{name}.json")
    with open(fp + ".tmp", "w") as f:
        json.dump(dict(stage=name, profile=profile, seconds=secs, schema=RX.SCHEMA, code_hash=RX.stage_hash(ROOT, name),
                       params=params, versions=RX.versions(), python=sys.version.split()[0], data=data),
                  f, indent=1, default=_conv)
    os.replace(fp + ".tmp", fp)


def load_stage(name):
    p = os.path.join(OUT, f"stage_{name}.json")
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def _esc(c):
    c = str(c)
    for a, b in (("\\", r"\textbackslash{}"), ("%", r"\%"), ("_", r"\_"), ("&", r"\&"), ("#", r"\#"),
                 ("^", r"\textasciicircum{}")):
        c = c.replace(a, b)
    tok = {"+/-": "\x01", ">=": "\x02", "<=": "\x03", "->": "\x04"}
    for a, b in tok.items():
        c = c.replace(a, b)
    c = c.replace("<", "$<$").replace(">", "$>$")
    for a, b in zip(tok.values(), (r"$\pm$", r"$\geq$", r"$\leq$", r"$\to$")):
        c = c.replace(a, b)
    return c


def tex_table(caption, label, header, rows, star=False, widths=None):
    """caption is raw LaTeX; header and rows are plain text and are escaped.
    widths: fractions of the line width for wrapped text columns (no scaling)."""
    env = "table*" if star else "table"
    width = r"\textwidth" if star else r"\columnwidth"
    head = [r"\begin{" + env + r"}[t]\centering\caption{" + caption + r"}\label{" + label + "}"]
    if widths:
        cols = "".join(r">{\raggedright\arraybackslash}p{%.3f%s}" % (f, width) for f in widths)
        head += [r"\footnotesize\setlength{\tabcolsep}{3pt}\begin{tabular}{" + cols + r"}\toprule"]
        tail = [r"\bottomrule\end{tabular}\end{" + env + "}", ""]
    else:
        cols = "l" + "c" * (len(header) - 1)
        head += [r"\resizebox{" + width + r"}{!}{\begin{tabular}{" + cols + r"}\toprule"]
        tail = [r"\bottomrule\end{tabular}}\end{" + env + "}", ""]
    s = head + [" & ".join(_esc(h) for h in header) + r"\\\midrule"]
    s += [" & ".join(_esc(c) for c in r) + r"\\" for r in rows]
    return "\n".join(s + tail)


class Numbers:
    """Every number the paper's prose quotes, as \\NumXxx macros (letters only)."""

    def __init__(self):
        self.d = {}
        self.src = "report"
        self.srcmap = {}

    def __call__(self, name, value, fmt="{:.1f}"):
        assert name.isalpha(), name
        self.d[name] = fmt.format(value) if not isinstance(value, str) else value
        self.srcmap[name] = self.src
        return self.d[name]

    def write(self, path_tex, path_json):
        with open(path_tex, "w") as f:
            f.write("% generated by twin/run_all.py -- do not edit; every prose number in the paper\n")
            for k, v in sorted(self.d.items()):
                f.write("\\newcommand{\\Num%s}{%s}\n" % (k, v.replace("%", r"\%")))
        with open(path_json, "w") as f:
            json.dump(self.d, f, indent=1, sort_keys=True)


def _cfg(c):
    return dict(mode=int(c["mode"]), margin=float(c["margin"]), G=int(c["G"]), t=int(c["t"]))


# ------------------------------------------------------------------ stages
def st_calibration(P, args):
    calp = os.path.join(OUT, "calibration.json")
    shipped = os.path.join(ROOT, "results", "calibration.json")
    if not args.recalibrate and not os.path.exists(calp) and os.path.exists(shipped) and shipped != calp:
        import shutil
        shutil.copy(shipped, calp)
    if args.recalibrate or not os.path.exists(calp):
        p, clog = C.calibrate()
        C.save(p, clog, calp)
    p, clog = C.load(calp)
    return dict(path="calibration.json", consistency=clog["consistency"], noise_fits=clog["noise_fits"],
                reliability_twin=clog["reliability_twin"])


def st_validation(p, P):
    v = V.run(p, quick=P["val_quick"])
    return dict(montecarlo=v, table=V.table(v), predictive=V.predictive(p, n_fleets=P["fleets"]))


def st_n1(p, P):
    return dict(rc=E.n1_rc_sweep_accuracy(p, rounds_list=P["n1rounds"], m=P["n1m"]),
                delay=E.n1_delay_sensitivity(p, m=P["n1m"] * 4), hl=E.n1_hl_independence(p, m=P["n1m"] * 4),
                ablation=E.n1_ablation(p, m=P["n1m"]))


def st_n2(p, P):
    return dict(noise_floor=E.n2_supply(p, kappas=((1, 1),), vdds=(3.3,), m=P["n2m"])[0],
                supply=E.n2_supply(p, m=P["n2m"]), temperature=E.n2_temperature(p, m=P["n2m"]),
                aging=E.aging(p, m=P["n2m"]))


def st_n3(p, P):
    return dict(audit=E.n3_audit(p, quick=P["n3q"]), hmin_vs_m=E.n3_hmin_vs_m(p, reps=P["hm_reps"]))


def st_n4(p, P):
    """Design space at the calibrated point, operating envelope only, corner enrolment."""
    ds = E.n4_keygen(p, m=P["n4m"], G_list=P["n4G"], t_list=P["n4t"], trials=P["n4tr"], modes=P["n4modes"],
                     margins=P["n4margins"])
    return dict(design_space=ds, candidates=VP.candidate_configs(ds, k=P["ncand"]))


def st_robust(p, P, n4):
    cands = [_cfg(c) for c in n4["candidates"]]
    if not cands:
        raise RuntimeError("no zero-failure configuration at the calibrated point")
    return VP.v6_global_sensitivity(p, cands, n=P["v6n"], m=P["v6m"], trials=P["v6tr"], quick=P["n3q"])


def st_enrol(p, P, rb):
    """Ablation: single-factor vs corner enrolment for the chosen and the
    highest-entropy candidate configurations (aging off)."""
    ch = _cfg(rb["robust_choice"]["config"])
    first = _cfg(rb["configs"][0]["config"])
    cfgs = [ch] + ([first] if first != ch else [])
    return VP.v8_enrolment_ablation(p, cfgs, n=P["v8n"], m=P["v6m"], trials=P["v6tr"])


def st_keyfinal(p, P, cfg):
    unc = E.n4_uncertainty(p, cfg, m=P["kf_m"], trials=P["kf_tr"])
    scal = E.n4_scaling(p, configs=[dict(n_pins=30, platform="fpga", tick_ns=10.0, **cfg),
                                    dict(n_pins=24, platform="mcu", tick_ns=8.0, **{**cfg, "G": max(3, cfg["G"] - 1)})],
                        m=P["kf_m"], trials=P["kf_tr"])
    scan = []
    for mv in (0.1, 0.25, 0.5, 1.0, 1.5, 2.0, 5.0):
        q = p.replace(age_mean_v=mv * 1e-3, age_sigma_v=0.25 * mv * 1e-3)
        r = E.n4_keygen(q, m=P["kf_m"], G_list=(cfg["G"],), t_list=(cfg["t"],), trials=P["kf_tr"],
                        modes=(cfg["mode"],), margins=(cfg["margin"],), conds=E.EVAL_CONDS_AGED,
                        include_nominal=False)
        scan.append(dict(age_mean_mV=mv, worst_fail_aged=r[0]["worst_fail_aged"] if r else 1.0))
    return dict(config=cfg, uncertainty=unc, scaling=scal, aging_scan=scan)


def st_vstats(p, P, cfg):
    return dict(v1=VP.v1_holdout_averaging(p, n_dev=P["v1dev"]), v2=VP.v2_cross_board_reliability(p),
                v3=VP.v3_identifiability(p, n_cases=P["v3cases"], reps=P["v3reps"]),
                v4=VP.v4_sigma_v_profile(p, cfg, factors=P["v4f"], quick=P["n3q"]),
                v5=VP.v5_heldout_predictive(p, n_fleets=P["v5f"], n_lr=P["v5lr"]),
                v7=VP.v7_heavy_tails(p, cfg, dfs=P["v7df"], quick=P["v7q"]))


def st_apps(p, P, cfg):
    a1 = A.a1_identification(p, fleet_sizes=P["a1fleet"], queries=P["a1q"])
    a2 = A.a2_protocol(p, cfg, m=P["a2m"], sessions=P["a2s"])
    a3 = A.a3_raw_crp(p, m=P["a3m"], trials=P["a3tr"])
    return dict(a1=a1, a2=a2, a3=a3)


def st_embedded(p, P, cfg):
    sys.path.insert(0, os.path.join(ROOT, "embedded", "emu"))
    import run_m0plus as RM
    mc = p.replace(platform="mcu", n_pins=24, tick_ns=8.0)
    cases = []
    for k in range(P["emb"]):
        dv = TwinDevice(mc, 600000 + k)
        eh, el = dv.sums(256)
        try:
            e = K.enroll(eh / 4, el / 4, G=max(3, cfg["G"] - 1), t=cfg["t"], mode=cfg["mode"], rng=random.Random(k))
        except ValueError:
            continue
        for cond in ({}, dict(temp_c=65.0, vdd=3.0)) if k < 2 else ({},):
            sh, sl = dv.sums(64, **cond)
            st, key, _ = K.reconstruct(e["helper"], sh, sl)
            cases.append((e["helper"], sh, sl, (st, K.fingerprint(key) if st == 0 else None)))
    return RM.measure(cases)


# ------------------------------------------------------------------ figures
def figures(p, S):
    cal, val = S["calibration"]["data"], S["validation"]["data"]
    fits = cal["noise_fits"]
    _paired("fig_calib_table2", C.A_LIST, {f"board {f['board']}": f["curve"] for f in fits},
            {f"board {b+1}": C.TABLE2[b].tolist() for b in range(5)},
            "Periods averaged per measurement (A)", "Steadiness (%)",
            "Calibration: steadiness vs averaging (paper Table 2)", logx=True)
    pr = 0.5 * (np.array(C.REL["PUF5"]) + np.array(C.REL["PUF3"]))
    _paired("fig_calib_reliability", [int(k * 100) for k in C.KEEP],
            {"mean of PUF#3/#5": cal["reliability_twin"]}, {"mean of PUF#3/#5": pr.tolist()},
            "Pairs kept (%)", "Reliability 5-65 degC (%)", "Calibration: reliability (paper Fig. 14)")
    n1 = S["n1"]["data"]
    plots.lines(OUT, "fig_n1_feature_agreement", [r["rho_hl"] for r in n1["hl"]],
                {"t_H vs t_L": [100 * r["agree_tH_tL"] for r in n1["hl"]],
                 "P vs t_H - t_L": [100 * r["agree_P_D"] for r in n1["hl"]],
                 "P vs D - beta P": [100 * r["agree_P_DbP"] for r in n1["hl"]]},
                "Correlation of V_H and V_L mismatch (rho_HL, unknown)", "Pair-order agreement (%)",
                "Second-feature independence [conditional]", hline=50, hline_label="independent")
    plots.lines(OUT, "fig_n1_delay", [r["delay_sigma_ns"] for r in n1["delay"]],
                {"mean": [100 * r["pairs_by_delay"] for r in n1["delay"]],
                 "95th percentile device": [100 * r["p95"] for r in n1["delay"]]},
                "Pin-to-pin loop/routing delay spread (ns)", "Pair orders set by delay (%)",
                "When does routing delay decide PUF bits? [conditional]")
    ag = S["n2"]["data"]["aging"]
    yrs = sorted(set(r["years"] for r in ag))
    plots.lines(OUT, "fig_aging", yrs,
                {f"{m_} mV mean, {s_} mV spread @10y": [r["flip_pct"] for r in ag if r["age_mean_mV"] == m_]
                 for m_, s_ in sorted(set((r["age_mean_mV"], r["age_sigma_mV"]) for r in ag))},
                "Years", "Pair flips vs enrollment (%)", "Aging sensitivity [conditional: magnitude assumed]")
    n3 = S["n3"]["data"]
    lc = n3["audit"]["learning_curves"]["rows"]
    plots.lines(OUT, "fig_n3_learning", [r["bits"] for r in lc],
                {"Bradley-Terry LR (e_i - e_j)": [100 * r["bt_truth"] for r in lc],
                 "LR on raw challenge word (paper)": [100 * r["raw_truth"] for r in lc]},
                "Observed comparison bits", "Prediction accuracy (%)", "Modelling attack (twin board)",
                logx=True, hline=100 * n3["audit"]["noise_ceiling"], hline_label="noise ceiling")
    dn = n3["audit"]["dnlcom_attack"]
    plots.lines(OUT, "fig_n3_dnlcom", [r["train_bits"] for r in dn],
                {"structure-aware XOR model": [100 * r["acc_structure_aware"] for r in dn],
                 "generic LR on raw bits": [100 * r["acc_raw_lr"] for r in dn]},
                "Training bits", "Accuracy (%)", "DNL-COM hardening vs attackers (negative result)", logx=True)
    hm = n3["hmin_vs_m"]
    plots.lines(OUT, "fig_n3_hmin", [r["m"] for r in hm],
                {"twin fleet": [r["hmin_twin"] for r in hm], "ideal random bits": [r["hmin_ideal"] for r in hm]},
                "Number of devices m", "H_min per bit", "Min-entropy estimate depends on m", logx=True)
    ds = S["n4"]["data"]["design_space"]
    grp = {}
    for r in ds:
        k_ = "nominal-only enrolment" if not r["robust"] else f"corner enrolment, margin {r['margin']:g}"
        grp.setdefault(k_, ([], []))
        grp[k_][0].append(r["residual_median"])
        grp[k_][1].append(max(100 * r["worst_fail_max"], 0.1))
    plots.grouped_scatter(OUT, "fig_n4_design", dict(list(grp.items())[:5]),
                          "Residual key entropy, median device (bits)", "Worst-case key failure (%)",
                          "Key generator design space at the calibrated point (5-65 degC, 3.0-3.6 V)")
    rb = S["robust"]["data"]
    names = [c["name"].replace("mode", "m").replace("/margin", "/k") for c in rb["configs"]]
    _bar("fig_v6_robust", names,
         {"envelope criterion holds (% of sampled physics)": [100 * c["c3_env"]["frac"] for c in rb["configs"]],
          "median-device entropy, median over samples (bits)": [c["residual_min_median"] for c in rb["configs"]]},
         "Candidate configuration (mode/margin/G/t)", "",
         f"Key configurations across {rb['n']} sampled unconstrained physics [conditional]")
    v4 = S["vstats"]["data"]["v4"]["rows"]
    plots.lines(OUT, "fig_v4_sigma_profile", [r["factor"] for r in v4],
                {"noise / mismatch ratio (x10)": [10 * r["noise_to_mismatch"] for r in v4],
                 "temperature flips P (%)": [r["temp_flip_P"] for r in v4],
                 "median-device key entropy (bits)": [r["bits_typical"] for r in v4]},
                "sigma_v / calibrated sigma_v (refit everything else)", "value",
                "Conclusions vs the weakly identified pin mismatch", logx=True)
    a3 = S["apps"]["data"]["a3"]
    plots.lines(OUT, "fig_a3_forgery", [r["observed_sessions"] for r in a3["attack"]],
                {"forged response accepted": [100 * r["forge_success"] for r in a3["attack"]]},
                "Authentication sessions observed by the eavesdropper", "Forgery success (%)",
                f"Raw-CRP authentication (tau = {a3['tau']} of 128 bits, FRR {100*a3['frr']:.1f}%)")
    E_ = np.array([np.mean(TwinDevice(p, 300000 + k).measure(64)[1], 0) for k in range(200)])
    Q_ = np.array([np.mean(TwinDevice(p, 300000 + k).measure(16, temp_c=float(t), vdd=float(vv))[1], 0)
                   for k, t, vv in zip(range(200), np.random.default_rng(1).uniform(5, 65, 200),
                                       np.random.default_rng(2).uniform(3.0, 3.6, 200))])
    S_ = A._spearman_matrix(Q_, E_)
    _hist2("fig_a1_scores", np.diag(S_), S_[~np.eye(200, dtype=bool)], "genuine", "impostor",
           "Spearman rank correlation", "Device identification scores (200 devices, random 5-65 degC / 3.0-3.6 V)")


def _paired(name, x, twin, paper, xlabel, ylabel, title, logx=False):
    plt = plots._plt()
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    for n, lab in enumerate(twin):
        c = plots.SERIES[n % 5]
        ax.plot(x, twin[lab], "-", color=c, lw=2, label=f"{lab} twin")
        if lab in paper:
            ax.plot(x, paper[lab], plots.MARKERS[n % 5], color=c, ms=8, mfc="white", mew=2, label=f"{lab} paper")
    if logx:
        ax.set_xscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", color=plots.INK)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name + ".png"))
    plt.close(fig)
    plots.write_csv(os.path.join(OUT, name + ".csv"), ["x"] + [f"{k}_twin" for k in twin] + [f"{k}_paper" for k in paper],
                    [[xv] + [twin[k][i] for k in twin] + [paper[k][i] for k in paper] for i, xv in enumerate(x)])


def _bar(name, cats, series, xlabel, ylabel, title):
    plt = plots._plt()
    fig, axes = plt.subplots(1, len(series), figsize=(4.0 * len(series), 3.6))
    for ax, (n, (lab, vals)) in zip(np.atleast_1d(axes), enumerate(series.items())):
        ax.bar(range(len(cats)), vals, color=plots.SERIES[n % 5], width=0.6)
        ax.set_xticks(range(len(cats)))
        ax.set_xticklabels(cats, rotation=30, ha="right", fontsize=7)
        ax.set_title(lab, loc="left", fontsize=9, color=plots.INK)
        ax.set_xlabel(xlabel, fontsize=8)
    fig.suptitle(title, x=0.01, ha="left", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name + ".png"))
    plt.close(fig)
    plots.write_csv(os.path.join(OUT, name + ".csv"), ["config"] + list(series),
                    [[c] + [series[k][i] for k in series] for i, c in enumerate(cats)])


def _hist2(name, a, b, la, lb, xlabel, title):
    plt = plots._plt()
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    bins = np.linspace(min(a.min(), b.min()), 1.0, 60)
    ax.hist(b, bins=bins, color=plots.SERIES[1], alpha=0.85, label=lb, density=True)
    ax.hist(a, bins=bins, color=plots.SERIES[0], alpha=0.85, label=la, density=True)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Density")
    ax.set_title(title, loc="left", color=plots.INK)
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name + ".png"))
    plt.close(fig)


# ------------------------------------------------------------------ report
def report(p, S, profile):
    N = Numbers()
    tex = []
    L = []
    w = L.append
    cal, val = S["calibration"]["data"], S["validation"]["data"]
    cs = cal["consistency"]
    n1, n2, n3 = S["n1"]["data"], S["n2"]["data"], S["n3"]["data"]
    n4, rb, kf = S["n4"]["data"], S["robust"]["data"], S["keyfinal"]["data"]
    vs, ap, emb = S["vstats"]["data"], S["apps"]["data"], S["embedded"]["data"] if S.get("embedded") else None
    cfg = kf["config"]

    # ---------- numbers
    N("Profile", profile, "{}")
    N.src = "calibration"
    N("Width", p.v_width * 1e3)
    N("SigmaV", p.sigma_v * 1e3, "{:.2f}")
    sw = [f["sigma_w_ns"] for f in cal["noise_fits"]]
    N("SigmaWMin", min(sw))
    N("SigmaWMax", max(sw))
    rm = [f["rmse"] for f in cal["noise_fits"]]
    N("TabRMSEMin", min(rm), "{:.2f}")
    N("TabRMSEMax", max(rm), "{:.2f}")
    N("SigTable", cs["sigma_from_table2_ns"])
    N("SigFigs", cs["sigma_from_figs9_12_ns"], "{:.2f}")
    N("SigRatio", cs["ratio"], "{:.0f}")
    N("AccAOne", cs["acc_A1_at_that"])
    N("AccAThousand", cs["acc_A1000_at_that"])
    N("SteadAtFig", cs["steadiness_A1_at_that"])
    N.src = "validation"
    rows = val["table"]
    get = lambda key: [r for r in rows if r[0].startswith(key)][0][2]
    N("LRRaw", get("LR attack"), "{}")
    N("UnifRange", get("Uniformity, 5 boards"), "{}")
    N("UnifStrict", get("Uniformity with strict"), "{}")
    N("RsqMin", get("Eq. 14 fit"), "{}")
    pred = val["predictive"]
    fitted_keys = [k for k in pred if k.startswith("S") or k.startswith("RL")]
    N("PredFitInside", str(sum(pred[k]["inside"] for k in fitted_keys)), "{}")
    N("PredFitTotal", str(len(fitted_keys)), "{}")
    N.src = "vstats"
    v5 = vs["v5"]
    N("HeldInside", str(v5["_summary"]["inside"]), "{}")
    N("HeldTotal", str(v5["_summary"]["total"]), "{}")
    N("HeldLevel", 100 * v5["_summary"]["level"], "{:.0f}")
    N("HeldUniqPct", v5["uniqueness"]["percentile"], "{:.0f}")
    N("HeldHminPct", v5["hmin"]["percentile"], "{:.0f}")
    N("HeldLRPct", v5["lr_raw_word"]["percentile"], "{:.0f}")
    N("HeldUminPct", v5["uniformity_min"]["percentile"], "{:.0f}")
    N("HeldUmaxPct", v5["uniformity_max"]["percentile"], "{:.0f}")
    v1 = {r["model"]: r for r in vs["v1"]}
    N("VOneDriftExt", v1["white+drift"]["extrap_rmse"], "{:.2f}")
    N("VOneWhiteExt", v1["white only"]["extrap_rmse"], "{:.2f}")
    N("VOneDriftOnlyExt", v1["drift only"]["extrap_rmse"], "{:.2f}")
    N("VOneDriftLoo", v1["white+drift"]["loo_rmse"], "{:.2f}")
    N("VOneWhiteLoo", v1["white only"]["loo_rmse"], "{:.2f}")
    v2 = vs["v2"]
    N("VTwoOutMin", min(r["out_of_sample_rmse"] for r in v2), "{:.2f}")
    N("VTwoOutMax", max(r["out_of_sample_rmse"] for r in v2), "{:.2f}")
    N("VTwoBoard", v2[0]["board_to_board_rmse"], "{:.2f}")
    v3 = vs["v3"]
    N("VThreeWPop", 100 * v3["sigma_w_median_abs_rel_err"], "{:.0f}")
    N("VThreeWOwn", 100 * v3["sigma_w_median_abs_rel_err_own"], "{:.0f}")
    N("VThreeDPop", 100 * v3["sigma_d_median_abs_rel_err"], "{:.0f}")
    N("VThreeDOwn", 100 * v3["sigma_d_median_abs_rel_err_own"], "{:.0f}")
    N("VThreeKBias", v3["finite_k_bias_at_k1000_max_points"], "{:.2f}")
    N("VThreeScale", max(s["max_abs_diff_vs_1x"] for s in v3["scale_invariance"]), "{:.2f}")
    v4 = vs["v4"]
    N("SigVCILo", v4["ci95_factor"][0], "{:.2f}")
    N("SigVCIHi", v4["ci95_factor"][1], "{:.1f}")
    ratios = [r["noise_to_mismatch"] for r in v4["rows"]]
    N("RatioMin", min(ratios), "{:.2f}")
    N("RatioMax", max(ratios), "{:.2f}")
    rs = [r["bits_typical"] for r in v4["rows"]]
    N("VFourResMin", min(rs))
    N("VFourResMax", max(rs))
    tf = [r["temp_flip_P"] for r in v4["rows"]]
    N("VFourTempMin", min(tf))
    N("VFourTempMax", max(tf))
    v7 = vs["v7"]
    N("HeavyWorst", 100 * max(r["robust_worst_fail"] for r in v7), "{:.0f}")
    N("HeavyRes", min(r["bits_typical"] for r in v7))
    N.src = "n1"
    # N1
    N("ThrRMSEMin", min(min(r["rmse_vih_mV"], r["rmse_vil_mV"]) for r in n1["rc"]), "{:.2f}")
    N("ThrRMSEMax", max(max(r["rmse_vih_mV"], r["rmse_vil_mV"]) for r in n1["rc"]), "{:.2f}")
    d10 = [r for r in n1["delay"] if abs(r["delay_sigma_ns"] - 10) < 1e-9]
    if d10:
        N("DelayTen", 100 * d10[0]["pairs_by_delay"])
    ag_hl = [100 * r["agree_tH_tL"] for r in n1["hl"]]
    N("AgreeTHTLMin", min(ag_hl), "{:.0f}")
    N("AgreeTHTLMax", max(ag_hl), "{:.0f}")
    dbp = [100 * r["agree_P_DbP"] for r in n1["hl"]]
    N("AgreeDbPMin", min(dbp))
    N("AgreeDbPMax", max(dbp))
    N("AblOn", n1["ablation"]["median_on_ns"] / 1000)
    N("AblOff", n1["ablation"]["median_off_ns"], "{:.0f}")
    N.src = "n2"
    # N2
    fl = n2["noise_floor"]
    N("FloorP", fl["P"], "{:.2f}")
    supP = [r["P"] for r in n2["supply"]]
    N("SupPMin", min(supP))
    N("SupPMax", max(supP))
    N("SupTL", n2["supply"][0]["tL"], "{:.2f}")
    tP = [r["P"] for r in n2["temperature"]]
    N("TempPMin", min(tP))
    N("TempPMax", max(tP))
    tD = [r["D-bP"] for r in n2["temperature"]]
    N("TempDMin", min(tD))
    N("TempDMax", max(tD))
    agx = {r["age_mean_mV"]: r["flip_pct"] for r in n2["aging"] if r["years"] == 10}
    N("AgeFive", agx.get(5, float("nan")))
    N("AgeTen", agx.get(10, float("nan")))
    N("AgeTwenty", agx.get(20, float("nan")))
    N.src = "n3"
    # N3
    au = n3["audit"]
    N("EntBound", au["entropy_bound_bits"])
    N("NoiseCeil", 100 * au["noise_ceiling"])
    N("MergeQ", str(au["merge_sort_1"]["queries"]), "{}")
    N("Unseen", 100 * au["paper_protocol"]["lr_ranking_unseen_pairs"])
    N("Transit", 100 * au["transitivity"]["fraction_implied"])
    lc = au["learning_curves"]["rows"]
    hit = [r["bits"] for r in lc if r["bt_truth"] >= au["noise_ceiling"] - 0.005]
    N("BitsCeil", str(hit[0]) if hit else "n/a", "{}")
    dr = au["dnlcom_reliability"]
    N("DnlPlain", 100 * dr["plain"])
    N("DnlFeed", 100 * dr["dnlcom"])
    N("DnlAtk", 100 * au["dnlcom_attack"][-1]["acc_structure_aware"])
    hm = {r["m"]: r for r in n3["hmin_vs_m"]}
    N("HminIdealFive", hm[5]["hmin_ideal"], "{:.3f}")
    N("HminIdealHundred", hm[max(hm)]["hmin_ideal"], "{:.3f}")
    N("HminMaxM", str(max(hm)), "{}")
    N.src = "n4"
    # N4 + robust
    nom = [r for r in n4["design_space"] if not r["robust"]]
    N("NomFailMin", 100 * min(r["worst_fail_max"] for r in nom), "{:.0f}")
    N.src = "robust"
    N("NCandidates", str(len(rb["configs"])), "{}")
    N("RobustN", str(rb["n"]), "{}")
    ph = rb["physics_holds"]
    pk = list(ph)
    N("CSupplyHold", 100 * ph[pk[0]]["frac"], "{:.0f}")
    N("CTempOverSupply", 100 * ph[pk[1]]["frac"], "{:.0f}")
    N("CNomHold", 100 * ph[pk[2]]["frac"], "{:.0f}")
    N("CAttackHold", 100 * ph[pk[3]]["frac"], "{:.0f}")
    ch = rb["robust_choice"]
    N("ChosenCfg", ch["name"].replace("mode", "mode~").replace("/", ", "), "{}")
    N("ChosenEnvHold", 100 * ch["c3_env"]["frac"], "{:.0f}")
    N("ChosenEnvLo", 100 * ch["c3_env"]["lo"], "{:.0f}")
    N("ChosenResMed", ch["residual_min_median"])
    N("ChosenResTen", ch["residual_min_p10"])
    N("ChosenResNinety", ch["residual_min_p90"])
    N.src = "keyfinal"
    ok_age = [r["age_mean_mV"] for r in kf["aging_scan"] if r["worst_fail_aged"] <= 0.05]
    # largest scanned magnitude such that it and every smaller one pass
    bound = 0.0
    for r in kf["aging_scan"]:
        if r["worst_fail_aged"] <= 0.05:
            bound = r["age_mean_mV"]
        else:
            break
    N("ChosenAgeBound", bound, "{:g}")
    first_fail = [r["age_mean_mV"] for r in kf["aging_scan"] if r["worst_fail_aged"] > 0.05]
    N("ChosenAgeFail", first_fail[0] if first_fail else float("nan"), "{:g}")
    N.src = "robust"
    pretty = dict(kappa_h="supply ratiometricity of $V_H$", kappa_l="supply ratiometricity of $V_L$",
                  rho_hl="$\\rho_{HL}$", a_hl_corr="the temperature split", delay_sigma_ns="delay spread",
                  age_mean_mV="aging", a_sigma_x="temperature-coefficient spread", sigma_w_x="white-noise scale",
                  sigma_d_x="drift scale")
    top = sorted(ch["prcc_residual"].items(), key=lambda kv: -abs(kv[1]))[:3]
    N("EntropyDrivers", ", ".join(f"{pretty[k]} (PRCC {v:+.2f})" for k, v in top), "{}")
    N("ChosenInstMed", str(ch["instances_128_median"]), "{}")
    N.src = "enrol"
    en = S["enrol"]["data"]
    er = {(r["name"], r["stress"]): r for r in en["rows"]}
    N("EnrolN", str(en["n"]), "{}")
    N("EnrolChosenSingle", 100 * er[(ch["name"], "single-factor")]["c3"]["frac"], "{:.0f}")
    N("EnrolChosenCorner", 100 * er[(ch["name"], "corners")]["c3"]["frac"], "{:.0f}")
    others = [r for r in en["rows"] if r["name"] != ch["name"]]
    if others:
        on = others[0]["name"]
        N("EnrolOtherCfg", on.replace("mode", "mode~").replace("/", ", "), "{}")
        N("EnrolOtherSingle", 100 * er[(on, "single-factor")]["c3"]["frac"], "{:.0f}")
        N("EnrolOtherCorner", 100 * er[(on, "corners")]["c3"]["frac"], "{:.0f}")
    N.src = "robust"
    first = rb["configs"][0]
    N("FirstCfg", first["name"].replace("mode", "mode~").replace("/", ", "), "{}")
    N("FirstEnvHold", 100 * first["c3_env"]["frac"], "{:.0f}")
    N("FirstResMed", first["residual_min_median"])
    N("ChosenInstTen", str(ch["instances_128_p10"]) if ch["instances_128_p10"] else "unbounded", "{}")
    N.src = "keyfinal"
    cal_unc = [u for u in kf["uncertainty"] if u["scenario"] == "calibrated"][0]
    N("CalibFail", 100 * cal_unc["worst_fail_max"])
    N("CalibRes", cal_unc["bits_typical"])
    N("CalibWeak", cal_unc["bits_weak"])
    a5 = [u for u in kf["uncertainty"] if u["scenario"].startswith("aging 5")][0]
    N("AgeFiveFail", 100 * a5["worst_fail_aged"] if a5["worst_fail_aged"] is not None else float("nan"), "{:.0f}")
    sc = {s["n_pins"]: s for s in kf["scaling"] if "residual_min" in s}
    if 30 in sc:
        N("ScaleThirtyRes", sc[30]["bits_typical"])
        N("ScaleThirtyInst", str(sc[30]["instances_for_target"]), "{}")
    if 24 in sc:
        N("ScaleTwentyFourRes", sc[24]["bits_typical"])
        N("ScaleTwentyFourInst", str(sc[24]["instances_for_target"]), "{}")
    N.src = "apps"
    # apps
    a1 = {r["fleet"]: r for r in ap["a1"]}
    big = a1[max(a1)]
    N("AOneFleet", str(max(a1)), "{}")
    N("AOneRankOne", 100 * big["rank1"], "{:.1f}")
    N("AOneEER", 100 * big["eer"], "{:.2f}")
    N("AOneDprime", big["decidability"])
    N("AOneGenMin", big["genuine_min"], "{:.2f}")
    N("AOneImpMax", big["impostor_max"], "{:.2f}")
    N("ATwoSucc", 100 * ap["a2"]["success_rate"], "{:.2f}")
    N("ATwoSessions", str(ap["a2"]["sessions"]), "{}")
    N("ATwoHelper", str(ap["a2"]["sizes"]["helper_B"]) if ap["a2"]["sizes"] else "n/a", "{}")
    att = {r["observed_sessions"]: r["forge_success"] for r in ap["a3"]["attack"]}
    N("AThreeTau", str(ap["a3"]["tau"]), "{}")
    N("AThreeOne", 100 * att.get(1, float("nan")), "{:.0f}")
    N("AThreeTwo", 100 * att.get(2, float("nan")), "{:.0f}")
    N.src = "embedded"
    # embedded
    if emb:
        ok = [r for r in emb["runs"] if r["status"] == 0]
        N("EmbFlash", f"{emb['size']['text'] / 1000:.1f}", "{}")
        N("EmbRAM", str(emb["size"]["bss"]), "{}")
        N("EmbStack", f"{max(emb['size']['stack'].values()) / 1000:.1f}", "{}")
        if ok:
            N("EmbInstr", f"{np.median([r['instructions'] for r in ok]) / 1000:.0f}", "{}")
            N("EmbCycles", f"{np.median([r['cycles'] for r in ok]) / 1000:.0f}", "{}")
            N("EmbMs", float(np.median([r["time_ms"] for r in ok])), "{:.2f}")
        N("EmbMismatch", str(emb["mismatches"]), "{}")
        N("EmbRuns", str(len(emb["runs"])), "{}")

    # ---------- tables
    tex.append(tex_table("Twin vs.\\ published values~\\cite{grossi2025}. \\emph{fitted}: used for calibration "
                         "(agreement by construction); \\emph{check}: out-of-sample.", "tab:validation",
                         ["Metric", "Paper", "Twin", "Kind"], rows))
    tex.append(tex_table("Held-out predictive check (V5): quantities never used in calibration, over random "
                         "5-board twin fleets.", "tab:heldout",
                         ["Metric", "Paper", "Twin median", f"{100*v5['_summary']['level']:.0f}% band", "Percentile"],
                         [[k, f"{x['paper']:.2f}", f"{x['median']:.3f}", f"{x['lo']:.3f}--{x['hi']:.3f}",
                           f"{x['percentile']:.0f}"] for k, x in v5.items() if not k.startswith("_")]))
    tex.append(tex_table("Statistical validation beyond the fit (V1--V3). RMSE in steadiness or reliability "
                         "points.", "tab:vstats", ["Test", "Result", "What it shows"],
                         [["V1 noise fit on A<=50, predict A>=100 (white+drift / white / drift)",
                           f"{v1['white+drift']['extrap_rmse']:.2f} / {v1['white only']['extrap_rmse']:.2f} / "
                           f"{v1['drift only']['extrap_rmse']:.2f}", "drift-only rejected; drift not predictable from short A"],
                          ["V1 leave-one-A-out (white+drift / white)",
                           f"{v1['white+drift']['loo_rmse']:.2f} / {v1['white only']['loo_rmse']:.2f}",
                           "drift term needed for the plateau"],
                          ["V2 fit reliability on one board, predict other",
                           f"{min(r['out_of_sample_rmse'] for r in v2):.2f}-{max(r['out_of_sample_rmse'] for r in v2):.2f}",
                           f"vs board-to-board {v2[0]['board_to_board_rmse']:.2f}"],
                          ["V3 sigma_w recovery, population / own gaps (median |err|)",
                           f"{100*v3['sigma_w_median_abs_rel_err']:.0f}% / {100*v3['sigma_w_median_abs_rel_err_own']:.0f}%",
                           "per-board noise identifiable only up to its pin spread"],
                          ["V3 sigma_d recovery, population / own gaps",
                           f"{100*v3['sigma_d_median_abs_rel_err']:.0f}% / {100*v3['sigma_d_median_abs_rel_err_own']:.0f}%",
                           "slow drift weakly identified"],
                          ["V3 scale sigma_v, sigma_w, sigma_d by 0.5-2x",
                           f"max change {max(s['max_abs_diff_vs_1x'] for s in v3['scale_invariance']):.2f}",
                           "only ratios are identifiable"],
                          ["V3 finite-k bias at the paper's k = 1000",
                           f"{v3['finite_k_bias_at_k1000_max_points']:.2f}", "k -> infinity model adequate"]],
                         widths=(0.42, 0.2, 0.33)))
    tex.append(tex_table(
        f"Robust key-generator design (V6): {rb['n']} Latin-hypercube samples of the unconstrained physics; "
        f"envelope = 5--65\\,$^\\circ$C $\\times$ 3.0--3.6\\,V; worst-device failure $\\leq$5\\,\\%. "
        "Aged: fraction of samples whose keys still meet the criterion after 10 years, by sampled aging band.",
        "tab:robust", ["Configuration", "Envelope OK (95% CI)", "Median-device bits over samples: p10 / median / p90",
                       "Aged OK: <1 / 1-5 / >5 mV", "Instances for 128 bits (median / p10)"],
        [[c["name"], f"{100*c['c3_env']['frac']:.0f}% ({100*c['c3_env']['lo']:.0f}-{100*c['c3_env']['hi']:.0f})",
          f"{c['residual_min_p10']:.1f} / {c['residual_min_median']:.1f} / {c['residual_min_p90']:.1f}",
          _aged_bands(rb, c["name"]), f"{c['instances_128_median']} / {c['instances_128_p10'] or 'unbounded'}"]
         for c in rb["configs"]], star=True))
    tex.append(tex_table("Chosen configuration under single alternative physics (calibrated otherwise). "
                         "Aged columns use the stated 10-year threshold shift.", "tab:keyunc",
                         ["Scenario", "envelope worst fail", "aged worst fail", "bits: median / p10 device"],
                         [[u["scenario"], f"{100*u['worst_fail_env']:.1f}%",
                           f"{100*u['worst_fail_aged']:.1f}%" if u["worst_fail_aged"] is not None else "-",
                           f"{u['bits_typical']:.1f} / {u['bits_weak']:.1f}"] for u in kf["uncertainty"]]))
    tex.append(tex_table("Worst-case pair-flip rate (\\%) over 3.0--3.6\\,V vs.\\ the unknown threshold "
                         "ratiometricity $\\kappa$ (first row: re-measurement noise floor).", "tab:supply",
                         ["kappa_H, kappa_L"] + E.FEATS,
                         [["noise floor"] + [f"{fl[f]:.2f}" for f in E.FEATS]] +
                         [[f"{r['kappa_h']:g}, {r['kappa_l']:g}"] + [f"{r[f]:.2f}" for f in E.FEATS] for r in n2["supply"]]))

    # ---------- claims (evidence classes)
    claims = [
        ("S", "Responses are the ordering of N scalars: <= log2(N!) bits; transitivity implies "
              f"{N.d['Transit']}% of the 435 bits", "model-free; holds for any comparison PUF", "-"),
        ("S", f"Bradley-Terry LR reaches the noise ceiling from ~{N.d['BitsCeil']} bits; raw-word LR stays near "
              f"{N.d['LRRaw']}%", f"held in {N.d['CAttackHold']}% of sampled physics", "measure 1 board: >95% after <1000 bits"),
        ("S", f"H_min(m=5) = {N.d['HminIdealFive']} for ideal bits = the paper's 0.56", "estimator property", "-"),
        ("C", f"Table 2 implies sigma = {N.d['SigTable']} ns; Figs. 9-12 imply {N.d['SigFigs']} ns (x{N.d['SigRatio']})",
              "from the paper's own Eq. 11-12", "ask the authors; hardware: measure both on one board"),
        ("C", f"{N.d['HeldInside']}/{N.d['HeldTotal']} held-out published values inside the twin's "
              f"{N.d['HeldLevel']}% band", "out-of-sample, 5 boards of one study", "-"),
        ("P", f"Supply adds <= 1 point of P flips over noise floor", f"held in {N.d['CSupplyHold']}% of sampled physics",
              "3.0/3.3/3.6 V sweep on hardware"),
        ("P", f"Nominal-only enrolment fails at the envelope extremes", f"held in {N.d['CNomHold']}% of sampled physics",
              "enrol at 25 C, read at 5/65 C"),
        ("P", f"Corner enrolment, {N.d['ChosenCfg']}: envelope failure <= 5%",
              f"held in {N.d['ChosenEnvHold']}% (95% CI lower {N.d['ChosenEnvLo']}%) of sampled physics",
              "corner enrol + 5/65 C x 3.0/3.6 V reads"),
        ("P", f"Key entropy of the median device per 30-pin instance: {N.d['ChosenResTen']}-{N.d['ChosenResNinety']} bits "
              f"(p10-p90 over sampled physics; {N.d['CalibRes']} at the calibrated point)", "depends on unmeasured physics",
              "measure rho_HL, delay spread, temperature-coefficient spread"),
        ("P", f"Aging of {N.d['ChosenAgeFail']} mV or more (10 y) breaks keys: helper refresh needed",
              "aging magnitude assumed", "accelerated aging of GPIO thresholds"),
    ]
    with open(os.path.join(OUT, "claims.md"), "w") as f:
        f.write("# Claims and their evidence class\n\nS = structural (independent of the twin's physics); "
                "C = calibrated / reproduced from the paper's own data; P = conditional prediction "
                "(depends on unconstrained physics; reported over a sweep). All numbers simulated.\n\n"
                "| Class | Claim | Robustness | What would falsify it on hardware |\n|---|---|---|---|\n")
        for c in claims:
            f.write("| " + " | ".join(x.replace("|", "\\|") for x in c) + " |\n")
    tex.append(tex_table("Every claim with its evidence class. S: structural, independent of the twin's physics; "
                         "C: derived from the paper's own data; P: conditional prediction over the unconstrained "
                         "physics. All values simulated.", "tab:claims",
                         ["Class", "Claim", "Robustness", "Falsified on hardware by"], claims, star=True,
                         widths=(0.05, 0.44, 0.22, 0.24)))

    with open(os.path.join(OUT, "tables.tex"), "w") as f:
        f.write("% generated by twin/run_all.py -- do not edit\n\n" + "\n".join(tex))
    from .run_extra import split_tables
    split_tables(OUT, tex)
    N.write(os.path.join(OUT, "numbers.tex"), os.path.join(OUT, "numbers.json"))
    N.src = "report"

    # ---------- REPORT.md
    w("# Digital-twin study of the GPIO Schmitt-trigger PUF: results")
    w("")
    w(f"All numbers are **simulated** with a digital twin calibrated to Grossi et al., IEEE Access 13 (2025). "
      f"Profile: **{profile}**. This is a paper-calibrated twin, not a hardware-validated one.")
    w("")
    w("Evidence classes used below: **[S]** structural (independent of the twin's physics), **[C]** from the "
      "paper's own data, **[P]** conditional prediction (depends on physics no published measurement constrains; "
      "always reported over a sweep). See `claims.md`.")
    w("")
    w("## 1. Calibration and validation")
    w(f"* width {N.d['Width']} mV, pin mismatch sigma_v {N.d['SigmaV']} mV, white jitter "
      f"{N.d['SigmaWMin']}-{N.d['SigmaWMax']} ns per board, Table 2 RMSE {N.d['TabRMSEMin']}-{N.d['TabRMSEMax']} points")
    w("")
    w("| Metric | Paper | Twin | Kind |")
    w("|---|---|---|---|")
    for r in rows:
        w("| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |")
    w("")
    w(f"**Held-out predictive check (V5)** -- only quantities never used in fitting: {N.d['HeldInside']}/"
      f"{N.d['HeldTotal']} inside the {N.d['HeldLevel']}% band.")
    for k, x in v5.items():
        if not k.startswith("_"):
            w(f"* {k}: paper {x['paper']}, twin {x['median']:.3f} [{x['lo']:.3f}, {x['hi']:.3f}], percentile "
              f"{x['percentile']:.0f}{'' if x['inside'] else '  <- outside'}")
    w(f"* (Fitted quantities are also inside their bands for {N.d['PredFitInside']}/{N.d['PredFitTotal']}, "
      "but that is in-sample and is not evidence.)")
    w("")
    w("**Statistical validation (V1-V4, V7)**")
    w(f"* V1 held-out averaging: fit noise on A<=50, predict A>=100. RMSE white+drift {N.d['VOneDriftExt']}, "
      f"white-only {N.d['VOneWhiteExt']}, drift-only {N.d['VOneDriftOnlyExt']} points. Leave-one-A-out: "
      f"white+drift {N.d['VOneDriftLoo']} vs white-only {N.d['VOneWhiteLoo']}. Drift-only is rejected; the drift "
      "term is needed for the long-average plateau but cannot be predicted from short averages alone.")
    w(f"* V2 cross-board: fit reliability on PUF#3, predict PUF#5 and vice versa: RMSE {N.d['VTwoOutMin']}-"
      f"{N.d['VTwoOutMax']} points, vs {N.d['VTwoBoard']} between the two real boards.")
    w(f"* V3 identifiability: synthetic Table-2 rows through the paper's own estimator. sigma_w recovered within "
      f"{N.d['VThreeWPop']}% (median) using population pin gaps, {N.d['VThreeWOwn']}% with the board's own gaps; "
      f"sigma_d within {N.d['VThreeDPop']}% / {N.d['VThreeDOwn']}% (weakly identified). Scaling sigma_v, sigma_w, "
      f"sigma_d together changes Table 2 by at most {N.d['VThreeScale']} points: only ratios are identifiable. "
      f"Finite-k bias at the paper's k = 1000: {N.d['VThreeKBias']} points.")
    w(f"* V4 sigma_v rests on 3 pin means (95% CI x{N.d['SigVCILo']}-x{N.d['SigVCIHi']}). Re-calibrating "
      f"everything for sigma_v x0.5-x2 keeps noise/mismatch at {N.d['RatioMin']}-{N.d['RatioMax']}, temperature "
      f"flips at {N.d['VFourTempMin']}-{N.d['VFourTempMax']}%, median-device key bits at {N.d['VFourResMin']}-"
      f"{N.d['VFourResMax']}.")
    w(f"* V7 heavy-tailed noise (Student-t, same variance): worst-device key failure up to {N.d['HeavyWorst']}%, "
      f"entropy down to {N.d['HeavyRes']} bits.")
    w("")
    w("### [C] Internal inconsistency of the published noise figures")
    w(f"Table 2 requires a single-measurement noise of {N.d['SigTable']} ns (giving {N.d['AccAOne']}% / "
      f"{N.d['AccAThousand']}% acceptable CRPs at 1e-7 for A = 1 / 1000); Figs. 9-12 require {N.d['SigFigs']} ns "
      f"(x{N.d['SigRatio']}, below the 10 ns counter LSB), which would give steadiness {N.d['SteadAtFig']}% at A = 1.")
    w(f"### [C] Tie bias: strict `>` gives uniformity {N.d['UnifStrict']}%; random tie-break {N.d['UnifRange']}%.")
    w("")
    w("## 2. [P] Characterisation and robustness (unconstrained physics swept)")
    w(f"* threshold recovery from t_H/t_L + RC sweep: {N.d['ThrRMSEMin']}-{N.d['ThrRMSEMax']} mV RMS (twin only)")
    w(f"* t_H vs t_L order agreement {N.d['AgreeTHTLMin']}-{N.d['AgreeTHTLMax']}%; P vs D-bP "
      f"{N.d['AgreeDbPMin']}-{N.d['AgreeDbPMax']}%")
    w(f"* supply 3.0-3.6 V: P flips {N.d['SupPMin']}-{N.d['SupPMax']}% vs floor {N.d['FloorP']}%; t_L "
      f"{N.d['SupTL']}% for every kappa. Over the sampled physics, supply adds <= 1 point in {N.d['CSupplyHold']}% "
      f"of samples; temperature disturbs more than supply in {N.d['CTempOverSupply']}%.")
    w(f"* temperature 5-65 degC: P flips {N.d['TempPMin']}-{N.d['TempPMax']}%, D-bP {N.d['TempDMin']}-{N.d['TempDMax']}%")
    w(f"* aging 5/10/20 mV at 10 y (assumed): {N.d['AgeFive']}/{N.d['AgeTen']}/{N.d['AgeTwenty']}% pair flips")
    w("")
    w("## 3. [S] Security audit")
    w(f"* entropy <= {N.d['EntBound']} bits; noise ceiling {N.d['NoiseCeil']}%; BT reaches it from ~{N.d['BitsCeil']} "
      f"bits; merge sort {N.d['MergeQ']} adaptive queries; unseen pairs {N.d['Unseen']}%; transitivity "
      f"{N.d['Transit']}%; raw-word LR {N.d['LRRaw']}% (paper 64.15).")
    w(f"* H_min of ideal bits: {N.d['HminIdealFive']} at m = 5, {N.d['HminIdealHundred']} at m = {N.d['HminMaxM']}.")
    w(f"* DNL-COM (negative result): BER {N.d['DnlPlain']}% -> {N.d['DnlFeed']}%, structure-aware attack "
      f"{N.d['DnlAtk']}%.")
    w("")
    w("## 4. Key generation")
    w(f"* [P] nominal-only enrolment: worst-device failure >= {N.d['NomFailMin']}% in every configuration at the "
      f"calibrated point, and >= 50% in {N.d['CNomHold']}% of sampled physics.")
    w(f"* [P] corner enrolment, robust choice {N.d['ChosenCfg']} (V6, {N.d['RobustN']} samples): envelope criterion "
      f"holds in {N.d['ChosenEnvHold']}% (95% CI lower bound {N.d['ChosenEnvLo']}%); median-device entropy "
      f"p10/median/p90 {N.d['ChosenResTen']}/{N.d['ChosenResMed']}/{N.d['ChosenResNinety']} bits "
      f"({N.d['CalibRes']} at the calibrated point) -> {N.d['ChosenInstMed']} (median) to {N.d['ChosenInstTen']} "
      f"(p10) 30-pin instances for 128 bits. Aging scan at the calibrated point: keys tolerate a 10-year mean "
      f"threshold shift of {N.d['ChosenAgeBound']} mV and fail from {N.d['ChosenAgeFail']} mV: helper refresh needed.")
    for c in rb["configs"]:
        w(f"  * {c['name']}: envelope OK {100*c['c3_env']['frac']:.0f}% "
          f"[{100*c['c3_env']['lo']:.0f}, {100*c['c3_env']['hi']:.0f}], bits p10/med/p90 "
          f"{c['residual_min_p10']:.1f}/{c['residual_min_median']:.1f}/{c['residual_min_p90']:.1f}, aged OK by band "
          f"(<1/1-5/>5 mV) {_aged_bands(rb, c['name'])}")
    for u in kf["uncertainty"]:
        aged = "-" if u["worst_fail_aged"] is None else f"{100 * u['worst_fail_aged']:.1f}%"
        w(f"* {u['scenario']}: envelope {100*u['worst_fail_env']:.1f}%, aged {aged}, bits median/p10 device "
          f"{u['bits_typical']:.1f}/{u['bits_weak']:.1f}")
    w(f"* [P] enrolment ablation ({en['n']} samples, aging off): " + "; ".join(
        f"{r['name']} {r['stress']}: {100*r['c3']['frac']:.0f}% OK, median bits {r['residual_min_median']:.1f}"
        for r in en["rows"]))
    w("")
    w("## 5. Applications")
    w(f"* A1 identification, {N.d['AOneFleet']} devices: rank-1 {N.d['AOneRankOne']}%, EER {N.d['AOneEER']}%, "
      f"d' {N.d['AOneDprime']}")
    w(f"* A2 key-based mutual authentication + AES-GCM: {N.d['ATwoSucc']}% of {N.d['ATwoSessions']} sessions")
    w(f"* A3 raw-CRP authentication: forgery {N.d['AThreeOne']}% after 1 session, {N.d['AThreeTwo']}% after 2")
    w("")
    w("## 6. Embedded cost (emulated Cortex-M0+, not measured)")
    if emb:
        w(f"* {N.d['EmbFlash']} kB flash, {N.d['EmbRAM']} B static RAM, {N.d['EmbStack']} kB max stack; "
          f"success path {N.d.get('EmbInstr', '-')}k instructions, {N.d.get('EmbCycles', '-')}k cycles = "
          f"{N.d.get('EmbMs', '-')} ms at 125 MHz; {N.d['EmbMismatch']} mismatches vs Python over "
          f"{N.d['EmbRuns']} runs")
    else:
        w("* skipped (arm-none-eabi-gcc or unicorn not available)")
    w("")
    w("## Limitations")
    w("Simulation only, calibrated to five boards of one study. Per-board noise is identifiable only relative to "
      "pin mismatch (V3). Supply ratiometricity, V_H/V_L correlation, the temperature split, loop-delay spread and "
      "aging are not constrained by any published measurement: every [P] result is a sweep. The helper data "
      "(grouping, code offset) is exposed to helper-data manipulation attacks (Delvaux & Verbauwhede, DATE 2014). "
      "Embedded cost is an emulation with an approximate cycle model.")
    with open(os.path.join(OUT, "REPORT.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    return N


def _aged_bands(rb, name):
    age = np.array(rb["X"])[:, rb["names"].index("age_mean_mV")]
    ok = np.array([o["robust_worst_fail_aged"] is not None and o["robust_worst_fail_aged"] <= 0.05
                   for o in rb["keys"][name]])
    out = []
    for lo, hi in ((0, 1), (1, 5), (5, 1e9)):
        sel = (age >= lo) & (age < hi)
        out.append(f"{100 * ok[sel].mean():.0f}% (n={sel.sum()})" if sel.any() else "-")
    return " / ".join(out)


def manifest(profile, timings):
    def sha(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            h.update(f.read())
        return h.hexdigest()
    vers = {}
    for m in ("numpy", "scipy", "matplotlib", "cryptography", "unicorn", "capstone"):
        try:
            vers[m] = __import__(m).__version__
        except Exception:
            vers[m] = None
    files = {f: sha(os.path.join(OUT, f)) for f in sorted(os.listdir(OUT))
             if os.path.isfile(os.path.join(OUT, f)) and f != "MANIFEST.json"}
    with open(os.path.join(OUT, "MANIFEST.json"), "w") as f:
        json.dump(dict(profile=profile, python=sys.version.split()[0], platform=platform.platform(),
                       versions=vers, stage_seconds=timings, files=files), f, indent=1)


# ------------------------------------------------------------------ driver
def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--quick", action="store_true")
    g.add_argument("--smoke", action="store_true")
    ap.add_argument("--recalibrate", action="store_true")
    ap.add_argument("--resume", action="store_true", help="skip stages already done with this profile")
    ap.add_argument("--only", default="", help="comma-separated stage names")
    ap.add_argument("--allow-mixed", action="store_true", help="report even if stages come from different code")
    a = ap.parse_args(argv)
    profile = "smoke" if a.smoke else "quick" if a.quick else "full"
    P = PROF[profile]
    PX = RX.PROF_EXTRA[profile]
    os.makedirs(OUT, exist_ok=True)
    only = [s for s in a.only.split(",") if s]
    for s in only:
        if s not in STAGES:
            ap.error(f"unknown stage {s}; choose from {STAGES}")
    t0 = time.time()
    S, timings = {}, {}
    p = None
    for name in STAGES:
        prev = load_stage(name)
        run = (not only or name in only) and not (a.resume and prev and prev["profile"] == profile
                                                  and prev.get("code_hash") == RX.stage_hash(ROOT, name))
        if name == "calibration":
            run = run or prev is None
        if not run:
            if prev is None and name != "report":
                if only:
                    print(f"[{name}] no stored result: run it first (python -m twin.run_all --only {name})")
                    continue
            if prev is not None:
                S[name] = prev
                if prev["profile"] != profile:
                    print(f"[{name}] note: stored result is from profile '{prev['profile']}'")
            if name == "calibration":
                p, _ = C.load(os.path.join(OUT, "calibration.json"))
            if name != "report":
                continue
        if name == "report" and only and "report" not in only:
            continue
        print(f"\n=== {name}  [{time.time()-t0:.0f}s] ===", flush=True)
        t1 = time.time()
        try:
            if name == "calibration":
                data = st_calibration(P, a)
                p, _ = C.load(os.path.join(OUT, "calibration.json"))
            elif name == "validation":
                data = st_validation(p, P)
            elif name == "n1":
                data = st_n1(p, P)
            elif name == "n2":
                data = st_n2(p, P)
            elif name == "n3":
                data = st_n3(p, P)
            elif name == "n4":
                data = st_n4(p, P)
            elif name == "robust":
                data = st_robust(p, P, S["n4"]["data"])
            elif name == "enrol":
                data = st_enrol(p, P, S["robust"]["data"])
            elif name in RX.NEW_STAGES:
                cfg = _cfg(S["robust"]["data"]["robust_choice"]["config"])
                data = RX.run_stage(name, p, P, PX, cfg, S)
            elif name in ("keyfinal", "vstats", "apps", "embedded"):
                cfg = _cfg(S["robust"]["data"]["robust_choice"]["config"])
                data = {"keyfinal": st_keyfinal, "vstats": st_vstats, "apps": st_apps,
                        "embedded": st_embedded}[name](p, P, cfg)
            elif name == "report":
                missing = [s for s in STAGES[:-1] if s not in S and s != "embedded"]
                if missing:
                    print(f"[report] skipped: missing stages {missing}")
                    continue
                hashes = RX.check_mixed(S, a.allow_mixed)
                figures(p, S)
                N = report(p, S, profile)
                extra = RX.report_extra(S, N, OUT, tex_table)
                with open(os.path.join(OUT, "REPORT.md"), "a") as f:
                    f.write("\n".join(extra) + "\n")
                N.write(os.path.join(OUT, "numbers.tex"), os.path.join(OUT, "numbers.json"))
                RX.write_lineage(N, S, OUT, hashes, profile)
                timings["report"] = time.time() - t1
                manifest(profile, {**{k: v.get("seconds") for k, v in S.items()}, **timings})
                print(f"\nDone in {time.time()-t0:.0f}s -> {OUT}/REPORT.md")
                continue
        except Exception as ex:
            if name == "embedded":
                print("embedded step skipped:", ex)
                continue
            raise
        secs = time.time() - t1
        timings[name] = secs
        save_stage(name, profile, data, secs, params={**P, **PX})
        S[name] = load_stage(name)


if __name__ == "__main__":
    main()
