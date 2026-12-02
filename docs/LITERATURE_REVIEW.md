# Systematic literature and novelty review

## Novelty in one paragraph

Two contributions have no precedent in the literature this review reached: a digital twin calibrated to one published PUF study and then tested against held-out data and unseen virtual populations, and the internal inconsistency it exposes in that study (the noise level implied by Table 2 is about 60 times the one implied by Figs. 9-12). Everything else is a new instance of something known: the helper-data oracle belongs to the attack class of Delvaux and of Becker, the anchor is a form of trusted-storage integrity, the re-grouping leak is a case of the multiple-enrolment problem studied for SRAM PUFs, and the ranking attack, corner enrolment and small-sample min-entropy critique are established. The paper should claim exactly that.

## Protocol

**Questions.** RQ1 Has anyone built a calibrated model or digital twin of a published PUF study and validated it? RQ2 What is known about GPIO, I/O-pin, Schmitt-trigger and relaxation-oscillator PUFs, and has the base paper been re-analysed? RQ3 What helper-data manipulation attacks and countermeasures exist for key generators like ours? RQ4 What is known about leakage across several helpers of one device (re-enrolment, reusability)? RQ5 Modelling attacks on comparison (ordering) PUFs. RQ6 Statistics of PUF evaluation (entropy estimation, sample size).

**Sources.** Crossref (bibliographic search, 100 records per query, and reference lists) and the arXiv API, queried from code; web search for forward citations and for abstracts Crossref lacks. OpenAlex and Semantic Scholar, which index forward citations, were refused by this environment's network; no subscription database (Scopus, Web of Science, IEEE Xplore search) was used, and no literature connector, as requested.

**Queries** (pre-registered, `docs/literature/search_log.json`): Q1 GPIO PUF on microcontroller pins; Q2 Schmitt-trigger / hysteresis PUF; Q3 relaxation / RC-oscillator PUF; Q4 digital twin / simulation / calibration of PUFs; Q5 helper-data manipulation; Q6 RO-PUF key generation by ordering or grouping; Q7 modelling attacks on RO PUFs; Q8 reusable fuzzy extractors and multiple enrolment; Q9 PUF min-entropy and evaluation statistics; Q10 intrinsic microcontroller PUF key generation.

**Screening.** Stage 1, titles: a record stays if its title names a PUF (or fuzzy extractor / helper data) and one of six topic patterns (`docs/literature/search_log.json`). Stage 2, abstracts and full texts: a record is included if it bears on one of the novelty claims below. Backward step: reference lists of the base paper (55 references), of Delvaux 2015 and of Becker 2019, already used in the earlier review. Forward step: targeted web searches for work citing the base paper, ioPUF+ and the key attack papers.

| Step | Records |
|---|---|
| Retrieved (10 Crossref queries x 100, arXiv) | 843 unique |
| Kept after title screen | 264 |
| Included from this search (new or confirming) | 20 |
| Already in the earlier review (`RELATED_WORK.md`) | 40 citations |
| Forward citations of the base paper | Crossref counts 7; none identifiable with the tools available (the University of Bologna repository listed 0 in Scopus and Web of Science when crawled) |

The full screening decision for every record is in `docs/literature/screening_log.csv`.

## Findings

### RQ1 Calibrated twins of published PUF studies

