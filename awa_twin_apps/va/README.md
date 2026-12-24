# The AWA virtual accelerator

`awa-virtual-accelerator` is an EPICS IOC with AWA's own PV names whose beam is the AWA digital twin's. AWA's tools
(awa_tools, AWA's notebooks, Phoebus) run against it unchanged, as they run against the beamline. The code is
`ioc.py` (its module docstring has the same in brief), the behaviour's settings `defaults.yaml`, the Phoebus displays
`phoebus.py` and `../../phoebus/`, and the demo notebooks `../../notebooks/va_*.ipynb`.

## Quick start

```bash
# from a recorded step (the data's directory of run files)
awa-virtual-accelerator awa-data/2026_12_03_BAX_Centering_and_Phase --run centering_DYG1_20261203_180734 --step 0
# from a state file (no data needed), e.g. the notebooks'
awa-virtual-accelerator --state notebooks/states/zone1_centering.yaml
# the twin's design: every magnet at its design current, no calibration, the beam centred on every screen
awa-virtual-accelerator
```

It builds the twin (a minute or more), logs `serving N PVs over ['ca', 'pva']`, and serves until stopped (Ctrl-C).
Then, from Python:

```python
import epics
epics.caput("AWA:DO1:Ch01", 1)          # DYG2 in (awa_tools' YAML names every PV)
epics.caput("AWACamSw:NIFG:Source", 1)  # its camera (video number 1) on the frame grabber
frame = epics.caget("AWANIFG:ImgData")  # a 480 x 640 frame, as the machine's
```

## Command line

```bash
awa-virtual-accelerator [DATA [--run RUN] [--step N] | --state FILE.yaml] [--write-state FILE.yaml] [--fit FILE]
    [--particles N] [--threads N] [--smooth] [--yaml-dir DIR] [--twin-dir DIR] [--config FILE.yaml]
    [--set DEVICE=AMPS] [--field-maps-3d DIR] [--protocol ca|pva ...] [--seed N]
```

| Option | What it does |
|---|---|
| `DATA` | a directory of AWA's run files; the starting state is one of its steps |
| `--run RUN`, `--step N` | the run file and step (default `centering_DYG2_20261119_220145`, step 0) |
| `--state FILE.yaml` | start from a state file instead of data |
| `--write-state FILE.yaml` | write the starting state as a state file and exit without serving |
| `--fit FILE` | the trims' calibration: a JSON file or a name in `awa_twin_apps/fits/` (default the newest calibration of the data's delivery: 28 for 2026-12-03, 27 for 2026-11-19; none for the design) |
| `--config FILE.yaml` | the machine's behaviour, laid over `defaults.yaml` ("Machine behaviour") |
| `--set DEVICE=AMPS` | a magnet's starting setpoint, over the starting state and the configuration (repeatable) |
| `--particles N` | the twin's macroparticles (default 500; more is slower) |
| `--threads N` | RF-Track's threads (default 4) |
| `--smooth` | blur each frame's beam over the macroparticles' noise instead of binning it ("The camera") |
| `--field-maps-3d DIR` | AWA's 3D map of the gun (`utils/field_maps_3d.py`'s), provisional; default the 1D map |
| `--protocol ca pva` | the protocols served (default both) |
| `--yaml-dir DIR` | awa_tools' YAML (default our copy, `yaml/`; e.g. a newer awa_tools' `awa_tools/db/package_data/yaml`) |
| `--twin-dir DIR` | the twin's lattice directory (default the package's) |
| `--seed N` | the random seed for noise and jitter (default 0) |

## Starting states

The machine starts in one of three states; the configuration's `start.magnets` and then `--set` override its magnets.

- **A recorded step** (`DATA`, `--run`, `--step`): the step's magnets (those its file did not log carried from the
  day's earlier files), klystrons and charge, the camera's exposure from its frames, and the calibration of the data's
  delivery with the laser offset and gun tilt fitted for that step's run.
