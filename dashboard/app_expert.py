"""Interactive dashboard for the Schmitt-trigger GPIO PUF digital twin.

    streamlit run dashboard/app_expert.py   (expert view; the guided view is dashboard/app.py)

Three kinds of number appear, always labelled:
  PUBLISHED    values printed in Grossi et al. 2025 (typed into twin/calibrate.py)
  SHIPPED      reproducible simulation results read from results/ (read-only)
  INTERACTIVE  computed now from your slider settings; never written to results/

results/ is opened read-only. "Save this run" writes a JSON file to
~/.puf_twin_dashboard/ (or $PUF_TWIN_DASHBOARD_DIR); any attempt to write
inside results/ raises.
"""
import datetime as dt
import json
import math
import os
import random
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import streamlit as st  # noqa: E402

from pufkit import keygen as K  # noqa: E402
from twin import calibrate as C, experiments as E  # noqa: E402
from twin.physics import TwinDevice  # noqa: E402

RESULTS = os.path.realpath(os.environ.get("PUF_TWIN_DASHBOARD_RESULTS", os.path.join(ROOT, "results")))
SAVE_DIR = os.path.realpath(os.path.expanduser(os.environ.get("PUF_TWIN_DASHBOARD_DIR", "~/.puf_twin_dashboard")))

BADGE = {
    "published": ("PUBLISHED", "#1f6f43", "Grossi et al. 2025, as printed"),
    "shipped": ("SHIPPED SIMULATION", "#2b5c8a", "results/, reproducible with python -m twin.run_all"),
    "interactive": ("INTERACTIVE", "#9a5b00", "computed now from your settings; not saved to results/"),
}


