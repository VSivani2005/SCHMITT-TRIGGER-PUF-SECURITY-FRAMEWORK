"""Re-run the study into a temporary folder and compare every generated number
with the shipped reference for the same profile.

    python tools/verify_repro.py --smoke     # ~2 min: installation + determinism check
    python tools/verify_repro.py --quick     # ~6 min
    python tools/verify_repro.py             # full profile (~20 min)

The shipped results/ are never touched. Exit code 0 when every number matches
(identical library versions give identical numbers: all generators are seeded;
other versions may differ in the last digit, reported as differences).
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    prof = "smoke" if "--smoke" in sys.argv else "quick" if "--quick" in sys.argv else "full"
    ref = os.path.join(ROOT, "results", "reference", f"numbers_{prof}.json")
    if prof == "full":
        ref = os.path.join(ROOT, "results", "numbers.json")
    if not os.path.exists(ref):
        print(f"no reference for profile {prof}: {ref}")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, PUF_TWIN_RESULTS=tmp)
        args = [sys.executable, "-m", "twin.run_all"] + ([f"--{prof}"] if prof != "full" else [])
        r = subprocess.run(args, cwd=ROOT, env=env)
        if r.returncode:
            print("run failed")
            return 1
        new = json.load(open(os.path.join(tmp, "numbers.json")))
        man = json.load(open(os.path.join(tmp, "MANIFEST.json")))
    old = json.load(open(ref))
    diff = [(k, old.get(k), new.get(k)) for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]
    print(f"profile {prof}: {len(old)} reference numbers, {len(diff)} differ")
    print("versions:", man["versions"], "python", man["python"])
    for k, a, b in diff[:60]:
        print(f"  {k}: reference {a}  this run {b}")
    return 0 if not diff else 1


if __name__ == "__main__":
    sys.exit(main())
