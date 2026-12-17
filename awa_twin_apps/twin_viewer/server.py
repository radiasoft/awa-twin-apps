"""AWA twin viewer: step through a recorded AWA scan and see the twin's prediction beside the data.

Run `awa-twin-viewer [data directory] [--twin-dir DIR] [--port N]` and open
http://127.0.0.1:8070 (`DEFAULT_PORT`). The data directory is required. The twin is
the repository's copy of `lume-rftrack`'s `examples/awa-zone-twin` (`awa_twin_apps.twin.TWIN_DIR`) as `awa_twin_apps.twin`
runs it (zones 1 and 2, and the EEX branch's EYG1): each step's logged settings, the calibration's trims, source (its
run's laser offset, the gun's tilt) and steering, the rest nominal (the gun at `hints.yaml`'s phase, 50 deg past its
zero crossing).

Each dataset (`scans.datasets()`) is a scan (a solenoid, trim, quad or cavity phase varied) or a run of steps on one
screen; its steps are the scan's setpoints. For a step, the twin is run with the step's logged settings
(`pv_map.settings()`), and its beam at the step's screen is returned beside the camera's image, centered on their own
beams or on the whole screen, at the camera's pixel size, with their rms sizes. A step is simulated when it is asked
for, and cached.

A step can be run with edits (`/api/step?...&edits={"SolM_current": 260, "Gun_phid": 5}`): values
that replace what the twin runs with. The keys are the twin's knobs (`twin.KNOBS`: the cathode
bunch's charge and its laser spot, pulse and work function, `twin.SOURCE_KNOBS`, the solenoid currents, the linacs' power and phase, the quads; a trim's, `DT1_strength_x`, is its
setpoint's kick), the other part of a trim's kick (`DT1_strength_x.steering`: `KICK_PARTS`),
the trims' kick per ampere (`trim_T_mm_per_A`) and the camera's pixel size (`pixel_mm`), which scales the measured
image only. An edited solenoid current
replaces the logged one at every step, so editing the scanned solenoid makes every step the same;
a knob not edited is at its nominal value, or the logged one (`pv_map.settings()`: the solenoid currents, trims,
quads, charge, and the linacs of a klystron that is off). Any other key is refused.

A request's `mode` (`MODES`) picks the twin that runs it, each cached apart: `quick` (the page's and the API's default,
`DEFAULT_MODE`: `QUICK_PARTICLES` macroparticles, `QUICK_SPACE_CHARGE`, a look at a setting in about 20 s), `standard`
(`PARTICLES`, a minute or more) or `slow` (`SLOW_PARTICLES`, about three times as long, its image in finer bins,
`BIN_PIXELS`); an older address's `quick=1` is `quick`, `quick=0` `standard`. The standard and slow twins are built on
their first request (`awa-twin-viewer` starts with the quick one only).
`awa-twin-viewer` runs each twin in worker
processes (`twin_process.Pool`: RF-Track holds Python's lock while it tracks, and the server would answer nothing
meanwhile), and a request for another simulation stops the one under way (`_cancel()`): the newest request is the one
the page waits for. `/api/progress` says how far the simulation under way has got (`Viewer.progress()`), for the
page's progress bar.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import bisect
import datetime
import http
import http.server
import json
import math
import mimetypes
import pathlib
import threading
import urllib.parse

import numpy

from awa_twin_apps import fit
from awa_twin_apps import hints
from awa_twin_apps import preprocess
from awa_twin_apps import scans
from awa_twin_apps import pv_map
from awa_twin_apps import titles
from awa_twin_apps import twin as awa_twin
from awa_twin_apps import twin_process

# the twin's image's bin [the shown image's pixels] by mode (`MODES`: the slow twin's macroparticles fill finer bins),
# and Scott's rule's factor, which caps it for a small beam (`_bins()`: 3.5 sigma N^(-1/4) for 2-D normal data)
BIN_PIXELS = {"quick": 2, "standard": 2, "slow": 1}
BIN_SCOTT = 3.5
# the twin a request runs if it does not say (`MODES`)
DEFAULT_MODE = "quick"
DEFAULT_PORT = 8070
# The twin's variables an edit may set (a trim's: its setpoint's kick, `KICK_PARTS`).
EDIT_KNOBS = tuple(awa_twin.KNOBS)
# The parts of a trim's kick an edit may set besides its setpoint's (`<knob>.<part>`, e.g. `DT1_strength_x.steering`):
# the calibration's steady steering.
KICK_PARTS = ("steering",)
# Simulated steps kept (edited and not); the oldest are dropped past it.
MAX_CACHE = 500
# The twins a request may run, quickest first (see the module's docstring).
MODES = ("quick", "standard", "slow")
# The largest side, in pixels, of an image sent to the browser; larger images are block-averaged.
MAX_IMAGE_SIDE = 150
# Macroparticles the standard twin tracks per step.
PARTICLES = 2000
# The camera's pixel size [mm], which an edit may replace.
PIXEL_KNOB = "pixel_mm"
# the quick twin (`quick=1`): fewer macroparticles and the coarse space charge of lume-rftrack's own twin (an 8x8x16
# grid, a kick every 3 mm: about 25% small at YAG4 at 2 nC), for a look before the full run
QUICK_PARTICLES = 500
QUICK_SPACE_CHARGE = {"grid": (8, 8, 16), "dt_mm": 3}
# its RF-Track threads: 500 macroparticles track fastest on about 4 (10-14 s a step; 22-29 s on 12, 36 s on 16)
QUICK_THREADS = 4
# how long after a restoring scan's last step [s] its devices are back (`Viewer._history()`): before any later step
RESTORED_S = 1e-3
# the slow twin's macroparticles: the beam's shape (YAG5's bean) clear of their noise, which breaks it up at 2000
SLOW_PARTICLES = 6000
# The trim kick per ampere [T*mm], which an edit may replace: it scales every kick of a run file.
TRIM_KNOB = "trim_T_mm_per_A"
STATIC = pathlib.Path(__file__).resolve().parent / "static"
# The viewer; set by main.
VIEWER = None


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        try:
            if u.path == "/api/datasets":
                return self._json(VIEWER.datasets())
            if u.path == "/api/progress":
                return self._json(VIEWER.progress())
            if u.path == "/api/curve":
                q = urllib.parse.parse_qs(u.query)
                return self._json(
                    VIEWER.curve(
                        q["scan"][0], json.loads(q.get("edits", ["{}"])[0]), _mode(q)
                    )
                )
            if u.path == "/api/step":
                q = urllib.parse.parse_qs(u.query)
                return self._json(
                    VIEWER.step(
                        q["scan"][0],
                        int(q["step"][0]),
                        json.loads(q.get("edits", ["{}"])[0]),
                        _mode(q),
                    )
                )
            return self._static(u.path)
        except (KeyError, IndexError, TypeError, ValueError) as e:
            return self._send(
                json.dumps({"error": str(e)}).encode(),
                "application/json",
                status=http.HTTPStatus.BAD_REQUEST,
            )

    def log_message(self, format, *args):  # quieter than the default: errors only
        pass

    def _json(self, value):
        self._send(
            json.dumps(_clean(value), allow_nan=False).encode(), "application/json"
        )

    def _send(self, body, content_type, status=http.HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _static(self, path):
        f = (STATIC / (path.lstrip("/") or "index.html")).resolve()
        if STATIC not in f.parents or not f.is_file():
            return self._send(
                b"not found", "text/plain", status=http.HTTPStatus.NOT_FOUND
            )
        self._send(f.read_bytes(), mimetypes.guess_type(f.name)[0] or "text/plain")


class Viewer:
    """The data, the twin, and the cache of simulated steps.

    Args:
        data (str): the data directory (`scans.datasets()`)
        twin: what runs the standard twin: `run(currents)` returns an `awa_twin.Beam`; an
            `awa_twin.Twin`, or a function that builds one, called on the first request that needs it (its
            `n_particles` attribute, if it has one, is what `datasets()` says the twin has until then)
        fit_values (dict): a fit file as `fit.load()` returns it: the trim kick per ampere every
            step is run with (default `pv_map.TRIM_T_MM_PER_A`) and the screens' offsets, added to
            the twin's position to compare it with the data (default none)
        quick: a quicker twin, as `twin`, for the requests of mode `quick` (None: they run `twin`)
        store (preprocess.Store): where the steps' measurements are kept (default the data's, `preprocess.default_dir()`)
        slow: a slower, finer twin, as `twin`, for the requests of mode `slow` (None: they run `twin`)
    """

    def __init__(self, data, twin, fit_values=None, quick=None, store=None, slow=None):
        self.data = pathlib.Path(data)
        # each step measured once and kept (`preprocess.Store`: made on first use, beside the data by default)
        self._store = store or preprocess.Store(self.data)
        # each mode's twin (`MODES`), or a function that builds it, or None (the standard one runs it)
        self._twins = {"quick": quick, "standard": twin, "slow": slow}
        self._build = threading.Lock()
        self._fit = fit_values
        self._steps = scans.datasets(self.data)
        self._cache = {}
        self._datasets = {}
        self._lock = threading.Lock()
        # one simulation at a time: a request for another stops the one under way (`_cancel()`)
        self._compute = threading.Lock()
        # the step being simulated, (scan, index, edits, mode), or None
        self._running = None

    def curve(self, scan: str, edits: dict, mode: str = "standard") -> dict:
        """The beam's position [mm] against the dataset's setting: `{scan, axis, done, steps}`,
        a step being `{value, measured, twin}` (a position `{x, y}`; the twin's is None until the step is
        simulated: the curve runs nothing).

        Raises:
            KeyError: unknown `scan`
            TypeError, ValueError: as `step()`
        """
        d = self._dataset(scan)
        _supported(d, scan)
        e = _edits(edits)
        q = self._mode(mode)
        steps = []
        t = self._trust(scan)
        for i, m in enumerate(d["steps"]):
            _image(m)
            with self._lock:
                rv = self._cache.get((scan, i, e, q))
            steps.append(
                {
                    "value": m["value"],
                    "measured": m["position_mm"],
                    "twin": _shifted(rv["position"]) if rv else None,
                    "trusted": t and t[i]["trusted"],
                }
            )
        return {
            "scan": scan,
            "axis": d["axis"],
            "done": sum(1 for x in steps if x["twin"] is not None),
            # one setting varies (a scan), not several at once (a centering run moves two trims): only then is the
            # position against the setting a curve
            "single": _varied(d["steps"]) <= 1,
            "steps": steps,
        }

    def datasets(self) -> dict:
        """The datasets offered, their steps, and the scanned solenoid of each, with the twin's
        elements to draw and its macroparticle count."""
        q = self._twins["quick"]
        return {
            # the quick twin's when there is one: the standard twin is not built for a list of datasets
            "beamline": (q or self.twin).elements(),
            # the EEX branch to EYG1, drawn when its dataset is on view (None for a twin with no positions)
            "eex": _eex_geometry(q or self.twin),
            "data": str(self.data),
            "particles": getattr(self._twins["standard"], "n_particles", None),
            # each mode's twin (`MODES`): {particles, space_charge, bin_pixels}, None if there is none (the standard
            # one runs it)
            "twins": {
                m: (
                    None
                    if t is None
                    else {
                        "particles": getattr(t, "n_particles", None),
                        "space_charge": getattr(t, "space_charge", None),
                        "bin_pixels": BIN_PIXELS[m],
                    }
                )
                for m, t in self._twins.items()
            },
            "fit": (
                None
                if self._fit is None
                else {"path": self._fit["path"], "scale": self._fit["scale"]}
            ),
            "datasets": [
                {
                    "scan": n,
                    "title": self._dataset(n)["title"],
                    "steps": len(s),
                    "values": [x.value for x in s],
                    "scanned": self._dataset(n)["scanned"],
                    "axis": self._dataset(n)["axis"],
                    "screen": self._dataset(n)["screen"],
                    "beam": self._dataset(n)["beam"],
                }
                for n, s in self._steps.items()
            ],
        }

    def observations(self) -> list:
        """Every step of the datasets the twin runs, with the beam on, that has a measured
        position: `{scan, step, time, screen, position, trims}`, the twin's `screen`, the measured
        `position` {x, y} [mm], and the setpoint [A] of each trim, by the twin's knob
        (`DT1_strength_x`).

        A step records only some trims (the centering runs, the two they move), but a trim stays
        where it was set: one it did not record is its setpoint at the latest step before it, in any
        dataset (with the beam on or not), else 0.
        """
        t = {k: h for k, h in self._history().items() if "_strength_" in k}
        res = []
        for scan in self._steps:
            d = self._dataset(scan)
            if d["screen"] is None or not d["beam"]:
                continue
            u = self._trust(scan)
            for i, m in enumerate(d["steps"]):
                if _image(m)["position_mm"] is None or (u and not u[i]["trusted"]):
                    continue
                own = {
                    k: v / pv_map.TRIM_T_MM_PER_A
                    for k, v in m["currents"].items()
                    if "_strength_" in k
                }
                res.append(
                    {
                        "scan": scan,
                        "step": i,
                        "time": m["time"],
                        "screen": m["twin_screen"],
                        "position": m["position_mm"],
                        "trims": {
                            **{
                                k: (_carried(h, m["time"]) or 0.0)
                                / pv_map.TRIM_T_MM_PER_A
                                for k, h in t.items()
                            },
                            **own,
                        },
                    }
                )
        return res

    def solenoids(self) -> dict:
        """The twin's solenoid currents of the first step, of the datasets `observations()` uses,
        that has them: a run file's steps with only trims (the centering runs) are run with these.
        """
        for scan in self._steps:
            d = self._dataset(scan)
            if d["screen"] is None or not d["beam"]:
                continue
            for m in d["steps"]:
                c = {k: v for k, v in m["currents"].items() if k.endswith("_current")}
                if c:
                    return c
        return {}

    def progress(self) -> dict:
        """The simulation under way: {running, and if it is, scan, step, mode, percent (its twin's `progress()`, how
        far its run has got; None if the twin cannot say, or is still being built)}."""
        with self._lock:
            k = self._running
        if k is None:
            return {"running": False}
        t = self._twins[k[3]]
        return {
            "running": True,
            "scan": k[0],
            "step": k[1],
            "mode": k[3],
            "percent": t.progress() if hasattr(t, "progress") else None,
        }

    def step(self, scan: str, index: int, edits: dict, mode: str = "standard") -> dict:
        """The twin's beam and the measured image at `scan`'s step `index` with `edits`, run on the twin of `mode`
        (`MODES`; see the module's docstring; computed if need be).

        Raises:
            KeyError: unknown `scan`
            IndexError: `index` is not a step of `scan`
            TypeError: `edits` is not an object
            ValueError: `edits` has a key that is not editable, or a value that is not a number; `mode` not one of
                `MODES`
        """
        d = self._dataset(scan)
        if not 0 <= index < len(d["steps"]):
            raise IndexError(f"{scan} has {len(d['steps'])} steps")
        _supported(d, scan)
        e = _edits(edits)
        q = self._mode(mode)
        return self._step(scan, index, e, q)

    @property
    def twin(self):
        """The standard twin, built on first use if it was given as a function that builds it."""
        return self._twin_of("standard")

    def _carry(self, m: dict) -> dict:
        """The knobs a run file's step `m` did not record, at their setpoints at the latest step
        before it (in any dataset): the centering runs record only the trims they move, but the
        trims, quads and solenoids stay where they were set. A knob never recorded before it is left
        to the twin's own value."""
        if _image(m)["position_mm"] is None:
            return {}
        res = {}
        for k, h in self._history().items():
            if k not in m["currents"] and (v := _carried(h, m["time"])) is not None:
                res[k] = v
        return res

    def _cancel(self, key: tuple) -> None:
        """Stops the simulation under way, unless it is `key`'s: its twins' runs (`twin_process.Pool.cancel()`; a twin in
        this process cannot be stopped)."""
        with self._lock:
            if self._running is None or self._running == key:
                return
        for t in self._twins.values():
            if hasattr(t, "cancel"):
                t.cancel()

    def _compute_step(self, key: tuple, d: dict, t: list | None) -> dict:
        """`_step()`'s run of the twin for `key`, one at a time (`_compute`).

        Raises:
            ValueError: the run was stopped for a newer request (`_cancel()`)
        """
        scan, index, edits, mode = key
        with self._compute:
            with self._lock:
                if key in self._cache:
                    return self._cache[key]
                self._running = key
            try:
                rv = _result(
                    d,
                    index,
                    dict(edits),
                    self._twin_of(mode),
                    self._fit_for(scan),
                    self._carry(d["steps"][index]),
                    self._source(scan, d["steps"][index]),
                    self._hinted(scan, d, d["steps"][index]),
                    BIN_PIXELS[mode],
                )
            except twin_process.Cancelled as e:
                raise ValueError(f"stopped: {e}") from e
            finally:
                with self._lock:
                    self._running = None
            rv.update(
                scan=scan,
                step=index,
                edits=dict(edits),
                trust=t and t[index],
                mode=mode,
            )
            with self._lock:
                if len(self._cache) >= MAX_CACHE:
                    del self._cache[next(iter(self._cache))]
                self._cache[key] = rv
        return rv

    def _dataset(self, scan: str) -> dict:
        """`scan`'s steps with what each logged, and the solenoid it scans."""
        with self._lock:
            if scan in self._datasets:
                return self._datasets[scan]
        steps = self._store.dataset(scan, self._steps[scan])["steps"]
        res = {"steps": steps, **titles.dataset(scan, self._steps[scan], steps)}
        with self._lock:
            return self._datasets.setdefault(scan, res)

    def _eex(self, scan: str, d: dict, m: dict) -> dict:
        """The knobs the hints give a dataset on EYG1 (an edit wins over them), else {}: the EEX dipole's
        (`hints.eex_p_mev()`) and, for the K2 scan (`hints.k2_scan()`), L1's and L2's phases from K2's readback less
        its crest."""
        if d["screen"] != awa_twin.EEX_SCREEN:
            return {}
        res = {awa_twin.EEX_KNOB: hints.eex_p_mev()}
        k = hints.k2_scan(scan)
        if k:
            p = m["logged"].get("cavities/K2/phase")
            if p is not None:
                res.update({n: p - k["crest_deg"] for n in ("L1_phid", "L2_phid")})
        return res

    def _fit_for(self, scan: str) -> dict | None:
        """The fit's values for `scan`: the K2 scan's EYG1 offset from the hints (`hints.k2_scan()`) added."""
        k = hints.k2_scan(scan)
        if not k or self._fit is None:
            return self._fit
        o = k["eyg1_offset_mm"]
        return {
            **self._fit,
            "offsets": {
                **self._fit["offsets"],
                awa_twin.EEX_SCREEN: {"x": o[0], "y": o[1]},
            },
        }

    def _hinted(self, scan: str, d: dict, m: dict) -> dict:
        """The knobs the hints give step `m` of `scan` (dataset `d`) in place of what it logged or carried (an edit wins
        over them), as the fit's steps take them (`fitting.steps`): at a step with a beam, the linacs' power where its
        LLRF readbacks were not logged (`hints.llrf_not_logged()`: each on but the hint's) and what a span of steps did
        not log (`hints.state_not_logged()`: the gun's solenoids, the charge); on EYG1, `_eex()`'s.
        """
        res = {}
        if _image(m)["position_mm"] is not None:
            off = hints.llrf_not_logged(m["logged"].get("cavities/G4/amplitude", 0.0))
            if off is not None:
                res.update(
                    {
                        f"L{i}_P_actual": 0.0 if f"L{i}" in off else 1.0
                        for i in range(1, 7)
                    }
                )
            res.update(
                hints.state_not_logged(datetime.datetime.fromtimestamp(m["time"]))
            )
        return {**res, **self._eex(scan, d, m)}

    def _history(self) -> dict:
        """The history of every trim, quad and solenoid knob any step recorded, as the twin's knob
        values: {knob: [(time, value), ...]}, in order of time. A trim's is in kicks at
        `pv_map.TRIM_T_MM_PER_A`. A scan that puts its device back when it ends (`hints.restored_scan()`) adds, just
        after its last step, the value its device (the trim or quad it is named for) had before it (None, not known,
        if none was recorded); the other trims a scan file logs stay as logged."""
        res, ends = {}, []
        for scan in self._steps:
            s = self._dataset(scan)["steps"]
            for m in s:
                for k, v in m["currents"].items():
                    if "_strength_" in k or k.endswith(("_K1", "_current")):
                        res.setdefault(k, []).append((m["time"], v))
            k = pv_map.scanned_knob(scan)
            if s and k in res and hints.restored_scan(scan):
                ends.append((k, min(m["time"] for m in s), max(m["time"] for m in s)))
        res = {k: sorted(h, key=lambda z: z[0]) for k, h in res.items()}
        # in order of time, each into its place: a scan's value before it may be an earlier scan's restored one
        for k, start, end in sorted(ends, key=lambda z: z[2]):
            bisect.insort(
                res[k], (end + RESTORED_S, _carried(res[k], start)), key=lambda z: z[0]
            )
        return res

    def _mode(self, mode: str) -> str:
        """The mode a request for `mode` runs: it, if it has a twin, else `standard`.

        Raises:
            ValueError: `mode` is not one of `MODES`
        """
        if mode not in MODES:
            raise ValueError(f"mode: {mode!r} is not one of {', '.join(MODES)}")
        return mode if self._twins[mode] is not None else "standard"

    def _source(self, scan: str, m: dict) -> dict:
        """The twin's source knobs (laser offset, gun tilt) for the run of `scan`'s step `m`: the calibration's `source`,
        by the step's launch group (`hints.launch_group()`), else its scan; {} if it has none.
        """
        k = (self._fit or {}).get("source") or {}
        return k.get(
            hints.launch_group(datetime.datetime.fromtimestamp(m["time"])) or scan, {}
        )

    def _step(self, scan: str, index: int, edits: tuple, mode: str) -> dict:
        """The result of `scan`'s step `index` with `edits` on the twin of `mode`, from the cache or simulated, the
        simulation under way, if it is another's, stopped first (`_cancel()`)."""
        key = (scan, index, edits, mode)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        d = self._dataset(scan)
        # made before the twin's lock: it measures the dataset's steps, not the twin
        t = self._trust(scan)
        self._cancel(key)
        return self._compute_step(key, d, t)

    def _trust(self, scan: str) -> list | None:
        """Each step of a run file's `scan`: `{flags, trusted}`, whether it is one to calibrate on, as the data viewers
        judge it (kept with the steps, `preprocess.Store.dataset()`); None for a scan file.
        """
        return self._store.dataset(scan, self._steps[scan])["trust"]

    def _twin_of(self, mode: str):
        """The twin of `mode` (one that has one, `_mode()`), built on first use if it was given as a function that
        builds it."""
        with self._build:
            if not hasattr(self._twins[mode], "run"):
                self._twins[mode] = self._twins[mode]()
            return self._twins[mode]


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("data", type=pathlib.Path, help="the directory of the scan files")
    p.add_argument(
        "--aperture-mm",
        type=float,
        default=awa_twin.APERTURE_MM,
        help="the radius of every element's aperture in the twin (default %(default)s; the "
        "generated source's own is 15)",
    )
    p.add_argument(
        "--field-maps-3d",
        type=pathlib.Path,
        help="a directory of 3D field maps (utils/field_maps_3d.py's): the twins' gun from AWA's 3D map (default the 1D map)",
    )
    p.add_argument(
        "--fit",
        help="a calibration file (fits/; or an old `trim_fit` file): the trim kick per ampere every step is run with and each "
        "screen's offset, added to the twin's position (default the newest calibration of the data's delivery, "
        "fit.for_data(); 'none' for neither)",
    )
    p.add_argument(
        "--particles",
        type=int,
        default=PARTICLES,
        help="the standard twin's (default %(default)s)",
    )
    p.add_argument(
        "--no-quick",
        action="store_true",
        help="no quick twin (`QUICK_PARTICLES`, `QUICK_SPACE_CHARGE`): its requests run the standard one",
    )
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument(
        "--quick-threads",
        type=int,
        default=QUICK_THREADS,
        help="the quick twin's RF-Track threads (default %(default)s)",
    )
    p.add_argument(
        "--slow-particles",
        type=int,
        default=SLOW_PARTICLES,
        help="the slow twin's macroparticles (default %(default)s)",
    )
    p.add_argument(
        "--threads",
        type=int,
        default=None,
        help="the standard and slow twins' RF-Track threads (default the twin's)",
    )
    p.add_argument(
        "--twin-dir",
        type=pathlib.Path,
        help=f"the AWA twin's twin/ directory (default {awa_twin.TWIN_DIR})",
    )
    a = p.parse_args()
    try:
        awa_twin.twin_dir(a.twin_dir)
    except ValueError as e:
        p.error(str(e))
    m = preprocess.missing(a.data)
    if m:
        p.error(m)
    print(
        (
            "building the quick twin (a minute or more)..."
            if not a.no_quick
            else "building the twin..."
        ),
        flush=True,
    )
    global VIEWER
    if a.fit is None:
        a.fit = str(fit.for_data(a.data))
        print(f"calibration: {a.fit}", flush=True)
    f = None if a.fit == "none" else fit.load(a.fit)
    # the calibration's fitted offsets, the twin's elements moved by them (every twin of the viewer's)
    m = (f or {}).get("misalignments") or {}

    def _builder(name, particles):
        def _build():
            print(f"building the {name} twin (a minute or more)...", flush=True)
            return twin_process.Pool(
                {
                    "path": a.twin_dir,
                    "n_particles": particles,
                    "threads": a.threads,
                    "aperture_mm": a.aperture_mm,
                    "field_maps_3d": a.field_maps_3d,
                    "misalignments": m,
                }
            )

        _build.n_particles = particles
        return _build

    standard = _builder("standard", a.particles)
    VIEWER = Viewer(
        a.data,
        # built when first asked for if there is a quick twin to start with (the slow one always)
        standard if not a.no_quick else standard(),
        fit_values=f,
        quick=(
            None
            if a.no_quick
            else twin_process.Pool(
                {
                    "path": a.twin_dir,
                    "n_particles": QUICK_PARTICLES,
                    "threads": a.quick_threads,
                    "aperture_mm": a.aperture_mm,
                    "field_maps_3d": a.field_maps_3d,
                    "space_charge": QUICK_SPACE_CHARGE,
                    "misalignments": m,
                }
            )
        ),
        slow=_builder("slow", a.slow_particles),
    )
    print(f"AWA twin viewer: http://127.0.0.1:{a.port} (data {a.data})", flush=True)
    http.server.ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()


def _bins(beam, pixel_mm: float, most: int) -> int:
    """How many of the shown image's pixels (`pixel_mm`) a bin of the twin's image is a side: `most` (the mode's
    `BIN_PIXELS`), but no more than Scott's rule for a histogram of 2-D normal data, `BIN_SCOTT` sigma N^(-1/4) (the
    beam's smaller rms, its macroparticles), at least 1: on the shown pixels a few hundred macroparticles are speckle,
    and Scott's bins alone are coarse."""
    n = beam.x_mm.size
    if n < 2:
        return 1
    s = min(float(beam.x_mm.std()), float(beam.y_mm.std()))
    return max(1, min(most, int(round(BIN_SCOTT * s * n**-0.25 / pixel_mm))))


def _carried(history: list, time: float) -> float | None:
    """The last value in `history` ([(time, value)], in order of time) before `time` (None where it was not known, a
    restoring scan's device with none before it), else None."""
    v = None
    for t, x in history:
        if t >= time:
            break
        v = x
    return v


def _charge(measured: dict) -> float | None:
    """The beam charge [pC] a step logged (the mean of its shots) times the hints' scale of the ICT's
    (`hints.charge_scale()`, as the twin runs it), or None."""
    q = measured["logged"].get(
        pv_map.CHARGE_PV, measured["logged"].get(pv_map.RUN_CHARGE)
    )
    s = hints.charge_scale(datetime.datetime.fromtimestamp(measured["time"]))
    return None if q is None else round(q * pv_map.CHARGE_PC_PER_UNIT * s, 6)


def _clean(value):
    """`value` with NaN and infinite numbers as None and numpy values as Python ones."""
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, numpy.ndarray):
        return _clean(value.tolist())
    if isinstance(value, (numpy.floating, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, numpy.integer):
        return int(value)
    return value


def _downsample(image: numpy.ndarray, k: int) -> numpy.ndarray:
    """`image` block-averaged by `k` in each direction."""
    r, c = (image.shape[0] // k) * k, (image.shape[1] // k) * k
    return image[:r, :c].reshape(r // k, k, c // k, k).mean(axis=(1, 3))


def _edits(edits: dict) -> tuple:
    """`edits` checked (known keys, finite numbers), as a sorted tuple to key the cache."""
    if not isinstance(edits, dict):
        raise TypeError("edits must be an object")
    for k, v in edits.items():
        if (
            k not in EDIT_KNOBS
            and k not in (PIXEL_KNOB, TRIM_KNOB)
            and not _kick_part(k)
        ):
            raise ValueError(f"edits: {k!r} is not editable")
        if (
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(v)
        ):
            raise ValueError(f"edits: {k!r} must be a finite number")
    for k in (PIXEL_KNOB, TRIM_KNOB):
        if edits.get(k, 1) <= 0:
            raise ValueError(f"edits: {k!r} must be positive")
    for k, v in edits.items():
        if k.endswith("_P_actual") and v < 0:
            raise ValueError(f"edits: {k!r} must not be negative")
    for k in (
        awa_twin.CHARGE_KNOB,
        "laser_sigma_mm",
        "laser_scale_x",
        "laser_scale_y",
        "laser_length_ps",
        "work_function_eV",
    ):
        if edits.get(k, 1) <= 0:
            raise ValueError(f"edits: {k!r} must be positive")
    if edits.get("laser_rise_ps", 0) < 0:
        raise ValueError("edits: 'laser_rise_ps' must not be negative")
    if not 0 <= edits.get("laser_thin", 0) < 1:
        raise ValueError("edits: 'laser_thin' must be from 0 to under 1")
    return tuple(sorted((k, float(v)) for k, v in edits.items()))


def _element(key: str) -> str | None:
    """The twin's element (or elements) a logged run-file entry (`<kind>/<device>/<entry>`) belongs to: a cavity's
    klystron's linacs (`pv_map.KLYSTRONS`), a trim's corrector and plane, a
    solenoid's, a quad's, a screen's (`pv_map.RUN_*`), the EEX dipole; None for another entry or a scan file's PV.
    """
    p = key.split("/")
    if len(p) != 3:
        return None
    if p[0] == "cavities" and p[1] in pv_map.KLYSTRONS:
        return ", ".join(pv_map.KLYSTRONS[p[1]]["linacs"])
    if p[0] == "screens":
        return pv_map.RUN_SCREENS.get(p[1])
    if p[0] != "magnets":
        return None
    if p[1] in pv_map.RUN_TRIMS:
        e, _, a = pv_map.RUN_TRIMS[p[1]].split("_")
        return f"{e} {a}"
    if p[1] in pv_map.RUN_SOLENOIDS:
        return pv_map.RUN_SOLENOIDS[p[1]]
    if p[1] in pv_map.RUN_QUADS:
        return pv_map.RUN_QUADS[p[1]].split("_")[0]
    return "EEX dipole 1" if p[1] == "DPZ2001" else None


def _extent(shape: tuple, pixel_mm: float, stats: dict | None) -> list:
    """`[x0, x1, y0, y1]` [mm] of an image of `shape` from the beam's centroid: the image's center,
    or the `stats` centroid's offset from it."""
    cx = 0.0 if stats is None else stats["centroid_x_mm"]
    cy = 0.0 if stats is None else stats["centroid_y_mm"]
    w, h = shape[1] * pixel_mm / 2.0, shape[0] * pixel_mm / 2.0
    return [-w - cx, w - cx, -h - cy, h - cy]


def _eex_geometry(twin) -> dict | None:
    """`awa_twin.eex_geometry()` of `twin`'s positions, or None if it has none (or no YAG4)."""
    p = twin.positions() if hasattr(twin, "positions") else {}
    return awa_twin.eex_geometry(p) if "YAG4" in p else None


def _gains(edits: dict, fit_values: dict | None) -> dict:
    """Each trim knob's kick per ampere [T*mm/A] and where it is from: {knob: (value, "edited" | "the fit's" |
    "nominal")}. An edit of `TRIM_KNOB` is every trim's; else the trim's own from the fit, else the fit's common one
    (`_trim_scale()`), else `pv_map.TRIM_T_MM_PER_A`."""
    own = (fit_values or {}).get("scales", {})
    t = _trim_scale(fit_values)
    w = "the fit's" if fit_values else "nominal"
    return {
        k: (
            (edits[TRIM_KNOB], "edited")
            if TRIM_KNOB in edits
            else (own[k], "the fit's") if k in own else (t, w)
        )
        for k in awa_twin.KNOBS
        if "_strength_" in k
    }


def _image(m: dict) -> dict:
    """`m` (a step of `preprocess.Store.dataset()`, `preprocess.measure()`'s values) with its images: `image`, about
    the beam, measured, and `screen_image`, the whole screen, shown (`preprocess.load()`: read from its file).
    """
    return preprocess.load(m)


def _kick_part(key: str) -> bool:
    """Whether `key` is an edit of a part of a trim's kick (`KICK_PARTS`)."""
    k, _, p = key.partition(".")
    return p in KICK_PARTS and k in EDIT_KNOBS and "_strength_" in k


def _logged(knob: str, value: float | None, measured: dict) -> float | None:
    """The logged value of `knob`, whose twin value is `value` (`pv_map.settings()`'s) at the step `measured`: a
    solenoid's current with its calibration (`pv_map.solenoid_current()`) taken back out, the charge the ICT's [pC]
    (its reading, not rounded as the twin's is; where the step logged none, `value` with the hints' scale,
    `hints.charge_scale()`, taken back out), a trim's setpoint [A] (its kick at `pv_map.TRIM_T_MM_PER_A`).
    """
    if value is None:
        return value
    if knob == awa_twin.CHARGE_KNOB:
        q = _charge(measured)
        s = hints.charge_scale(datetime.datetime.fromtimestamp(measured["time"]))
        return (value if q is None else q) / s
    if "_strength_" in knob:
        return value / pv_map.TRIM_T_MM_PER_A
    if not knob.endswith("_current"):
        return value
    return value / pv_map.solenoid_scale(knob.removesuffix("_current"))


def _lost(beam) -> dict:
    """`awa_twin.particle_stats()`' names for a beam with no macroparticles (lost before the screen): its charge, and
    None for what it has none of."""
    return {
        "counts": 0.0,
        "centroid_x_mm": None,
        "centroid_y_mm": None,
        "rms_x_mm": None,
        "rms_y_mm": None,
        "charge_pc": beam.charge_pc,
    }


def _mode(q: dict) -> str:
    """The mode (`MODES`) the query `q` asks for: its `mode`, else an older address's `quick` (1 `quick`, else
    `standard`), else `DEFAULT_MODE`."""
    if "mode" in q:
        return q["mode"][0]
    if "quick" in q:
        return "quick" if q["quick"][0] == "1" else "standard"
    return DEFAULT_MODE


def _normalized(image: numpy.ndarray) -> numpy.ndarray:
    """`image` to a peak of 1, rounded for the browser."""
    p = image.max()
    return numpy.round(image / p if p > 0 else image, 3)


def _numbers(
    measured: dict,
    modeled: dict,
    charge_pc: float | None,
    position: dict | None = None,
    offset: dict | None = None,
) -> list:
    """The compared quantities: `{name, unit, measured, twin}`. `charge_pc` is the logged charge
    [pC], None if the scan has none; `position` is the measured beam's {x, y} [mm] from the YAG's
    center, which a run file has (the twin's is from its axis, plus the screen's fitted `offset`
    {x, y} if there is one). The twin's are None where it has no beam (`_lost()`)."""
    w = " (measured: the Gaussian fit's sigma)" if measured.get("size") == "fit" else ""
    res = [
        {
            "name": "rms x" + w,
            "unit": "mm",
            "measured": measured["rms_x_mm"],
            "twin": modeled["rms_x_mm"],
        },
        {
            "name": "rms y" + w,
            "unit": "mm",
            "measured": measured["rms_y_mm"],
            "twin": modeled["rms_y_mm"],
        },
        {
            "name": "rms x / y",
            "unit": "",
            "measured": _ratio(measured["rms_x_mm"], measured["rms_y_mm"]),
            "twin": _ratio(modeled["rms_x_mm"], modeled["rms_y_mm"]),
        },
        {
            "name": "charge",
            "unit": "pC",
            "measured": charge_pc,
            "twin": modeled["charge_pc"],
        },
    ]
    if position is not None:
        res = [
            {
                "name": f"position {a}" + (" (twin + offset)" if offset else ""),
                "unit": "mm",
                "measured": position[a],
                "twin": (
                    None
                    if modeled[f"centroid_{a}_mm"] is None
                    else modeled[f"centroid_{a}_mm"] + (offset[a] if offset else 0.0)
                ),
            }
            for a in ("x", "y")
        ] + res
    return res


def _profile(
    image: numpy.ndarray, axis: int, pixel_mm: float, center_mm: float
) -> dict:
    """The sum of `image` along `axis` (0 for the x profile, 1 for y) to a peak of 1, with its
    positions [mm] from `center_mm`."""
    p = image.sum(axis=axis)
    return {
        "mm": (numpy.arange(p.size) - (p.size - 1) / 2.0) * pixel_mm - center_mm,
        "value": p / p.max() if p.max() > 0 else p,
    }


def _ratio(a: float | None, b: float | None) -> float | None:
    """`a` / `b`, or None if either is missing or `b` is 0 (a beam with no size in a plane)."""
    return None if a is None or not b else a / b


def _result(
    d: dict,
    index: int,
    edits: dict,
    twin,
    fit_values=None,
    carried=None,
    source=None,
    hinted=None,
    bin_pixels: int = BIN_PIXELS["standard"],
) -> dict:
    """The step's measured image and numbers, the twin's with the step's currents, its run's `source` (the twin's laser
    offset and gun tilt knobs, `Viewer._source()`), the calibration's steering (`fit_values`' `steering`, added to every
    trim's), the `hinted` knobs in place of what it logged (`Viewer._hinted()`) and
    `edits`, its image in bins of at most `bin_pixels` of the shown image's (`_bins()`), and the settings table, with
    the step's `time` (when it was saved, ISO, local) and `launch` (the launch group whose `source` it ran with,
    `hints.launch_group()`, None if its run's own)."""
    m = _image(d["steps"][index])
    # POSIT: a run file's steps may be on several screens (a centering run's): the step's camera is its own
    # (`preprocess.measure()`'s `twin_screen`), as the trims' fit takes it (`fitting.steps`)
    s = m["twin_screen"]
    if s is None:
        raise ValueError(
            f"step {index}: the twin has no screen for its camera {m['screen_name']}"
        )
    pixel = edits.get(PIXEL_KNOB, m["pixel_mm"])
    gains = _gains(edits, fit_values)

    def _scale(k):
        return gains[k][0] / pv_map.TRIM_T_MM_PER_A

    offset = (fit_values or {}).get("offsets", {}).get(s) if m["position_mm"] else None
    knobs = {
        k: v * _scale(k) if "_strength_" in k else v
        for k, v in {**(carried or {}), **m["currents"]}.items()
    }
    knobs.update(source or {})
    knobs.update(hinted or {})
    parts = _trim_parts(knobs, edits, (fit_values or {}).get("steering", {}))
    knobs.update(
        {
            k: sum(x["value"] for x in v.values())
            for k, v in parts.items()
            if any(x["set"] for x in v.values())
        }
    )
    beam = twin.run(
        {
            **knobs,
            **{k: v for k, v in edits.items() if k in EDIT_KNOBS and k not in parts},
        },
        s,
    )
    # a beam lost before the screen: the measured image and a blank twin's, with the error
    lost = None if beam.x_mm.size else f"the twin lost the beam before {s}"
    image = m["image"]
    measured = awa_twin.image_stats(image, pixel)
    f = m.get("fit")
    if f and "sigma_x_mm" in f:
        # the image's moments are the halo's and the floor's over the window (4-6 mm where the core is 1-3): the
        # beam's size is the Gaussian fit's core sigma, saturated pixels left out
        measured = {
            **measured,
            "rms_x_mm": f["sigma_x_mm"],
            "rms_y_mm": f["sigma_y_mm"],
            "size": "fit",
        }
    modeled = _lost(beam) if lost else awa_twin.particle_stats(beam)
    if m.get("screen_image") is not None:
        shown = m["screen_image"]
        k = max(1, math.ceil(max(shown.shape) / MAX_IMAGE_SIDE))
        shown = _downsample(shown, k)
        o = offset or {"x": 0.0, "y": 0.0}
        # the twin's beam where it is on the screen (its position plus the screen's fitted offset), in bins of a whole
        # number of the camera's (`_bins()`) over the same square, its first row the top (y up), as the camera's
        b = _bins(beam, pixel * k, bin_pixels)
        ts = tuple(math.ceil(n / b) for n in shown.shape)
        modeled_image = numpy.flipud(
            awa_twin.render(beam, pixel * k * b, ts, (-o["x"], -o["y"]))
        )
        w, h = shown.shape[1] * pixel * k / 2, shown.shape[0] * pixel * k / 2
        extent = [-w, w, h, -h]
        tw, th = ts[1] * pixel * k * b / 2, ts[0] * pixel * k * b / 2
        twin_extent = [-tw, tw, th, -th]
        profiles = {
            a: {
                "measured": _screen_profile(shown, j, pixel * k),
                "twin": _screen_profile(modeled_image, j, pixel * k * b),
            }
            for a, j in (("x", 0), ("y", 1))
        }
        frame = "screen"
    else:
        k = max(1, math.ceil(max(image.shape) / MAX_IMAGE_SIDE))
        shown = _downsample(image, k)
        # the twin's, centered on its centroid like the measured window is on its beam, in bins of `_bins()`
        b = _bins(beam, pixel * k, bin_pixels)
        ts = tuple(math.ceil(n / b) for n in shown.shape)
        modeled_image = awa_twin.render(
            beam,
            pixel * k * b,
            ts,
            (modeled["centroid_x_mm"] or 0.0, modeled["centroid_y_mm"] or 0.0),
        )
        extent = None
        twin_extent = _extent(ts, pixel * k * b, None)
        profiles = {
            "x": {
                "measured": _profile(
                    shown, 0, pixel * k, measured["centroid_x_mm"] or 0.0
                ),
                "twin": _profile(modeled_image, 0, pixel * k * b, 0.0),
            },
            "y": {
                "measured": _profile(
                    shown, 1, pixel * k, measured["centroid_y_mm"] or 0.0
                ),
                "twin": _profile(modeled_image, 1, pixel * k * b, 0.0),
            },
        }
        frame = "beam"
    t = datetime.datetime.fromtimestamp(m["time"])
    return {
        "value": m["value"],
        "time": t.isoformat(sep=" ", timespec="seconds"),
        "launch": hints.launch_group(t),
        "scanned": d["scanned"],
        "shots": m["shots"],
        "display_pixel_mm": pixel * k,
        # `screen`: both images over the whole screen, in mm from its center (y up), each beam where it is; `beam`
        # (a scan file's, with no screen geometry): each centered on its own beam
        "frame": frame,
        "measured": {
            **measured,
            "kind": m["image_kind"],
            "image": _normalized(shown),
            "peak": float(shown.max()),
            "extent_mm": extent or _extent(shown.shape, pixel * k, measured),
        },
        "twin": {
            **modeled,
            "image": _normalized(modeled_image),
            "peak": float(modeled_image.max()),
            "extent_mm": twin_extent,
            # the twin's histogram's bin [mm] (`_bins()`)
            "bin_mm": pixel * k * b,
        },
        "profiles": profiles,
        "numbers": _numbers(measured, modeled, _charge(m), m["position_mm"], offset),
        "position": {
            "measured": m["position_mm"],
            "twin": (
                None
                if lost
                else {"x": modeled["centroid_x_mm"], "y": modeled["centroid_y_mm"]}
            ),
            "offset": offset,
        },
        # why the twin has no beam to show (None if it has one)
        "error": lost,
        # the twin's screen of the step's camera (a centering run's steps are on several)
        "screen": s,
        "settings": _settings(
            d,
            m,
            edits,
            pixel,
            twin.defaults(),
            knobs,
            twin.positions() if hasattr(twin, "positions") else {},
            {"gains": gains, "parts": parts},
            carried or {},
            hinted or {},
        ),
    }


def _screen_profile(image: numpy.ndarray, axis: int, pixel_mm: float) -> dict:
    """The sum of a screen image (`preprocess.measure()`'s screen image, first row the top) along `axis` (0 for the x profile, 1 for y) to a
    peak of 1, with its positions [mm] from the screen's center (x across, y up)."""
    p = numpy.nan_to_num(image).sum(axis=axis)
    m = (numpy.arange(p.size) - (p.size - 1) / 2.0) * pixel_mm
    return {"mm": m if axis == 0 else -m, "value": p / p.max() if p.max() > 0 else p}


def _settings(
    d: dict,
    m: dict,
    edits: dict,
    pixel: float,
    defaults: dict,
    ran: dict,
    positions: dict,
    trims: dict,
    carried: dict,
    hinted: dict,
) -> list:
    """The settings table: `{name, key, device, unit, logged, logged_from, logged_unit, twin, kick, edited, editable,
    scanned, note}` for
    each of the twin's knobs (`twin.KNOBS`, in the beamline's order), the trim kick per ampere, the camera's pixel size,
    and last the other logged PVs the twin does not use. `key` is the name of the edit, None if there is none; `device`
    the run file's device and entry the knob's logged value is from (`pv_map.run_devices()`, e.g. "XCZ1001 bctrl"),
    None if nothing logs it; an unused PV's row is named for the twin's element it belongs to (`_element()`; its
    `entry`, the logged name, if none), its `device` its run-file device and entry; `twin`
    is what the twin ran with: the edit, else `ran` (the step's knobs as `_result()` gave them to the twin: the
    `hinted` one, `Viewer._hinted()`, noted, else the logged value, else the value `carried` from an earlier step,
    `Viewer._carry()`), else the nominal one. `logged` is the step's, else the `carried` one with `logged_from`
    "previous". Only the knobs and logged PVs that act on the beam at the
    step's screen are listed (`_upstream()`, by `positions`, {element: z [m]}). A trim's row is logged as its
    setpoint [A], notes its kick per ampere, and has its `kick`'s parts (`trims`' `parts`, `_trim_parts()`; None for
    any other row), whose sum is its `twin`; the trim kick per ampere's row is an edit of every trim's, blank until
    edited.
    """

    def _note(k, note):
        if k in hinted:
            note = "; ".join(
                x
                for x in (note, "the hints' (hints.yaml), in place of the logged")
                if x
            )
        if k == awa_twin.CHARGE_KNOB:
            s = hints.charge_scale(datetime.datetime.fromtimestamp(m["time"]))
            note = "; ".join(
                x
                for x in (
                    note,
                    f"x {s:g} (hints.yaml)" if s != 1.0 else "",
                    f"to the nearest {pv_map.RUN_CHARGE_STEP_PC:g} pC",
                )
                if x
            )
        if (
            k.endswith("_current")
            and (s := pv_map.solenoid_scale(k.removesuffix("_current"))) != 1.0
        ):
            note = "; ".join(
                x for x in (note, f"the logged current x {s:g} (hints.yaml)") if x
            )
        if k in trims["gains"]:
            g = trims["gains"][k]
            note = "; ".join(
                x
                for x in (
                    note,
                    f"setpoint kick: {g[0]:.3f} T*mm/A ({g[1]}) x the setpoint",
                )
                if x
            )
        if d["scanned"] and k.startswith(f"{d['scanned']}_"):
            return "; ".join(
                x for x in ("scanned", note if k in trims["gains"] else "") if x
            )
        return note

    devices = pv_map.run_devices()
    rows = [
        {
            "name": label,
            "key": k,
            "device": devices.get(k),
            "unit": unit,
            "logged": _logged(k, m["currents"].get(k, carried.get(k)), m),
            "logged_from": (
                "previous" if k in carried and k not in m["currents"] else None
            ),
            "logged_unit": "A" if k in trims["gains"] else unit,
            "twin": (
                ran.get(k, defaults[k])
                if k in trims["parts"]
                else edits.get(k, ran.get(k, defaults[k]))
            ),
            "kick": trims["parts"].get(k),
            "edited": k in edits
            or any(x["edited"] for x in trims["parts"].get(k, {}).values()),
            "editable": True,
            "scanned": bool(d["scanned"]) and k.startswith(f"{d['scanned']}_"),
            "note": _note(k, note),
        }
        for k, (label, unit, note) in awa_twin.KNOBS.items()
        if _upstream(k, m["twin_screen"], positions)
    ]
    unused = [
        {
            # the twin's element it belongs to, its run-file device and entry under it (as the knobs' rows)
            "name": _element(k) or k,
            "key": None,
            "entry": k,
            "device": " ".join(k.split("/")[1:]) if k.count("/") == 2 else None,
            "unit": "",
            "logged": v,
            "twin": None,
            "edited": False,
            "editable": False,
            "scanned": False,
            "note": _unused_note(k),
        }
        for k, v in sorted(m["logged"].items())
        if k not in pv_map.SOLENOIDS and k not in (pv_map.CHARGE_PV, pv_map.RUN_CHARGE)
        # a knob's own entry (its row's `device`) is used
        and " ".join(k.split("/")[1:]) not in devices.values()
        and _upstream(k, m["twin_screen"], positions)
    ]
    rows.append(
        {
            "name": "trim kick per ampere",
            "key": TRIM_KNOB,
            "device": None,
            "unit": "T*mm/A",
            "logged": None,
            "twin": edits.get(TRIM_KNOB),
            # unedited, the twin runs each trim at its own (its row's)
            "placeholder": "per trim",
            "edited": TRIM_KNOB in edits,
            "editable": True,
            "scanned": False,
            "note": "an edit is every trim's kick per ampere, in place of each trim's own (on its row)",
        }
    )
    rows.append(
        {
            "name": "pixel size",
            "key": PIXEL_KNOB,
            "device": None,
            "unit": "mm",
            "logged": m["pixel_mm"],
            "twin": pixel,
            "edited": PIXEL_KNOB in edits,
            "editable": True,
            "scanned": False,
            "note": "scales the measured image only",
        }
    )
    return rows + unused


def _shifted(position: dict) -> dict:
    """The twin's {x, y} of `position` (a result's) plus its screen's fitted offset, if any; None if the twin lost the
    beam."""
    if position["twin"] is None:
        return None
    o = position["offset"] or {"x": 0.0, "y": 0.0}
    return {a: position["twin"][a] + o[a] for a in ("x", "y")}


def _supported(d: dict, scan: str) -> None:
    """Raises ValueError if the twin has no screen for `scan`'s camera (EYG1)."""
    if d["screen"] is None:
        raise ValueError(f"{scan}: the twin has no screen for its camera")


def _trim_parts(knobs: dict, edits: dict, steering: dict) -> dict:
    """Each trim's kick [T*mm] in its parts: {knob: {setpoint, steering}}, each part {key (its edit's), value, edited,
    set}: `setpoint` its setpoint's kick (`knobs`', the setpoint times its kick per ampere), `steering` the
    calibration's steady kick (`steering`); an edit replaces a part.
    `set` is whether the part has a value (logged, carried, fitted or edited): a trim with none is left at the twin's
    nominal."""
    res = {}
    for k in EDIT_KNOBS:
        if "_strength_" not in k:
            continue
        res[k] = {
            p: {
                "key": e,
                "value": edits.get(e, v.get(k, 0.0)),
                "edited": e in edits,
                "set": e in edits or k in v,
            }
            for p, e, v in (
                ("setpoint", k, knobs),
                ("steering", f"{k}.steering", steering),
            )
        }
    return res


def _trim_scale(fit_values: dict | None) -> float:
    """The trim kick per ampere [T*mm/A] the steps run with: the fit's, else the twin's default."""
    return pv_map.TRIM_T_MM_PER_A if fit_values is None else fit_values["scale"]


def _unused_note(key: str) -> str:
    """Why the twin does not use a logged entry, where it is not plain: a klystron's LLRF readbacks (the linacs'
    amplitudes are used, to turn them off: they are not unused)."""
    p = key.split("/")
    if (
        len(p) != 3
        or p[0] != "cavities"
        or p[1] not in pv_map.KLYSTRONS
        or p[2] not in ("amplitude", "phase")
    ):
        return ""
    return "not calibrated to the twin's " + ("phase" if p[2] == "phase" else "field")


def _upstream(key: str, screen: str, positions: dict) -> bool:
    """Whether the element of `key` (a twin knob, `DT1_strength_x`, or a logged PV, `magnets/XCZ1001/bact`,
    `cavities/K3/phase`: a klystron's first linac, `pv_map.KLYSTRONS`) is upstream of `screen` by `positions` ({element:
    z [m]}); EYG1's beam is the twin's at `twin.EEX_FROM`, and the EEX dipole's knob and PV are EYG1's alone. True if
    the screen's or the element's position is not known."""
    p = key.split("/")
    if key == "EEX_D1_P_MeV" or p[:2] == ["magnets", "DPZ2001"]:
        return screen == "EYG1"
    if p[0] == "cavities" and p[1] in pv_map.KLYSTRONS:
        e = pv_map.KLYSTRONS[p[1]]["linacs"][0]
    elif p[0] == "magnets":
        e = (pv_map.RUN_SOLENOIDS.get(p[1]) or pv_map.RUN_TRIMS.get(p[1], "")).split(
            "_"
        )[0]
    else:
        e = key.split("_")[0]
    z = positions.get(awa_twin.EEX_FROM if screen == "EYG1" else screen)
    return z is None or e not in positions or positions[e] <= z


def _varied(steps: list) -> int:
    """How many trims vary over `steps` (their `currents`' `_strength_` knobs), by more than 1e-6: a centering run moves
    two, a trim scan one, a solenoid scan none (the charge and the readbacks' noise are not settings).
    """
    k = {n for m in steps for n in m["currents"] if "_strength_" in n}
    return sum(
        1
        for n in k
        if (v := [m["currents"][n] for m in steps if n in m["currents"]])
        and max(v) - min(v) > 1e-6
    )


if __name__ == "__main__":
    main()
