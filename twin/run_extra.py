"""Stages added after Version 2: N5-N9, CM, V9; versioning and data lineage.

Kept separate from run_all.py so the original stages and their numbers are
untouched; run_all dispatches here for the new stage names.
"""
import glob
import hashlib
import json
import math
import os

import numpy as np

from pufkit import plots

SCHEMA = 3                                     # stage-file schema version
NEW_STAGES = ["n5", "n6", "n7", "n8", "cm", "n9", "v9", "n10", "v10", "v11", "v12"]

PROF_EXTRA = {
    "smoke": dict(n5m=3, n5fw=1, n5reps=1, n5quick=True, n6quick=True, n7dev=30, n7small=4, n8dev=1, n8sizes=(50, 200),
                  n8quick=True, cmdev=1, cmquick=True, n9dev=2, n9months=24, n9aging=(0.0, 2.0), v9quick=True),
    "quick": dict(n5m=6, n5fw=2, n5reps=1, n5quick=True, n6quick=True, n7dev=100, n7small=10, n8dev=3, n8sizes=(25, 100, 400, 1600),
                  n8quick=True, cmdev=3, cmquick=True, n9dev=6, n9months=120, n9aging=(0.0, 1.0, 2.0, 5.0),
                  v9quick=True),
    "full": dict(n5m=60, n5fw=24, n5reps=2, n5quick=False, n6quick=False, n7dev=300, n7small=40, n8dev=10,
                 n8sizes=(25, 50, 100, 200, 400, 800, 1600), n8quick=False, cmdev=6, cmquick=False, n9dev=16,
                 n9months=120, n9aging=(0.0, 1.0, 2.0, 5.0), v9quick=False),
}


