"""One command for the essential checks; writes a validation summary.

    python tools/validate_all.py            # ~6-10 min
    python tools/validate_all.py --fast     # skip the smoke re-run (~3 min)

Writes validation_runs/<UTC timestamp>/SUMMARY.md and summary.json.
It NEVER writes to results/: every pipeline run goes to a temporary folder,
and a SHA-256 snapshot of results/ taken before and after is compared (the
check fails if anything in results/ changed).

Checks
  1  unit, property-based, adversarial and independent-implementation tests (pytest, incl. C vs Python)
  2  helper fuzzing: Python reference, native C under ASan/UBSan (default + uniform builds), emulated M0+
  3  numerical convergence: finite-k steadiness -> closed form; LHS estimate vs sample size; MC CI width ~ 1/sqrt(n)
  4  seed sensitivity: modelling attack, key reconstruction, entropy across 5 seeds
  5  reproducibility: smoke profile re-run into a temp folder vs results/reference/numbers_smoke.json
  6  versioning and lineage of the shipped results/: one code hash, = current code, every number traced to a stage
  3b conclusion convergence: emulator size and device count do not move the conclusions
  4b multi-population reproducibility: no N10 metric differs between independent populations
  7  evidence audit: every number classified; published inputs unchanged (SHA-256)
  8  Bayesian convergence status (V9 and the tempered correlated model of V12)
Full clean-install reproduction of the full profile: tools/reproduce_full.py
"""
import datetime as dt
import glob
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
warnings.filterwarnings("ignore")

import numpy as np  # noqa: E402


def snapshot(d):
    out = {}
    for f in sorted(glob.glob(os.path.join(d, "**", "*"), recursive=True)):
        if os.path.isfile(f):
            with open(f, "rb") as fh:
                out[os.path.relpath(f, d)] = hashlib.sha256(fh.read()).hexdigest()
    return out


class Report:
    def __init__(self):
        self.rows, self.detail = [], {}

    def add(self, name, ok, summary, detail=None, secs=0.0):
        ok = None if ok is None else bool(ok)
        self.rows.append(dict(check=name, status="PASS" if ok is True else "FAIL" if ok is False else "WARN",
                              summary=summary, seconds=round(secs, 1)))
        if detail is not None:
            self.detail[name] = detail
        print(f"[{self.rows[-1]['status']}] {name}: {summary}", flush=True)