No paper in the search calibrates a model to one published PUF study and then tests it on data the fit did not use. The closest work is design-time simulation of a new PUF circuit, such as the post-layout simulation of [Takahashi 2019](https://doi.org/10.1109/isvlsi.2019.00086) (not read in full), and the digital-twin surveys for hardware security ([Airehenbuwa 2026](https://doi.org/10.1007/s41635-026-00198-w), [Ferens 2026](https://doi.org/10.1016/j.cose.2026.104885)), which do not report such a validation. The base paper's own simulations, if any, are not a twin of its measurements. This supports the claim of a new method, at moderate confidence, because forward citations could not be enumerated.

### RQ2 GPIO and hysteresis PUFs

The base design reuses the Schmitt triggers and one output driver of a GPIO interface with an external RC network to form astable oscillators whose periods are compared ([Grossi 2025](https://doi.org/10.1109/ACCESS.2025.3555438)). Three other designs reuse microcontroller I/O structures: internal pull-up resistors read with the on-chip comparator ([Vinko 2023](https://doi.org/10.3390/s23156769), not read in full), the pull-up/pull-down resistances of the GPIO ([Grossi 2025b](https://doi.org/10.1016/j.aeue.2025.156053), not read in full), and ioPUF+, which measures the I/O pull-up and pull-down resistors and adds a key-generation datapath, evaluated on 30 PSoC-5 devices (arXiv:2511.18412, not read in full). Schmitt-trigger and hysteresis PUFs also exist as custom circuits ([Kumar 2018](https://doi.org/10.1007/978-981-13-0680-8_20), [Bommana 2023](https://doi.org/10.1109/mwscas57524.2023.10406125), [Khan 2023](https://doi.org/10.1016/j.vlsi.2022.12.009), [Podeti 2022](https://doi.org/10.1007/978-3-030-96466-5_11), all not read in full); these are new silicon, not reuse of a commodity GPIO. None of the records found re-analyses the base paper's data. The inconsistency between its Table 2 and Figs. 9-12 is therefore reported here for the first time as far as this search reached; it was re-derived without the twin (`tools/verify_noise_ratio.py`: median-board ratio 59-63 for Gaussian, uniform and heavy-tailed pin populations, 28-105 across boards).

### RQ3 Helper-data manipulation and countermeasures

Manipulation attacks that read only whether reconstruction succeeds are an established class: [Delvaux 2014b](https://doi.org/10.1007/978-3-319-04852-9_6) (not read in full) on pattern-matching key generators, [Delvaux 2014](https://doi.org/10.7873/date.2014.085) on RO-PUF constructions including group-based ones, and [Becker 2019](https://doi.org/10.1109/TDSC.2017.2762675), who shows the hash check over helper data does not stop an attacker who chooses the codeword and computes the hash himself. The overview of [Delvaux 2015](https://doi.org/10.1109/TCAD.2014.2370531) lists detection schemes from a public hash of key and helper to signatures that need tamper-proof storage. Constructions that avoid leakage or manipulation in other ways include code-word masking on a microcontroller SRAM PUF ([Laban 2021](https://doi.org/10.1016/j.micpro.2020.103369), not read in full), helper-data masking ([Ali Pour 2022](https://doi.org/10.1109/access.2022.3165284), not read in full) and helper-aware cloning attacks ([Yoshikawa 2017](https://doi.org/10.1109/smartcloud.2017.14), not read in full). Our oracle is a new instance of the Becker class on an ordering-based group/Lehmer generator, using header downgrade; the anchor is a trusted-storage defence; both were evaluated only against the crafted-helper attacks implemented here.

### RQ4 Several helpers for one device

The leakage of multiple helpers is a known problem with known solutions. Reusability was defined by [Boyen 2004](https://doi.org/10.1145/1030083.1030096) and developed in [Boyen 2007](https://doi.org/10.1007/978-1-84628-984-2_6) and [Canetti 2020](https://doi.org/10.1007/s00145-020-09367-8) (all not read in full). For SRAM PUFs, [Kusters 2017](https://doi.org/10.1109/isit.2017.8006840) (not read in full) analyse fuzzy-commitment and syndrome schemes when several enrolments create several keys, and [Kusters 2019](https://doi.org/10.1109/tifs.2019.2895552) (not read in full) characterise the secret-key capacity of multiple enrolments in which the helper data reveal nothing about the keys, under a permutation-symmetry model of the SRAM PUF. Our re-grouping result is a case of this problem for an ordering-based generator, where re-grouping changes the encoded string; it is a new instance, and the published constructions are the remedy to cite.

### RQ5 and RQ6

Modelling attacks on RO and comparison PUFs and the transitivity of ordering bits are established ([Rührmair 2010](https://doi.org/10.1145/1866307.1866335), not read in full; [Delvaux 2014](https://doi.org/10.7873/date.2014.085)); the Bradley-Terry encoding ([Bradley 1952](https://doi.org/10.2307/2334029)) is the standard model for rankings. Small-sample estimation of PUF metrics is a known weakness ([Wilde 2019](https://doi.org/10.1109/NEWCAS44328.2019.8961298)); [Li 2019](https://doi.org/10.1504/ijcse.2019.100242) (not read in full) models SRAM-PUF min-entropy computationally. Our min-entropy observation is a new instance of the small-sample problem.

## Novelty verdicts

| Claim in the paper | Closest prior work | Verdict | Confidence | What would overturn it |
|---|---|---|---|---|
| Twin calibrated to one published PUF study, tested on held-out data and unseen virtual populations | design-time simulation; DT surveys | **new method** | moderate | a forward citation of any calibrated-model study the search could not enumerate |
| Table 2 and Figs. 9-12 of the base paper imply noise levels about 60x apart (28-105x by board) | none | **new finding** | high for the arithmetic (re-derived without the twin); moderate for priority | an erratum or a citing paper reporting it |
| Only noise relative to mismatch is identifiable from the published data | none found | **new** | moderate | as above |
| Ranking (Bradley-Terry) attack clones raw CRPs after one session | Rührmair 2010; Delvaux 2014 | known attack, new quantification | high | - |
| Helper-data oracle recovers the key in about 80 queries, also on firmware | Delvaux 2014, 2014b; Becker 2019 | **new instance** of a known class | high | - |
| Header policy and helper anchor stop the implemented crafted-helper attacks | trusted storage in Delvaux 2015; Laban 2021; Ali Pour 2022 | new evaluation of known defence types; **no claim of general resistance** | high | - |
| Re-grouping refresh voids the entropy bound | Boyen 2004/2007; Canetti 2020; Kusters 2017/2019 | **new instance** of the multiple-enrolment problem | moderate | an ordering-PUF reusability analysis not found |
| Min-entropy 0.56 equals the ideal value at five devices | Wilde 2019 | new instance | high | - |
| Corner enrolment and robust configuration | Gao 2019; Yin 2009 | known idea, new evaluation | high | - |

Coverage: the forward citations of the base paper could not be listed, so a re-analysis of it published since March 2025 could have been missed; Crossref and arXiv were searched by title and abstract terms only. Becker 2019, Delvaux 2015 and the base paper were read in full, through summaries of their full text, so check exact numbers against them before reuse; every other paper cited here that is marked "not read in full" was judged from its abstract or title. The search record and screening decisions are in `docs/literature/`.
