"""Guided dashboard: the five results the paper rests on, one question per tab.

    streamlit run dashboard/app.py            (this view)
    streamlit run dashboard/app_expert.py     (every stage, every parameter)

Each tab answers one question with one main figure and a one-line verdict.
Values come from the shipped results/ (read-only) and from numbers.json, the
same file that feeds the paper, so the dashboard and the manuscript cannot
disagree. Two controls compute something live (operating-point bit errors and
the oracle attack); nothing is ever written to results/.
"""
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import streamlit as st  # noqa: E402

RESULTS = os.path.realpath(os.environ.get("PUF_TWIN_DASHBOARD_RESULTS", os.path.join(ROOT, "results")))
VALID = os.path.join(ROOT, "validation_runs")

# colours: neutral for "as expected", one accent for "the finding", one for the twin
GREY, ACCENT, TWIN, OK = "#9aa0a6", "#c0392b", "#2b5c8a", "#1f7a4d"
CLASS = {"S": ("Structural", "independent of the twin's physics"),
         "C": ("Derived from the paper's data", "uses the published numbers and the paper's own error model"),
         "P": ("Conditional", "depends on physics no published measurement constrains")}


# ------------------------------------------------------------------ data (read-only, cached)
def safe_write(path, obj):
    """Kept for the safety test: this view never writes, and nothing may write inside results/."""
    real = os.path.realpath(path)
    if real == RESULTS or real.startswith(RESULTS + os.sep):
        raise PermissionError(f"refusing to write inside {RESULTS}: shipped results are read-only")
    os.makedirs(os.path.dirname(real), exist_ok=True)
    with open(real, "w") as f:
        json.dump(obj, f)
    return real


@st.cache_data(show_spinner=False)
def load(name, folder=None):
    p = os.path.join(folder or RESULTS, name)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        d = json.load(f)
    return d.get("data", d) if name.startswith("stage_") else d


def num(key, default="?"):
    return (load("numbers.json") or {}).get(key, default)


def verdict(text, cls):
    name, why = CLASS[cls]
    st.markdown(f"<div style='border-left:4px solid {TWIN};padding:6px 12px;margin:4px 0 12px 0;"
                f"background:rgba(43,92,138,0.06)'><b>{text}</b><br><span style='font-size:0.8rem;color:#666'>"
                f"Evidence: {name}, {why}.</span></div>", unsafe_allow_html=True)


def fig(w=6.4, h=3.2):
    f, ax = plt.subplots(figsize=(w, h), dpi=110)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="y", color="#e5e5e5", lw=0.6)
    ax.set_axisbelow(True)
    return f, ax


def show(f):
    f.tight_layout()
    st.pyplot(f, width="stretch")
    plt.close(f)


# ------------------------------------------------------------------ 1
def tab_matches():
    st.markdown("#### Does the twin reproduce what the paper published?")
    v9 = load("stage_v9.json")
    if not v9:
        st.info("V9 results not found")
        return
    flags = v9["models"][v9["best_by_waic"]]["predictive"]["flags"]
    ok = [f for f in flags if not f["flagged"]]
    bad = [f for f in flags if f["flagged"]]
    verdict(f"{len(ok)} of {len(flags)} published values are reproduced. The {len(bad)} that are not were never "
            f"used in fitting: the acceptable-CRP fractions of Figs. 9-12.", "C")
    c1, c2 = st.columns([3, 2])
    with c1:
        f, ax = fig(5.6, 3.4)
        ax.plot([0, 100], [0, 100], color="#bbb", lw=0.8, zorder=0)
        ax.scatter([x["paper"] for x in ok], [x["pred_median"] for x in ok], s=22, color=GREY,
                   label=f"reproduced ({len(ok)}; mostly fitted)")
        ax.scatter([x["paper"] for x in bad], [x["pred_median"] for x in bad], s=60, color=ACCENT,
                   label=f"not reproduced ({len(bad)}; never fitted)", zorder=3)
        for x in bad:
            ax.annotate(x["quantity"].split(" (")[0].replace("acceptable CRPs @1e-7, ", "accept. CRPs "),
                        (x["paper"], x["pred_median"]), xytext=(-150, 12), textcoords="offset points",
                        fontsize=8, color=ACCENT, arrowprops=dict(arrowstyle="-", color=ACCENT, lw=0.6))
        ax.set_xlabel("published value (%)")
        ax.set_ylabel("twin prediction, median (%)")
        ax.grid(axis="x", color="#e5e5e5", lw=0.6)
        ax.legend(frameon=False, fontsize=8, loc="upper left")
        show(f)
    with c2:
        st.markdown("**Read it like this**")
        st.markdown("Points on the diagonal agree. Grey points were mostly used to fit the twin, so their "
                    "agreement is expected and is not evidence on its own. The red points are the test: "
                    "published values the twin never saw.")
        st.markdown(f"**Model:** {v9['best_by_waic']} noise, chosen by WAIC "
                    f"({num('VNineWaicHeavy')} vs {num('VNineWaicBase')} Gaussian). Its margin is about the size of "
                    "the emulator's Monte-Carlo error, so the noise shape stays uncertain.")
        with st.expander(f"The {len(bad)} values not reproduced"):
            for x in bad:
                st.write(f"{x['quantity']}: paper {x['paper']:.0f} %, twin {x['pred_median']:.1f} %")
            st.caption("Why: see tab 3. They follow from an inconsistency inside the paper, not from the twin.")


