# Claims and their evidence class

S = structural (independent of the twin's physics); C = calibrated / reproduced from the paper's own data; P = conditional prediction (depends on unconstrained physics; reported over a sweep). All numbers simulated.

| Class | Claim | Robustness | What would falsify it on hardware |
|---|---|---|---|
| S | Responses are the ordering of N scalars: <= log2(N!) bits; transitivity implies 61.1% of the 435 bits | model-free; holds for any comparison PUF | - |
| S | Bradley-Terry LR reaches the noise ceiling from ~435 bits; raw-word LR stays near 65.46% | held in 100% of sampled physics | measure 1 board: >95% after <1000 bits |
| S | H_min(m=5) = 0.561 for ideal bits = the paper's 0.56 | estimator property | - |
| C | Table 2 implies sigma = 37.9 ns; Figs. 9-12 imply 0.61 ns (x62) | from the paper's own Eq. 11-12 | ask the authors; hardware: measure both on one board |
| C | 6/6 held-out published values inside the twin's 90% band | out-of-sample, 5 boards of one study | - |
| P | Supply adds <= 1 point of P flips over noise floor | held in 81% of sampled physics | 3.0/3.3/3.6 V sweep on hardware |
| P | Nominal-only enrolment fails at the envelope extremes | held in 100% of sampled physics | enrol at 25 C, read at 5/65 C |
| P | Corner enrolment, mode~0, margin3, G5, t1: envelope failure <= 5% | held in 99% (95% CI lower 94%) of sampled physics | corner enrol + 5/65 C x 3.0/3.6 V reads |
| P | Key entropy of the median device per 30-pin instance: 22.0-45.6 bits (p10-p90 over sampled physics; 38.7 at the calibrated point) | depends on unmeasured physics | measure rho_HL, delay spread, temperature-coefficient spread |
| P | Aging of 1 mV or more (10 y) breaks keys: helper refresh needed | aging magnitude assumed | accelerated aging of GPIO thresholds |

## Version 3 claims (security, lifecycle, Bayesian calibration)

| Class | Claim | Robustness | What would falsify it on hardware |
|---|---|---|---|
| S | Unauthenticated helper headers allow full key recovery from success/failure alone (median 83 queries), also with uniform failure codes, on the Python reference and on the emulated firmware (47/48); a header policy or an on-device helper anchor rejects every crafted helper before decoding (structural) | model-free: uses only the helper format | run the crafted-helper oracle against real firmware |
| S | Raw-CRP authentication is cloned after one observed session (100% success); key-based authentication resists every tested protocol attack when counters and random GCM nonces are used | protocol-level; independent of the physics | - |
| P | Conditional key entropy H_min(K\|W): 23.8 bits for the median device, 14.0 bits conservative (10th-percentile device); the key generator's own estimate (34.1) is optimistic | population statistics of the twin; depends on unmeasured physics | measure t_H/t_L orderings on many boards |
| P | Corner enrolment loses no key in ten years up to 1 mV aging; at 5 mV the best scheme (corner + helper refresh) still loses 25% of keys | aging magnitude assumed | accelerated aging of GPIO thresholds |
| C | Bayesian calibration (converged: base, white, heavy; exploratory: corr): best noise model by WAIC heavy; the acceptable-CRP fractions of Figs. 9-12 fall outside the posterior predictive of 4 of 4 models | from the paper's own data; four model variants | ask the authors for the sigma used in Figs. 9-12 |
| S | At scale (1500 devices in 5 independent populations) the oracle recovers the key in one attempt for 95.9% of devices (95% CI 94.7-96.8%); with the helper anchor 0/1500 (upper bound 0.25%); seed-sensitive metrics: none | five independent virtual populations | repeat the attack on a batch of real boards |
| C | Calibration is validated on held-out blocks and unseen virtual boards: SBC 90% coverage 91%, true parameters of unseen boards inside the 90% interval 87%; unseen boards differ from the emulator by 1.23 points RMS | virtual boards drawn from the calibrated population | measure Table 2 on new boards |
| C | The correlated-threshold model converges under parallel tempering (rank R-hat 1.004); rho_HL stays weakly identified (6% of posterior mass above 0.4) | from the paper's own data | measure t_H and t_L thresholds separately on hardware |
| P | Each in-field refresh that re-runs grouping voids the entropy guarantee (bound 0.0 bits after one refresh); keeping the enrolled grouping keeps 19.8 bits by a conservative bound | lower bounds, not attacks | an attack exploiting two groupings would turn the bound into a break |
