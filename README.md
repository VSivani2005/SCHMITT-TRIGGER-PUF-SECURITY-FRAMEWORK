GPIO SCHMITT-TRIGGER PHYSICAL UNCLONABLE FUNCTION (PUF)
A Paper-Calibrated Computational Study and FPGA Implementation of a GPIO-Based Physical Unclonable Function
Overview
Physical Unclonable Functions (PUFs) are hardware-based security primitives that use manufacturing variations in electronic components to generate device-specific responses. These responses can be used for device identification, authentication, and cryptographic key generation.

This project studies a GPIO-based Schmitt-trigger PUF architecture proposed in the IEEE Access 2025 paper, Novel Physical Unclonable Function Implementation for Microcontrollers and Field Programmable Gate Arrays.

The project combines a paper-calibrated computational model, statistical evaluation, security analysis, embedded implementation, and FPGA RTL development.

The primary objective is to investigate the behaviour, reliability, uniqueness, and security limitations of the proposed PUF architecture through reproducible software experiments and hardware-oriented implementation.
Reference Paper
Title: Novel Physical Unclonable Function Implementation for Microcontrollers and Field Programmable Gate Arrays

Authors: Marco Grossi, Martin Omaña, Cecilia Metra, and Andrea Acquaviva

Journal: IEEE Access, Volume 13, 2025, Pages 55970–55983

DOI: 10.1109/ACCESS.2025.3555438
Project Objectives
- Study the operating principle of a GPIO-based Schmitt-trigger PUF.
- Develop a computational model based on the reference paper.
- Evaluate PUF response characteristics using statistical metrics.
- Investigate temperature, supply-voltage, noise, and ageing effects.
- Analyse response reliability and key-generation behaviour.
- Evaluate security vulnerabilities and authentication mechanisms.
- Develop FPGA RTL modules for hardware-oriented implementation.
- Validate software experiments through automated tests and reproducibility checks.
Working Principle
The architecture uses the inherent behaviour of GPIO pins and their Schmitt-trigger input circuitry.

The basic response-generation process is:
1. An RC network is used to influence the GPIO input voltage.
2. The Schmitt-trigger input changes its output state when its voltage crosses the relevant threshold.
3. The resulting oscillation period is measured.
4. Period measurements from selected GPIO pins are compared.
5. The comparison generates a binary response.
The response bit is defined as:
\[
R(i,j)=
\begin{cases}
1, & P(i)>P(j)\\
0, & P(i)\leq P(j)
\end{cases}
\]

where \(P(i)\) and \(P(j)\) represent the measured periods associated with two selected GPIO pins.

By comparing multiple pin pairs, the system generates a PUF response that can be evaluated for uniqueness, uniformity, steadiness, and reliability.
Project Architecture
The project is organised into the following major components.
1. Computational PUF Model
The computational model represents the behaviour of the GPIO Schmitt-trigger PUF using parameters and relationships derived from the reference paper.

It includes:
- Schmitt-trigger threshold modelling.
- RC oscillation and period modelling.
- Temperature and supply-voltage effects.
- Noise and timing variations.
- Device-to-device and pin-to-pin variations.
- Ageing and environmental effects.
2. Statistical Evaluation
The software evaluates important PUF characteristics, including:
Metric	Purpose
Uniqueness	Measures differences between responses from different devices
Uniformity	Measures the proportion of ones and zeros
Steadiness	Evaluates response consistency across repeated measurements
Reliability	Measures response stability under changing operating conditions
Minimum Entropy	Evaluates uncertainty in generated responses and keys

Additional experiments investigate response predictability, statistical uncertainty, and security-related properties.
3. Security Analysis
The project investigates security considerations associated with PUF-based authentication and key generation.

The analysis includes:
- Challenge-response predictability.
- Machine-learning-based attacks.
- Helper-data manipulation.
- Authentication replay attacks.
- Key reconstruction.
- Conditional key entropy.
- Security countermeasures.
- Key lifecycle and ageing considerations.
4. FPGA RTL Implementation
An FPGA-oriented implementation is included under hardware_ready/fpga/.

The RTL modules cover:
- GPIO period measurement.
- Pin selection and multiplexing.
- PUF response generation.
- UART communication.
- Reset synchronisation.
- Temperature monitoring support.
The FPGA implementation is intended for hardware experimentation and further validation.

Hardware validation status: The RTL and FPGA diagnostic workflow are included, but the physical measurements have not yet established agreement with the reference paper. The computational results should not be interpreted as measured FPGA performance.
Software Results and Validation
The computational experiments are evaluated against published measurements and through additional validation procedures.