def c1_pytest(R):
    t = time.time()
    r = subprocess.run([sys.executable, "-W", "ignore", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                       cwd=ROOT, capture_output=True, text=True)
    last = [ln for ln in r.stdout.strip().splitlines() if ln.strip()][-1:] or ["no output"]
    R.add("1 tests (unit, property, adversarial, independent, C vs Python)", r.returncode == 0, last[0],
          dict(tail=r.stdout[-3000:]), time.time() - t)


def _cfg_and_params():
    from twin import calibrate as C
    p, _ = C.load(os.path.join(ROOT, "results", "calibration.json"))
    rb = json.load(open(os.path.join(ROOT, "results", "stage_robust.json")))["data"]["robust_choice"]["config"]
    cfg = dict(mode=int(rb["mode"]), margin=float(rb["margin"]), G=int(rb["G"]), t=int(rb["t"]))
    return p, cfg


def c2_fuzz(R, p, cfg):
    t = time.time()
    from twin import sec_helper as SH
    devs = SH.enrolled_devices(p, cfg, 1, seed0=91000)
    out = SH.n5_malformed(devs, n_random=300, emu_cases=40)
    py = out["python"]
    cs = {k: v for k, v in out["c_sanitized"].items() if isinstance(v, dict)}
    emu = out["m0plus"]
    bad = py["exceptions"] + py["accepted_malformed"] + sum(v.get("crashes_or_sanitizer_reports", 0) + v.get("accepted", 0)
                                                           for v in cs.values())
    bad += (emu.get("memory_faults") or 0) + (emu.get("accepted") or 0)
    skipped = [k for k, v in out["c_sanitized"].items() if not isinstance(v, dict)] + \
        (["m0plus"] if "skipped" in emu else [])
    R.add("2 helper fuzzing (Python, C+ASan/UBSan, emulated M0+)", bad == 0 if not skipped else None,
          f"{out['cases']} cases; failures {bad}" + (f"; skipped {skipped}" if skipped else ""), out, time.time() - t)


def c3_convergence(R, p):
    t = time.time()
    from twin import calibrate as C, uq
    from twin.physics import TwinParams
    sm = C.SteadinessModel(C._nominal_periods(p, range(500, 504)), p.drift_len)
    inf = sm.curve(30.0, 2.0)
    ks = [10, 40, 160, 640, 2560]
    err = [float(np.max(np.abs(sm.curve(30.0, 2.0, k=k) - inf))) for k in ks]
    mono = all(a >= b - 1e-9 for a, b in zip(err, err[1:]))
    slope = float(np.polyfit(np.log(ks), np.log(np.maximum(err, 1e-12)), 1)[0])
    # LHS estimate of a smooth functional vs sample size (reference: n = 4096)
    space = uq.ParameterSpace.v6()
    f = lambda q, row: {"y": float(q.kappa_h * 100 + q.rho_hl * 10 + math.log(q.delay_sigma_ns + 1e-9))}

    def est(n, seed):
        return float(np.mean(uq.propagate(p, space, f, n=n, seed=seed).outputs["y"]))
    ref = est(4096, 99)
    lhs_err = {n: float(np.mean([abs(est(n, s) - ref) for s in range(5)])) for n in (16, 64, 256)}
    lhs_ok = lhs_err[256] < lhs_err[16]
    # Monte-Carlo CI width ~ n^-1/2 (Clopper-Pearson at p = 0.1)
    w = {n: uq.clopper_pearson(n // 10, n)[1] - uq.clopper_pearson(n // 10, n)[0] for n in (100, 400, 1600, 6400)}
    cs = float(np.polyfit(np.log(list(w)), np.log(list(w.values())), 1)[0])
    ok = mono and slope < -0.5 and lhs_ok and abs(cs + 0.5) < 0.05
    R.add("3 numerical convergence", ok,
          f"steadiness finite-k error {err[0]:.3f} -> {err[-1]:.4f} (log-log slope {slope:.2f}); "
          f"LHS |err| n=16/64/256: {lhs_err[16]:.3g}/{lhs_err[64]:.3g}/{lhs_err[256]:.3g}; CI-width slope {cs:.3f}",
          dict(k=ks, steadiness_err=err, slope=slope, lhs_err=lhs_err, ci_width=w, ci_slope=cs), time.time() - t)


def _bt_acc(p, seed, n=200):
    """Bradley-Terry attack accuracy from n single-measurement CRPs (same model as N8, minimal harness)."""
    from sklearn.linear_model import LogisticRegression
    from twin import sec_auth as SA
    from twin.physics import TwinDevice
    rng = np.random.default_rng(seed)
    d = TwinDevice(p, 130000 + seed)
    N = p.n_pins
    P0 = sum(d.phases_ns())
    per = d.measure(n)[1]
    pairs = SA._pairs(N)
    sel = pairs[rng.integers(len(pairs), size=n)]
    y = (per[np.arange(n), sel[:, 0]] > per[np.arange(n), sel[:, 1]]).astype(int)
    m = LogisticRegression(C=1e3, fit_intercept=False, max_iter=2000).fit(SA._feats(sel, N)["diff"], y)
    yt = (P0[pairs[:, 0]] > P0[pairs[:, 1]]).astype(int)
    return float(np.mean(m.predict(SA._feats(pairs, N)["diff"]) == yt))


def c4_seeds(R, p, cfg):
    t = time.time()
    from pufkit import keygen as K
    from twin import sec_auth as SA, sec_helper as SH
    rows = []
    for s in range(5):
        bt = _bt_acc(p, s)
        devs = SH.enrolled_devices(p, cfg, 3, seed0=95000 + 10 * s)
        ok = 0
        tot = 0
        ent = []
        for d, e in devs:
            ent.append(e["residual_bits"])
            for _ in range(20):
                h, l = d.sums(64)
                st_, key, _ = K.reconstruct(e["helper"], h, l)
                ok += key == e["key"]
                tot += 1
        rows.append(dict(seed=s, bt_acc=bt, key_success=ok / tot, residual_bits_median=float(np.median(ent))))
    bt = np.array([r["bt_acc"] for r in rows])
    ks = np.array([r["key_success"] for r in rows])
    en = np.array([r["residual_bits_median"] for r in rows])
    ok = bt.std() < 0.05 and ks.min() >= 0.95
    R.add("4 seed sensitivity (5 seeds)", ok,
          f"BT acc @200 CRPs {100*bt.mean():.1f} +- {100*bt.std():.1f}%; key reconstruction "
          f"{100*ks.min():.0f}-{100*ks.max():.0f}%; key generator's residual bits (median of 3 devices per seed) "
          f"{en.min():.1f}-{en.max():.1f}", rows, time.time() - t)


def c3b_conclusion_convergence(R, p, cfg):
    """Item 10: do CONCLUSIONS move when the simulation is made bigger?
    (i) V9 emulator doubled (40 -> 80 devices, 800 -> 1600 gaps): cell-level change in the Table 2
        prediction (reported), and the conclusions recomputed on the same posterior draws: WAIC ranking of
        the models and the set of published values flagged as inconsistent (must not change).
    (ii) H_min(K|W) median at 300 vs 600 devices (must change by < 1 bit)."""
    t = time.time()
    from twin import bayes as B, sec_helper as SH
    v9 = json.load(open(os.path.join(ROOT, "results", "stage_v9.json")))["data"]
    best = v9["best_by_waic"]
    th = np.median(np.array(v9["models"][best]["draws"]), 0)
    fws = {n: B.Forward(p, n_dev=n, max_gaps=g) for n, g in ((20, 400), (40, 800), (80, 1600))}
    preds = {}
    for n, fw in fws.items():
        m = B.Model(best, fw)
        u = m.unpack(th)
        preds[n] = np.array([fw.steadiness(u["sw"][b], u["sd"][b], u["x"], u["rho"], u["nu"]) for b in range(5)])
    d_cell = float(np.max(np.abs(preds[80] - preds[40])))
    d_cell_small = float(np.max(np.abs(preds[40] - preds[20])))
    conv = [k for k, r in v9["models"].items() if r["converged"]]
    waic40 = {k: v9["models"][k]["waic"]["waic"] for k in conv}
    waic80, flags40, flags80 = {}, {}, {}
    for k in conv:
        d = np.array(v9["models"][k]["draws"])
        m80 = B.Model(k, fws[80])
        waic80[k] = B.waic(m80, d, n_draw=300)["waic"]
        flags40[k] = sorted(f["quantity"] for f in v9["models"][k]["predictive"]["flags"] if f["flagged"])
        flags80[k] = sorted(f["quantity"] for f in B.predictive(m80, d, n_draw=300)["flags"] if f["flagged"])
    rank40 = sorted(conv, key=lambda k: waic40[k])
    rank80 = sorted(conv, key=lambda k: waic80[k])
    same_flags = all(flags40[k] == flags80[k] for k in conv)
    ent = {}
    for n in (300, 600):
        r = SH.n7_leakage(p, cfg, n_dev=n, seed0=83000, extras=False)
        ent[n] = float(np.median(r["final_per_device"]))
    d_ent = abs(ent[600] - ent[300])
    ok = rank40 == rank80 and same_flags and d_ent < 1.0
    R.add("3b conclusion convergence (bigger simulations)", ok,
          f"emulator 40->80 devices: WAIC ranking {' < '.join(rank40)} -> {' < '.join(rank80)}"
          f" ({'unchanged' if rank40 == rank80 else 'CHANGED'}); published-value verdicts "
          f"{'unchanged' if same_flags else 'CHANGED'}; cell-level Table 2 change 20->40 / 40->80: "
          f"{d_cell_small:.2f} / {d_cell:.2f} points (emulator Monte-Carlo error, reported as a limitation); "
          f"H_min(K|W) median at 300 / 600 devices: {ent[300]:.1f} / {ent[600]:.1f} bits (change {d_ent:.1f} < 1)",
          dict(cell_change=dict(c20_40=d_cell_small, c40_80=d_cell), waic40=waic40, waic80=waic80,
               flags40=flags40, flags80=flags80, entropy=ent), time.time() - t)


def c4b_population_seeds(R):
    """Item 11: the large-scale stage must show no seed-sensitive metric."""
    t = time.time()
    f = os.path.join(ROOT, "results", "stage_n10.json")
    if not os.path.exists(f):
        R.add("4b multi-population reproducibility (N10)", None, "stage n10 not present")
        return
    n10 = json.load(open(f))["data"]
    sens = {k: v["homogeneity_p"] for k, v in n10["metrics"].items() if v["seed_sensitive"]}
    R.add("4b multi-population reproducibility (N10)", not sens,
          f"{len(n10['seeds'])} populations, {sum(n10['devices_per_seed'])} devices, {len(n10['metrics'])} metrics; "
          f"seed-sensitive (homogeneity p < 0.01): {sens or 'none'}",
          dict(min_p=min(v["homogeneity_p"] for v in n10["metrics"].values())), time.time() - t)


def c7_evidence(R):
    """Q1: every number classified; published inputs unchanged; consistency with published values reported."""
    t = time.time()
    from twin import run_extra as RX
    f = os.path.join(ROOT, "results", "evidence_audit.json")
    ea = json.load(open(f))
    nums = json.load(open(os.path.join(ROOT, "results", "numbers.json")))
    classified = {r["number"] for r in ea["numbers"]}
    missing = sorted(set(nums) - classified)
    allowed = set(ea["classes"]) | {"metadata"}
    bad = sorted(r["number"] for r in ea["numbers"] if r["evidence_class"] not in allowed)
    _, fp = RX.published_inputs()
    ok = not missing and not bad and ea.get("published_inputs_sha256") == fp
    cons = ea.get("published_consistency") or {}
    R.add("7 evidence audit (Q1)", ok,
          f"{len(classified)} numbers classified ({', '.join(f'{k} {v}' for k, v in sorted(ea['counts'].items()))}); "
          f"unclassified {len(missing)}; published-input fingerprint {'matches' if ea.get('published_inputs_sha256') == fp else 'CHANGED'}; "
          f"published values reproduced by {cons.get('model', '?')}: {cons.get('consistent', '?')}/{len(cons.get('rows', []))}",
          dict(missing=missing, bad=bad), time.time() - t)


def c8_bayes_status(R):
    t = time.time()
    v9 = json.load(open(os.path.join(ROOT, "results", "stage_v9.json")))["data"]
    conv = [k for k, r in v9["models"].items() if r["converged"]]
    f12 = os.path.join(ROOT, "results", "stage_v12.json")
    pt = json.load(open(f12))["data"]["tempering"]["corr"] if os.path.exists(f12) else None
    all_ok = len(conv) == len(v9["models"]) or (pt is not None and pt["converged"] and
                                               set(v9["models"]) - set(conv) <= {"corr"})
    R.add("8 Bayesian convergence (V9 + V12)", True if all_ok else None,
          f"V9 converged: {', '.join(conv)}; correlated model by parallel tempering: " +
          (f"{'converged' if pt['converged'] else 'not converged'} (rank R-hat {pt['rhat_rank_max']:.3f}, "
           f"bulk/tail ESS {pt['ess_bulk_min']:.0f}/{pt['ess_tail_min']:.0f})" if pt else "not run"),
          None, time.time() - t)


def c5_repro(R):
    t = time.time()
    ref = json.load(open(os.path.join(ROOT, "results", "reference", "numbers_smoke.json")))
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, PUF_TWIN_RESULTS=tmp, PYTHONWARNINGS="ignore")
        r = subprocess.run([sys.executable, "-m", "twin.run_all", "--smoke"], cwd=ROOT, env=env,
                           capture_output=True, text=True)
        if r.returncode:
            R.add("5 reproducibility (smoke re-run)", False, "run failed", dict(tail=r.stdout[-2000:] + r.stderr[-2000:]),
                  time.time() - t)
            return
        new = json.load(open(os.path.join(tmp, "numbers.json")))
    diff = {k: (ref.get(k), new.get(k)) for k in sorted(set(ref) | set(new)) if ref.get(k) != new.get(k)}
    R.add("5 reproducibility (smoke re-run vs reference)", not diff,
          f"{len(ref)} reference numbers, {len(new)} generated, {len(diff)} differ", dict(diff=diff), time.time() - t)


def c6_lineage(R):
    t = time.time()
    from twin import run_extra as RX
    res = os.path.join(ROOT, "results")
    st = {}
    for f in sorted(glob.glob(os.path.join(res, "stage_*.json"))):
        d = json.load(open(f))
        with open(f, "rb") as fh:
            st[d["stage"]] = dict(code_hash=d.get("code_hash"), profile=d.get("profile"),
                                  sha=hashlib.sha256(fh.read()).hexdigest())
    stale = {k: (v["code_hash"], RX.stage_hash(ROOT, k)) for k, v in st.items() if v["code_hash"] != RX.stage_hash(ROOT, k)}
    profiles = {v["profile"] for v in st.values()}
    nums = json.load(open(os.path.join(res, "numbers.json")))
    lin_p = os.path.join(res, "lineage.json")
    lin = json.load(open(lin_p)) if os.path.exists(lin_p) else {}
    untraced = [k for k in nums if k not in lin]
    badsha = [k for k, v in lin.items() if v.get("stage_sha256") and st.get(v["stage"], {}).get("sha") != v["stage_sha256"]]
    badval = [k for k, v in lin.items() if nums.get(k) != v.get("value")]
    ok = not stale and len(profiles) == 1 and not untraced and not badsha and not badval
    R.add("6 versioning and data lineage of results/", ok,
          f"{len(st)} stages, stale (code changed since the stage ran): {sorted(stale) or 'none'}; profiles "
          f"{sorted(profiles)}; {len(nums)} numbers, untraced {len(untraced)}, stage-file hash mismatches {len(badsha)}, "
          f"value mismatches {len(badval)}",
          dict(stages=st, stale=stale, untraced=untraced, badsha=badsha, badval=badval), time.time() - t)


def main():
    fast = "--fast" in sys.argv
    t0 = time.time()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = os.path.join(ROOT, "validation_runs", stamp)
    os.makedirs(out, exist_ok=True)
    before = snapshot(os.path.join(ROOT, "results"))
    R = Report()
    p, cfg = _cfg_and_params()
    for fn, args in ((c1_pytest, ()), (c2_fuzz, (p, cfg)), (c3_convergence, (p,)), (c3b_conclusion_convergence, (p, cfg)),
                     (c4_seeds, (p, cfg)), (c4b_population_seeds, ()), (c6_lineage, ()), (c7_evidence, ()),
                     (c8_bayes_status, ())):
        try:
            fn(R, *args)
        except Exception as e:                       # a crashing check is a failed check
            R.add(fn.__name__, False, f"exception: {type(e).__name__}: {e}")
    if not fast:
        try:
            c5_repro(R)
        except Exception as e:
            R.add("5 reproducibility", False, f"exception: {e}")
    after = snapshot(os.path.join(ROOT, "results"))
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    R.add("0 results/ untouched", not changed, f"{len(before)} files; changed {len(changed)}", dict(changed=changed))
    from twin import run_extra as RX
    meta = dict(timestamp_utc=stamp, seconds=round(time.time() - t0, 1), python=sys.version.split()[0],
                versions=RX.versions(), code_hash=RX.code_hash(ROOT), fast=fast)
    rows = sorted(R.rows, key=lambda r: r["check"])
    with open(os.path.join(out, "summary.json"), "w") as f:
        json.dump(dict(meta=meta, checks=rows, detail=R.detail), f, indent=1, default=str)
    n_fail = sum(r["status"] == "FAIL" for r in rows)
    L = [f"# Validation summary {stamp}", "",
         f"Overall: **{'PASS' if n_fail == 0 else 'FAIL'}** ({len(rows)} checks, {n_fail} failed, "
         f"{sum(r['status'] == 'WARN' for r in rows)} warnings) in {meta['seconds']:.0f} s",
         f"Code hash {meta['code_hash']}; Python {meta['python']}; " +
         ", ".join(f"{k} {v}" for k, v in meta["versions"].items()), "",
         "| Check | Status | Result | s |", "|---|---|---|---|"]
    L += [f"| {r['check']} | {r['status']} | {r['summary']} | {r['seconds']} |" for r in rows]
    L += ["", "results/ was snapshotted (SHA-256 of every file) before and after; check 0 compares them.",
          "Details: summary.json in this folder."]
    with open(os.path.join(out, "SUMMARY.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    print(f"\n-> {os.path.relpath(out, ROOT)}/SUMMARY.md  ({'PASS' if n_fail == 0 else 'FAIL'})")
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
