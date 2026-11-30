# Lattices: local copies of the AWA RF-Track, OPAL and Impact-T lattices

Copied 2026-11-25 so they can be changed here: none of AWA's lattices is known to be right (their element positions
disagree by up to 25 cm), and the twin is to be checked against the others with the same
elements. Each copy is AWA's (or the twin's) as it was, except where **Local changes** says; new files are ours.

## Where each came from

| Here | Source | Commit | Copied | Left out |
|---|---|---|---|---|
| `rftrack/twin/` | lume-rftrack `examples/awa-zone-twin/twin/` (the twin) | e4df586 (2026-11-23) | all (`zone_model.py`, `actions.py`, `serve.py`, `sources/` with `zone1_lib/` maps) | `__pycache__` |
| `rftrack/awa-rftrack-lattices/` | https://git.cels.anl.gov/awa/awa-rftrack-lattices.git | f722436 (2026-10-06) | `awa_beamlines/` (zone 1, zone 2, cathode to YAG1), `data/field_maps_1d/`, README | `data/field_maps_3d/` (2.6 GB), notebooks, optimization, `rftrack_utils` |
| `opal/` | https://git.cels.anl.gov/awa/awa-opal-lattices.git | 80e2ce5 (2026-06-13) | `awaDrive_*.in`, `awa_fieldmaps_2D/`, `awa_fringes/`, `awa_mask/`, README | `awa_fieldmaps_3D/` (648 MB), `util_preprocessing/` (100 MB), `util_postprocessing/`, `cluster_specifics/` |
| `impactt/` | https://git.cels.anl.gov/awa/awa-impactt-lattice.git | eb18b18 (2026-04-18) | `magbeam-injector/`, `input_files/`, README | `input_files/1T26.T7` (the TDC, 57 MB), `eex-beamline/`, the YAG5-to-EEX inputs; it is the legacy, pre-2026 beamline (its README) |

The twin runs from its copy with `--twin-dir lattices/rftrack/twin` (`twin.twin_dir()`); its maps are found next to
its `zone_model.py`, so the copy uses its own.

## Local changes

