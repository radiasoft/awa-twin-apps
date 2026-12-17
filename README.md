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
| Virtual accelerator | `awa-virtual-accelerator [DATA]` | a Channel Access IOC with AWA's PV names whose beam is the twin's, for AWA's tools to run against |

Reports, each as a page and a PDF to share:

- what was built for each point of the plan, with pictures: [reports/plan/report.html](reports/plan/report.html)
  ([PDF](reports/plan/report.pdf));
- the three browser apps (image, data and twin viewers), what each shows and how to use it, with screenshots:
  [reports/apps/report.html](reports/apps/report.html) ([PDF](reports/apps/report.pdf));
- how the twin uses each recorded value (as logged, fitted, flipped, or not used) and where it puts the elements:
  [reports/calibration/report.html](reports/calibration/report.html) ([PDF](reports/calibration/report.pdf));
- the lattice codes compared: [reports/lattice/report.html](reports/lattice/report.html)
  ([PDF](reports/lattice/report.pdf));
- the virtual accelerator driven by awa_tools, the demo notebooks (`notebooks/`, "Demo notebooks" below) as run:
  [starting it and steering](reports/va/va_1_start_and_look.html),
  [AWA's centering after errors](reports/va/va_2_errors_and_centering.html),
  [beam-based alignment of a misaligned quad](reports/va/va_3_misaligned_quads.html).

## For the team: running the apps and fits

Install once ([Install](#install), below). Then:

1. **Put AWA's data in place.** Each delivery from AWA is a zip of a run day's folder: the data files are in one
   subfolder of it; the rest (AWA's notebooks and scripts) is not data. Copy each day's data folder into one directory
   of your own, a subdirectory per day (any names; ours, [The data](#the-data-and-what-is-known-about-it)):

   | Delivery | Its data folder | Copy to, e.g. |
   |---|---|---|
   | 2026-11-19 (`2026_11_19_CenteringAndDataCollection`) | `data/exp` | `awa-data/2026_11_19_CenteringAndDataCollection` |
   | 2026-12-03 (`2026_12_03_BAX_Centering_and_Phase`) | `data` | `awa-data/2026_12_03_BAX_Centering_and_Phase` |

   Below, `NOV` and `DEC` are those day directories, and `DATA` either of them or their parent (both days).
2. **Repair the 2026-11-19 files** (once; it edits them in place, so keep AWA's zip): `python utils/fix_data.py NOV`.
   That day's frames were often read before the trims moved (`stale_frames_before` in `hints.yaml`); the repair puts
   each step's settings with its frame, and marks the ones it cannot tell. The calibrations were fitted to the repaired
   files. `python utils/check_data.py DATA` reports what is wrong with any data. 2026-12-03's need no repair (AWA fixed
   the stale frames on 2026-11-20).
3. **Preprocess** each directory you will give a viewer (required: the viewers refuse data that is not, or not since
   the last change to `hints.yaml` or the image code): `awa-preprocess DATA --jobs 6`, a few minutes a day. The files
   go beside it, `<DATA>-preprocessed`.
4. **Look at the data**: `awa-image-viewer DATA` (http://127.0.0.1:8061) and `awa-data-viewer DATA`
   (http://127.0.0.1:8060). Pick a dataset and step; Play steps through a run. Either takes both days at once.
5. **Compare the twin with the data** (http://127.0.0.1:8070), one day at a time, each with its day's calibration
   ([fits/README.md](awa_twin_apps/fits/README.md)):

   ```bash
   awa-twin-viewer DEC
   awa-twin-viewer NOV
   ```

   It starts in a minute or two (it builds a quick twin); pick the standard or slow twin (Twin) for more macroparticles
   on the step on view. Each picks its day's newest calibration (`fit.for_data()`; it prints which). With the wrong
   day's (`--fit`) the twin's beam starts on the axis (no launch for that day's runs) and misses by millimetres.
6. **Calibrate the trims**: `awa-calibrate-trims DATA my_calibration.json --tied` (a few minutes: the source's responses
   are the twin's); then `--fit my_calibration.json` in the twin viewer or the virtual accelerator.
7. **Compare the lattice codes**: `awa-lattice-report OUT` (needs OPAL and Impact-T; about 10 minutes), then open
   `OUT/report.html`.
8. **Run AWA's tools against the twin**: `awa-virtual-accelerator NOV` (its default starting run is 2026-11-19's, its
   calibration the data's newest, 23), then point awa_tools
   at it (`EPICS_CA_ADDR_LIST`, `EPICS_CA_MAX_ARRAY_BYTES` at least 10 MB) and run, e.g., the beam centering; or run
   the demo notebooks (`notebooks/`, "Demo notebooks" below), which start one themselves.

Every program takes `--port` (the viewers) or `--help`. The size fit (`awa-calibrate-sizes`) set the twin's gun
phase, gun solenoid scale and laser spot (`awa_twin_apps/hints.yaml`, `lattices/README.md`); it is to be rerun when AWA
calibrates the gun's solenoids and the linacs.

## Dev run (this machine)

The steps above with this machine's paths: AWA's data is in `~/save/twain/awa-data`, a subdirectory per delivery
([The data](#the-data-and-what-is-known-about-it)), the 2026-11-19 files already repaired; the dev ports are 8002 (image
viewer), 8008 (data viewer) and 8010 (twin viewer). From the repository:

```bash
D=~/save/twain/awa-data
NOV=$D/2026_11_19_CenteringAndDataCollection
DEC=$D/2026_12_03_BAX_Centering_and_Phase

# preprocess (again after any change to hints.yaml, beam_image.py, pv_map.py, scans.py or preprocess.py: the viewers
# refuse stale files); each directory a viewer is given needs its own
awa-preprocess $D --jobs 6
awa-preprocess $NOV --jobs 6
awa-preprocess $DEC --jobs 6

# the data, both days
awa-image-viewer $D --port 8002
awa-data-viewer $D --port 8008

# the twin, one day at a time, each with its day's newest calibration (fits/README.md; --fit for another)
awa-twin-viewer $DEC --port 8010      # calibration 26
awa-twin-viewer $NOV --port 8010      # calibration 23

# the virtual accelerator (its default starting run is 2026-11-19's; the calibration the data's, 23), the 3D gun optional
awa-virtual-accelerator $NOV \
    [--field-maps-3d ~/save/twain/field_maps_3d]
# ... a state file of every PV's value written from a data step, then started from it without the data
awa-virtual-accelerator $DEC --run centering_DYG1_20261203_180734 --write-state dec3.yaml
awa-virtual-accelerator --state dec3.yaml
# ... the twin's design, no data and no calibration
awa-virtual-accelerator

# tests (all, and the K2 scan on the November data)
PYTHONPATH=. pykern test tests
AWA_DATA2=$NOV PYTHONPATH=. pykern test tests/k2_scan_test.py
```

Each server runs until stopped: find its PID with `ss -ltnp` (the port's line) and `kill PID`. The twin viewer takes a
minute or two to build its quick twin before it answers.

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

The data lives outside this repository; every program takes its directory as an argument, and reads every data file
under it (subdirectories too). We keep each of AWA's deliveries' data files in a shared directory, a subdirectory per
delivery, so one `DATA` holds every day (and one day's subdirectory just that day):

```
awa-data/                        DATA: AWA's data files, one subdirectory per delivery
  2026_11_19_CenteringAndDataCollection/
  2026_12_03_BAX_Centering_and_Phase/
awa-preprocessed/                awa-preprocess's files for awa-data (`preprocess.default_dir()`)
awa-supplemental/                the rest of each delivery (AWA's notebooks and scripts), as received
  2026_11_19_CenteringAndDataCollection/
  2026_12_03_BAX_Centering_and_Phase/
```

A directory's preprocessed files are kept beside it, `<dir>-preprocessed` (`<name>-data`'s `<name>-preprocessed`),
and left out of its datasets if they are inside a shared one. AWA's run files (HDF5,
`NNNN_<date>_<time>` entries, as the AWA notebooks' `save_data()` writes) and scan files are read by `scans.py`, their
frames analysed by `beam_image.py` (de-interlacing, cleaning, finding and fitting the beam, flags and trust).

`awa_twin_apps/hints.yaml` (read by `hints.py`) holds what the data has wrong or leaves out that its files do not say,
each with its evidence: turned cameras, trims that drive the other plane or kick the other way, the trims' types and
kicks per ampere, the klystrons' linacs, when the LLRF readbacks were not logged, which backgrounds are not trusted,
the runs that share a launch, the K2 scan's crest and quads, the EEX dipole's momentum, the beam's charge over the
ICT's reading (`charge_scales`: 1.8 on 2026-12-03, from the beam's sizes).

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
    [--field-maps-3d DIR]
```

- The **image viewer** (default port 8061) shows a step's frame as saved (`raw`, at full resolution with
  "interlaced"), as awa_tools processed it (`processed`), cleaned (`clean`), or the good shots stacked on the beam
  with its Gaussian fit (`improved`), and the step's flags and trust. When `beam_image.py` changes the page shows the
  step again.
- The **data viewer** (default port 8060) adds every logged value, those that changed highlighted, a chart of the ones
  picked, and the beamline drawn from the twin's sources.
- The **twin viewer** (default port 8070) runs the twin at each step's settings: the trims at the calibration's kicks
  per ampere (`--fit`, default the newest calibration fitted on the data's delivery, `fit.for_data()`: 24 for 2026-12-03, 23
  for 2026-11-19), each run's laser offset on the
  cathode and the gun's tilt (the twin's `laser_x_mm`, `laser_y_mm`, `gun_pitch_mrad`, `gun_yaw_mrad`), the
  elements the calibration offsets (zone 2's quads DQ1-DQ7 in 24) moved by its offsets, the screens' fitted offsets
  added; the hints' knobs where the logged ones are wrong (the K2 scan's L1 and L2
  phases and zone 2's quads, the EEX dipole). It starts with a quick twin (500 macroparticles, coarse space charge) and
  runs the step on view with the full one when "quick" is unchecked. The K2 scan's dataset goes through the EEX bend to
  EYG1, drawn in the beamline when it is selected.

### The gun's 3D field map

The twin's gun is the 1D field map (on-axis Ez) unless `--field-maps-3d DIR` is given to the twin viewer or the virtual
accelerator (`Twin(field_maps_3d=DIR)`): then it is AWA's 3D map of the G4 gun (Ace3p's complex E and B, its coupler's
and ports' asymmetries included), scaled to the same peak on-axis field and phase; the linacs and solenoids stay 1D, as
in AWA's own 3D lattice. Make `DIR` once from AWA's RF-Track lattices (their zip or `data/field_maps_3d/`; 550 MB of text
to 49 MB, kept out of git):

```bash
python utils/field_maps_3d.py ~/awa-rftrack-lattices-main.zip DIR
```

**Provisional:** AWA has not yet checked its EM model of the cavities (2026-12-08): the 3D maps may change, and no fit
uses the 3D gun. Convert the new maps the same way when AWA releases them. It tracks as fast as the 1D gun and takes
0.16 GB more. At the nominal settings (2000 macroparticles) it moves the
beam 25 um in x and 13 um in y from the axis and makes it 2-4% larger at YAG1-YAG3.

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
awa-virtual-accelerator [DATA [--run RUN] [--step N] | --state FILE.yaml] [--write-state FILE.yaml] [--fit FILE]
    [--particles N] [--yaml-dir DIR] [--config FILE.yaml] [--set DEVICE=AMPS] [--field-maps-3d DIR]
```

Serves every PV of awa_tools' Zone1 and Zone2 YAML (our copy in `awa_twin_apps/va/yaml/`; `--yaml-dir` for another,
e.g. a newer awa_tools' `awa_tools/db/package_data/yaml`) and the frame grabber's over Channel Access (lume-pva). It
starts at one of:

- **a recorded step** (DATA, `--run`, `--step`): the step's magnets (those it did not log carried from the day's
  earlier files), klystrons and charge, the camera's exposure from its frames, and the calibration of the data's
  delivery with its laser offset and gun tilt for the step;
- **a state file** (`--state FILE.yaml`): every PV a client may set by name, the ICT's charge in C, and optionally the
  calibration (`fit`, a file or a name in `fits/`), its launch (`launch`) and the camera's exposure (`exposure`, else
  the defaults'). A PV left out is 0. `--write-state FILE.yaml` writes the starting state as one, each PV commented
  with its device, and exits without serving: written from a step, it starts the same machine with no data;
- **the twin's design** (neither): each magnet at the current that gives the twin's design knob (the trims at 0, the
  solenoids and quads at their design fields), the linacs on, the design charge, the laser on the cathode's centre
  and the gun straight, and no calibration (`--fit` adds one, its steering and misalignments as errors): the beam
  centred on every screen.

The magnets settle as AWA's notes describe (solenoids at once, quads and trims in about a
second, the trims' readbacks a steady offset above), the mirrors take up their backlash, the screens' actuators take
5 s in and 2.5 s out, and the camera takes a frame every 0.5 s of the twin's beam at the selected screen. The twin runs a
new setting in 1-2 s at the default 500 macroparticles (longer with `--particles`); meanwhile the frames show its latest beam, and `TWIN:BEAM:CURRENT` says which a frame is, for a
client to wait on (awa_tools' `frame_ready_pv`). A client needs only the IOC's address (`EPICS_CA_ADDR_LIST`) and
`EPICS_CA_MAX_ARRAY_BYTES` of at least 10 MB.

The machine's behaviour is `awa_twin_apps/va/defaults.yaml`'s, each value with its unit and source: the magnets'
settling times, the trims' readback offsets, the mirrors' speed and backlash, the screens' actuators, the frame
period, the beam's and the charge's jitter, the camera's exposure and the design's klystrons (where no data gives
them), the starting magnets, and the misalignments. `--config FILE.yaml` overlays
a file of only what changes; a key the defaults do not have, or a value of the wrong form, is an error. E.g. a slower
quad, no trim readback offset, a trim's starting current, and a misaligned machine:

```yaml
settle_s: {quad: 3}
trim_readback_offset_a: [0, 0]
start:
  magnets: {XCZ1001: 0.3}
misalignments:
  DQ1: {dx_mm: 0.5, roll_mrad: 2}
  SolL1: {dy_mm: -0.3, pitch_mrad: 0.5}
```

`--set DEVICE=AMPS` overrides a starting magnet over both (and over a state file's). The misalignments build the twin with elements moved and
rotated from their places, `{element: {dx_mm, dy_mm, dz_mm, roll_mrad, pitch_mrad, yaw_mrad}}`, any left out 0, for
testing a correction or a calibration against a machine with known errors: any element of the twin but the gun (its
tilt and the laser's offset are knobs), `dz_mm` being an error in the drifts' lengths either side; checked on a quad, a
linac solenoid and a linac. Zone 1's are rotated about their entrance (RF-Track's Volume), zone 2's about their
centre (RF-Track's `Lattice.append()`, as AWA's own zone 2 places its elements).

### Demo notebooks

`notebooks/` has three, each starting its own virtual accelerator (on port 5084, this host only; `va_demo.py`) and
driving it with awa_tools as AWA's notebooks drive the machine, saved with their outputs (as HTML in `reports/va/`,
`jupyter nbconvert --to html --output-dir reports/va notebooks/va_*.ipynb` after a run):

| Notebook | What it shows |
|---|---|
| `va_1_start_and_look.ipynb` | start on a 2026-12-03 state; the magnets; a screen in, its frame, a trim stepped, the screen out |
| `va_2_errors_and_centering.ipynb` | zone 1 solenoids moved off the axis and trims off zero, then AWA's `center_beam_on_screen()` on DYG1-DYG3 |
| `va_3_misaligned_quads.ipynb` | QDZ2004-QDZ2007 moved off the axis, quad scans on DYG5, beam-based alignment of QDZ2004 with XCZ/YCZ2001 |

They run in awa_tools' environment: in an awa_tools checkout, `uv sync --extra tutorials`, then
`.venv/bin/jupyter lab` from `notebooks/` (or `.venv/bin/jupyter nbconvert --execute`). `awa-virtual-accelerator`
comes from `AWA_VA_COMMAND`, the PATH, or this checkout's `.venv` (the install above). They need no data: they start from the state files in `notebooks/states/`,
two steps of 2026-12-03's written with `--write-state` ("Virtual accelerator" above). They take about 2, 15 and 10 minutes on any machine with 4 or more cores (the twin runs one setting at a time; most of the time is waiting for magnets and frames).

Two things a client needs that the machine's notebooks do not show:
- `va_demo.wait_for_twin()`: the twin takes a second or more to run a setting, where the machine's beam follows its
  magnets within a frame, so awa_tools' frame reads are held until a frame shows the current beam;
- a background (`va_demo.background()`, AWA's `take_background()` with the drive laser's shutter closed): without
  one the camera's level over the YAG pulls awa_tools' centroid toward the YAG's centre, a 3.6 mm move reading as
  1 mm.

## Tests

```bash
PYTHONPATH=. pykern test tests
```

Three kinds are left out unless asked for:

- `AWA_DATA=<dir>`: the tests on AWA's first sample data, the YAG1 solenoid scans (`Yag1_Sol4Scan`, `Yag1_SolMScan`),
  its `Experimental Data` directory;
- `AWA_DATA2=<dir>`: the K2 scan test on the 2026-11-19 runs, their directory
  (`~/save/twain/awa-data/2026_11_19_CenteringAndDataCollection`);
- `AWA_TWIN_TEST=1`: the twin's own tracking (about 35 s).

The code is formatted with black (`pykern fmt`); a pull request or push to main fails the GitHub check
(`.github/workflows/format.yml`, black 24.10.0) if any file is not. To format before committing:

```bash
pykern fmt run awa_twin_apps lattices notebooks tests utils
```

## Adding a program

1. Create `awa_twin_apps/<program>/` with an `__init__.py` and its modules; browser assets go in its `static/`.
2. Add its console script under `[project.scripts]` in `pyproject.toml`, named `awa-<program>`.
3. Take the data directory as a command-line argument.
4. Add a row to the table above.
