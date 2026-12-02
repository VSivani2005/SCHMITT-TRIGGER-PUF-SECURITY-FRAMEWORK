"""Check the manuscript against the generated results before every build.

    python tools/check_paper.py              # submission check
    python tools/check_paper.py --camera     # camera-ready: author fields must be filled

Checks
  1. every \\NumXxx used in paper/main.tex is defined in results/numbers.tex
  2. no stray digits in the prose that are not inside a macro, an equation,
     a citation/label/ref, or an allow-listed constant from the base paper
  3. every \\cite key exists in refs.bib, and refs.bib has no VERIFY / TODO
  4. figures referenced exist in results/
  5. the results come from the full profile (warn otherwise)
  6. author block: anonymous, or (with --camera) all fields filled
Exit code 1 on any error.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAPER = os.path.join(ROOT, "paper")
RES = os.path.join(ROOT, "results")

# numbers that are facts of the base paper or of the method, not results of ours
ALLOWED = {"64.15", "0.56", "0.02", "94", "15", "92", "10", "5", "65", "3.0", "3.6", "3.3", "1", "2", "3",
           "435", "30", "128", "1000", "1.6", "25", "14", "9", "12", "11", "222", "125", "4", "0.5", "0.2",
           "1952", "0", "90", "6", "7", "8", "100", "13", "16", "64", "95"}


def strip_nonprose(t):
    t = re.sub(r"(?m)%.*$", "", t)                                   # comments
    t = re.sub(r"\\begin\{(align|equation)\*?\}.*?\\end\{\1\*?\}", " ", t, flags=re.S)
    t = re.sub(r"\$[^$]*\$", " ", t)                                 # inline math
    t = re.sub(r"\\(cite|ref|label|includegraphics|input|graphicspath|url|bibliography\w*|IfFileExists)"
               r"(\[[^\]]*\])?\{[^}]*\}", " ", t)
    t = re.sub(r"\\Num[A-Za-z]+", " ", t)
    t = re.sub(r"\\documentclass.*?\\begin\{document\}", " ", t, flags=re.S)
    return t


def main():
    camera = "--camera" in sys.argv
    err, warn = [], []
    tex = open(os.path.join(PAPER, "main.tex")).read()
    numpath = os.path.join(RES, "numbers.tex")
    if not os.path.exists(numpath):
        print("ERROR: results/numbers.tex missing: run python -m twin.run_all first")
        return 1
    defined = set(re.findall(r"\\newcommand\{\\Num([A-Za-z]+)\}", open(numpath).read()))
    used = set(re.findall(r"\\Num([A-Za-z]+)", tex))
    for m in sorted(used - defined):
        err.append(f"\\Num{m} used in main.tex but not generated (re-run twin.run_all)")
    vals = json.load(open(os.path.join(RES, "numbers.json")))
    for m in sorted(used & defined):
        if vals.get(m) in ("nan", "n/a", ""):
            err.append(f"\\Num{m} is '{vals.get(m)}' (stage missing or failed)")

    prose = strip_nonprose(tex)
    for tok in sorted(set(re.findall(r"(?<![\w.\\-])(\d+(?:\.\d+)?)(?![\w.])", prose))):
        if tok not in ALLOWED and not re.fullmatch(r"(19|20)\d\d", tok):
            ctx = re.search(r".{0,40}" + re.escape(tok) + r".{0,20}", prose.replace("\n", " "))
            err.append(f"typed number '{tok}' in prose: make it a \\Num macro or allow-list it ({ctx.group(0).strip() if ctx else ''})")

    bib = open(os.path.join(PAPER, "refs.bib")).read()
    keys = set(re.findall(r"@\w+\{([^,]+),", bib))
    for c in re.findall(r"\\cite\{([^}]*)\}", tex):
        for k in c.split(","):
            if k.strip() not in keys:
                err.append(f"citation '{k.strip()}' not in refs.bib")
    for bad in ("VERIFY", "TODO", "FIXME"):
        if bad in bib:
            err.append(f"refs.bib contains {bad}")
    if re.search(r"\\todo\{|TODO", tex):
        err.append("main.tex contains TODO")

    for f in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]*)\}", tex):
        if not os.path.exists(os.path.join(RES, f)):
            err.append(f"figure {f} missing from results/")

    man = os.path.join(RES, "MANIFEST.json")
    if os.path.exists(man):
        prof = json.load(open(man)).get("profile")
        if prof != "full":
            warn.append(f"results come from the '{prof}' profile, not 'full': numbers are not the paper's")
    else:
        err.append("results/MANIFEST.json missing")

    auth = open(os.path.join(PAPER, "authors.tex")).read()
    anonymous = re.search(r"^\\anonymoustrue", auth, re.M) is not None
    if camera:
        if anonymous:
            err.append("camera-ready build but authors.tex still says \\anonymoustrue")
        for fld in ("AuthorOne", "Dept", "Institution", "Campus", "Email"):
            m = re.search(r"\\newcommand\{\\%s\}\{([^}]*)\}" % fld, auth)
            if not m or not m.group(1).strip():
                err.append(f"camera-ready: \\{fld} is empty in authors.tex")
    elif not anonymous:
        warn.append("authors.tex is not anonymous: fine for single-blind venues only")

    for w in warn:
        print("WARN :", w)
    for e in err:
        print("ERROR:", e)
    print(f"{len(used)} number macros used, {len(err)} errors, {len(warn)} warnings")
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
