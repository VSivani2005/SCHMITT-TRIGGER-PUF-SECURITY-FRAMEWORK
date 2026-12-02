# Methods and assumptions

Every assumption below is explicit. If you change one, rerun `twin.run_all`.

## Twin model (`twin/physics.py`)

**Phases.** Pin i:

- t_H = τ ln((V − V_L)/(V − V_H)) + d_H
- t_L = τ ln(V_H/V_L) + d_L
- τ = R(C + C_p)

**Thresholds.** V_H/L = V_c ± w/2 + δ_H/L.

- The mismatch δ is Gaussian with σ_v and correlation ρ_HL.
- A per-bank offset σ_bank is optional.

**Supply.** V_H' = V_H(1 + κ_H(V'/V − 1)). The same law applies to V_L with κ_L.

- κ = 1 means ratiometric thresholds.
- κ = 0 means fixed thresholds.
- *Assumption:* the default is κ = 1. Its effect is swept in N2.

**Temperature.**

- Each phase shifts by a_i·u(T), with u = T^1.6 − 25^1.6. This is the form of the
  paper's Eq. 14.
- The share between t_H and t_L is correlated with a split correlation.
- *Assumption:* the split is unknown and is swept.

**Noise.** Each measured period has two independent parts:

- white jitter, N(0, σ_w);
- AR(1) slow drift, with σ_d and correlation length L = 2000 rounds.

σ_w and σ_d are fitted per board. New devices draw their pair from the library of
five fitted boards.

**Aging.** ΔV(t) = μ_age·(t/10 y)^0.2, with device-specific spread.

- *Assumption:* the magnitude is unknown. It is swept over 5, 10 and 20 mV at 10 years.

**Quantisation.** The counter tick is 10 ns on the FPGA and 8 ns on the MCU.

## Calibration (`twin/calibrate.py`)

1. **Mean period** (5.48 µs) gives the hysteresis width w.
2. **Steadiness vs A, per board** (Table 2) gives (σ_w, σ_d) per board.
   - This uses the closed form p = Φ(Δ/√(2σ_A²)) with σ_A² = σ_w²/A + σ_d²·g(A, L).
   - Δ is drawn from the twin's pair-difference distribution, which depends on σ_v.
3. **Temperature law.** The published λ = −1.43e-3 µs/°C^1.6 and R² ≥ 0.99 give a
   (mean and spread).
4. **σ_v.** It is refit jointly with reliability vs kept pairs (Fig. 14), then
   step 2 is repeated.

## Validation (`twin/validate.py`)

**Fitted rows** reproduce the paper by construction. They are listed only for completeness.

**Check rows** were not used in fitting:

- uniformity and randomness;
- uniqueness and H_min;
- the logistic-regression attack;
- acceptable CRPs.

**Predictive check.** We simulate 200 random 5-board fleets, recompute every
metric, and report where the published value falls in the twin's distribution.

## Statistical validation (`twin/validation_plus.py`)

None of these tests can show that the twin describes unmeasured devices. Each
one could have failed, and each states what it does and does not establish.

**V1, held-out averaging.**
- Per board, fit (σ_w, σ_d) on A ∈ {1, 10, 50} and predict A ∈ {100, 500, 1000}.
- Also run leave-one-A-out.
- Three noise models are compared: white+drift, white only, drift only.

**V2, cross-board.** Fit the temperature-coefficient spread on PUF#3 and predict
PUF#5's reliability curve, then the reverse. The prediction error is compared
with the difference between the two real boards.

**V3, identifiability.**
- Draw a known (σ_w, σ_d) and simulate a Table-2 row with the paper's own
  estimator (Eqs. 9-10, k repetitions).
- Refit it with the exact finite-k expectation E[1 + log2 max(X/k, 1 − X/k)],
  where X ~ Bin(k, q).
- Do the refit twice: with population pin gaps, as the calibration must, and
  with the board's own gaps.
- Scale σ_v, σ_w and σ_d together to show that only their ratios are identifiable.
- Report the finite-k bias at the paper's k = 1000.

