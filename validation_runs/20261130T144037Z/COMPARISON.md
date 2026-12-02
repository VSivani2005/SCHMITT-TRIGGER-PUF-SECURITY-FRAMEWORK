# Shipped vs reproduced results

Verdict: **REPRODUCED**

Stages: floating-point 3, identical 11, statistical 4, timing-only 5; reported numbers: 176 of 179 identical.

| Stage | Class | Differing fields | Worst relative difference | Code hash identical |
|---|---|---|---|---|
| apps | identical | 0 | 0.0e+00 | yes |
| calibration | floating-point | 28 | 9.8e-09 | yes |
| cm | identical | 0 | 0.0e+00 | yes |
| embedded | identical | 0 | 0.0e+00 | yes |
| enrol | identical | 0 | 0.0e+00 | yes |
| keyfinal | identical | 0 | 0.0e+00 | yes |
| n1 | identical | 0 | 0.0e+00 | yes |
| n10 | timing-only | 1 | 0.0e+00 | yes |
| n2 | identical | 0 | 0.0e+00 | yes |
| n3 | identical | 0 | 0.0e+00 | yes |
| n4 | identical | 0 | 0.0e+00 | yes |
| n5 | timing-only | 305 | 0.0e+00 | yes |
| n6 | timing-only | 2 | 0.0e+00 | yes |
| n7 | identical | 0 | 0.0e+00 | yes |
| n8 | timing-only | 2184 | 0.0e+00 | yes |
| n9 | timing-only | 1 | 0.0e+00 | yes |
| robust | identical | 0 | 0.0e+00 | yes |
| v10 | statistical | 447 | inf | yes |
| v11 | statistical | 337 | inf | yes |
| v12 | statistical | 12213 | 2.0e+00 | yes |
| v9 | statistical | 54909 | inf | yes |
| validation | floating-point | 30 | 9.8e-10 | yes |
| vstats | floating-point | 21 | 6.8e-10 | yes |

### v10: conclusions compared (MCMC stage)

| Item | Shipped | Reproduced | Agrees |
|---|---|---|---|
| sbc cov90_mean | 0.909 | 0.909 | yes |
| sbc cov50_mean | 0.507 | 0.507 | yes |
| recovery cov90_mean | 0.871 | 0.857 | yes |
| recovery cov50_mean | 0.443 | 0.418 | yes |
| emulator vs fresh boards RMS | 1.225 | 1.238 | yes |
| LOO coverage base | 36 | 38 | yes |
| LOO coverage corr | 35 | 36 | yes |
| LOO coverage white | 33 | 32 | yes |
| LOO coverage heavy | 37 | 34 | yes |

### v11: conclusions compared (MCMC stage)

| Item | Shipped | Reproduced | Agrees |
|---|---|---|---|
| Sobol supply_excess_P: top driver | kappa_h | kappa_h | yes |
| Sobol temp_excess_P: top driver | a_sigma_x | a_sigma_x | yes |
| Sobol aging_flips_P: top driver | age_mean_mV | age_mean_mV | yes |
| Sobol ranking_attack_acc: constant | True | True | yes |
| base: weak directions | 2 | 3 | yes |
| white: weak directions | 1 | 1 | yes |
| heavy: weak directions | 3 | 3 | yes |

### v12: conclusions compared (MCMC stage)

| Item | Shipped | Reproduced | Agrees |
|---|---|---|---|
| correlated model converged (PT) | True | True | yes |
| rho mass below 0.4 | 0.939 | 0.954 | yes |
| base: posterior predictive p (Table 2) | 0.44 | 0.5 | yes |
| corr: posterior predictive p (Table 2) | 0.56 | 0.55 | yes |
| white: posterior predictive p (Table 2) | 0.42 | 0.4 | yes |
| heavy: posterior predictive p (Table 2) | 0.47 | 0.53 | yes |

### v9: conclusions compared (MCMC stage)

| Item | Shipped | Reproduced | Agrees |
|---|---|---|---|
| best model by WAIC | heavy | heavy | yes |
| base: converged | True | True | yes |
| base: published values flagged | 2 | 2 | yes |
| base: WAIC | 85.5 | 85.0 | yes |
| base: largest posterior-median shift (posterior sd) | - | 0.31 | yes |
| corr: converged | False | False | yes |
| corr: published values flagged | 2 | 2 | yes |
| corr: WAIC | 80.3 | 80.9 | yes |
| white: converged | True | True | yes |
| white: published values flagged | 2 | 2 | yes |
| white: WAIC | 111.7 | 111.7 | yes |
| white: largest posterior-median shift (posterior sd) | - | 0.18 | yes |
| heavy: converged | True | True | yes |
| heavy: published values flagged | 2 | 2 | yes |
| heavy: WAIC | 56.4 | 55.7 | yes |
| heavy: largest posterior-median shift (posterior sd) | - | 0.26 | yes |

### Reported numbers that differ

| Number | Shipped | Reproduced | Stage | Class |
|---|---|---|---|---|
| VTenEmuRMS | 1.23 | 1.24 | v10 | statistical |
| VTenRecCovNinety | 87 | 86 | v10 | statistical |
| VTwelveRhat | 1.004 | 1.005 | v12 | statistical |

Timing-only: only wall-clock or memory fields differ. Floating-point: all other differences below 1e-6 relative (summation order). Statistical: MCMC stages, whose chains diverge under last-digit input differences, agree on every conclusion listed above within Monte-Carlo tolerances.