# ------------------------------------------------------------------ 2
def tab_predicts():
    st.markdown("#### Does it predict quantities it was never fitted to?")
    vs = load("stage_vstats.json") or {}
    v5 = {k: v for k, v in (vs.get("v5") or {}).items() if not k.startswith("_")}
    level = int(100 * (vs.get("v5") or {}).get("_summary", {}).get("level", 0.9))
    inside = sum(lo_hi_inside(x) for x in v5.values())
    verdict(f"{inside} of {len(v5)} held-out published quantities fall inside the twin's {level}% band; "
            f"on unseen virtual populations the true parameters are inside the 90% interval "
            f"{num('VTenRecCovNinety')}% of the time.", "C")
    c1, c2 = st.columns([3, 2])
    with c1:
        if v5:
            names = {"uniqueness": "uniqueness", "hmin": "min-entropy", "uniformity_min": "uniformity (min board)",
                     "uniformity_max": "uniformity (max board)", "lr_raw_word": "paper's LR attack",
                     "r2_min": "temperature-law fit R²"}
            f, ax = fig(5.6, 0.45 * len(v5) + 0.9)
            for i, (k, x) in enumerate(v5.items()):
                lo, hi, med, pv = x["lo"], x["hi"], x["median"], x["paper"]
                span = (hi - lo) or 1e-9
                norm = lambda v: (v - lo) / span
                ax.plot([0, 1], [i, i], color=TWIN, lw=6, alpha=0.25, solid_capstyle="round")
                ax.plot(norm(med), i, "|", color=TWIN, ms=12, mew=2)
                ax.plot(norm(pv), i, "o", color=OK if lo_hi_inside(x) else ACCENT, ms=7)
            ax.set_yticks(range(len(v5)))
            ax.set_yticklabels([names.get(k, k) for k in v5], fontsize=8)
            ax.set_xticks([0, 0.5, 1])
            ax.set_xticklabels(["band low", "middle", "band high"], fontsize=8)
            ax.set_xlim(-0.35, 1.35)
            ax.invert_yaxis()
            ax.grid(False)
            ax.set_title(f"dot = published value; bar = twin {level}% band; tick = twin median", fontsize=8)
            show(f)
    with c2:
        st.markdown("**Checks of the inference itself**")
        a, b = st.columns(2)
        a.metric("SBC: 90% intervals cover", f"{num('VTenSBCCovNinety')} %", help="nominal 90 %")
        b.metric("Fresh boards in band", f"{num('VTenPredCov')} %", help="nominal 90 %")
        a.metric("Parameter recovery", f"{num('VTenRecCovNinety')} %", help="unseen virtual populations; nominal 90 %")
        b.metric("Sampler R-hat (tempered)", num("VTwelveRhat"), help="converged if <= 1.05")
        st.caption("The temperature-law fit matches only after rounding to the paper's two decimals. "
                   f"The published data identify noise only relative to pin mismatch (scaling all three together "
                   f"changes Table 2 by at most {num('VThreeScale')} points).")


def lo_hi_inside(x):
    if "inside" in x:
        return bool(x["inside"])
    return x["lo"] - 0.005 <= x["paper"] <= x["hi"] + 0.005


