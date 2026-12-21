# awa-twin-apps

A digital twin of the AWA beamline, and the programs around it: tools that check and repair AWA's data, viewers of the
data and of the twin against it, the same lattice in several codes, the twin's calibration from the data, and a
virtual accelerator that AWA's own control code runs against. Each program is a subpackage of `awa_twin_apps` with a
console script; they share one install.

| Program | Command | What it does | More |
|---|---|---|---|
| Data checks | `python utils/check_data.py DATA`, `python utils/fix_data.py DATA` | report what is wrong with AWA's data files (stale frames, beam in the background, repeated frames, saturation, interlacing, hot and dead pixels); repair the stale steps' settings in place | [The data](#the-data-and-what-is-known-about-it) |
| Preprocessing | `awa-preprocess DATA` | measures every dataset once and keeps it in one store beside the data, for the viewers and the fits | [The data](#the-data-and-what-is-known-about-it) |
| Image viewer | `awa-image-viewer DATA` | the camera frames step by step, how the beam is found, its flags and trust | [README](awa_twin_apps/image_viewer/README.md) |
| Data viewer | `awa-data-viewer DATA` | the frames and every logged value, step by step, with a beamline drawing and charts | [README](awa_twin_apps/data_viewer/README.md) |
| Twin viewer | `awa-twin-viewer DATA` | the twin at each recorded step's settings, beside the measurement | [README](awa_twin_apps/twin_viewer/README.md) |
| Calibration | `awa-calibrate-trims DATA OUT.json` | the trims' kicks per ampere, the beamline's steady steering, the screens' offsets, each run's laser offset and the gun's tilt, fitted to the beam's centroids | [README](awa_twin_apps/fitting/README.md), [the calibrations](awa_twin_apps/fits/README.md) |
| Size fit | `awa-calibrate-sizes DATA OUT.json` | the cathode bunch, the gun and the linacs fitted to the beam's sizes | [README](awa_twin_apps/fitting/README.md#the-size-fit) |
| Lattice codes | `awa-lattice-report OUT` | the same lattice in RF-Track (the twin), RF-Track handing its beam to Cheetah at 0.55 m (the hybrid), OPAL and Impact-T, from one state and one cathode bunch, compared in an HTML report | [README](awa_twin_apps/codes/README.md) |
| Virtual accelerator | `awa-virtual-accelerator [DATA]` | a Channel Access and pvAccess IOC with AWA's PV names whose beam is the twin's, for AWA's tools to run against | [README](awa_twin_apps/va/README.md) |

Every program takes `--help`, and the viewers `--port`. The twin and its lattices (the RF-Track source, field maps,
local changes, the OPAL and Impact-T inputs) are described in [lattices/README.md](lattices/README.md).

Reports, each as a page and a PDF to share:

- what was built for each point of the plan, with pictures: [reports/plan/report.html](reports/plan/report.html)
  ([PDF](reports/plan/report.pdf));
- the three browser apps (image, data and twin viewers), what each shows and how to use it, with screenshots:
  [reports/apps/report.html](reports/apps/report.html) ([PDF](reports/apps/report.pdf));
- how the twin uses each recorded value (as logged, fitted, flipped, or not used) and where it puts the elements:
  [reports/calibration/report.html](reports/calibration/report.html) ([PDF](reports/calibration/report.pdf));
- the lattice codes compared: [reports/lattice/report.html](reports/lattice/report.html)
  ([PDF](reports/lattice/report.pdf));
- the virtual accelerator driven by awa_tools, the demo notebooks (`notebooks/`, saved with their outputs; [the virtual accelerator's README](awa_twin_apps/va/README.md#demo-notebooks)):
  [starting it and steering](notebooks/va_1_start_and_look.ipynb),
  [AWA's centering from random trims](notebooks/va_2_errors_and_centering.ipynb),
  [beam-based alignment of a misaligned quad](notebooks/va_3_misaligned_quads.ipynb),
  [a virtual accelerator on another machine](notebooks/va_remote.ipynb).

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[twin,fit,va,codes,test]'
```

The extras: `twin` the twin's (lume-rftrack, RF-Track, openpmd-beamphysics), `fit` the calibrations' and the hybrid's
(Cheetah, lume-applications, lume-torch, torch), `va` the virtual accelerator's (lume-base, lume-pva, pcaspy, pykern),
`codes` the lattice codes' (lume-impact), `test` the tests' (pykern). The twin itself is lume-rftrack's
`examples/awa-zone-twin`, which is not on PyPI; every program runs `lattices/`'s copy of it, with its local changes
([lattices/README.md](lattices/README.md); `--twin-dir DIR` runs another copy). OPAL and Impact-T (for
`awa-lattice-report`) are separate installs. Nothing here needs awa_tools: the virtual accelerator serves the PVs of a
copy of its YAML (`awa_twin_apps/va/yaml/`); awa_tools is only the client run against it.

## Getting started

1. **Put AWA's data in place**, a subdirectory per delivery ([The data](#the-data-and-what-is-known-about-it)). Below,
   `D` is that directory and `NOV`, `DEC` its two days:

   ```bash
   D=/path/to/awa-data
   NOV=$D/2026_11_19_CenteringAndDataCollection
   DEC=$D/2026_12_03_BAX_Centering_and_Phase
   ```

2. **Repair the 2026-11-19 files**, once: `python utils/fix_data.py $NOV`.
3. **Preprocess**: `awa-preprocess $D --jobs 6`, a few minutes a day, and again after a change to `hints.yaml` or the
   image code (the viewers refuse stale files).
4. **Run a program**:

   ```bash
   awa-image-viewer $D                  # http://127.0.0.1:8061, both days
   awa-data-viewer $D                   # http://127.0.0.1:8060
   awa-twin-viewer $DEC                 # http://127.0.0.1:8070, one day at a time: calibration 28 (27 for $NOV)
   awa-virtual-accelerator $NOV         # then awa_tools, the demo notebooks or Phoebus (va/README.md's client settings)
   awa-calibrate-trims $DEC my_calibration.json --tied    # then --fit my_calibration.json in the twin viewer or VA
   awa-lattice-report OUT               # needs OPAL and Impact-T; then OUT/report.html
   ```

Each server runs until stopped: find its PID with `ss -ltnp` (the port's line) and `kill PID`. Our dev ports are 8002
(image viewer), 8008 (data viewer) and 8010 (twin viewer).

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

Each delivery from AWA is a zip of a run day's folder: the data files are in one subfolder of it; the rest (AWA's
notebooks and scripts) is not data. Copy each day's data folder into a directory named `<name>-data`, a subdirectory per
day (any names; ours above):

| Delivery | Its data folder | Copy to, e.g. |
|---|---|---|
| 2026-11-19 (`2026_11_19_CenteringAndDataCollection`) | `data/exp` | `awa-data/2026_11_19_CenteringAndDataCollection` |
| 2026-12-03 (`2026_12_03_BAX_Centering_and_Phase`) | `data` | `awa-data/2026_12_03_BAX_Centering_and_Phase` |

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

Before fitting, check and repair the data (the originals are not kept: keep AWA's zip). The 2026-11-19 frames were
often read before the trims moved (`stale_frames_before` in `hints.yaml`), and the calibrations were fitted to the
repaired files; 2026-12-03's need no repair (AWA fixed the stale frames on 2026-11-20):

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
made again when its data files or the code or hints that make it change (their code and values of `hints.yaml`,
`beam_image.py`, `pv_map.py`, `scans.py`, `synthetic_camera.py` or `preprocess.py`, not their comments or docstrings,
`preprocess.implementation()`).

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
  (`awa-data/2026_11_19_CenteringAndDataCollection`);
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
4. Add a row to the table above, and a `README.md` in its directory for the details.
