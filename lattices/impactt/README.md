# awa-impactT-lattice

> ⚠️ **This repository contains legacy files associated to the AWA beamline prior to the Winter 2026 upgrade.**

Current files were produced by **Tianzhe Xu** in support of start-to-end simulation for the **FB-EEX experiment** — starting with a magnetized beam, producing a flat beam, and sending the beam through the EEX beamline.

---

## Repository Structure

| Path | Description |
|------|-------------|
| `input/` | All RF and magnet files (`rfdata` and `.T7`) needed to run the simulations |
| `magbeam-injector/ImpactT.in` | Input file from photocathode to YAG5 (located after EEX magnet, just upstream of EEX dipole 1) |
| `eex-beamline/ImpactT*.in` | Various input files for the EEX beamline (with CSR on/off, space charge, etc.) |
| `ImpactT*.in` | Various input files from YAG5 to EEX beamline (up to TDC for tuning purposes) |

---

## Overview

The FB-EEX experiment involves a three-stage beam physics process:

1. **Magnetized beam** — beam generated at the photocathode with angular momentum
2. **Flat beam production** — transformation of the magnetized round beam into a flat beam
3. **EEX beamline** — emittance exchange beamline transporting and manipulating the flat beam

---

## Status

This repository is not updted to the new (post winter 2026) AWA-beamline configuation (new RF gun with new matching solenoid).