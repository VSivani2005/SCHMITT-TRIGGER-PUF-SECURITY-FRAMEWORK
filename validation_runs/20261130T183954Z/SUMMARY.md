# Validation summary 20261130T183954Z

Overall: **FAIL** (11 checks, 1 failed, 0 warnings) in 427 s
Code hash 776a2c191c6e4f5d; Python 3.13.18; numpy 2.5.3, scipy 1.18.1, matplotlib 3.11.2, cryptography 50.0.1, unicorn 2.1.4, capstone 5.0.7, sklearn 1.9.1

| Check | Status | Result | s |
|---|---|---|---|
| 0 results/ untouched | PASS | 150 files; changed 0 | 0.0 |
| 1 tests (unit, property, adversarial, independent, C vs Python) | PASS | 56 passed in 15.74s | 16.6 |
| 2 helper fuzzing (Python, C+ASan/UBSan, emulated M0+) | PASS | 718 cases; failures 0 | 2.8 |
| 3 numerical convergence | PASS | steadiness finite-k error 0.603 -> 0.0006 (log-log slope -1.21); LHS |err| n=16/64/256: 0.175/0.0531/0.0051; CI-width slope -0.516 | 2.8 |
| 3b conclusion convergence (bigger simulations) | PASS | emulator 40->80 devices: WAIC ranking heavy < base < white -> heavy < base < white (unchanged); published-value verdicts unchanged; cell-level Table 2 change 20->40 / 40->80: 1.28 / 0.41 points (emulator Monte-Carlo error, reported as a limitation); H_min(K|W) median at 300 / 600 devices: 24.1 / 24.8 bits (change 0.7 < 1) | 32.4 |
| 4 seed sensitivity (5 seeds) | PASS | BT acc @200 CRPs 92.4 +- 1.4%; key reconstruction 100-100%; key generator's residual bits (median of 3 devices per seed) 26.1-50.1 | 0.2 |
| 4b multi-population reproducibility (N10) | PASS | 5 populations, 1500 devices, 12 metrics; seed-sensitive (homogeneity p < 0.01): none | 0.0 |
| 5 reproducibility (smoke re-run vs reference) | FAIL | 176 reference numbers, 200 generated, 24 differ | 371.7 |
| 6 versioning and data lineage of results/ | PASS | 23 stages, stale (code changed since the stage ran): none; profiles ['full']; 207 numbers, untraced 0, stage-file hash mismatches 0, value mismatches 0 | 0.0 |
| 7 evidence audit (Q1) | PASS | 207 numbers classified (assumption-dependent 28, derived 37, metadata 10, simulated 132); unclassified 0; published-input fingerprint matches; published values reproduced by heavy: 40/42 | 0.0 |
| 8 Bayesian convergence (V9 + V12) | PASS | V9 converged: base, white, heavy; correlated model by parallel tempering: converged (rank R-hat 1.004, bulk/tail ESS 10657/8349) | 0.0 |

results/ was snapshotted (SHA-256 of every file) before and after; check 0 compares them.
Details: summary.json in this folder.
