# Digital-twin study of the GPIO Schmitt-trigger PUF: results

All numbers are **simulated** with a digital twin calibrated to Grossi et al., IEEE Access 13 (2025). Profile: **full**. This is a paper-calibrated twin, not a hardware-validated one.

Evidence classes used below: **[S]** structural (independent of the twin's physics), **[C]** from the paper's own data, **[P]** conditional prediction (depends on physics no published measurement constrains; always reported over a sweep). See `claims.md`.

## 1. Calibration and validation
* width 178.2 mV, pin mismatch sigma_v 4.15 mV, white jitter 16.7-63.8 ns per board, Table 2 RMSE 0.17-1.08 points

| Metric | Paper | Twin | Kind |
|---|---|---|---|
| Mean period (us) | 5.48 | 5.48 | fitted |
| Uniformity, 5 boards (%), random tie-break | 49.92-50.09 | 49.89-50.34 | check |
| Randomness, min (%), random tie-break | 99.74 | 99.03 | check |
| Uniformity with strict '>' (ties -> 0) | - | 48.72-49.57 | finding |
| Steadiness A=1, mean of 5 (%) | 86.32 | 88.37 (MC 88.50) | fitted |
| Steadiness A=10, mean of 5 (%) | 94.94 | 96.21 (MC 96.43) | fitted |
| Steadiness A=50, mean of 5 (%) | 97.39 | 98.10 (MC 98.19) | fitted |
| Steadiness A=100, mean of 5 (%) | 97.97 | 98.50 | fitted |
| Steadiness A=500, mean of 5 (%) | 99.01 | 98.98 | fitted |
| Steadiness A=1000, mean of 5 (%) | 99.33 | 99.10 | fitted |
| Reliability, 100% pairs (%) | 94.86 | 95.98 | fitted |
| Reliability, 95% pairs (%) | 96.92 | 97.52 | fitted |
| Reliability, 90% pairs (%) | 98.11 | 98.36 | fitted |
| Reliability, 85% pairs (%) | 98.88 | 98.74 | fitted |
| Reliability, 80% pairs (%) | 99.45 | 99.04 | fitted |
| lambda (us/degC^1.6), mean | -1.43e-3 | -1.43e-03 | fitted |
| Eq. 14 fit R^2, min | >= 0.99 | 0.999 | check |
| Uniqueness, m=5 (%) | 49.75 +/- 1.17 | 52.12 +/- 1.02 | check |
| H_min, m=5 | 0.56 +/- 0.02 | 0.593 +/- 0.016 | check |
| LR attack, raw challenge word (%) | 64.15 | 65.46 | check |
| Acceptable CRPs @1e-7, A=1 (%) | 15 | 0.0-0.0 | check |
| Acceptable CRPs @1e-7, A=1000 (%) | > 92 | 0.4-12.0 | check |

**Held-out predictive check (V5)** -- only quantities never used in fitting: 6/6 inside the 90% band.
* uniqueness: paper 49.75, twin 50.261 [47.199, 53.182], percentile 41
* hmin: paper 0.56, twin 0.565 [0.520, 0.609], percentile 46
* uniformity_min: paper 49.92, twin 49.719 [49.439, 49.958], percentile 91
* uniformity_max: paper 50.09, twin 50.280 [50.063, 50.568], percentile 8
* lr_raw_word: paper 64.15, twin 63.700 [59.481, 66.299], percentile 60
* r2_min: paper 0.99, twin 1.000 [1.000, 1.000], percentile 0
* (Fitted quantities are also inside their bands for 10/11, but that is in-sample and is not evidence.)

**Statistical validation (V1-V4, V7)**
* V1 held-out averaging: fit noise on A<=50, predict A>=100. RMSE white+drift 1.30, white-only 0.70, drift-only 6.05 points. Leave-one-A-out: white+drift 1.63 vs white-only 1.94. Drift-only is rejected; the drift term is needed for the long-average plateau but cannot be predicted from short averages alone.
* V2 cross-board: fit reliability on PUF#3, predict PUF#5 and vice versa: RMSE 0.48-0.57 points, vs 0.45 between the two real boards.
* V3 identifiability: synthetic Table-2 rows through the paper's own estimator. sigma_w recovered within 12% (median) using population pin gaps, 4% with the board's own gaps; sigma_d within 92% / 37% (weakly identified). Scaling sigma_v, sigma_w, sigma_d together changes Table 2 by at most 0.03 points: only ratios are identifiable. Finite-k bias at the paper's k = 1000: 0.14 points.
* V4 sigma_v rests on 3 pin means (95% CI x0.52-x6.3). Re-calibrating everything for sigma_v x0.5-x2 keeps noise/mismatch at 8.98-9.01, temperature flips at 5.4-5.6%, median-device key bits at 35.7-36.8.
* V7 heavy-tailed noise (Student-t, same variance): worst-device key failure up to 0%, entropy down to 33.0 bits.

### [C] Internal inconsistency of the published noise figures
Table 2 requires a single-measurement noise of 37.9 ns (giving 0.0% / 1.8% acceptable CRPs at 1e-7 for A = 1 / 1000); Figs. 9-12 require 0.61 ns (x62, below the 10 ns counter LSB), which would give steadiness 99.8% at A = 1.
### [C] Tie bias: strict `>` gives uniformity 48.72-49.57%; random tie-break 49.89-50.34%.

## 2. [P] Characterisation and robustness (unconstrained physics swept)
* threshold recovery from t_H/t_L + RC sweep: 0.13-0.22 mV RMS (twin only)
* t_H vs t_L order agreement 85-98%; P vs D-bP 49.7-50.4%
* supply 3.0-3.6 V: P flips 1.1-1.7% vs floor 0.89%; t_L 1.54% for every kappa. Over the sampled physics, supply adds <= 1 point in 81% of samples; temperature disturbs more than supply in 100%.
* temperature 5-65 degC: P flips 3.6-4.9%, D-bP 15.7-28.3%
* aging 5/10/20 mV at 10 y (assumed): 9.1/16.8/31.0% pair flips

## 3. [S] Security audit
* entropy <= 107.7 bits; noise ceiling 94.4%; BT reaches it from ~435 bits; merge sort 112 adaptive queries; unseen pairs 98.9%; transitivity 61.1%; raw-word LR 65.46% (paper 64.15).
* H_min of ideal bits: 0.561 at m = 5, 0.892 at m = 100.
* DNL-COM (negative result): BER 5.7% -> 21.8%, structure-aware attack 98.7%.

## 4. Key generation
* [P] nominal-only enrolment: worst-device failure >= 100% in every configuration at the calibrated point, and >= 50% in 100% of sampled physics.
* [P] corner enrolment, robust choice mode~0, margin3, G5, t1 (V6, 96 samples): envelope criterion holds in 99% (95% CI lower bound 94%); median-device entropy p10/median/p90 22.0/35.1/45.6 bits (38.7 at the calibrated point) -> 4 (median) to 6 (p10) 30-pin instances for 128 bits. Aging scan at the calibrated point: keys tolerate a 10-year mean threshold shift of 0.5 mV and fail from 1 mV: helper refresh needed.
  * mode0/margin2/G5/t1: envelope OK 61% [51, 71], bits p10/med/p90 26.8/38.9/50.4, aged OK by band (<1/1-5/>5 mV) 60% (n=5) / 16% (n=19) / 0% (n=72)
  * mode0/margin3/G5/t1: envelope OK 99% [94, 100], bits p10/med/p90 22.0/35.1/45.6, aged OK by band (<1/1-5/>5 mV) 100% (n=5) / 37% (n=19) / 0% (n=72)
  * mode0/margin2/G4/t1: envelope OK 71% [61, 80], bits p10/med/p90 24.2/37.1/50.5, aged OK by band (<1/1-5/>5 mV) 60% (n=5) / 11% (n=19) / 0% (n=72)
  * mode0/margin1/G5/t2: envelope OK 40% [30, 50], bits p10/med/p90 26.4/35.4/47.1, aged OK by band (<1/1-5/>5 mV) 20% (n=5) / 5% (n=19) / 0% (n=72)
  * mode0/margin2/G5/t3: envelope OK 100% [96, 100], bits p10/med/p90 14.8/24.9/36.4, aged OK by band (<1/1-5/>5 mV) 100% (n=5) / 42% (n=19) / 0% (n=72)
* calibrated: envelope 0.0%, aged 0.0%, bits median/p10 device 38.7/22.7
* kappa 0 (fixed thresholds): envelope 0.0%, aged 0.0%, bits median/p10 device 37.1/20.7
* kappa 1 (ratiometric): envelope 0.0%, aged 0.0%, bits median/p10 device 39.2/23.0
* rho_HL 0.9: envelope 0.0%, aged 0.0%, bits median/p10 device 20.6/7.4
* temp split 0: envelope 0.0%, aged 0.0%, bits median/p10 device 38.8/23.0
* 2x temperature spread: envelope 0.0%, aged 0.0%, bits median/p10 device 29.5/19.2
* aging 2 mV / 0.5 mV (10 y): envelope 0.0%, aged 100.0%, bits median/p10 device 38.7/22.7
* aging 5 mV / 1 mV (10 y): envelope 0.0%, aged 100.0%, bits median/p10 device 38.7/22.7
* aging 20 mV / 5 mV (10 y): envelope 0.0%, aged 100.0%, bits median/p10 device 38.7/22.7
* [P] enrolment ablation (24 samples, aging off): mode0/margin3/G5/t1 single-factor: 92% OK, median bits 36.5; mode0/margin3/G5/t1 corners: 100% OK, median bits 33.5; mode0/margin2/G5/t1 single-factor: 17% OK, median bits 41.3; mode0/margin2/G5/t1 corners: 71% OK, median bits 38.2

## 5. Applications
* A1 identification, 1000 devices: rank-1 100.0%, EER 0.00%, d' 7.4
* A2 key-based mutual authentication + AES-GCM: 100.00% of 2000 sessions
* A3 raw-CRP authentication: forgery 96% after 1 session, 100% after 2

## 6. Embedded cost (emulated Cortex-M0+, not measured)
* 2.7 kB flash, 774 B static RAM, 1.2 kB max stack; success path 63k instructions, 88k cycles = 0.71 ms at 125 MHz; 0 mismatches vs Python over 10 runs

## Limitations
Simulation only, calibrated to five boards of one study. Per-board noise is identifiable only relative to pin mismatch (V3). Supply ratiometricity, V_H/V_L correlation, the temperature split, loop-delay spread and aging are not constrained by any published measurement: every [P] result is a sweep. The helper data (grouping, code offset) is exposed to helper-data manipulation attacks (Delvaux & Verbauwhede, DATE 2014). Embedded cost is an emulation with an approximate cycle model.

## 8. Helper-data security audit (N5) [S]
* modification: 45576 single-bit flips of genuine helpers; rejected 45576, accepted with the original key 0, accepted with another key 0 (FAR 95% CI upper 0.01%)
* substitution: device B with device A's helper, 10620 attempts, accepted 0, victim key reproduced 0 (status counts {'2': 7524, '1': 3096})
* the SAME crafted-helper attacks against each countermeasure, on the Python reference (60 devices x 2 repetitions) and on the emulated Cortex-M0+ firmware built with the matching option (24 devices x 2 repetitions; same devices, same attack code). Comparison oracle: crafted 2-bit helpers, only success/failure observed. Forced key: an L = 0 helper whose key the attacker computes offline. Genuine: the enrolled helper still works.

  | Countermeasure | Oracle key recovery: Python | Oracle: firmware | Forced key: Python | Forced key: firmware | Genuine helper works (firmware) | Crafted queries reaching the decoder (firmware) |
  |---|---|---|---|---|---|---|
  | none | 118/120 (98%, CI 94.1-99.8%) | 48/48 (100%, CI 92.6-100.0%) | 120/120 (100%, CI 97.0-100.0%) | 48/48 (100%, CI 92.6-100.0%) | 48/48 (100%, CI 92.6-100.0%) | 3740/3740 |
  | uniform codes | 118/120 (98%, CI 94.1-99.8%) | 48/48 (100%, CI 92.6-100.0%) | 120/120 (100%, CI 97.0-100.0%) | 48/48 (100%, CI 92.6-100.0%) | 48/48 (100%, CI 92.6-100.0%) | 3638/3638 |
  | header policy | 0/120 (0%, CI 0.0-3.0%) | 0/48 (0%, CI 0.0-7.4%) | 0/120 (0%, CI 0.0-3.0%) | 0/48 (0%, CI 0.0-7.4%) | 48/48 (100%, CI 92.6-100.0%) | 0/1152 |
  | helper anchor | 0/120 (0%, CI 0.0-3.0%) | 0/48 (0%, CI 0.0-7.4%) | 0/120 (0%, CI 0.0-3.0%) | 0/48 (0%, CI 0.0-7.4%) | 48/48 (100%, CI 92.6-100.0%) | 0/1152 |

  * why the two countermeasure groups differ: uniform failure codes hide WHICH failure occurred and how long it took, but the oracle needs only success versus failure, so it still works (Python and firmware agree). A header policy rejects every helper whose header bytes differ from the enrolled ones, and an anchor rejects every helper whose hash differs; each crafted helper changes the header (G, m, t, mode, beta, L), so it is rejected before decoding. The zero counts are therefore structural (no crafted query reaches the decoder); the trials confirm the implementation, and the Clopper-Pearson upper bounds only reflect the trial count. Attacks that keep the genuine header (bit flips of s or of the tag) are covered by the modification test above and by the tag
  * the version 2 report compared the Python policy/anchor results with a firmware run that had only uniform codes; the firmware now implements the policy (PUFKEY_HEADER_POLICY) and the anchor (PUFKEY_ANCHOR) too: none 2664 B, uniform codes 2676 B, header policy 2720 B, helper anchor 2758 B
* replay of a superseded helper (key rollback):
  * device accepts old helper (no anchor): 100% (n=60)
  * device accepts old helper (anchor updated): 0% (n=60)
  * server accepts rolled-back key (no revocation): 100% (n=60)
  * server accepts rolled-back key (epoch revocation): 0% (n=60)
* malformed helpers (717 fuzz cases): Python exceptions 0, accepted 0; native C under ASan/UBSan: default: 0 crashes, 0 accepted; uniform: 0 crashes, 0 accepted; emulated M0+: 0 memory faults, 0 accepted of 89
  * the fuzzer found that the Python reference raised an unhandled exception on an invalid BCH parameter (m outside 5..8); fixed to reject as the firmware does
  * the adversarial tests found that both implementations accepted a genuine helper with trailing bytes appended (same key, so no key leak, but a non-canonical encoding that defeats byte-equality checks); both now require the exact length
* timing, default firmware (2664 B): success 84818, ecc_fail 44215, tag_fail 56484, oracle_b0 78808, oracle_b1 18007 cycles; ecc_fail vs tag_fail: separability 0.71, gap 12269 cycles; oracle_b1 vs oracle_b0: separability 1.00, gap 60801 cycles; ecc_fail vs success: separability 1.00, gap 40604 cycles
* timing, uniform firmware (2676 B): success 98661, ecc_fail 107452, tag_fail 101035, oracle_b0 79512, oracle_b1 79574 cycles; ecc_fail vs tag_fail: separability 0.62, gap -6417 cycles; oracle_b1 vs oracle_b0: separability 1.00, gap -62 cycles; ecc_fail vs success: separability 0.75, gap -8791 cycles
* entropy: see the single entropy table in section 10 (the key generator's own estimates are listed there separately and are not used for any claim)

## 9. Authentication threats (N6) [S]
These are simulations of protocol runs against a defined attacker, not a security proof: they show the protocol logic and its implementation behave as intended under the attacks listed, and they measure how failures of nonce generation, counters and state break it. The security of the key-based scheme still rests on the standard assumptions about HKDF, HMAC-SHA-256 and AES-GCM, which these runs do not test. A zero count bounds a rate only to about 3/trials; where the true rate is far smaller, the analytic value is the claim.

Key-based scheme (HKDF/HMAC mutual authentication + AES-GCM telemetry):
* replay telemetry, server ignores counter: 100.0% [99.3, 100.0]
* replay telemetry, server checks counter: 0.0% [0.0, 0.7]
* GCM nonce reuse, counter nonces, reboot every 10 sessions: nonce reuse in 66.7% of sessions; plaintext recovered 100.0% [99.9, 100.0]
* GCM nonce reuse, random nonces, reboot every 10 sessions: nonce reuse in 0.0% of sessions; plaintext recovered 0.0% [0.0, 0.0]
* predict device tag from 200 observed exchanges: 0.0% [0.0, 0.2]
* impersonation with random tag: 0.0% [0.0, 0.2]
* desynchronisation, fault prob 0.05: duplicate/stale telemetry accepted 0; next session succeeds 100.0% [95.3, 100.0]
* desynchronisation, fault prob 0.2: duplicate/stale telemetry accepted 0; next session succeeds 100.0% [99.0, 100.0]
* physical clone (other board + victim's helper): 0.0% [0.0, 6.4]

Server nonce size and generation (replay of a recorded device answer):

| Nonce | Recorded sessions | Analytic P(replay) per attempt | Simulated | 95% CI | Trials | Expected attempts |
|---|---|---|---|---|---|---|
| 8-bit | 20 | 0.0753 | 0.0758 | 0.075-0.076 | 2,000,000 | 13.3 |
| 8-bit | 1000 | 0.98 | 0.981 | 0.98-0.98 | 2,000,000 | 1.02 |
| 12-bit | 20 | 0.00487 | 0.00485 | 0.0048-0.005 | 2,000,000 | 205 |
| 12-bit | 1000 | 0.217 | 0.217 | 0.22-0.22 | 2,000,000 | 4.62 |
| 16-bit | 20 | 0.000305 | 0.000307 | 0.00028-0.00033 | 2,000,000 | 3.28e+03 |
| 16-bit | 1000 | 0.0151 | 0.0153 | 0.015-0.015 | 2,000,000 | 66 |
| 20-bit | 20 | 1.91e-05 | 2.05e-05 | 1.5e-05-2.8e-05 | 2,000,000 | 5.24e+04 |
| 20-bit | 1000 | 0.000953 | 0.000967 | 0.00092-0.001 | 2,000,000 | 1.05e+03 |
| 24-bit | 20 | 1.19e-06 | 1e-06 | 1.2e-07-3.6e-06 | 2,000,000 | 8.39e+05 |
| 24-bit | 1000 | 5.96e-05 | 6.9e-05 | 5.8e-05-8.2e-05 | 2,000,000 | 1.68e+04 |
| 32-bit | 20 | 4.66e-09 | 0 | 0-1.8e-06 | 2,000,000 | 2.15e+08 |
| 32-bit | 1000 | 2.33e-07 | 0 | 0-1.8e-06 | 2,000,000 | 4.29e+06 |
| 64-bit | 20 | 1.08e-18 | 0 | 0-1.8e-06 | 2,000,000 | 9.22e+17 |
| 64-bit | 1000 | 5.42e-17 | 0 | 0-1.8e-06 | 2,000,000 | 1.84e+16 |
| 128-bit | 20 | 5.88e-38 | 0 | 0-1.8e-06 | 2,000,000 | 1.7e+37 |
| 128-bit | 1000 | 2.94e-36 | 0 | 0-1.8e-06 | 2,000,000 | 3.4e+35 |

Simulated hits were confirmed end-to-end (the replayed answer passes HMAC verification). Nonce collisions within the server's own sessions (birthday bound):

| Nonce | Sessions | Analytic P(any repeat) | Simulated (lifetimes) |
|---|---|---|---|
| 16-bit | 10000 | 1 | 1 [1, 1] (2000) |
| 16-bit | 1000000 | 1 | - |
| 24-bit | 10000 | 0.949 | 0.949 [0.94, 0.96] (2000) |
| 24-bit | 1000000 | 1 | - |
| 32-bit | 10000 | 0.0116 | 0.009 [0.0053, 0.014] (2000) |
| 32-bit | 1000000 | 1 | - |
| 48-bit | 10000 | 1.78e-07 | - |
| 48-bit | 1000000 | 0.00177 | - |
| 64-bit | 10000 | 2.71e-12 | - |
| 64-bit | 1000000 | 2.71e-08 | - |
| 96-bit | 10000 | 6.31e-22 | - |
| 96-bit | 1000000 | 6.31e-18 | - |
| 128-bit | 10000 | 1.47e-31 | - |
| 128-bit | 1000000 | 1.47e-27 | - |

* predictable: counter nonce, pre-play via the device: 100.0% [99.8, 100.0]
* reused: server RNG re-seeded identically at reboot, replay first session: 100.0% [99.8, 100.0]
* reused: server RNG freshly seeded at reboot, replay first session: 0.0% [0.0, 0.2]
* reading: replay probability per attempt is about R/2^b, so an attacker who can make many attempts breaks small nonces regardless of how many trials show zero; 16-bit nonces fall after ~2^16/R attempts. Use 128-bit random nonces from a properly seeded generator; counters or re-seeded generators make the nonce predictable or repeated and replay then succeeds every time
Raw-CRP scheme (tau = 20 of 128 bits for FRR 1%):
* lookup replay: after 1 session(s) 0.0% [0.0, 4.5], after 2 session(s) 1.2% [0.0, 6.8], after 3 session(s) 16.2% [8.9, 26.2], after 5 session(s) 98.8% [93.2, 100.0], after 10 session(s) 100.0% [95.5, 100.0]
* Bradley-Terry clone: after 1 session(s) 100.0% [95.5, 100.0], after 2 session(s) 100.0% [95.5, 100.0], after 3 session(s) 100.0% [95.5, 100.0], after 5 session(s) 100.0% [95.5, 100.0], after 10 session(s) 100.0% [95.5, 100.0]

## 10. Conditional entropy and leakage, H_min(K | W) (N7) [P]
The single authoritative entropy table. Every row is computed per device on the same 300 enrolled devices and summarised over devices. Use these values; do not mix them with the key generator's own estimates below.

| # | Stage | Definition | Median device (bits) | 10th-percentile device (bits) |
|---|---|---|---|---|
| 1 | raw response entropy | upper bound: two independent uniform orderings of N pins, 2 log2 N! | 215.4 | 215.4 |
| 2 | after grouping | orderings kept by the helper's groups, if in-group orders were uniform: sum log2 g! | 64.4 | 44.2 |
| 3 | after in-group bias | measured per-digit min-entropy of the Lehmer digits over the device population | 61.4 | 41.6 |
| 4 | after feature dependence | H_min(A) + H_min(B | A): feature B digits predicted from the order of feature A | 30.8 | 20.0 |
| 5 | after metadata leakage | minus digits predictable from public helper fields (significant at p < 0.01) | 30.8 | 20.0 |
| 6 | after BCH helper-data leakage | minus n - k bits disclosed by the code offset s: H_min(K | W) | 23.8 | 14.0 |
| 7 | **final conservative conditional key entropy** | 10th-percentile device of H_min(K | W): nine devices in ten have at least this much conditional min-entropy | - | **14.0** |

* key generator's own estimates on the same devices (median; NOT used for claims): naive ordering 64.4, h2-adjusted 41.1, residual after BCH 34.1 bits. The h2 adjustment assumes feature B adds h2(pair agreement) bits per bit, which overstates it: B adds only 0.43 bits given A. (Earlier drafts quoted 30.9 bits: the same residual estimate on the 12 N5 devices. It is superseded by this table.)
* the Lehmer encoding length L = 74.0 bits is a bit count, not an entropy
* exact offline attack on an enumerable instance (N=10, G=2, BCH m=6, t=2; 40 devices): median log2 guesswork 7.3 bits with t_H/t_L agreement scoring, 14.6 with validity pruning only; key generator's residual 5.4; naive bound 15.6

## 11. Unified modelling-attack benchmark (N8) [S]
* LR on raw challenge word (paper), A=1, 1600 CRPs: acc 64.3% (95% CI 60.2-67.9), balanced 64.3%, AUC 0.696, at 65 degC/3.0 V 60.8%; CRPs for 90/95%: None/None; fit 2.8 ms
* LR on raw challenge word (paper), A=16, 1600 CRPs: acc 64.0% (95% CI 59.8-67.7), balanced 64.0%, AUC 0.696, at 65 degC/3.0 V 60.5%; CRPs for 90/95%: None/None; fit 3.4 ms
* Bradley-Terry (LR on e_i - e_j), A=1, 1600 CRPs: acc 97.2% (95% CI 96.1-98.2), balanced 97.2%, AUC 0.997, at 65 degC/3.0 V 87.8%; CRPs for 90/95%: 200/800; fit 3.6 ms
* Bradley-Terry (LR on e_i - e_j), A=16, 1600 CRPs: acc 97.5% (95% CI 96.7-98.2), balanced 97.5%, AUC 0.998, at 65 degC/3.0 V 87.2%; CRPs for 90/95%: 200/800; fit 3.9 ms
* regularised ranking (BT, CV-tuned L2), A=1, 1600 CRPs: acc 97.4% (95% CI 96.5-98.2), balanced 97.4%, AUC 0.997, at 65 degC/3.0 V 88.0%; CRPs for 90/95%: 200/800; fit 25.5 ms
* regularised ranking (BT, CV-tuned L2), A=16, 1600 CRPs: acc 96.8% (95% CI 95.7-97.8), balanced 96.8%, AUC 0.997, at 65 degC/3.0 V 87.8%; CRPs for 90/95%: 200/800; fit 24.1 ms
* random forest (one-hot i, j), A=1, 1600 CRPs: acc 92.9% (95% CI 91.7-94.2), balanced 92.9%, AUC 0.982, at 65 degC/3.0 V 86.5%; CRPs for 90/95%: 800/None; fit 564.4 ms
* random forest (one-hot i, j), A=16, 1600 CRPs: acc 92.7% (95% CI 91.4-93.8), balanced 92.7%, AUC 0.983, at 65 degC/3.0 V 86.2%; CRPs for 90/95%: 800/None; fit 533.5 ms
* gradient boosting (one-hot i, j), A=1, 1600 CRPs: acc 94.5% (95% CI 93.6-95.3), balanced 94.5%, AUC 0.986, at 65 degC/3.0 V 86.7%; CRPs for 90/95%: 800/None; fit 601.9 ms
* gradient boosting (one-hot i, j), A=16, 1600 CRPs: acc 94.5% (95% CI 93.6-95.3), balanced 94.5%, AUC 0.990, at 65 degC/3.0 V 86.8%; CRPs for 90/95%: 800/None; fit 510.2 ms
* MLP (one-hot i, j), A=1, 1600 CRPs: acc 95.1% (95% CI 94.0-96.1), balanced 95.1%, AUC 0.991, at 65 degC/3.0 V 87.3%; CRPs for 90/95%: 400/1600; fit 1030.3 ms
* MLP (one-hot i, j), A=16, 1600 CRPs: acc 96.0% (95% CI 95.2-96.8), balanced 96.0%, AUC 0.995, at 65 degC/3.0 V 87.0%; CRPs for 90/95%: 400/1600; fit 635.8 ms
* adaptive comparison attack (merge sort, 1 vote(s) per query): 112 queries, acc 91.8%, at 65 degC/3.0 V 85.5%
* adaptive comparison attack (merge sort, 3 vote(s) per query): 336 queries, acc 95.0%, at 65 degC/3.0 V 87.6%

## 12. Countermeasures: security AND reliability (CM)
* original raw CRPs: best attack (Bradley-Terry) 500 bits: 95.8%, 2000 bits: 97.4%; BER noise/environment 2.5% / 10.9%; forgery probability 1; usable: no
* secret pin relabelling: best attack (Bradley-Terry) 500 bits: 96.1%, 2000 bits: 97.3%; BER noise/environment 2.0% / 10.4%; forgery probability 1; usable: no
* XOR of 2 comparisons: best attack (structure-aware 2-XOR model) 500 bits: 93.4%, 2000 bits: 95.2%; BER noise/environment 4.6% / 19.4%; forgery probability 1; usable: no
* XOR of 4 comparisons: best attack (structure-aware 4-XOR model) 500 bits: 70.0%, 2000 bits: 92.6%; BER noise/environment 8.1% / 29.9%; forgery probability 1; usable: no
* DNL-COM (feedback + 3-XOR): best attack (structure-aware 3-XOR model) 500 bits: 92.2%, 2000 bits: 93.6%; BER noise/environment 20.5% / -; forgery probability 1; usable: no
* stateful (each pair used once): best attack (Bradley-Terry on earlier sessions) 92.7% on the last of 3 sessions; BER noise/environment 2.5% / 10.9%; forgery probability 1; usable: no
* key-based (HKDF/HMAC, anchored helper): best attack (no CRPs exposed; HMAC forgery) -; BER noise/environment -; forgery probability 0; usable: yes

## 13. Key lifecycle (N9) [P]
* aging 0 mV, nominal enrolment: session failures 27.55% (95% CI 25.56-29.61), key lost within 10 y 81%, refreshes/year 0.00, factory re-enrolments/device 2.31; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 0 mV, single-factor stress: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 0 mV, corner enrolment: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 0 mV, corner, BCH t=2: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 0 mV, corner, BCH t=3: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 0 mV, corner + helper refresh: session failures 1.04% (95% CI 0.64-1.60), key lost within 10 y 0%, refreshes/year 1.06, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 170/170, server accepted 0
* aging 1 mV, nominal enrolment: session failures 27.55% (95% CI 25.56-29.61), key lost within 10 y 81%, refreshes/year 0.00, factory re-enrolments/device 2.31; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 1 mV, single-factor stress: session failures 0.31% (95% CI 0.11-0.68), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 1 mV, corner enrolment: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 1 mV, corner, BCH t=2: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 1 mV, corner, BCH t=3: session failures 0.00% (95% CI 0.00-0.19), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 1 mV, corner + helper refresh: session failures 0.99% (95% CI 0.60-1.54), key lost within 10 y 0%, refreshes/year 1.07, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 171/171, server accepted 0
* aging 2 mV, nominal enrolment: session failures 30.05% (95% CI 28.01-32.16), key lost within 10 y 100%, refreshes/year 0.00, factory re-enrolments/device 3.50; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 2 mV, single-factor stress: session failures 1.30% (95% CI 0.84-1.92), key lost within 10 y 12%, refreshes/year 0.00, factory re-enrolments/device 0.12; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 2 mV, corner enrolment: session failures 1.46% (95% CI 0.97-2.10), key lost within 10 y 19%, refreshes/year 0.00, factory re-enrolments/device 0.19; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 2 mV, corner, BCH t=2: session failures 0.99% (95% CI 0.60-1.54), key lost within 10 y 6%, refreshes/year 0.00, factory re-enrolments/device 0.06; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 2 mV, corner, BCH t=3: session failures 0.10% (95% CI 0.01-0.38), key lost within 10 y 0%, refreshes/year 0.00, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 2 mV, corner + helper refresh: session failures 0.99% (95% CI 0.60-1.54), key lost within 10 y 0%, refreshes/year 1.11, factory re-enrolments/device 0.00; superseded helpers replayed: device reproduced the old key 175/177, server accepted 0
* aging 5 mV, nominal enrolment: session failures 33.59% (95% CI 31.48-35.76), key lost within 10 y 100%, refreshes/year 0.00, factory re-enrolments/device 4.44; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 5 mV, single-factor stress: session failures 7.60% (95% CI 6.46-8.88), key lost within 10 y 100%, refreshes/year 0.00, factory re-enrolments/device 1.06; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 5 mV, corner enrolment: session failures 7.60% (95% CI 6.46-8.88), key lost within 10 y 100%, refreshes/year 0.00, factory re-enrolments/device 1.00; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 5 mV, corner, BCH t=2: session failures 6.04% (95% CI 5.02-7.20), key lost within 10 y 75%, refreshes/year 0.00, factory re-enrolments/device 0.75; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 5 mV, corner, BCH t=3: session failures 5.57% (95% CI 4.59-6.69), key lost within 10 y 69%, refreshes/year 0.00, factory re-enrolments/device 0.69; superseded helpers replayed: device reproduced the old key 0/0, server accepted 0
* aging 5 mV, corner + helper refresh: session failures 1.77% (95% CI 1.23-2.47), key lost within 10 y 25%, refreshes/year 1.15, factory re-enrolments/device 0.31; superseded helpers replayed: device reproduced the old key 165/184, server accepted 0
* note: an in-field refresh re-enrols from the current session and the recent sessions only, without the lab temperature/supply corners, so the refreshed helper is less robust than a corner-enrolled one; refresh therefore costs reliability at low aging and pays off only when aging is large. Superseded helpers still reproduce the old key on the device: rollback is stopped by the server's epoch revocation, not by the device

## 14. Bayesian calibration, model comparison and discrepancy (V9) [C]
* model base: WAIC 85.5 (p_waic 11.0); held-out ELPD: A>=100 -18.1, PUF#5 -4.7; R-hat max 1.04 (walker-split; pessimistic for ensembles); 32000 steps (8000 burn-in); autocorrelation time 636 steps, min ESS 1132; acceptance 0.33
  * posterior: sigma_w1 (ns) 15 [8.59, 28.8]; sigma_w2 (ns) 38.5 [21.9, 71.8]; sigma_w3 (ns) 25.2 [14.2, 47.4]; sigma_w4 (ns) 55.5 [31.5, 105]; sigma_w5 (ns) 31.7 [17.8, 61]; sigma_d1 (ns) 0.36 [0.0268, 2.37]; sigma_d2 (ns) 5.62 [3.02, 10.8]; sigma_d3 (ns) 0.802 [0.0629, 3.24]; sigma_d4 (ns) 6.93 [3.82, 14.1]; sigma_d5 (ns) 1.7 [0.0995, 5.65]; sigma_v scale x 0.92 [0.531, 1.74]; a_sigma (abs) 1.17e-05 [6.79e-06, 2.23e-05]; sigma_delta Table2 0.604 [0.448, 0.862]; sigma_delta reliability 0.404 [0.209, 0.664]
  * discrepancy flags (published value outside the posterior predictive, tail p < 0.01): 2 -- acceptable CRPs @1e-7, A=1 (Fig. 9-12, not fitted) (paper 15.0, predicted 0.00); acceptable CRPs @1e-7, A=1000 (Fig. 9-12, not fitted) (paper 92.0, predicted 3.57)
  * conclusions under this model (median [5%, 95%] over posterior draws): supply_excess_P 0.134 [0.0383, 0.299]; temp_excess_P 4.8 [4.57, 5.14]; ranking_attack_acc 100 [100, 100]; robust_worst_fail_env 0 [0, 0]; bits_typical 36.2 [34.4, 37.9]
* model corr: WAIC 80.3 (p_waic 10.3); held-out ELPD: A>=100 -15.3, PUF#5 -4.6; R-hat max 2.13 (walker-split; pessimistic for ensembles); 48000 steps (12000 burn-in); autocorrelation time 4318 steps, min ESS 267; acceptance 0.27 -- NOT CONVERGED under the rule below: treat this model's numbers as exploratory
  * posterior: sigma_w1 (ns) 16.2 [8.1, 33.5]; sigma_w2 (ns) 46.7 [22.3, 94.9]; sigma_w3 (ns) 29.4 [15.4, 60.4]; sigma_w4 (ns) 69 [34.1, 139]; sigma_w5 (ns) 37.5 [18.8, 73]; sigma_d1 (ns) 0.417 [0.093, 2.14]; sigma_d2 (ns) 2.55 [0.129, 7.65]; sigma_d3 (ns) 0.358 [0.0759, 1.92]; sigma_d4 (ns) 1.23 [0.0257, 8.79]; sigma_d5 (ns) 0.356 [0.0529, 3.18]; sigma_v scale x 1.42 [0.619, 3.97]; a_sigma (abs) 1.83e-05 [7.86e-06, 5.29e-05]; sigma_delta Table2 0.631 [0.385, 0.888]; sigma_delta reliability 0.343 [0.204, 0.711]; rho_HL 0.374 [-0.129, 0.853]
  * discrepancy flags (published value outside the posterior predictive, tail p < 0.01): 2 -- acceptable CRPs @1e-7, A=1 (Fig. 9-12, not fitted) (paper 15.0, predicted 0.00); acceptable CRPs @1e-7, A=1000 (Fig. 9-12, not fitted) (paper 92.0, predicted 4.87)
  * conclusions under this model (median [5%, 95%] over posterior draws): supply_excess_P 0.0575 [0, 0.17]; temp_excess_P 3.99 [3.66, 5.59]; ranking_attack_acc 100 [100, 100]; robust_worst_fail_env 0 [0, 0]; bits_typical 37.6 [35.8, 39.3]
* model white: WAIC 111.7 (p_waic 7.0); held-out ELPD: A>=100 -21.8, PUF#5 -4.7; R-hat max 1.03 (walker-split; pessimistic for ensembles); 8000 steps (2000 burn-in); autocorrelation time 122 steps, min ESS 1181; acceptance 0.44
  * posterior: sigma_w1 (ns) 17.3 [8.99, 35.5]; sigma_w2 (ns) 45.8 [24.8, 94.7]; sigma_w3 (ns) 28.8 [15.7, 61.9]; sigma_w4 (ns) 66.4 [36.3, 143]; sigma_w5 (ns) 36.3 [20.1, 77.2]; sigma_d1 (ns) 0.001 [0.001, 0.001]; sigma_d2 (ns) 0.001 [0.001, 0.001]; sigma_d3 (ns) 0.001 [0.001, 0.001]; sigma_d4 (ns) 0.001 [0.001, 0.001]; sigma_d5 (ns) 0.001 [0.001, 0.001]; sigma_v scale x 1.05 [0.572, 2.23]; a_sigma (abs) 1.36e-05 [7.32e-06, 2.91e-05]; sigma_delta Table2 1.05 [0.845, 1.37]; sigma_delta reliability 0.393 [0.215, 0.745]
  * discrepancy flags (published value outside the posterior predictive, tail p < 0.01): 2 -- acceptable CRPs @1e-7, A=1 (Fig. 9-12, not fitted) (paper 15.0, predicted 0.00); acceptable CRPs @1e-7, A=1000 (Fig. 9-12, not fitted) (paper 92.0, predicted 7.20)
  * conclusions under this model (median [5%, 95%] over posterior draws): supply_excess_P 0.115 [0.0594, 0.153]; temp_excess_P 5.05 [4.86, 5.66]; ranking_attack_acc 100 [100, 100]; robust_worst_fail_env 0 [0, 0]; bits_typical 38.3 [36.7, 41.1]
* model heavy: WAIC 56.4 (p_waic 10.7); held-out ELPD: A>=100 -11.9, PUF#5 -4.5; R-hat max 1.08 (walker-split; pessimistic for ensembles); 8000 steps (2000 burn-in); autocorrelation time 264 steps, min ESS 727; acceptance 0.32
  * posterior: sigma_w1 (ns) 17 [10.3, 34.6]; sigma_w2 (ns) 43.5 [26.4, 92.7]; sigma_w3 (ns) 28.4 [16.7, 60.4]; sigma_w4 (ns) 64.9 [37.7, 139]; sigma_w5 (ns) 36.6 [21.5, 76.2]; sigma_d1 (ns) 0.431 [0.0412, 1.85]; sigma_d2 (ns) 4.75 [2.77, 10.4]; sigma_d3 (ns) 0.697 [0.097, 2.44]; sigma_d4 (ns) 5.4 [3.19, 12]; sigma_d5 (ns) 1.2 [0.0409, 5.08]; sigma_v scale x 0.875 [0.519, 1.91]; a_sigma (abs) 1.14e-05 [6.69e-06, 2.41e-05]; sigma_delta Table2 0.318 [0.187, 0.505]; sigma_delta reliability 0.368 [0.228, 0.636]; nu 3.63 [3.21, 4.5]
  * discrepancy flags (published value outside the posterior predictive, tail p < 0.01): 2 -- acceptable CRPs @1e-7, A=1 (Fig. 9-12, not fitted) (paper 15.0, predicted 0.00); acceptable CRPs @1e-7, A=1000 (Fig. 9-12, not fitted) (paper 92.0, predicted 3.17)
  * conclusions under this model (median [5%, 95%] over posterior draws): supply_excess_P 0.172 [0.0977, 0.393]; temp_excess_P 4.65 [3.88, 4.91]; ranking_attack_acc 100 [100, 100]; robust_worst_fail_env 0 [0, 0]; bits_typical 33.4 [31.7, 36]
* convergence rule (all must hold): walker-split R-hat <= 1.1, minimum ESS >= 400, post-burn-in length >= 20 autocorrelation times; chains are extended automatically until the rule holds (cap 48,000 steps)
* base: converged after 32000 steps; slowest parameters log_sd2 (tau 636, R-hat 1.04), log_sd5 (tau 310, R-hat 1.01), log_sd3 (tau 303, R-hat 1.02); held-out fits not converged (R-hat 1.17), converged
* corr: NOT converged after 48000 steps; slowest parameters z_rho (tau 4318, R-hat 2.13), log_sd4 (tau 1637, R-hat 1.10), log_x (tau 1580, R-hat 1.13); held-out fits not converged (R-hat 1.18), not converged (R-hat 1.46)
* white: converged after 8000 steps; slowest parameters log_atheta (tau 122, R-hat 1.02), log_sw3 (tau 113, R-hat 1.02), log_sdelta_T2 (tau 113, R-hat 1.02); held-out fits converged, converged
* heavy: converged after 8000 steps; slowest parameters log_nu_m2 (tau 264, R-hat 1.06), log_sdelta_T2 (tau 257, R-hat 1.08), log_sd2 (tau 249, R-hat 1.07); held-out fits not converged (R-hat 1.31), converged
* mixing diagnosis: the slow directions are the per-board white-noise and drift scales (sigma_w, sigma_d), which trade off against each other along each board's steadiness curve, together with the shared sigma_v scale. Reparameterising to sigma/x did not reduce the autocorrelation time, so the fix is longer chains
* why the correlated model does not converge: the posterior of rho_HL is bimodal (50% of draws below 0.4, 50% above), and the walkers rarely cross between the modes. The published data do not identify the t_H/t_L threshold correlation; this is a finding about the data, not a sampler setting
* STATUS: posterior **validated** (rule met) for base, white, heavy; **exploratory** for corr. Exploratory models are reported but excluded from the model comparison
* held-out fits that did not meet the rule (their ELPD is provisional): base (A>=100), corr (A>=100), corr (PUF#5), heavy (A>=100)
* best model by WAIC among converged models: heavy (WAIC: base 85.5, white 111.7, heavy 56.4)

## 15. Evidence audit (Q1)
Every number is classified in evidence_audit.md: assumption-dependent 22, derived 19, metadata 1, simulated 126. Published values enter only as calibration and validation inputs.
