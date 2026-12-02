"""N1 -- threshold-resolved characterisation.

The base paper measures only the period P_i = t_H,i + t_L,i and assumes the
entropy comes from the Schmitt thresholds. With t_H and t_L measured
separately (FPGA cmd 0x0E / Pico) we can:

1. Invert Eq. (2),(4) per pin -> V_iH, V_iL   (needs tau = R(C+C_p)).
2. RC SWEEP: measure at several external C. Per pin and phase,
       t(C) = R*g_i*(C + C_p) + d_i
   g_i = ln-ratio of Eq. (2)/(4) (pure threshold term), d_i = loop delay
   (input buffer + mux/routing + output driver, or CPU/PIO latency).
   Slope s_i = R*g_i  -> g_i, independent of C_p and d_i.
   Intercept b_i = C_p*s_i + d_i, common C_p -> regress b on s across pins.
   This separates threshold entropy from delay entropy -- the base paper
   never checks which one its bits come from.
3. Correlation of upper vs lower threshold mismatch, and of the t_H vs t_L
   orderings -- decides how much a second ordering adds (dual-ordering key).
4. Spatial structure: share of threshold variance explained by the physical
   pin group (header / GPIO bank), with a permutation test.
5. Ablation (Pico only): Schmitt hysteresis OFF vs ON.
"""
import math

import numpy as np

from . import groups_for


# ---------------------------------------------------------------- 1. inversion
def invert_thresholds(g_h, g_l, vdd):
    """From the pure log terms a = t_L/tau = ln(VIH/VIL), b = t_H/tau =
    ln((V-VIL)/(V-VIH)):  VIL = V(1-e^-b)/(e^a - e^-b),  VIH = VIL e^a."""
    a, b = np.asarray(g_l, float), np.asarray(g_h, float)
    vil = vdd * (1 - np.exp(-b)) / (np.exp(a) - np.exp(-b))
    return vil * np.exp(a), vil


def thresholds_single(acq, r_ohm, c_farad, cp_farad=0.0, vdd=None, delay_ns=0.0):
    """Single-C estimate (assumes C_p and loop delay)."""
    vdd = vdd or acq.get("vdd") or 3.3
    tau = r_ohm * (c_farad + cp_farad) * 1e9
    gh = (acq.mean("tH") - delay_ns) / tau
    gl = (acq.mean("tL") - delay_ns) / tau
    return invert_thresholds(gh, gl, vdd)


# ---------------------------------------------------------------- 2. RC sweep
def rc_sweep(acqs, r_ohm, vdd=None):
    """acqs: same board/conditions, different meta c_farad (>= 2 values,
    3 recommended). Returns per-pin g, d, C_p and the variance decomposition."""
    C = np.array([a.get("c_farad") for a in acqs], float)
    if np.any(np.isnan(C)) or len(set(C)) < 2:
        raise ValueError("need >= 2 acquisitions with different c_farad in metadata")
    vdd = vdd or acqs[0].get("vdd") or 3.3
    res = {}
    for ph in ("tH", "tL"):
        Y = np.array([a.mean(ph) for a in acqs])                 # [nC, N]
        X = np.column_stack([C, np.ones_like(C)])
        coef, *_ = np.linalg.lstsq(X, Y, rcond=None)              # [2, N]
        s, b = coef[0], coef[1]                                   # ns/F, ns
        fit = X @ coef
        ss_res = np.sum((Y - fit) ** 2, axis=0)
        ss_tot = np.sum((Y - Y.mean(0)) ** 2, axis=0)
        r2 = 1 - ss_res / np.where(ss_tot > 0, ss_tot, np.nan)
        # common C_p: b_i = Cp*s_i + d_i
        Xb = np.column_stack([s, np.ones_like(s)])
        (cp, d0), *_ = np.linalg.lstsq(Xb, b, rcond=None)
        d = b - cp * s
        res[ph] = dict(slope=s, intercept=b, g=s / (r_ohm * 1e9), cp=float(cp),
                       delay_ns=d, r2=r2)
    cp = 0.5 * (res["tH"]["cp"] + res["tL"]["cp"])
    vih, vil = invert_thresholds(res["tH"]["g"], res["tL"]["g"], vdd)

    # variance decomposition of the period at the largest-C? no: at each C
    decomp = []
    for c in sorted(set(C)):
        thr = (res["tH"]["slope"] + res["tL"]["slope"]) * (c + cp)
        dly = res["tH"]["delay_ns"] + res["tL"]["delay_ns"]
        tot = thr + dly
        # pairs whose order is set by delay rather than thresholds
        i, j = np.triu_indices(len(tot), 1)
        flips = np.mean(np.sign(tot[i] - tot[j]) != np.sign(thr[i] - thr[j]))
        decomp.append(dict(c_farad=c, var_threshold=float(np.var(thr)),
                           var_delay=float(np.var(dly)),
                           threshold_share=float(np.var(thr) / (np.var(thr) + np.var(dly))),
                           pairs_ordered_by_delay=float(flips)))
    return dict(cp_farad=cp, vih=vih, vil=vil, phases=res, decomposition=decomp,
                c_values=sorted(set(C.tolist())))


