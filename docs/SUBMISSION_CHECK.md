# Submission check — manuscript v3.3 (generic IEEE conference, 6 pages)

Target: IEEE conference template (`IEEEtran`, `conference` option), 6-page limit including references.
No specific venue was chosen. Before submitting, re-check this list against the call for papers.

| Requirement | Status |
|---|---|
| IEEEtran conference class, IEEEtran bibliography style | yes (TeX Live `texlive-publishers`) |
| Page count ≤ 6 including references | 5 pages, US letter. A4 venues: rebuild with `\documentclass[conference,a4paper]{IEEEtran}` |
| All fonts embedded (needed for IEEE PDF eXpress) | yes, per `pdffonts` |
| Double-blind | anonymous by default (`paper/authors.tex`). The repository link must also be anonymised before review |
| Every number in the prose comes from a generated macro | `tools/check_paper.py`: 69 macros, 0 errors, no typed numbers |
| Every citation is in `refs.bib` | yes, 36 cited. DOIs of the references added in v3.3 resolve on Crossref |
| Claims limited to their evidence | Table I (claims with scope); Sec. V says the countermeasure result covers only the implemented attacks; Limitations section |
| The 2 of 42 unreproduced published values are explained | Sec. IV: they are the only two values never fitted, and they follow from the noise inconsistency |
| 62× noise inconsistency checked independently | `tools/verify_noise_ratio.py`; the paper reports the median-board range and the per-board range |
| Results reproduce | `tools/validate_all.py` run 20261130T185329Z: PASS 11/11. `results/` was not modified |

## Still open (needs a person, not software)
- Physical validation: no device has been measured. All P-class claims stay conditional until hardware tests are run (FPGA RTL and RP2040 firmware are in the repository).
- Literature: the base paper's forward citations could not be listed from open indexes. Before submission, check Google Scholar or IEEE Xplore "cited by" for the base paper (DOI 10.1109/ACCESS.2025.3555438).
- Contact the base paper's authors about the Table 2 / Figs. 9–12 noise discrepancy before publishing it as a finding.
- A venue's own rules (topic fit, page limit with or without references, any artifact policy).

The previous manuscript is archived at `paper/archive/main_v2.tex` and `main_v2.pdf`.
