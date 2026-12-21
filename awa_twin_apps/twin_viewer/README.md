# The twin viewer

`awa-twin-viewer` runs the twin at each recorded step's settings and shows its beam beside the measurement.

```bash
awa-twin-viewer DATA [--port N] [--fit FILE] [--particles N] [--slow-particles N] [--threads N] [--no-quick]
    [--aperture-mm MM] [--twin-dir DIR] [--field-maps-3d DIR]
```

`DATA` is one day's data directory, preprocessed (`awa-preprocess`, the main
[README](../../README.md#the-data-and-what-is-known-about-it)): one day at a time, each with its day's calibration.
It serves http://127.0.0.1:8070 by default, and starts in a minute or two (it builds a quick twin first).

## What it runs

The twin at each step's settings:

- the trims at the calibration's kicks per ampere (`--fit`, default the newest calibration fitted on the data's
  delivery, `fit.for_data()`, which it prints: 28 for 2026-12-03, 27 for 2026-11-19;
  [fits/README.md](../fits/README.md));
- each run's laser offset on the cathode and the gun's tilt (the twin's `laser_x_mm`, `laser_y_mm`, `gun_pitch_mrad`,
  `gun_yaw_mrad`);
- the elements the calibration offsets (zone 2's quads DQ1-DQ7 since 24) moved by its offsets, and the screens' fitted
  offsets added;
- the hints' knobs where the logged ones are wrong (the K2 scan's L1 and L2 phases and zone 2's quads, the EEX dipole).

With another day's calibration the twin's beam starts on the axis (that calibration has no launch for this day's runs)
and misses by millimetres.

The quick twin (500 macroparticles, coarse space charge) answers first; uncheck "quick", or pick the standard
(`--particles`, 2000) or slow (`--slow-particles`, 6000) twin, for more macroparticles on the step on view. The K2
scan's dataset goes through the EEX bend to EYG1, drawn in the beamline when it is selected.

The apps report ([reports/apps/report.html](../../reports/apps/report.html)) shows it with screenshots.

## The gun's 3D field map

The twin's gun is the 1D field map (on-axis Ez) unless `--field-maps-3d DIR` is given to the twin viewer or the virtual
accelerator (`Twin(field_maps_3d=DIR)`): then it is AWA's 3D map of the G4 gun (Ace3p's complex E and B, its coupler's
and ports' asymmetries included), scaled to the same peak on-axis field and phase; the solenoids stay 1D, as in AWA's
own 3D lattice. The linacs are always AWA's 2D map ([lattices/README.md](../../lattices/README.md)). Make `DIR` once
from AWA's RF-Track lattices (their zip or `data/field_maps_3d/`; 550 MB of text to 49 MB, kept out of git):

```bash
python utils/field_maps_3d.py awa-rftrack-lattices-main.zip DIR
```

**Provisional:** AWA has not yet checked its EM model of the cavities (2026-12-08): the 3D maps may change, and no fit
uses the 3D gun. Convert the new maps the same way when AWA releases them. It tracks as fast as the 1D gun and takes
0.16 GB more. At the nominal settings (2000 macroparticles) it moves the beam 25 um in x and 13 um in y from the axis
and makes it 2-4% larger at YAG1-YAG3.
