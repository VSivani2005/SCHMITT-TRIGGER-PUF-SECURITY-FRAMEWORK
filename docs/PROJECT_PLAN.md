# Project plan: scope, contributions, corrections, venues

## 1. Scope (state this in the paper, the talk and to your guide)

This is a **paper-calibrated digital twin**, not a hardware-validated one.
- It is calibrated to the published measurements of five boards from one study (Grossi et al. 2025).
- It can show four things:
  - that it reproduces what was published;
  - that it predicts published quantities it was not fitted to;
  - which parameters the published data can and cannot identify;
  - which conclusions hold across every value of the parameters that are not identified.
- It **cannot** show that it describes boards nobody has measured.

**Software-only requirement: met.**
- Calibration, experiments, applications and the embedded-cost emulation all run in software: Python, C, and an instruction-level emulator.
- `hardware_ready/` is an optional extension for future validation; no result depends on it.

## 2. Evidence classes

Every claim carries one of three labels. The full list is in `results/claims.md`; the paper version is Table `tab:claims`.

| Class | Meaning | Examples |
|---|---|---|
| **S** structural | Independent of the twin's physics; holds for any comparison PUF. | log2 N! bound, transitivity, attack encoding, H_min saturation at m = 5, raw-CRP forgery |
| **C** from the paper's own data | Derived with the paper's own equations and numbers. | 62× noise inconsistency, tie bias |
| **P** conditional | Depends on physics no published measurement constrains; reported over a sweep, with the hardware test that would falsify it. | Supply / temperature / aging robustness, key entropy, corner enrolment |

## 3. Novelty

Read `docs/RELATED_WORK.md`. In one paragraph:

The building blocks are published prior art:
- the ranking attack and the log2 N! bound (Rührmair 2010, Delvaux 2014);
- group ordering, Lehmer-Gray coding, BCH code offset and hashing (PUFKY 2012);
- multi-condition enrolment (Gao 2019, Yin & Qu 2009);
- GPIO PUF key generation (ioPUF+, Vinko 2023).

What we did not find in the literature, and what you claim:
1. **The method:** a twin calibrated to one published study, with tests that could have failed.
2. **The identifiability result:** only noise-to-mismatch ratios are identifiable from the paper.
3. **The consistency findings** about the base paper.
4. **Robust key design** across unconstrained physics, with four findings:
   - nominal enrolment fails;
   - corner enrolment plus a robust margin is necessary;
   - entropy per instance (median device 22-46 bits, p10-p90 across plausible
     physics) is set by quantities that only hardware can measure;
   - aging of about 1 mV already requires helper refresh.

Phrase novelty as "we found no prior work that…", not "first".

## 4. Corrections made in this revision

Reviewers trust a project that reports its own corrections. These are visible in the code history.

| Issue | Effect | Fix |
|---|---|---|
| Default aging magnitude was 0, so the "10-year aging" key test changed nothing. | The earlier claim that keys survive 10-year aging was unsupported. | Aging is now evaluated only with an explicit magnitude: a direct scan of the chosen configuration, aged pass rates by aging band (V6), `tab:keyunc`. Keys tolerate 0.5 mV and fail from 1 mV. |
| Enrolment used only single-factor stress points. | It missed the combined temperature × supply corners. | Corner enrolment (`STRESS_CORNERS`). The V8 ablation shows corners are necessary but not sufficient. |
| The key configuration was chosen for maximum entropy at the calibrated point. | That choice holds in only 61 % of plausible physics. | Robust selection over 96 Latin-hypercube samples (V6); the chosen configuration holds in 99 %. |
| Key entropy was reported as the minimum over 6-8 devices. | Swings from 16 to 36 bits with the random seed. | Entropy is now estimated on 24-60 devices per setting (enrolment only) and reported as the median and 10th-percentile device. |
| Scale factors in the sweep were sampled uniformly (e.g. drift × 0.25-4). | The "typical" sample carried about twice the calibrated drift, which biased entropy down. | Log-uniform sampling, so × 0.5 and × 2 are equally likely. |
| An aging "boundary" pooled all samples up to a magnitude. | Near-zero samples dominated, overstating tolerance (2.5 mV). | Replaced by the direct scan. |
| The predictive check mixed fitted and held-out metrics. | 12/13 overstated the evidence. | V5 uses held-out quantities only: 6/6 inside the 90 % band. |
| The supply criterion counted noise as supply flips. | Mixed two effects. | Supply excess over the noise floor. |
| A finite-k estimator bias was suspected. | — | Measured at the paper's k = 1000: 0.14 points, negligible (V3). |

## 4b. Version 3: security, lifecycle, Bayesian calibration

Added as new pipeline stages (`n5 n6 n7 n8 cm n9 v9`); the 138 earlier full-profile numbers are
byte-identical. Findings to take into the paper's discussion (numbers: `results/REPORT.md` sections 8-14):