**V4, σ_v profile.**
- σ_v comes from the coefficient of variation of 3 pin means (Fig. 13). The
  χ²(2) interval for it is wide.
- For σ_v × {0.5, 0.75, 1, 1.5, 2}, re-fit the width, the noise library and the
  temperature spread, then re-evaluate the headline conclusions.

**V5, held-out predictive.**
- Use only quantities never used in fitting: uniqueness, H_min, uniformity
  min/max, raw-word LR, and the worst Eq. 14 R².
- Compute them over random 5-board fleets.
- The coverage is reported, but metrics are correlated, so no significance level
  is claimed.

**V6, global sensitivity and robust key design.**
- A Latin hypercube over every unconstrained parameter:
  - κ_H, κ_L ∈ [0, 1];
  - ρ_HL ∈ [−0.5, 0.9];
  - temperature split ∈ [0, 0.95];
  - delay spread 0.5–40 ns;
  - 10-year aging 0–20 mV;
  - temperature-coefficient spread × 0.5–2;
  - white-noise scale × 0.8–1.4 (this covers the V3 bias);
  - drift scale × 0.25–4.
- Scale factors and spreads (temperature-coefficient spread, both noise scales,
  delay spread) are sampled log-uniformly, so that × 0.5 and × 2 are equally likely.
- For each sample, compute three physics conclusions:
  - supply excess flips over the noise floor;
  - temperature vs supply;
  - the ranking attack.
- Then evaluate each candidate key configuration over the operating envelope and
  separately over two 10-year aged conditions.
- **Candidates:** configurations with zero failures at the calibrated point.
- **Robust choice:** the candidate with the highest median entropy among those
  whose worst-device envelope failure is ≤ 5 % in ≥ 90 % of samples.
- **Entropy** is fixed at enrolment, so it is estimated on 24 devices per sample
  (enrolment only); the median device is reported. The minimum over the few
  devices used for failure trials varied from 16 to 36 bits with the seed alone.
- **Aging** is reported as aged pass rates by sampled aging band, and by a direct
  scan of the chosen configuration at the calibrated point (0.1-5 mV).
- **Reported:** fractions with Clopper–Pearson intervals, and partial rank
  correlations (PRCC) between inputs and outputs.

**V7, noise misspecification.** Student-t white jitter with the same variance
(10, 5 and 3 degrees of freedom).

**V8, enrolment ablation.** Single-factor stress points vs the four
temperature × supply corners, on new samples with aging off.

## Evidence classes

Every claim in `results/claims.md` and in the paper carries one of three labels:

- **S, structural:** independent of the twin's physics.
- **C, from the paper's own data:** derived using the paper's own equations.
- **P, conditional prediction:** depends on unconstrained physics and is reported over V6.

Each P claim lists the hardware measurement that would falsify it.

## Experiments (`twin/experiments.py`)

**N1, characterisation:**

- RC sweep inversion: recover V_H, V_L, C_p and d from t_H/t_L at three capacitances.
- Delay sensitivity.
- Second-feature independence.
- Hysteresis ablation.

**N2, robustness.** Supply (κ grid), temperature split, and aging.

- Each is reported as a flip rate against a re-measurement noise floor.

**N3, security:**

- challenge-space entropy bound and transitivity;
- Bradley–Terry vs raw-word logistic regression, with learning curves;
- merge-sort adversary;
- H_min vs m;
- DNL-COM reliability and the structure-aware attack.

**N4, key generator.** At the calibrated point, a grid over:

- feature mode: (t_H, t_L) or P with D − βP;
- grouping: nominal or stress-aware with margin 1, 2 or 3;
- group size G ∈ {3, 4, 5};
- BCH correction capability t.

For each configuration:

- the metric is worst-case failure over 5–65 °C, 3.0–3.6 V and the 10-year aging
  condition, taken over every device;
- residual entropy is taken for the worst device;
- the best feasible configuration is re-evaluated under alternative physics.

## Applications (`twin/applications.py`)

