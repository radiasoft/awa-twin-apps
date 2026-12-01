# Lattices: the inputs the codes run

Only what the programs read: the twin's RF-Track lattice, and the OPAL and Impact-T zone 1 lattices built at the
twin's element positions, with the field maps they use. The twin's positions are the source of truth (AWA's RF-Track
lattice); `reports/calibration/report.html` compares them with AWA's OPAL lattice and awa_tools' YAML.

| Here | What | Read by |
|---|---|---|
| `rftrack/twin/` | the twin: `zone_model.py`, `actions.py`, `sources/zone1_source.py` and `zone2_source.py` (the lattice), `sources/zone1_lib/` (its 1D field maps: the G4 gun, the linac, the solenoids) | `awa_twin_apps.twin` (`--twin-dir lattices/rftrack/twin`), `codes.rftrack`, `layout.py` |
| `opal/zone1_rftrack.in` | OPAL, the cathode to YAG4, at the twin's positions; its knobs as `REAL` lines at the top | `codes.opal` through `opal/run_zone1.py` |
| `opal/awa_fieldmaps_2D/` | AWA's 2D maps the codes use: `driveLinac2D.T7`, `GUNSOL_BF550A.T7`, `GUNSOL_M440A.T7`, `LINSOL_500A.T7`, `LINSOL_LB_500A.T7` | OPAL, Impact-T (as `1T*.T7`), `codes.hybrid` (the linac's field, the solenoids' Bz) |
| `opal/local_fieldmaps/G4gun.T7` | the twin's G4 gun as a 2D map (its on-axis field expanded off axis; AWA's OPAL lattice has the Gen 3 gun) | OPAL, Impact-T |
| `impactt/zone1/ImpactT_rftrack.in` | Impact-T, the same elements as the OPAL input (K4's linacs left out), every cavity autophased before a run | `codes.impactt` |
| `state_2026-11-19.yaml` | the machine state the codes are compared at (the 2026-11-19 21:51-22:22 solenoid readbacks, K4's linacs off) | `codes.state` |
| `zone1_positions.json` | zone 1's element positions by source (`rftrack`, `opal`, `yaml`) | `codes.state.positions()`, the generators |

## Generated inputs

- `opal/make_zone1.py [SOURCE...]` writes `opal/zone1_<source>.in`; `impactt/zone1/make_zone1.py [SOURCE...]` writes
  `impactt/zone1/ImpactT_<source>.in` and the Impact-T maps (`1T*.T7`, from `opal/`'s, not kept: `codes.impactt` makes
  them when they are missing). SOURCE is a position set of `zone1_positions.json`; the default, `rftrack`, is the one
  the codes run (`opal` and `yaml` build the same lattice at the other sources' positions, for comparison).
- `opal/run_zone1.py SOURCE DIR NAME=VALUE... [dist=FLATTOP] [--np N]` runs an OPAL input with knobs changed.

## Where they came from

| Here | Source | Commit |
|---|---|---|
| `rftrack/twin/` | lume-rftrack `examples/awa-zone-twin/twin/`, itself from https://git.cels.anl.gov/awa/awa-rftrack-lattices.git | e4df586 (2026-11-23) |
| `opal/awa_fieldmaps_2D/` | https://git.cels.anl.gov/awa/awa-opal-lattices.git (`awa_fieldmaps_2D/`) | 80e2ce5 (2026-06-13) |
| `opal/zone1_rftrack.in` | ours, from AWA's `awaDrive_CathodetoYag4.in` (the same repository) with the G4 gun and the twin's positions | |
| `impactt/zone1/` | ours, the same elements as the OPAL input; AWA's Impact-T lattice (https://git.cels.anl.gov/awa/awa-impactt-lattice.git) is the legacy, pre-2026 beamline | |

## Local changes

- `rftrack/twin/sources/zone1_source.py`: YAG1 at 3.0099 m, AWA's confirmed DYG1 position (2026-11-30; awa_tools' YAML
  and the data's files agree), where AWA's RF-Track lattice has 2.900; `zone1_positions.json`'s `rftrack` YAG1 and the
  OPAL and Impact-T inputs follow it. The trims fit 1.05 mm rms against 1.11 at 2.900 (1.04 with the gun at its fitted phase).
- `rftrack/twin/sources/zone1_source.py`: the laser spot's `sig_x` and `sig_y` 1.67 -> 1.875 mm (a uniform disk 3.75
  mm in radius), the beam sizes' fit of 2026-12-01 (1.857 by 1.875: the generator's radial disk is round, its `sig_y`
  setting both, so x is 1% over the fit's) with the gun 21.2 deg before its crest
  (`awa_twin_apps/hints.yaml` `gun_phase`). The cathode file every code starts from is the source's generator's, so
  OPAL and Impact-T follow it.
- `opal/awa_fieldmaps_2D/GUNSOL_BF550A.T7`, `GUNSOL_M440A.T7`: the first line `2DMagnetoStatic ZX` added (AWA's files
  start at the grid; OPAL 2022.1 stops without the type); the rest is AWA's, byte for byte.
- `rftrack/twin/sources/zone1_source.py`: the space charge's `dt_mm` 3 -> 1 and `grid` (8, 8, 16) -> (16, 16, 32): at
  2 nC the coarse grid made YAG4's beam 3.76 mm against 2.87 (the tracking to YAG4 takes 190 s instead of 70 on 12
  threads). lume-rftrack's own twin is unchanged.
- `rftrack/twin/zone_model.py`: `_add_variables()` no longer tracks each zone at its defaults when it is built
  (`awa_twin_apps.twin` sets every knob and tracks on each run): the quick twin builds in 3.4 s instead of 48.5, the
  same to the last digit after. `_Chain.coerce_evaluated_once()` takes the chain as evaluated, so a twin's first run
  tracks zone 1 once, not twice.
