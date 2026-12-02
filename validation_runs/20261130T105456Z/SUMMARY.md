# Validation summary 20261130T105456Z

Overall: **PASS** (7 checks, 0 failed, 0 warnings) in 274 s
Code hash 6cab911893a4b5ce; Python 3.13.18; numpy 2.5.3, scipy 1.18.1, matplotlib 3.11.2, cryptography 50.0.1, unicorn 2.1.4, capstone 5.0.7, sklearn 1.9.1

| Check | Status | Result | s |
|---|---|---|---|
| 0 results/ untouched | PASS | 63 files; changed 0 | 0.0 |
| 1 tests (unit, property, adversarial, independent, C vs Python) | PASS | 38 passed in 14.25s | 15.0 |
| 2 helper fuzzing (Python, C+ASan/UBSan, emulated M0+) | PASS | 718 cases; failures 0 | 2.2 |
| 3 numerical convergence | PASS | steadiness finite-k error 0.603 -> 0.0006 (log-log slope -1.21); LHS |err| n=16/64/256: 0.175/0.0531/0.0051; CI-width slope -0.516 | 3.3 |
| 4 seed sensitivity (5 seeds) | PASS | BT acc @200 CRPs 92.4 +- 1.4%; key reconstruction 100-100%; key generator's residual bits (median of 3 devices per seed) 26.1-50.1 | 0.6 |
| 5 reproducibility (smoke re-run vs reference) | PASS | 165 reference numbers, 165 generated, 0 differ | 251.9 |
| 6 versioning and data lineage of results/ | PASS | 19 stages, stale (code changed since the stage ran): none; profiles ['full']; 168 numbers, untraced 0, stage-file hash mismatches 0, value mismatches 0 | 0.0 |

results/ was snapshotted (SHA-256 of every file) before and after; check 0 compares them.
Details: summary.json in this folder.
