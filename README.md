
# GPIO SCHMITT-TRIGGER PHYSICAL UNCLONABLE FUNCTION (PUF)

> **Domain:** Hardware Security | Physical Unclonable Functions | Embedded Systems | FPGA | Computational Modelling

---

## Overview

This project presents a research-oriented study and implementation of a GPIO-based Schmitt-trigger Physical Unclonable Function (PUF), based on the IEEE Access 2025 research paper, *Novel Physical Unclonable Function Implementation for Microcontrollers and Field Programmable Gate Arrays*.

The proposed PUF architecture exploits the inherent electrical characteristics of GPIO interfaces and Schmitt-trigger circuitry to generate device-specific responses. By measuring and comparing oscillation periods associated with selected GPIO pins, the system generates challenge-response pairs that can be investigated for hardware identification and authentication applications.

The project combines a paper-calibrated computational model, statistical evaluation, security analysis, embedded key reconstruction, and FPGA-oriented RTL development. It further investigates environmental variations, response reliability, key generation, authentication threats, and the limitations of comparison-based PUF architectures.

The computational study is designed to reproduce and investigate published behaviour while distinguishing experimentally supported observations from model-dependent predictions.

---

## Objectives

- Study the operating principle of GPIO-based Schmitt-trigger PUF architectures.
- Develop a computational model based on the reference IEEE research paper.
- Model Schmitt-trigger threshold variations and RC oscillation behaviour.
- Generate PUF challenge-response pairs using GPIO period comparisons.
- Evaluate uniqueness, uniformity, steadiness, and reliability.
- Investigate temperature, supply-voltage, noise, and ageing effects.
- Analyse response predictability and machine-learning-based attacks.
- Investigate PUF-based key generation and reconstruction.
- Evaluate helper-data security and authentication vulnerabilities.
- Develop FPGA RTL modules for hardware-oriented implementation.
- Establish reproducible experiments through automated validation and testing.

---

## Key Contributions

- Developed a paper-calibrated computational model of a GPIO Schmitt-trigger PUF.
- Implemented RC oscillation and Schmitt-trigger threshold modelling.
- Reproduced and evaluated published PUF measurements using computational experiments.
- Investigated device-to-device and pin-to-pin variations.
- Developed statistical evaluation methods for PUF response characteristics.
- Implemented temperature, supply-voltage, noise, and ageing studies.
- Investigated comparison-based response predictability and machine-learning attacks.
- Developed a PUF-based key-generation and reconstruction workflow.
- Evaluated helper-data manipulation, replay, substitution, and authentication attacks.
- Implemented embedded C key-reconstruction functionality.
- Developed FPGA-oriented Verilog RTL modules for GPIO period measurement and response generation.
- Established automated testing, evidence classification, and reproducibility checks.

---

## Features

- GPIO Schmitt-Trigger PUF Modelling
- RC Oscillation Period Modelling
- Challenge-Response Generation
- Device and Pin Variation Analysis
- PUF Uniqueness Evaluation
- Response Uniformity Analysis
- Steadiness and Reliability Evaluation
- Temperature Variation Analysis
- Supply-Voltage Sensitivity Analysis
- Noise and Ageing Modelling
- Minimum Entropy Evaluation
- Machine-Learning-Based Attack Analysis
- PUF-Based Key Generation
- BCH Error-Correction Support
- Helper-Data Security Analysis
- Authentication Protocol Evaluation
- Embedded C Key Reconstruction
- Cortex-M0+ Firmware Emulation
- FPGA-Based RTL Development
- Automated Testing and Reproducibility
- Interactive Results Dashboard

---

## Reference Research Paper

**Title:** Novel Physical Unclonable Function Implementation for Microcontrollers and Field Programmable Gate Arrays

**Authors:** Marco Grossi, Martin Omaña, Cecilia Metra, and Andrea Acquaviva

**Journal:** IEEE Access, Volume 13, 2025, Pages 55970–55983

