# AWA OPAL Lattice Model

OPAL beam dynamics model of the Argonne Wakefield Accelerator (AWA) beamlines.

## Input Files

| File | Description |
|------|-------------|
| `awaDrive_CathodetoYag4.in` | Cathode to YAG4 (downstream of linac section) |
| `awaDrive_Yag4toEEXend.in` | YAG4 to end of EEX beamline |
| `awaDrive_EEX.in` | EEX beamline only (includes a mask example) |

## Directory Structure

### [`awa_fieldmaps_2D/`](awa_fieldmaps_2D/)
2D field maps for the RF linac (SUPERFISH) and solenoids (POISSON).
Source input files: https://git.cels.anl.gov/awa/awa-em-field

| File | Description |
|------|-------------|
| `driveGun.T7` | RF gun (SUPERFISH) |
| `driveLinac2D.T7` | 7-cell linac (SUPERFISH) |
| `GUNSOL_B550A.T7` | Bucking solenoid (POISSON) |
| `GUNSOL_F550A.T7` | Focusing solenoid (POISSON) |
| `GUNSOL_M440A.T7` | Matching solenoid installed Jan. 2026 (POISSON) |
| `GUNSOL_M440A_until2025.T7` | **Legacy** matching solenoid installed until Dec. 2025 (POISSON) |
| `GUNSOL_BF550A.T7` | Bucking + focusing solenoids, opposite current (POISSON) |
| `LINSOL_500A.T7` | Standard linac solenoid (POISSON) |
| `LINSOL_LB_500A.T7` | Large-bore linac solenoid, downstream of L1 (POISSON) |

### [`awa_fieldmaps_3D/`](awa_fieldmaps_3D/)
3D field maps for the RF cavities (OMEGA3P).
Source input files: https://git.cels.anl.gov/awa/awa-em-field

| File | Description |
|------|-------------|
| `gun3d.T7` | 3D RF gun field ("G3") |
| `drivelinaccplr_posY.ascii` | Linac cavity with RF input coupler at y > 0 |
| `TDC.txt` | Transverse deflecting cavity (origin unknown) |

### [`awa_fringes/`](awa_fringes/)
Fringe-field descriptions.

| File | Description |
|------|-------------|
| `EEXDIP30cm.opal` | Enge function for the nominal EEX silver dipole magnet (Radiabeam) |

### [`awa_mask/`](awa_mask/)
Mask and aperture descriptions.

| File | Description |
|------|-------------|
| `mask_OPAL_gauss_drivebeam_D_W_MLC10_normal.pbm-1.pbm` | Example mask |

### [`util_postprocessing/`](util_postprocessing/)
Scripts for viewing OPAL-T outputs using pyOPAL.

| File | Description |
|------|-------------|
| `viewStat.py` | View OPAL statistics outputs |
| `viewStatall.py` | View all OPAL statistics |
| `viewStatBeamMatrix.py` | View beam-matrix statistics |
| `view.py` | View OPAL particle outputs |

### [`util_preprocessing/`](util_preprocessing/)
Scripts to prepare and format input files for OPAL.

| File | Description |
|------|-------------|
| `convert_ace3p_opal.py` | Convert ACE3P/OMEGA3P field maps to OPAL-T format |
| [`maskGenerator/`](util_preprocessing/maskGenerator/) | Scripts to generate masks for OPAL-T collimator namelists |

### [`cluster_specifics/`](cluster_specifics/)
Compilation instructions and job-submission scripts for HPC clusters.

| File | Description |
|------|-------------|
| `bebop.md` | Instructions for Bebop |
| `gaea.md` | Instructions for Gaea |
| `runOpal_gaea.pbs` | Sample PBS submission script for Gaea |

## Contributors

- Philippe Piot
- Andreas Adelmann (PSI)
- SeongYeol Kim (POSTECH, Korea)
- Nicole Neveu (SLAC)
- Ryan Roussel (SLAC)
- Jimin Seok (POSTECH, Korea)
- Tianzhe Xu (SLAC)
