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
| Lattice codes | `awa-lattice-report OUT` | the same lattice in RF-Track (the twin), RF-Track handing its beam to Cheetah at 0.55 m (as the size fit), OPAL and Impact-T, from one state and one cathode bunch, compared in an HTML report |
| Preprocessing | `awa-preprocess DATA` | measures every dataset once and keeps it in one store beside the data, for the viewers and the fits |
| Calibration | `awa-calibrate-trims DATA OUT.json` | the trims' kicks per ampere, the beamline's steady steering, the screens' offsets, each run's laser offset and the gun's tilt, fitted to the beam's centroids |
| Size fit | `awa-calibrate-sizes DATA OUT.json` | the gun, laser spot and linacs fitted to the beam's sizes (its gun solenoid scale and spot are the twin's; the gun's phase is AWA's, 50 deg past its zero crossing) |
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
  [beam-based alignment of a misaligned quad](reports/va/va_3_misaligned_quads.html),
  [a virtual accelerator on another machine](reports/va/va_remote.html).

## For the team: running the apps and fits

Install once ([Install](#install), below). Then:

1. **Put AWA's data in place.** Each delivery from AWA is a zip of a run day's folder: the data files are in one
   subfolder of it; the rest (AWA's notebooks and scripts) is not data. Copy each day's data folder into one directory
   of your own named `<name>-data`, a subdirectory per day (any names; ours,
   [The data](#the-data-and-what-is-known-about-it)):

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
3. **Preprocess** the data (required: the viewers refuse data that is not, or not since the last change to `hints.yaml`
   or the image code): `awa-preprocess DATA --jobs 6`, a few minutes a day. The files go in one store beside it,
   `<name>-data`'s `<name>-preprocessed`, which every program reads, whether given `DATA` or one day's directory in it.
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
   calibration the data's newest, 27), then point awa_tools
   at it (`EPICS_CA_ADDR_LIST`, `EPICS_CA_MAX_ARRAY_BYTES` at least 10 MB) and run, e.g., the beam centering; or run
   the demo notebooks (`notebooks/`, "Demo notebooks" below), which start one themselves.

Every program takes `--port` (the viewers) or `--help`. The size fit (`awa-calibrate-sizes`) set the twin's gun
solenoid scale and laser spot (`awa_twin_apps/hints.yaml`, `lattices/README.md`; the gun's phase is AWA's rule,
`gun_phase`); it is to be rerun when AWA calibrates the gun's solenoids and the linacs.

## Dev run (this machine)

The steps above with this machine's paths: AWA's data is in `~/save/twain/awa-data`, a subdirectory per delivery
([The data](#the-data-and-what-is-known-about-it)), the 2026-11-19 files already repaired; the dev ports are 8002 (image
viewer), 8008 (data viewer) and 8010 (twin viewer). From the repository:

```bash
D=~/save/twain/awa-data
NOV=$D/2026_11_19_CenteringAndDataCollection
DEC=$D/2026_12_03_BAX_Centering_and_Phase

# preprocess (again after a change to the code or values of hints.yaml, beam_image.py, pv_map.py, scans.py,
# synthetic_camera.py or preprocess.py, not to their comments or docstrings: the viewers refuse stale files); one store, ~/save/twain/awa-preprocessed, for $D and each day's directory in it
awa-preprocess $D --jobs 12

# the data, both days
awa-image-viewer $D --port 8002
awa-data-viewer $D --port 8008

# the twin, one day at a time, each with its day's newest calibration (fits/README.md; --fit for another)
awa-twin-viewer $DEC --port 8010      # calibration 28
awa-twin-viewer $NOV --port 8010      # calibration 27

# the virtual accelerator (its default starting run is 2026-11-19's; the calibration the data's, 27), the 3D gun optional
awa-virtual-accelerator $NOV \
    [--field-maps-3d ~/save/twain/field_maps_3d]
# ... a state file of every PV's value written from a data step, then started from it without the data
awa-virtual-accelerator $DEC --run centering_DYG1_20261203_180734 --write-state dec3.yaml
awa-virtual-accelerator --state dec3.yaml
# ... the twin's design, no data and no calibration
awa-virtual-accelerator

# tests (all, and the K2 scan on the November data)
pykern test tests
AWA_DATA2=$NOV pykern test tests/k2_scan_test.py
```

Each server runs until stopped: find its PID with `ss -ltnp` (the port's line) and `kill PID`. The twin viewer takes a
minute or two to build its quick twin before it answers.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[twin,fit,va,codes,test]'
```

The extras: `twin` the twin's (lume-rftrack, RF-Track, openpmd-beamphysics), `fit` the calibrations'
(Cheetah, lume-applications, lume-torch, torch), `va` the virtual accelerator's (lume-base, lume-pva, pcaspy, pykern),
`codes` the lattice codes' (lume-impact), `test` the tests' (pykern). The twin itself is
lume-rftrack's `examples/awa-zone-twin`, which is not on PyPI; every program runs `lattices/`'s copy of it, with its
local changes (AWA's corrected positions, the fitted laser spot, the finer space charge), and the OPAL and Impact-T lattices are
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
awa-preprocessed/                awa-preprocess's files for awa-data and each day's (`preprocess.default_dir()`)
awa-supplemental/                the rest of each delivery (AWA's notebooks and scripts), as received
  2026_11_19_CenteringAndDataCollection/
  2026_12_03_BAX_Centering_and_Phase/
```

The preprocessed files are kept in one store, `awa-preprocessed` beside `awa-data` (`<name>-data`'s
`<name>-preprocessed`, `preprocess.default_dir()`): a program given `awa-data` or one day's directory in it reads and
makes the same files, so each dataset is measured once. (A directory not in a `<name>-data` gets its own,
`<dir>-preprocessed` beside it.) AWA's run files (HDF5,
`NNNN_<date>_<time>` entries, as the AWA notebooks' `save_data()` writes) and scan files are read by `scans.py`, their
frames analysed by `beam_image.py` (de-interlacing, cleaning, finding and fitting the beam, flags and trust).

The twin's x and y are AWA's (since 2026-12-18): awa_tools' `img[x, y]`, drawn x across and y up as AWA's notebooks
draw it (`imshow(img.T, origin="lower")`). The screens come in from the top of that view, EYG1's dispersion runs along its
x, and zone 1's trims (XCZ/YCZ1001-1006) kick the plane their names do not (as 2026-12-03's centering shows; asked
of AWA). Calibrations fitted before then are in a
frame turned 90 from it, which `fit.load()` turns on reading.

`awa_twin_apps/hints.yaml` (read by `hints.py`) holds what the data has wrong or leaves out that its files do not say,
each with its evidence: the cameras' frames, trims that drive the other plane or kick the other way, the trims' types and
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

`awa-preprocess DATA` measures every dataset once and keeps it in that store, for the viewers and the fits; a file is
made again when its data files or the code or hints that make it change (their code and values, not their comments or
docstrings, `preprocess.implementation()`).

## Viewers

```bash
awa-image-viewer DATA [--port N]
awa-data-viewer DATA [--port N]
awa-twin-viewer DATA [--port N] [--twin-dir DIR] [--fit FILE] [--aperture-mm MM] [--particles N] [--threads N]
    [--field-maps-3d DIR]
```

- The **image viewer** (default port 8061) shows a step's frame as saved (`raw`, at full resolution with
  "interlaced"), as awa_tools processed it (`processed`), its `background`, or as a fit uses it (`fit trims`, the
  stack the trims' fits take the beam's position and trust from, or `fit sizes`, the stack the size fits use with its
  Gaussian fit), drawn as AWA draws it (x across, y up), and the step's flags and trust. When `beam_image.py` changes
  the page shows the step again.
- The **data viewer** (default port 8060) adds every logged value, those that changed highlighted, a chart of the ones
  picked, and the beamline drawn from the twin's sources.
- The **twin viewer** (default port 8070) runs the twin at each step's settings: the trims at the calibration's kicks
  per ampere (`--fit`, default the newest calibration fitted on the data's delivery, `fit.for_data()`: 28 for 2026-12-03, 27
  for 2026-11-19), each run's laser offset on the
  cathode and the gun's tilt (the twin's `laser_x_mm`, `laser_y_mm`, `gun_pitch_mrad`, `gun_yaw_mrad`), the
  elements the calibration offsets (zone 2's quads DQ1-DQ7 since 24) moved by its offsets, the screens' fitted offsets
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

Runs RF-Track (the twin), RF-Track to 0.55 m then Cheetah (`codes.hybrid.run()`, as the size fit), OPAL and Impact-T at a
machine state (`lattices/state_2026-11-19.yaml`) from one cathode bunch, keeps each run in `OUT`,
and writes `OUT/report.html`: the cathode bunch, the beamline, the rms size and energy along z, each code's beam at each
screen, and the screens' numbers (the 2026-11-19 state's, 2 nC: [reports/lattice/report.html](reports/lattice/report.html)).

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
    [--particles N] [--smooth] [--yaml-dir DIR] [--config FILE.yaml] [--set DEVICE=AMPS] [--field-maps-3d DIR]
    [--protocol ca|pva ...]
```

Serves every PV of awa_tools' Zone1 and Zone2 YAML (our copy in `awa_twin_apps/va/yaml/`; `--yaml-dir` for another,
e.g. a newer awa_tools' `awa_tools/db/package_data/yaml`) and the frame grabber's over Channel Access and pvAccess (lume-pva; `--protocol` for
one). It starts at one of:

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
5 s in and 2.5 s out, and the camera takes a frame every 0.5 s of the twin's beam at the selected screen (a histogram in the
twin viewer's bins, 5-10 camera pixels; `--smooth` blurs the macroparticles by Scott's rule instead, our choice, which widens
the beam's rms by a few percent; no beam while a screen before it is in, which stops the beam:
`TWIN:CAMERA:BLOCKED` is that screen's video number, -1 if none, and the display and the log say which). The twin runs a
new setting in 1-2 s at the default 500 macroparticles (longer with `--particles`); meanwhile the frames show its latest beam, and `TWIN:BEAM:CURRENT` says which a frame is, for a
client to wait on (awa_tools' `frame_ready_pv`).

A client on another machine (e.g. a laptop beside the PC running it) needs only the IOC's address: over Channel Access
(awa_tools, pyepics) `EPICS_CA_ADDR_LIST=<the PC's address>`, `EPICS_CA_AUTO_ADDR_LIST=NO` and
`EPICS_CA_MAX_ARRAY_BYTES` of at least 10 MB; over pvAccess (p4p, Phoebus's `pva://`)
`EPICS_PVA_ADDR_LIST=<the PC's address>`. The PC's firewall must let through UDP and TCP 5064 (Channel Access; or the port it was started on,
`EPICS_CAS_SERVER_PORT`, with the client's `EPICS_CA_SERVER_PORT` the same: `va_remote.ipynb`'s 5084) or 5075-5076
(pvAccess).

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

### Phoebus display

`phoebus/virtual_accelerator.bob` is a to-scale synoptic of zones 1 and 2 against the virtual accelerator's own PVs
(AWA's names, so it works against the machine too), as lume-rftrack's `examples/awa-zone-twin/phoebus` is for its
twin: click an element for its editor (a magnet's setpoint, readback and READY; a trim's x and y; a linac's klystron's
amplitude and phase; a screen's actuator in or out and "Show on the camera", the frame grabber's source), with the
camera's frame (as AWA's notebooks draw it, x across and y up, in mm from the screen's center), the laser's shutter,
the ICT's charge, the mirrors, and the twin's status (`TWIN:BEAM:CURRENT` green when the frame is of the magnets now,
`TWIN:FRAMES`, the beam's centroid). With the virtual accelerator running:

```bash
java -jar <phoebus>/product-<version>.jar -settings phoebus/settings.ini -resource phoebus/virtual_accelerator.bob
```

`settings.ini` keeps Phoebus's default protocol, Channel Access, as AWA's beamline serves (set its `addr_list`, and
`auto_addr_list` false, for a virtual accelerator on another machine, `server_port` 5084 for the notebooks'; `pva` the
default for pvAccess). The displays are generated from awa_tools' YAML,
`pv_map` and the twin's layout: `python -m awa_twin_apps.va.phoebus` (`tests/va_phoebus_test.py` fails until they are
regenerated).

### Demo notebooks

`notebooks/` has three that each start their own virtual accelerator (on port 5084, this host only; `va_demo.py`),
and one that connects to a virtual accelerator started on another machine (`va_remote.ipynb`), each
driving it with awa_tools as AWA's notebooks drive the machine, saved with their outputs (as HTML in `reports/va/`,
`jupyter nbconvert --to html --output-dir reports/va notebooks/va_*.ipynb` after a run):

| Notebook | What it shows |
|---|---|
| `va_1_start_and_look.ipynb` | start on a 2026-12-03 state; the magnets; a screen in, its frame, a trim stepped, the screen out |
| `va_2_errors_and_centering.ipynb` | zone 1 solenoids moved off the axis and trims off zero, then AWA's `center_beam_on_screen()` on DYG1-DYG3 |
| `va_3_misaligned_quads.ipynb` | QDZ2004-QDZ2007 moved off the axis, quad scans on DYG5, beam-based alignment of QDZ2004 with XCZ/YCZ2001 |
| `va_remote.ipynb` | the virtual accelerator started from the command line on one machine, this notebook on another: a screen in, a trim changed, the screen again (awa_tools alone, no `va_demo`) |

They run in awa_tools' environment: in an awa_tools checkout, `uv sync --extra tutorials`, then
`.venv/bin/jupyter lab` from `notebooks/` (or `.venv/bin/jupyter nbconvert --execute`). `awa-virtual-accelerator`
comes from `AWA_VA_COMMAND`, the PATH, or this checkout's `.venv` (the install above). They need no data: they start from the state files in `notebooks/states/`,
two steps of 2026-12-03's written with `--write-state` ("Virtual accelerator" above). Against a virtual accelerator already
running elsewhere (`va_remote.ipynb`: `EPICS_CAS_SERVER_PORT=5084 awa-virtual-accelerator --state
notebooks/states/zone1_centering.yaml --protocol ca` on another PC), export its address and port before starting
Jupyter (`EPICS_CA_ADDR_LIST=<its address>`, `EPICS_CA_SERVER_PORT=5084`): `va_demo`
keeps exported `EPICS_CA_*` settings, prints the client's on import, and refuses to start its own, so skip the
`VirtualAccelerator(...)` cell and `va.stop()`. The three take about 2, 15 and 10 minutes, `va_remote` under a minute once its virtual accelerator serves, on any machine with 4 or more cores (the twin runs one setting at a time; most of the time is waiting for magnets and frames).

Two things a client needs that the machine's notebooks do not show:
- `va_demo.wait_for_twin()`: the twin takes a second or more to run a setting, where the machine's beam follows its
  magnets within a frame, so awa_tools' frame reads are held until a frame shows the current beam;
- a background (`va_demo.background()`, AWA's `take_background()` with the drive laser's shutter closed): without
  one the camera's level over the YAG pulls awa_tools' centroid toward the YAG's centre, a 3.6 mm move reading as
  1 mm.

## Tests

```bash
pykern test tests
```

To run eight test files at once (each test is one thread; `OPENBLAS_NUM_THREADS=1` keeps numpy's linear algebra to one
too):

```bash
OPENBLAS_NUM_THREADS=1 pykern test tests max_procs=8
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
