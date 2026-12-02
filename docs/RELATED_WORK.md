# Related work and novelty

This review was compiled on 30 Nov 2026 from open-web sources (no literature database was used).

**Bottom line:**
- Almost every *building block* in this project is published prior art.
- What we did not find in the literature is the *method*: a twin calibrated to a single published PUF study, with tests that could have failed.
- Several *findings* are new because they are about this specific design. The main ones are the 62× inconsistency, the corner-enrolment result, and the dependence of entropy on unmeasured physics.

The paper should claim the method and the findings, and cite the building blocks.

## Digital twins and calibrated models of PUFs

**Digital twins of PUFs.** The hardware-security digital-twin literature does not address PUFs.
- [Airehenbuwa 2026](https://doi.org/10.1007/s41635-026-00198-w) surveys digital twins for hardware security. It covers counterfeit detection, side-channel leakage, thermal attacks and LLM-assisted design.
- We found no passage on PUFs in it. The text we read was cut off in the reference list, so this is a search result, not a proof.

**Modelling in the PUF literature means attacks.**
- The most recent systematic review, [Ferens 2026](https://doi.org/10.1016/j.cose.2026.104885), screened 222 papers from 2013–2024.
- It classifies models as parametric, finite-state, black-box, white-box or physical, almost always as attacks or trusted clones.
- It does not treat simulation models calibrated to measured hardware as a category of their own.

**Closest relatives** are statistical models fitted to measurements, and simulators that are not tied to any particular measured study:
- [Hiller 2013](https://doi.org/10.1109/RECOSOC.2013.6581531) (not read in full) derives RO-PUF bit-error probabilities from measured frequency distributions instead of counting flips. Our closed-form steadiness model does the same for this design.
- The pypuf toolbox (pypi.org/project/pypuf) simulates idealised delay PUFs for attack research.

**Gap:** we found no work that does both of the following.
- Calibrates a PUF model to a single published study for which no raw data is available.
- Tests that model with checks that could fail: held-out data, cross-board prediction, parameter recovery, and global sensitivity of the conclusions.

**Overlapping prior art:** the per-pair Gaussian error model itself is standard.

## Modelling attacks on comparison PUFs

**The attack class is old.**
- [Rührmair 2010](https://doi.org/10.1145/1866307.1866335) (not read in full) reported numerical modelling attacks that break ring-oscillator PUFs "of arbitrary sizes".
- [Rührmair 2013](https://doi.org/10.1109/tifs.2013.2279798) (not read in full) repeated such attacks on silicon data.

**The structure is also known.**
- Comparison PUFs reveal only the order of N delays, so their entropy is at most log2(N!).
- Bits are related by transitivity: [Delvaux 2014](https://doi.org/10.7873/date.2014.085) gives the three-oscillator example A<B, B<C implies A<C.
- [Yin 2013](https://doi.org/10.7873/date.2013.094) designed a group-based RO PUF around the same ordering view, using Kendall-type codes over each group.

**Entropy estimates are known to be fragile.**
- Spatial structure can make RO bits predictable, and adjacent-pair comparisons were proposed as a fix ([Wilde 2014](https://doi.org/10.1109/ISICIR.2014.7029528), not read in full).
- [Katzenbeisser 2012](https://doi.org/10.1007/978-3-642-33027-8_17) found that 96 RO-PUF ASICs had low min-entropy, and that their responses compressed to 77 % of their length under every test condition.
- [Wilde 2019](https://doi.org/10.1109/newcas44328.2019.8961298) showed that a bit-alias estimate within ±0.05 at 99 % confidence needs about 650–680 devices. Most PUF papers test fewer than 20.

**What is ours:** the knowledge is general; what is new is applying it to the GPIO Schmitt-trigger PUF.
1. **Attack encoding.** The base paper's 64 % logistic-regression result comes from its encoding. With the 10-bit raw challenge word as input, the model cannot express a ranking. The standard [Bradley 1952](https://doi.org/10.2307/2334029) encoding (e_i − e_j) reaches the noise ceiling from about 435 bits.
2. **Min-entropy at m = 5.** The published H_min = 0.56 equals the estimator's expected value for perfectly random bits at m = 5. This is a concrete instance of the small-sample problem that Wilde & Pehl describe, though their paper does not quantify H_min bias itself.
3. **Forgery.** Raw-CRP authentication is forged after one eavesdropped session.

**Do not claim** the attack or the bound as contributions.

## Reliability under temperature and supply

**For RO PUFs this is well characterised.**
- In the 65 nm UNIQUE ASICs, RO bit-error rates rose only slightly at −40 °C, at +85 °C, and under ±10 % supply ([Katzenbeisser 2012](https://doi.org/10.1007/978-3-642-33027-8_17)).
- Reliability-oriented designs compensate in three ways:
  - by selecting oscillator pairs with a large frequency gap ([Suh 2007](https://doi.org/10.1145/1278480.1278484), not read in full);
  - by grouping oscillators with a minimum gap of about 2–2.6σ ([Yin 2013](https://doi.org/10.7873/date.2013.094));
  - by reusing temperature-unstable pairs cooperatively ([Yin 2009](https://doi.org/10.1109/hst.2009.5225055), not read in full).

**For this circuit, only the base paper measured anything,** and only temperature on FPGAs. There is no supply data and no microcontroller data.

**What is ours** is the design-specific mechanism, offered as a hypothesis for hardware to test, not as a measured result:
- t_L = τ ln(V_H/V_L) is invariant to common threshold scaling;
- the D − βP feature;
- the supply-vs-temperature ranking.

## Key generation from comparison PUFs

**The pipeline is PUFKY's.** Our key generator uses group ordering, Lehmer coding, Gray coding, a BCH code-offset and a hash.
- [Maes 2012](https://doi.org/10.1007/978-3-642-33027-8_18) built exactly this on Spartan-6 RO PUFs: batches of 16 oscillators give 44.25 bits of entropy each.
- PUFKY uses a repetition(7,1) inner code with a BCH(318,174,17) outer code, and a SPONGENT hash. It targets a failure rate below 10⁻⁹ and extracts in 5.62 ms.
- PUFKY's reliability was tested at about 10 °C and 80 °C, with no supply variation.
- The code-offset construction is from [Dodis 2004](https://doi.org/10.1007/978-3-540-24676-3_31) (not read in full).

**Multi-condition enrolment is known.**
- [Gao 2019](https://doi.org/10.1109/tifs.2018.2886624) enrols reference responses at −15, 25 and 80 °C, which cuts SRAM-PUF error-correction cost by about 45 %. It does not select bits that are stable across conditions.
- Yin 2009 uses temperature-aware pair selection.

**Our variant is different:** it measures the four temperature × voltage corners and keeps only orderings that are stable across all of them.

**GPIO PUFs with keys already exist.**
- [Vinko 2023](https://doi.org/10.3390/s23156769) (not read in full) uses pull-up resistors with an on-chip comparator.
- [Grossi 2025b](https://doi.org/10.1016/j.aeue.2025.156053) (not read in full) uses pull-up and pull-down resistances.
- ioPUF+ (Porlapothula et al., arXiv:2511.18412, a preprint) is the closest:
  - it builds 190 comparison bits from 10 pins' pull-up/pull-down readings;
  - it uses BCH(255,215,5) and SHA-256 to make a key, and AES-128 for ECG data on a PSoC-5;
  - it was measured on 32 boards up to 70 °C and from 3.5 V to 5.25 V;
  - it reports 16.4 kB of flash and 175 ms for PUF + BCH + hash.

**Helper-data attacks** apply to group-based constructions.
- [Delvaux 2014](https://doi.org/10.7873/date.2014.085) recovers keys by manipulating grouping and entropy-distiller helper data, observing only whether the key reconstructs.
- Our helper data (the grouping and the code offset) is in that class. A key-check tag does not prevent the attack, because failures remain observable.

**What is ours:**
- The finding that single-factor stress enrolment misses combined corners, while four-corner enrolment fixes envelope failures across the sampled physics.
- Choosing a configuration by robustness across unconstrained physics.
- The result that the attainable entropy depends on parameters the published data cannot identify.

The embedded cost (2.7 kB of flash, 0.71 ms) is an emulation, not a measurement. That makes it weaker evidence than ioPUF+'s measured profile, and it should be presented that way.

## Aging and threshold characterisation

**Aging degrades RO-PUF reliability.**
- [Maiti 2011](https://doi.org/10.1109/fpl.2011.35) (not read in full) found this under accelerated aging of 90 nm FPGAs, while randomness was unaffected.
- [Maiti 2014](https://doi.org/10.1109/tvlsi.2013.2279875) (not read in full) extends the study.
- NBTI threshold shifts follow a power law in time with exponent of about 1/6–1/4. Our t^0.2 falls inside that range.

**No aging data exist for GPIO input thresholds.** Our aging results are therefore a sweep with an assumed magnitude.

**Threshold-resolved measurement is new as far as this search reached.** We found no prior work that does any of the following for GPIO hysteresis:
- separates t_H and t_L;
- inverts the RC equations for V_IH and V_IL;
- uses capacitance sweeps to separate parasitics and loop delay.

## Version 3.1 benchmark: helper data, reuse, protocols, validation

### Helper-data manipulation after Delvaux 2014

Attacks that change public helper data and read only whether reconstruction succeeds are an established class, and they survive the obvious integrity check. [Delvaux 2014b](https://doi.org/10.1007/978-3-319-04852-9_6) (not read in full) introduced them for pattern-matching key generators, and [Delvaux 2014](https://doi.org/10.7873/date.2014.085) extended them to RO-PUF constructions including group-based RO PUFs. The overview by [Delvaux 2015](https://doi.org/10.1109/TCAD.2014.2370531) treats helper data as readable and writable by the attacker and lists four detection schemes; it rates a public hash of key and helper as full protection against manipulation through the application interface, and a signature over the helper (which needs tamper-proof storage of a public key) as protection also against manipulation-enhanced physical attacks. [Becker 2019](https://doi.org/10.1109/TDSC.2017.2762675) then showed that this hash check is not enough in practice: the attacker chooses the codeword the decoder will land on, computes the matching hash himself and so sets the key, observing only success or failure; extending this block by block recovers the original key, and the paper estimates the cost per decoder (for example about 2^11 for majority-logic Reed decoding at 85% reliability). Becker's remedy is a decoder whose error pattern does not depend on the codeword, not trusted storage. [Strieder 2021](https://doi.org/10.46586/tches.v2021.i2.1-36) (not read in full) adds a passive route, learning PUF dependencies from public helper data and challenges.

N5's comparison-oracle attack belongs to Becker's class: the crafted helper carries a valid tag for the response the attacker expects, so the tag of [Delvaux 2015](https://doi.org/10.1109/TCAD.2014.2370531)'s scheme (a) does not stop it. Three things in N5 are not in these papers as far as they were read: the attack changes the header (code parameters, group count, beta, L) to shrink each query to one ordering comparison, it recovers the whole pin ordering by merge sort in about 80 queries on an ordering-based group/Lehmer key generator, and it is confirmed on the firmware itself. The helper anchor is a form of the trusted-storage defence (16 bytes of integrity-protected memory, no secret), and the header policy is a cheaper partial defence specific to this construction; neither replaces the decoder-level fix Becker proposes, which N5 does not test.

### Reusing a source: several helpers for one device

Publishing several helpers for the same source can leak more than one helper does. [Boyen 2004](https://doi.org/10.1145/1030083.1030096) (not read in full) defined reusability and, as later work reports, showed the code-offset construction with a linear code to be reusable in his outsider model; [Canetti 2020](https://doi.org/10.1007/s00145-020-09367-8) (not read in full) constructs reusable fuzzy extractors without assumptions on how readings are correlated; [Maes 2016](https://doi.org/10.1007/s13389-016-0125-6) (not read in full) gives a reusable variant of its debiasing schemes for PUFs; and [Delvaux 2015](https://doi.org/10.1109/TCAD.2014.2370531) notes that repeated exposure "might" increase leakage and recommends the syndrome construction, whose n − k bound stays valid. N7's multi-helper bounds fit this picture. When a refresh keeps the enrolled grouping, Boyen's result suggests the extra syndromes leak little beyond n − k, so N7's per-helper error-pattern charge is conservative. When a refresh re-runs grouping, as the N9 lifecycle does, the encoded string itself changes structure, these results do not apply, and N7 can give no lower bound; this re-grouping leak of ordering-based key generators is not treated in the papers read here.

### Protocol attacks and countermeasures

The protocol findings of N6 reproduce known facts rather than new ones: relaying succeeds against any challenge-response authentication without distance bounding ([Brands 1994](https://doi.org/10.1007/3-540-48285-7_30), not read in full), and for raw-CRP authentication the lockdown protocol of [Yu 2016](https://doi.org/10.1109/TMSCS.2016.2553027) (not read in full) limits the CRPs an attacker can collect, which is the class of defence that N6's one-session Bradley-Terry clone argues for. Robust fuzzy extractors ([Boyen 2005](https://doi.org/10.1007/11426639_9), [Dodis 2012](https://doi.org/10.1109/TIT.2012.2200290), both not read in full) give provable protection of helper data in theory, but [Becker 2019](https://doi.org/10.1109/TDSC.2017.2762675) shows the provable construction does not meet the error-correction needs of PUFs.

### Calibration and validation methods

The Bayesian side uses standard methods without changing them: calibration with a discrepancy term follows [Kennedy 2001](https://doi.org/10.1111/1467-9868.00294) (not read in full); WAIC and PSIS leave-one-out follow [Vehtari 2016](https://doi.org/10.1007/s11222-016-9696-4) (not read in full); rank-normalised R-hat and bulk/tail ESS follow [Vehtari 2021](https://doi.org/10.1214/20-BA1221) (not read in full); the samplers are the affine-invariant ensemble of [Goodman 2010](https://doi.org/10.2140/camcos.2010.5.65) (not read in full), differential evolution moves after [Braak 2006](https://doi.org/10.1007/s11222-006-8769-1) (not read in full) and parallel tempering ([Earl 2005](https://doi.org/10.1039/B509983H), not read in full); simulation-based calibration follows Talts et al. 2018 (arXiv:1804.06788); Sobol indices use the estimators surveyed by [Saltelli 2010](https://doi.org/10.1016/j.cpc.2009.09.018) (not read in full). What is new is their application to a published PUF study: a held-out and unseen-population validation of a hardware-security twin, which the systematic review of [Ferens 2026](https://doi.org/10.1016/j.cose.2026.104885) did not report.

## Novelty matrix

| Item | Prior art | Status here |
|---|---|---|
| Calibrated twin of one published PUF study, with falsifiable validation | none found ([Ferens 2026](https://doi.org/10.1016/j.cose.2026.104885), [Airehenbuwa 2026](https://doi.org/10.1007/s41635-026-00198-w)) | **new method** |
| Identifiability result (only noise / mismatch ratios are identifiable from the paper) | none found | **new** |
| 62× noise inconsistency; unspecified tie rule | base paper only | **new finding** |
| H_min = 0.56 equals the ideal value at m = 5 | general small-sample critique ([Wilde 2019](https://doi.org/10.1109/newcas44328.2019.8961298)) | **new instance** |
| Ranking / BT attack, log2 N! bound, transitivity | [Rührmair 2010](https://doi.org/10.1145/1866307.1866335), [Delvaux 2014](https://doi.org/10.7873/date.2014.085) | known; applied here |
| Raw-CRP forgery after one session | known attack class | new quantification |
| t_H / t_L threshold-resolved method | none found | **new method** (twin-validated only) |
| Supply-invariance of t_L; D − βP feature | none found | **new hypothesis** |
| Group + Lehmer-Gray + BCH + hash | [Maes 2012](https://doi.org/10.1007/978-3-642-33027-8_18) | known; reused |
| Multi-condition enrolment | [Gao 2019](https://doi.org/10.1109/tifs.2018.2886624), [Yin 2009](https://doi.org/10.1109/hst.2009.5225055) | known; corner variant and its necessity shown here |
| Robust configuration across unconstrained physics; entropy range | none found | **new** |
| GPIO PUF key generation on an MCU | ioPUF+ (arXiv:2511.18412), [Vinko 2023](https://doi.org/10.3390/s23156769) | known; ours is emulated only |
| Helper-data manipulation vulnerability | [Delvaux 2014](https://doi.org/10.7873/date.2014.085), [Becker 2019](https://doi.org/10.1109/TDSC.2017.2762675) | known class; **new instance**: header downgrade to single comparisons, full ordering by merge sort in ~80 queries, confirmed on firmware (N5) |
| Hash(key, helper) as helper integrity | [Delvaux 2015](https://doi.org/10.1109/TCAD.2014.2370531) (rated full protection at the application interface) | shown insufficient for this construction, consistent with [Becker 2019](https://doi.org/10.1109/TDSC.2017.2762675) |
| Helper anchor (16 B trusted storage); header policy | trusted-storage defences in [Delvaux 2015](https://doi.org/10.1109/TCAD.2014.2370531) | known in spirit; **new evaluation** on Python and firmware under identical attacks |
| Leakage across several published helpers | [Boyen 2004](https://doi.org/10.1145/1030083.1030096) (not read in full), [Canetti 2020](https://doi.org/10.1007/s00145-020-09367-8) (not read in full) | **new for ordering-based key generators**: re-grouping refresh voids the bound (N7) |
| Protocol attack suite (nonce size, collisions, predictable and reused nonces, relay, desynchronisation) | standard; relay needs distance bounding ([Brands 1994](https://doi.org/10.1007/3-540-48285-7_30), not read in full) | known; quantified here with analytic and simulated rates |
| Held-out, simulation-based and unseen-population validation of a PUF twin (V10-V12) | methods: [Kennedy 2001](https://doi.org/10.1111/1467-9868.00294), [Vehtari 2016](https://doi.org/10.1007/s11222-016-9696-4), [Vehtari 2021](https://doi.org/10.1214/20-BA1221) (not read in full) | **new application** |
| Large-scale multi-population security statistics (N10) | small-sample critique ([Wilde 2019](https://doi.org/10.1109/newcas44328.2019.8961298)) | **new instance** |

**Coverage:**
- **Sources searched:** web search, and full-text pages fetched by a summarising tool. No bibliographic database or citation index was used (at your request), so forward citations of the base paper and of the 2025–2026 works may be incomplete.
- **How the papers were read:** the papers not marked "not read in full" came to me as automatic summaries of their full text, not the text itself. Check exact numbers against the papers before reuse.
- **Rührmair 2010:** the full text could not be opened (blocked at three hosts). Its RO-PUF attack details, such as query counts, are therefore not cited.
- **Version 3.1 additions:** Becker 2019 (ePrint version) and Delvaux 2015 (author version) were read in full through summaries of their full text; the reusability, robust-extractor, protocol and statistics papers are cited from abstracts and secondary statements and are marked.