# ---------------------------------------------------------------- 3. H/L relation
def kendall_tau(x, y):
    x, y = np.asarray(x), np.asarray(y)
    i, j = np.triu_indices(len(x), 1)
    s = np.sign(x[i] - x[j]) * np.sign(y[i] - y[j])
    return float(np.sum(s) / len(s))


def hl_relation(vih, vil, th, tl):
    dh, dl = vih - np.mean(vih), vil - np.mean(vil)
    pear = float(np.corrcoef(dh, dl)[0, 1])
    rank = lambda v: np.argsort(np.argsort(v))
    spear = float(np.corrcoef(rank(vih), rank(vil))[0, 1])
    tau_feat = kendall_tau(th, tl)
    i, j = np.triu_indices(len(th), 1)
    agree = float(np.mean(np.sign(th[i] - th[j]) == np.sign(tl[i] - tl[j])))
    N = len(th)
    return dict(pearson_vih_vil=pear, spearman_vih_vil=spear,
                kendall_tau_tH_tL=tau_feat,
                pair_agreement_tH_tL=agree,
                single_ordering_bound_bits=math.lgamma(N + 1) / math.log(2),
                note="pair agreement 0.5 -> orderings independent (dual ordering "
                     "doubles the bound); 1.0 -> identical (no gain)")


# ---------------------------------------------------------------- 4. spatial
def spatial(values, groups, n_perm=2000, seed=0):
    """eta^2 = between-group variance share, permutation p-value."""
    v = np.asarray(values, float)
    g = np.asarray(groups)

    def eta2(lbl):
        tot = np.sum((v - v.mean()) ** 2)
        btw = sum(np.sum(lbl == k) * (v[lbl == k].mean() - v.mean()) ** 2 for k in set(lbl))
        return btw / tot if tot > 0 else 0.0

    e = eta2(g)
    rng = np.random.default_rng(seed)
    perm = [eta2(rng.permutation(g)) for _ in range(n_perm)]
    p = (1 + sum(x >= e for x in perm)) / (n_perm + 1)
    means = {k: float(v[g == k].mean()) for k in sorted(set(g.tolist()))}
    return dict(eta2=float(e), p_value=float(p), group_means=means)


# ---------------------------------------------------------------- 5. ablation
def ablation(acq_on, acq_off, tick_ns):
    p_on, p_off = acq_on.mean("P"), acq_off.mean("P")
    sd_off = np.nanstd(acq_off.periods, axis=0)
    return dict(median_period_on_ns=float(np.nanmedian(p_on)),
                median_period_off_ns=float(np.nanmedian(p_off)),
                ratio=float(np.nanmedian(p_off) / np.nanmedian(p_on)),
                pins_chattering_off=int(np.sum(p_off < 20 * tick_ns)),
                cv_off=float(np.nanmedian(sd_off / p_off)),
                interpretation="If the period collapses to tens of ns with hysteresis "
                               "OFF, the PUF's long RC period (and its entropy) needs the "
                               "Schmitt hysteresis -- direct evidence for the claimed source.")


def run(acqs, r_ohm, platform=None, vdd=None):
    """Convenience: full N1 report from an RC-sweep set (or a single file)."""
    platform = platform or acqs[0].get("platform", "fpga")
    N = acqs[0].n
    out = {}
    if len(set(a.get("c_farad") for a in acqs)) >= 2:
        rc = rc_sweep(acqs, r_ohm, vdd)
        vih, vil = rc["vih"], rc["vil"]
        out["rc_sweep"] = rc
    else:
        a = acqs[0]
        vih, vil = thresholds_single(a, r_ohm, a.get("c_farad") or 1e-9,
                                     cp_farad=0.0, vdd=vdd)
        out["note"] = ("single C: thresholds assume C_p = 0 and no loop delay; "
                       "do the RC sweep for the decomposed result")
    ref = min(acqs, key=lambda a: a.get("c_farad") or 0)
    out["vih"], out["vil"] = vih, vil
    out["hysteresis_mv"] = (vih - vil) * 1000
    out["hl"] = hl_relation(vih, vil, ref.mean("tH"), ref.mean("tL"))
    grp = groups_for(platform, N)
    out["spatial_vih"] = spatial(vih, grp)
    out["spatial_vil"] = spatial(vil, grp)
    return out