- `opal/awa_fieldmaps_2D/GUNSOL_B550A.T7`, `GUNSOL_BF550A.T7`, `GUNSOL_F550A.T7`, `GUNSOL_M440A.T7`: the first line
  `2DMagnetoStatic ZX` added (AWA's files start at the grid; OPAL 2022.1 stops without the type;
  the rest is byte for byte AWA's).

- `rftrack/twin/sources/zone1_source.py`: `SETTINGS.space_charge` `dt_mm` 3 -> 1 and `grid` (8, 8, 16) ->
  (16, 16, 32) (2026-11-25, **Why the twin and OPAL differ** 3: at 2 nC YAG4 3.76 mm against 2.87; the tracking to
  YAG4 takes 190 s instead of 70 on 12 threads). lume-rftrack's own twin is unchanged.
- `rftrack/twin/zone_model.py`: `_add_variables()` no longer tracks each zone at its defaults when it is built
  (lume-rftrack's `model.reset()` there, so the diagnostics have values from the start; call it for them):
  `awa_twin_apps.twin` sets every knob and tracks on each run, and that track was most of a build. The quick twin
  builds in 3.4 s instead of 48.5, and a run after it is the same to the last digit (YAG1, YAG4, YAG5: centroid,
  rms, count; 2026-11-25).
- `rftrack/twin/zone_model.py`: `_Chain.coerce_evaluated_once()` takes the chain as evaluated. lume-base's
  `StagedModel` runs it start to end at its defaults before its first `set()`, so a twin's first run tracked zone 1
  twice (a fresh worker's first step, a minute for the full twin): once now, the same result.

## Ours

- `zone1_positions.json`: zone 1's positions by source, `rftrack` (AWA's RF-Track lattice, which the twin has),
  `opal` (AWA's OPAL lattice), `yaml` (awa_tools' Zone1.yaml), each element's center (SolM: its field's peak).
- `opal/local_fieldmaps/G4gun.T7`, `opal/g4_map.py`: the twin's G4 gun as an OPAL / Impact-T 2D map (AWA's OPAL
  lattice has the Gen 3 gun, `driveGun.T7`; the data's is G4), from the twin's on-axis field expanded off axis.
- `opal/make_zone1.py` -> `opal/zone1_rftrack.in`, `zone1_opal.in`, `zone1_yaml.in`: zone 1 (the cathode to YAG4)
  at each position set, the rest the same (AWA's maps, the G4 gun, the 2026-11-19 21:51-22:22 state), its knobs `REAL`
  lines at the top; an off linac is at 1e-6 of its field (OPAL's autophase stops at a cavity of none).
  `opal/run_zone1.py SOURCE DIR NAME=VALUE... [dist=FLATTOP] [--np N]` runs one with knobs changed. Change the
  generator (or the positions) and run it again, or edit a `.in` for a one-off.
- `impactt/zone1/make_zone1.py` -> `impactt/zone1/ImpactT_rftrack.in`, `ImpactT_opal.in`, `ImpactT_yaml.in`: Impact-T
  zone 1 (the cathode to YAG4) at each position set, the same elements as OPAL's `zone1_<source>.in` (K4's linacs
  left out), the gun and field scales as `impactt/yag1/ImpactT_g4.in`; every cavity at phase 0, to be autophased in
  order before a run. It also writes the maps (`1T*.T7`, from `opal/`; not kept).
- `impactt/yag1/`: Impact-T from the cathode to YAG1 matched to the twin (`ImpactT.in` the G3 gun, `ImpactT_g4.in` the
  G4), `run_impact.py` (autophased, charges in pC), `make_maps.py` (its maps, `1T*.T7`, from `opal/`: run it first).

## Zone 1 positions [m]

| Element | rftrack | opal | yaml |
|---|---|---|---|
| SolM (peak) | 0.3017 | 0.310 | 0.246 |
| L1 | 1.180 | 1.18745 | 1.1875 |
| SolL1 | 2.044 | 2.0701 | 2.0671 |
| YAG1 | 2.900 | 3.010 | 3.0099 |
| L2 | 3.910 | 3.85445 | 3.8545 |
| SolL2 | 4.620 | 4.59105 | 4.588 |
| L3 | 5.460 | 5.40703 | 5.4039 |
| YAG2 | 6.292 | 6.292 | 6.2928 |
| SolL4 | 6.381 | 6.62305 | 6.6231 |
| L4 | 7.590 | 7.5184 | (opal's) |
| L5 | 8.930 | 8.85508 | (opal's) |
| YAG3 | 9.525 | 9.525 | 9.525 |
| L6 | 10.340 | 10.26478 | (opal's) |
| YAG4 | 11.372 | 11.372 | 11.3729 |

OPAL and the YAML agree on the linacs; the RF-Track lattice has L2-L6 5-7.5 cm later. The linac solenoids are off
(1-3.6 A) on 2026-11-19, so SolL4's 24 cm matters little. The YAML's SolM, 6.4 cm before OPAL's peak, is the least
certain: its meaning is not stated.

## First runs (2026-11-25)

OPAL, 8x8x16, 20k particles, 14 ranks (about 17 s), the 2026-11-19 state; rms [mm] (sqrt(sigma_x sigma_y)), energy
the same in all (17.7, 35.6, 44.6, 44.6 MeV):

| Lattice, laser | charge | YAG1 | YAG2 | YAG3 | YAG4 |
|---|---|---|---|---|---|
| OPAL rftrack, Gaussian 2 mm | 2 nC | 3.65 | 3.16 | 2.83 | 2.80 |
| OPAL opal, Gaussian 2 mm | 2 nC | 3.66 | 3.07 | 2.71 | 2.67 |
| OPAL yaml, Gaussian 2 mm | 2 nC | 3.71 | 3.34 | 3.13 | 3.17 |
| OPAL rftrack, Gaussian 2 mm | 1 pC | 1.48 | 0.34 | 0.49 | 0.90 |
| OPAL opal, Gaussian 2 mm | 1 pC | 1.44 | 0.30 | 0.55 | 0.98 |
| OPAL yaml, Gaussian 2 mm | 1 pC | 1.29 | 0.30 | 0.51 | 0.88 |
| OPAL rftrack, the twin's laser (uniform, 3.34 mm) | 2 nC | 4.32 | 3.99 | 3.71 | 3.73 |
| the twin (RF-Track), its laser | 2 nC | 3.80 | 3.38 | 2.96 | 2.87 |
| OPAL rftrack, the twin's laser | 1 pC | 1.28 | 0.31 | 0.41 | 0.76 |
| the twin, its laser | 1 pC | 1.17 | 0.16 | 0.62 | 1.00 |

- The positions move the sizes by up to 18% (the YAML's at 2 nC, most of it SolM's 6.4 cm); none gives the data's
  YAG2 above YAG1.
- At the same positions and laser the twin and OPAL still differ: 12-30% at 2 nC, and at 1 pC around YAG2's waist
  (0.16 against 0.31 mm) and after it. Why: below.

## Why the twin and OPAL differ (2026-11-25)

The envelope along z (the twin's transport table against OPAL's `.stat`), the RF-Track
positions, the twin's laser in both (uniform, 3.34 mm, 6 ps), element by element (linacs off, then the solenoids):

1. **The gun's phase: 0.8 deg.** Each code autophases the gun to its own crest; OPAL's beam leaves the gun 2% more
   divergent, which the drift to YAG1 and the waist after YAG2 magnify (at 1 pC: 5% at YAG1, 30% at YAG2, 12% at
   YAG4). With OPAL's gun at -0.8 deg (`gun_lag_deg=-0.8`) the two agree within 1-5% from the cathode to YAG4 at
   1 pC. 1 deg is about 2% of the size at 1 m. Not the field maps: OPAL's own expansion of the same on-axis field
   (`1DDynamic`) is 1% further from the twin than g4_map.py's. Not the twin's reference particle (at rest at t = 0,
   the laser's center). The data's gun phase is not known either: a fitted parameter, in both codes.
2. **The emission model.** The twin's cathode (`FD_300`, Fermi-Dirac) gives a thermal emittance of
   sigma sqrt(dE / 3mc^2) (1.50 mm mrad, dE 1.23 eV); OPAL's `EMISSIONMODEL = ASTRA` (every electron at `EKIN` into
   the forward half sphere) sigma sqrt(2 EKIN / 3mc^2): the same at `e_kin` = dE / 2 = 0.615 eV, not 1.23 (AWA's file
   has 0.55). The emittance after the gun is then 2.18 against 2.19 mm mrad; it moves the sizes little.
   `make_zone1.py`'s default is now 0.615 (the First runs above were at 1.23).
3. **The twin's space-charge step.** `space_charge.dt_mm` 3 (lume-rftrack `zone1_source.py`) applies space charge
   every 3 mm: at 2 nC the twin's YAG4 grows 20% from 3 to 1 mm (16x16x32: 3.13 -> 3.76 mm), and no more at 0.5 mm.
   OPAL's step (3 mm after the gun, 0.3 mm in it) is converged (1 mm: the same within 0.3%). The smoothing (0.5)
   does nothing. The twin's 8x8x16 grid is a further 6-7% small (16x16x32 costs no more on 12 threads). The twin's
   copy now has both (Local changes).
4. **What is left at 2 nC: 6-8%.** At 16x16x32 with the twin's step at 1 mm, OPAL is 7.5% larger at YAG1 and the
   same ratio after it: in the gun, with space charge (the codes agree at 1 pC). Not the bunch length (0.458 and
   0.459 mm rms in both), not OPAL's particles (10k: 2% smaller). OPAL's Green function matters a lot
   (`GREENSF = STANDARD`: 24% smaller at YAG4; INTEGRATED is right for a bunch 10 times longer than wide in its frame,
   as at 40 MeV); RF-Track's is not looked into.

| 2 nC, rms [mm] | YAG1 | YAG2 | YAG3 | YAG4 |
|---|---|---|---|---|
| twin 8x8x16, dt 3 mm (as it is) | 3.80 | 3.38 | 2.96 | 2.87 |
| twin 16x16x32, dt 3 mm | 4.06 | 3.65 | 3.21 | 3.13 |
| twin 16x16x32, dt 1 mm (the twin's copy now) | 4.15 | 3.91 | 3.69 | 3.76 |
| OPAL 16x16x32 (gun -0.8 deg, e_kin 0.615) | 4.48 | 4.20 | 3.94 | 3.99 |
| OPAL 16x16x32, GREENSF STANDARD | 4.31 | 3.69 | 3.17 | 3.04 |

### The exact space charge: RF-Track's point-to-point (2026-11-25)

RF-Track's `SpaceCharge_P2P` (every pair, no grid) in the twin's copy, from the cathode to YAG1 at 2 nC (the
space-charge step 1 mm):

| YAG1, 2 nC | rms [mm] | emittance [mm mrad] |
|---|---|---|
| P2P, 2000 / 5000 / 10000 particles | 4.86 / 4.85 / 4.85 | 9.7 (2000) |
| PIC 16x16x32 / 16x16x128 / 32x32x32 / 32x32x128 (20000) | 4.14 / 4.21 / 4.20 / 4.25 | 5.6 (16x16x32) |
| OPAL 16x16x32 / 32^3 (FFT, INTEGRATED) | 4.48 / 4.51 | |

- **P2P is converged** (the same from 2000 to 10000 particles: not the macroparticles' graininess) and 14-17% over
  the twin's grid, 8% over OPAL's. Both grid solvers converge slowly toward each other and stay well under it.
- **It parts from the grid at the cathode:** P2P / PIC is 1.005 at 0.5 mm, 1.06 at 20 mm (1.6 MeV, in the gun), 1.10
  at 0.1 m, 1.14 at 0.5 m, 1.17 at YAG1; the emittance at 0.5 mm is already 5.4 against 2.2 mm mrad.
- **P2P is right in a drift** (beams made at an energy, 2 nC, sigma 1.5 mm, 0.46 mm long,
  cold): at 1 MeV over 0.3 m, P2P 6.29 / 6.22 mm against PIC 6.03 (16x16x32) / 6.22 (32x32x64); at 8.7 MeV over
  0.5 m 1.65 / 1.64 against 1.63 / 1.63; with the energies spread 0.05-2 MeV (as a bunch being emitted) 4.02 / 3.98
  against 3.90 / 4.08. So its fields are right, relativistic ones too, and a single rest frame for a spread of
  energies is not, by itself, the grid's fault.
- **What is left: the emission.** Electrons appearing at rest at the cathode beside a bunch already moving off it is
  where the grid solvers part from P2P (both of them: the twin's and OPAL's, OPAL by less). OPAL's `NBIN` (energy
  bins) changed nothing at 5, 10 or 20 (YAG1 4.477 mm in all): not active as set.

### Image charge and the particles not yet emitted (2026-11-25)

| Code | Cathode image charge | Particles not yet emitted |
|---|---|---|
| RF-Track PIC (the twin) | **on**: lume-rftrack's `apply_space_charge()` calls `set_mirror(mirror_m)`, and the twin's `mirror_m` 0 puts the mirror at S = 0, the cathode (the RF-Track manual, 8.6: "set cathode position and activate mirror charges"; the engine's default is none, all NaN) | in the bunch from the start, with their creation time `t0` (see below) |
| RF-Track P2P | none (`SpaceCharge_P2P` has no mirror, only `Dmin`, 1e-9) | as PIC |
| OPAL (ours, AWA's) | none set | not in the bunch: it grows during the emission (28 particles, 2.8 pC, at the first step; 20000, 2 nC, at 15 ps) |
| Impact-T | `imchgF` (its manual: the cathode at z = 0, a shifted Green function, beyond `Zimage` none): 0 in `impactt/yag1/`, 1 in AWA's `magbeam-injector/` | made behind the cathode and moved out over `Nemission` steps, with space charge (its manual, 8.2; how the ones still behind it count is not said) |

- **The twin's image charge is small:** at 2 nC, 16x16x32, YAG1 4.15 mm with it, 4.08 without (RF-Track's default
  engine, `set_mirror` never called: `set_mirror(nan)` only sets z and stops the space charge altogether, 1.22 mm).
  So the PIC against P2P comparison above (P2P has none) is 4.08 against 4.85: the image does not explain it.
- **RF-Track: `compute_force()` counts a particle not yet emitted** (`t0` after the bunch's time) as if it were: in
  both engines its charge doubles the force on the emitted ones as an emitted one does.
- **RF-Track's tracking: waiting particles weaken the space charge of the emitted ones,** however little they carry:
  a field-free Volume, bunch A (1 nC, 1 mm, 1 MeV/c, emitted over 1 mm/c) at a screen 40 mm on, with particles of no
  charge emitted d mm/c after it: sigma_x 1.386 mm with none; d = 2: 1.384; 10: 1.375; 20: 1.366; 40: 1.363;
  60: 1.350; 100: 1.322; 1000: 0.998 (no space charge at all: A as it started), the same with 1 or 4000 of them,
  the same in PIC and P2P to 4 digits: the tracker's, not an engine's. The twin's cathode emits over 1.9 mm/c
  (6.4 ps), where this is about 0.2%: not the twin's 7% against OPAL. It is for two bunches, or a long emission.
- **The engines' mean fields agree:** on a compact bunch (sigma 1 mm, 1 mm long, 1 MeV/c, 2000 and 8000 particles)
  the linear part of the force (dFx/dx) is 0.4779 (P2P) against 0.4460, 0.4695, 0.4753 for PIC 16^3, 32^3, 64^3:
  the 16^3 grid is 7-8% weak on it. P2P's force also carries the macroparticles' graininess (its residual 0.36-0.38
  against PIC's 0.21-0.26), which it keeps from 2000 to 8000 particles; its tracked size did not change from 2000 to
  10000 either.
- **Not found:** why P2P stays 19% over PIC to YAG1 when their fields agree and PIC is converged in its grid there
  (4.25 mm at 32x32x128): next, the two along z in the first millimetres, where they part, with the grid sized to
  the emitted particles only.
- **For the data:** P2P makes the simulated beam grow faster with charge (at YAG1, from 1.17 mm at 1 pC: about
  1.8 mm per nC to 2 nC, against the twin's grid's 1.5), the other way from the data's 0.1. P2P's cost (2000 particles: 39 s to YAG1, 10000: 20 min) suits
  checks, not fits.