# ------------------------------------------------------------------ safety
def safe_write(path, obj):
    """Write interactive output; refuse anything inside the shipped results folder."""
    real = os.path.realpath(path)
    if real == RESULTS or real.startswith(RESULTS + os.sep):
        raise PermissionError(f"refusing to write inside {RESULTS}: shipped results are read-only")
    os.makedirs(os.path.dirname(real), exist_ok=True)
    with open(real, "w") as f:
        json.dump(obj, f, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    return real


def badge(kind, extra=""):
    lab, col, tip = BADGE[kind]
    st.markdown(f"<span title='{tip}' style='background:{col};color:white;padding:2px 8px;border-radius:4px;"
                f"font-size:0.75rem;font-weight:600'>{lab}</span> <span style='font-size:0.8rem;color:#666'>"
                f"{tip}{'; ' + extra if extra else ''}</span>", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def load_json(name):
    p = os.path.join(RESULTS, name)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def stage(name):
    d = load_json(f"stage_{name}.json")
    return (d or {}).get("data"), d


def shipped_meta():
    man = load_json("MANIFEST.json") or {}
    stg = load_json("stage_calibration.json") or {}
    return f"profile {stg.get('profile', '?')}, code {stg.get('code_hash', '?')}, {man.get('created', '')}"


@st.cache_resource(show_spinner=False)
def params():
    p, _ = C.load(os.path.join(RESULTS, "calibration.json"))
    return p


def save_button(label, payload, key):
    if st.button("Save this run", key=key, help=f"writes JSON to {SAVE_DIR}"):
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = safe_write(os.path.join(SAVE_DIR, f"{stamp}_{label}.json"),
                          dict(kind="interactive", label=label, created=stamp, payload=payload))
        st.success(f"saved to {path}")


def show_fig(name, caption):
    p = os.path.join(RESULTS, name)
    if os.path.exists(p):
        st.image(p, caption=caption, width="stretch")


# ------------------------------------------------------------------ tabs
def tab_twin(p):
    st.subheader("One virtual board")
    c1, c2, c3, c4 = st.columns(4)
    seed = c1.number_input("device seed", 0, 10 ** 6, 1, key="tw_seed")
    vdd = c2.slider("supply (V)", 3.0, 3.6, 3.3, 0.05, key="tw_vdd")
    temp = c3.slider("temperature (degC)", 5, 65, 25, key="tw_temp")
    age = c4.slider("age (years)", 0.0, 10.0, 0.0, 0.5, key="tw_age")
    d = TwinDevice(p, int(seed))
    h, l = map(np.array, d.phases_ns(vdd=vdd, temp_c=temp, age_years=age))
    h0, l0 = map(np.array, d.phases_ns())
    badge("interactive")
    import pandas as pd
    df = pd.DataFrame({"t_H (ns)": h, "t_L (ns)": l}, index=[f"pin {i}" for i in range(len(h))])
    st.bar_chart(df, height=260)
    P, P0 = h + l, h0 + l0
    i, j = np.triu_indices(len(P), 1)
    flips = float(np.mean(np.sign(P[i] - P[j]) != np.sign(P0[i] - P0[j])))
    m1, m2, m3 = st.columns(3)
    m1.metric("mean period (us)", f"{P.mean()/1000:.3f}", f"{(P.mean()-P0.mean())/1000:+.3f} vs 25 C / 3.3 V")
    m2.metric("pair order flips vs nominal", f"{100*flips:.2f} %")
    m3.metric("t_H / t_L order agreement", f"{100*np.mean(np.sign(h[i]-h[j]) == np.sign(l[i]-l[j])):.1f} %")
    st.caption(f"{len(P)} pins, R = {p.r_ohm/1e3:.1f} kOhm, C = {p.c_farad*1e12:.0f} pF (calibrated twin parameters); "
               "the paper's own boards are not available, so every board here is simulated")
    save_button("twin_device", dict(seed=int(seed), vdd=vdd, temp=temp, age=age, tH=h, tL=l, flips=flips), "tw_save")


def tab_calibration(p):
    st.subheader("Steadiness vs averaging (Table 2)")
    b = st.selectbox("board", [1, 2, 3, 4, 5], key="cal_b") - 1
    sw0, sd0 = p.noise_library[b]
    c1, c2 = st.columns(2)
    sw = c1.slider("white jitter sigma_w (ns)", 1.0, 150.0, float(sw0), key="cal_sw")
    sd = c2.slider("drift sigma_d (ns)", 0.0, 20.0, float(sd0), key="cal_sd")
    mus = C._nominal_periods(p, range(500, 520))
    curve = C.SteadinessModel(mus, p.drift_len).curve(sw, sd)
    shipped = C.SteadinessModel(mus, p.drift_len).curve(sw0, sd0)
    import pandas as pd
    df = pd.DataFrame({"published (paper)": C.TABLE2[b], "shipped calibration": shipped, "your setting": curve},
                      index=C.A_LIST)
    df.index.name = "periods averaged A"
    badge("published"), badge("shipped", shipped_meta()), badge("interactive")
    st.line_chart(df, height=300)
    st.dataframe(df.style.format("{:.2f}"), width="stretch")
    rms = float(np.sqrt(np.mean((curve - C.TABLE2[b]) ** 2)))
    st.metric("RMS error vs paper, your setting", f"{rms:.2f} points",
              f"{rms - float(np.sqrt(np.mean((shipped - C.TABLE2[b]) ** 2))):+.2f} vs shipped")
    v9, _ = stage("v9")
    if v9:
        st.subheader("Bayesian model comparison (V9)")
        badge("shipped", shipped_meta())
        rows = [dict(model=k, WAIC=round(r["waic"]["waic"], 1), heldout_A100=round(r["heldout_A_ge_100"]["elpd"], 1),
                     heldout_PUF5=round(r["heldout_PUF5"]["elpd"], 1), converged=r.get("converged"),
                     ESS=round(r.get("ess_min", float("nan")))) for k, r in v9["models"].items()]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption("converged (validated): " + ", ".join(k for k, r in v9["models"].items() if r.get("converged")) +
                   "; exploratory: " + (", ".join(k for k, r in v9["models"].items() if not r.get("converged")) or "none") +
                   f"; best by WAIC among converged: {v9['best_by_waic']}")
        c1, c2 = st.columns(2)
        with c1:
            show_fig("fig_v9_predictive.png", "posterior predictive bands vs published Table 2")
        with c2:
            show_fig("fig_v9_corr.png", "posterior correlations (base model)")
    save_button("calibration", dict(board=b + 1, sw=sw, sd=sd, curve=curve, rms=rms), "cal_save")


def tab_environment(p):
    st.subheader("Temperature and supply")
    c1, c2, c3 = st.columns(3)
    seed = c1.number_input("device seed", 0, 10 ** 6, 7, key="env_seed")
    feat = c2.selectbox("feature", ["period P", "t_H", "t_L"], key="env_feat")
    A = c3.select_slider("periods averaged", [1, 10, 100, 1000], 100, key="env_A")
    d = TwinDevice(p, int(seed))
    sw, sd = p.noise_library[2]

    def feat_of(h, l):
        return {"period P": np.array(h) + np.array(l), "t_H": np.array(h), "t_L": np.array(l)}[feat]
    ref = feat_of(*d.phases_ns())
    i, j = np.triu_indices(len(ref), 1)
    s = math.sqrt(sw ** 2 / A + sd ** 2)
    from scipy.special import ndtr
    grid = []
    for T in C.TEMPS:
        for v in (3.0, 3.3, 3.6):
            x = feat_of(*d.phases_ns(vdd=v, temp_c=T))
            gap = (x[i] - x[j]) * np.sign(ref[i] - ref[j])
            ber = float(np.mean(ndtr(-gap / (math.sqrt(2) * s))))
            grid.append(dict(temp=T, vdd=v, ber=100 * ber))
    import pandas as pd
    g = pd.DataFrame(grid).pivot(index="temp", columns="vdd", values="ber")
    g.columns = [f"{c:.1f} V" for c in g.columns]
    badge("interactive", f"expected bit error vs the 25 C / 3.3 V reference, board-3 noise, A = {A}")
    st.line_chart(g, height=300)
    st.dataframe(g.style.format("{:.2f}"), width="stretch")
    badge("shipped", shipped_meta())
    c1, c2 = st.columns(2)
    with c1:
        show_fig("fig_calib_reliability.png", "reliability vs temperature: paper (markers) vs twin")
    with c2:
        show_fig("fig_aging.png", "aging projection (conditional on the assumed aging law)")
    save_button("environment", dict(seed=int(seed), feature=feat, A=A, grid=grid), "env_save")


def tab_security(p):
    st.subheader("Modelling attack on raw CRPs (interactive)")
    c1, c2, c3 = st.columns(3)
    seed = c1.number_input("device seed", 0, 10 ** 6, 3, key="sec_seed")
    n = c2.select_slider("training CRPs", [25, 50, 100, 200, 400, 800, 1600], 200, key="sec_n")
    A = c3.select_slider("periods averaged per response", [1, 4, 16, 64], 1, key="sec_A")
    from sklearn.linear_model import LogisticRegression
    from twin import sec_auth as SA
    rng = np.random.default_rng(int(seed))
    d = TwinDevice(p, int(seed))
    N = p.n_pins
    P0 = sum(d.phases_ns())
    per = d.measure(n * A)[1].reshape(n, A, -1).mean(1)
    pairs = SA._pairs(N)
    sel = pairs[rng.integers(len(pairs), size=n)]
    y = (per[np.arange(n), sel[:, 0]] > per[np.arange(n), sel[:, 1]]).astype(int)
    yt = (P0[pairs[:, 0]] > P0[pairs[:, 1]]).astype(int)
    out = {}
    for name, fk, mk in (("Bradley-Terry", "diff", lambda: LogisticRegression(C=1e3, fit_intercept=False, max_iter=2000)),
                         ("LR on raw challenge word (paper)", "raw", lambda: LogisticRegression(C=1e4, max_iter=2000))):
        if len(set(y)) < 2:
            break
        m = mk().fit(SA._feats(sel, N)[fk], y)
        out[name] = float(np.mean(m.predict(SA._feats(pairs, N)[fk]) == yt))
    badge("interactive", "accuracy on ALL pairs against the noise-free order")
    cols = st.columns(len(out) or 1)
    for c, (k, v) in zip(cols, out.items()):
        c.metric(k, f"{100*v:.1f} %")
    badge("published", f"paper's LR attack: {C.TARGETS['lr_acc']} % accuracy")
    n8, _ = stage("n8")
    if n8:
        badge("shipped", shipped_meta())
        show_fig("fig_n8_benchmark.png", "N8: six attackers on the same CRPs")
    st.subheader("Helper-data attacks and countermeasures")
    n5, _ = stage("n5")
    if n5:
        badge("shipped", shipped_meta())
        import pandas as pd
        am = n5.get("attack_matrix")
        rows = []
        if am:
            for cm in am["python"]:
                fw = am["firmware"].get(cm, {})
                f = lambda r: f"{r['k']}/{r['n']}" if r else "-"
                rows.append({"countermeasure": cm, "oracle (Python)": f(am["python"][cm]["oracle"]),
                             "oracle (firmware)": f(fw.get("oracle")), "forced key (Python)": f(am["python"][cm]["forced"]),
                             "forced key (firmware)": f(fw.get("forced")),
                             "crafted queries decoded (firmware)": f"{fw.get('crafted_queries_reaching_decoder')}/"
                                                                   f"{fw.get('crafted_queries_total')}"})
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption("same crafted-helper attacks, same devices, on the Python reference and the emulated M0+ firmware")
    cm = st.selectbox("run the comparison-oracle attack now against one device, with countermeasure",
                      ["none", "uniform codes", "header policy", "helper anchor"], key="sec_cm")
    if st.button("Run oracle attack", key="sec_run"):
        from twin import sec_helper as SH
        cfg = _cfg()
        with st.spinner("enrolling and attacking ..."):
            d2, e2 = SH.enrolled_devices(p, cfg, 1, seed0=200000 + int(seed))[0]
            dev = SH.Device(d2, e2, **SH.COUNTERMEASURES[cm])
            t0 = time.time()
            key = SH.OracleAttack(dev, p.n_pins).recover_key(e2["helper"])
        badge("interactive")
        ok = key is not None and key == e2["key"]
        st.metric("key recovered", "yes" if ok else "no", f"{dev.queries} device queries, {time.time()-t0:.2f} s")
        st.session_state["sec_last"] = dict(countermeasure=cm, recovered=ok, queries=dev.queries)
    n6, _ = stage("n6")
    if n6:
        with st.expander("Authentication threats (N6, shipped)"):
            for k, v in n6["key_based"].items():
                if isinstance(v, dict) and "success" in v:
                    st.write(f"{k}: {100*v['success']:.1f} %")
    save_button("security", dict(seed=int(seed), n=n, A=A, acc=out, oracle=st.session_state.get("sec_last")), "sec_save")


def _cfg():
    rb, _ = stage("robust")
    c = rb["robust_choice"]["config"] if rb else dict(mode=0, margin=3.0, G=5, t=1)
    return dict(mode=int(c["mode"]), margin=float(c["margin"]), G=int(c["G"]), t=int(c["t"]))


def tab_keygen(p):
    st.subheader("Enrol and reconstruct a key")
    base = _cfg()
    c1, c2, c3, c4, c5 = st.columns(5)
    seed = c1.number_input("device seed", 0, 10 ** 6, 11, key="kg_seed")
    G = c2.slider("groups G", 2, 8, base["G"], key="kg_G")
    t = c3.slider("BCH t", 1, 6, base["t"], key="kg_t")
    mode = c4.selectbox("features", [0, 1], index=base["mode"], format_func=lambda m: ["t_H, t_L", "P, D-bP"][m],
                        key="kg_mode")
    corners = c5.checkbox("corner enrolment", True, key="kg_corner")
    trials = st.slider("reconstructions per condition", 10, 200, 40, key="kg_trials")
    from twin import sec_helper as SH
    d = TwinDevice(p, int(seed))
    try:
        e = SH.enrol(d, dict(base, G=G, t=t, mode=mode), robust=corners, seed=int(seed))
    except ValueError as ex:
        st.error(f"cannot enrol with these settings: {ex}")
        return
    res = []
    for cond in E.EVAL_CONDS_AGED:
        ok = 0
        for _ in range(trials):
            h, l = d.sums(64, **cond)
            ok += K.reconstruct(e["helper"], h, l)[1] == e["key"]
        res.append(dict(condition=", ".join(f"{k}={v}" for k, v in cond.items()) or "nominal",
                        key_failure_pct=100 * (1 - ok / trials)))
    badge("interactive")
    import pandas as pd
    st.dataframe(pd.DataFrame(res), width="stretch", hide_index=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("helper bytes", len(e["helper"]))
    m2.metric("key generator's own estimate (bits)", f"{e['residual_bits']:.1f}",
              help="optimistic; the authoritative values are in the N7 entropy table below")
    m3.metric("BCH leakage (bits)", e["leakage_bits"])
    m4.metric("dropped pins", e["dropped_pins"])
    n7, _ = stage("n7")
    if n7:
        badge("shipped", shipped_meta() + "; audited H_min(K|W), median device")
        if "entropy_table" in n7:
            import pandas as pd
            t = pd.DataFrame(n7["entropy_table"])[["stage", "median", "p10", "definition"]]
            st.dataframe(t.round(1), width="stretch", hide_index=True)
            st.metric("final conservative conditional key entropy (10th-percentile device)",
                      f"{n7['entropy_conservative_bits']:.1f} bits")
        show_fig("fig_n7_entropy.png", "N7: entropy after each disclosure")
    if stage("n9")[0]:
        show_fig("fig_n9_lifecycle.png", "N9: ten-year key lifecycle")
    save_button("keygen", dict(seed=int(seed), G=G, t=t, mode=mode, corners=corners, results=res,
                               residual=e["residual_bits"]), "kg_save")


def tab_embedded(p):
    st.subheader("Cortex-M0+ firmware (emulated)")
    emb, _ = stage("embedded")
    if emb:
        badge("shipped", shipped_meta())
        sz = emb["size"]
        m1, m2, m3 = st.columns(3)
        m1.metric("code (.text)", f"{sz['text']} B")
        m2.metric("RAM (.bss)", f"{sz['bss']} B")
        m3.metric("worst stack frame", f"{max(sz['stack'].values())} B")
        import pandas as pd
        runs = pd.DataFrame(emb["runs"])
        st.dataframe(runs.groupby("status")[["cycles", "time_ms"]].describe().round(2), width="stretch")
    n5, _ = stage("n5")
    if n5:
        st.subheader("Timing side channel (N5)")
        badge("shipped", shipped_meta())
        for build, v in n5["timing"].items():
            if isinstance(v, dict) and "auc" in v:
                st.write(f"**{build} build** ({v['text_bytes']} B)")
                st.dataframe({k: dict(separability=round(x["separability"], 2), gap_cycles=round(x["mean_gap_cycles"]))
                              for k, x in v["auc"].items()}, width="stretch")
    st.subheader("Run the firmware now")
    try:
        from embedded.emu import run_m0plus as RM
    except Exception as ex:
        st.info(f"emulator unavailable here: {ex}")
        return
    seed = st.number_input("device seed", 0, 10 ** 6, 5, key="emb_seed")
    uniform = st.checkbox("hardened build (uniform failure codes, no early exit)", key="emb_uni")
    if st.button("Reconstruct on the emulated M0+", key="emb_run"):
        from twin import sec_helper as SH
        with st.spinner("building and running ..."):
            d, e = SH.enrolled_devices(p, _cfg(), 1, seed0=300000 + int(seed))[0]
            elf, syms, _ = RM.build(("PUFKEY_UNIFORM_FAIL",) if uniform else ())
            h, l = d.sums(64)
            r = RM.M0Plus(elf, syms).run(e["helper"], h, l, len(h))
        badge("interactive")
        st.json(dict(status=r["status"], key_matches=r["key"] == e["key"], cycles=r["cycles"],
                     instructions=r["instructions"], ms_at_125MHz=r["cycles"] / 125e3))


def _latest_validation():
    import glob
    runs = sorted(glob.glob(os.path.join(ROOT, "validation_runs", "*", "summary.json")))
    if not runs:
        return None, None
    with open(runs[-1]) as f:
        return json.load(f), os.path.basename(os.path.dirname(runs[-1]))


def tab_validation(p):
    import pandas as pd
    st.subheader("Validation status")
    v, stamp = _latest_validation()
    if v:
        badge("shipped", f"tools/validate_all.py run {stamp}")
        st.dataframe(pd.DataFrame(v["checks"])[["check", "status", "summary"]], width="stretch", hide_index=True)
    else:
        st.info("no validation run found; run python tools/validate_all.py")
    ea = load_json("evidence_audit.json")
    if ea:
        st.subheader("Evidence classes (Q1)")
        badge("shipped", shipped_meta())
        c = st.columns(len(ea["counts"]))
        for col, (k, n) in zip(c, sorted(ea["counts"].items())):
            col.metric(k, n)
        cons = ea.get("published_consistency")
        if cons:
            df = pd.DataFrame(cons["rows"])
            st.caption(f"published values reproduced by the {cons['model']} model: {cons['consistent']}/{len(df)} "
                       "(tail p >= 0.01)")
            st.dataframe(df[["quantity", "paper", "pred_median", "tail_p", "never_fitted", "consistent"]].round(3),
                         width="stretch", hide_index=True)
        with st.expander("every number and its class"):
            st.dataframe(pd.DataFrame(ea["numbers"]), width="stretch", hide_index=True)
    v9, _ = stage("v9")
    v12, _ = stage("v12")
    if v9:
        st.subheader("Bayesian diagnostics (V9, V12)")
        badge("shipped", shipped_meta())
        rows = [dict(model=k, sampler="ensemble", converged=r["converged"], steps=r.get("steps"),
                     rhat_max=round(r["rhat_max"], 3), ess_min=round(r["ess_min"]), tau_max=round(r.get("tau_max", 0)),
                     waic=round(r["waic"]["waic"], 1)) for k, r in v9["models"].items()]
        if v12:
            pt = v12["tempering"]["corr"]
            rows.append(dict(model="corr", sampler=f"parallel tempering ({len(pt['betas'])} temps)",
                             converged=pt["converged"], steps=pt["steps"], rhat_max=round(pt["rhat_rank_max"], 3),
                             ess_min=round(min(pt["ess_bulk_min"], pt["ess_tail_min"])), tau_max=round(pt["tau_max"]),
                             waic=round(pt["waic"]["waic"], 1)))
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        if v12:
            h = pt["rho_hist"]
            edges = np.linspace(-0.9, 0.9, len(h) + 1)
            st.caption("posterior of rho_HL, correlated model (parallel tempering)")
            st.bar_chart(pd.DataFrame({"draws": h}, index=[f"{(a + b) / 2:+.2f}" for a, b in zip(edges, edges[1:])]),
                         height=200)
            st.dataframe(pd.DataFrame(v12["ppc"]).T.round(2), width="stretch")
    v10, _ = stage("v10")
    if v10:
        st.subheader("Uncertainty and independent validation (V10)")
        badge("shipped", shipped_meta())
        c1, c2, c3 = st.columns(3)
        c1.metric("SBC: 90% interval coverage", f"{100*v10['sbc']['cov90_mean']:.0f}%", help="nominal 90%")
        c2.metric("unseen boards: true parameter in 90% interval", f"{100*v10['recovery']['cov90_mean']:.0f}%")
        c3.metric("emulator vs fresh boards (RMS)", f"{v10['recovery']['emulator_minus_fresh_boards']['rms']:.2f} pts")
        st.caption("SBC rank histogram (pooled over parameters; flat = calibrated)")
        st.bar_chart(pd.DataFrame({"count": v10["sbc"]["pooled_hist"]}), height=180)
        loo = {k: {b: d[b]["k_hat"] for b in d} for k, d in v10["loo"].items()}
        st.caption("PSIS Pareto k-hat per held-out block (<= 0.7 reliable)")
        st.dataframe(pd.DataFrame(loo).round(2), width="stretch")
    v11, _ = stage("v11")
    if v11:
        st.subheader("Sensitivity of conclusions to assumed physics (V11)")
        out = st.selectbox("output", list(v11["sobol"]["outputs"]), key="val_sob")
        d = v11["sobol"]["outputs"][out]
        if d["variance"] > 0:
            st.bar_chart(pd.DataFrame({k: dict(S1=v["S1"], ST=v["ST"]) for k, v in d["indices"].items()}).T, height=260)
        else:
            st.info("this output does not vary over the assumed ranges")
    n10, _ = stage("n10")
    if n10:
        st.subheader("Attack and key results across independent populations (N10)")
        badge("shipped", shipped_meta())
        rows = []
        for k, v in n10["metrics"].items():
            if "pooled" in v:
                rows.append(dict(metric=k, pooled=round(100 * v["pooled"], 2),
                                 ci95=f"{100*v['pooled_ci95'][0]:.2f}-{100*v['pooled_ci95'][1]:.2f}",
                                 per_population=", ".join(f"{100*x['rate']:.1f}" for x in v["per_seed"]),
                                 homogeneity_p=round(v["homogeneity_p"], 3)))
            else:
                rows.append(dict(metric=k, pooled=round(v["pooled_median"], 3), ci95="(median)",
                                 per_population=", ".join(f"{x:.3f}" for x in v["per_seed_median"]),
                                 homogeneity_p=round(v["homogeneity_p"], 3)))
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def main():
    st.set_page_config(page_title="GPIO PUF digital twin", layout="wide")
    st.title("Schmitt-trigger GPIO PUF: digital twin")
    if not os.path.exists(os.path.join(RESULTS, "calibration.json")):
        st.error(f"no shipped results in {RESULTS}; run python -m twin.run_all first")
        return
    st.caption(f"shipped results: {RESULTS} (read-only) -- {shipped_meta()}. Interactive runs save to {SAVE_DIR}.")
    p = params()
    tabs = st.tabs(["Digital Twin", "Calibration", "Environment", "Security", "Key Generation", "Embedded Analysis",
                    "Validation & Evidence"])
    for tab, fn in zip(tabs, (tab_twin, tab_calibration, tab_environment, tab_security, tab_keygen, tab_embedded,
                              tab_validation)):
        with tab:
            try:
                fn(p)
            except Exception as ex:                # one broken tab must not take the others down
                st.exception(ex)


if __name__ == "__main__" or st.runtime.exists():
    main()
