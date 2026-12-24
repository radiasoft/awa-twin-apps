"""A Channel Access and pvAccess IOC of the AWA beamline whose beam is the RF-Track twin's, to run AWA's own tools
against the twin.

The machine's behaviour (settling times, offsets, jitter, the starting state's overrides, misalignments) is
`defaults.yaml`'s, which `--config FILE` overlays (`load_config()`); the keys below are its.

The starting state is one of three (`main()`), each with the configuration's `start.magnets` and `--set` over it:

- a data step: DATA's run file `--run`'s step `--step` (`start()`);
- a state file, `--state FILE`: every PV's value (`read_state()`); `--write-state FILE` writes the starting state as
  one and exits, without serving (a data step's, to start there without the data);
- with neither, the twin's design: each magnet at the current that gives its design knob, the linacs on, the
  design charge (`design()`), and no calibration unless `--fit` gives one.

`Machine` (a lume `LUMEModel`) holds every PV of awa_tools' Zone1 and Zone2 YAML (our copy, `YAML_DIR`) and the frame grabber's
(`FRAME_GRABBER_PVS`), and lume-pva's `Runner` serves them over Channel Access and pvAccess (`serve()`, `PROTOCOLS`; `--protocol` for one);
`main()` builds the twin and starts both. A Channel Access client (awa_tools, its centering notebook) needs only the
IOC's address (`EPICS_CA_ADDR_LIST`) and room for a frame (`EPICS_CA_MAX_ARRAY_BYTES`, at least `MAX_ARRAY_BYTES`); a
pvAccess client (p4p, Phoebus's pva://) the address (`EPICS_PVA_ADDR_LIST`).

The machine:

- **Magnets and mirrors**, as AWA's notes for RadiaSoft describe them (`_Supply`):
  - a magnet's output ramps to a new setpoint `bctrl` over a while after it is written, by its kind (`settle_s`: a
    solenoid at once, a quad or a trim in about a second); its readback `bact` reads the ramp, with a noise of a tenth
    of the YAML's tolerance and, for a trim, a steady offset above its output (`trim_readback_offset_a`: "tend to
    overestimate"; the 2026-11-19 trims' readbacks sat 0.05-0.1 A off their setpoints); the beam takes the new
    setting once the output has settled (the twin, seconds a setting, cannot follow a ramp);
  - a mirror's `mact` ramps to `mctrl` at `mirror_units_per_s`, `mirror_backlash_s` longer when it turns back (it goes
    past and returns, to take up the backlash; the ramp spread over both);
  - a magnet's `ctrl` is its READY record (`READY`); a mirror's is MOVN.
- **The screens' actuators** (air): a YAG is in `screen_in_s` after it is pushed in and out `screen_out_s` after it is
  pulled; nothing reads back where it is (`_Actuator`).
- **The beam:** the twin's (`Beams`, around a `twin_process.Pool` of `awa_twin.Twin`), at the machine's state
  (`Machine.knobs()`):
  - each trim kicks with its output current times its kick per ampere from the calibration (`fit.load()`: by default
    the newest calibration of the data's delivery, `fit.for_data()`, as the twin viewer's; a state file's `fit`; none
    for the design, `pv_map.TRIM_T_MM_PER_A`), the laser's offset and the gun's tilt are the calibration's for the
    starting state's launch (`source`: a data step's launch group, `hints.launch_group()`, else its run; a state
    file's `launch`; none, nominal), and every trim has the calibration's steady steering added (`steering`);
  - the solenoids and quads are as `pv_map.settings()` maps a run file's;
  - a klystron whose amplitude is under its `off_below` has its linacs off;
  - the EEX dipole bends the hints' momentum (`hints.eex_p_mev()`; DPZ2001's current is not calibrated);
  - the charge is the starting state's;
  - every other knob is as the twin was built;
  - the elements misaligned by the calibration's fitted offsets (`fit.load()`'s `misalignments`) and the
    configuration's `misalignments` (`awa_twin.Twin`'s; an element's replaces the calibration's), if any: a machine
    with errors a client's correction or a calibration should find.
- **The frame grabber** (`AWANIFG:ImgData`) shows the screen that `AWACamSw:NIFG:Source` selects, one frame every
  `frame_period_s` (`Machine.capture()`):
  - the twin's macroparticles at that screen, moved by the fit's offset and by one shot's jitter (`jitter_mm`);
  - seen by `synthetic_camera.camera()` (its turn and pixel size), a histogram in the twin viewer's bins (`_bin_px()`:
    a whole number of its shown pixels, Scott's rule capping it), the camera's noise in the same bins, or, with
    `--smooth`, smoothed over the macroparticles' own noise, each pixel its own noise (a Gaussian of Scott's rule's
    width, `_smoothing_px()`: our choice, not AWA's camera's; it widens the beam's rms by a few percent, 6% at 500
    macroparticles);
  - at a data step's counts, level and noise (`synthetic_camera.exposure()`; without a data step, a state file's or
    the configuration's `exposure`), clipped to the camera's 10 bits;
  - no beam with the shutter closed, the screen out, or a screen before it in (`UPSTREAM_SCREENS`; which one,
    `TWIN:CAMERA:BLOCKED`, and the log says so).

  The frame grabber's buffer is AWA's. AWA's tools draw it `n_col` (640) wide, its last row at the top
  (`imshow(img.T, origin="lower")`), as `DISPLAY_IMAGE_PV` serves it for a display that draws a buffer from its top.

  A new setting takes the twin 3 s to YAG1, 10 s to YAG5 at the default 500 macroparticles and 4 threads (2026-12-18:
  it tracks from the cathode to the screen shown; `--particles`, longer with more). Until it
  has run, the frames show the latest beam the twin ran at the screen, so they lag the magnets by the twin's run,
  where the machine's lag by under a frame. `TWIN:BEAM:CURRENT`
  (`DIAGNOSTIC_PVS`) says which a frame is.
- **The ICT** (`AWAVXI11ICT:Ch1`): the charge in `ict_unit` (C, as AWA's; or nC, as their notes would like), with
  `charge_jitter`, while the shutter is open. A state file holds it in C whatever the unit served.
- **Every other PV** keeps what is written.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import collections
import datetime
import math
import pathlib
import threading
import time

import numpy
import scipy.ndimage
import yaml
from lume.model import LUMEModel
from lume.variables import EnumVariable, NDVariable, ScalarVariable
from pykern.pkdebug import pkdc, pkdlog, pkdp

from awa_twin_apps import beam_image, fit, hints, pv_map, synthetic_camera
from awa_twin_apps import twin as awa_twin
from awa_twin_apps.twin_viewer import server as twin_viewer

# awa_tools' YAML areas the IOC serves
AREAS = ("Zone1", "Zone2")
# the machine's behaviour, which a user's configuration overlays (`load_config()`)
DEFAULTS = pathlib.Path(__file__).resolve().parent / "defaults.yaml"
# The IOC's own PVs, not AWA's: the frames published; the beam's centroid [mm] in the last frame, as the screen
# shows it (the fit's offset in, the shot's jitter not), where the beam truly was, for a client to judge its reading;
# whether that beam is the magnets' outputs' at the frame's capture (1) or an earlier one's while the twin runs (0);
# and the video number of the screen in before the selected one that stops its beam (`UPSTREAM_SCREENS`), -1 if none
DIAGNOSTIC_PVS = {
    "blocked": "TWIN:CAMERA:BLOCKED",
    "current": "TWIN:BEAM:CURRENT",
    "frames": "TWIN:FRAMES",
    "x_mm": "TWIN:BEAM:X_MM",
    "y_mm": "TWIN:BEAM:Y_MM",
}
# the frame grabber's PVs besides its image (awa_tools' `AWAScreen._configure_frame_grabber()`)
FRAME_GRABBER_PVS = {
    "free_run": "AWANIFG:FreeRun",
    "source": "AWACamSw:NIFG:Source",
    "start": "AWANIFG:Start",
}
# the frame grabber's frame as AWA's tools draw it (awa_tools' notebooks' `imshow(img.T, origin="lower")`: `n_col` wide,
# the buffer's rows from the last), for a display that draws a buffer from its first row at the top (Phoebus's image
# widget); the twin's frame (`hints.yaml`, 2026-12-18): x across, y up
DISPLAY_IMAGE_PV = "TWIN:CAMERA:IMAGE"
# the data step the IOC starts at when `--run` is not given
DEFAULT_RUN = "centering_DYG2_20261119_220145"
# the most bytes a client must accept for a frame (640 x 480 4-byte integers, with room)
MAX_ARRAY_BYTES = 10000000
# the YAML's placeholder for a PV that is not known: not served (it never connects on the machine either)
# The protocols lume-pva serves the PVs over: Channel Access, pvAccess.
PROTOCOLS = ("ca", "pva")
PLACEHOLDER_PV = "XXXX"
# the ICT's units (`ict_unit`): a pC in each
ICT_UNITS = {"C": 1e-12, "nC": 1e-3}
# a state file's keys besides `pvs` (`read_state()`)
STATE_KEYS = ("exposure", "fit", "launch")
# a magnet's READY record (awa_tools' `AWAMagnet.ctrl_options()`)
READY = ("Not Ready", "Ready")
# how often [s] the IOC publishes the machine's state (readbacks, the latest frame)
UPDATE_S = 0.1
# the screens on the beam's path before each, by AWA's name: zone 1 and 2's straight line DYG1-DYG6, and EYG1 on the
# EEX branch, whose dipole is between DYG4 and DYG5 (`twin.EEX_FROM`). A YAG in the beam stops it for every screen after
# it: the crystal and its holder scatter the beam past a usable image (AWA inserts one screen at a time)
UPSTREAM_SCREENS = {
    "DYG1": (),
    "DYG2": ("DYG1",),
    "DYG3": ("DYG1", "DYG2"),
    "DYG4": ("DYG1", "DYG2", "DYG3"),
    "DYG5": ("DYG1", "DYG2", "DYG3", "DYG4"),
    "DYG6": ("DYG1", "DYG2", "DYG3", "DYG4", "DYG5"),
    "EYG1": ("DYG1", "DYG2", "DYG3", "DYG4"),
}
# awa_tools' YAML (Zone1.yaml, Zone2.yaml), copied here (`yaml/README.md`) so the IOC does not need awa_tools; `--yaml-dir`
# reads another (an awa_tools checkout's `awa_tools/db/package_data/yaml`)
YAML_DIR = pathlib.Path(__file__).resolve().parent / "yaml"
# The configuration's mappings that take any key (`load_config()`), each with an example of its values' form.
_OPEN = {"jitter_mm": [0.0, 0.0], "misalignments": {}, "start.magnets": 0.0}


class Beams:
    """The twin's beams by setting, run one at a time in the background.

    Args:
        twin: what runs the twin, `run(knobs, screen) -> awa_twin.Beam` (a `twin_process.Pool`)
    """

    def __init__(self, twin):
        self.runs = []
        self._cache = collections.OrderedDict()
        # the latest beam run at each screen
        self._latest = {}
        self._lock = threading.Lock()
        self._running = None
        self._twin = twin

    def __call__(self, knobs: dict, screen: str) -> tuple:
        """The beam at `screen` with the twin's `knobs` and True; while the twin is running it, the latest beam the
        twin ran at `screen` (None before its first) and False. The first call for a setting starts its run, unless
        another is running, which the next call after it ends starts."""
        k = (screen, tuple(sorted((n, round(v, 9)) for n, v in knobs.items())))
        with self._lock:
            if k in self._cache:
                self._cache.move_to_end(k)
                return self._cache[k], True
            if self._running is None:
                self._running = k
                threading.Thread(
                    target=self._run, args=(k, dict(knobs), screen), daemon=True
                ).start()
            return self._latest.get(screen), False

    def busy(self) -> bool:
        """Whether the twin is running a setting."""
        return self._running is not None

    def _run(self, key: tuple, knobs: dict, screen: str) -> None:
        t = time.monotonic()
        try:
            b = self._twin.run(knobs, screen)
        except (
            Exception
        ) as e:  # noqa: BLE001 the run's error is the machine's: a frame with no beam, and logged
            pkdlog("twin run failed at {}: {}", screen, e)
            b = awa_twin.Beam(x_mm=numpy.zeros(0), y_mm=numpy.zeros(0), charge_pc=0.0)
        with self._lock:
            self._cache[key] = b
            self._latest[screen] = b
            while len(self._cache) > awa_twin.MAX_CACHE:
                self._cache.popitem(last=False)
            self._running = None
            self.runs.append(
                {"screen": screen, "seconds": time.monotonic() - t, "knobs": knobs}
            )
        pkdlog(
            "twin ran {} in {:.1f} s ({} macroparticles there)",
            screen,
            time.monotonic() - t,
            b.x_mm.size,
        )


class Machine(LUMEModel):
    """The AWA beamline's PVs, the beam the twin's (see the module's docstring).

    Args:
        yaml_dir (pathlib.Path): awa_tools' YAML directory (`YAML_DIR`)
        beam (callable): `(knobs, twin screen) -> awa_twin.Beam`, or None while the twin is still running it (`Beams`)
        start (dict): the starting state, `start()`'s, `read_state()`'s or `design()`'s: magnets' currents by device,
            klystrons' amplitudes and phases, the charge, the camera's exposure, the calibration's launch (None:
            nominal), and PVs' values (`pvs`, a state file's)
        fit_values (dict): a fit (`fit.load()`): the trims' scales and the screens' offsets; None, `pv_map`'s scale and
            no offsets
        seed (int): the noise's
        config (dict): the machine's behaviour (`load_config()`'s; None, the defaults')
        smooth (bool): a frame's beam smoothed over the macroparticles' own noise (`_smoothing_px()`: it widens the
            beam's rms by a few percent); else a histogram in the twin viewer's bins (`_bin_px()`: 5-10 camera pixels)
    """

    def __init__(
        self,
        yaml_dir,
        beam,
        start: dict,
        fit_values: dict | None = None,
        seed: int = 0,
        config: dict | None = None,
        smooth: bool = False,
    ):
        self.frames = 0
        self._beam = beam
        self._config = config or load_config()
        self._fit = fit_values
        self._lock = threading.Lock()
        self._seed = seed
        self._smooth = smooth
        self._start = start
        self._stop = threading.Event()
        self._variables = {}
        self._yaml_dir = pathlib.Path(yaml_dir)
        # the starting state's source: the calibration's laser offset and gun tilt for its launch
        g = start.get("launch")
        self._source = ((fit_values or {}).get("source") or {}).get(g, {}) if g else {}
        if fit_values and g and not self._source:
            pkdlog(
                "{} has no launch for {}: the laser's offset and the gun's tilt nominal",
                fit_values.get("path", "the fit"),
                g,
            )
        self.reset()

    def capture(self) -> bool:
        """Capture a frame of the screen the frame grabber selects, as the camera does every `frame_period_s`: of the
        beam for the magnets' outputs now, or, while the twin runs that, of the latest beam it ran at the screen (the
        frame lags the magnets by the twin's run), or, before the twin's first beam there, of none (`TWIN:BEAM:CURRENT`
        0). False (and no frame) with no screen selected."""
        with self._lock:
            s = self._screens.get(self._values.get(FRAME_GRABBER_PVS["source"]))
            if s is None:
                return False
            u = next(
                (
                    v
                    for v, x in self._screens.items()
                    if x["name"] in UPSTREAM_SCREENS.get(s["name"], ())
                    and self._inserted(x["name"])
                ),
                -1.0,
            )
            if u != self._diagnostics["blocked"] and u >= 0:
                pkdlog(
                    "{} shows no beam: {} is in before it",
                    s["name"],
                    self._screens[u]["name"],
                )
            on = self._inserted(s["name"]) and self._shutter_open() and u < 0
            k = self.knobs() if on else None
        b, c = self._beam(k, s["twin"]) if on and s["twin"] else (None, True)
        if on and s["twin"] and b is None:
            # the twin has run no beam at this screen yet: a frame without one, not of the current setting, so a client
            # waiting on `TWIN:BEAM:CURRENT` waits (the camera does not stop: a client that does not wait reads it)
            c = False
        f, t = self._frame(s, b)
        with self._lock:
            self._images[s["image"]] = f
            # POSIT: `_frame()`'s buffer is n_row rows of n_col
            self._images[DISPLAY_IMAGE_PV] = f.reshape(s["n_row"], s["n_col"])[
                ::-1
            ].ravel()
            self.frames += 1
            self._diagnostics = {
                "blocked": u,
                "current": float(c),
                "frames": float(self.frames),
                "x_mm": t[0],
                "y_mm": t[1],
            }
        return True

    def devices(self) -> dict:
        """Each served PV's device in awa_tools' YAML: {PV: device name}."""
        return dict(self._devices)

    def get(self, names) -> dict:
        """`LUMEModel.get()` of `names`, any iterable of names: lume-pva's Runner (0.2.1.dev3) asks for
        `supported_variables` itself, a dict, which lume-base's `get()` refuses (it takes a list only).
        """
        return super().get(list(names))

    def knobs(self) -> dict:
        """The twin's knobs for the magnets' outputs now and the klystrons' amplitudes: {variable: value}."""
        k = {awa_twin.CHARGE_KNOB: self._start["charge_pc"], **self._source}
        for d, m in self._magnets.items():
            i = m.settled_output()
            if d in pv_map.RUN_TRIMS:
                k[pv_map.RUN_TRIMS[d]] = _trim_scale(self._fit, pv_map.RUN_TRIMS[d]) * i
            elif d in pv_map.RUN_SOLENOIDS:
                k[f"{pv_map.RUN_SOLENOIDS[d]}_current"] = pv_map.solenoid_current(
                    pv_map.RUN_SOLENOIDS[d], i
                )
            elif d in pv_map.RUN_QUADS:
                k[pv_map.RUN_QUADS[d]] = pv_map.quad_k1(d, i)
        for n, v in ((self._fit or {}).get("steering") or {}).items():
            k[n] = k.get(n, 0.0) + v
        k[awa_twin.EEX_KNOB] = hints.eex_p_mev()
        for d, pv in self._klystrons.items():
            # the linacs' klystrons only, as `pv_map.settings()`: the gun's (G4) is never taken as off
            if (
                d != "G4"
                and float(self._values.get(pv, 0.0)) < pv_map.KLYSTRONS[d]["off_below"]
            ):
                for n in pv_map.KLYSTRONS[d]["linacs"]:
                    k[f"{n}_P_actual"] = 0.0
        return {n: v for n, v in k.items() if n in awa_twin.KNOBS}

    def reset(self) -> None:
        """Back to the starting state: magnets settled at its currents, the shutter open, the screens out, the frame
        grabber on no screen, except as its PVs' values (a state file's) have them.

        Raises:
            ValueError: the starting state sets a PV the machine does not serve, or one a client cannot set
        """
        with self._lock:
            self._rng = numpy.random.default_rng(self._seed)
            self._diagnostics = {
                "blocked": -1.0,
                "current": 0.0,
                "frames": 0.0,
                "x_mm": math.nan,
                "y_mm": math.nan,
            }
            self._actuators = {}
            self._devices = {}
            self._images = {}
            self._klystrons = {}
            self._magnets = {}
            self._pvs = {}
            self._screens = {}
            # the PVs' units (EGU), where known: the LLRF's amplitude and the mirrors' positions have none from AWA
            self._units = {
                p: "mm" for k, p in DIAGNOSTIC_PVS.items() if k.endswith("_mm")
            }
            self._shutter = {"pv": None, "open": 1, "closed": 0}
            self._values = {v: 0.0 for v in FRAME_GRABBER_PVS.values()}
            self._values[FRAME_GRABBER_PVS["source"]] = -1.0
            self._pvs.update({p: ("diagnostic", k) for k, p in DIAGNOSTIC_PVS.items()})
            for a in AREAS:
                for section, devices in yaml.safe_load(
                    (self._yaml_dir / f"{a}.yaml").read_text()
                ).items():
                    for n, d in (devices or {}).items():
                        self._device(section, n, d)
            if self._shutter["pv"] is not None:
                self._values[self._shutter["pv"]] = self._shutter["open"]
            self._start_values(self._start.get("pvs") or {})
            if not self._variables:
                self._variables = self._build_variables()

    def start(self) -> None:
        """Start the camera: a frame every `frame_period_s`."""
        threading.Thread(target=self._camera, daemon=True).start()

    def state(self) -> dict:
        """The machine as a state file (`read_state()`) holds it: {fit (the calibration, its name if one of
        `fit.CALIBRATIONS`; None, none), launch, exposure (the starting state's), pvs (every magnet's and mirror's
        setpoint, every other PV a client may set but the frame grabber's, and the ICT's charge without its jitter, at
        their values now: {PV: value})}."""
        f = (
            pathlib.Path(self._fit["path"])
            if self._fit and self._fit.get("path")
            else None
        )
        with self._lock:
            r = {p: s.target for p, (k, s) in self._pvs.items() if k == "setpoint"}
            r.update(
                {
                    p: float(v)
                    for p, v in self._values.items()
                    if p not in FRAME_GRABBER_PVS.values()
                }
            )
            r[pv_map.CHARGE_PV] = self._start["charge_pc"] / pv_map.CHARGE_PC_PER_UNIT
        return {
            "fit": (
                None
                if f is None
                else (
                    f.name
                    if f.parent.resolve() == fit.CALIBRATIONS.resolve()
                    else str(f)
                )
            ),
            "launch": self._start.get("launch"),
            "exposure": {k: float(v) for k, v in self._start["exposure"].items()},
            "pvs": dict(sorted(r.items())),
        }

    def stop(self) -> None:
        """Stop the camera."""
        self._stop.set()

    @property
    def supported_variables(self) -> dict:
        return self._variables

    def _build_variables(self) -> dict:
        r = {}
        for pv, (kind, _) in self._pvs.items():
            if kind == "image":
                # the display's frame any screen's (`DISPLAY_IMAGE_PV`)
                s = next(
                    x
                    for x in self._screens.values()
                    if x["image"] == pv or pv == DISPLAY_IMAGE_PV
                )
                n = s["n_col"] * s["n_row"]
                r[pv] = NDVariable(
                    name=pv,
                    shape=(n,),
                    dtype=numpy.int32,
                    default_value=numpy.zeros(n, numpy.int32),
                    read_only=True,
                )
            elif kind == "ready":
                r[pv] = EnumVariable(
                    name=pv, options=list(READY), default_value=READY[1], read_only=True
                )
            else:
                r[pv] = ScalarVariable(
                    name=pv,
                    default_value=0.0,
                    read_only=kind in ("readback", "moving", "charge", "diagnostic"),
                    unit=self._units.get(pv),
                )
        for pv in self._values:
            if pv not in r:
                r[pv] = ScalarVariable(
                    name=pv,
                    default_value=0.0,
                    read_only=False,
                    unit=self._units.get(pv),
                )
        return r

    def _camera(self) -> None:
        n = time.monotonic()
        while not self._stop.is_set():
            n += self._config["frame_period_s"]
            self._stop.wait(max(0.0, n - time.monotonic()))
            try:
                self.capture()
            except (
                Exception
            ) as e:  # noqa: BLE001 the camera keeps running, as the machine's does
                pkdlog("capture failed: {}", e)

    def _device(self, section: str, name: str, device: dict) -> None:
        pvs = {
            r: p
            for r, p in (
                (device.get("controls_information") or {}).get("PVs") or {}
            ).items()
            if p and p != PLACEHOLDER_PV
        }
        m = device.get("metadata") or {}
        self._devices.update({p: name for p in pvs.values()})
        if section in ("magnets", "mirrors"):
            # a state file's setpoint, under the starting state's current by device (the overrides, a data step's)
            v = (self._start.get("pvs") or {}).get(
                pvs.get("bctrl" if section == "magnets" else "mctrl"), 0.0
            )
            if section == "magnets":
                v = self._start["magnets"].get(name, v)
            kind = _magnet_kind(name) if section == "magnets" else None
            c = self._config
            s = _Supply(
                v,
                m.get("b_tolerance" if section == "magnets" else "m_tolerance")
                or c["tolerance"],
                self._rng,
                None if section == "magnets" else c["mirror_units_per_s"],
                c["settle_s"].get(kind, c["settle_s"]["trim"]),
                (
                    self._rng.uniform(*c["trim_readback_offset_a"])
                    if kind == "trim"
                    else 0.0
                ),
                c["mirror_backlash_s"],
            )
            if section == "magnets":
                self._magnets[name] = s
            for r, p in pvs.items():
                k = {
                    "bctrl": "setpoint",
                    "mctrl": "setpoint",
                    "bact": "readback",
                    "mact": "readback",
                }.get(r)
                self._pvs[p] = (k or ("ready" if section == "magnets" else "moving"), s)
                if k and section == "magnets":
                    self._units[p] = "A"
        elif section == "screens":
            if "image" not in pvs:
                return
            c = m.get("center") or [m["n_col"] / 2, m["n_row"] / 2]
            t = pv_map.RUN_SCREENS.get(name)
            self._screens[float(m.get("video_number", -2))] = {
                "name": name,
                "image": pvs["image"],
                "yag": pvs.get("yag"),
                "n_col": int(m["n_col"]),
                "n_row": int(m["n_row"]),
                # POSIT: the frame as awa_tools reads it, img[x, y] of (n_col, n_row), is the run files' frame
                # (scans._read_entry()), the YAML's center its (first, second) index; `synthetic_camera.camera()`
                # turns the twin's (x, y), AWA's, onto it (`hints.yaml` cameras: x along n_col, y along n_row)
                "camera": synthetic_camera.camera(
                    {
                        "screen_name": name,
                        "center": (float(c[0]), float(c[1])),
                        "radius": float(m.get("radius") or 0.0),
                        # a back-mounted screen's pixels are smaller than the YAML's (`beam_image.resolution()`)
                        "resolution": beam_image.resolution(
                            {"screen_name": name, "resolution": float(m["resolution"])}
                        ),
                    }
                ),
                # the twin's screen, None for one it does not have (no beam on it)
                "twin": t,
            }
            for i in pvs["image"], DISPLAY_IMAGE_PV:
                self._pvs[i] = ("image", None)
                self._images.setdefault(
                    i, numpy.zeros(int(m["n_col"]) * int(m["n_row"]), numpy.int32)
                )
            if pvs.get("yag"):
                self._values.setdefault(pvs["yag"], 0.0)
                self._actuators[pvs["yag"]] = _Actuator(
                    self._config["screen_in_s"], self._config["screen_out_s"]
                )
        elif section == "lasers" and "shutter" in pvs:
            self._shutter = {
                "pv": pvs["shutter"],
                "open": m.get("shutter_open", 1),
                "closed": m.get("shutter_closed", 0),
            }
        elif section == "charges":
            for p in pvs.values():
                self._pvs[p] = ("charge", None)
                self._units[p] = self._config["ict_unit"]
        else:
            if section == "cavities":
                if name in pv_map.KLYSTRONS and "amplitude" in pvs:
                    self._klystrons[name] = pvs["amplitude"]
                if "phase" in pvs:
                    self._units[pvs["phase"]] = "deg"
                for r in ("amplitude", "phase"):
                    if r in pvs:
                        self._values[pvs[r]] = float(
                            self._start["cavities"].get(name, {}).get(r, 0.0)
                        )
            for p in pvs.values():
                self._values.setdefault(p, 0.0)

    def _frame(self, screen: dict, beam: awa_twin.Beam | None) -> tuple:
        """`screen`'s frame of `beam` (None: no beam), as the frame grabber's flat buffer (awa_tools' img[x, y] is
        `flat.reshape(n_row, n_col).T`), and the beam's centroid [mm] on the screen without the shot's jitter (NaN
        without a beam)."""
        e = self._start["exposure"]
        n = (screen["n_col"], screen["n_row"])
        on = beam is not None and beam.x_mm.size > 0
        # the camera's grain: the twin viewer's bins (`_bin_px()`), the noise too; each pixel its own when smoothed
        b = (
            1
            if self._smooth
            else _bin_px(beam if on else None, n, screen["camera"]["resolution"])
        )
        g = self._rng.standard_normal(tuple(-(-x // b) for x in n))
        im = (
            e["level"]
            + e["noise"]
            * numpy.repeat(numpy.repeat(g, b, axis=0), b, axis=1)[: n[0], : n[1]]
        )
        t = (math.nan, math.nan)
        if on:
            o = ((self._fit or {}).get("offsets") or {}).get(screen["twin"]) or {
                "x": 0.0,
                "y": 0.0,
            }
            j = self._rng.normal(
                0.0, self._config["jitter_mm"].get(screen["twin"], (0.0, 0.0))
            )
            t = (float(beam.x_mm.mean() + o["x"]), float(beam.y_mm.mean() + o["y"]))
            r, c = synthetic_camera.to_pixels(
                screen["camera"], beam.x_mm + o["x"] + j[0], beam.y_mm + o["y"] + j[1]
            )
            h = numpy.histogram2d(
                r,
                c,
                bins=(
                    numpy.arange(screen["n_col"] + 1) - 0.5,
                    numpy.arange(screen["n_row"] + 1) - 0.5,
                ),
            )[0]
            h = (
                scipy.ndimage.gaussian_filter(
                    h, _smoothing_px(beam, screen["camera"]["resolution"])
                )
                if self._smooth
                else _binned(h, b)
            )
            im += h * (
                e["counts"] * beam.charge_pc / self._start["charge_pc"] / beam.x_mm.size
            )
        return (
            numpy.clip(numpy.rint(im), 0, synthetic_camera.CLIP_COUNTS)
            .astype(numpy.int32)
            .T.ravel(),
            t,
        )

    def _get(self, names: list) -> dict:
        r = {}
        with self._lock:
            for n in names:
                k, s = self._pvs.get(n, (None, None))
                if k == "setpoint":
                    r[n] = s.target
                elif k == "readback":
                    r[n] = s.readback()
                elif k == "ready":
                    r[n] = READY[int(s.ready())]
                elif k == "moving":
                    r[n] = float(not s.ready())
                elif k == "image":
                    r[n] = self._images[n]
                elif k == "diagnostic":
                    r[n] = self._diagnostics[s]
                elif k == "charge":
                    j = self._config["charge_jitter"]
                    r[n] = (
                        self._start["charge_pc"]
                        * ICT_UNITS[self._config["ict_unit"]]
                        * self._rng.uniform(1 - j, 1 + j)
                        if self._shutter_open()
                        else 0.0
                    )
                else:
                    r[n] = self._values.get(n, 0.0)
        return r

    def _inserted(self, name: str) -> bool:
        """Whether the screen `name` (AWA's) has its YAG in the beam now; False for one the YAML has no actuator for."""
        y = next((s["yag"] for s in self._screens.values() if s["name"] == name), None)
        return y in self._actuators and self._actuators[y].inserted()

    def _set(self, values: dict) -> None:
        with self._lock:
            for n, v in values.items():
                k, s = self._pvs.get(n, (None, None))
                if k == "setpoint":
                    s.set(v)
                elif k is None:
                    self._values[n] = float(v)
                    if n in self._actuators:
                        self._actuators[n].set(v)

    def _shutter_open(self) -> bool:
        return (
            self._shutter["pv"] is None
            or self._values.get(self._shutter["pv"]) != self._shutter["closed"]
        )

    def _start_values(self, pvs: dict) -> None:
        """The starting state's values of the PVs that are not a magnet's or mirror's setpoint (`_device()` starts
        those) nor the ICT's (its charge): a YAG put in is in at once.

        Raises:
            ValueError: a PV the machine does not serve, or one a client cannot set
        """
        for p, v in pvs.items():
            k = self._pvs.get(p, (None,))[0]
            if k in ("setpoint", "charge"):
                continue
            if k is not None or p not in self._values:
                raise ValueError(
                    f"{p}: "
                    + (
                        "not a PV of the machine"
                        if k is None
                        else f"a {k}, not set by a client"
                    )
                )
            self._values[p] = float(v)
            if p in self._actuators:
                self._actuators[p].set(v)
                self._actuators[p].t0 = -math.inf


def design(
    defaults: dict, fit_values: dict | None = None, config: dict | None = None
) -> dict:
    """The starting state of the twin at its design, `defaults` (`awa_twin.Twin.defaults()`'s): each magnet at the
    current that gives its design knob (a trim's kick over its kick per ampere, `fit_values`' as `Machine` takes it; a
    solenoid's current over `pv_map.solenoid_scale()`; a quad's K1 over `pv_map.quad_k1()` per unit), the klystrons as
    `config`'s `design` (every linac on), the design charge, `config`'s exposure, and no launch (the laser's offset and
    the gun's tilt nominal). A calibration's steady steering and misalignments are its errors, added to the design.
    """
    c = config or load_config()
    m = {
        d: defaults[k] / _trim_scale(fit_values, k) for d, k in pv_map.RUN_TRIMS.items()
    }
    m.update(
        {
            d: defaults[f"{k}_current"] / pv_map.solenoid_scale(k)
            for d, k in pv_map.RUN_SOLENOIDS.items()
        }
    )
    m.update(
        {d: defaults[k] / pv_map.quad_k1(d, 1.0) for d, k in pv_map.RUN_QUADS.items()}
    )
    return {
        "magnets": m,
        "cavities": {k: dict(v) for k, v in c["design"]["cavities"].items()},
        "charge_pc": float(defaults[awa_twin.CHARGE_KNOB]),
        "exposure": dict(c["exposure"]),
        "launch": None,
    }


def load_config(path=None) -> dict:
    """The machine's behaviour: `DEFAULTS` with the YAML file at `path` (None: none) overlaid on it. A mapping in the
    file overlays the defaults' key by key; a value replaces the default's. The open mappings (`_OPEN`: jitter by
    screen, the starting magnets, the misalignments) take any key.

    Raises:
        KeyError: a key the defaults do not have
        ValueError: a value not of the default's form (a number, a list of so many numbers, a mapping, a name), or an
            `ict_unit` not one of `ICT_UNITS`
    """
    r = yaml.safe_load(DEFAULTS.read_text())
    if path is not None:
        _overlay(r, yaml.safe_load(pathlib.Path(path).read_text()) or {}, "")
    if r["ict_unit"] not in ICT_UNITS:
        raise ValueError(
            f"ict_unit: {r['ict_unit']!r} is not one of {sorted(ICT_UNITS)}"
        )
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "data",
        nargs="?",
        type=pathlib.Path,
        help="the directory of the run files, the starting state's (none, and no --state: the twin's design)",
    )
    p.add_argument(
        "--config",
        type=pathlib.Path,
        help=f"a YAML file of the machine's behaviour, overlaid on {DEFAULTS.name} (give only what changes)",
    )
    p.add_argument(
        "--field-maps-3d",
        type=pathlib.Path,
        help="a directory of 3D field maps (utils/field_maps_3d.py's): the gun from AWA's 3D map (default the 1D map)",
    )
    p.add_argument(
        "--fit",
        help="a calibration or `trim_fit` JSON file, or a calibration's name in fits/ (default the newest calibration "
        + "of the data's delivery, fit.for_data(); a state file's; none for the design)",
    )
    p.add_argument(
        "--particles",
        type=int,
        default=500,
        help="the twin's macroparticles (default %(default)s)",
    )
    p.add_argument(
        "--protocol",
        nargs="+",
        choices=PROTOCOLS,
        default=list(PROTOCOLS),
        help="the protocols the PVs are served over: ca (Channel Access), pva (pvAccess) (default both, as "
        + "lume-rftrack's twin serves them)",
    )
    p.add_argument(
        "--run",
        help=f"the run file in DATA whose step is the starting state (default {DEFAULT_RUN})",
    )
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="DEVICE=AMPS",
        help="a magnet's starting setpoint in place of the starting state's and the configuration's (e.g. "
        + "XCZ1001=0.3); may be repeated",
    )
    p.add_argument(
        "--smooth",
        action="store_true",
        help="smooth each frame's beam over the macroparticles' own noise (Scott's rule; it widens the beam's rms by "
        + "a few percent); default a histogram in the twin viewer's bins",
    )
    p.add_argument(
        "--state",
        type=pathlib.Path,
        help="a state file, every PV's starting value (read_state(); --write-state writes one), in place of DATA",
    )
    p.add_argument(
        "--step",
        type=int,
        default=0,
        help="the starting step's index in --run (default %(default)s)",
    )
    p.add_argument(
        "--threads",
        type=int,
        default=4,
        help="RF-Track's threads (default %(default)s)",
    )
    p.add_argument(
        "--twin-dir",
        type=pathlib.Path,
        help=f"the AWA twin's twin/ directory (default {awa_twin.TWIN_DIR})",
    )
    p.add_argument(
        "--write-state",
        type=pathlib.Path,
        metavar="FILE",
        help="write the starting state to FILE as a state file and exit, without serving",
    )
    p.add_argument(
        "--yaml-dir",
        type=pathlib.Path,
        default=YAML_DIR,
        help="awa_tools' YAML directory, its Zone1.yaml and Zone2.yaml (default our copy, %(default)s)",
    )
    a = p.parse_args()
    if a.data and a.state:
        p.error("DATA or --state, not both")
    if not a.data and (a.run or a.step):
        p.error("--run and --step are DATA's")
    c = load_config(a.config)
    if a.data:
        pkdlog("starting state: {} step {}", a.run or DEFAULT_RUN, a.step)
        s = start(a.data, a.run or DEFAULT_RUN, a.step)
        f = a.fit or fit.for_data(a.data)
    elif a.state:
        pkdlog("starting state: {}", a.state)
        s = read_state(a.state, c)
        f = a.fit or s["fit"]
    else:
        pkdlog("starting state: the twin's design")
        s, f = None, a.fit
    if f and not pathlib.Path(f).exists():
        # a calibration's name
        f = fit.CALIBRATIONS / f
    f = fit.load(f) if f else None
    pkdlog("calibration: {}", f["path"] if f else "none")
    # the twin is not needed to write a data step's or a state file's state
    t = None if a.write_state and s else _pool(a, f, c)
    if s is None:
        s = design(t.defaults(), f, c)
    s["magnets"].update(c["start"]["magnets"])
    for x in a.set:
        d, v = x.split("=", 1)
        s["magnets"][d] = float(v)
    m = Machine(
        a.yaml_dir,
        Beams(t) if t else None,
        s,
        fit_values=f,
        seed=a.seed,
        config=c,
        smooth=a.smooth,
    )
    if a.write_state:
        write_state(a.write_state, m)
        pkdlog("wrote {}", a.write_state)
        if t:
            t.close()
        return
    serve(m, a.protocol)


def read_state(path, config: dict | None = None) -> dict:
    """The starting state in the state file `path` (YAML, `write_state()`'s or a user's): `pvs`, {PV: value}, every
    magnet's and mirror's setpoint and any other PV a client may set (one left out is 0, as a magnet no data step
    logged), and the ICT's (`pv_map.CHARGE_PV`), the charge in C; and, optionally, `fit` (the calibration, a path or a
    name in `fit.CALIBRATIONS`), `launch` (the calibration's launch: the laser's offset and the gun's tilt), `exposure`
    (the camera's, else `config`'s).

    Raises:
        KeyError: a key not of a state file
        ValueError: no charge, or none
    """
    d = yaml.safe_load(pathlib.Path(path).read_text()) or {}
    x = set(d) - {"pvs", *STATE_KEYS}
    if x:
        raise KeyError(
            f"{path}: not keys of a state file: {sorted(x)} (pvs, {', '.join(STATE_KEYS)})"
        )
    v = {str(k): float(x) for k, x in (d.get("pvs") or {}).items()}
    if v.get(pv_map.CHARGE_PV, 0.0) <= 0.0:
        raise ValueError(f"{path}: no charge ({pv_map.CHARGE_PV} [C])")
    return {
        "magnets": {},
        "cavities": {},
        "charge_pc": v[pv_map.CHARGE_PV] * pv_map.CHARGE_PC_PER_UNIT,
        "exposure": dict(d.get("exposure") or (config or load_config())["exposure"]),
        "fit": d.get("fit"),
        "launch": d.get("launch"),
        "pvs": v,
    }


def serve(machine: Machine, protocols=PROTOCOLS) -> None:
    """Serve `machine`'s PVs over `protocols` (lume-pva's `Runner`: "ca", Channel Access, and "pva", pvAccess) and run
    its camera, until interrupted."""
    from lume_pva.runner import Runner

    c = Runner.generate_config(machine)
    c["protocol"] = list(protocols)
    c["max_array_bytes"] = str(MAX_ARRAY_BYTES)
    # no batching window: the Runner polls its queue through it, which holds the CPU (and Python's lock, slowing the
    # Channel Access thread) for all of every cycle; `_tick()` paces the cycles
    c["update_rate"] = 0
    r = Runner(model=machine, config=c)
    machine.start()

    def _tick():
        while True:
            # POSIT: lume-pva's Runner publishes the model's outputs only after a batch of writes; an empty batch
            # (as its own first, in `Runner.__init__`) publishes the readbacks and the latest frame
            r._enqueue({})
            time.sleep(UPDATE_S)

    threading.Thread(target=_tick, daemon=True).start()
    pkdlog("serving {} PVs over {}", len(machine.supported_variables), protocols)
    r.run()


def start(data, run: str, index: int) -> dict:
    """The starting state from step `index` of run file `run` in `data`: {magnets: {device: setpoint [A]}, cavities:
    {klystron: {amplitude, phase}}, charge_pc (`pv_map.settings()`'s), exposure (the camera of the first step from it
    with a beam: `_exposure()`), launch (the calibration's for the step: its launch group, `hints.launch_group()`, else
    `run`)}. A magnet the step did not log (a centering run logs only the trims it moves) is at
    its value at the latest step before it in any of `data`'s files, as the twin viewer carries it
    (`Viewer._carry()`); one never logged before it, at 0."""
    from awa_twin_apps import scans

    s = scans.datasets(pathlib.Path(data))
    step = s[run][index]
    d = scans.read(step)
    m, c = _magnets(d), {}
    for k, v in _carried(s, step.time).items():
        m.setdefault(k, v)
    for k, v in d.readbacks.items():
        p = k.split("/")
        if len(p) == 3 and p[0] == "cavities" and p[2] in ("amplitude", "phase"):
            c.setdefault(p[1], {})[p[2]] = float(numpy.mean(v))
    return {
        "launch": hints.launch_group(datetime.datetime.fromtimestamp(step.time)) or run,
        "magnets": m,
        "cavities": c,
        "charge_pc": float(pv_map.settings(d).get(awa_twin.CHARGE_KNOB, 1000.0)),
        "exposure": _exposure(s[run][index:]),
    }


def write_state(path, machine: Machine) -> None:
    """Write `machine`'s state now (`Machine.state()`) to `path` as a state file (`read_state()`), each PV with its
    device's name."""
    s = machine.state()
    n = machine.devices()
    pathlib.Path(path).write_text(
        "# awa-virtual-accelerator's starting state (--state): every PV a client may set, the ICT's charge [C], and the\n"
        + "# calibration, its launch and the camera's exposure\n"
        + yaml.safe_dump({k: v for k, v in s.items() if k != "pvs"}, sort_keys=False)
        + "pvs:\n"
        + "".join(
            "  "
            + yaml.safe_dump({p: v}).rstrip("\n")
            + (f"  # {n[p]}" if p in n else "")
            + "\n"
            for p, v in s["pvs"].items()
        )
    )


class _Actuator:
    """A screen's air actuator: the YAG is in `in_s` [s] after it is pushed in (1) and out `out_s` after it is pulled
    (0); nothing reads back where it is. It starts out."""

    def __init__(self, in_s: float, out_s: float):
        self.target = 0.0
        self.t0 = -math.inf
        self._in_s = in_s
        self._out_s = out_s

    def inserted(self) -> bool:
        """Whether the YAG is in the beam now."""
        t = time.monotonic() - self.t0
        return t >= self._in_s if self.target == 1 else t < self._out_s

    def set(self, value) -> None:
        v = float(value)
        if v != self.target:
            self.target, self.t0 = v, time.monotonic()


class _Supply:
    """A magnet's power supply or a mirror's motor: its output ramps to a new setpoint over `settle_s` after it is
    written (a mirror at `speed`, `backlash_s` longer when it turns back), its readback `offset` above its output with
    a noise of a tenth of its `tolerance`."""

    def __init__(
        self,
        value: float,
        tolerance: float,
        rng,
        speed: float | None = None,
        settle_s: float = 1.0,
        offset: float = 0.0,
        backlash_s: float = 0.0,
    ):
        self.previous = self.target = float(value)
        self._backlash_s = backlash_s
        self.settle = 0.0
        self.t0 = time.monotonic()
        self._direction = 0.0
        self._offset = offset
        self._rng = rng
        self._settle_s = settle_s
        self._speed = speed
        self._tolerance = tolerance

    def output(self) -> float:
        """What the device puts out now: on a straight line from the old value to the new over its settle time."""
        t = time.monotonic() - self.t0
        if t >= self.settle:
            return self.target
        return self.previous + (self.target - self.previous) * t / self.settle

    def readback(self) -> float:
        return float(
            self.output() + self._offset + self._rng.normal(0.0, self._tolerance / 10)
        )

    def ready(self) -> bool:
        return abs(self.readback() - self.target) < self._tolerance

    def set(self, value) -> None:
        v = float(value)
        if v == self.target:
            # awa_tools writes the setpoint again while it waits: that does not start the clock again
            return
        self.previous, self.target, self.t0 = self.output(), v, time.monotonic()
        d = math.copysign(1.0, v - self.previous)
        self.settle = (
            abs(v - self.previous) / self._speed if self._speed else self._settle_s
        )
        if self._speed and self._direction and d != self._direction:
            self.settle += self._backlash_s
        self._direction = d

    def settled_output(self) -> float:
        """The output as the beam takes it: the old value until the output has settled at the new (the twin, seconds
        a setting, cannot follow a ramp: each value on it would be a run)."""
        return (
            self.target if time.monotonic() - self.t0 >= self.settle else self.previous
        )


def _bin_px(beam: awa_twin.Beam | None, shape: tuple, resolution: float) -> int:
    """A side [camera pixels] of a frame's bin, the twin viewer's twin image's: a whole number of the viewer's shown
    pixels (the frame block-averaged to `twin_viewer.MAX_IMAGE_SIDE` a side), its standard twin's `BIN_PIXELS` of them
    at most, Scott's rule capping it for `beam` (`awa_twin.histogram_bin()`; no beam, the most).
    """
    k = max(1, math.ceil(max(shape) / twin_viewer.MAX_IMAGE_SIDE))
    m = twin_viewer.BIN_PIXELS["standard"]
    return k * (m if beam is None else awa_twin.histogram_bin(beam, resolution * k, m))


def _binned(h: numpy.ndarray, b: int) -> numpy.ndarray:
    """The histogram `h` (counts per pixel) in bins of `b` pixels a side, from its first pixel, each bin's counts spread
    evenly over its pixels in the frame (a bin at the edge over fewer)."""

    def blocks(a):
        p = numpy.zeros(tuple(-(-n // b) * b for n in a.shape))
        p[: a.shape[0], : a.shape[1]] = a
        return p.reshape(p.shape[0] // b, b, p.shape[1] // b, b).sum(axis=(1, 3))

    s = blocks(h) / blocks(numpy.ones_like(h))
    return numpy.repeat(numpy.repeat(s, b, axis=0), b, axis=1)[
        : h.shape[0], : h.shape[1]
    ]


def _carried(datasets: dict, time: float) -> dict:
    """Each magnet's value at the latest step before `time` that logged it, of every step of `datasets`
    (`scans.datasets()`'s): {device: setpoint [A]}."""
    from awa_twin_apps import scans

    h = {}
    for steps in datasets.values():
        for s in steps:
            if s.time < time:
                for k, v in _magnets(scans.read(s)).items():
                    h.setdefault(k, []).append((s.time, v))
    return {k: max(v)[1] for k, v in h.items()}


def _exposure(steps: list) -> dict:
    """The camera (`synthetic_camera.exposure()`) of the one of `steps` with a level and noise (a beam filling the
    screen leaves no pixel to take them from: NaN) whose beam's counts are nearest the median of all the steps' with a
    beam: a step's counts vary (2026-11-19 20:17: 0.05-14 million, a background holding the beam taking some away).

    Raises:
        ValueError: none has
    """
    from awa_twin_apps import beam_image

    r = []
    for s in steps:
        d = beam_image.read_step(s)
        m = synthetic_camera.measure(d)
        if m is not None:
            r.append(
                synthetic_camera.exposure(
                    d, m, beam_image.screen_mask(d.images.shape[1:], d.metadata)
                )
            )
    c = [e for e in r if all(math.isfinite(v) for v in e.values())]
    if not c:
        raise ValueError(
            "no step with a beam and a level to take the camera's exposure from"
        )
    m = float(numpy.median([e["counts"] for e in r]))
    return min(c, key=lambda e: abs(e["counts"] - m))


def _magnet_kind(name: str) -> str:
    """A magnet's kind for its settling (`settle_s`): solenoid, quad, dipole or trim, by its device name."""
    if name in pv_map.RUN_SOLENOIDS:
        return "solenoid"
    if name in pv_map.RUN_QUADS:
        return "quad"
    return "dipole" if name.startswith("DP") else "trim"


def _magnets(step_data) -> dict:
    """The magnets' setpoints [A] a step logged (a `scans.StepData`): a run file's `bctrl`, a solenoid's `bact` (its
    `bctrl` reads 0: `pv_map.settings()` takes the `bact`); a scan file's solenoid readbacks (`pv_map.SOLENOIDS`) as
    their run file's device (`pv_map.RUN_SOLENOIDS`)."""
    r = {}
    d = {v: k for k, v in pv_map.RUN_SOLENOIDS.items()}
    for k, v in step_data.readbacks.items():
        p = k.split("/")
        if k in pv_map.SOLENOIDS:
            r.setdefault(d[pv_map.SOLENOIDS[k]], float(numpy.mean(v)))
        elif len(p) == 3 and p[0] == "magnets":
            if p[2] == ("bact" if p[1] in pv_map.RUN_SOLENOIDS else "bctrl"):
                r[p[1]] = float(numpy.mean(v))
    return r


def _overlay(base: dict, update, where: str) -> None:
    """Overlay `update` on `base` (`load_config()`'s rules), `where` the keys to it ("a.b.") for errors."""
    if not isinstance(update, dict):
        raise ValueError(
            f"{where.rstrip('.') or 'the configuration'}: not a mapping: {update!r}"
        )
    for k, v in update.items():
        w = f"{where}{k}"
        if where.rstrip(".") in _OPEN:
            base[k] = _value(_OPEN[where.rstrip(".")], v, w)
        elif k not in base:
            raise KeyError(
                f"{w}: not a key of the configuration (one of {sorted(base)})"
            )
        elif isinstance(base[k], dict):
            _overlay(base[k], v, w + ".")
        else:
            base[k] = _value(base[k], v, w)


def _pool(args, fit_values: dict | None, config: dict):
    """The twin (a `twin_process.Pool`, built: a minute or more) for `main()`'s `args`, misaligned by the
    calibration's fitted offsets and then the configuration's, which replace an element's.
    """
    from awa_twin_apps import twin_process

    m = {**((fit_values or {}).get("misalignments") or {}), **config["misalignments"]}
    if m:
        pkdlog("misaligned: {}", m)
    pkdlog("building the twin (a minute or more)")
    return twin_process.Pool(
        {
            "path": args.twin_dir,
            "n_particles": args.particles,
            "threads": args.threads,
            "space_charge": {"grid": (8, 8, 16), "dt_mm": 3},
            "misalignments": m,
            "field_maps_3d": args.field_maps_3d,
        },
        spare=False,
    )


def _smoothing_px(beam: awa_twin.Beam, resolution: float) -> float:
    """The Gaussian [px] that smooths the macroparticles' own noise: Scott's rule for 2-D, the beam's smaller rms times
    N^(-1/6)."""
    if beam.x_mm.size < 2:
        return 0.0
    return float(
        min(beam.x_mm.std(), beam.y_mm.std()) / resolution * beam.x_mm.size ** (-1 / 6)
    )


def _trim_scale(fit_values: dict | None, knob: str) -> float:
    """A trim's kick per ampere [T*mm/A]: its own from the fit `fit_values`, else the fit's common one, else
    `pv_map`'s (no fit)."""
    if fit_values is None:
        return pv_map.TRIM_T_MM_PER_A
    return fit_values["scales"].get(knob, fit_values["scale"])


def _value(example, value, where: str):
    """`value` if it is of `example`'s form: a number (an int or float, as float), a list of as many numbers, a mapping
    of numbers, a name (a string).

    Raises:
        ValueError: it is not
    """
    n = (int, float)
    if isinstance(example, dict):
        if isinstance(value, dict) and all(
            isinstance(x, n) and not isinstance(x, bool) for x in value.values()
        ):
            return {str(a): float(x) for a, x in value.items()}
    elif isinstance(example, list):
        if (
            isinstance(value, list)
            and len(value) == len(example)
            and all(isinstance(x, n) and not isinstance(x, bool) for x in value)
        ):
            return [float(x) for x in value]
    elif isinstance(example, str):
        if isinstance(value, str):
            return value
    elif isinstance(value, n) and not isinstance(value, bool):
        return float(value)
    raise ValueError(f"{where}: {value!r} is not of the form of {example!r}")


if __name__ == "__main__":
    main()
