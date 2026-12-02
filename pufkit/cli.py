"""pufkit command line.  python -m pufkit <command> --help

Bring-up       ping | conntest | diag | temp | schmitt
Acquisition    acquire
Base paper     analyze | reliability | multidevice           (replication)
Novelty        characterize   N1 thresholds, RC-sweep decomposition, H/L, spatial
               robustness     N2 VDD / temperature, ratiometric features
               audit          N3 attacks, entropy, transitivity, DNL-COM
               keygen-enroll | keygen-eval | keygen-design | keygen-device   N4
Dry run        demo           full SYNTHETIC campaign through every analysis
Device options: --port PORT  or  --virtual SEED [--platform fpga|mcu]
"""
import argparse
import json
import math
import os
import random
import sys
import time

import numpy as np

from . import labels_for
from . import metrics as M
from . import io as IO
from . import plots


# ======================================================================= helpers
def jdump(path, obj):
    def conv(o):
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, bytes):
            return o.hex()
        raise TypeError(type(o))
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, default=conv)


def dev_args(p, conditions=False):
    p.add_argument("--port")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--virtual", type=int, metavar="SEED", help="simulated device (SYNTHETIC)")
    p.add_argument("--platform", choices=["fpga", "mcu"], default="fpga", help="(virtual only)")
    p.add_argument("--unwired", default="", help="(virtual) comma list of unwired pins")
    if conditions:
        p.add_argument("--vdd", type=float, default=3.3, help="supply in V (log it; virtual: truth)")
        p.add_argument("--temp", type=float, default=25.0, help="ambient degC (log it; virtual: truth)")
        p.add_argument("--c", type=float, default=1e-9, help="external C in farad")
        p.add_argument("--r", type=float, default=22e3, help="external R in ohm (measure it)")


def open_dev(a):
    if a.virtual is not None:
        from .virtual import VirtualDevice
        unw = [int(x) for x in a.unwired.split(",") if x]
        return VirtualDevice(seed=a.virtual, platform=a.platform, unwired=unw,
                             vdd=getattr(a, "vdd", 3.3), temp_c=getattr(a, "temp", 25.0),
                             c_farad=getattr(a, "c", 1e-9))
    if not a.port:
        sys.exit("give --port PORT or --virtual SEED")
    from .device import PufDevice
    return PufDevice(a.port, a.baud)


def fpga_like(d):
    return getattr(d, "platform", "fpga")


# ======================================================================= bring-up
def cmd_ping(a):
    with open_dev(a) as d:
        n, fw = d.ping()
        print(f"{d.platform.upper()} answered: N_PINS={n}, firmware 0x{fw:02X}, tick {d.tick_ps} ps")


def cmd_conntest(a):
    with open_dev(a) as d:
        hi, lo = d.conntest()
        lab = labels_for(d.platform, d.n_pins)
        bad = [p for p in range(d.n_pins) if not ((hi >> p) & 1 and not (lo >> p) & 1)]
        for p in range(d.n_pins):
            h, l = (hi >> p) & 1, (lo >> p) & 1
            print(f"{p:>3} {lab[p]:<8} high={h} low={l}  {'ok' if p not in bad else 'NOT ON Vx'}")
        if not bad:
            print(f"\nAll {d.n_pins} inputs follow Vx.")
        elif len(bad) == d.n_pins:
            print("\nNO input follows Vx: R not connected to PIN_OUT, C shorted, or Vx tied "
                  "to a supply/GND pin." + (" On the Pico check that GP22 drives R." if d.platform == "mcu" else ""))
        else:
            print(f"\n{len(bad)} not on Vx: {[lab[p] for p in bad]}")


def cmd_diag(a):
    tau = a.r * (a.c + a.cp) * 1e9
    from .characterize import invert_thresholds
    with open_dev(a) as d:
        tick = d.tick_ps / 1000
        lab = labels_for(d.platform, d.n_pins)
        rows = []
        for p in range(d.n_pins):
            hs, ps = [], []
            for _ in range(a.repeats):
                h, P = d.measure_hl(p)
                if h is not None and P is not None:
                    hs.append(h * tick)
                    ps.append(P * tick)
            rows.append((p, hs, ps))
    print(f"tau = R(C+Cp) = {tau/1000:.2f} us (thresholds scale with tau; use 'characterize' "
          f"with an RC sweep for calibrated values)\n")
    print(f"{'pin':>3} {'label':<7} {'P us':>7} {'sd ns':>6} {'tH us':>6} {'tL us':>6} "
          f"{'VIH':>6} {'VIL':>6} {'hyst mV':>7} flag")
    for p, hs, ps in rows:
        if not ps:
            print(f"{p:>3} {lab[p]:<7}  TIMEOUT -- no oscillation through this pin")
            continue
        P, H = np.mean(ps), np.mean(hs)
        vih, vil = invert_thresholds(H / tau, (P - H) / tau, a.vdd)
        flag = "chatter/no hysteresis" if P < 20 * tick else ("check R/C" if P > 100_000 else "")
        print(f"{p:>3} {lab[p]:<7} {P/1000:7.3f} {np.std(ps):6.1f} {H/1000:6.3f} {(P-H)/1000:6.3f} "
              f"{vih:6.3f} {vil:6.3f} {1000*(vih-vil):7.1f} {flag}")