# ------------------------------------------------------------------ 3
def tab_inconsistency():
    st.markdown("#### Are the paper's own noise figures consistent?")
    nr = load("noise_ratio.json", VALID)
    verdict(f"No. Table 2 needs a noise of {num('SigTable')} ns; Figs. 9-12 need {num('SigFigs')} ns, below the "
            f"10 ns counter tick. The ratio is {num('NRatioIndepLo')}-{num('NRatioIndepHi')}x for the median board, "
            f"re-derived without the twin.", "C")
    c1, c2 = st.columns([3, 2])
    with c1:
        if nr:
            shapes = [k for k in nr if "reference" not in k]
            f, ax = fig(5.6, 3.4)
            w = 0.8 / len(shapes)
            pal = [TWIN, "#6c8ebf", "#a9bcd8"]
            for s_i, s in enumerate(shapes):
                r = nr[s]["ratio_per_board"]
                ax.bar(np.arange(len(r)) + (s_i - (len(shapes) - 1) / 2) * w, r, w * 0.92, color=pal[s_i % 3],
                       label=s.split(" ")[0].replace("student-t3", "Student-t"))
            ax.axhline(1, color=OK, lw=1.2, ls="--")
            ax.text(-0.45, 0.62, "consistent figures would give 1×", color=OK, fontsize=8, ha="left")
            ax.set_ylim(0.5, 400)
            ax.set_yscale("log")
            ax.set_xticks(range(len(r)))
            ax.set_xticklabels([f"PUF{i+1}" for i in range(len(r))])
            ax.set_ylabel("σ (Table 2) / σ (Figs. 9-12)")
            ax.legend(frameon=False, fontsize=8, loc="upper center", ncol=3, title="pin population",
                      title_fontsize=8)
            show(f)
        else:
            st.info("run python tools/verify_noise_ratio.py to produce validation_runs/noise_ratio.json")
    with c2:
        st.markdown("**Why the twin is not needed for this**")
        st.markdown("Both published quantities depend only on noise divided by the spread of the pin periods, "
                    "so the ratio follows from the paper's printed numbers and its error model "
                    "p = Φ(−|Pᵢ−Pⱼ| / (√2 σ)). The pin-distribution shape barely matters.")
        st.markdown("**Acceptable CRPs (Figs. 9-12)**")
        st.table({"": ["published", "twin, at Table 2 noise"],
                  "A = 1": [f"{num('QOneFlagLoPaper')} %", f"{num('QOneFlagLoPred')} %"],
                  "A = 1000": [f"{num('QOneFlagHiPaper')} %", f"{num('QOneFlagHiPred')} %"]})
        st.caption("One figure probably uses a different σ (e.g. of averaged periods) or a different error "
                   "model; worth asking the authors.")


# ------------------------------------------------------------------ 4
def tab_whatif(p):
    st.markdown("#### What happens away from the lab conditions?")
    n9 = load("stage_n9.json")
    verdict(f"Keys enrolled at 25 °C / 3.3 V fail in {num('NNineNominalFail')}% of sessions over the operating "
            f"range; enrolling at the four temperature-supply corners brings this to {num('NNineCornerFail')}%.", "P")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Simulated 10-year lifecycle** (shipped)")
        if n9:
            ages = list(n9["results"])
            modes = [("nominal enrolment", ACCENT), ("corner enrolment", TWIN)]
            f, ax = fig(5.0, 3.0)
            x = np.arange(len(ages))
            for i, (m, col) in enumerate(modes):
                r = [n9["results"][a][m] for a in ages]
                y = [100 * q["session_failure_rate"] for q in r]
                err = np.array([[100 * (q["session_failure_rate"] - q["session_failure_ci95"][0]) for q in r],
                                [100 * (q["session_failure_ci95"][1] - q["session_failure_rate"]) for q in r]])
                ax.bar(x + (i - 0.5) * 0.38, y, 0.36, color=col, yerr=err, capsize=2,
                       error_kw=dict(lw=0.7), label=m)
            ax.set_xticks(x)
            ax.set_xticklabels([f"aging {a}" for a in ages], fontsize=8)
            ax.set_ylabel("session failures (%)")
            ax.legend(frameon=False, fontsize=8)
            show(f)
            st.caption(f"{n9['devices']} devices, monthly sessions at random 5-65 °C / 3.0-3.6 V. Aging values "
                       "are assumed mean threshold shifts over 10 years; no aging data exist for GPIO thresholds.")
    with c2:
        st.markdown("**Try an operating point** (computed live for one twin device)")
        from scipy.special import ndtr
        from twin import calibrate as C
        from twin.physics import TwinDevice
        a, b, c = st.columns(3)
        T = a.slider("temperature (°C)", 5, 65, 65, 5, key="wi_T")
        V = b.slider("supply (V)", 3.0, 3.6, 3.0, 0.1, key="wi_V")
        A = c.select_slider("periods averaged", [1, 10, 100, 1000], 100, key="wi_A")
        d = TwinDevice(p, 7)
        sw, sd = p.noise_library[2]
        ref = np.add(*d.phases_ns())
        x = np.add(*d.phases_ns(vdd=float(V), temp_c=float(T)))
        i, j = np.triu_indices(len(ref), 1)
        s = math.sqrt(sw ** 2 / A + sd ** 2)
        gap = (x[i] - x[j]) * np.sign(ref[i] - ref[j])
        ber = 100 * float(np.mean(ndtr(-gap / (math.sqrt(2) * s))))
        noise_only = 100 * float(np.mean(ndtr(-np.abs(ref[i] - ref[j]) / (math.sqrt(2) * s))))
        m1, m2 = st.columns(2)
        m1.metric("raw bit errors vs 25 °C / 3.3 V", f"{ber:.2f} %")
        m2.metric("of which noise alone", f"{noise_only:.2f} %")
        st.caption("Raw response bits before error correction. The rest is the environment reordering pins, which "
                   "is why enrolment must see the corners. Supply and temperature sensitivities are assumptions "
                   "swept in the paper, not measurements.")