- **A state file** (`--state FILE.yaml`): every PV a client may set, by name, the ICT's charge in C, and optionally the
  calibration (`fit`: a file or a name in `fits/`), its launch (`launch`: whose laser offset and gun tilt) and the
  camera's exposure (`exposure`, else the defaults'). A PV left out is 0. `--write-state` writes one from any starting
  state, each PV commented with its device: written from a step, it starts the same machine without the data.
  `notebooks/states/` has two from 2026-12-03.
- **The twin's design** (neither): each magnet at the current that gives the twin's design (trims at 0, solenoids and
  quads at their design fields), the linacs on (`design.cavities` in `defaults.yaml`), the design charge, the laser on
  the cathode's centre and the gun straight, and no calibration (`--fit` adds one, its steering and misalignments as
  errors): the beam centred on every screen.

## What it serves

### AWA's PVs

Every PV of awa_tools' Zone1 and Zone2 YAML (our copy in `yaml/`, see `yaml/README.md`) and the frame grabber's, over
Channel Access and pvAccess, by the names AWA's tools use:

| Device | PVs | Behaviour |
|---|---|---|
| Magnets (solenoids, quads, trims, the EEX dipole) | `bctrl` setpoint, `bact` readback, `ctrl` READY | the output ramps to a new setpoint over its kind's settling time, and the readback reads the ramp, with noise and a trim's steady offset above; READY is "Not Ready" until settled; the beam takes the new setting once settled (the twin is too slow to follow the ramp) |
| Mirrors M1, M2 (`L:LR:m1`, `L:LR:m2`) | `mctrl` (`.VAL`), `mact` (`.RBV`), `ctrl` (`.MOVN`) | the readback moves at the mirror's speed, longer when it turns back (backlash); MOVN is 1 while moving. They do not move the beam yet |
| Screens' actuators (air) | the YAML's `yag` PV (`AWA:DO1:Ch00` DYG1 ...), 1 in, 0 out | in after 5 s, out after 2.5 s; nothing reads back where it is; every screen starts out |
| Frame grabber | `AWANIFG:ImgData` (the frame), `AWACamSw:NIFG:Source` (which camera), `AWANIFG:Start`, `AWANIFG:FreeRun` | a frame of the selected screen every 0.5 s ("The camera") |
| Drive laser | `Laser:Shutter:Ctrl`, 1 open, 0 closed | closed: no beam, no charge |
| ICT | `AWAVXI11ICT:Ch1` | the charge in C (`ict_unit: nC` for nC), with shot-to-shot jitter, while the shutter is open |
| Klystrons (G4/K1, K2, K3, K4) | `LLRF:K<n>:AmpRBV`, `LLRF:K<n>:PhSet` | an amplitude under the klystron's threshold turns its linacs off; nothing else acts on the beam yet |
| Every other PV in the YAML | as named | keeps what is written |

Each PV has its units (EGU) where they are known: A for magnets, C (or nC) for the ICT, deg for the LLRF phases, mm for the
IOC's positions. The LLRF amplitudes and the mirrors' positions have no units from AWA.

### The IOC's own PVs

Not on the machine, and not in awa_tools' YAML (`ioc.py`'s `DIAGNOSTIC_PVS` and `DISPLAY_IMAGE_PV`): they tell a client
what the twin is doing, and the truth to check a measurement against. A client writes none of them.