**A1, identification:**

- score: Spearman correlation between the query's period vector and the enrolled vectors;
- queries at random operating points;
- reported: FAR, FRR, EER, rank-1 and decidability d'.

**A2, mutual authentication:**

- key derivation: PUF key → HKDF-SHA256;
- authentication: HMAC challenge–response in both directions;
- telemetry: AES-GCM with a counter nonce.

**A3, raw-CRP authentication:**

- acceptance: Hamming distance ≤ τ, with τ set for 1 % FRR;
- attacker: Bradley–Terry, trained on the sessions it has eavesdropped.

## Embedded (`embedded/emu/run_m0plus.py`)

**Build.**

- Compiler: `arm-none-eabi-gcc -mcpu=cortex-m0plus -Os -ffreestanding -nostdlib`.
- Linking: flat RAM image.
- Execution: Unicorn, one instruction at a time.

**Cycle model** (approximating the ARMv6-M TRM):

| Instruction | Cycles |
|---|---|
| ALU | 1 |
| load/store | 2 |
| taken branch | 2 |
| BL | 3 |
| PUSH/POP | 1 + n |
| POP {pc} | +2 more |
| MULS | 1 |

The model ignores flash wait states and the RP2040 XIP cache.

**Correctness.** Output is compared with the Python reference on every case.

## Version 3: security, lifecycle and Bayesian calibration

**Shared uncertainty engine (`twin/uq.py`).** Parameter distributions (uniform,
log-uniform, normal, truncated normal, fixed, empirical), Latin-hypercube or
plain Monte Carlo sampling, propagation of any function of the twin parameters,
and summaries: Clopper-Pearson intervals for rates, bootstrap intervals for
means, and propagation of V9 posterior draws through the same interface. The V6
sample is regenerated by this engine with zero difference.

**N5 helper-data audit (`twin/sec_helper.py`).** Devices are enrolled exactly as
in N4 (corner enrolment, chosen robust configuration).
- *Modification* flips every bit of genuine helpers.
- *Substitution* gives device B the helper of device A.
- *Forced known key* crafts an L = 0 helper whose key the attacker computes offline.
- *Comparison oracle*: 2-bit helpers (G = 1, BCH m = 5, t = 1) make decoding
  succeed iff one chosen Lehmer bit is 0. With beta = -4096 or +4096 the mode-1
  feature B equals 8192 t_H or -8192 t_L exactly, so in-group orders of both
  features can be merge-sorted and the key confirmed offline against the public
  tag.
- *Replay* reuses a superseded helper after a refresh.
- *Malformed helpers*: structured and random fuzz cases on the Python reference,
  the native C library under AddressSanitizer and UBSan (default and hardened
  builds), and the emulated Cortex-M0+.
- *Timing*: cycle counts per outcome class on the emulator; separability is
  max(AUC, 1 - AUC).
- Countermeasures: uniform failure codes with no early exit
  (`PUFKEY_UNIFORM_FAIL`), a header policy (`PUFKEY_HEADER_POLICY`: the 10
  header bytes are kept in NVM and any helper whose header differs is rejected
  before parsing), a 16-byte helper anchor (`PUFKEY_ANCHOR`: SHA-256 of the
  helper kept in OTP/NVM), and server-side epoch revocation. Each is a compile
  option of the C library and an option of the Python reference.
- Attack matrix: the same crafted-helper attacks (comparison oracle, forced
  key) run with the same attack code against each countermeasure on the Python
  reference (60 devices x 2 repetitions) and on the emulated firmware built with
  the matching option (24 devices x 2 repetitions), counting how many crafted
  queries reach the decoder. A zero success count under policy or anchor is
  structural (no crafted query is decoded); the trial count only sets the
  Clopper-Pearson bound.
Assumption: the attacker can submit helpers and observe success or failure,
but cannot read device memory.