# ------------------------------------------------------------------ 5
def tab_security(p):
    st.markdown("#### Can the responses or the key be attacked?")
    verdict(f"Raw responses: yes, a ranking model predicts {num('NEightBT')}% of them. Key: an unauthenticated "
            f"helper header lets an oracle recover it in {num('NTenOracle')}% of {num('NTenDevices')} devices; "
            "a header policy or helper anchor stops every crafted-helper attack we implemented, and we claim "
            "nothing beyond those attacks.", "S")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Helper-data attacks** (key recovered / trials)")
        n5 = load("stage_n5.json")
        am = (n5 or {}).get("attack_matrix")
        if am:
            cms = list(am["python"])
            f, ax = fig(5.0, 2.8)
            y = np.arange(len(cms))
            py = [100 * am["python"][c]["oracle"]["rate"] for c in cms]
            fw = [100 * (am["firmware"].get(c, {}).get("oracle", {}).get("rate", float("nan"))) for c in cms]
            ax.barh(y - 0.19, py, 0.36, color=TWIN, label="Python reference")
            ax.barh(y + 0.19, fw, 0.36, color="#a9bcd8", label="emulated M0+ firmware")
            for yy, v in zip(y, py):
                ax.text(v + 1.5, yy - 0.19, f"{v:.0f}%", va="center", fontsize=8)
            ax.set_yticks(y)
            ax.set_yticklabels(cms, fontsize=8)
            ax.invert_yaxis()
            ax.set_xlim(0, 115)
            ax.set_xlabel("comparison-oracle key recovery (%)")
            ax.grid(axis="x", color="#e5e5e5", lw=0.6)
            ax.grid(axis="y", visible=False)
            ax.legend(frameon=False, fontsize=8, loc="lower right")
            show(f)
            st.caption(f"Uniform failure codes do not help: the oracle needs only success or failure. Median "
                       f"{num('NFiveOracleQueries')} queries per key. Zero recoveries bound the rate at "
                       f"{num('NTenAnchorUpper')}% (95%) over {num('NTenDevices')} devices.")
        cm = st.selectbox("Run the oracle attack now on a fresh device, with countermeasure",
                          ["none", "uniform codes", "header policy", "helper anchor"], key="sec_cm")
        if st.button("Run attack", key="sec_run"):
            from twin import sec_helper as SH
            rb = load("stage_robust.json")
            c = rb["robust_choice"]["config"] if rb else dict(mode=0, margin=3.0, G=5, t=1)
            cfg = dict(mode=int(c["mode"]), margin=float(c["margin"]), G=int(c["G"]), t=int(c["t"]))
            seed = int(time.time()) % 100000
            with st.spinner("enrolling and attacking ..."):
                d2, e2 = SH.enrolled_devices(p, cfg, 1, seed0=300000 + seed)[0]
                dev = SH.Device(d2, e2, **SH.COUNTERMEASURES[cm])
                key = SH.OracleAttack(dev, p.n_pins).recover_key(e2["helper"])
            okk = key is not None and key == e2["key"]
            (st.error if okk else st.success)(f"key {'RECOVERED' if okk else 'not recovered'} after "
                                              f"{dev.queries} device queries (device seed {300000 + seed})")
    with c2:
        st.markdown("**How much key is left** (conditional min-entropy per 30-pin instance)")
        n7 = load("stage_n7.json")
        if n7:
            rows = n7["entropy_table"]
            f, ax = fig(5.0, 2.8)
            lab = [r["stage"].replace("after ", "− ").replace("raw response entropy", "raw (upper bound)")
                   for r in rows]
            med = [r["median"] for r in rows]
            p10 = [r["p10"] for r in rows]
            yy = np.arange(len(rows))
            ax.barh(yy, med, 0.6, color=[GREY] * (len(rows) - 1) + [TWIN], label="median device")
            ax.plot(p10, yy, "|", color=ACCENT, ms=12, mew=2, label="10th-percentile device")
            ax.set_xlim(0, 1.15 * max(med))
            for v, y_ in zip(med, yy):
                ax.text(v + 3, y_, f"{v:.1f}", va="center", fontsize=8)
            ax.set_yticks(yy)
            ax.set_yticklabels(lab, fontsize=8)
            ax.invert_yaxis()
            ax.set_xlabel("bits")
            ax.grid(axis="y", visible=False)
            ax.legend(frameon=False, fontsize=8, loc="lower right")
            show(f)
            st.caption(f"A 128-bit key needs {num('NSevenInstMed')} (median device) to {num('NSevenInstTen')} "
                       f"(10th percentile) instances. The key generator's own estimate ({num('NSevenReported')} "
                       "bits) overstates this and is not used.")
            mh = n7.get("multi_helper")
            if mh:
                a, b = st.columns(2)
                a.metric("after one refresh, grouping kept", f"{mh['2']['keep_groups']['median']:.1f} bits")
                b.metric("after one refresh, grouping re-run", f"{mh['2']['regroup']['median']:.1f} bits")
                st.caption("A lower bound, not an attack: re-running the grouping at refresh voids the guarantee.")