| PV | Meaning |
|---|---|
| `TWIN:BEAM:CURRENT` | 1 when the latest frame is of the magnets as they are now, 0 while the twin runs a new setting; a client waits on it before reading a frame (`va_demo.wait_for_beam()`; `va_demo.wait_for_twin()` makes awa_tools' frame reads wait) |
| `TWIN:FRAMES` | the number of frames published |
| `TWIN:BEAM:X_MM`, `TWIN:BEAM:Y_MM` | the beam's true centroid [mm] in the latest frame, as the screen shows it (the calibration's screen offset in, the shot's jitter not): to judge a client's measured centroid |
| `TWIN:CAMERA:BLOCKED` | the video number of a screen that is in before the selected one and stops its beam, -1 if none |
| `TWIN:CAMERA:IMAGE` | the frame as AWA's notebooks draw it (x across, y up), for a display that draws a buffer from its top (Phoebus) |

## The beam

The beam is the twin's: RF-Track from the cathode through zones 1 and 2 (and the EEX bend to EYG1), at the machine's
settings:

- **Trims:** each trim's output current times its kick per ampere from the calibration, plus the calibration's steady
  steering at each trim (an orbit error the twin's magnets do not explain: up to 0.54 T mm at DT6 in calibration 28).
  The planes and signs are AWA's: zone 1's XCZ/YCZ1001-1006 and DT9, DT10 and DT12 kick the plane their names do not,
  DT2's XCZ1002 kicks the other way (`../hints.yaml`). On the 2026-12-03 data calibration 28 places the beam within
  0.97, 0.43, 0.64, 0.54 and 0.90 mm rms on YAG1-YAG5 (`../fits/README.md`).
- **Solenoids and quads:** their readbacks, through `pv_map.settings()` (the linac solenoids at 2.7x their map,
  `hints.yaml` `linac_solenoids`; the quads' gradient from awa_tools' `counters_to_gradient` and `l_eff`).
- **The source:** the calibration's laser offset and gun tilt for the starting state's run; a round 1.875 mm rms
  laser spot and a 6 ps pulse; the starting state's charge (December at 1.8x the ICT's, `hints.yaml`).
- **Cavities:** each at its nominal field and phase; a klystron under its amplitude threshold turns its linacs off.
- **The EEX dipole:** bends 44.95 MeV/c by its 20 degrees, whatever DPZ2001's current (it is not calibrated).
- **Misalignments:** the calibration's fitted offsets (DQ1-DQ7) and the configuration's ("Errors for testing tools").
- Not modelled yet: the mirrors moving the laser spot, the klystrons' phases and amplitudes, the dipole's current.

### Speed

A new setting runs the twin from the cathode to the selected screen: at the default 500 macroparticles and 4 threads
about 3 s to YAG1, 5.5 s to YAG2, 8.5 s to YAG3 and 10 s to YAG4 or YAG5 (2026-12-18). Until it has run, frames show
the previous beam and `TWIN:BEAM:CURRENT` is 0; the machine's frames follow its magnets within one frame.

## The camera

The frame grabber shows the screen `AWACamSw:NIFG:Source` selects (its video number in the YAML), one frame every
`frame_period_s` (0.5 s):

- the twin's macroparticles at that screen, moved by the calibration's screen offset and by one shot's jitter
  (`jitter_mm`);
- seen by that camera (`synthetic_camera.camera()`: its pixel size and its turn, every camera at AWA's -90 degrees),
  binned as the twin viewer bins them (5-10 camera pixels), with the camera's noise in the same bins; `--smooth`
  instead blurs the macroparticles by Scott's rule (our choice, not AWA's camera: it widens the beam's rms by a few
  percent, 6% at 500 macroparticles);
- at the starting step's counts, level and noise (`synthetic_camera.exposure()`; without a step, the state file's or
  `defaults.yaml`'s `exposure`), clipped to the camera's 10 bits: a bright beam saturates, as on the machine;
- no beam with the shutter closed, the screen out, or a screen before it in (`TWIN:CAMERA:BLOCKED` says which; so
  does the log).

`AWANIFG:ImgData` is the machine's buffer: AWA's tools draw it 640 wide, its last row at the top
(`imshow(img.T, origin="lower")`), x across and y up (AWA's frame, the twin's since 2026-12-18).

## Machine behaviour

`defaults.yaml` holds the machine's behaviour, each value with its unit and source (AWA's notes for RadiaSoft, the
2026-11-19 data). `--config FILE.yaml` lays a file of only what changes over it; a key the defaults do not have, or a
value of the wrong form, is an error.

