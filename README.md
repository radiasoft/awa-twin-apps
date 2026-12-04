# awa-twin-apps

A digital twin of the AWA beamline, and the programs around it: tools that check and repair AWA's data, viewers of the
data and of the twin against it, the same lattice in several codes, the twin's calibration from the data, and a
virtual accelerator that AWA's own control code runs against. Each program is a subpackage of `awa_twin_apps` with a
console script; they share one install.

| Program | Command | What it does |
|---|---|---|
| Data checks | `python utils/check_data.py DATA`, `python utils/fix_data.py DATA` | report what is wrong with AWA's data files (stale frames, beam in the background, repeated frames, saturation, interlacing, hot and dead pixels); repair the stale steps' settings in place |
| Image viewer | `awa-image-viewer DATA` | the camera frames step by step, how the beam is found, its flags and trust |
| Data viewer | `awa-data-viewer DATA` | the frames and every logged value, step by step, with a beamline drawing and charts |
| Lattice codes | `awa-lattice-report OUT` | the same lattice in RF-Track (the twin), OPAL, Impact-T and OPAL-to-Cheetah hybrids, from one state and one cathode bunch, compared in an HTML report |
| Preprocessing | `awa-preprocess DATA` | measures every dataset once and keeps it beside the data, for the viewers and the fits |
| Calibration | `awa-calibrate-trims DATA OUT.json` | the trims' kicks per ampere, the beamline's steady steering, the screens' offsets, each run's laser offset and the gun's tilt, fitted to the beam's centroids |
| Size fit | `awa-calibrate-sizes DATA OUT.json` | the gun, laser spot and linacs fitted to the beam's sizes (its gun phase, gun solenoid scale and spot are the twin's) |
| Twin viewer | `awa-twin-viewer DATA` | the twin at each recorded step's settings, beside the measurement |
| Virtual accelerator | `awa-virtual-accelerator DATA` | a Channel Access IOC with AWA's PV names whose beam is the twin's, for AWA's tools to run against |

Reports, each as a page and a PDF to share:

- what was built for each point of the plan, with pictures: [reports/plan/report.html](reports/plan/report.html)
  ([PDF](reports/plan/report.pdf));
- the three browser apps (image, data and twin viewers), what each shows and how to use it, with screenshots:
  [reports/apps/report.html](reports/apps/report.html) ([PDF](reports/apps/report.pdf));
- how the twin uses each recorded value (as logged, fitted, flipped, or not used) and where it puts the elements:
  [reports/calibration/report.html](reports/calibration/report.html) ([PDF](reports/calibration/report.pdf));
- the lattice codes compared: [reports/lattice/report.html](reports/lattice/report.html)
  ([PDF](reports/lattice/report.pdf));
- AWA's beam centering (awa_tools) run against the twin through the virtual accelerator:
  [reports/va/centering.html](reports/va/centering.html) ([PDF](reports/va/centering.pdf)).

## For the team: running the apps and fits

Install once (next section), then, with `DATA` the directory of AWA's run files:

1. **Repair the data** (once per new data set; it edits the files in place, so copy them first):
   `python utils/check_data.py DATA` reports problems, `python utils/fix_data.py DATA` fixes the stale steps.