**DOI:** [10.1109/ACCESS.2025.3555438](https://doi.org/10.1109/ACCESS.2025.3555438)

The project uses the above publication as its primary reference for the PUF architecture, mathematical modelling, calibration, and experimental comparison.

---

## System Architecture

The project is organised into interconnected software, security, embedded, and hardware-oriented components.

### Functional Modules

- **Schmitt-Trigger Model:** Represents the GPIO input threshold behaviour.
- **RC Oscillator Model:** Models oscillation periods and their dependence on circuit parameters.
- **PUF Response Generator:** Generates binary responses by comparing measured periods.
- **Calibration Module:** Calibrates model parameters against published experimental data.
- **Statistical Evaluation:** Computes PUF performance and reliability metrics.
- **Environmental Analysis:** Investigates temperature, voltage, noise, and ageing effects.
- **Security Analysis:** Evaluates response predictability and attack scenarios.
- **Key Generation:** Implements key extraction, helper-data generation, and reconstruction.
- **Authentication Module:** Investigates PUF-based identification and authentication protocols.
- **Embedded Implementation:** Provides C-based key reconstruction and Cortex-M0+ emulation.
- **FPGA RTL:** Implements period measurement, pin selection, UART communication, and PUF response generation.

The modular architecture separates physical modelling, statistical evaluation, security experiments, and hardware-oriented implementation to support independent testing and reproducibility.

---

## Development Tools and Technologies

| **Category** | **Technologies** |
| -------------------- | -------------------------------- |
| Programming Language | Python, C |
| Hardware Description | Verilog HDL |
| FPGA Development | Xilinx Vivado |
| FPGA Platform | Xilinx Basys-3 |
| Embedded Platform | ARM Cortex-M0+ emulation, RP2040 firmware |
| Numerical Computing | NumPy, SciPy |
| Data Analysis | Pandas, Matplotlib |
| Machine Learning | Scikit-learn |
| Cryptography | HKDF, HMAC-SHA-256, AES-GCM |
| Error Correction | BCH |
| Dashboard | Streamlit |
| Testing | Pytest, Hypothesis |
| Firmware Emulation | Unicorn |
| Version Control | Git, GitHub |

---

## Repository Structure

```text
GPIO-SCHMITT-TRIGGER-PUF/
│
├── pufkit/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── characterize.py
│   ├── device.py
│   ├── virtual.py
│   ├── metrics.py
│   ├── robustness.py
│   ├── keygen.py
│   ├── bch.py
│   ├── audit.py
│   ├── plots.py
│   └── io.py
│
├── twin/
│   ├── __init__.py
│   ├── physics.py
│   ├── calibrate.py
│   ├── validate.py
│   ├── validation_plus.py
│   ├── validation_v3.py
│   ├── experiments.py
│   ├── applications.py
│   ├── lifecycle.py
│   ├── bayes.py
│   ├── uq.py
│   ├── sec_auth.py
│   ├── sec_helper.py
│   ├── sec_scale.py
│   ├── run_all.py
│   └── run_extra.py
│
├── hardware_ready/
│   ├── fpga/
│   │   ├── rtl/
│   │   │   ├── puf_top.v
│   │   │   ├── period_measurement.v
│   │   │   ├── pin_mux.v
│   │   │   ├── uart_controller.v
│   │   │   ├── uart_rx.v
│   │   │   ├── uart_tx.v
│   │   │   ├── reset_sync.v
│   │   │   ├── xadc_temp.v
│   │   │   └── clock_wizard.v
│   │   │
│   │   ├── constraints/
│   │   ├── scripts/
│   │   └── sim/
│   │
│   └── rp2040/
│       ├── main.c
│       ├── relax.pio
│       └── CMakeLists.txt
│
├── embedded/
│   ├── common/
│   │   ├── pufkey.c
│   │   └── pufkey.h
│   │
│   └── emu/
│       ├── entry.c
│       ├── m0plus.ld
│       └── run_m0plus.py
│
├── dashboard/
│   ├── app.py
│   └── app_expert.py
│
├── results/
│   ├── REPORT.md
│   ├── numbers.json
│   ├── numbers.tex
│   ├── claims.md
│   ├── evidence_audit.md
│   ├── evidence_audit.json
│   ├── MANIFEST.json
│   ├── lineage.json
│   ├── stage_*.json
│   ├── figures/
│   └── tab/
│
├── tests/
│   ├── test_core.py
│   ├── test_equations.py
│   ├── test_properties.py
│   ├── test_adversarial.py
│   ├── test_independent.py
│   ├── test_dashboard.py
│   ├── test_c_vs_python.py
│   └── test_firmware_countermeasures.py
│
├── tools/
│   ├── validate_all.py
│   ├── verify_repro.py
│   ├── reproduce_full.py
│   ├── compare_runs.py
│   ├── check_paper.py
│   └── verify_noise_ratio.py
│
├── docs/
│   ├── PROJECT_PLAN.md
│   ├── METHODS.md
│   ├── RELATED_WORK.md
│   ├── LITERATURE_REVIEW.md
│   └── SUBMISSION_CHECK.md
│
├── paper/
│   ├── main.tex
│   ├── main.pdf
│   ├── authors.tex
│   └── refs.bib
│
├── validation_runs/
│
├── requirements.txt
├── requirements-lock.txt
├── Dockerfile
├── README.md
└── .github/
    └── workflows/
        └── ci.yml
```

---

## Project Milestones

| **Milestone** | **Status** |
| ---------------------------------- | ----------- |
| Reference Paper Analysis | ✅ Completed |
| PUF Architecture Modelling | ✅ Completed |
| Schmitt-Trigger Threshold Modelling | ✅ Completed |
| RC Oscillation Modelling | ✅ Completed |
| Computational PUF Response Generation | ✅ Completed |
| Statistical Metric Implementation | ✅ Completed |
| Paper Calibration and Comparison | ✅ Completed |
| Environmental Variation Analysis | ✅ Completed |
| Security and Attack Evaluation | ✅ Completed |
| PUF Key Generation and Reconstruction | ✅ Completed |
| Embedded C Implementation | ✅ Completed |
| Cortex-M0+ Firmware Emulation | ✅ Completed |
| FPGA RTL Development | ✅ Implemented |
| Automated Software Testing | ✅ Completed |
| Reproducibility Validation | ✅ Completed |
| Physical FPGA Characterization | 🔄 Ongoing |

---

## Software Implementation

The computational implementation is the primary experimental component of the project.

The model represents the behaviour of GPIO-based Schmitt-trigger PUFs through parameterised threshold, RC, noise, and environmental models.

The software implementation performs:

- Physical parameter calibration using published measurements.
- Virtual device and GPIO pin population generation.
- Challenge-response generation.
- Statistical evaluation of generated responses.
- Temperature and supply-voltage sensitivity analysis.
- Noise and ageing experiments.
- Reliability and key-generation evaluation.
- Security and authentication attack simulations.
- Uncertainty analysis and Bayesian model comparison.

The implementation uses fixed random seeds, recorded parameters, code hashes, and output manifests to support reproducibility.

---

## Experimental Results

The computational study compares its simulated outputs against the measurements reported in the reference paper.

### Comparison with Published Results

| **Metric** | **Published Paper** | **Computational Model** |
| -------------------- | ------------------: | ----------------------: |
| Mean Oscillation Period | 5.48 µs | 5.48 µs |
| Uniqueness | 49.75% | 52.12% |
| Uniformity | 49.92–50.09% | 49.89–50.34% |
| Randomness | 99.74% | 99.03% |
| Steadiness at A = 1000 | 99.33% | 99.10% |
| Minimum Entropy (m = 5) | 0.56 | 0.593 |

*The computational model values are simulated and calibrated or compared against published measurements. They are not new physical measurements.*

### Model Validation

The full-profile validation run reported:

| **Validation Check** | **Result** |
| -------------------- | ---------- |
| Automated Tests | 56 Passed |
| Helper-Data Fuzzing | 718 Cases, 0 Failures |
| Published Values Reproduced by Heavy-Noise Model | 40 / 42 |
| Held-Out Published Values Within 90% Predictive Band | 6 / 6 |
| Reproducibility Comparison | 200 / 200 Numbers Matched |
| Bayesian Convergence | Passed |
| Results Integrity Check | Passed |
| Overall Validation | 11 / 11 Checks Passed |

<badge>Software validation: PASS</badge>

### Security and Key-Generation Analysis

The project also investigates:

- Challenge-response predictability.
- Machine-learning-based response modelling.
- Comparison-based PUF attacks.
- Helper-data manipulation and substitution.
- Replay and rollback attacks.
- Authentication protocol vulnerabilities.
- Conditional key entropy.
- Key reconstruction reliability.
- Security countermeasures.

These results are computational security experiments and protocol evaluations, not a formal proof of hardware security.

---

## FPGA Implementation

The project includes an FPGA-oriented RTL implementation using Verilog HDL.

The hardware directory contains modules for:

- GPIO period measurement.
- GPIO pin selection and multiplexing.
- PUF response generation.
- UART reception and transmission.
- UART command control.
- Reset synchronisation.
- XADC temperature acquisition.
- FPGA clock generation.

The RTL is organised into independent modules to support simulation, synthesis, debugging, and further hardware experimentation.

The FPGA implementation is intended to provide a hardware platform for validating the computational model.

**Hardware validation is still ongoing.** The current FPGA diagnostic measurements have not yet demonstrated agreement with the reference paper. Therefore, the reported computational results must not be interpreted as experimentally verified FPGA performance.

---

## Dashboard and Result Visualization

The project includes two Streamlit dashboards for analysing the generated results.

### Guided Dashboard

The guided dashboard presents the principal experimental findings through organised sections covering:

- Comparison with published measurements.
- Prediction of held-out observations.
- Published measurement inconsistencies.
- Operating conditions and lifecycle behaviour.
- Security and key-generation analysis.

### Expert Dashboard

The expert dashboard provides more detailed access to:

- Digital twin parameters.
- Calibration results.
- Environmental analysis.
- Security experiments.
- Key-generation analysis.
- Embedded implementation.
- Validation and evidence classification.

The dashboards distinguish published values, shipped simulation results, and interactive calculations.

---

## Running the Project

### 1. Clone the Repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd GPIO-SCHMITT-TRIGGER-PUF
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

For the exact dependency versions:

```bash
python -m pip install -r requirements-lock.txt
```

Alternatively, install the supported dependency ranges:

```bash
python -m pip install -r requirements.txt
```

### 4. Run the Computational Experiments

For a quick execution:

```bash
python -m twin.run_all --quick
```

For the full experimental profile:

```bash
python -m twin.run_all
```

For an installation and execution check:

```bash
python -m twin.run_all --smoke
```

### 5. Run Automated Tests

```bash
python -m pytest -q tests
```

### 6. Run Project Validation

```bash
python tools/validate_all.py
```

### 7. Verify Reproducibility

```bash
python tools/verify_repro.py --smoke
```

### 8. Launch the Dashboard

Guided dashboard:

```bash
streamlit run dashboard/app.py
```

Expert dashboard:

```bash
streamlit run dashboard/app_expert.py
```

---

## Reproducibility and Validation

Reproducibility is an important part of this project.

The implementation incorporates:

- Fixed random seeds for computational experiments.
- Recorded model parameters and execution profiles.
- Dependency version tracking.
- SHA-256 code and result hashes.
- Stage-wise experimental result storage.
- Automated numerical validation.
- Independent implementation tests.
- Python and C implementation comparison.
- Evidence classification for reported claims.

The validation workflow checks the integrity of shipped results without modifying the existing `results/` directory.

---

## Limitations

The computational model is calibrated against published experimental measurements, but this does not establish that every model prediction will hold on physical hardware.

The following distinctions are important:

- **Published evidence:** Measurements and findings reported in the reference paper.
- **Calibrated or reproduced evidence:** Computational results derived from or compared against published measurements.
- **Conditional predictions:** Model-based predictions that depend on physical parameters not fully constrained by published measurements.
- **Hardware validation:** Physical characterization required to establish agreement between the model and real devices.

The FPGA RTL implementation is available for further experimentation, but physical validation remains ongoing.

---

## Future Work

The current project establishes a computational and hardware-oriented framework for investigating GPIO-based Schmitt-trigger PUFs.

Future enhancements include:

- Complete physical characterization using FPGA hardware.
- Measurement of GPIO oscillation periods under different operating conditions.
- Comparison of physical measurements with computational predictions.
- Evaluation across multiple physical devices.
- Improved response reliability under environmental variations.
- Investigation of threshold mismatch and routing-delay effects.
- Further optimization of PUF-based key generation.
- Enhanced hardware-based authentication.
- Validation of security countermeasures on physical embedded platforms.

---

## Acknowledgement

This project is based on the research published in IEEE Access:

**Marco Grossi, Martin Omaña, Cecilia Metra, and Andrea Acquaviva**, "Novel Physical Unclonable Function Implementation for Microcontrollers and Field Programmable Gate Arrays," IEEE Access, Volume 13, 2025, Pages 55970–55983.

[Read the Original Research Paper](https://doi.org/10.1109/ACCESS.2025.3555438)

---
