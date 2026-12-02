"""Full reproduction from a clean installation.

    python tools/reproduce_full.py                 # full profile (~3-4 h)
    python tools/reproduce_full.py --profile smoke # ~10 min, against results/reference/numbers_smoke.json
    python tools/reproduce_full.py --keep          # keep the temporary folder

Steps
  1  copy the source tree (no results, no build folders, no caches) to a new folder
  2  create a fresh virtual environment there and install requirements-lock.txt
  3  run every experiment from scratch (python -m twin.run_all [--smoke]) into that folder
  4  compare with the shipped results (strict, then classified by tools/compare_runs.py:
     timing-only, floating-point, MCMC compared on conclusions, or DIFFERENT):
       - every number in numbers.json (exact string match)
       - every stage's data (canonical JSON SHA-256; timings and environment fields excluded)
       - every stage's code hash
  5  write validation_runs/<UTC time>/REPRODUCTION.md and reproduction.json

It never writes to results/.
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {"results", "validation_runs", ".git", "__pycache__", ".pytest_cache", ".hypothesis"}


def _ignore(d, names):
    return [n for n in names if n in SKIP or n.startswith("build") or n.endswith(".pyc") or n == "c_harness"]


def canon(stage):
    d = stage.get("data")
    return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()


def run(cmd, cwd, env, log):
    with open(log, "a") as f:
        f.write(f"\n$ {' '.join(cmd)}\n")
        f.flush()
        r = subprocess.run(cmd, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode:
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(cmd)}; see {log}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="full", choices=["smoke", "quick", "full"])
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--workdir", default=None)
    a = ap.parse_args()
    t0 = time.time()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = os.path.join(ROOT, "validation_runs", stamp)
    os.makedirs(out_dir, exist_ok=True)
    log = os.path.join(out_dir, "reproduction.log")
    work = a.workdir or tempfile.mkdtemp(prefix="puf_twin_repro_")
    src = os.path.join(work, "src")
    shutil.copytree(ROOT, src, ignore=_ignore)
    venv = os.path.join(work, "venv")
    run([sys.executable, "-m", "venv", venv], work, os.environ.copy(), log)
    py = os.path.join(venv, "bin", "python")
    run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"], work, os.environ.copy(), log)
    run([py, "-m", "pip", "install", "-q", "-r", os.path.join(src, "requirements-lock.txt")], work, os.environ.copy(), log)
    res = os.path.join(work, "results")
    env = dict(os.environ, PUF_TWIN_RESULTS=res, PYTHONWARNINGS="ignore")
    env.pop("PYTHONPATH", None)
    cmd = [py, "-m", "twin.run_all"] + ([f"--{a.profile}"] if a.profile != "full" else [])
    t1 = time.time()
    run(cmd, src, env, log)
    run_secs = time.time() - t1
    # ---- compare
    ship = os.path.join(ROOT, "results")
    ref_nums = (json.load(open(os.path.join(ship, "numbers.json"))) if a.profile == "full" else
                json.load(open(os.path.join(ship, "reference", f"numbers_{a.profile}.json"))))
    new_nums = json.load(open(os.path.join(res, "numbers.json")))
    num_diff = {k: (ref_nums.get(k), new_nums.get(k)) for k in sorted(set(ref_nums) | set(new_nums))
                if ref_nums.get(k) != new_nums.get(k)}
    stage_rows = []
    if a.profile == "full":
        for f in sorted(glob.glob(os.path.join(ship, "stage_*.json"))):
            name = os.path.basename(f)
            g = os.path.join(res, name)
            s0 = json.load(open(f))
            s1 = json.load(open(g)) if os.path.exists(g) else None
            stage_rows.append(dict(stage=s0["stage"], data_identical=bool(s1) and canon(s0) == canon(s1),
                                   code_hash_identical=bool(s1) and s0.get("code_hash") == s1.get("code_hash"),
                                   shipped_seconds=s0.get("seconds"), reproduced_seconds=(s1 or {}).get("seconds")))
    ok = not num_diff and all(r["data_identical"] and r["code_hash_identical"] for r in stage_rows)
    if a.profile == "full":                     # classify differences (timing / floating point / MCMC statistics)
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import compare_runs as CR
        cmp_ = CR.compare(ship, res)
        CR.write_md(cmp_, os.path.join(out_dir, "COMPARISON.md"), "Shipped vs clean-install reproduction")
        with open(os.path.join(out_dir, "comparison.json"), "w") as f:
            json.dump(cmp_, f, indent=1, default=str)
        ok = cmp_["ok"]
    summ = dict(timestamp_utc=stamp, profile=a.profile, ok=ok, numbers_compared=len(set(ref_nums) | set(new_nums)),
                numbers_differing=num_diff, stages=stage_rows, run_seconds=run_secs, total_seconds=time.time() - t0,
                python=sys.version.split()[0], workdir=work if a.keep else None)
    with open(os.path.join(out_dir, "reproduction.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    L = [f"# Clean-install reproduction {stamp}", "",
         f"Profile **{a.profile}**: **{'REPRODUCED' if ok else 'DIFFERENCES FOUND'}**",
         f"Fresh virtual environment from requirements-lock.txt; source copied without results; run time "
         f"{run_secs/60:.1f} min.", "",
         f"* numbers compared: {summ['numbers_compared']}, differing: {len(num_diff)}"]
    if num_diff:
        L += ["", "| Number | Shipped | Reproduced |", "|---|---|---|"] + \
             [f"| {k} | {a_} | {b_} |" for k, (a_, b_) in list(num_diff.items())[:200]]
    if stage_rows:
        L += ["", "| Stage | Data identical | Code hash identical | Shipped s | Reproduced s |", "|---|---|---|---|---|"]
        L += [f"| {r['stage']} | {'yes' if r['data_identical'] else '**no**'} | "
              f"{'yes' if r['code_hash_identical'] else '**no**'} | {r['shipped_seconds'] or 0:.0f} | "
              f"{r['reproduced_seconds'] or 0:.0f} |" for r in stage_rows]
    with open(os.path.join(out_dir, "REPRODUCTION.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    if not a.keep:
        shutil.rmtree(work, ignore_errors=True)
    print(f"-> {os.path.relpath(out_dir, ROOT)}/REPRODUCTION.md ({'REPRODUCED' if ok else 'DIFFERENCES'})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