def cmd_temp(a):
    with open_dev(a) as d:
        print(f"die temperature {d.temp_c(a.vdd):.1f} degC ({d.platform})")


def cmd_schmitt(a):
    with open_dev(a) as d:
        d.set_schmitt(a.state == "on")
        print(f"Schmitt hysteresis {a.state} on all PUF inputs")


# ======================================================================= acquire
def acquire_to(d, rounds, meta, out, hl=True, quiet=False):
    N = d.n_pins
    P = np.full((rounds, N), -1, np.int32)
    H = np.full((rounds, N), -1, np.int32) if hl else None
    t0 = time.time()
    try:
        die0 = d.temp_c(meta.get("vdd", 3.3))
    except Exception:
        die0 = None
    for r in range(rounds):
        if hl:
            th, p = d.sweep_hl()
            H[r] = [-1 if v is None else v for v in th]
        else:
            p = d.sweep()
        P[r] = [-1 if v is None else v for v in p]
        if not quiet and (r + 1) % max(1, rounds // 10) == 0:
            print(f"  {r+1}/{rounds}  {time.time()-t0:.0f}s", file=sys.stderr)
    try:
        die1 = d.temp_c(meta.get("vdd", 3.3))
    except Exception:
        die1 = None
    meta = dict(meta, platform=d.platform, tick_ps=d.tick_ps, rounds=rounds,
                fw=getattr(d, "fw", None), n_pins=N, duration_s=round(time.time() - t0, 1),
                die_temp_c=(None if die0 is None else round((die0 + die1) / 2, 2)))
    IO.save(out, P, meta, H)
    return int((P < 0).sum())


def cmd_acquire(a):
    with open_dev(a) as d:
        hl = (d.fw & 0x7F) >= 3 and not a.period_only
        if a.schmitt and d.platform == "mcu":
            d.set_schmitt(a.schmitt == "on")
        meta = dict(board=a.board, label=a.label, vdd=a.vdd, temp_c=a.temp, c_farad=a.c,
                    r_ohm=a.r, schmitt=(a.schmitt or "on"),
                    source="virtual (SYNTHETIC)" if a.virtual is not None else a.port)
        err = acquire_to(d, a.rounds, meta, a.out, hl=hl)
    print(f"saved {a.out} ({a.rounds} rounds, t_H {'yes' if hl else 'no'}, {err} timeouts)")


# ======================================================================= paper metrics
def cmd_analyze(a):
    acq = IO.load(a.file)
    os.makedirs(a.out, exist_ok=True)
    periods, N = acq.periods, acq.n
    st = M.pin_stats(periods)
    ch = M.gen_challenges(a.n_chal, a.k, N, seed=a.seed)
    rep = dict(file=a.file, meta=acq.meta, rounds=periods.shape[0], n_pins=N)
    rep["mean_period_us"] = float(np.nanmean(st["mean"]) / 1000)
    rep["per_pin"] = dict(mean_ns=st["mean"], std_ns=st["std"], skew=st["skew"],
                          excess_kurtosis=st["kurt"], errors=st["errors"])
    p = M.uniformity_over_repetitions(periods, ch[:a.n_chal_steady])
    rep["uniformity_p"], rep["randomness"] = p, M.randomness(p)
    rep["steadiness_vs_A"] = M.steadiness_vs_averaging(periods, ch[:a.n_chal_steady])
    thr = np.logspace(-12, -1, 23)
    curves = {A: M.acceptable_crp_curve(st["mean"], st["std"], ch, A, thr) for A in (1, 10, 100, 1000)}
    rep["acceptable_crps_at_1e-7"] = {A: float(np.interp(-7, np.log10(thr), c)) for A, c in curves.items()}
    jdump(os.path.join(a.out, "paper_metrics.json"), rep)
    if plots.available():
        plots.lines(a.out, "pin_periods", np.arange(N), {"mean period (us)": st["mean"] / 1000},
                    "PIN_in index", "Mean period (us)", "Oscillation period per pin")
        plots.response_image(a.out, M.responses(np.nanmean(periods, 0), ch[:40]))
        plots.lines(a.out, "fig9_12_acceptable_crps", thr, {f"average of {A}": c for A, c in curves.items()},
                    "p_error,CRP threshold", "Acceptable CRPs (%)",
                    "Acceptable CRPs vs threshold (Figs. 9-12)", logx=True, ylim=(-2, 102))
    print(f"mean period {rep['mean_period_us']:.3f} us (paper 5.48) | uniformity {p*100:.2f} % | "
          f"randomness {rep['randomness']:.2f} % (paper >= 99.73)")
    for A, v in rep["steadiness_vs_A"].items():
        print(f"  steadiness A={A:<5} {v['steadiness']:.2f} %  ({v['repetitions']} reps)")
    print("  acceptable CRPs @1e-7:", {A: round(v, 1) for A, v in rep["acceptable_crps_at_1e-7"].items()})
    print(f"-> {a.out}/")


def cmd_reliability(a):
    acqs = IO.load_many(a.files)
    data = sorted((float(x.get("temp_c")), x.mean("P")) for x in acqs)
    T = [t for t, _ in data]
    PbT = {t: P for t, P in data}
    N = len(data[0][1])
    Tn = min(T, key=lambda t: abs(t - a.nominal))
    os.makedirs(a.out, exist_ok=True)
    rel = M.reliability_vs_temperature(PbT, T, Tn, N, k=a.k, n_chal=a.n_chal)
    Pm = np.array([PbT[t] for t in T]).T
    fits = {h: M.fit_power_law(T, Pm[h]) for h in range(N)}
    expo = {h: M.best_exponent(T, Pm[h])[0] for h in range(N)}
    cross = M.crossing_pairs(T, Pm) if len(T) >= 3 else []
    jdump(os.path.join(a.out, "reliability.json"),
          dict(T=T, nominal=Tn, reliability={str(k): v for k, v in rel.items()},
               fits={h: dict(lam=fits[h][0], mu=fits[h][1], r2=fits[h][2], best_exp=expo[h]) for h in range(N)},
               crossing_pairs=cross))
    if plots.available():
        plots.lines(a.out, "fig14_reliability", T, {f"{f*100:.0f}% of pairs": [d["per_T"][t] for t in T]
                                                     for f, d in rel.items()},
                    "Temperature (degC)", "Reliability (%)", "Reliability vs temperature (Fig. 14)")
    print("RL (mean over non-nominal T):", {f"{k*100:.0f}%": round(v["mean"], 2) for k, v in rel.items()})
    print(f"Eq.14 R^2 median {np.median([f[2] for f in fits.values()]):.3f}, best exponent median "
          f"{np.median(list(expo.values())):.2f}, crossing pairs {len(cross)}")


def cmd_multidevice(a):
    acqs = IO.load_many(a.files)
    boards = [x.get("board") for x in acqs]
    if len(set(boards)) < len(boards):
        print("WARNING: repeated board ids -- uniqueness needs different physical devices")
    Pd = np.array([x.mean("P") for x in acqs])
    ch = M.gen_challenges(a.n_chal, a.k, Pd.shape[1], seed=0)
    U, Hm = M.uniqueness_per_challenge(Pd, ch), M.min_entropy_per_challenge(Pd, ch)
    from .audit import hmin_ideal, interdevice_kendall
    kt = interdevice_kendall(list(Pd))
    os.makedirs(a.out, exist_ok=True)
    jdump(os.path.join(a.out, "multidevice.json"),
          dict(boards=boards, U_mean=U.mean(), U_std=U.std(), Hmin_mean=Hm.mean(), Hmin_std=Hm.std(),
               Hmin_ideal_same_m=hmin_ideal(len(Pd)), kendall=kt))
    if plots.available():
        plots.histogram(a.out, "fig7_uniqueness", U, "Uniqueness (%)", f"Uniqueness, {len(Pd)} devices (Fig. 7)")
    print(f"{len(Pd)} devices: U = {U.mean():.2f} +/- {U.std():.2f} %, Hmin = {Hm.mean():.3f} "
          f"(ideal bits with m={len(Pd)}: {hmin_ideal(len(Pd)):.3f}), inter-device Kendall tau "
          f"mean {kt['mean']:+.3f} (sd if independent {kt['sd_if_independent']:.3f})")


# ======================================================================= N1
def cmd_characterize(a):
    from . import characterize as CH
    acqs = IO.load_many(a.files)
    os.makedirs(a.out, exist_ok=True)
    r = CH.run(acqs, a.r, vdd=a.vdd)
    if a.ablation:
        off = IO.load(a.ablation)
        on = min(acqs, key=lambda x: abs((x.get("c_farad") or 1e-9) - (off.get("c_farad") or 1e-9)))
        r["ablation"] = CH.ablation(on, off, off.get("tick_ps", 8000) / 1000)
    jdump(os.path.join(a.out, "characterize.json"), r)
    lab = labels_for(acqs[0].get("platform"), acqs[0].n)
    print(f"thresholds: VIH {np.mean(r['vih']):.3f} V (sd {np.std(r['vih'])*1e3:.1f} mV), "
          f"VIL {np.mean(r['vil']):.3f} V (sd {np.std(r['vil'])*1e3:.1f} mV), "
          f"hysteresis {np.mean(r['hysteresis_mv']):.0f} mV")
    if "rc_sweep" in r:
        rc = r["rc_sweep"]
        print(f"RC sweep {[f'{c*1e9:g}nF' for c in rc['c_values']]}: C_p = {rc['cp_farad']*1e12:.1f} pF, "
              f"loop delay tH {np.mean(rc['phases']['tH']['delay_ns']):.1f} ns, "
              f"tL {np.mean(rc['phases']['tL']['delay_ns']):.1f} ns")
        for dcp in rc["decomposition"]:
            print(f"  C={dcp['c_farad']*1e9:g} nF: threshold share of period variance "
                  f"{dcp['threshold_share']*100:.2f} %, pair orders set by delay {dcp['pairs_ordered_by_delay']*100:.2f} %")
    h = r["hl"]
    print(f"V_H vs V_L mismatch: Pearson {h['pearson_vih_vil']:+.2f}; t_H vs t_L orderings agree on "
          f"{h['pair_agreement_tH_tL']*100:.1f} % of pairs (Kendall {h['kendall_tau_tH_tL']:+.2f})")
    print(f"spatial: VIH eta2 {r['spatial_vih']['eta2']:.2f} (p={r['spatial_vih']['p_value']:.3f}), "
          f"VIL eta2 {r['spatial_vil']['eta2']:.2f} (p={r['spatial_vil']['p_value']:.3f})")
    if "ablation" in r:
        ab = r["ablation"]
        print(f"ablation: median period ON {ab['median_period_on_ns']:.0f} ns, OFF "
              f"{ab['median_period_off_ns']:.0f} ns, {ab['pins_chattering_off']} pins chatter")
    if plots.available():
        plots.scatter(a.out, "n1_thresholds", r["vil"], r["vih"], lab, "V_iL (V)", "V_iH (V)",
                      "Per-pin Schmitt thresholds (inverted from t_H, t_L)")
        if "rc_sweep" in r:
            C = rc["c_values"]
            pins = list(range(min(4, acqs[0].n)))
            byC = {a_.get("c_farad"): a_ for a_ in acqs}
            plots.lines(a.out, "n1_rc_sweep", [c * 1e9 for c in C],
                        {lab[p]: [byC[c].mean("tH")[p] / 1000 for c in C] for p in pins},
                        "External C (nF)", "t_H (us)", "RC sweep: t_H vs C (slope = threshold, "
                        "intercept = C_p + delay)")
    print(f"-> {a.out}/")


# ======================================================================= N2
def cmd_robustness(a):
    from . import robustness as RB
    acqs = IO.load_many(a.files)
    tau = a.tau_ns or (a.r * (a.c + a.cp) * 1e9 if a.r else None)
    r = RB.run(acqs, a.nominal_vdd, a.nominal_t, tau)
    os.makedirs(a.out, exist_ok=True)
    jdump(os.path.join(a.out, "robustness.json"), r)
    feats = ["P", "tH", "tL", "tH/tL", "D-bP"]
    print(f"nominal: {r['nominal']}")
    print(f"{'VDD':>5} {'T':>5} " + " ".join(f"{f:>8}" for f in feats) + "   (pair-flip rate vs nominal)")
    for c in r["conditions"]:
        print(f"{c['vdd']!s:>5} {c['temp_c']!s:>5} " + " ".join(f"{c['flip_'+f]*100:7.2f}%" for f in feats))
    for key, unit in (("sens_vdd", "V"), ("sens_temp", "K")):
        if r.get(key):
            print(f"drift per {unit} in pin-spread units:",
                  {f: round(v["spread_abs_median"], 3) for f, v in r[key].items()})
    if r.get("ratiometric"):
        rr = r["ratiometric"]
        print(f"ratiometricity kappa: VIH {rr['VIH']['kappa_median']:.2f}, VIL {rr['VIL']['kappa_median']:.2f} "
              "(1 = thresholds proportional to VDD)")
    if plots.available():
        for var, other, nom, tol, name in (("vdd", "temp_c", a.nominal_t, 3.0, "n2_flips_vs_vdd"),
                                           ("temp_c", "vdd", a.nominal_vdd, 0.02, "n2_flips_vs_temp")):
            rows = sorted([c for c in r["conditions"]
                           if c[other] is not None and c[var] is not None and abs(c[other] - nom) <= tol],
                          key=lambda c: c[var])
            if len(rows) >= 3:
                plots.lines(a.out, name, [c[var] for c in rows],
                            {f: [100 * c["flip_" + f] for c in rows] for f in feats},
                            "Supply (V)" if var == "vdd" else "Temperature (degC)", "Pair-flip rate (%)",
                            f"Bit flips vs {'supply' if var == 'vdd' else 'temperature'}, per feature")
    print(f"-> {a.out}/")


# ======================================================================= N3
def cmd_audit(a):
    from . import audit as AU
    acq = IO.load(a.file)
    others = IO.load_many(a.others) if a.others else []
    r = AU.run(acq, others, quick=a.quick)
    os.makedirs(a.out, exist_ok=True)
    jdump(os.path.join(a.out, "audit.json"), r)
    print(f"N={r['N']}: {r['distinct_pairs']} distinct pairs = whole challenge space; "
          f"entropy <= log2(N!) = {r['entropy_bound_bits']:.1f} bits")
    print(f"noise ceiling (best achievable vs fresh responses): {r['noise_ceiling']*100:.2f} %")
    for k in ("read_all", "merge_sort_1", "merge_sort_5"):
        v = r[k]
        print(f"  {k:<13} {v['queries']:>4} queries -> {v['acc_truth']*100:.2f} % (vs fresh {v['acc_fresh']*100:.2f} %)")
    pp = r["paper_protocol"]
    print(f"paper protocol (80/20 CRPs): raw-word LR {pp['lr_raw_word_bits']*100:.2f} % (paper 64.15), "
          f"ranking LR {pp['lr_ranking_features']*100:.2f} %, unseen pairs {pp['lr_ranking_unseen_pairs']*100:.2f} %")
    print("learning curve (bits -> BT / raw LR, vs truth):",
          [(x["bits"], round(x["bt_truth"] * 100, 1), round(x["raw_truth"] * 100, 1)) for x in r["learning_curves"]["rows"]])
    print(f"transitivity: {r['transitivity']['fraction_implied']*100:.1f} % of response bits implied by the "
          f"others (accuracy {r['transitivity']['accuracy_when_implied']*100:.1f} %)")
    print("Hmin for ideal bits vs m:", {m: round(v, 3) for m, v in r["hmin_ideal"].items()})
    dr = r["dnlcom_reliability"]
    print(f"DNL-COM bit-error rate: plain {dr['plain']*100:.2f} %, 3-XOR {dr['xor3']*100:.2f} %, "
          f"full (with feedback) {dr['dnlcom']*100:.2f} %")
    print("DNL-COM attack (train bits -> structure-aware / raw LR):",
          [(x["train_bits"], round(x["acc_structure_aware"] * 100, 1), round(x["acc_raw_lr"] * 100, 1))
           for x in r["dnlcom_attack"]])
    if "interdevice_kendall" in r:
        k = r["interdevice_kendall"]
        print(f"inter-device Kendall tau mean {k['mean']:+.3f}, |tau| {k['mean_abs']:.3f} "
              f"(independent: sd {k['sd_if_independent']:.3f})")
    if plots.available():
        rows = r["learning_curves"]["rows"]
        plots.lines(a.out, "n3_learning_curves", [x["bits"] for x in rows],
                    {"Bradley-Terry LR (e_i - e_j)": [100 * x["bt_truth"] for x in rows],
                     "LR on raw challenge word (paper)": [100 * x["raw_truth"] for x in rows]},
                    "Training comparison bits", "Prediction accuracy (%)",
                    "Modelling attack on measured CRPs", logx=True,
                    hline=100 * r["noise_ceiling"], hline_label="noise ceiling")
        ms = sorted(r["hmin_ideal"])
        plots.lines(a.out, "n3_hmin_vs_m", ms, {"ideal random bits": [r["hmin_ideal"][m] for m in ms]},
                    "Devices m", "E[H_min] per bit", "Min-entropy estimate saturates with few devices",
                    logx=True)
        dn = r["dnlcom_attack"]
        plots.lines(a.out, "n3_dnlcom_attack", [x["train_bits"] for x in dn],
                    {"structure-aware XOR model": [100 * x["acc_structure_aware"] for x in dn],
                     "generic LR (raw bits)": [100 * x["acc_raw_lr"] for x in dn]},
                    "Training bits", "Accuracy (%)", "DNL-COM defence vs attackers", logx=True)
    print(f"-> {a.out}/")


# ======================================================================= N4
def cmd_keygen_enroll(a):
    from . import keygen as K
    acq = IO.load(a.file)
    stress = [(x.mean("tH"), x.mean("tL")) for x in IO.load_many(a.stress or [])]
    noise = K.noise_of(acq, a.avg) if (stress or a.noise_margin) else None
    e = K.enroll(acq.mean("tH"), acq.mean("tL"), G=a.G, t=a.t, mode=a.mode,
                 stress=stress, noise=noise, margin=a.margin)
    with open(a.out, "wb") as f:
        f.write(e["helper"])
    info = {k: v for k, v in e.items() if k not in ("helper", "key", "w")}
    info["fingerprint"] = K.fingerprint(e["key"]).hex()
    info["helper_bytes"] = len(e["helper"])
    jdump(a.out + ".json", info)
    jdump(a.out + ".LABONLY.json", dict(w=e["w"], L=e["L"], note="enrolled secret bits -- lab analysis only, never deploy"))
    print(f"helper {a.out} ({len(e['helper'])} B): mode {a.mode}, G={a.G}, BCH m={e['m']} t={a.t}, L={e['L']} bits")
    if stress or noise is not None:
        print(f"temperature-aware grouping with {len(stress)} stress acquisition(s): "
              f"{e['dropped_pins']} feature-pin slots dropped")
    print(f"entropy estimate {e['entropy_bits']:.1f} bits (naive {e['entropy_bits_naive']:.1f}; second "
          f"feature discounted for {e['feature_pair_agreement']*100:.1f} % pair agreement) - leakage "
          f"{e['leakage_bits']} = residual {e['residual_bits']:.1f} bits")
    print(f"key fingerprint {info['fingerprint']}")


def cmd_keygen_eval(a):
    from . import keygen as K
    helper = open(a.helper, "rb").read()
    info = json.load(open(a.helper + ".json"))
    acqs = IO.load_many(a.files)
    res = K.evaluate(helper, acqs, bytes.fromhex(info["fingerprint"]), avg=a.avg, trials=a.trials)
    lab = a.helper + ".LABONLY.json"
    if os.path.exists(lab):
        w = json.load(open(lab))
        for r, acq in zip(res, acqs):
            r["raw_ber"] = K.bit_error_rate(dict(helper=helper, L=w["L"], w=w["w"]), acq, avg=a.avg, trials=50)
    for r in res:
        print(f"{os.path.basename(r['file']):<28} VDD={r['vdd']} T={r['temp_c']}: key failure "
              f"{r['failure_rate']*100:.2f} %  mean errors {r['mean_errors']:.2f}  max {r['max_errors']}"
              + (f"  raw BER {r['raw_ber']*100:.2f} %" if "raw_ber" in r else ""))
    jdump(a.helper + ".eval.json", res)


def cmd_keygen_design(a):
    from . import keygen as K
    enr = IO.load(a.enroll)
    tests = IO.load_many(a.files)
    stress = IO.load_many(a.stress or [])
    rows = []
    for mode in (0, 1):
        rows += K.design_space(enr, tests, avg=a.avg, trials=a.trials, mode=mode)
        if stress:
            rows += K.design_space(enr, tests, avg=a.avg, trials=a.trials, mode=mode,
                                   stress_acqs=stress, margin=a.margin)
    os.makedirs(a.out, exist_ok=True)
    jdump(os.path.join(a.out, "keygen_design.json"), rows)
    print(f"{'mode':>4} {'robust':>6} {'drop':>4} {'G':>2} {'t':>2} {'L':>4} {'H':>6} {'leak':>5} "
          f"{'resid':>6} {'worst fail':>10}")
    for r in rows:
        print(f"{r['mode']:>4} {str(r['robust']):>6} {r['dropped']:>4} {r['G']:>2} {r['t']:>2} {r['L']:>4} "
              f"{r['entropy']:6.1f} {r['leakage']:>5} {r['residual']:6.1f} {r['worst_failure']*100:9.2f}%")
    good = [r for r in rows if r["worst_failure"] <= a.target]
    if good:
        b = max(good, key=lambda r: r["residual"])
        print(f"best with worst-case failure <= {a.target*100:g} %: mode {b['mode']}, robust {b['robust']}, "
              f"G={b['G']}, t={b['t']} -> {b['residual']:.1f} residual bits")
    else:
        print(f"no configuration reaches worst-case failure <= {a.target*100:g} %")
    if plots.available():
        grp = {}
        for r in rows:
            if r["mode"] == 1:
                k = f"mode 1, {'temperature-aware' if r['robust'] else 'nominal-only'}"
                grp.setdefault(k, ([], []))
                grp[k][0].append(r["residual"])
                grp[k][1].append(max(r["worst_failure"], 1e-3) * 100)
        plots.grouped_scatter(a.out, "n4_design_space", grp, "Residual key entropy (bits)",
                              "Worst-case key failure (%)", "Key generator trade-off (each point = G, BCH t)")


def cmd_keygen_device(a):
    helper = open(a.helper, "rb").read()
    ref = bytes.fromhex(json.load(open(a.helper + ".json"))["fingerprint"])
    with open_dev(a) as d:
        d.load_helper(helper)
        ok, times, comp = 0, [], []
        for _ in range(a.trials):
            st, fp, ne, us = d.keygen(a.avg)
            ok += int(st == 0 and fp == ref)
            times.append(us)
            comp.append(d.last_compute_us())
    print(f"on-device: {ok}/{a.trials} keys correct ({(1-ok/a.trials)*100:.2f} % failure); "
          f"total {np.median(times)/1000:.1f} ms median (measure + compute), compute only "
          f"{np.median(comp)/1000:.2f} ms")


# ======================================================================= demo
def cmd_demo(a):
    from .virtual import VirtualDevice
    d = a.out
    os.makedirs(d, exist_ok=True)
    R = a.rounds

    def acq(path, **kw):
        dev = VirtualDevice(noise_seed=random.randrange(10 ** 9), **kw)
        acquire_to(dev, R, dict(board=f"{kw.get('platform')}-{kw['seed']}", vdd=kw.get("vdd", 3.3),
                                temp_c=kw.get("temp_c", 25.0), c_farad=kw.get("c_farad", 1e-9),
                                r_ohm=22e3, schmitt="on", source="virtual (SYNTHETIC)"),
                   os.path.join(d, path), quiet=True)
        return os.path.join(d, path)

    random.seed(0)
    print("generating SYNTHETIC campaign ...")
    f = {"fpga_T": [acq(f"fpga1_T{T}.npz", seed=1, platform="fpga", temp_c=T) for T in (5, 15, 25, 35, 45, 55, 65)],
         "fpga_dev": [acq(f"fpga{b}_T25.npz", seed=b, platform="fpga") for b in range(2, 6)],
         "mcu_dev": [acq(f"mcu{b}_nom.npz", seed=100 + b, platform="mcu") for b in range(1, 6)],
         "mcu_V": [acq(f"mcu1_V{v}.npz", seed=101, platform="mcu", vdd=v) for v in (3.0, 3.15, 3.45, 3.6)],
         "mcu_T": [acq(f"mcu1_T{T}.npz", seed=101, platform="mcu", temp_c=T) for T in (5, 45, 65)],
         "mcu_C": [acq(f"mcu1_C{c}.npz", seed=101, platform="mcu", c_farad=c * 1e-9) for c in (4.7, 10)],
         # enrollment-time stress measurements (separate from the evaluation files)
         "mcu_stress": [acq(f"mcu1_enroll_T{T}.npz", seed=101, platform="mcu", temp_c=T) for T in (5, 65)]}
    off = VirtualDevice(seed=101, platform="mcu", noise_seed=7)
    off.set_schmitt(False)
    acquire_to(off, R, dict(board="mcu-101", vdd=3.3, temp_c=25, c_farad=1e-9, r_ohm=22e3, schmitt="off"),
               os.path.join(d, "mcu1_schmitt_off.npz"), quiet=True)
    fpga25 = os.path.join(d, "fpga1_T25.npz")
    mcu_nom = f["mcu_dev"][0]
    ns = argparse.Namespace
    sec = lambda t: print(f"\n{'='*12} {t} {'='*12}")
    sec("BASE PAPER (FPGA board 1, 25 C)")
    cmd_analyze(ns(file=fpga25, out=os.path.join(d, "paper"), n_chal=2000, n_chal_steady=500, k=128, seed=0))
    cmd_reliability(ns(files=f["fpga_T"], out=os.path.join(d, "paper"), nominal=25, k=128, n_chal=500))
    cmd_multidevice(ns(files=[fpga25] + f["fpga_dev"], out=os.path.join(d, "paper"), n_chal=2000, k=128))
    sec("N1 characterise (MCU board 1: RC sweep 1/4.7/10 nF + Schmitt-off ablation)")
    cmd_characterize(ns(files=[mcu_nom] + f["mcu_C"], out=os.path.join(d, "n1"), r=22e3, vdd=3.3,
                        ablation=os.path.join(d, "mcu1_schmitt_off.npz")))
    sec("N2 robustness (MCU board 1: VDD 3.0-3.6 V, T 5-65 C)")
    cmd_robustness(ns(files=[mcu_nom] + f["mcu_V"] + f["mcu_T"], out=os.path.join(d, "n2"),
                      tau_ns=None, r=22e3, c=1e-9, cp=150e-12, nominal_vdd=3.3, nominal_t=25.0))
    sec("N3 audit (FPGA board 1 + 4 other boards)")
    cmd_audit(ns(file=fpga25, others=f["fpga_dev"], out=os.path.join(d, "n3"), quick=True))
    sec("N4 key generator (MCU board 1)")
    hp = os.path.join(d, "n4_helper.bin")
    evalset = [mcu_nom] + f["mcu_V"] + f["mcu_T"]
    print("-- nominal-only enrollment --")
    cmd_keygen_enroll(ns(file=mcu_nom, out=hp, G=4, t=4, mode=1, stress=None, avg=64, margin=3.0,
                         noise_margin=False))
    cmd_keygen_eval(ns(helper=hp, files=evalset, avg=64, trials=50))
    print("-- temperature-aware enrollment (stress files at 5 and 65 C) --")
    hp2 = os.path.join(d, "n4_helper_robust.bin")
    cmd_keygen_enroll(ns(file=mcu_nom, out=hp2, G=4, t=4, mode=1, stress=f["mcu_stress"], avg=64,
                         margin=3.0, noise_margin=False))
    cmd_keygen_eval(ns(helper=hp2, files=evalset, avg=64, trials=50))
    cmd_keygen_design(ns(enroll=mcu_nom, files=evalset, out=os.path.join(d, "n4"), avg=64, trials=30,
                         stress=f["mcu_stress"], margin=3.0, target=0.01))
    hp = hp2
    from .virtual import VirtualDevice as VD
    cmd_keygen_device(ns(helper=hp, virtual=101, platform="mcu", unwired="", port=None, baud=0,
                         trials=20, avg=64, vdd=3.3, temp=25.0, c=1e-9))
    print(f"\nAll outputs in {d}/  -- every number above is SYNTHETIC (VirtualDevice).")


# ======================================================================= main
def main(argv=None):
    ap = argparse.ArgumentParser(prog="pufkit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    def P(name, fn, **kw):
        p = sp.add_parser(name, **kw)
        p.set_defaults(fn=fn)
        return p

    dev_args(P("ping", cmd_ping))
    dev_args(P("conntest", cmd_conntest))
    p = P("diag", cmd_diag); dev_args(p, conditions=True)
    p.add_argument("--repeats", type=int, default=50)
    p.add_argument("--cp", type=float, default=0.0, help="node parasitic C (from characterize)")
    p = P("temp", cmd_temp); dev_args(p); p.add_argument("--vdd", type=float, default=3.3)
    p = P("schmitt", cmd_schmitt); dev_args(p); p.add_argument("state", choices=["on", "off"])

    p = P("acquire", cmd_acquire); dev_args(p, conditions=True)
    p.add_argument("--rounds", type=int, default=1000)
    p.add_argument("--board", required=True)
    p.add_argument("--label", default="")
    p.add_argument("--schmitt", choices=["on", "off"], help="(MCU) set hysteresis before acquiring")
    p.add_argument("--period-only", action="store_true", help="v2 FPGA bitstream: periods only")
    p.add_argument("-o", "--out", required=True)

    p = P("analyze", cmd_analyze); p.add_argument("file"); p.add_argument("-o", "--out", default="paper")
    p.add_argument("--n-chal", type=int, default=10000); p.add_argument("--n-chal-steady", type=int, default=1000)
    p.add_argument("--k", type=int, default=128); p.add_argument("--seed", type=int, default=0)

    p = P("reliability", cmd_reliability); p.add_argument("files", nargs="+")
    p.add_argument("-o", "--out", default="paper"); p.add_argument("--nominal", type=float, default=25)
    p.add_argument("--k", type=int, default=128); p.add_argument("--n-chal", type=int, default=1000)

    p = P("multidevice", cmd_multidevice); p.add_argument("files", nargs="+")
    p.add_argument("-o", "--out", default="paper"); p.add_argument("--n-chal", type=int, default=10000)
    p.add_argument("--k", type=int, default=128)

    p = P("characterize", cmd_characterize); p.add_argument("files", nargs="+")
    p.add_argument("-o", "--out", default="n1"); p.add_argument("--r", type=float, default=22e3)
    p.add_argument("--vdd", type=float); p.add_argument("--ablation", help="(MCU) Schmitt-off acquisition")

    p = P("robustness", cmd_robustness); p.add_argument("files", nargs="+")
    p.add_argument("-o", "--out", default="n2"); p.add_argument("--tau-ns", type=float)
    p.add_argument("--r", type=float); p.add_argument("--c", type=float, default=1e-9)
    p.add_argument("--cp", type=float, default=0.0)
    p.add_argument("--nominal-vdd", type=float, default=3.3); p.add_argument("--nominal-t", type=float, default=25)

    p = P("audit", cmd_audit); p.add_argument("file"); p.add_argument("--others", nargs="*")
    p.add_argument("-o", "--out", default="n3"); p.add_argument("--quick", action="store_true")

    p = P("keygen-enroll", cmd_keygen_enroll); p.add_argument("file")
    p.add_argument("-o", "--out", default="helper.bin"); p.add_argument("--G", type=int, default=4)
    p.add_argument("--t", type=int, default=4); p.add_argument("--mode", type=int, default=1, choices=[0, 1])
    p.add_argument("--stress", nargs="*", help="enrollment-time acquisitions at other T/VDD")
    p.add_argument("--avg", type=int, default=64, help="averaging used at reconstruction")
    p.add_argument("--margin", type=float, default=3.0, help="min gap in noise sigmas")
    p.add_argument("--noise-margin", action="store_true", help="drop close pairs even without --stress")

    p = P("keygen-eval", cmd_keygen_eval); p.add_argument("helper"); p.add_argument("files", nargs="+")
    p.add_argument("--avg", type=int, default=64); p.add_argument("--trials", type=int, default=200)

    p = P("keygen-design", cmd_keygen_design); p.add_argument("enroll"); p.add_argument("files", nargs="+")
    p.add_argument("-o", "--out", default="n4"); p.add_argument("--avg", type=int, default=64)
    p.add_argument("--trials", type=int, default=100); p.add_argument("--stress", nargs="*")
    p.add_argument("--margin", type=float, default=3.0)
    p.add_argument("--target", type=float, default=0.01, help="acceptable worst-case key failure")

    p = P("keygen-device", cmd_keygen_device); dev_args(p); p.add_argument("helper")
    p.add_argument("--avg", type=int, default=64); p.add_argument("--trials", type=int, default=100)

    p = P("demo", cmd_demo); p.add_argument("-o", "--out", default="demo_out")
    p.add_argument("--rounds", type=int, default=300)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
