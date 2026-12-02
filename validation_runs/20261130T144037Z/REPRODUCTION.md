# Clean-install reproduction 20261130T144037Z

Profile **full**: **DIFFERENCES FOUND**
Fresh virtual environment from requirements-lock.txt; source copied without results; run time 194.6 min.

* numbers compared: 179, differing: 3

| Number | Shipped | Reproduced |
|---|---|---|
| VTenEmuRMS | 1.23 | 1.24 |
| VTenRecCovNinety | 87 | 86 |
| VTwelveRhat | 1.004 | 1.005 |

| Stage | Data identical | Code hash identical | Shipped s | Reproduced s |
|---|---|---|---|---|
| apps | yes | yes | 3 | 4 |
| calibration | **no** | yes | 0 | 62 |
| cm | yes | yes | 27 | 26 |
| embedded | yes | yes | 1 | 1 |
| enrol | yes | yes | 46 | 46 |
| keyfinal | yes | yes | 19 | 20 |
| n1 | yes | yes | 1 | 1 |
| n10 | **no** | yes | 149 | 84 |
| n2 | yes | yes | 0 | 1 |
| n3 | yes | yes | 20 | 22 |
| n4 | yes | yes | 144 | 150 |
| n5 | **no** | yes | 388 | 407 |
| n6 | **no** | yes | 8 | 13 |
| n7 | yes | yes | 39 | 34 |
| n8 | **no** | yes | 117 | 119 |
| n9 | **no** | yes | 27 | 26 |
| robust | yes | yes | 325 | 342 |
| v10 | **no** | yes | 3263 | 1940 |
| v11 | **no** | yes | 152 | 150 |
| v12 | **no** | yes | 2134 | 1998 |
| v9 | **no** | yes | 5484 | 5664 |
| validation | **no** | yes | 11 | 11 |
| vstats | **no** | yes | 545 | 553 |

## Classified comparison

The strict comparison above flags any byte difference. `COMPARISON.md` (tools/compare_runs.py) classifies them:
11 stages byte-identical, 5 differ only in timing fields, 3 in floating point below 1e-8 relative (thread
summation order: the shipped calibration was computed before the runner was made single-threaded), and the 4
MCMC stages agree on every conclusion within Monte-Carlo tolerances. 176 of 179 reported numbers are identical;
3 MCMC-derived numbers differ in the last digit. Verdict: **REPRODUCED**.
