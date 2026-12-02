"""Uncertainty-aware experiments on the calibrated twin.

Rule followed throughout: what the paper constrains is CALIBRATED; what it
does not (supply ratiometricity kappa, rho_HL, how the temperature law splits
over t_H/t_L, loop-delay spread, aging) is SWEPT, and every conclusion is
reported as a function of those unknowns -- never as a single "result".
"""
import math
import random

import numpy as np

from pufkit import metrics as M, characterize as CH, robustness as RB, audit as AU, keygen as K
from .physics import TwinDevice

FEATS = ["P", "tH", "tL", "tH/tL", "D-bP"]


def _devs(p, m, seed0):
    return [TwinDevice(p, seed0 + k) for k in range(m)]


def _feat(th, tl):
    P, D = th + tl, th - tl
    beta = np.polyfit(P, D, 1)[0]
    return {"P": P, "tH": th, "tL": tl, "tH/tL": th / tl, "D-bP": D - beta * P}


def _flip(x0, x1):
    i, j = np.triu_indices(len(x0), 1)
    return float(np.mean(np.sign(x0[i] - x0[j]) != np.sign(x1[i] - x1[j])))


# ============================================================ N1 characterisation
def n1_rc_sweep_accuracy(p, rounds_list=(100, 1000, 10000), m=10, caps=(1e-9, 4.7e-9, 10e-9)):
    """How well does the RC-sweep method recover V_H, V_L, C_p and delays from
    noisy measurements, as a function of the measurement budget?"""
    rows = []
    for R in rounds_list:
        e_vh, e_vl, e_cp, e_d, share, bydelay = [], [], [], [], [], []
        for d in _devs(p, m, 7000):
            acqs = [d.acquire(R, c_farad=c) for c in caps]
            rc = CH.rc_sweep(acqs, p.r_ohm, p.vdd_nom)
            vih, vil = d.thresholds()
            e_vh.append(np.sqrt(np.mean((rc["vih"] - vih) ** 2)) * 1e3)
            e_vl.append(np.sqrt(np.mean((rc["vil"] - vil) ** 2)) * 1e3)
            e_cp.append(abs(rc["cp_farad"] - d.cp) / d.cp * 100)
            e_d.append(np.sqrt(np.mean((rc["phases"]["tH"]["delay_ns"] - d.d_h) ** 2)))
            share.append(rc["decomposition"][0]["threshold_share"])
            bydelay.append(rc["decomposition"][0]["pairs_ordered_by_delay"])
        rows.append(dict(rounds=R, rmse_vih_mV=float(np.median(e_vh)), rmse_vil_mV=float(np.median(e_vl)),
                         cp_err_pct=float(np.median(e_cp)), delay_rmse_ns=float(np.median(e_d)),
                         threshold_share=float(np.median(share)),
                         pairs_by_delay=float(np.median(bydelay))))
    return rows


def n1_delay_sensitivity(p, delay_sigmas=(0.5, 1.5, 5, 10, 20, 40), m=40):
    """Fraction of pair orders decided by loop/routing delay rather than
    thresholds, vs the pin-to-pin delay spread (the paper argues automatic
    place-and-route is harmless; this quantifies when it is not)."""
    out = []
    for ds in delay_sigmas:
        q = p.replace(delay_sigma_ns=ds)
        fr = []
        for d in _devs(q, m, 7500):
            th, tl = d.phases_ns()
            thr = (th - d.d_h) + (tl - d.d_l)
            fr.append(_flip(thr, th + tl))
        out.append(dict(delay_sigma_ns=ds, pairs_by_delay=float(np.mean(fr)),
                        p95=float(np.percentile(fr, 95))))
    return out


