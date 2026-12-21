# The fits

Two fits calibrate the twin from the data: the trims' calibration from the beam's centroids, and the size fit from its
sizes. Their results and how each was made are in [fits/README.md](../fits/README.md). Both read preprocessed data
(`awa-preprocess`, the main [README](../../README.md#the-data-and-what-is-known-about-it)), the 2026-11-19 files
repaired.

## Calibrating the trims

```bash
awa-calibrate-trims DATA... OUT.json [--method lsq|adam|nm] [--tied [--per-day TYPE...]] [--steps N] [--particles N]
    [--gun PITCH YAW | --fit-gun] [--hold-steering TRIM...] [--misalign ELEMENT... [--misalign-prior MM]]
```

It fits a centroid model of the beamline (`trims.py`: from 0.55 m, the linacs' field map, the linac solenoids, zone 2's
quads; its responses agree with RF-Track's within 4%) to the trusted steps' centroids:

- each trim's kick per ampere (`--tied`: one per trim type, the hints' signs);
- a steady steering kick at each trim (within 0.3 T mm);
- each screen's offset (within 1 mm: the beam's orbit goes in the steering, so the twin's beam is where the camera
  sees it);
- the beam's launch from the source (`source.py`): the laser's offset on the cathode for each run and, with
  `--fit-gun`, one tilt of the gun for all of them (else it is held at `--gun`, default 0: no fit has found one),
  through the twin's response at the run's gun solenoids (a few minutes to make);

each with a prior. The methods: least squares with an autograd Jacobian (`lsq`), lume-applications' `calibrate_model`
(`adam`), or Nelder-Mead (`nm`). A tied fit takes a few minutes. Run the twin viewer or the virtual accelerator with it
by `--fit OUT.json`. The module docstring of `calibrate.py` has the rest.

## The size fit

```bash
awa-calibrate-sizes DATA OUT.json [--code twin|hybrid] [--free PARAMETER...] [--start FIT.json] [--fit FILE]
    [--measure fit|core] [--tilt] [--scans PREFIX...] [--particles N] [--jobs N] [--evals N]
```

It fits the twin's cathode bunch (the laser spot's size in x and y, its radial profile, its charge, the pulse), the gun
(its solenoids, field and phase) and the linacs' focusing (their solenoids, their energy gain) (`--free`) to the beam's
sizes on the screens, the beam on the calibration's orbit (`--fit`, default the data's
newest). `--code hybrid` runs RF-Track to 0.55 m and Cheetah after it (`codes/hybrid.py`): about 10 s to a screen, where
RF-Track alone takes 20-70 s.
The size fit set the twin's gun solenoid scale and laser spot (`hints.yaml`, `lattices/README.md`; the gun's phase is
AWA's rule, 50 deg past its zero crossing, `gun_phase`); it is to be rerun when AWA calibrates the gun's solenoids and
the linacs. The module docstring of `sizes.py` has the rest.