2. **Preprocess** (optional; the viewers otherwise do it on first use): `awa-preprocess DATA --jobs 12`, about 3 minutes.
3. **Look at the data**: `awa-image-viewer DATA` (http://127.0.0.1:8061) and `awa-data-viewer DATA`
   (http://127.0.0.1:8060). Pick a dataset and step; Play steps through a run.
4. **Compare the twin with the data**: `awa-twin-viewer DATA` (http://127.0.0.1:8070). It starts in a minute or two;
   pick the standard or slow twin (Twin) for more macroparticles on the step on view.
5. **Calibrate the trims**: `awa-calibrate-trims DATA my_calibration.json --tied` (about 4 minutes: the source's
   responses are the twin's). The twin viewer and the virtual accelerator use
   `awa_twin_apps/fits/trim_calibration_17_source.json` unless given `--fit my_calibration.json`.
6. **Compare the lattice codes**: `awa-lattice-report OUT` (needs OPAL and Impact-T; about 10 minutes), then open
   `OUT/report.html`.
7. **Run AWA's tools against the twin**: `awa-virtual-accelerator DATA`, then point
   awa_tools at it (`EPICS_CA_ADDR_LIST`, `EPICS_CA_MAX_ARRAY_BYTES` at least 10 MB) and run, e.g., the beam centering.

Every program takes `--port` (the viewers) or `--help`. The size fit (`awa-calibrate-sizes`) set the twin's gun
phase, gun solenoid scale and laser spot (`awa_twin_apps/hints.yaml`, `lattices/README.md`); it is to be rerun when AWA
calibrates the gun's solenoids and the linacs.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[twin,fit,va,codes,test]'
```

The extras: `twin` the twin's (lume-rftrack, RF-Track, openpmd-beamphysics), `fit` the calibration's and the hybrids'
(Cheetah, lume-applications, lume-torch, torch), `va` the virtual accelerator's (lume-base, lume-pva, pcaspy, pykern),
`codes` the lattice codes' (lume-impact), `test` the tests' (pykern). The twin itself is
lume-rftrack's `examples/awa-zone-twin`, which is not on PyPI; every program runs `lattices/`'s copy of it, with its
local changes (YAG1's position, the fitted laser spot, the finer space charge), and the OPAL and Impact-T lattices are
built at its positions, with the field maps they use ([lattices/README.md](lattices/README.md); `--twin-dir DIR` runs
another copy).
OPAL and Impact-T (for `awa-lattice-report`) are separate installs. Nothing here needs awa_tools: the virtual
accelerator serves the PVs of a copy of its YAML (`awa_twin_apps/va/yaml/`); awa_tools is only the client run against it.

## The data, and what is known about it

The data lives outside this repository; every program takes its directory as an argument. AWA's run files (HDF5,
`NNNN_<date>_<time>` entries, as the AWA notebooks' `save_data()` writes) and scan files are read by `scans.py`, their
frames analysed by `beam_image.py` (de-interlacing, cleaning, finding and fitting the beam, flags and trust).

`awa_twin_apps/hints.yaml` (read by `hints.py`) holds what the data has wrong or leaves out that its files do not say,
each with its evidence: turned cameras, trims that drive the other plane or kick the other way, the trims' types and
kicks per ampere, the klystrons' linacs, when the LLRF readbacks were not logged, which backgrounds are not trusted,
the runs that share a launch, the K2 scan's crest and quads, the EEX dipole's momentum.

Before fitting, check and repair the data (the originals are not kept: back them up first):

```bash
python utils/check_data.py DATA [--json REPORT.json]
python utils/fix_data.py DATA [--dry-run]
```

`check_data` labels a run's stale frames (a frame showing the beam of the setting before: awa_tools read the image
before the trims had moved; AWA has the fix) from the steps' positions against their trims.
`fix_data` sets a stale step's trims to those its frame was taken at, marks it `adjusted` with what it changed, and
marks a step too near to tell `untrusted`; the readers then leave that step out (`stale?`) and drop the backgrounds the
hints do not trust.

`awa-preprocess DATA` measures every dataset once and keeps it beside the data (`<DATA>-preprocessed/`), for the
viewers; a file is made again when its data files or the code or hints that make it change.

## Viewers

```bash
awa-image-viewer DATA [--port N]
awa-data-viewer DATA [--port N]
awa-twin-viewer DATA [--port N] [--twin-dir DIR] [--fit FILE] [--aperture-mm MM] [--particles N] [--threads N]
```

- The **image viewer** (default port 8061) shows a step's frame as saved (`raw`, at full resolution with
  "interlaced"), as awa_tools processed it (`processed`), cleaned (`clean`), or the good shots stacked on the beam
  with its Gaussian fit (`improved`), and the step's flags and trust. When `beam_image.py` changes the page shows the
  step again.
- The **data viewer** (default port 8060) adds every logged value, those that changed highlighted, a chart of the ones
  picked, and the beamline drawn from the twin's sources.
- The **twin viewer** (default port 8070) runs the twin at each step's settings: the trims at the calibration's kicks
  per ampere (`--fit`, default `awa_twin_apps/fits/trim_calibration_17_source.json`), each run's laser offset on the
  cathode and the gun's tilt (the twin's `laser_x_mm`, `laser_y_mm`, `gun_pitch_mrad`, `gun_yaw_mrad`), the screens'
  fitted offsets added; the hints' knobs where the logged ones are wrong (the K2 scan's L1 and L2
  phases and zone 2's quads, the EEX dipole). It starts with a quick twin (500 macroparticles, coarse space charge) and
  runs the step on view with the full one when "quick" is unchecked. The K2 scan's dataset goes through the EEX bend to
  EYG1, drawn in the beamline when it is selected.

## Lattice codes

```bash
awa-lattice-report OUT [--state STATE.yaml] [--codes CODE...] [--rerun CODE...]
```

Runs RF-Track (the twin), OPAL, Impact-T and OPAL handing its beam to Cheetah after the gun's solenoids or after the
last field map, at a machine state (`lattices/state_2026-11-19.yaml`) from one cathode bunch, keeps each run in `OUT`,
and writes `OUT/report.html`: the cathode bunch, the beamline, the rms size and energy along z, each code's beam at each
screen, and the screens' numbers (the 2026-11-19 state's, 2 nC: [reports/lattice/report.html](reports/lattice/report.html)). The hybrids track the linacs through their field map in torch (`codes/hybrid.py`), so
gradients pass through them.

## Calibration

```bash
awa-calibrate-trims DATA OUT.json [--method lsq|adam|nm] [--tied] [--steps N] [--particles N]
    [--gun PITCH YAW | --fit-gun] [--hold-steering TRIM ...]
```

Fits a centroid model of the beamline (`fitting/trims.py`: from 0.55 m, the linacs' field map, the linac solenoids,
zone 2's quads; its responses agree with RF-Track's within 4%) to the trusted steps' centroids: each trim's kick per
ampere (`--tied`: one per trim type, the hints' signs), a steady steering kick at each trim (within 0.3 T mm), each
screen's offset (within 1 mm: the beam's orbit goes in the steering, so the twin's beam is where the camera sees it),
and the beam's launch from the source (`fitting/source.py`): the laser's offset on the cathode for each run (and,
with `--fit-gun`, one tilt of the gun for all of them; else it is held at `--gun`, default 0: no fit has found one),
through the twin's response at the run's gun solenoids (a few minutes to make), with
priors. Least
squares with an autograd Jacobian (`lsq`), lume-applications' `calibrate_model` (`adam`), or Nelder-Mead (`nm`). The
calibrations are in `awa_twin_apps/fits/` ([fits/README.md](awa_twin_apps/fits/README.md)).

## Virtual accelerator

```bash
awa-virtual-accelerator DATA [--run RUN] [--step N] [--fit FILE] [--particles N] [--yaml-dir DIR]
```

Serves every PV of awa_tools' Zone1 and Zone2 YAML (our copy in `awa_twin_apps/va/yaml/`; `--yaml-dir` for another,
e.g. a newer awa_tools' `awa_tools/db/package_data/yaml`) and the frame grabber's over Channel Access (lume-pva), starting at a
recorded step's state. The magnets settle as AWA's notes describe (solenoids at once, quads and trims in about a
second, the trims' readbacks a steady offset above), the mirrors take up their backlash, the screens' actuators take
5 s in and 2.5 s out, and the camera takes a frame every 0.5 s of the twin's beam at the selected screen. The twin runs a
new setting in 5-30 s; meanwhile the frames show its latest beam, and `TWIN:BEAM:CURRENT` says which a frame is, for a
client to wait on (awa_tools' `frame_ready_pv`). A client needs only the IOC's address (`EPICS_CA_ADDR_LIST`) and
`EPICS_CA_MAX_ARRAY_BYTES` of at least 10 MB.

## Tests

```bash
PYTHONPATH=. pykern test tests
```

Three kinds are left out unless asked for:

- `AWA_DATA=<dir>`: the tests on AWA's first sample data, the YAG1 solenoid scans (`Yag1_Sol4Scan`, `Yag1_SolMScan`),
  its `Experimental Data` directory;
- `AWA_DATA2=<dir>`: the K2 scan test on the 2026-11-19 runs, their
  `2026_11_19_CenteringAndDataCollection/data/exp` directory;
- `AWA_TWIN_TEST=1`: the twin's own tracking (about 35 s).

## Adding a program

1. Create `awa_twin_apps/<program>/` with an `__init__.py` and its modules; browser assets go in its `static/`.
2. Add its console script under `[project.scripts]` in `pyproject.toml`, named `awa-<program>`.
3. Take the data directory as a command-line argument.
4. Add a row to the table above.
