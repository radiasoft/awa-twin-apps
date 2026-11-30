<div align="center">

# AWA RF-Track Simulation Framework

**A modular Python framework for simulating and optimizing the
[Argonne Wakefield Accelerator](https://www.anl.gov/awa) beamline
using [RF-Track](https://gitlab.cern.ch/rf-track)**

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](#dependencies)
[![RF-Track](https://img.shields.io/badge/RF--Track-CERN-orange.svg)](https://gitlab.cern.ch/rf-track)
[![License](https://img.shields.io/badge/license-TBD-lightgrey.svg)](#)

</div>

## Quick Start

### Installing the package

#### UV (Recommended) - works on MacOS/Linux

New package manager developed in Rust. Much faster than conda. First install UV package manager on your computer. Then set up a pyproject.toml file.
The one included here will work, but you can remove unneeded packages such as xopt and dask for a lighter environment.

```bash
uv sync
source .venv/bin/activate
```

#### Pip - also works on MacOS/Linux

This will also use the same pyproject.toml.

```bash
python3 -m venv .venv  # make environment
source .venv/bin/activate  # Activate it
# Install the project and all dependencies listed in pyproject.toml
pip install -e .
```

#### Conda - Linux

Works, but much slower than UV.

```bash
conda env create -f environment.yml
conda activate rftrack
```

### HPC Environments

TODO

### Running a Simulation

```python
from awa_beamlines.cathode_to_YAG1 import cathode2YAG1_1d
from rftrack_utils.runner import execute_awa_simulation

results = execute_awa_simulation(
    params={"DS1current": 390, "L1Phi_deg": -10.0, "q_total": 2.0},
    builder_func=cathode2YAG1_1d,
)
```

---
## Lattices

### Table of Lattices

| Lattice        | Type    | Range       |
| -------------- | ------- | ----------- |
| Cathode-to-YAG1 | Volume  | 0–4 m       |
| Zone 1         | Volume  | 0–11.4 m    |
| Zone 2         | Lattice | 11.4–15.0 m |

### Location

All lattices are defined in `awa_beamlines`.

### Structure

Each lattice definition consists of three components:

1. **Default parameters dictionary** — Defines the default lattice element parameters.
2. **Element list** — A list of element dictionaries, each specifying an element type and its parameters.
3. **Build step** — Loops through each item in the element list and constructs either a *volume* or *lattice* simulation in RF-Track.

Supported element kinds: `cavity`, `cavity3d` (3D EM field map), `solenoid`, `screen`.

This design makes it straightforward to add new elements or adjust existing ones.

### 3D Field-Map Support

Zone 1 supports 3D complex EM field maps (`kind="cavity3d"`) via `init_cav_3D_EMfield()` in `rftrack_utils/preproc.py`. The 3D gun (`G4`) uses `G4_Efield-map.dat` / `G4_Bfield-map.dat`, and single-coupler linac maps (`linac-1cplr-*`) are also available. 1D axial maps (`linac.dat`) remain the default for linac cavities.

### Future Work

Once the PALS standard has been finalized, create a function to build a lattice directly from a PALS configuration file.


---

## Repository Structure

```txt
awa-rftrack-lattices/
│
├── pyproject.toml                    Package metadata & dependencies
│
├── awa_beamlines/                    Beamline definitions
│   ├── __init__.py
│   ├── cathode_to_YAG1.py            Cathode-to-YAG1 region (1D)
│   ├── zone1.py                      Zone 1 volume (1D + 3D variants)
│   └── zone2.py                      Zone 2 lattice
│
├── rftrack_utils/                    Simulation wrapper and utilities
│   ├── __init__.py
│   ├── preproc.py                    Preprocessing: bunch generation, field-map loading (1D & 3D), openPMD import, ASTRA load
│   ├── runner.py                     Autophasing + tracking
│   ├── visitor.py                    Visualization package
│   └── posproc.py                    Postprocessing: plotting, transport analysis, openPMD export
│
├── data/
│   ├── field_maps_1d/                1D axial field maps (Ez, Bz)
│   │   ├── README.md                 Generation notes (AUTOMESH / SF7 / AUTOFISH workflows)
│   │   ├── rf_gunG3.dat              RF gun field map (Gen 3)
│   │   ├── rf_gunG4.dat              RF gun field map (Gen 4)
│   │   ├── linac.dat                 L-band linac cavity field map
│   │   ├── sol_bucking-focusing_pm550A.dat
│   │   ├── sol_bucking_p550A.dat
│   │   ├── sol_focusing_m550A.dat
│   │   ├── sol_matching_m440A.dat
│   │   ├── sol_linac_500A.dat
│   │   └── sol_linacLB_500A.dat     Large-bore linac solenoid
│   │
│   └── field_maps_3d/                3D complex EM field maps (Ace3p / acdtool output)
│       ├── G4_Efield-map.dat         RF gun (Gen 4) — electric field
│       ├── G4_Bfield-map.dat         RF gun (Gen 4) — magnetic field
│       ├── G4_EzonAxis.dat           RF gun on-axis E-field
│       ├── linac-1cplr-Efield-map.dat  Single-coupler linac — E-field
│       ├── linac-1cplr-Bfield-map.dat  Single-coupler linac — B-field
│       └── linac-1cplr-EzonAxis.dat     Single-coupler linac — on-axis E-field
│
├── notebooks/                        Interactive Jupyter studies
│   ├── awa_gunPhaseScan.ipynb        Gun phase scan study
│   ├── awa_region1usingfunc.ipynb    Region 1 simulation
│   ├── zone_1.ipynb                  Zone 1 simulation
│   ├── zone_2.ipynb                  Zone 2 simulation
│   ├── runInstanceExample.ipynb      Single runs and parameter scans
│   └── run_simulation.py             Standalone execution script with example params
│
├── optimization/
│   ├── xopt/                         Xopt optimization configs & launcher
│   │   ├── xopt_explore_awa-zone1.yaml        Latin Hypercube exploration
│   │   ├── xopt_optimize_awa-zone1_nsga2.yaml NSGA-II multi-objective opt.
│   │   ├── runXoptpyWrapper.py       Async Xopt runner (ProcessPoolExecutor)
│   │   └── launchXopt_mpi_lcrc.sh    MPI launch script for LCRC
│   │
│   └── libensemble/                  libEnsemble HPC ensemble scripts
│       ├── sim_awa.py                Simulation function
│       ├── sim_awa_relative.py       Simulation function (relative output dirs)
│       ├── run_libe_awa.py           Serial Latin Hypercube exploration
│       ├── run_libe_awa_ser_nsga2.py Serial NSGA-II optimization
│       ├── run_libe_awa_mpi_explr.py MPI exploration driver
│       ├── run_libe_awa_mpi_nsga2.py MPI NSGA-II driver
│       ├── plot_pareto_front.py      Pareto front visualization
│       └── submit_*.sh               PBS/Slurm job scripts (Improv / Bebop)
│
└── scripts/
```

---

## Key Features

### Simulation Wrapper

The `execute_awa_simulation()` function in `rftrack_utils.runner` acts as a black-box evaluator for optimization frameworks:

| Stage | Description |
|:------|:------------|
| **Input** | Python dictionary of machine parameters (solenoid currents, RF amplitudes/phases, laser spot size, charge, misalignments) |
| **Process** | Automated autophasing, space-charge tracking, screen diagnostics at YAG stations |
| **Output** | Flat dictionary of beam metrics (emittance, energy spread, beam sizes, transmission) |

### 3D EM Field-Map Initialization (`preproc.init_cav_3D_EMfield`)

Reads complex 3D E/B field files (e.g. from Ace3p / acdtool), applies rescaling, enforces standing-wave convention (`SW=True`), and returns an `RF_FieldMap` object. Used by `ZONE1_ELEMENTS_3d` for gun (`kind="cavity3d"`).

### Multi-Objective Optimization

Two optimization backends are supported:

| Backend | Mode | Use Case |
|:--------|:-----|:---------|
| **Xopt** | Local / async | Rapid prototyping, single-node runs (NSGA-II, Latin Hypercube) |
| **libEnsemble** | MPI / HPC | Large-scale ensemble campaigns on LCRC clusters (Improv, Bebop) |

### openPMD Data Export

`rftrack_utils.posproc` exports particle phase-space data in the **openPMD HDF5** standard, ensuring SI-unit consistency and compatibility with ParaView and ML training pipelines.

`rftrack_utils.preproc.load_bunch_from_openpmd()` provides the inverse: load saved openPMD bunches back into RF-Track (`Bunch6dT` or `Bunch6d`).

---

## Dependencies

| Package | Purpose |
|:--------|:--------|
| [RF-Track](https://gitlab.cern.ch/rf-track) | Core beam dynamics engine |
| NumPy, SciPy | Numerical computation |
| [openpmd-api](https://github.com/openPMD/openPMD-api) | Standardized phase-space I/O |
| [Xopt](https://github.com/ChristopherMayes/Xopt) | Optimization framework |
| [libEnsemble](https://github.com/Libensemble/libensemble) | HPC ensemble manager |
| Matplotlib | Visualization |
| h5py | HDF5 file access |
| pandas | Tabular data handling |

---

## Status

> **Exploratory Beta** — under active development.
> Results should be verified against established benchmarks.

### Bugs

- Openpmd saver doesn't work using UV package on HPC. Recommend to use conda
- Xopt crashes when used with rf-track on macbook, but works on HPC

## Timeline

- Create beamline.py with readable functions for zone 1 and zone 2
- Create PALS standardize beamline
- Create Beamline Vizualization Package
- Make Clean notebook showing how to use simple RF track
- Make clean notebook showing how to use xopt with RF track
- Make clean notebook showing how to use Dask with RF track on HPC