# ------------------------------------------------------------------ versioning
def code_hash(root):
    """SHA-256 over every source file that can change a result."""
    pats = ["twin/*.py", "pufkit/*.py", "embedded/common/*.[ch]", "embedded/emu/*.py", "embedded/emu/*.[cl]*",
            "tests/c_harness.c"]
    h = hashlib.sha256()
    for pat in pats:
        for f in sorted(glob.glob(os.path.join(root, pat))):
            if os.path.basename(f) == "run_all.py" or f.endswith("run_extra.py"):
                continue                       # reporting code does not change stage results
            h.update(os.path.relpath(f, root).encode())
            with open(f, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


CORE = ["twin/physics.py", "twin/calibrate.py", "twin/validate.py", "twin/validation_plus.py",
        "twin/experiments.py", "twin/applications.py", "twin/uq.py", "pufkit/*.py"]
EMB = ["embedded/common/*.[ch]", "embedded/emu/*.py", "embedded/emu/*.[cl]*", "tests/c_harness.c"]
DEPS = {"embedded": CORE + EMB,
        "n5": CORE + EMB + ["twin/sec_helper.py"],
        "n7": CORE + EMB + ["twin/sec_helper.py", "twin/lifecycle.py"],
        "n6": CORE + EMB + ["twin/sec_auth.py", "twin/sec_helper.py"],
        "n8": CORE + EMB + ["twin/sec_auth.py", "twin/sec_helper.py"],
        "cm": CORE + EMB + ["twin/sec_auth.py", "twin/sec_helper.py"],
        "n9": CORE + EMB + ["twin/lifecycle.py", "twin/sec_helper.py"],
        "v9": CORE + ["twin/bayes.py"],
        "n10": CORE + EMB + ["twin/sec_scale.py", "twin/sec_helper.py", "twin/sec_auth.py", "twin/lifecycle.py"],
        "v10": CORE + ["twin/bayes.py", "twin/validation_v3.py"],
        "v11": CORE + ["twin/bayes.py", "twin/validation_v3.py"],
        "v12": CORE + ["twin/bayes.py", "twin/validation_v3.py"]}


def stage_hash(root, stage):
    """SHA-256 over the source files a stage depends on (all other stages: CORE).
    Changing one experiment's module invalidates only the stages that use it."""
    h = hashlib.sha256()
    for pat in sorted(DEPS.get(stage, CORE)):
        for f in sorted(glob.glob(os.path.join(root, pat))):
            h.update(os.path.relpath(f, root).encode())
            with open(f, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


def versions():
    out = {}
    for m in ("numpy", "scipy", "matplotlib", "cryptography", "unicorn", "capstone", "sklearn"):
        try:
            out[m] = __import__(m).__version__
        except Exception:
            out[m] = None
    return out


def check_mixed(S, allow_mixed=False, root=None):
    """Refuse to report a stage whose recorded code hash differs from the current
    hash of the files it depends on (unless allowed)."""
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hs = {k: v.get("code_hash") for k, v in S.items() if v}
    stale = {k: (h, stage_hash(root, k)) for k, h in hs.items() if h != stage_hash(root, k)}
    if stale:
        msg = "stages produced by code that has since changed: " + ", ".join(
            f"{k} (recorded {a}, current {b})" for k, (a, b) in sorted(stale.items()))
        if not allow_mixed:
            raise SystemExit("[report] " + msg + "\nre-run them (python -m twin.run_all --resume), or pass --allow-mixed")
        print("[report] WARNING " + msg)
    return hs


# ------------------------------------------------------------------ stages
def run_stage(name, p, P, PX, cfg, S=None):
    if name == "n5":
        from .sec_helper import n5_audit
        return n5_audit(p, cfg, m=PX["n5m"], quick=PX["n5quick"], fw_dev=PX["n5fw"], reps=PX["n5reps"])
    if name == "n6":
        from .sec_auth import n6_threats
        return n6_threats(p, cfg, quick=PX["n6quick"])
    if name == "n7":
        from .sec_helper import n7_leakage
        return n7_leakage(p, cfg, n_dev=PX["n7dev"], small_n_dev=PX["n7small"], quick=PX["v9quick"])
    if name == "n8":
        from .sec_auth import n8_benchmark
        return n8_benchmark(p, n_dev=PX["n8dev"], sizes=PX["n8sizes"], quick=PX["n8quick"])
    if name == "cm":
        from .sec_auth import cm_evaluate
        return cm_evaluate(p, n_dev=PX["cmdev"], quick=PX["cmquick"])
    if name == "n9":
        from .lifecycle import n9_lifecycle
        return n9_lifecycle(p, cfg, aging_mV=PX["n9aging"], n_dev=PX["n9dev"], months=PX["n9months"], quick=PX["v9quick"])
    if name == "v9":
        from .bayes import v9_bayes
        return v9_bayes(p, cfg, quick=PX["v9quick"])
    if name == "n10":
        from .sec_scale import n10_large_scale
        return n10_large_scale(p, cfg, quick=PX["v9quick"])
    if name in ("v10", "v11", "v12"):
        from . import validation_v3 as V3
        v9 = (S or {}).get("v9")
        if not v9:
            raise SystemExit(f"[{name}] needs stage v9")
        fn = dict(v10=V3.v10_validation, v11=V3.v11_identifiability, v12=V3.v12_bayes)[name]
        return fn(p, v9["data"], quick=PX["v9quick"])
    raise KeyError(name)


# ------------------------------------------------------------------ report
def _ci(r):
    f = lambda v: f"{100*v:.1f}" if v == 0 or v >= 0.001 else f"{100*v:.2g}"
    return f"{f(r['success'])}% [{f(r['ci95'][0])}, {f(r['ci95'][1])}]"


def report_extra(S, N, OUT, tex_table):
    """Adds sections 8-14 to REPORT.md, macros to numbers, tables_extra.tex and figures."""
    L, tex = [], []
    w = L.append
    have = lambda k: k in S and S[k] is not None
    w("")
    w("## 8. Helper-data security audit (N5) [S]")
    if have("n5"):
        n5 = S["n5"]["data"]
        N.src = "n5"
        md, sb = n5["modification"], n5["substitution"]
        N("NFiveFlips", str(md["flips"]), "{}")
        N("NFiveFlipFAR", str(md["accepted_other_key"]), "{}")
        N("NFiveSubst", str(sb["attempts"]), "{}")
        N("NFiveSubstAcc", str(sb["accepted"]), "{}")
        w(f"* modification: {md['flips']} single-bit flips of genuine helpers; rejected {md['rejected']}, accepted with "
          f"the original key {md['accepted_same_key']}, accepted with another key {md['accepted_other_key']} "
          f"(FAR 95% CI upper {100*md['far_ci95'][1]:.2f}%)")
        w(f"* substitution: device B with device A's helper, {sb['attempts']} attempts, accepted {sb['accepted']}, "
          f"victim key reproduced {sb['victim_key_reproduced']} (status counts {sb['status_counts']})")
        am = n5["attack_matrix"]
        w(f"* the SAME crafted-helper attacks against each countermeasure, on the Python reference "
          f"({am['devices_python']} devices x {am['reps']} repetitions) and on the emulated Cortex-M0+ firmware built "
          f"with the matching option ({am['devices_firmware']} devices x {am['reps']} repetitions; same devices, "
          "same attack code). Comparison oracle: crafted 2-bit helpers, only success/failure observed. Forced key: an "
          "L = 0 helper whose key the attacker computes offline. Genuine: the enrolled helper still works.")
        w("")
        w("  | Countermeasure | Oracle key recovery: Python | Oracle: firmware | Forced key: Python | Forced key: firmware "
          "| Genuine helper works (firmware) | Crafted queries reaching the decoder (firmware) |")
        w("  |---|---|---|---|---|---|---|")
        fmt = lambda r: f"{r['k']}/{r['n']} ({100*r['rate']:.0f}%, CI {100*r['ci95'][0]:.1f}-{100*r['ci95'][1]:.1f}%)"
        mrows = []
        for cm in am["python"]:
            py, fw = am["python"][cm], am["firmware"].get(cm, {})
            if "oracle" not in fw:
                fw = dict(oracle=None)
            cells = [cm, fmt(py["oracle"]), fmt(fw["oracle"]) if fw["oracle"] else "skipped", fmt(py["forced"]),
                     fmt(fw["forced"]) if fw["oracle"] else "-", fmt(fw["genuine"]) if fw["oracle"] else "-",
                     f"{fw.get('crafted_queries_reaching_decoder')}/{fw.get('crafted_queries_total')}" if fw["oracle"] else "-"]
            w("  | " + " | ".join(cells) + " |")
            mrows.append([cm, cells[1].split(" (")[0], cells[2].split(" (")[0], cells[3].split(" (")[0],
                          cells[4].split(" (")[0], cells[6]])
        w("")
        w("  * why the two countermeasure groups differ: uniform failure codes hide WHICH failure occurred and how long "
          "it took, but the oracle needs only success versus failure, so it still works (Python and firmware agree). A "
          "header policy rejects every helper whose header bytes differ from the enrolled ones, and an anchor rejects "
          "every helper whose hash differs; each crafted helper changes the header (G, m, t, mode, beta, L), so it is "
          "rejected before decoding. The zero counts are therefore structural (no crafted query reaches the decoder); "
          "the trials confirm the implementation, and the Clopper-Pearson upper bounds only reflect the trial count. "
          "Attacks that keep the genuine header (bit flips of s or of the tag) are covered by the modification test "
          "above and by the tag")
        w("  * the version 2 report compared the Python policy/anchor results with a firmware run that had only uniform "
          "codes; the firmware now implements the policy (PUFKEY_HEADER_POLICY) and the anchor (PUFKEY_ANCHOR) too: " +
          ", ".join(f"{cm} {v['text_bytes']} B" for cm, v in am["firmware"].items() if "text_bytes" in v))
        N("NFiveOracleNone", 100 * am["python"]["none"]["oracle"]["rate"], "{:.0f}")
        N("NFiveOracleUniform", 100 * am["python"]["uniform codes"]["oracle"]["rate"], "{:.0f}")
        N("NFiveOraclePolicy", 100 * am["python"]["header policy"]["oracle"]["rate"], "{:.0f}")
        N("NFiveOracleAnchor", 100 * am["python"]["helper anchor"]["oracle"]["rate"], "{:.0f}")
        N("NFiveOracleQueries", am["python"]["none"]["queries_median"], "{:.0f}")
        N("NFiveMatrixTrials", am["python"]["none"]["oracle"]["n"], "{}")
        N("NFiveFirmwareTrials", am["firmware"].get("none", {}).get("oracle", {}).get("n", 0), "{}")
        N("NFiveFirmwareOracle", am["firmware"].get("none", {}).get("oracle", {}).get("k", 0), "{}")
        N("NFivePythonOracle", am["python"]["none"]["oracle"]["k"], "{}")
        N("NFiveCraftedTotal", am["firmware"].get("header policy", {}).get("crafted_queries_total", 0), "{}")
        w("* replay of a superseded helper (key rollback):")
        for k, r in n5["replay"].items():
            w(f"  * {k}: {100*r['rate']:.0f}% (n={r['n']})")
        mf = n5["malformed"]
        w(f"* malformed helpers ({mf['cases']} fuzz cases): Python exceptions {mf['python']['exceptions']}, accepted "
          f"{mf['python']['accepted_malformed']}; native C under ASan/UBSan: " +
          "; ".join(f"{k}: {v.get('crashes_or_sanitizer_reports')} crashes, {v.get('accepted')} accepted"
                    for k, v in mf["c_sanitized"].items() if isinstance(v, dict)) +
          f"; emulated M0+: {mf['m0plus'].get('memory_faults')} memory faults, {mf['m0plus'].get('accepted')} accepted "
          f"of {mf['m0plus'].get('executed')}")
        w("  * the fuzzer found that the Python reference raised an unhandled exception on an invalid BCH parameter "
          "(m outside 5..8); fixed to reject as the firmware does")
        w("  * the adversarial tests found that both implementations accepted a genuine helper with trailing bytes "
          "appended (same key, so no key leak, but a non-canonical encoding that defeats byte-equality checks); both "
          "now require the exact length")
        tm = n5["timing"]
        for build, v in tm.items():
            if isinstance(v, dict) and "cycles" in v:
                w(f"* timing, {build} firmware ({v['text_bytes']} B): " +
                  ", ".join(f"{k} {x['mean']:.0f}" for k, x in v["cycles"].items() if x["mean"]) + " cycles; " +
                  "; ".join(f"{k}: separability {x['separability']:.2f}, gap {x['mean_gap_cycles']:.0f} cycles"
                            for k, x in v["auc"].items()))
        if "splicing" in n5:
            w("* cross-device splicing (device B given a helper assembled from parts of A's and B's helpers): " +
              "; ".join(f"{k}: {v['accepted']}/{v['attempts']} accepted (CI upper {100*v['ci95'][1]:.2f}%)"
                        for k, v in n5["splicing"].items()))
        if "status_channel" in n5:
            w("* failure-status side channel (header kept, each syndrome bit flipped, tag left stale): " +
              "; ".join(f"{k}: {v['queries']} queries, statuses {v['statuses']}, mutual information with the secret bit "
                        f"{v['mi_bits_per_query']:.4f} bits/query (permutation 95% null {v['mi_null_95']:.4f}; "
                        f"{'LEAK' if v['leak_detected'] else 'no leak detected'})" for k, v in n5["status_channel"].items()))
        w("* entropy: see the single entropy table in section 10 (the key generator's own estimates are listed there "
          "separately and are not used for any claim)")
        tex.append(tex_table("Helper-data attacks (N5): identical crafted-helper attacks on the Python reference and "
                             "the emulated M0+ firmware built with each countermeasure (successes/trials).", "tab:n5",
                             ["Countermeasure", "Oracle (Python)", "Oracle (firmware)", "Forced key (Python)",
                              "Forced key (firmware)", "Crafted queries decoded"], mrows, star=True))
    w("")
    w("## 9. Authentication threats (N6) [S]")
    if have("n6"):
        n6 = S["n6"]["data"]
        N.src = "n6"
        w("These are simulations of protocol runs against a defined attacker, not a security proof: they show the "
          "protocol logic and its implementation behave as intended under the attacks listed, and they measure how "
          "failures of nonce generation, counters and state break it. The security of the key-based scheme still rests "
          "on the standard assumptions about HKDF, HMAC-SHA-256 and AES-GCM, which these runs do not test. A zero count "
          "bounds a rate only to about 3/trials; where the true rate is far smaller, the analytic value is the claim.")
        w("")
        w("Key-based scheme (HKDF/HMAC mutual authentication + AES-GCM telemetry):")
        for k, v in n6["key_based"].items():
            if isinstance(v, dict) and "success" in v:
                w(f"* {k}: {_ci(v)}")
            elif isinstance(v, dict) and "reuse_per_session" in v:
                w(f"* {k}: nonce reuse in {100*v['reuse_per_session']:.1f}% of sessions; plaintext recovered "
                  f"{_ci(v['plaintext_recovered'])}")
            elif isinstance(v, dict) and "next_session_success" in v:
                w(f"* {k}: duplicate/stale telemetry accepted {v['duplicate_or_stale_accepted']}; next session succeeds "
                  f"{_ci(v['next_session_success'])}")
        w(f"* physical clone (other board + victim's helper): {_ci(n6['key_based_physical_clone'])}")
        pr = n6.get("protocol")
        if pr:
            w("")
            w("Further protocol attacks (real HMAC / AES-GCM code):")
            for k, v in pr.items():
                if isinstance(v, dict) and "success" in v:
                    w(f"* {k}: {_ci(v)}" + (f" (analytic {v['analytic']:.1e})" if "analytic" in v else "") +
                      (f" -- {v['note']}" if "note" in v else ""))
            w("* desynchronisation (telemetry lost or delivered late; strict monotonic counter):")
            w("")
            w("  | Loss | Reorder | On-time accepted | Genuine late messages rejected | Longest rejection run | Authentication afterwards |")
            w("  |---|---|---|---|---|---|")
            for k, v in pr["desynchronisation"].items():
                lo, ro = k.replace("loss ", "").split(", reorder ")
                w(f"  | {lo} | {ro} | {100*v['on_time_accepted']:.1f}% | {v['genuine_rejected']} | {v['longest_rejection_run']} "
                  f"| {100*v['authentication_after']:.0f}% |")
            w("")
            rb_ = pr["device counter rollback after NVM wipe"]
            w(f"* device counter rollback after an NVM wipe: {rb_['messages_rejected']} genuine messages rejected after "
              f"{rb_['before_reset']} accepted ones -- {rb_['note']}")
        nz = n6.get("nonces")
        if nz:
            w("")
            w("Server nonce size and generation (replay of a recorded device answer):")
            w("")
            w("| Nonce | Recorded sessions | Analytic P(replay) per attempt | Simulated | 95% CI | Trials | Expected attempts |")
            w("|---|---|---|---|---|---|---|")
            for k, v in nz["replay"].items():
                bits, rec = k.split(", ")
                w(f"| {bits} | {rec.split()[0]} | {v['analytic']:.3g} | {v['simulated']:.3g} | {v['ci95'][0]:.2g}-{v['ci95'][1]:.2g} "
                  f"| {v['trials']:,} | {v['expected_attempts']:.3g} |")
            w("")
            w("Simulated hits were confirmed end-to-end (the replayed answer passes HMAC verification). Nonce collisions "
              "within the server's own sessions (birthday bound):")
            w("")
            w("| Nonce | Sessions | Analytic P(any repeat) | Simulated (lifetimes) |")
            w("|---|---|---|---|")
            for k, v in nz["collision"].items():
                bits, sess = k.split(", ")
                sim = v["simulated"]
                w(f"| {bits} | {sess.split()[0]} | {v['analytic']:.3g} | " +
                  (f"{sim['rate']:.3g} [{sim['ci95'][0]:.2g}, {sim['ci95'][1]:.2g}] ({sim['lifetimes']})" if sim else "-") + " |")
            w("")
            for grp in ("predictable", "reused"):
                for k, v in nz[grp].items():
                    w(f"* {grp}: {k}: {_ci(v)}")
            w("* reading: replay probability per attempt is about R/2^b, so an attacker who can make many attempts "
              "breaks small nonces regardless of how many trials show zero; 16-bit nonces fall after ~2^16/R attempts. "
              "Use 128-bit random nonces from a properly seeded generator; counters or re-seeded generators make the "
              "nonce predictable or repeated and replay then succeeds every time")
            N("NSixReplaySixteen", nz["replay"]["16-bit, 20 recorded"]["analytic"], "{:.1e}")
        rc = n6["raw_crp"]
        w(f"Raw-CRP scheme (tau = {rc['tau']} of 128 bits for FRR {100*rc['frr_target']:.0f}%):")
        for att, d in rc["results"].items():
            w(f"* {att}: " + ", ".join(f"after {q} session(s) {_ci(r)}" for q, r in d.items()))
        kb = n6["key_based"]
        N("NSixTelemetryNaive", 100 * kb["replay telemetry, server ignores counter"]["success"], "{:.0f}")
        N("NSixTelemetryChecked", 100 * kb["replay telemetry, server checks counter"]["success"], "{:.0f}")
        bt = rc["results"]["Bradley-Terry clone"]
        N("NSixBTOne", 100 * bt[sorted(bt, key=int)[0]]["success"], "{:.0f}")
    w("")
    w("## 10. Conditional entropy and leakage, H_min(K | W) (N7) [P]")
    if have("n7"):
        n7 = S["n7"]["data"]
        N.src = "n7"
        fin = n7["final_Hmin_K_given_W_bits"]
        w("The single authoritative entropy table. Every row is computed per device on the same "
          f"{n7['devices']} enrolled devices and summarised over devices. Use these values; do not mix them with the "
          "key generator's own estimates below.")
        w("")
        w("| # | Stage | Definition | Median device (bits) | 10th-percentile device (bits) |")
        w("|---|---|---|---|---|")
        stages = []
        for i, r in enumerate(n7["entropy_table"], 1):
            w(f"| {i} | {r['stage']} | {r['definition']} | {r['median']:.1f} | {r['p10']:.1f} |")
            stages.append((r["stage"], r["median"]))
        w(f"| {len(stages)+1} | **final conservative conditional key entropy** | {n7['entropy_conservative_definition']} | "
          f"- | **{n7['entropy_conservative_bits']:.1f}** |")
        w("")
        ke = n7["keygen_estimates"]
        w(f"* key generator's own estimates on the same devices (median; NOT used for claims): naive ordering "
          f"{ke['naive_ordering_bits']['median']:.1f}, h2-adjusted {ke['h2_adjusted_bits']['median']:.1f}, residual after "
          f"BCH {ke['residual_after_bch_bits']['median']:.1f} bits. The h2 adjustment assumes feature B adds "
          "h2(pair agreement) bits per bit, which overstates it: B adds only "
          f"{n7['feature_B_given_A_hmin_bits']:.2f} bits given A. (Earlier drafts quoted 30.9 bits: the same residual "
          "estimate on the 12 N5 devices. It is superseded by this table.)")
        w(f"* the Lehmer encoding length L = {n7['lehmer_bits_L']:.1f} bits is a bit count, not an entropy")
        mh = n7.get("multi_helper")
        if mh:
            w("")
            w(f"Entropy after ALL helpers a device publishes in its life ({mh['devices']} devices; refreshes as in the "
              "N9 lifecycle: current session as nominal, three recent sessions as stress, random 5-65 C / 3.0-3.6 V). Both "
              "columns are conservative lower bounds on H_min(K | W_1..W_k):")
            w("")
            w("| Helpers published | Grouping unchanged | Refresh re-runs grouping: median / p10 (bits) | Refresh keeps the enrolled grouping: median / p10 (bits) |")
            w("|---|---|---|---|")
            for k in mh["k"]:
                v = mh[str(k)]
                w(f"| {k} | {100*v['grouping_unchanged_fraction']:.0f}% | {v['regroup']['median']:.1f} / {v['regroup']['p10']:.1f} "
                  f"| {v['keep_groups']['median']:.1f} / {v['keep_groups']['p10']:.1f} |")
            w("")
            w("* re-grouping bound: every pin pair that is not in the same group in EVERY published helper is charged as "
              "disclosed (common refinement), plus n - k bits per new syndrome. Keep-grouping bound: each extra syndrome on "
              "the same grouping and code reveals only the error pattern w_i xor w_1 (linear code), charged at log2 of the "
              "number of patterns of weight <= t. These are bounds, not attacks: 0 bits means no guarantee remains, not "
              "that the key has been recovered. Boyen (CCS 2004) showed the code-offset construction with a linear code "
              "to be reusable in his outsider model, so the keep-grouping charge is conservative; the re-grouping case "
              "changes the encoded string itself and is outside that result (docs/RELATED_WORK.md)")
            w("* consequence for N9: the current refresh re-runs grouping and publishes a new helper each time, which "
              "voids the entropy guarantee after the first refresh. A refresh should keep the enrolled grouping, rotate "
              "the key through the server epoch, or use a reusable fuzzy-extractor construction")
            N("NSevenMultiRegroupTwo", mh["2"]["regroup"]["median"])
            N("NSevenMultiKeepTwo", mh["2"]["keep_groups"]["median"])
        stages.append(("final conservative (p10 device)", n7["entropy_conservative_bits"]))
        si = n7["small_instance_attack"]
        if si.get("rows"):
            w(f"* exact offline attack on an enumerable instance (N={si['N']}, G={si['G']}, BCH m={si['m']}, t={si['t']}; "
              f"{si['devices']} devices): median log2 guesswork {si['median_log2_guesswork_scored']:.1f} bits with "
              f"t_H/t_L agreement scoring, {si['median_log2_guesswork_validity_only']:.1f} with validity pruning only; "
              f"key generator's residual {si['median_keygen_residual']:.1f}; naive bound {si['median_bound_naive']:.1f}")
            N("NSevenGuessScored", si["median_log2_guesswork_scored"])
            N("NSevenGuessValid", si["median_log2_guesswork_validity_only"])
        N("NSevenFinal", fin["median"])
        N("NSevenFinalTen", fin["p10"])
        N("NSevenConservative", n7["entropy_conservative_bits"])
        N("NSevenReported", n7["keygen_reported_residual_bits"])
        N("NSevenBgivenA", n7["feature_B_given_A_hmin_bits"], "{:.2f}")
        import math as _m
        N("NSevenInstMed", _m.ceil(128 / fin["median"]), "{}")
        N("NSevenInstTen", _m.ceil(128 / fin["p10"]), "{}")
        tex.append(tex_table("Conditional key entropy $H_\\infty(K\\mid W)$ per 30-pin instance (N7), "
                             "same enrolled devices at every stage; bits.", "tab:n7",
                             ["Stage", "Median dev.", "p10 dev."], _n7_rows(n7)))
        _waterfall(OUT, stages)
    w("")
    w("## 11. Unified modelling-attack benchmark (N8) [S]")
    if have("n8"):
        n8 = S["n8"]["data"]
        N.src = "n8"
        big = str(max(int(n) for n in n8["sizes"]))
        rows = []
        for name, byA in n8["aggregate"].items():
            for A, curve in byA.items():
                c = curve.get(big)
                if c:
                    need = n8["crps_needed"][name][A]
                    rows.append([name, A, f"{100*c['acc']['mean']:.1f}", f"{100*c['bal_acc']['mean']:.1f}",
                                 f"{c['auc']['mean']:.3f}", f"{100*c['acc_env']['mean']:.1f}",
                                 str(need["0.9"]), str(need["0.95"]), f"{1000*c['fit_s']['mean']:.1f}",
                                 f"{1000*c['predict_s']['mean']:.2f}"])
                    lo, hi = c['acc']['ci95']
                    ci = f" (95% CI {100*lo:.1f}-{100*hi:.1f})" if np.isfinite(lo) and np.isfinite(hi) else " (one device; no CI)"
                    w(f"* {name}, A={A}, {big} CRPs: acc {100*c['acc']['mean']:.1f}%{ci}, balanced {100*c['bal_acc']['mean']:.1f}%, "
                      f"AUC {c['auc']['mean']:.3f}, at 65 degC/3.0 V {100*c['acc_env']['mean']:.1f}%; CRPs for 90/95%: "
                      f"{need['0.9']}/{need['0.95']}; fit {1000*c['fit_s']['mean']:.1f} ms")
        btc = n8["aggregate"]["Bradley-Terry (LR on e_i - e_j)"]["1"][big]
        lrc = n8["aggregate"]["LR on raw challenge word (paper)"]["1"][big]
        N("NEightBT", 100 * btc["acc"]["mean"])
        N("NEightLR", 100 * lrc["acc"]["mean"])
        N("NEightSize", big, "{}")
        for r, v in n8["adaptive"].items():
            w(f"* adaptive comparison attack (merge sort, {r} vote(s) per query): {v['queries']:.0f} queries, acc "
              f"{100*v['acc']:.1f}%, at 65 degC/3.0 V {100*v['acc_env']:.1f}%")
        tex.append(tex_table(f"Unified attack benchmark (N8): same train/test CRPs; {big} training CRPs; test on "
                             "unseen pairs.", "tab:n8",
                             ["Model", "A", "Acc %", "Bal. acc %", "AUC", "Acc @65C/3.0V %", "CRPs 90%", "CRPs 95%",
                              "fit ms", "pred ms"], rows, star=True))
        _n8_fig(OUT, n8)
    w("")
    w("## 12. Countermeasures: security AND reliability (CM)")
    if have("cm"):
        cm = S["cm"]["data"]
        N.src = "cm"
        rows = []
        for name, v in cm.items():
            acc = v.get("attack_acc")
            accs = ", ".join(f"{q} bits: {100*a:.1f}%" for q, a in acc.items()) if isinstance(acc, dict) else \
                (f"{100*v['attack_acc_last_session']:.1f}% on the last of {v['lifetime_sessions']} sessions"
                 if "attack_acc_last_session" in v else "-")
            ber = f"{100*v['ber_noise']:.1f}% / " + (f"{100*v['ber_env']:.1f}%" if v.get("ber_env") is not None else "-") \
                if v.get("ber_noise") is not None else "-"
            w(f"* {name}: best attack ({v['attack']}) {accs}; BER noise/environment {ber}; forgery probability "
              f"{v.get('forgery_after_q_bits', float('nan')):.3g}; usable: {'yes' if v.get('usable') else 'no'}")
            rows.append([name, v["attack"], accs, ber, f"{v.get('forgery_after_q_bits', float('nan')):.2g}",
                         "yes" if v.get("usable") else "no"])
        N("CMUsable", sum(bool(v.get("usable")) for v in cm.values()), "{}")
        N("CMSchemes", len(cm), "{}")
        tex.append(tex_table("Countermeasures (CM): best attack, reliability and authentication forgery.", "tab:cm",
                             ["Scheme", "Best attack", "Attack accuracy", "BER noise / env.", "Forgery", "Usable"],
                             rows, star=True, widths=(0.17, 0.17, 0.25, 0.13, 0.1, 0.07)))
    w("")
    w("## 13. Key lifecycle (N9) [P]")
    if have("n9"):
        n9 = S["n9"]["data"]
        N.src = "n9"
        rows = []
        for ag, d in n9["results"].items():
            for sch, r in d.items():
                ov = n9["overhead"].get(sch, {}) if isinstance(n9["overhead"], dict) else {}
                ent = n9["entropy_median_device"].get(sch)
                rows.append([ag, sch, f"{100*r['session_failure_rate']:.2f}", f"{100*r['key_lost_within_10y']:.0f}",
                             f"{r['refreshes_per_year']:.2f}", f"{r['factory_reenrolments_per_device']:.2f}",
                             f"{ent:.1f}" if ent else "-", str(r["helper_bytes"]),
                             f"{ov.get('ms_at_125MHz', float('nan')):.2f}" if ov else "-"])
                w(f"* aging {ag}, {sch}: session failures {100*r['session_failure_rate']:.2f}% (95% CI "
                  f"{100*r['session_failure_ci95'][0]:.2f}-{100*r['session_failure_ci95'][1]:.2f}), key lost within 10 y "
                  f"{100*r['key_lost_within_10y']:.0f}%, refreshes/year {r['refreshes_per_year']:.2f}, factory "
                  f"re-enrolments/device {r['factory_reenrolments_per_device']:.2f}; superseded helpers replayed: device "
                  f"reproduced the old key {r['old_key_reproduced_by_device']}/{r['old_helpers']}, server accepted "
                  f"{r['old_key_accepted_by_server']}")
        w("* note: an in-field refresh re-enrols from the current session and the recent sessions only, without the "
          "lab temperature/supply corners, so the refreshed helper is less robust than a corner-enrolled one; refresh "
          "therefore costs reliability at low aging and pays off only when aging is large. Superseded helpers still "
          "reproduce the old key on the device: rollback is stopped by the server's epoch revocation, not by the device")
        a0 = next(iter(n9["results"]))
        N("NNineNominalFail", 100 * n9["results"][a0]["nominal enrolment"]["session_failure_rate"])
        N("NNineCornerFail", 100 * n9["results"][a0]["corner enrolment"]["session_failure_rate"])
        tex.append(tex_table(f"Key lifecycle (N9): {n9['devices']} devices, monthly sessions for {n9['months']//12} years "
                             "at random 5--65\\,$^\\circ$C / 3.0--3.6\\,V.", "tab:n9",
                             ["Aging (10 y)", "Scheme", "Session fail %", "Key lost %", "Refresh/yr", "Factory re-enrol",
                              "Bits (median dev.)", "Helper B", "Reconstruct ms"], rows, star=True))
        _n9_fig(OUT, n9)
    w("")
    w("## 14. Bayesian calibration, model comparison and discrepancy (V9) [C]")
    if have("v9"):
        v9 = S["v9"]["data"]
        N.src = "v9"
        rows = []
        for kind, r in v9["models"].items():
            rows.append([kind, f"{r['waic']['waic']:.1f}", f"{r['waic']['p_waic']:.1f}",
                         f"{r['heldout_A_ge_100']['elpd']:.1f}", f"{r['heldout_PUF5']['elpd']:.1f}",
                         f"{r.get('tau_max', float('nan')):.0f}", f"{r.get('ess_min', float('nan')):.0f}",
                         "yes" if r.get("converged") else "no"])
            w(f"* model {kind}: WAIC {r['waic']['waic']:.1f} (p_waic {r['waic']['p_waic']:.1f}); held-out ELPD: "
              f"A>=100 {r['heldout_A_ge_100']['elpd']:.1f}, PUF#5 {r['heldout_PUF5']['elpd']:.1f}; R-hat max "
              f"{r['rhat_max']:.2f} (walker-split; pessimistic for ensembles); {r.get('steps', '?')} steps "
              f"({r.get('burn', '?')} burn-in); autocorrelation time "
              f"{r.get('tau_max', float('nan')):.0f} steps, min ESS {r.get('ess_min', float('nan')):.0f}; "
              f"acceptance {r['acceptance']:.2f}" +
              ("" if r.get("converged") else " -- NOT CONVERGED under the rule below: treat this model's numbers as "
               "exploratory"))
            ph = r["summary"]["physical"]
            w("  * posterior: " + "; ".join(f"{k} {v['median']:.3g} [{v['ci95'][0]:.3g}, {v['ci95'][1]:.3g}]"
                                             for k, v in ph.items()))
            fl = [f for f in r["predictive"]["flags"] if f["flagged"]]
            w(f"  * discrepancy flags (published value outside the posterior predictive, tail p < 0.01): "
              f"{len(fl)} -- " + "; ".join(f"{f['quantity']} (paper {f['paper']}, predicted {f['pred_median']:.2f})"
                                           for f in fl))
            sen = r["sensitivity"]
            w("  * conclusions under this model (median [5%, 95%] over posterior draws): " +
              "; ".join(f"{k} {v['median']:.3g} [{v['q05']:.3g}, {v['q95']:.3g}]" for k, v in sen.items() if v.get("n")))
        st_ = v9.get("status", "exploratory")
        rule = v9.get("rule", {})
        w(f"* convergence rule (all must hold): walker-split R-hat <= {rule.get('rhat_max')}, minimum ESS >= "
          f"{rule.get('ess_min')}, post-burn-in length >= {rule.get('tau_mult')} autocorrelation times; chains are "
          "extended automatically until the rule holds (cap 48,000 steps)")
        for kind, r in v9["models"].items():
            sp = r.get("slowest_params", {})
            hf = r.get("heldout_fits", [])
            w(f"* {kind}: {'converged' if r['converged'] else 'NOT converged'} after {r.get('steps')} steps; slowest "
              "parameters " + ", ".join(f"{k} (tau {v['tau']:.0f}, R-hat {v['rhat']:.2f})" for k, v in sp.items()) +
              ("; held-out fits " + ", ".join("converged" if h["converged"] else f"not converged (R-hat {h['rhat_max']:.2f})"
                                               for h in hf) if hf else ""))
        w("* mixing diagnosis: the slow directions are the per-board white-noise and drift scales (sigma_w, sigma_d), "
          "which trade off against each other along each board's steadiness curve, together with the shared sigma_v "
          "scale. Reparameterising to sigma/x did not reduce the autocorrelation time, so the fix is longer chains")
        ok_m = [k for k, r in v9["models"].items() if r["converged"]]
        bad_m = [k for k in v9["models"] if k not in ok_m]
        if "corr" in bad_m and "z_rho" in v9["models"]["corr"]["names"]:
            r = v9["models"]["corr"]
            D = np.array(r["draws"])
            rho = 0.9 * np.tanh(D[:, r["names"].index("z_rho")])
            lo, hi = float(np.mean(rho < 0.4)), float(np.mean(rho >= 0.4))
            pt = ((S.get("v12") or {}).get("data") or {}).get("tempering", {}).get("corr")
            if pt and pt.get("converged"):
                mw = pt["rho_mode_weights"]
                w(f"* why the correlated model did not converge here: its ensemble walkers split between two rho_HL "
                  f"modes ({100*lo:.0f}% of draws below 0.4, {100*hi:.0f}% above) and rarely crossed. Parallel tempering "
                  f"(section 18) converges and puts {100*mw['below_0_4']:.0f}% of the posterior below 0.4 and "
                  f"{100*mw['above_0_4']:.0f}% above: the second mode is real but small, and the even split above was a "
                  "sampler artefact (corrected from Version 3.1, which called it a property of the data)")
            else:
                w(f"* why the correlated model does not converge: its ensemble walkers split between two rho_HL modes "
                  f"({100*lo:.0f}% of draws below 0.4, {100*hi:.0f}% above) and rarely cross; see section 18")
        pt = ((S.get("v12") or {}).get("data") or {}).get("tempering", {}).get("corr")
        fixed = [k for k in bad_m if k == "corr" and pt and pt.get("converged")]
        w(f"* STATUS: posterior **validated** (rule met) for {', '.join(ok_m) or 'no model'}" +
          (f"; the correlated model is validated by parallel tempering instead (section 18; WAIC "
           f"{pt['waic']['waic']:.1f})" if fixed else "") +
          (f"; **exploratory** for {', '.join(k for k in bad_m if k not in fixed)}" if set(bad_m) - set(fixed) else "") +
          ". The WAIC comparison below uses the ensemble-converged models")
        hb = [f"{k} ({['A>=100', 'PUF#5'][i]})" for k, r in v9["models"].items() for i, h in
              enumerate(r.get("heldout_fits", [])) if not h["converged"]]
        if hb:
            w("* held-out fits that did not meet the rule (their ELPD is provisional): " + ", ".join(hb))
        try:
            import glob as _g
            vs = sorted(_g.glob(os.path.join(os.path.dirname(OUT), "validation_runs", "*", "summary.json")))
            det = None
            for f_ in reversed(vs):
                dd = json.load(open(f_)).get("detail", {}).get("3b conclusion convergence (bigger simulations)")
                if dd and "waic80" in dd:
                    det = dd
                    break
            if det:
                w("* emulator sensitivity (tools/validate_all.py check 3b): re-scored with an emulator twice the size "
                  "(80 devices), WAIC becomes " + ", ".join(f"{k} {v:.1f}" for k, v in sorted(det["waic80"].items(),
                                                                                           key=lambda kv: kv[1])) +
                  "; the ranking and every published-value verdict are unchanged, but the heavy model's margin shrinks "
                  "(part of its advantage is fitted to the particular 40-device gap set). Cell-level Monte-Carlo error "
                  f"of the emulator: up to {det['cell_change']['c40_80']:.2f} points")
        except Exception:
            pass
        w(f"* best model by WAIC among converged models: {v9['best_by_waic']} (WAIC: " +
          ", ".join(f"{k} {v9['models'][k]['waic']['waic']:.1f}" for k in ok_m) + ")")
        N("VNineBest", v9["best_by_waic"], "{}")
        N("VNineWaicHeavy", v9["models"]["heavy"]["waic"]["waic"])
        N("VNineWaicBase", v9["models"]["base"]["waic"]["waic"])
        N("VNineWaicWhite", v9["models"]["white"]["waic"]["waic"])
        tex.append(tex_table("Bayesian model comparison (V9). Lower WAIC is better; higher held-out ELPD is better.",
                             "tab:v9", ["Model", "WAIC", "p_WAIC", "ELPD A>=100", "ELPD PUF5", "tau", "min ESS", "Conv."],
                             rows))
        _v9_figs(OUT, v9)
    L += _report_v31(S, N, OUT, tex_table, tex)
    nr_f = os.path.join(os.path.dirname(OUT), "validation_runs", "noise_ratio.json")
    if os.path.exists(nr_f):
        nr = json.load(open(nr_f))
        shapes = [k for k in nr if "reference" not in k]
        N.src = "independent"
        meds = [nr[k]["ratio_median"] for k in shapes]
        boards = [x for k in shapes for x in nr[k]["ratio_per_board"]]
        N("NRatioIndepLo", min(meds), "{:.0f}")
        N("NRatioIndepHi", max(meds), "{:.0f}")
        N("NRatioBoardLo", min(boards), "{:.0f}")
        N("NRatioBoardHi", max(boards), "{:.0f}")
        L += ["", "## 20. Independent check of the noise inconsistency", "",
              f"tools/verify_noise_ratio.py re-derives the ratio without the twin, from the paper's printed numbers and "
              f"error model only: median-board ratio {min(meds):.0f}-{max(meds):.0f} over pin-population shapes "
              f"({', '.join(shapes)}); {min(boards):.0f}-{max(boards):.0f} across the five boards."]
    cons = _published_consistency(S)
    if cons:
        N.src = "v9"
        N("QOneConsistent", cons["consistent"], "{}")
        N("QOneTotal", len(cons["rows"]), "{}")
        nf = [r for r in cons["rows"] if r["never_fitted"]]
        N("QOneNeverFitted", len(nf), "{}")
        N("QOneNeverFittedOK", sum(r["consistent"] for r in nf), "{}")
        fl = sorted([r for r in cons["rows"] if not r["consistent"]], key=lambda r: r["paper"])
        if len(fl) == 2:
            N("QOneFlagLoPaper", fl[0]["paper"], "{:.0f}")
            N("QOneFlagLoPred", fl[0]["pred_median"], "{:.1f}")
            N("QOneFlagHiPaper", fl[1]["paper"], "{:.0f}")
            N("QOneFlagHiPred", fl[1]["pred_median"], "{:.1f}")
    _claims_extra(S, OUT)
    tex.append(_paper_claims(N.d, tex_table))
    cnt = evidence_audit(N, OUT, S)
    w("")
    w("## 19. Evidence audit (Q1)")
    w("Every number is classified in evidence_audit.md: " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())) +
      ". Published values enter only as calibration and validation inputs.")
    with open(os.path.join(OUT, "tables_extra.tex"), "w") as f:
        f.write("% generated by twin/run_extra.py -- do not edit\n\n" + "\n".join(tex))
    split_tables(OUT, tex)
    return L