The shipped full-profile validation run reported the following:
Validation	Result
Published values reproduced by the heavy-noise model	40 out of 42
Held-out published values within the 90% predictive band	6 out of 6
Automated tests passed	56
Overall validation checks passed	11 out of 11
Reproducibility comparison	200 out of 200 numbers matched
Unclassified evidence claims	0

Software validation: PASS
These results describe the shipped computational study and its validation procedures. They are not experimental measurements from physical FPGA boards.
Evidence and Limitations
An important part of this project is distinguishing between different types of evidence.
Evidence class	Meaning
Structural	Conclusions based on the mathematical or architectural properties of the system
Calibrated / reproduced	Results derived from or compared against published measurements
Conditional prediction	Predictions that depend on physical parameters not fully established by the reference measurements

The computational model is paper-calibrated. It is not a substitute for physical characterization of multiple FPGA or microcontroller devices.

Physical measurements are required to establish whether the predicted behaviour holds on actual hardware.
Technologies Used
- Programming: Python, C
- Hardware Description: Verilog HDL
- FPGA Development: Xilinx Vivado, Basys 3
- Numerical Computing: NumPy, SciPy
- Data Analysis: Pandas, Matplotlib, Scikit-learn
- Dashboard: Streamlit
- Embedded Analysis: ARM toolchain, Unicorn
- Testing: Pytest, Hypothesis
- Version Control: Git, GitHub
Repository Structure
GPIO-SCHMITT-TRIGGER-PUF/
│
├── README.md
├── requirements.txt
├── requirements-lock.txt
├── Dockerfile
│
├── pufkit/
│   ├── metrics.py
│   ├── device.py
│   ├── virtual.py
│   ├── robustness.py
│   ├── keygen.py
│   ├── audit.py
│   └── ...
│
├── twin/
│   ├── physics.py
│   ├── calibrate.py
│   ├── validate.py
│   ├── experiments.py
│   ├── applications.py
│   ├── sec_auth.py
│   ├── sec_helper.py
│   ├── lifecycle.py
│   ├── bayes.py
│   └── run_all.py
│
├── hardware_ready/
│   ├── fpga/
│   │   ├── rtl/
│   │   ├── constraints/
│   │   ├── scripts/
│   │   └── sim/
│   │
│   └── rp2040/
│
├── embedded/
│   ├── common/
│   └── emu/
│
├── dashboard/
│   ├── app.py
│   └── app_expert.py
│
├── results/
│   ├── numbers.json
│   ├── claims.md
│   ├── MANIFEST.json
│   └── ...
│
├── tests/
├── tools/
├── docs/
├── paper/
└── validation_runs/


Installation and Execution
1. Clone the repository
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd GPIO-SCHMITT-TRIGGER-PUF


2. Create a virtual environment
python -m venv .venv


Activate it on Windows:
.venv\Scripts\Activate.ps1


3. Install dependencies
python -m pip install -r requirements.txt


For the exact dependency versions used to produce the shipped results:
python -m pip install -r requirements-lock.txt


4. Run the computational model
For a quick execution:
python -m twin.run_all --quick


For the full experiment profile:
python -m twin.run_all


For a smaller installation and execution check:
python -m twin.run_all --smoke


5. Run automated tests
python -m pytest -q tests


6. Run the validation workflow
python tools/validate_all.py


7. Launch the results dashboard
Guided dashboard:
streamlit run dashboard/app.py


Expert dashboard:
streamlit run dashboard/app_expert.py


The guided dashboard presents the principal results, while the expert dashboard provides access to detailed experimental stages and analysis.
Reproducibility
Reproducibility is an important part of this project.
- Random generators use fixed seeds.
- Dependency versions are recorded.
- Experimental stages store their parameters and execution information.
- Results include a manifest containing file hashes.
- Automated tests check the software implementation.
- Reproducibility scripts compare generated values against the shipped reference results.
To verify the shipped results using a smaller execution:
python tools/verify_repro.py --smoke


For full reproducibility verification:
python tools/verify_repro.py


Future Work
- Complete physical characterization using FPGA hardware.
- Compare measured GPIO oscillation periods with the computational model.
- Investigate discrepancies between simulated and measured responses.
- Evaluate the PUF across multiple physical devices.
- Improve environmental robustness and response reliability.
- Further investigate secure key generation and authentication on embedded hardware.
Acknowledgement
This project is based on the research work published in IEEE Access:

Grossi, M., Omaña, M., Metra, C., and Acquaviva, A., "Novel Physical Unclonable Function Implementation for Microcontrollers and Field Programmable Gate Arrays," IEEE Access, 2025.

Read the original research paper.
