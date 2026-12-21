# CLAUDE.md

A digital twin of the AWA beamline (RF-Track) and the programs around it: data checks, viewers, fits, lattice codes and
a virtual accelerator. Start with `README.md`; each program has its own README in its directory
(`awa_twin_apps/<program>/README.md`), and `lattices/README.md` covers the twin's lattice and its local changes.

## Where things are

- `awa_twin_apps/twin.py`: the twin (`Twin`), on `lattices/rftrack/twin/` (lume-rftrack's AWA example, copied with local
  changes; record each one in `lattices/README.md`).
- `awa_twin_apps/hints.yaml`: what the data has wrong or leaves out, each entry with its evidence. Add evidence with
  any new entry.
- `awa_twin_apps/fitting/`: the trim calibration (`calibrate.py`, `trims.py`) and the size fit (`sizes.py`).
  `awa_twin_apps/fits/`: the calibrations, each one described in `fits/README.md`.
- `awa_twin_apps/codes/`: RF-Track, the hybrid (RF-Track to 0.55 m, then Cheetah), OPAL and Impact-T, from one state.
- `awa_twin_apps/va/`: the virtual accelerator (EPICS IOC); `notebooks/`: its demo notebooks.
- The data lives outside the repository; every program takes its directory as an argument.

## Commands

```bash
OPENBLAS_NUM_THREADS=1 pykern test tests max_procs=8     # all tests; pykern test tests/foo_test.py for one
pykern fmt diff awa_twin_apps lattices notebooks tests utils   # must be clean: CI runs black on push and PRs
pykern fmt run awa_twin_apps lattices notebooks tests utils    # to format
```

The default test run skips the slow and data tests. Run these too when a change touches them:

- `AWA_TWIN_TEST=1`: the twin's own tracking. Without it no test tracks through the twin, so a change to the twin or
  its lattice is untested.
- `AWA_DATA2=<awa-data>/2026_11_19_CenteringAndDataCollection`: the K2 scan test on real data.
- `AWA_DATA=<dir>`: AWA's first sample data.

pykern stops a test file after 300 s. `fitting_test.py` takes about 220 s, so a slowdown there shows up as a timeout.

## Cost

- A twin run to a downstream screen takes 1-2 minutes at 2000 particles. A size fit (`awa-calibrate-sizes`) takes
  hours. Try a change on one observation before starting a fit.
- A fit's processes multiply their threads: `--jobs` workers each run `sizes.THREADS` RF-Track threads. Set
  `sizes.THREADS` at a script's top level so the workers inherit it, and set `OPENBLAS_NUM_THREADS=1`. Keep processes
  times threads within the machine's cores.

## The data and the fits

- The 2026-11-19 files must be repaired once (`utils/fix_data.py`); the 2026-12-03 files need no repair.
- `awa-preprocess` must be rerun after a change to `hints.yaml` or the image code (`beam_image.py`, `pv_map.py`,
  `scans.py`, `synthetic_camera.py`, `preprocess.py`). The viewers refuse stale files.
- Fit only on trusted steps. A step the data flags (stale, beam in the background, saturated) stays out unless there is
  evidence it is sound.
- Don't install a fit into `fits/` or change the twin's defaults in `hints.yaml` without the user agreeing.
  A new calibration takes the next number; the old ones are kept as made.
- A calibration is matched to the data by the delivery's directory name (`fit.for_data()`). Checked-in files hold no
  absolute paths.

## Pitfalls already found

- **Frame:** the twin's x and y are AWA's (awa_tools' `img[x, y]`) since 2026-12-18. Calibrations made before then are
  in a frame turned 90 degrees, and `fit.load()` turns them when it reads them. Zone 1's XCZ/YCZ trims kick the plane
  their names don't.
- **Off-axis fields:** RF-Track builds a 1D RF map's off-axis field as a travelling wave's, which is wrong for AWA's
  standing-wave linacs. The twin therefore builds its linacs from the 2D map (`zone_model._use_linac_2d()`).
- **Cheetah space charge:** Cheetah's `SpaceChargeKick` grid is centred on zero, not on the beam, so an off-axis beam
  gets none. `codes/hybrid.py`'s `_sc()` centres the beam on the grid; keep it that way.
- **Beam sizes:** compare the codes with each other (`awa-lattice-report`, or the twin against the hybrid) before
  trusting one code's beam size. Sizes are weighted well below centroids in the fits: the screens' sizes are less
  reliable than their positions.
- **Charge:** AWA doesn't know how accurate the ICT's charge is, so charge is a fitted scale (`hints.yaml`
  `charge_scales`).

## Working with AWA

AWA has little beam time. Questions for them are clarifications only: what a value means, its units, a setting. Never
ask them for new runs or measurements.
