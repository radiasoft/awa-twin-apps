# Lattices: the inputs the codes run

Only what the programs read: the twin's RF-Track lattice, and the OPAL and Impact-T zone 1 lattices built at the
twin's element positions, with the field maps they use. The twin's positions are the source of truth (AWA's RF-Track
lattice); `reports/calibration/report.html` compares them with AWA's OPAL lattice and awa_tools' YAML.

| Here | What | Read by |
|---|---|---|
| `rftrack/twin/` | the twin: `zone_model.py`, `actions.py`, `sources/zone1_source.py` and `zone2_source.py` (the lattice), `sources/zone1_lib/` (its 1D field maps: the G4 gun, the solenoids; the linac's is replaced by `opal/awa_fieldmaps_2D/driveLinac2D.T7`) | `awa_twin_apps.twin` (`--twin-dir lattices/rftrack/twin`), `codes.rftrack`, `layout.py` |
| `opal/zone1.in` | OPAL, the cathode to YAG4, at the twin's positions; its knobs as `REAL` lines at the top | `codes.opal` through `opal/run_zone1.py` |
| `opal/awa_fieldmaps_2D/` | AWA's 2D maps the codes use: `driveLinac2D.T7`, `GUNSOL_BF550A.T7`, `GUNSOL_M440A.T7`, `LINSOL_500A.T7`, `LINSOL_LB_500A.T7` | OPAL, Impact-T (as `1T*.T7`), `codes.hybrid` (the linac's field, the solenoids' Bz) |
| `opal/local_fieldmaps/G4gun.T7` | the twin's G4 gun as a 2D map (its on-axis field expanded off axis; AWA's OPAL lattice has the Gen 3 gun) | OPAL, Impact-T |
| `impactt/zone1/ImpactT.in` | Impact-T, the same elements as the OPAL input, every cavity autophased before a run (the state's linacs off without field) | `codes.impactt` |
| `state_2026-11-19.yaml` | the machine state the codes are compared at (the 2026-11-19 21:51-22:22 solenoid readbacks, K4's linacs off) | `codes.state` |
| `zone1_positions.json` | zone 1's element positions, the twin's | `codes.state.positions()`, the generators |

## Generated inputs

- `opal/make_zone1.py` writes `opal/zone1.in`; `impactt/zone1/make_zone1.py` writes `impactt/zone1/ImpactT.in` and
  the Impact-T maps (`1T*.T7`, from `opal/`'s, not kept: `codes.impactt` makes them when they are missing), both at
  `zone1_positions.json`'s positions. A linac's field is centered on its position (`driveLinac2D.T7`'s at 0.600 m into
  it), as the twin's.
- `opal/run_zone1.py DIR NAME=VALUE... [dist=FLATTOP] [--np N]` runs the OPAL input with knobs changed.

## Where they came from

| Here | Source | Commit |
|---|---|---|
| `rftrack/twin/` | lume-rftrack `examples/awa-zone-twin/twin/`, itself from https://git.cels.anl.gov/awa/awa-rftrack-lattices.git; positions from awa-rftrack-lattices 6b0b80b (below) | e4df586 (2026-11-23) |
| `opal/awa_fieldmaps_2D/` | https://git.cels.anl.gov/awa/awa-opal-lattices.git (`awa_fieldmaps_2D/`) | 80e2ce5 (2026-06-13) |
| `opal/zone1.in` | ours, from AWA's `awaDrive_CathodetoYag4.in` (the same repository) with the G4 gun and the twin's positions | |
| `impactt/zone1/` | ours, the same elements as the OPAL input; AWA's Impact-T lattice (https://git.cels.anl.gov/awa/awa-impactt-lattice.git) is the legacy, pre-2026 beamline | |

## Local changes

- `rftrack/twin/sources/zone1_source.py`, `zone2_source.py`: the positions of awa-rftrack-lattices 6b0b80b (2026-12-16,
  "update with corrected positions", AWA's beamline sheet `Cathode_to_EndofZone2`): each moved element's `elemedge`
  shifted by its center's change (L1 +0.7 cm, SolL1 +2.3, L2 -5.6, SolL2 -3.2, L3 -5.6, SolL4 +24.2, L4 -6.8, L5 and
  L6 -7.2; YAG2 and YAG4 +0.85 mm), and zone 2's drifts AWA's (YAG4 to DT8 0.555448 -> 0.598424: zone 2 4.3 cm later).
  YAG1 at 2.9901388 m, AWA's: the screen 19.76 mm before its actuator at 3.0099, which the twin had from 2026-11-30 to
  2026-12-16 (2.900 before). `zone1_positions.json` and the OPAL and Impact-T inputs follow. Zone 1's tracking
  ends at YAG4's new position (11.372 -> 11.37285, 2026-12-17): short of it, a run on to zone 2 recorded only the 78%
  of the particles that overshot the last step at YAG4 (a biased set: 3% wider). AWA confirmed
  in the bunker (2026-12-17) that SolL4 is after YAG2, as here (its field at YAG2 under 0.1% of its peak), and that the
  24 cm is not the element's center against its field map's: the twin takes each position as the field map's center,
  as AWA's lattice does.
- `rftrack/twin/sources/zone1_source.py`: the laser spot's `sig_x` and `sig_y` 1.67 -> 1.875 mm (a uniform disk 3.75
  mm in radius), the beam sizes' fit of 2026-12-01 (1.857 by 1.875: the generator's radial disk is round, its `sig_y`
  setting both, so x is 1% over the fit's) with the gun then 21.2 deg before its crest. The gun runs AWA's 50 deg
  past its zero crossing since 2026-12-08 (`awa_twin_apps/hints.yaml` `gun_phase`), and the size fit on it
  (2026-12-18, the charge free) keeps the spot: x 1.00, y 1.04. The cathode file every code starts from is the source's generator's, so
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
- `rftrack/twin/zone_model.py`: the linacs are AWA's 2D map (`opal/awa_fieldmaps_2D/driveLinac2D.T7`, its E and
  Bt = -i mu0 H, at the 1D map's peak and field centre), not `sources/zone1_lib/CAVITY-fieldMapFile.linac.dat`
  (2026-12-19). RF-Track makes a 1D RF map's off-axis fields as a travelling wave's: the accelerating field falls
  as 1 - K^2 r^2 / 4, three times the standing wave's (4.2% against 1.35% at 15 mm), and the beam steered 10-20 mm
  off axis by DT1 in the December centering lost 1% of its energy in each linac and came out 22% wider in x at
  YAG4 (1.15 against 0.94 mm; y 5%) than with the 2D map; on axis they agree to 0.3%, at the same speed. OPAL (the same 2D map) agrees with the 2D twin.