# ------------------------------------------------------------------ main
def main():
    st.set_page_config(page_title="GPIO PUF digital twin: key results", layout="wide")
    st.title("Schmitt-trigger GPIO PUF: digital-twin results")
    if not os.path.exists(os.path.join(RESULTS, "calibration.json")):
        st.error(f"no shipped results in {RESULTS}; run python -m twin.run_all first")
        return
    st.caption("A twin calibrated to the published results of Grossi et al. (IEEE Access 2025). Nothing here was "
               "measured on hardware. Each tab answers one question; the expert view "
               "(dashboard/app_expert.py) has every stage and parameter.")
    k = st.columns(5)
    k[0].metric("Published values reproduced", f"{num('QOneConsistent')}/{num('QOneTotal')}")
    k[1].metric("Noise inconsistency", f"{num('NRatioIndepLo')}-{num('NRatioIndepHi')}×")
    k[2].metric("Raw-CRP attack accuracy", f"{num('NEightBT')} %")
    k[3].metric("Oracle key recovery", f"{num('NTenOracle')} % → 0 %", help="no countermeasure → header "
                "policy or helper anchor", delta_color="off")
    k[4].metric("Key entropy, median device", f"{num('NSevenFinal')} bits", help="H(K|W) per 30-pin instance")
    from twin import calibrate as C
    p, _ = C.load(os.path.join(RESULTS, "calibration.json"))
    tabs = st.tabs(["1 Matches the paper", "2 Predicts unseen data", "3 Paper inconsistency",
                    "4 Operating conditions", "5 Security & key"])
    for tab, fn in zip(tabs, (tab_matches, tab_predicts, tab_inconsistency, lambda: tab_whatif(p),
                              lambda: tab_security(p))):
        with tab:
            try:
                fn()
            except Exception as ex:                # one broken tab must not take the others down
                st.exception(ex)
    st.caption("Limits: twin-only; five boards from one study; firmware emulated (Cortex-M0+, Unicorn); supply, "
               "temperature-split and aging laws assumed; countermeasure evidence covers only the attacks implemented.")


if __name__ == "__main__" or st.runtime.exists():
    main()
