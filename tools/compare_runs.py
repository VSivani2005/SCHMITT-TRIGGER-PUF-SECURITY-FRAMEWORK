"""Compare two results folders and classify every difference.

    python tools/compare_runs.py results /path/to/reproduced/results [--out DIR]

Classes, per stage and per reported number
  identical       byte-identical data
  timing-only     only wall-clock / memory fields differ (seconds, fit_s, predict_s, peak_mem, ...)
  floating-point  every other difference below 1e-6 relative (summation order, threads)
  statistical     MCMC stages (v9, v10, v11, v12): the chains are chaotic in their inputs, so they are
                  compared on their conclusions and on Monte-Carlo-scaled tolerances (see check_*)
  DIFFERENT       anything else
A reproduction passes when nothing is DIFFERENT.
"""
import argparse
import glob
import json
import math
import os
import sys

TIMING = ("seconds", "fit_s", "predict_s", "peak_mem", "time_ms", "runtime", "wall")
MCMC = {"v9", "v10", "v11", "v12"}


def _leaves(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                yield path + "/" + str(k), None, None, "missing"
            else:
                yield from _leaves(a[k], b[k], path + "/" + str(k))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from _leaves(x, y, f"{path}[{i}]")
    elif a != b:
        yield path, a, b, "value"


def _is_timing(path):
    seg = [s.split("[")[0] for s in path.split("/") if s]
    return any(any(t in s for t in TIMING) for s in seg)


def _rel(a, b):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return math.inf
    if a == b:
        return 0.0
    return abs(a - b) / max(abs(a), abs(b), 1e-300)


def classify_stage(a, b):
    diffs = list(_leaves(a, b))
    if not diffs:
        return "identical", 0, 0.0
    non_t = [d for d in diffs if not _is_timing(d[0])]
    if not non_t:
        return "timing-only", len(diffs), 0.0
    worst = max(_rel(x, y) if kind == "value" else math.inf for _, x, y, kind in non_t)
    if worst < 1e-6:
        return "floating-point", len(non_t), worst
    return "DIFFERENT", len(non_t), worst


# ------------------------------------------------------------------ MCMC stages: conclusions
def check_v9(a, b):
    out = []
    ok = a["best_by_waic"] == b["best_by_waic"]
    out.append(("best model by WAIC", a["best_by_waic"], b["best_by_waic"], ok))
    for k in a["models"]:
        ra, rb = a["models"][k], b["models"][k]
        out.append((f"{k}: converged", ra["converged"], rb["converged"], ra["converged"] == rb["converged"]))
        fa = sorted(f["quantity"] for f in ra["predictive"]["flags"] if f["flagged"])
        fb = sorted(f["quantity"] for f in rb["predictive"]["flags"] if f["flagged"])
        out.append((f"{k}: published values flagged", len(fa), len(fb), fa == fb))
        dw = abs(ra["waic"]["waic"] - rb["waic"]["waic"])
        out.append((f"{k}: WAIC", round(ra["waic"]["waic"], 1), round(rb["waic"]["waic"], 1), dw < 3.0))
        if ra["converged"] and rb["converged"]:
            worst = 0.0
            for q, va in ra["summary"]["physical"].items():
                vb = rb["summary"]["physical"][q]
                sd = max((va["ci95"][1] - va["ci95"][0]) / 3.92, 1e-12)
                worst = max(worst, abs(va["median"] - vb["median"]) / sd)
            out.append((f"{k}: largest posterior-median shift (posterior sd)", "-", round(worst, 2), worst < 0.5))
    return out


def check_v10(a, b):
    out = []
    for key in ("sbc", "recovery"):
        for c in ("cov90_mean", "cov50_mean"):
            x, y = a[key][c], b[key][c]
            n = a[key]["replications"] * 14
            se = math.sqrt(max(x * (1 - x), 0.01) / n)
            out.append((f"{key} {c}", round(x, 3), round(y, 3), abs(x - y) < 3 * se * math.sqrt(2)))
    ra, rb = a["recovery"]["emulator_minus_fresh_boards"]["rms"], b["recovery"]["emulator_minus_fresh_boards"]["rms"]
    out.append(("emulator vs fresh boards RMS", round(ra, 3), round(rb, 3), abs(ra - rb) < 1e-9 or abs(ra - rb) / ra < 0.1))
    for kind in a["loo"]:
        ca = sum(v["covered"] for v in a["loo"][kind].values())
        cb = sum(v["covered"] for v in b["loo"][kind].values())
        out.append((f"LOO coverage {kind}", ca, cb, abs(ca - cb) <= 3))
    return out


def check_v11(a, b):
    out = []
    for o, d in a["sobol"]["outputs"].items():
        e = b["sobol"]["outputs"][o]
        if d["variance"] <= 0:
            out.append((f"Sobol {o}: constant", True, e["variance"] <= 0, e["variance"] <= 0))
            continue
        ta = max(d["indices"], key=lambda k: d["indices"][k]["ST"])
        tb = max(e["indices"], key=lambda k: e["indices"][k]["ST"])
        out.append((f"Sobol {o}: top driver", ta, tb, ta == tb or e["indices"][ta]["ST_ci"][1] >= e["indices"][tb]["ST"]))
    for k, f in a["fisher"].items():
        out.append((f"{k}: weak directions", f["weak_directions"], b["fisher"][k]["weak_directions"],
                    abs(f["weak_directions"] - b["fisher"][k]["weak_directions"]) <= 1))
    return out


def check_v12(a, b):
    pa, pb = a["tempering"]["corr"], b["tempering"]["corr"]
    out = [("correlated model converged (PT)", pa["converged"], pb["converged"], pa["converged"] == pb["converged"]),
           ("rho mass below 0.4", round(pa["rho_mode_weights"]["below_0_4"], 3),
            round(pb["rho_mode_weights"]["below_0_4"], 3),
            abs(pa["rho_mode_weights"]["below_0_4"] - pb["rho_mode_weights"]["below_0_4"]) < 0.05)]
    for k in a["ppc"]:
        x, y = a["ppc"][k]["table2_chi2"], b["ppc"][k]["table2_chi2"]
        out.append((f"{k}: posterior predictive p (Table 2)", round(x, 2), round(y, 2),
                    (0.01 < x < 0.99) == (0.01 < y < 0.99)))
    return out


CHECKS = dict(v9=check_v9, v10=check_v10, v11=check_v11, v12=check_v12)


def compare(ship, repro):
    stages = {}
    for f in sorted(glob.glob(os.path.join(ship, "stage_*.json"))):
        name = os.path.basename(f)[6:-5]
        g = os.path.join(repro, os.path.basename(f))
        if not os.path.exists(g):
            stages[name] = dict(cls="MISSING")
            continue
        sa, sb = json.load(open(f)), json.load(open(g))
        cls, n, worst = classify_stage(sa["data"], sb["data"])
        row = dict(cls=cls, differing_fields=n, worst_relative=worst,
                   code_hash_identical=sa.get("code_hash") == sb.get("code_hash"))
        if cls == "DIFFERENT" and name in MCMC:
            chk = CHECKS[name](sa["data"], sb["data"])
            row["conclusions"] = [dict(item=i, shipped=x, reproduced=y, ok=bool(o)) for i, x, y, o in chk]
            row["cls"] = "statistical" if all(o for *_, o in chk) else "DIFFERENT"
        if not row["code_hash_identical"]:
            row["cls"] = "DIFFERENT"
        stages[name] = row
    nums = {}
    na = json.load(open(os.path.join(ship, "numbers.json")))
    pb_ = os.path.join(repro, "numbers.json")
    nb = json.load(open(pb_)) if os.path.exists(pb_) else {}
    lin = json.load(open(os.path.join(ship, "lineage.json"))) if os.path.exists(os.path.join(ship, "lineage.json")) else {}
    for k in sorted(set(na) | set(nb)):
        if na.get(k) == nb.get(k):
            continue
        st = lin.get(k, {}).get("stage", "?")
        scls = stages.get(st, {}).get("cls", "?")
        cls = scls if scls in ("statistical", "floating-point") else "DIFFERENT"
        if scls == "floating-point" or (_rel(na.get(k), nb.get(k)) < 1e-3 and scls != "DIFFERENT"):
            cls = "floating-point" if scls != "statistical" else "statistical"
        nums[k] = dict(shipped=na.get(k), reproduced=nb.get(k), stage=st, cls=cls)
    ok = all(v["cls"] in ("identical", "timing-only", "floating-point", "statistical") for v in stages.values()) and \
        all(v["cls"] != "DIFFERENT" for v in nums.values()) and bool(nb)
    return dict(ok=ok, stages=stages, numbers_differing=nums, numbers_compared=len(set(na) | set(nb)),
                numbers_identical=len(set(na) | set(nb)) - len(nums))


def write_md(res, path, title):
    from collections import Counter
    c = Counter(v["cls"] for v in res["stages"].values())
    L = [f"# {title}", "", f"Verdict: **{'REPRODUCED' if res['ok'] else 'DIFFERENCES FOUND'}**", "",
         "Stages: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())) + "; reported numbers: "
         f"{res['numbers_identical']} of {res['numbers_compared']} identical.", "",
         "| Stage | Class | Differing fields | Worst relative difference | Code hash identical |", "|---|---|---|---|---|"]
    for k, v in res["stages"].items():
        L.append(f"| {k} | {v['cls']} | {v.get('differing_fields', '-')} | "
                 f"{v.get('worst_relative', 0):.1e} | {'yes' if v.get('code_hash_identical') else 'no'} |")
    for k, v in res["stages"].items():
        if v.get("conclusions"):
            L += ["", f"### {k}: conclusions compared (MCMC stage)", "", "| Item | Shipped | Reproduced | Agrees |",
                  "|---|---|---|---|"]
            L += [f"| {c['item']} | {c['shipped']} | {c['reproduced']} | {'yes' if c['ok'] else '**no**'} |"
                  for c in v["conclusions"]]
    if res["numbers_differing"]:
        L += ["", "### Reported numbers that differ", "", "| Number | Shipped | Reproduced | Stage | Class |",
              "|---|---|---|---|---|"]
        L += [f"| {k} | {v['shipped']} | {v['reproduced']} | {v['stage']} | {v['cls']} |"
              for k, v in res["numbers_differing"].items()]
    L += ["", "Timing-only: only wall-clock or memory fields differ. Floating-point: all other differences below "
          "1e-6 relative (summation order). Statistical: MCMC stages, whose chains diverge under last-digit input "
          "differences, agree on every conclusion listed above within Monte-Carlo tolerances."]
    with open(path, "w") as f:
        f.write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shipped")
    ap.add_argument("reproduced")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    res = compare(a.shipped, a.reproduced)
    out = a.out or os.path.dirname(os.path.abspath(a.reproduced))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "comparison.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    write_md(res, os.path.join(out, "COMPARISON.md"), "Shipped vs reproduced results")
    print(f"{'REPRODUCED' if res['ok'] else 'DIFFERENCES FOUND'} -> {out}/COMPARISON.md")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
