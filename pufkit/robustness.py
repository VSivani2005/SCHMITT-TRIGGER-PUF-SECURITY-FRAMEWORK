"""N2 -- supply-voltage and temperature robustness, ratiometric features.

The base paper explicitly did not test supply variation. Eq. (5) predicts:
if the thresholds scale with the supply, V_iH = a_i*VDD and V_iL = b_i*VDD,
then P_i = RC*ln[a_i(1-b_i) / (b_i(1-a_i))] does NOT depend on VDD.
Whether real GPIO input buffers are ratiometric is an open, measurable
question. This module, given acquisitions at several (VDD, T) points:

* per feature (P, t_H, t_L, t_H/t_L, D-beta*P): relative sensitivity per pin
  to VDD (%/V) and to T (%/K), and the PAIR-FLIP rate vs nominal -- what
  actually breaks PUF bits is not drift but a change of ORDER;
* the ratiometricity kappa per pin and phase (1 = thresholds proportional to
  VDD, 0 = fixed), from thresholds inverted at each supply;
* the same flip rates after discarding the 20 % closest pairs at nominal
  (the paper's reliability trick), for comparison with Fig. 14.
"""
import numpy as np

from .characterize import invert_thresholds


def _features(a):
    th, tl = a.mean("tH"), a.mean("tL")
    P, D = th + tl, th - tl
    beta = np.polyfit(P, D, 1)[0]
    return {"P": P, "tH": th, "tL": tl, "tH/tL": th / tl, "D-bP": D - beta * P}


def _flip_rate(x0, x1, keep=1.0):
    i, j = np.triu_indices(len(x0), 1)
    gap = np.abs(x0[i] - x0[j])
    if keep < 1.0:
        sel = np.argsort(-gap)[:int(round(keep * len(gap)))]
        i, j = i[sel], j[sel]
    return float(np.mean(np.sign(x0[i] - x0[j]) != np.sign(x1[i] - x1[j])))


def _sens(acqs, key, feats, nominal_other):
    """Linear slope of each feature vs `key` over files at the nominal value
    of the other variable, as %/unit and in units of the pin-to-pin spread."""
    sel = [k for k, a in enumerate(acqs) if abs((a.get(nominal_other[0]) or 0) - nominal_other[1]) < nominal_other[2]]
    xs = np.array([acqs[k].get(key) for k in sel], float)
    if len(set(xs)) < 2:
        return None
    out = {}
    for f in feats[sel[0]]:
        Y = np.array([feats[k][f] for k in sel])           # [n_files, N]
        slope = np.polyfit(xs, Y, 1)[0]
        mean = np.mean(Y, axis=0)
        spread = np.std(mean)                              # pin-to-pin spread
        rel = 100 * slope / mean                           # %/unit (P, tH, tL only)
        sp = slope / spread                                # spread-units per unit
        out[f] = dict(pct_median=float(np.median(rel)) if f != "D-bP" else None,
                      pct_abs_median=float(np.median(np.abs(rel))) if f != "D-bP" else None,
                      spread_abs_median=float(np.median(np.abs(sp))),
                      note="spread units: drift relative to pin-to-pin spread -- "
                           "what decides whether pair orders flip")
    return out


def ratiometricity(acqs, tau_ns, nominal_T=25.0):
    """kappa per pin from thresholds inverted at each VDD (needs tau, e.g.
    from the RC sweep: tau = R(C+C_p), and loop delays subtracted if known)."""
    sel = [a for a in acqs if abs((a.get("temp_c") or nominal_T) - nominal_T) < 3]
    V = np.array([a.get("vdd") for a in sel], float)
    if len(set(V)) < 2:
        return None
    VIH, VIL = [], []
    for a, v in zip(sel, V):
        h, l = invert_thresholds(a.mean("tH") / tau_ns, a.mean("tL") / tau_ns, v)
        VIH.append(h)
        VIL.append(l)
    VIH, VIL = np.array(VIH), np.array(VIL)
    vn = V[np.argmin(np.abs(V - 3.3))]
    out = {}
    for name, M in (("VIH", VIH), ("VIL", VIL)):
        s, o = np.polyfit(V, M, 1)
        kappa = s * vn / (s * vn + o)                    # share proportional to VDD
        out[name] = dict(kappa_median=float(np.median(kappa)),
                         kappa_iqr=float(np.subtract(*np.percentile(kappa, [75, 25]))),
                         slope_v_per_v=float(np.median(s)), offset_v=float(np.median(o)))
    return out


def run(acqs, nominal_vdd=3.3, nominal_T=25.0, tau_ns=None):
    feats = [_features(a) for a in acqs]
    nom = min(range(len(acqs)), key=lambda k: abs((acqs[k].get("vdd") or nominal_vdd) - nominal_vdd)
              + abs((acqs[k].get("temp_c") or nominal_T) - nominal_T))
    rows = []
    for k, a in enumerate(acqs):
        r = dict(file=a.path, vdd=a.get("vdd"), temp_c=a.get("temp_c"),
                 die_temp_c=a.get("die_temp_c"))
        for f in feats[k]:
            r[f"flip_{f}"] = _flip_rate(feats[nom][f], feats[k][f])
            r[f"flip80_{f}"] = _flip_rate(feats[nom][f], feats[k][f], keep=0.8)
        rows.append(r)
    out = dict(nominal=acqs[nom].path, conditions=rows,
               sens_vdd=_sens(acqs, "vdd", feats, ("temp_c", nominal_T, 3)),
               sens_temp=_sens(acqs, "temp_c", feats, ("vdd", nominal_vdd, 0.02)))
    if tau_ns:
        out["ratiometric"] = ratiometricity(acqs, tau_ns, nominal_T)
    return out