# ------------------------------------------------------------------ figures
def _waterfall(OUT, stages):
    plt = plots._plt()
    fig, ax = plt.subplots(figsize=(7.6, 3.8))
    names = [s[0].strip() for s in stages]
    vals = [s[1] for s in stages]
    cols = [plots.SERIES[1] if n.startswith("final conservative") else plots.SERIES[0] for n in names]
    ax.barh(range(len(vals))[::-1], vals, color=cols, height=0.6)
    ax.set_yticks(range(len(vals))[::-1])
    ax.set_yticklabels(names, fontsize=7)
    ax.set_xlabel("bits")
    ax.set_title("Key entropy after each disclosure: median device; last bar 10th-percentile device", loc="left", color=plots.INK)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig_n7_entropy.png"))
    plt.close(fig)
    plots.write_csv(os.path.join(OUT, "fig_n7_entropy.csv"), ["stage", "bits"], [[n, v] for n, v in zip(names, vals)])


def _n8_fig(OUT, n8):
    sizes = n8["sizes"]
    ser = {}
    for name, byA in n8["aggregate"].items():
        c = byA.get("1", {})
        ser[name.split(" (")[0]] = [100 * c[str(n)]["acc"]["mean"] if str(n) in c else float("nan") for n in sizes]
    plt = plots._plt()
    fig, ax = plt.subplots(figsize=(7.4, 3.8))
    for k, (lab, y) in enumerate(ser.items()):
        ax.plot(sizes, y, color=plots.SERIES[k % 5], marker=plots.MARKERS[k % 5], ls="-" if k < 5 else "--", lw=2,
                label=lab)
    ax.set_xscale("log")
    ax.set_xlabel("Training CRPs (single measurements)")
    ax.set_ylabel("Accuracy on unseen pairs (%)")
    ax.set_title("Same CRPs, six attackers", loc="left", color=plots.INK)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig_n8_benchmark.png"))
    plt.close(fig)
    plots.write_csv(os.path.join(OUT, "fig_n8_benchmark.csv"), ["crps"] + list(ser),
                    [[n] + [ser[k][i] for k in ser] for i, n in enumerate(sizes)])