def n1_hl_independence(p, rhos=(-0.5, 0.0, 0.3, 0.6, 0.9), m=40):
    """Pair agreement of candidate feature orderings vs the unknown rho_HL."""
    out = []
    for r in rhos:
        q = p.replace(rho_hl=r)
        a_thtl, a_pd, a_pb = [], [], []
        for d in _devs(q, m, 7800):
            th, tl = d.phases_ns()
            f = _feat(th, tl)
            a_thtl.append(1 - _flip(f["tH"], f["tL"]))
            a_pd.append(1 - _flip(f["P"], th - tl))
            a_pb.append(1 - _flip(f["P"], f["D-bP"]))
        out.append(dict(rho_hl=r, agree_tH_tL=float(np.mean(a_thtl)), agree_P_D=float(np.mean(a_pd)),
                        agree_P_DbP=float(np.mean(a_pb))))
    return out


def n1_ablation(p, m=10):
    out = []
    for d in _devs(p.replace(platform="mcu", n_pins=24, tick_ns=8.0, delay_ns=30.0), m, 7900):
        on = d.acquire(200)
        d.schmitt = False
        off = d.acquire(200)
        out.append(CH.ablation(on, off, 8.0))
    return dict(median_on_ns=float(np.median([o["median_period_on_ns"] for o in out])),
                median_off_ns=float(np.median([o["median_period_off_ns"] for o in out])))


# ============================================================ N2 robustness
def n2_supply(p, kappas=((1, 1), (0.7, 0.7), (0.5, 0.5), (0, 0), (1, 0.5), (0.5, 1)),
              vdds=(3.0, 3.15, 3.45, 3.6), m=30, A=1000):
    """Worst-case pair-flip rate (vs 3.3 V) per feature, for each assumption
    on the (unknown) ratiometricity of the two thresholds."""
    rows = []
    for kh, kl in kappas:
        q = p.replace(kappa_h=kh, kappa_l=kl)
        acc = {f: [] for f in FEATS}
        for d in _devs(q, m, 8100):
            nz = math.sqrt(d.sigma_w ** 2 / A + d.sigma_d ** 2)
            rng = np.random.default_rng(1)
            th0, tl0 = (x + nz / math.sqrt(2) * rng.standard_normal(q.n_pins) for x in d.phases_ns())
            f0 = _feat(th0, tl0)
            worst = {f: 0.0 for f in FEATS}
            for v in vdds:
                th, tl = (x + nz / math.sqrt(2) * rng.standard_normal(q.n_pins) for x in d.phases_ns(vdd=v))
                f1 = _feat(th, tl)
                for f in FEATS:
                    worst[f] = max(worst[f], _flip(f0[f], f1[f]))
            for f in FEATS:
                acc[f].append(worst[f])
        rows.append(dict(kappa_h=kh, kappa_l=kl, **{f: 100 * float(np.mean(acc[f])) for f in FEATS}))
    return rows


def n2_temperature(p, splits=(0.0, 0.5, 0.8, 0.95), temps=(5, 15, 35, 45, 55, 65), m=30, A=1000):
    rows = []
    for c in splits:
        q = p.replace(a_hl_corr=c)
        acc = {f: [] for f in FEATS}
        for d in _devs(q, m, 8300):
            nz = math.sqrt(d.sigma_w ** 2 / A + d.sigma_d ** 2)
            rng = np.random.default_rng(2)
            f0 = _feat(*(x + nz / math.sqrt(2) * rng.standard_normal(q.n_pins) for x in d.phases_ns()))
            fl = {f: [] for f in FEATS}
            for T in temps:
                f1 = _feat(*(x + nz / math.sqrt(2) * rng.standard_normal(q.n_pins) for x in d.phases_ns(temp_c=T)))
                for f in FEATS:
                    fl[f].append(_flip(f0[f], f1[f]))
            for f in FEATS:
                acc[f].append(np.mean(fl[f]))
        rows.append(dict(temp_split_corr=c, **{f: 100 * float(np.mean(acc[f])) for f in FEATS}))
    return rows