**N6 authentication threats (`twin/sec_auth.py`).** These are protocol
simulations against a defined attacker, not a security proof; the scheme's
security rests on standard assumptions about HKDF, HMAC-SHA-256 and AES-GCM.
Nonce study: replay probability per attempt for 8- to 128-bit server nonces with
20 or 1000 recorded sessions (analytic 1 - (1 - 2^-b)^R, and Monte Carlo with
2 million trials, hits confirmed through HMAC verification), birthday
collisions of the server's own nonces, predictable (counter) nonces attacked by
pre-playing the device, and nonces repeated by an identically re-seeded
generator after reboot. Where the true rate is far below 1/trials, the analytic
value is the claim. Key-based protocol: HKDF
keys, HMAC mutual authentication with server and device nonces, AES-GCM
telemetry with a counter in the associated data. Threats: replay versus nonce
size, telemetry replay with and without a counter check, GCM nonce reuse when a
counter-nonce resets at reboot, tag prediction, impersonation,
desynchronisation under message loss, and a physical clone (another board with
the victim's helper). Raw-CRP model, reported separately: lookup replay and a
Bradley-Terry clone, with the acceptance threshold set for 1 % false
rejection. Every rate carries a Clopper-Pearson 95 % interval.

**N7 conditional entropy (`twin/sec_helper.py`).** One authoritative table,
every row computed per device on the same devices: (1) raw response entropy
(bound 2 log2 N!), (2) after grouping, (3) after in-group bias, (4) after
feature dependence, (5) after metadata leakage, (6) after BCH helper-data
leakage = H_min(K | W), and (7) the final conservative value, the
10th-percentile device of (6). The key generator's own estimates are reported
beside it and are not used for any claim. H_min(K | W) is tracked
through each public disclosure: the 2 log2 N! bound; grouping (uniform
in-group orders); the Lehmer encoding and its redundancy; empirical per-digit
min-entropy over a device population; feature dependence H(A) + H(B | A);
metadata leakage (a random forest predicting digits from public helper fields,
counted only when n >= 30 and a binomial test gives p < 0.01); and the BCH
code-offset leakage (n - k bits). An exact attack on an enumerable instance
(N = 10, G = 2, m = 6, t = 2) enumerates all codewords and ranks candidates by
validity and by t_H/t_L pair agreement learned from other devices.
Assumption: devices are exchangeable, so population statistics stand in for
the attacker's prior.

**N8 attack benchmark.** All models are trained on the same single-measurement
CRPs and tested on the same unseen pairs (both orientations), against the
noise-free order and at 65 degC / 3.0 V. Models: the paper's LR on the raw
challenge word, Bradley-Terry (LR on e_i - e_j), CV-regularised ranking,
random forest, histogram gradient boosting, MLP, and an adaptive attacker that
merge-sorts the pins with chosen challenges. Reported: accuracy, balanced
accuracy, ROC-AUC, CRPs needed for 90 % and 95 %, fit and predict time.

**CM countermeasures.** For each scheme the best attack we have (including a
structure-aware k-XOR product model fitted by gradient descent), the bit error
rate under noise and environment, and the probability that a modelling attacker
passes authentication with the same 1 % false-rejection threshold. A scheme is
usable only if its forgery probability is small AND its bit error rate allows
that threshold.

**N9 key lifecycle (`twin/lifecycle.py`).** Monthly sessions for ten years at
random 5-65 degC and 3.0-3.6 V, with aging scaled to an assumed ten-year
threshold drift (0, 1, 2, 5 mV). A session failing ECC or the tag is retried;
three consecutive failures mean the key is lost and the device is re-enrolled at
the factory. Refresh schemes re-enrol in the field when the error count reaches
t, or yearly. Superseded helpers are replayed to check that the server's
revocation, not the device, stops key rollback. Reconstruction cost comes from
the emulated M0+ for each configuration. Evidence class P: aging is assumed.

**V9 Bayesian calibration (`twin/bayes.py`).** Data: published Table 2 (five
boards, six averaging levels) and the reliability-versus-temperature curves of
PUF#3 and PUF#5. Model: y = f(theta) + delta + eps.
- eps: the reading error of published values, fixed (0.25 points for Table 2,
  0.20 for reliability).
- delta: one Gaussian discrepancy scale per data block, half-normal(1) prior.
- f: the twin's steadiness and reliability, emulated on a grid for speed.
Priors: log-normal on per-board sigma_w and sigma_d; a chi-squared(2) prior on
the sigma_v scale (from the coefficient of variation of the three published pin
means); log-normal on the temperature coefficient.
Variants: base (independent thresholds, white + drift, Gaussian); corr
(correlated thresholds, rho estimated); white (no drift); heavy (Student-t
noise, nu estimated).
Sampling: affine-invariant ensemble (Goodman and Weare), 8000-step blocks
extended automatically (cap 48,000) until all three hold: walker-split R-hat
<= 1.1, minimum ESS >= 400, and at least 20 autocorrelation times after
burn-in (a quarter of the chain). The four models are fitted in parallel
processes with fixed seeds. Mixing diagnosis: per-parameter autocorrelation
times show the slow directions are the per-board sigma_w and sigma_d together
with the sigma_v scale; reparameterising to sigma/x did not help, a
differential-evolution move helped some parameters and hurt others, so longer
chains are the fix. If any model fails the rule, the V9 status is
"exploratory" and the model comparison is provisional.
Comparison: WAIC on all data, and held-out ELPD for (i) fitting A <= 50 and
predicting A >= 100, and (ii) fitting PUF#3 and predicting PUF#5.
Posterior predictive checks flag a published value when its tail probability
is below 0.01, including the acceptable-CRP fractions of Figs. 9-12, which are
not fitted. Conclusion sensitivity: supply and temperature excess, ranking
attack accuracy, robust-key failure and typical key bits, recomputed over
posterior draws under each model.

**Software quality.**
- `tests/test_properties.py` (hypothesis): Lehmer-Gray decodability and the
  one-bit-per-adjacent-swap property, helper pack/unpack, BCH corrects up to t
  errors, noise-free key round-trip for any device, phase scaling with C,
  monotone and bounded steadiness, threshold ordering.
- `tests/test_adversarial.py`: random and mutated helpers, truncation and
  extension, header policy, anchor, forged authentication and telemetry, replay.
  This found that trailing bytes after a genuine helper were accepted (by both
  the Python reference and the C library). Both now require the exact length.
- `tests/test_independent.py`: closed-form steadiness vs Monte Carlo, Lehmer
  rank vs itertools lexicographic index, BCH vs brute-force nearest codeword
  (2^16 codewords) and designed distance, log2 N!, the H_min closed form,
  Clopper-Pearson vs scipy, autocorrelation time on AR(1), LHS stratification.
- `tests/test_dashboard.py`: every tab renders, interactive actions run,
  results/ is unchanged, writes into results/ raise.
- `tools/validate_all.py`: the tests, helper fuzzing, numerical convergence,
  seed sensitivity, a smoke re-run against the reference numbers, and a
  versioning and lineage check of results/. It snapshots results/ before and
  after and fails if anything changed.

## Version 3.1: validation, identifiability, scale and evidence

**V10 independent validation (`twin/validation_v3.py`).** (a) PSIS leave-one-block-out from the V9 posteriors, blocks = each averaging level of Table 2 and each reliability curve; Pareto k-hat <= 0.7 marks a reliable estimate and every base-model block above it is refitted exactly. Coverage = held-out published values inside the 90% leave-block-out predictive interval. (b) Simulation-based calibration: 40 replications, theta* from the prior, data from the model, 3000-step fits started in a ball of 0.3 log units around theta* (not at it), ranks among 99 thinned draws. (c) Recovery on unseen virtual populations: 20 replications x 5 boards with device seeds used nowhere else; Table 2 generated by an independent Monte Carlo (explicit AR(1) drift averaged over each measurement window, white noise per period, K = 1000 repeats, finite-K pair probabilities); coverage of the true parameters and emulator error versus the fresh boards. Assumption: the virtual boards come from the calibrated population; real boards could differ more.

**V11 identifiability and sensitivity.** Posterior contraction 1 - var_post/var_prior per parameter; observed Fisher information of the log-likelihood at the best posterior draw (central differences), eigen-directions with eigenvalue < 1 are weakly identified; Sobol first-order and total indices (Saltelli sampling, Jansen estimators, 256 base samples, bootstrap intervals) of the V6 physics ranges plus the V4 sigma_v interval on supply excess, temperature excess, ten-year aging flips and ranking-attack accuracy. The estimator is checked against the Ishigami function in `tests/test_equations.py`.

**V12 Bayesian convergence.** The correlated model, whose rho_HL posterior is bimodal, is sampled by likelihood-tempered parallel tempering (8 temperatures, beta 1 to 0.03, ensemble stretch moves within temperatures, swaps between neighbours). Convergence of the cold chain: rank-normalised split R-hat <= 1.05, bulk and tail ESS >= 400, >= 20 autocorrelation times. Posterior predictive p-values of chi-square and worst-residual discrepancies for every model.

**N10 large-scale security statistics (`twin/sec_scale.py`).** Five independent virtual populations of 300 enrolled devices (device and RNG seeds differ): oracle and forced-key attacks under each countermeasure, field key reconstruction (20 sessions per device at random 5-65 C, 3.0-3.6 V), H_min(K | W) per device, Bradley-Terry accuracy at 200 and 800 CRPs. Pooled estimates with Clopper-Pearson or bootstrap intervals; homogeneity across populations by chi-square (rates) or Kruskal-Wallis (per-device values); a metric is seed-sensitive if p < 0.01.

**Entropy after all public data (N7).** The single entropy table (per device, same devices) plus lifetime accounting: the lab helper and up to nine in-field refreshes made as in the lifecycle. Two lower bounds: re-grouping refresh (common refinement of all groupings, plus n - k per new syndrome) and keep-grouping refresh (error-pattern charge per extra syndrome).

**More helper attacks (N5).** Cross-device splicing of header, groups, syndrome and tag; failure-status side channel (each syndrome bit flipped with the header kept; mutual information between status and the secret bit against a permutation null); 2000 malformed-helper fuzz cases.

**More protocol attacks (N6).** Random-tag device and server impersonation, cross-device replay, reflection, relay, desynchronisation under 0-30% loss and reordering, device counter rollback after an NVM wipe, HKDF key separation.

**Evidence audit (Q1).** Every number gets a class by its stage and by per-number rules (`EVIDENCE`, `NUMBER_RULES` in `twin/run_extra.py`): derived, simulated, assumption-dependent or metadata; the published inputs are listed with a SHA-256 fingerprint; every published value is checked against the best converged model's posterior predictive.

**Checks (items 10-12, 14).** `tools/validate_all.py` adds conclusion convergence (emulator size, device count), multi-population reproducibility (no N10 metric seed-sensitive), the evidence audit and the Bayesian convergence status. `tests/test_equations.py` compares the phase equations with an RC ODE integration, the drift factor and steadiness with explicit AR(1) simulation, the Student-t averaging approximation with simulation (worst error about 1.2 points in pair probability), BCH dimension with a GF(2) rank, HKDF with the `cryptography` package and RFC 5869, PSIS k-hat with Pareto tails, rank R-hat with mixed and stuck chains, Sobol with Ishigami, and Lehmer-digit min-entropy with enumeration. `tools/reproduce_full.py` reruns everything in a fresh virtual environment from the lock file and compares every number and every stage's data.

**Provenance.** Version 3.1 results are frozen in `results/archive/v3.1/` with `SHA256SUMS`; every stage records its dependency code hash, profile, parameters and library versions, and `results/lineage.json` maps every number to its stage file and hash.

## Reproducibility

All random generators are seeded. The full run is deterministic on the same
library versions: numpy 2.5, scipy 1.18, matplotlib 3.11, cryptography 50,
unicorn 2.1, capstone 5.0, scikit-learn 1.9.