def _n9_fig(OUT, n9):
    ag = list(n9["results"])
    schemes = list(next(iter(n9["results"].values())))
    plt = plots._plt()
    fig, ax = plt.subplots(figsize=(7.4, 3.8))
    x = np.arange(len(ag))
    wdt = 0.8 / len(schemes)
    for k, s in enumerate(schemes):
        y = [100 * n9["results"][a][s]["session_failure_rate"] for a in ag]
        ax.bar(x + k * wdt, [max(v, 0.05) for v in y], width=wdt, color=(plots.SERIES + ["#7a7a7a"])[k % 6], label=s)
    ax.set_yscale("log")
    ax.set_xticks(x + 0.4 - wdt / 2)
    ax.set_xticklabels([f"aging {a}" for a in ag])
    ax.set_ylabel("Session failures (%, floor 0.05)")
    ax.set_title("Ten-year key lifecycle [conditional on assumed aging]", loc="left", color=plots.INK)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig_n9_lifecycle.png"))
    plt.close(fig)


def _v9_figs(OUT, v9):
    from . import calibrate as C
    base = v9["models"]["base"]
    corr = np.array(base["summary"]["corr"])
    names = base["summary"]["names"]
    plt = plots._plt()
    fig, ax = plt.subplots(figsize=(6.4, 5.4))
    im = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(names)))
    ax.set_yticks(range(len(names)))
    ax.set_xticklabels(names, rotation=90, fontsize=6)
    ax.set_yticklabels(names, fontsize=6)
    fig.colorbar(im, ax=ax, shrink=0.8, label="posterior correlation")
    ax.set_title("Posterior correlations, base model", loc="left", color=plots.INK, fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig_v9_corr.png"))
    plt.close(fig)
    plots.write_csv(os.path.join(OUT, "fig_v9_corr.csv"), ["param"] + names,
                    [[n] + list(r) for n, r in zip(names, corr)])
    pr = base["predictive"]["T2"]
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    for b in range(5):
        c = plots.SERIES[b % 5]
        ax.fill_between(C.A_LIST, pr["q05"][b], pr["q95"][b], color=c, alpha=0.2, lw=0)
        ax.plot(C.A_LIST, pr["median"][b], "-", color=c, lw=1.5, label=f"board {b+1} predictive")
        ax.plot(C.A_LIST, C.TABLE2[b], plots.MARKERS[b % 5], color=c, mfc="white", mew=1.5, ms=6)
    ax.set_xscale("log")
    ax.set_xlabel("Periods averaged (A)")
    ax.set_ylabel("Steadiness (%)")
    ax.set_title("Posterior predictive 90% bands vs published Table 2 (markers)", loc="left", color=plots.INK)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig_v9_predictive.png"))
    plt.close(fig)


# ------------------------------------------------------------------ lineage
def write_lineage(N, S, OUT, code_hashes, profile):
    def sha(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            h.update(f.read())
        return h.hexdigest()
    stage_sha = {}
    for k in S:
        fp = os.path.join(OUT, f"stage_{k}.json")
        if os.path.exists(fp):
            stage_sha[k] = sha(fp)
    lin = {}
    for name, val in N.d.items():
        st = N.srcmap.get(name, "report")
        lin[name] = dict(value=val, stage=st, stage_file=f"stage_{st}.json" if st in stage_sha else None,
                         stage_sha256=stage_sha.get(st), code_hash=code_hashes.get(st),
                         profile=S[st].get("profile") if st in S and S[st] else profile,
                         params=S[st].get("params") if st in S and S[st] else None)
    with open(os.path.join(OUT, "lineage.json"), "w") as f:
        json.dump(lin, f, indent=1, sort_keys=True)
    return len(lin)


def _report_v31(S, N, OUT, tex_table, tex):
    """Sections 15-19: Version 3.1 additions."""
    L = []
    w = L.append
    have = lambda k: k in S and S[k] is not None
    pct = lambda r: f"{100*r:.1f}%"
    w("")
    w("## 15. Large-scale statistical security evaluation (N10) [S]")
    if have("n10"):
        n10 = S["n10"]["data"]
        N.src = "n10"
        w(f"{len(n10['seeds'])} independent virtual populations (device seeds and RNG seeds differ), "
          f"{', '.join(map(str, n10['devices_per_seed']))} enrolled devices. Pooled estimate with 95% interval, spread "
          "between populations, and a homogeneity test across populations (chi-square for rates, Kruskal-Wallis for "
          "per-device values; seed-sensitive if p < 0.01).")
        w("")
        w("| Metric | Pooled | 95% CI | n | Per-population estimates | Between-population SD | Homogeneity p | Seed-sensitive |")
        w("|---|---|---|---|---|---|---|---|")
        rows = []
        for k, v in n10["metrics"].items():
            if "pooled" in v:
                est = ", ".join(f"{100*x['rate']:.1f}" for x in v["per_seed"])
                row = [k, pct(v["pooled"]), f"{100*v['pooled_ci95'][0]:.2f}-{100*v['pooled_ci95'][1]:.2f}%", str(v["n"]),
                       est + " %", f"{100*v['between_seed_sd']:.2f} pts", f"{v['homogeneity_p']:.2f}",
                       "yes" if v["seed_sensitive"] else "no"]
            else:
                sc = 100 if "accuracy" in k else 1
                u = "%" if sc == 100 else " bits"
                est = ", ".join(f"{sc*x:.1f}" for x in v["per_seed_median"])
                row = [k + " (median)", f"{sc*v['pooled_median']:.1f}{u}",
                       f"mean {sc*v['pooled_mean_ci95'][0]:.2f}-{sc*v['pooled_mean_ci95'][1]:.2f}{u}", str(v["n"]),
                       est + u, f"{sc*v['between_seed_sd_of_medians']:.2f}{u}", f"{v['homogeneity_p']:.2f}",
                       "yes" if v["seed_sensitive"] else "no"]
            w("| " + " | ".join(row) + " |")
            rows.append(row)
        w("")
        sens = [k for k, v in n10["metrics"].items() if v["seed_sensitive"]]
        w(f"* seed-sensitive metrics: {', '.join(sens) if sens else 'none'}")
        w("* a zero count bounds a rate only to about 3/n; the pooled n above sets those bounds")
        hm = n10["metrics"]["H_min(K|W) per device (bits)"]
        N("NTenDevices", sum(n10["devices_per_seed"]), "{}")
        o_ = n10["metrics"]["oracle key recovery, none"]
        a_ = n10["metrics"]["oracle key recovery, helper anchor"]
        h_ = n10["metrics"]["oracle key recovery, header policy"]
        N("NTenOracle", 100 * o_["pooled"])
        N("NTenOracleLo", 100 * o_["pooled_ci95"][0])
        N("NTenOracleHi", 100 * o_["pooled_ci95"][1])
        N("NTenAnchorUpper", 100 * max(a_["pooled_ci95"][1], h_["pooled_ci95"][1]), "{:.2f}")
        N("NTenAnchorK", sum(x["k"] for x in a_["per_seed"]) + sum(x["k"] for x in h_["per_seed"]), "{}")
        N("NTenHminMedian", hm["pooled_median"])
        N("NTenHminTen", hm["pooled_p10"])
        N("NTenSeedSensitive", len(sens), "{}")
        tex.append(tex_table("Large-scale security evaluation (N10): pooled over independent virtual populations.",
                             "tab:n10", ["Metric", "Pooled", "95% CI", "n", "Per population", "SD", "p", "Seed-sens."],
                             rows, star=True))
    w("")
    w("## 16. Independent validation: held-out blocks and unseen virtual populations (V10) [C]")
    if have("v10"):
        v10 = S["v10"]["data"]
        N.src = "v10"
        w("Leave-one-block-out predictive performance from the V9 posteriors (PSIS; Pareto k-hat <= 0.7 means the "
          "importance-sampling estimate is reliable). Coverage = share of the held-out published values inside the "
          "90% leave-block-out predictive interval.")
        w("")
        blocks = list(next(iter(v10["loo"].values())))
        w("| Model | " + " | ".join(blocks) + " |")
        w("|---|" + "---|" * len(blocks))
        for kind, d in v10["loo"].items():
            w(f"| {kind}{' (V9 ensemble draws, not converged)' if kind not in v10['converged_models'] else ''} | " +
              " | ".join(f"ELPD {d[b]['elpd']:.1f}, k {d[b]['k_hat']:.2f}, cov {d[b]['covered']}/{d[b]['n_points']}"
                         for b in blocks) + " |")
        w("")
        if v10["refits"]:
            w("* exact refits for the base-model blocks with k-hat > 0.7: " + "; ".join(
                f"{k}: ELPD {v['elpd']:.1f} ({'converged' if v['converged'] else 'not converged'}, {v['steps']} steps)"
                for k, v in v10["refits"].items()))
        cov = {k: sum(d[b]["covered"] for b in d) / max(sum(d[b]["n_points"] for b in d), 1) for k, d in v10["loo"].items()}
        w("* pooled 90% leave-block-out coverage: " + ", ".join(f"{k} {100*c:.0f}%" for k, c in cov.items()))
        sb = v10["sbc"]
        w(f"* simulation-based calibration of the inference ({sb['replications']} replications, theta* from the prior, "
          f"data from the model, {sb['draws_per_fit']} near-independent posterior draws per fit): mean coverage of the "
          f"central 50% / 90% intervals {100*sb['cov50_mean']:.0f}% / {100*sb['cov90_mean']:.0f}% (nominal 50 / 90); "
          f"pooled rank-uniformity chi-square p = {sb['pooled_chi2_p']:.2f}; parameters with p < 0.01: " +
          (", ".join(k for k, v in sb["per_param"].items() if v["chi2_p"] < 0.01) or "none"))
        rc = v10["recovery"]
        em = rc["emulator_minus_fresh_boards"]
        w(f"* recovery on UNSEEN virtual populations ({rc['replications']} x {rc['boards_per_replication']} fresh boards, "
          f"Table 2 generated by an independent Monte Carlo with explicit AR(1) drift and K = {rc['K']} repeats): true "
          f"parameters inside the 90% interval {100*rc['cov90_mean']:.0f}% of the time (95% CI "
          f"{100*rc['cov90_ci'][0]:.0f}-{100*rc['cov90_ci'][1]:.0f}%), inside 50% {100*rc['cov50_mean']:.0f}%; fresh "
          f"boards inside the fitted 90% predictive band {100*rc['table2_pred_cov90']:.0f}%")
        w(f"* emulator (fixed 40-device gap set) minus fresh boards: mean {em['mean']:+.2f}, RMS {em['rms']:.2f}, max "
          f"|{em['max_abs']:.2f}| steadiness points; RMS by A: " +
          ", ".join(f"A={a} {v:.2f}" for a, v in em["rms_by_A"].items()) +
          ". Board-to-board variation of unseen devices exceeds the 0.25-point reporting error; the discrepancy term "
          "delta is what absorbs it")
        lowp = [k for k, v in rc["cov90_per_param"].items() if v < 0.7]
        if lowp:
            w("* parameters recovered less often than nominal (90% coverage < 70%): " +
              ", ".join(f"{k} {100*rc['cov90_per_param'][k]:.0f}%" for k in lowp))
        fl = {k: [f for f in v if f["flagged"]] for k, v in v10["never_fitted"].items()}
        w("* published values outside the posterior predictive (tail p < 0.01), converged models: " +
          "; ".join(f"{k}: {len(fl[k])} ({', '.join(f['quantity'] for f in fl[k][:4])}{'...' if len(fl[k]) > 4 else ''})"
                    for k in v10["converged_models"]))
        N("VTenSBCCovNinety", 100 * sb["cov90_mean"], "{:.0f}")
        N("VTenSBCCovFifty", 100 * sb["cov50_mean"], "{:.0f}")
        N("VTenPredCov", 100 * rc["table2_pred_cov90"], "{:.0f}")
        N("VTenRecCovNinety", 100 * rc["cov90_mean"], "{:.0f}")
        N("VTenEmuRMS", em["rms"], "{:.2f}")
    w("")
    w("## 17. Identifiability and sensitivity of assumed physics (V11) [C]")
    if have("v11"):
        v11 = S["v11"]["data"]
        N.src = "v11"
        for kind, c in v11["contraction"].items():
            weak = [k for k, v in c.items() if v["contraction"] == v["contraction"] and v["contraction"] < 0.5]
            w(f"* {kind}: posterior contraction (1 - var_post/var_prior) below 0.5, i.e. mostly prior-driven: " +
              (", ".join(f"{k} {c[k]['contraction']:.2f}" for k in weak) or "none"))
        for kind, f in v11["fisher"].items():
            e0 = f["eigen"][0]
            w(f"* {kind}: observed information at the posterior mode has {f['weak_directions']} directions with "
              f"eigenvalue < 1 (posterior sd along them > 1 log-unit); weakest direction loads on " +
              ", ".join(f"{k} {v:+.2f}" for k, v in e0["loadings"].items()) + f"; condition number {f['condition']:.1e}")
        sob = v11["sobol"]
        w("")
        w(f"Sobol indices of the assumed physics ({sob['n']} base samples, {sob['evaluations']} model runs; "
          "first-order S1 / total ST with bootstrap 95% CI; the ranges are the V6 ranges plus the V4 sigma_v interval):")
        w("")
        names = [q["name"] for q in sob["params"]]
        w("| Output | variance | " + " | ".join(names) + " |")
        w("|---|---|" + "---|" * len(names))
        for o, d in sob["outputs"].items():
            if d["variance"] <= 0:
                w(f"| {o} | 0 | " + " | ".join("-" for _ in names) + " |")
                continue
            w(f"| {o} | {d['variance']:.3g} | " + " | ".join(
                f"{d['indices'][n]['S1']:.2f} / {d['indices'][n]['ST']:.2f}" for n in names) + " |")
        w("")
        w("* first-order S1 above total ST in a cell is estimator noise at this sample size (the bootstrap intervals "
          "overlap); the ranking by ST is the robust reading")
        for o, d in sob["outputs"].items():
            if d["variance"] > 0:
                top = sorted(d["indices"].items(), key=lambda kv: -kv[1]["ST"])[:2]
                w(f"* {o}: driven by " + ", ".join(f"{k} (ST {v['ST']:.2f} [{v['ST_ci'][0]:.2f}, {v['ST_ci'][1]:.2f}])"
                                                    for k, v in top))
            else:
                w(f"* {o}: does not vary over these ranges (the conclusion is insensitive to them)")
    w("")
    w("## 18. Bayesian convergence and posterior validation (V12) [C]")
    if have("v12"):
        v12 = S["v12"]["data"]
        N.src = "v12"
        pt = v12["tempering"]["corr"]
        w(f"* correlated model by parallel tempering ({len(pt['betas'])} temperatures, beta {pt['betas'][-1]:.2f}-1, "
          f"{pt['walkers_per_temperature']} walkers each, {pt['steps']} steps): rank-normalised split R-hat max "
          f"{pt['rhat_rank_max']:.3f}, bulk ESS min {pt['ess_bulk_min']:.0f}, tail ESS min {pt['ess_tail_min']:.0f}, "
          f"autocorrelation time {pt['tau_max']:.0f}; swap acceptance " +
          ", ".join(f"{x:.2f}" for x in pt["swap_acceptance"]) + f"; rule: {pt['rule']} -> "
          f"**{'converged' if pt['converged'] else 'NOT converged'}**")
        mw = pt["rho_mode_weights"]
        w(f"* rho_HL posterior: {100*mw['below_0_4']:.0f}% of mass below 0.4, {100*mw['above_0_4']:.0f}% above; quantiles " +
          ", ".join(f"q{int(100*float(q))} {v:.2f}" for q, v in pt["rho_quantiles"].items()) +
          ("" if not pt["converged"] else ". With tempering the sampler crosses between the modes, so these weights "
           "are estimates of the posterior, not artefacts of where walkers started; rho_HL remains weakly "
           "identified by the published data"))
        w(f"* WAIC of the tempered correlated model: {pt['waic']['waic']:.1f}")
        w("* posterior predictive p-values (fraction of replicated data sets at least as extreme as the published "
          "data; values near 0 or 1 flag misfit):")
        w("")
        w("| Model | Table 2 chi-square | Reliability chi-square | Table 2 worst residual |")
        w("|---|---|---|---|")
        for kind, v in v12["ppc"].items():
            w(f"| {kind} | {v['table2_chi2']:.2f} | {v['reliability_chi2']:.2f} | {v['table2_max_residual']:.2f} |")
        N("VTwelveRhat", pt["rhat_rank_max"], "{:.3f}")
        N("VTwelveRhoBelow", 100 * pt["rho_mode_weights"]["below_0_4"], "{:.0f}")
        N("VTwelveConverged", "yes" if pt["converged"] else "no", "{}")
    w("")
    return L


def _claims_extra(S, OUT):
    """Append the Version 3 claims to claims.md (tables.tex, read by the paper, is left unchanged)."""
    rows = []
    g = lambda k: S[k]["data"] if k in S and S[k] else None
    if g("n5"):
        am = g("n5")["attack_matrix"]
        fw = am["firmware"].get("none", {}).get("oracle", {})
        rows.append(("S", f"Unauthenticated helper headers allow full key recovery from success/failure alone "
                          f"(median {am['python']['none']['queries_median']:.0f} queries), also with uniform failure codes, on "
                          f"the Python reference and on the emulated firmware ({fw.get('k')}/{fw.get('n')}); a header policy or "
                          "an on-device helper anchor rejects every crafted helper before decoding (structural)",
                     "model-free: uses only the helper format", "run the crafted-helper oracle against real firmware"))
    if g("n6"):
        rc = g("n6")["raw_crp"]["results"]["Bradley-Terry clone"]
        first = rc[sorted(rc, key=int)[0]]["success"]
        rows.append(("S", f"Raw-CRP authentication is cloned after one observed session ({100*first:.0f}% success); "
                          "key-based authentication resists every tested protocol attack when counters and random GCM "
                          "nonces are used", "protocol-level; independent of the physics", "-"))
    if g("n7"):
        n7 = g("n7")
        rows.append(("P", f"Conditional key entropy H_min(K|W): {n7['final_Hmin_K_given_W_bits']['median']:.1f} bits for the "
                          f"median device, {n7['entropy_conservative_bits']:.1f} bits conservative (10th-percentile device); "
                          f"the key generator's own estimate ({n7['keygen_reported_residual_bits']:.1f}) is optimistic",
                     "population statistics of the twin; depends on unmeasured physics",
                     "measure t_H/t_L orderings on many boards"))
    if g("n9"):
        res = g("n9")["results"]
        keep = [a for a, d in res.items() if d["corner enrolment"]["key_lost_within_10y"] == 0]
        worst = list(res)[-1]
        best_w = min(res[worst].items(), key=lambda kv: kv[1]["key_lost_within_10y"])
        tail = (f"at {worst} the best scheme ({best_w[0]}) still loses {100*best_w[1]['key_lost_within_10y']:.0f}% of keys"
                if best_w[1]["key_lost_within_10y"] > 0 else f"up to {worst}, {best_w[0]} loses none")
        rows.append(("P", f"Corner enrolment loses no key in ten years up to {keep[-1] if keep else 'no'} aging; {tail}",
                     "aging magnitude assumed", "accelerated aging of GPIO thresholds"))
    if g("v9"):
        v9 = g("v9")
        out = [k for k, r in v9["models"].items()
               if any(f["flagged"] and "acceptable CRPs" in f["quantity"] for f in r["predictive"]["flags"])]
        okm = [k for k, r in v9["models"].items() if r["converged"]]
        rows.append(("C", f"Bayesian calibration (converged: {', '.join(okm)}; exploratory: "
                          f"{', '.join(k for k in v9['models'] if k not in okm) or 'none'}): best noise model by WAIC "
                          f"{v9['best_by_waic']}; the acceptable-CRP fractions of Figs. 9-12 "
                          f"fall outside the posterior predictive of {len(out)} of {len(v9['models'])} models",
                     "from the paper's own data; four model variants", "ask the authors for the sigma used in Figs. 9-12"))
    if g("n10"):
        M = g("n10")["metrics"]
        o, a = M["oracle key recovery, none"], M["oracle key recovery, helper anchor"]
        sens = [k for k, v in M.items() if v["seed_sensitive"]]
        rows.append(("S", f"At scale ({o['n']} devices in {len(g('n10')['seeds'])} independent populations) the oracle "
                          f"recovers the key in one attempt for {100*o['pooled']:.1f}% of devices (95% CI "
                          f"{100*o['pooled_ci95'][0]:.1f}-{100*o['pooled_ci95'][1]:.1f}%); with the helper anchor "
                          f"{sum(x['k'] for x in a['per_seed'])}/{a['n']} (upper bound {100*a['pooled_ci95'][1]:.2f}%); "
                          f"seed-sensitive metrics: {', '.join(sens) or 'none'}",
                     "five independent virtual populations", "repeat the attack on a batch of real boards"))
    if g("v10"):
        v10 = g("v10")
        rows.append(("C", f"Calibration is validated on held-out blocks and unseen virtual boards: SBC 90% coverage "
                          f"{100*v10['sbc']['cov90_mean']:.0f}%, true parameters of unseen boards inside the 90% interval "
                          f"{100*v10['recovery']['cov90_mean']:.0f}%; unseen boards differ from the emulator by "
                          f"{v10['recovery']['emulator_minus_fresh_boards']['rms']:.2f} points RMS",
                     "virtual boards drawn from the calibrated population", "measure Table 2 on new boards"))
    if g("v12"):
        pt = g("v12")["tempering"]["corr"]
        rows.append(("C", f"The correlated-threshold model {'converges' if pt['converged'] else 'does not converge'} under "
                          f"parallel tempering (rank R-hat {pt['rhat_rank_max']:.3f}); rho_HL stays weakly identified "
                          f"({100*pt['rho_mode_weights']['above_0_4']:.0f}% of posterior mass above 0.4)",
                     "from the paper's own data", "measure t_H and t_L thresholds separately on hardware"))
    if g("n7") and g("n7").get("multi_helper"):
        mh = g("n7")["multi_helper"]
        rows.append(("P", f"Each in-field refresh that re-runs grouping voids the entropy guarantee (bound "
                          f"{mh['2']['regroup']['median']:.1f} bits after one refresh); keeping the enrolled grouping keeps "
                          f"{mh['2']['keep_groups']['median']:.1f} bits by a conservative bound",
                     "lower bounds, not attacks", "an attack exploiting two groupings would turn the bound into a break"))
    if not rows:
        return
    with open(os.path.join(OUT, "claims.md"), "a") as f:
        f.write("\n## Version 3 claims (security, lifecycle, Bayesian calibration)\n\n"
                "| Class | Claim | Robustness | What would falsify it on hardware |\n|---|---|---|---|\n")
        for c in rows:
            f.write("| " + " | ".join(x.replace("|", "\\|") for x in c) + " |\n")


# ------------------------------------------------------------------ Q1 evidence audit
EVIDENCE = {
    "derived": ("computed from the paper's own published data by the calibrated or Bayesian model, or by the "
                "independent check of tools/verify_noise_ratio.py",
                ["calibration", "validation", "v9", "v10", "v11", "v12", "independent"]),
    "assumption-dependent": ("simulated AND depends on a physical quantity the paper does not report "
                             "(aging law, device-population statistics, unmeasured environment ranges, assumed ranges)",
                             ["keyfinal", "n7", "n9"]),
    "simulated": ("produced by the calibrated twin under stated settings; no unreported physical assumption beyond "
                  "the calibration", ["n1", "n2", "n3", "n4", "robust", "enrol", "vstats", "apps", "embedded",
                                      "n5", "n6", "n8", "cm", "n10"]),
}
# per-number rules, applied after the stage rule: (name prefix, class, assumption)
NUMBER_RULES = [
    ("Age", "assumption-dependent", "aging law t^0.2 and its magnitude"),
    ("NTenHmin", "assumption-dependent", "population statistics of in-group orders (unmeasured physics)"),
    ("VTenSBC", "simulated", "synthetic data from the model (simulation-based calibration)"),
    ("VTenRec", "simulated", "synthetic data from unseen virtual boards"),
    ("VTenEmu", "simulated", "synthetic data from unseen virtual boards"),
    ("Profile", "metadata", ""), ("SigFigs", "metadata", ""), ("NEightSize", "metadata", ""),
    ("NFiveMatrixTrials", "metadata", ""), ("NFiveFirmwareTrials", "metadata", ""), ("NTenDevices", "metadata", ""),
    ("CMSchemes", "metadata", ""), ("NFiveFlips", "metadata", ""), ("NFiveSubst", "metadata", ""),
]
ASSUMPTIONS = {"keyfinal": "aging magnitude; calibration uncertainty ranges",
               "n7": "population statistics of in-group orders (unmeasured physics)",
               "n9": "aging magnitude over ten years (assumed 0-5 mV)",
               "n2": "aging law t^0.2 (Age* numbers only)"}


def published_inputs():
    """Every value typed in from the paper, with a fingerprint that changes if any is edited."""
    from . import calibrate as C
    pub = dict(TABLE2=np.asarray(C.TABLE2).tolist(), A_LIST=list(map(float, C.A_LIST)), REL=C.REL,
               TEMPS=list(map(float, C.TEMPS)), FIG13_MU=list(map(float, C.FIG13_MU)),
               TARGETS={k: v for k, v in C.TARGETS.items() if k not in ("table2", "reliability")})
    blob = json.dumps(pub, sort_keys=True).encode()
    return pub, hashlib.sha256(blob).hexdigest()


def _published_consistency(S):
    v9 = (S.get("v9") or {}).get("data")
    if not v9:
        return None
    conv = [k for k, r in v9["models"].items() if r["converged"]] or list(v9["models"])
    best = v9["best_by_waic"] if v9["best_by_waic"] in conv else conv[0]
    rows = []
    for f in v9["models"][best]["predictive"]["flags"]:
        q = f["quantity"]
        rows.append(dict(quantity=q, paper=f["paper"], pred_median=f["pred_median"], tail_p=f["tail_p"],
                         never_fitted=not (q.startswith("Table 2") or q.startswith("reliability")),
                         consistent=not f["flagged"]))
    return dict(model=best, rows=rows, consistent=sum(r["consistent"] for r in rows))


def evidence_audit(N, OUT, S=None):
    """Classify every reported number: published / derived / simulated / assumption-dependent.
    Class comes from the stage that produced it (lineage) plus explicit rules; published inputs
    are listed from the constants typed in from the paper."""
    from . import calibrate as C
    rows = []
    for name in sorted(N.d):
        st = N.srcmap.get(name, "report")
        cls = next((c for c, (_, stages) in EVIDENCE.items() if st in stages), "metadata")
        why = ASSUMPTIONS.get(st, "") if cls == "assumption-dependent" else ""
        for pre, c2, w2 in NUMBER_RULES:
            if name.startswith(pre) and (pre != "Age" or st == "n2"):
                cls, why = c2, w2
                break
        rows.append(dict(number=name, value=N.d[name], stage=st, evidence_class=cls, assumption=why))
    pubd, fp = published_inputs()
    pub = [dict(quantity=k, values=v) for k, v in pubd.items()]
    from collections import Counter
    cnt = Counter(r["evidence_class"] for r in rows)
    cons = _published_consistency(S or {})
    with open(os.path.join(OUT, "evidence_audit.json"), "w") as f:
        json.dump(dict(classes={k: v[0] for k, v in EVIDENCE.items()}, counts=cnt, numbers=rows, published_inputs=pub,
                       published_inputs_sha256=fp, published_consistency=cons), f, indent=1, default=str)
    L = ["# Evidence audit (generated by twin/run_extra.py)", "",
         "Every number in numbers.json, classified by the stage that produced it (see lineage.json).", "",
         "| Class | Meaning | Count |", "|---|---|---|"]
    L += [f"| {k} | {v[0]} | {cnt.get(k, 0)} |" for k, v in EVIDENCE.items()]
    L += [f"| metadata | profile and run settings | {cnt.get('metadata', 0)} |",
          f"| published | values printed in the paper, used as inputs (listed at the end) | {len(pub)} groups |", "",
          "| Number | Value | Stage | Class | Assumption it depends on |", "|---|---|---|---|---|"]
    L += [f"| {r['number']} | {r['value']} | {r['stage']} | {r['evidence_class']} | {r['assumption']} |" for r in rows]
    L += ["", "## Published inputs", "", f"SHA-256 of the published inputs as typed into twin/calibrate.py: `{fp}`", ""]
    L += [f"* {r['quantity']}: {r['values']}" for r in pub]
    if cons:
        L += ["", f"## Does the twin reproduce each published value? ({cons['model']}, the best converged V9 model)", "",
              "Posterior predictive tail probability of each published value (fitted values and never-fitted ones). "
              "Consistent if tail p >= 0.01.", "",
              "| Published quantity | Paper | Twin (posterior median) | Tail p | Fitted? | Consistent |", "|---|---|---|---|---|---|"]
        L += [f"| {r['quantity']} | {r['paper']} | {r['pred_median']:.2f} | {r['tail_p']:.3f} | "
              f"{'no' if r['never_fitted'] else 'yes'} | {'yes' if r['consistent'] else '**no**'} |" for r in cons["rows"]]
        L += ["", f"{cons['consistent']} of {len(cons['rows'])} published values consistent; inconsistent: " +
              (", ".join(r["quantity"] for r in cons["rows"] if not r["consistent"]) or "none")]
    with open(os.path.join(OUT, "evidence_audit.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    return cnt


def split_tables(OUT, tex):
    """Also write each table to results/tab/<label>.tex so the paper can include a subset."""
    import re as _re
    d = os.path.join(OUT, "tab")
    os.makedirs(d, exist_ok=True)
    for t in tex:
        m = _re.search(r"\\label\{tab:([A-Za-z0-9]+)\}", t)
        if m:
            with open(os.path.join(d, m.group(1) + ".tex"), "w") as f:
                f.write("% generated -- do not edit\n" + t + "\n")


def _n7_rows(n7):
    out = []
    for st in n7.get("entropy_table", []):
        name = st.get("stage", "")
        med, p10 = st.get("median"), st.get("p10")
        out.append([name, "-" if med is None else f"{med:.1f}", "-" if p10 is None else f"{p10:.1f}"])
    return out


def _paper_claims(d, tex_table):
    """The manuscript's claims, each with the narrowest scope the evidence supports."""
    g = lambda k, dflt="?": d.get(k, dflt)
    rows = [
        ["S", f"Pair challenges of N=30 pins carry at most {g('EntBound')} bits; a Bradley-Terry model reaches "
              f"{g('NEightBT')}% on {g('NEightSize')} CRPs", "any comparison PUF; known attack class"],
        ["C", f"Table 2 and Figs. 9-12 imply noise levels {g('NRatioIndepLo')}-{g('NRatioIndepHi')}x apart "
              f"(median board; {g('NRatioBoardLo')}-{g('NRatioBoardHi')}x by board)",
              "the paper's Gaussian pair-error model; re-derived without the twin"],
        ["C", "The published data identify noise only relative to pin mismatch",
              "this paper's Table 2 and figures"],
        ["S", f"Header-downgrade comparison oracle recovers the key in {g('NTenOracle')}% of {g('NTenDevices')} "
              f"devices (Python) and {g("NFiveFirmwareOracle")}/{g("NFiveFirmwareTrials")} trials on emulated firmware, median {g("NFiveOracleQueries")} queries",
              "group-ordering helper with unauthenticated header"],
        ["S", f"Header policy or helper anchor: 0 key recoveries (upper 95% bound {g('NTenAnchorUpper')}%)",
              "only the crafted-helper attacks implemented; no general claim"],
        ["S", "Re-running grouping at helper refresh voids the H(K|W) bound after one refresh",
              "our bound, not an attack"],
        ["P", f"H(K|W) {g('NSevenFinal')} bits (median device), {g('NSevenFinalTen')} bits (p10) per 30-pin instance",
              "twin populations; unmeasured physics"],
        ["P", f"Nominal enrolment: {g('NNineNominalFail')}% session failures; corner enrolment {g('NNineCornerFail')}%",
              "assumed temperature, supply and aging models"],
    ]
    return tex_table("Claims of this paper with their evidence class (S structural, C derived from the published "
                     "data, P conditional on the twin's physics) and the scope outside which they are not claimed.",
                     "tab:claimsthree", ["", "Claim", "Holds only for"], rows, star=True, widths=(0.03, 0.6, 0.33))