| Key | Default | Meaning |
|---|---|---|
| `settle_s` | solenoid 0.1, quad 1, dipole 1, trim 1 | seconds for a magnet's output to ramp to a new setpoint |
| `tolerance` | 0.001 | a device's tolerance where the YAML gives none; its readback's noise is a tenth of it |
| `trim_readback_offset_a` | [0.05, 0.1] | each trim's readback sits a steady amount above its output, drawn in this range [A] |
| `mirror_units_per_s` | 0.05 | a mirror's speed |
| `mirror_backlash_s` | 10 | the extra seconds when a mirror turns back |
| `screen_in_s`, `screen_out_s` | 5, 2.5 | an air actuator's seconds in and out |
| `frame_period_s` | 0.5 | seconds between frames |
| `jitter_mm` | YAG2-YAG5 from the data | the beam's shot-to-shot spread [mm, x and y] by screen |
| `charge_jitter` | 0.17 | the ICT's shot-to-shot spread, a fraction of the charge |
| `ict_unit` | C | the ICT's unit, C (AWA's PV) or nC; a state file holds C either way |
| `exposure` | level 84, noise 3.1, counts 1.85e6 | the camera's exposure where no data gives one |
| `design.cavities` | the klystrons on | the design machine's LLRF readings |
| `start.magnets` | none | starting setpoints by device, over the starting state |
| `misalignments` | none | elements moved and rotated ("Errors for testing tools") |

For example, a slower quad, no trim readback offset, a trim's starting current and a misaligned machine:

```yaml
settle_s: {quad: 3}
trim_readback_offset_a: [0, 0]
start:
  magnets: {XCZ1001: 0.3}
misalignments:
  DQ1: {dx_mm: 0.5, roll_mrad: 2}
  SolL1: {dy_mm: -0.3, pitch_mrad: 0.5}
```

## Errors for testing tools

On the machine nobody knows the true errors; here they are set, so a correction or calibration tool can be checked on
whether it finds them. `misalignments` moves and rotates any element of the twin but the gun:
`{element: {dx_mm, dy_mm, dz_mm, roll_mrad, pitch_mrad, yaw_mrad}}`, any left out 0. `dz_mm` is an error in the
drifts' lengths either side. Zone 1's elements turn about their entrance, zone 2's about their centre. They are laid
over the calibration's fitted offsets (an element in both takes the configuration's) and fixed when the IOC starts:
changing them needs a restart. `TWIN:BEAM:X_MM` and `TWIN:BEAM:Y_MM` give where the beam truly is.
`va_3_misaligned_quads.ipynb` is a worked example.

## A client on another machine

A client needs only the IOC's address:

- Channel Access (awa_tools, pyepics, Phoebus): `EPICS_CA_ADDR_LIST=<the IOC's address>`,
  `EPICS_CA_AUTO_ADDR_LIST=NO`, and `EPICS_CA_MAX_ARRAY_BYTES` of at least 10 MB for the frames;