def aging(p, amps_mV=((5, 1), (10, 2), (20, 5)), years=(0, 1, 2, 5, 10), m=30):
    """Pair-flip rate of the period after y years, NBTI-like t^0.2 law, for
    several (unknown) aging magnitudes (mean shift, pin spread) at 10 years."""
    rows = []
    for mean_mv, sd_mv in amps_mV:
        q = p.replace(age_mean_v=mean_mv * 1e-3, age_sigma_v=sd_mv * 1e-3)
        for y in years:
            fl = []
            for d in _devs(q, m, 8500):
                P0 = sum(d.phases_ns())
                fl.append(_flip(P0, sum(d.phases_ns(age_years=y))))
            rows.append(dict(age_mean_mV=mean_mv, age_sigma_mV=sd_mv, years=y, flip_pct=100 * float(np.mean(fl))))
    return rows


# ============================================================ N3 audit
def n3_audit(p, quick=False):
    d = TwinDevice(p, 9000)
    d.sigma_w, d.sigma_d = p.noise_library[len(p.noise_library) // 2]
    acq = d.acquire(2000 if not quick else 600, board="audit")
    others = [TwinDevice(p, 9001 + k).acquire(200) for k in range(4)]
    r = AU.run(acq, others, quick=quick)
    # learning curves for every calibrated noise profile (noise ceiling differs)
    per_board = []
    for b, (sw, sd) in enumerate(p.noise_library):
        e = TwinDevice(p, 9100 + b)
        e.sigma_w, e.sigma_d = sw, sd
        lc = AU.learning_curves(e.acquire(1500).periods, sizes=(20, 50, 108, 200, 435, 1000), reps=5 if quick else 10)
        per_board.append(dict(board=b + 1, ceiling=lc["noise_ceiling"],
                              **{f"bt_{x['bits']}": x["bt_truth"] for x in lc["rows"]},
                              **{f"raw_{x['bits']}": x["raw_truth"] for x in lc["rows"]}))
    r["per_board_learning"] = per_board
    return r


def n3_hmin_vs_m(p, ms=(2, 3, 5, 10, 20, 50, 100), reps=20):
    """Measured H_min on twin fleets vs the ideal-bit expectation."""
    ch = M.gen_challenges(200, 128, p.n_pins, seed=3)
    rows = []
    for m in ms:
        vals = []
        for r in range(reps):
            mus = np.array([sum(TwinDevice(p, 200000 + 1000 * r + k).phases_ns()) for k in range(m)])
            vals.append(M.min_entropy_per_challenge(mus, ch).mean())
        rows.append(dict(m=m, hmin_twin=float(np.mean(vals)), hmin_ideal=AU.hmin_ideal(m)))
    return rows


# ============================================================ N4 key generator
def _cond_sums(d, avg, conds):
    return [d.sums(avg, **c) for c in conds]


# Operating-envelope conditions (5-65 degC, 3.0-3.6 V). Aging is NOT included
# here: its magnitude is unknown (default 0), so it is evaluated explicitly
# with an assumed magnitude in validation_plus (EVAL_CONDS_AGED).
EVAL_CONDS = [dict(), dict(vdd=3.0), dict(vdd=3.6), dict(temp_c=5), dict(temp_c=65),
              dict(temp_c=65, vdd=3.0), dict(temp_c=5, vdd=3.6)]
EVAL_CONDS_AGED = EVAL_CONDS + [dict(age_years=10), dict(age_years=10, temp_c=65, vdd=3.0)]
# Enrolment measures the four temperature x supply corners of the envelope.
# (Single-factor points -- 5 degC, 65 degC, 3.0 V, 3.6 V -- were the first
# design; validation_plus showed they miss combined corners.)
STRESS_CORNERS = (dict(temp_c=5, vdd=3.0), dict(temp_c=5, vdd=3.6), dict(temp_c=65, vdd=3.0), dict(temp_c=65, vdd=3.6))
STRESS_SINGLE = (dict(temp_c=5), dict(temp_c=65), dict(vdd=3.0), dict(vdd=3.6))


def n4_keygen(p, m=10, G_list=(3, 4, 5), t_list=(1, 2, 3, 4, 6), trials=40, avg=64, modes=(0, 1),
              stress_conds=None,
              margins=(1.0, 2.0, 3.0), conds=None, include_nominal=True, seed0=9500):
    """Per device: enroll (nominal-only, or temperature/supply-aware with
    SEPARATE stress acquisitions), then reconstruct `trials` times under each
    evaluation condition from fresh measurements."""
    rows = []
    conds = conds or EVAL_CONDS
    stress_conds = stress_conds or STRESS_CORNERS
    aged = np.array(["age_years" in c for c in conds])
    for mode in modes:
        for robust, margin in ([(False, 0.0)] if include_nominal else []) + [(True, mg) for mg in margins]:
            for G in G_list:
                for t in t_list:
                    fails, resid, drops, pooled, f_env, f_age = [], [], [], [], [], []
                    for d in _devs(p, m, seed0):
                        eh, el = d.sums(256)
                        stress = _cond_sums(d, 256, stress_conds) if robust else []
                        # noise of a sum of `avg` samples: white part grows as sqrt(avg),
                        # slow drift does not average (grows as avg)
                        sd_sum = math.sqrt(avg * d.sigma_w ** 2 / 2 + (avg * d.sigma_d) ** 2 / 2)
                        noise = (np.full(p.n_pins, sd_sum),) * 2 if robust else None
                        try:
                            e = K.enroll(eh / 256 * avg, el / 256 * avg, G=G, t=t, mode=mode,
                                         rng=random.Random(1), stress=[(h / 256 * avg, l / 256 * avg) for h, l in stress],
                                         noise=noise, margin=margin if robust else 3.0)
                        except ValueError:
                            continue
                        fp = K.fingerprint(e["key"])
                        worst = 0.0
                        tot = 0
                        per_c = []
                        for c in conds:
                            bad = 0
                            for _ in range(trials):
                                sh, sl = d.sums(avg, **c)
                                st, key, _ = K.reconstruct(e["helper"], sh, sl)
                                bad += int(st != 0 or K.fingerprint(key) != fp)
                            worst = max(worst, bad / trials)
                            per_c.append(bad / trials)
                            tot += bad
                        fails.append(worst)
                        pooled.append(tot / (trials * len(conds)))
                        per_c = np.array(per_c)
                        f_env.append(float(per_c[~aged].max()))
                        f_age.append(float(per_c[aged].max()) if aged.any() else float("nan"))
                        resid.append(e["residual_bits"])
                        drops.append(e["dropped_pins"])
                    if fails:
                        rows.append(dict(mode=mode, robust=robust, margin=margin, G=G, t=t, devices=len(fails),
                                         worst_fail_mean=float(np.mean(fails)), worst_fail_max=float(np.max(fails)),
                                         pooled_fail=float(np.mean(pooled)),
                                         worst_fail_env=float(np.max(f_env)),
                                         worst_fail_aged=float(np.max(f_age)) if aged.any() else None,
                                         residual_median=float(np.median(resid)), residual_min=float(np.min(resid)),
                                         dropped_median=float(np.median(drops))))
    return rows


def key_entropy(p, cfg, n_dev=40, seed0=50000, avg=64, stress_conds=None):
    """Residual key entropy for n_dev devices (enrolment only, no trials).
    Entropy is fixed at enrolment, so it can be estimated on many devices
    cheaply; the minimum over a handful of devices is too noisy to report.
    A device whose enrolment fails contributes 0 bits."""
    stress_conds = stress_conds or STRESS_CORNERS
    out = []
    for d in _devs(p, n_dev, seed0):
        eh, el = d.sums(256)
        stress = _cond_sums(d, 256, stress_conds)
        sd_sum = math.sqrt(avg * d.sigma_w ** 2 / 2 + (avg * d.sigma_d) ** 2 / 2)
        try:
            e = K.enroll(eh / 256 * avg, el / 256 * avg, G=cfg["G"], t=cfg["t"], mode=cfg["mode"],
                         rng=random.Random(1), stress=[(h / 256 * avg, l / 256 * avg) for h, l in stress],
                         noise=(np.full(p.n_pins, sd_sum),) * 2, margin=cfg["margin"])
            out.append(float(e["residual_bits"]))
        except ValueError:
            out.append(0.0)
    a = np.array(out)
    return dict(n=len(a), median=float(np.median(a)), p10=float(np.quantile(a, 0.1)),
                p90=float(np.quantile(a, 0.9)), mean=float(a.mean()), values=a.tolist())


def n4_uncertainty(p, best, m=8, trials=30, avg=64):
    """Re-run the chosen key-generator configuration under alternative
    unknown physics: does the conclusion survive?"""
    scen = {"calibrated": {}, "kappa 0 (fixed thresholds)": dict(kappa_h=0, kappa_l=0),
            "kappa 1 (ratiometric)": dict(kappa_h=1, kappa_l=1),
            "rho_HL 0.9": dict(rho_hl=0.9), "temp split 0": dict(a_hl_corr=0.0),
            "2x temperature spread": dict(a_sigma=2 * p.a_sigma),
            "aging 2 mV / 0.5 mV (10 y)": dict(age_mean_v=0.002, age_sigma_v=0.0005),
            "aging 5 mV / 1 mV (10 y)": dict(age_mean_v=0.005, age_sigma_v=0.001),
            "aging 20 mV / 5 mV (10 y)": dict(age_mean_v=0.02, age_sigma_v=0.005)}
    rows = []
    for name, kw in scen.items():
        q = p.replace(**kw)
        r = n4_keygen(q, m=m, G_list=(best["G"],), t_list=(best["t"],), trials=trials, avg=avg,
                      modes=(best["mode"],), margins=(best["margin"],), conds=EVAL_CONDS_AGED,
                      include_nominal=False)
        r = r[0]
        ent = key_entropy(q, best, n_dev=60)
        rows.append(dict(scenario=name, bits_typical=ent["median"], bits_weak=ent["p10"],
                         **{k: r[k] for k in ("worst_fail_mean", "worst_fail_max", "worst_fail_env",
                                              "worst_fail_aged", "residual_median", "residual_min",
                                              "dropped_median")}))
    return rows


def n4_scaling(p, configs=None, m=6, trials=20, avg=64, target_bits=128):
    """How many independent PUF instances (each its own RC node, 24 or 30
    pins) does a key of `target_bits` need? Each instance is enrolled and
    corrected separately; residual entropy adds, failures combine as a union."""
    configs = configs or [dict(n_pins=30, platform="fpga", tick_ns=10.0, mode=0, margin=1.0, G=4, t=2),
                          dict(n_pins=24, platform="mcu", tick_ns=8.0, mode=0, margin=1.0, G=3, t=2)]
    rows = []
    for c in configs:
        q = p.replace(n_pins=c["n_pins"], platform=c["platform"], tick_ns=c["tick_ns"])
        r = n4_keygen(q, m=m, G_list=(c["G"],), t_list=(c["t"],), trials=trials, avg=avg,
                      modes=(c["mode"],), margins=(c["margin"],))
        r = [x for x in r if x["robust"]]
        if not r:
            rows.append(dict(**c, note="no device enrolled (too few bits after dropping)"))
            continue
        r = r[0]
        ent = key_entropy(q, c, n_dev=60)
        k = math.ceil(target_bits / max(ent["median"], 1e-9))
        rows.append(dict(**c, residual_median=r["residual_median"], residual_min=r["residual_min"],
                         bits_typical=ent["median"], bits_weak=ent["p10"],
                         instances_weak=math.ceil(target_bits / ent["p10"]) if ent["p10"] > 0 else None,
                         worst_fail_max=r["worst_fail_max"], instances_for_target=k,
                         union_fail_bound=min(1.0, k * r["worst_fail_max"]),
                         log2_N_factorial=math.lgamma(c["n_pins"] + 1) / math.log(2)))
    return rows