| Finding | Consequence |
|---|---|
| The helper header is not authenticated before use, so crafted 2-bit helpers turn the device into a comparison oracle: full key recovery in about 80 queries, also against uniform failure codes and on the hardened M0+ firmware. | Store a helper anchor (16 bytes of OTP/NVM) or enforce a fixed header policy. Uniform error codes alone do not help. |
| An L = 0 helper makes the device derive a key the attacker knows. | Same fix: anchor or header policy. |
| The hardened firmware still leaks about 60-70 cycles between the oracle's two outcomes in the emulator. | Constant-time claims need a constant-time decoder; report as a residual leak. |
| The key generator's own entropy estimate (h2 of pair agreement) is optimistic: audited H_min(K given W) is about 10 bits lower for the median device. | Quote the audited value; size the key with a hash-based extractor or more pins. |
| Raw-CRP authentication is cloned after one session by a Bradley-Terry model; XOR, DNL-COM, relabelling and stateful use do not fix it once reliability is required. | Only key-based authentication is usable. |
| GCM with a counter nonce that resets at reboot reuses nonces. | Random 96-bit nonces or a persistent counter. |
| Devices reproduce old keys from replayed helpers. | Rollback must be stopped by server epoch revocation (or an updated anchor). |
| Review of version 3 (four issues). | V9 base/corr not converged; Python-vs-firmware countermeasure results not comparable; three different entropy figures; small-nonce zeros over-read. | V9 chains extended until a stated rule holds (status reported); policy and anchor implemented in firmware and the identical attack run on both with 60/24 devices x 2; one per-device entropy table; nonce study with analytic probabilities, 2 M trials, collisions, predictable and reused nonces, and a "simulation is not a proof" statement. |
| Two reference-implementation bugs found by the new tests: an exception on an invalid BCH parameter, and acceptance of trailing bytes (Python and C). | Fixed; listed in the report. |

## 4c. Version 3.1: validation, identifiability, scale, evidence

New stages `n10 v10 v11 v12`, changed `n5 n6 n7 n8 cm n9`; version 3.1 results are archived unchanged in
`results/archive/v3.1/`. Findings for the paper's discussion (numbers: `results/REPORT.md` sections 8-19):

| Finding | Consequence |
|---|---|
| The correlated-threshold model converges under parallel tempering; 94% of the rho_HL posterior lies below 0.4. The 50/50 split reported in 3.1 came from stuck walkers. | Report the corrected weights; rho_HL remains weakly identified, so measure t_H/t_L thresholds on hardware. |
| A refresh that re-runs grouping voids the conditional-entropy bound after one refresh; keeping the enrolled grouping keeps a positive (conservative) bound. | Change the lifecycle refresh to keep the enrolled grouping or rotate keys through the server epoch; cite reusable fuzzy extractors. |
| At 1,500 devices the oracle attack succeeds in one attempt for about 96% of devices; header policy and anchor give 0/1,500. No security metric differs between independent populations. | The attack and the defence are robust to population and seed. |
| The oracle attack is a new instance of the Becker (TDSC 2019) class; Hash(key, helper) alone, rated full protection by Delvaux 2015, does not stop it here. | State it as a new instance, not a new attack class (docs/RELATED_WORK.md). |
| Unseen virtual boards differ from the 40-device emulator by about 1 steadiness point RMS, more than the reporting error. | The discrepancy term is needed; per-board predictions carry this extra spread. |
| The Student-t averaging approximation in the heavy model is accurate to about 1.2 points in pair probability (worst at A = 1). | Stated as an approximation. |
| Doubling the V9 emulator (40 -> 80 devices) keeps the WAIC ranking (heavy < base < white) and every published-value verdict, but the heavy model's margin over base shrinks from about 29 to about 8; cell-level emulator error up to 0.4 points. | Claim "heavy-tailed noise fits best" without quoting the margin as large; enlarge the emulator for the paper's final numbers. |

## 5. Before submission

- [ ] `python -m twin.run_all` (full profile), then `python tools/check_paper.py`. The check must report zero errors and no "smoke"/"quick" warning.
- [ ] `python tools/verify_repro.py --smoke` in a clean environment.
- [ ] `python tools/validate_all.py`: the summary in `validation_runs/<time>/SUMMARY.md` must say PASS.
- [ ] `python tools/reproduce_full.py` once on a clean machine: REPRODUCTION.md must say REPRODUCED.
- [ ] Email the base paper's authors about the σ used in Figs. 9-12 and their tie rule. Either answer strengthens the paper.
- [ ] Decide single- or double-blind with the venue. For a camera-ready build, fill `paper/authors.tex` and run `tools/check_paper.py --camera`.
- [ ] Agree the "paper-calibrated, not hardware-validated" framing with your guide.
- [ ] Read in full the papers marked "not read in full" in `docs/RELATED_WORK.md` that the paper cites for specific claims, especially Rührmair 2010.

## 6. Venues (verify every deadline on the call for papers)

| Venue | Fit | Approx. deadline |
|---|---|---|
| IEEE CONECCT 2027 | Student-friendly; accepts simulation studies | ~Dec 2026 (verify) |
| IEEE IOLTS 2027 | Reliability / test angle | ~Feb 2027 (verify) |
| ISVLSI / GLSVLSI 2027 | Hardware security track | ~Mar 2027 (estimate) |
| AsianHOST / iSES 2027 | Hardware-security audience; values the audit and the robust-design finding | ~Jul 2027 (estimate) |
| IEEE Access | Same journal as the base paper; rolling submission | any time |

## 7. If you later get one board

`hardware_ready/` implements every falsification test in `results/claims.md`:
- 3.0 / 3.3 / 3.6 V sweeps;
- 5 / 65 °C reads;
- corner enrolment;
- t_H / t_L threshold extraction.

One board turns the strongest **P** claims into measured results.