- pvAccess (p4p, Phoebus's `pva://`): `EPICS_PVA_ADDR_LIST=<the IOC's address>`.

The IOC's firewall must pass UDP and TCP 5064 for Channel Access (or the port it was started on: start it with
`EPICS_CAS_SERVER_PORT=5084` and give the client `EPICS_CA_SERVER_PORT=5084`, as `va_remote.ipynb` does), or 5075-5076
for pvAccess.

Two things a client needs that the machine's notebooks do not:

- wait for the twin: it takes seconds to run a setting ("Speed"), so hold frame reads until `TWIN:BEAM:CURRENT` is 1
  (`va_demo.wait_for_twin()`);
- take a background (`va_demo.background()`, AWA's `take_background()` with the shutter closed): without one the
  camera's level over the YAG pulls awa_tools' centroid toward the YAG's centre, a 3.6 mm move reading as 1 mm.

## Phoebus display

`../../phoebus/virtual_accelerator.bob` is a to-scale drawing of zones 1 and 2. Its editors use AWA's PV names, so they
would work on the machine too; the camera's frame and the twin's status use the IOC's own PVs (`TWIN:CAMERA:IMAGE`,
`TWIN:BEAM:*`, `TWIN:FRAMES`, `TWIN:CAMERA:BLOCKED`), which the machine does not serve. Click an element for its editor: a magnet's setpoint, readback and READY; a trim's x and y; a linac's
klystron's amplitude and phase; a screen in or out and "Show on the camera". It shows the camera's frame (x across, y
up, in mm from the screen's centre), the laser's shutter, the ICT's charge, the mirrors, and the twin's status:
`TWIN:BEAM:CURRENT` (green when the frame is of the magnets now), `TWIN:FRAMES` and the true centroid. Fields show
their units; a screen that is in is coloured. With the IOC running:

```bash
<phoebus>/phoebus-product/phoebus.sh -settings phoebus/settings.ini -resource phoebus/virtual_accelerator.bob
```

`settings.ini` uses Channel Access, as AWA's beamline does: for an IOC on another machine set its `addr_list` and
`auto_addr_list` false, and `server_port` 5084 for the notebooks' IOCs; `pva` for pvAccess. The displays are made
from awa_tools' YAML, `pv_map` and the twin's layout by `python -m awa_twin_apps.va.phoebus`
(`tests/va_phoebus_test.py` fails until they are made again after a change).

## Demo notebooks

`notebooks/` has three that each start their own IOC (port 5084, this host only; `va_demo.py`) and one that connects to
an IOC started on another machine, each driving it with awa_tools as AWA's notebooks drive the machine:

| Notebook | What it shows |
|---|---|
| `va_1_start_and_look.ipynb` | start on a 2026-12-03 state; the magnets; a screen in, its frame, a trim stepped, the screen out |
| `va_2_errors_and_centering.ipynb` | 2026-12-03's centering start with random trims (and the calibration's own errors), then AWA's `center_beam_on_screen()` on DYG1-DYG5 as their notebook of that day |
| `va_3_misaligned_quads.ipynb` | QDZ2004-QDZ2007 moved off the axis, quad scans on DYG5, beam-based alignment of QDZ2004 with XCZ/YCZ2001 |
| `va_remote.ipynb` | the IOC started from the command line on one machine, the notebook on another: a screen in, a trim changed, the screen again (awa_tools alone, no `va_demo`) |

They run in awa_tools' environment: in an awa_tools checkout, `uv sync --extra tutorials`, then `.venv/bin/jupyter
lab` from `notebooks/` (or `.venv/bin/jupyter nbconvert --execute`). `awa-virtual-accelerator` comes from
`AWA_VA_COMMAND`, the PATH, or this checkout's `.venv`. They need no data: they start from `notebooks/states/`. Against
an IOC already running elsewhere (`EPICS_CAS_SERVER_PORT=5084 awa-virtual-accelerator --state
notebooks/states/zone1_centering.yaml --protocol ca` on another PC), export `EPICS_CA_ADDR_LIST=<its address>` and
`EPICS_CA_SERVER_PORT=5084` before starting Jupyter: `va_demo` keeps exported `EPICS_CA_*` settings, prints them on
import, and refuses to start its own, so skip the `VirtualAccelerator(...)` cell and `va.stop()`. The three take about
2, 15 and 10 minutes, `va_remote` under a minute once its IOC serves, on 4 or more cores. Their runs are saved with
their outputs, which GitHub and any notebook viewer show.

## Adding or changing a PV

1. The device: awa_tools' YAML (`yaml/Zone1.yaml`, `Zone2.yaml`; copy a newer awa_tools' in, `yaml/README.md`) names
   its PVs; `Machine._device()` in `ioc.py` reads each section (magnets, mirrors, screens, cavities, lasers, charges)
   and registers its PVs.
2. Its behaviour: a class like `_Supply` (magnets, mirrors) or `_Actuator` (screens), or a plain value (kept as
   written).
3. What it does to the beam: `Machine.knobs()` turns the PVs into the twin's knobs, through `pv_map` for magnets.
4. Its units: `Machine._units`.
5. A test in `tests/va_ioc_test.py`, and the Phoebus displays made again (`python -m awa_twin_apps.va.phoebus`).

## Tests

```bash
OPENBLAS_NUM_THREADS=1 pykern test tests/va_ioc_test.py tests/va_phoebus_test.py
```
