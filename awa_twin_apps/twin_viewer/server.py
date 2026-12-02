"""AWA twin viewer: step through a recorded AWA scan and see the twin's prediction beside the data.

Run `awa-twin-viewer [data directory] [--twin-dir DIR] [--port N]` and open
http://127.0.0.1:8070. The data directory is required. The twin is
the repository's copy of `lume-rftrack`'s `examples/awa-zone-twin` (`awa_twin_apps.twin.TWIN_DIR`) as `awa_twin_apps.twin`
runs it (zones 1 and 2, and the EEX branch's EYG1): each step's logged settings, the calibration's trims, launch and
steering, the rest nominal (the gun at its fitted phase).

Each dataset (`scans.datasets()`) is a scan of a YAG1 solenoid; its steps are the scan's setpoints.
For a step, the twin is run with the step's logged solenoid currents, and its beam at YAG1 is
returned beside the camera's image: both are centered on their own beam, at the camera's pixel
size, with their rms sizes. A step is simulated when it is asked for, and cached.

A step can be run with edits (`/api/step?...&edits={"SolM_current": 260, "Gun_phid": 5}`): values
that replace what the twin runs with. The keys are the twin's knobs (`twin.KNOBS`: the cathode
bunch's charge, the solenoid currents, the Gun's and L1's power and phase, and the kicks of DT1
and DT2) and the
camera's pixel size (`pixel_mm`), which scales the measured image only. An edited solenoid current
replaces the logged one at every step, so editing the scanned solenoid makes every step the same;
a knob not edited is at its nominal value, or the logged one (the solenoid currents and the
charge). Any other key is refused.

A request with `quick=1` runs a second, quicker twin (`QUICK_PARTICLES` macroparticles, `QUICK_SPACE_CHARGE`): a
look at a setting in about 20 s, which the full twin then runs again when asked without it; each is cached apart. The
full twin is built on its first request (`awa-twin-viewer` starts with the quick one only): a full run is minutes.
`awa-twin-viewer` runs each twin in worker
processes (`twin_process.Pool`: RF-Track holds Python's lock while it tracks, and the server would answer nothing
meanwhile), and a request for another simulation stops the one under way (`_cancel()`): the newest request is the one
the page waits for.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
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
from awa_twin_apps import twin as awa_twin
from awa_twin_apps import twin_process

# the twin's image's bin [the shown image's pixels], and Scott's rule's factor, which caps it for a small beam
# (`_bins()`: 3.5 sigma N^(-1/4) for 2-D normal data)
BIN_PIXELS = 2
BIN_SCOTT = 3.5
DEFAULT_PORT = 8070
# The fit the viewer starts with.
FIT = (
    pathlib.Path(__file__).resolve().parent.parent / "fits" / "trim_calibration_12_tied.json"
)
# The twin's variables an edit may set.
EDIT_KNOBS = tuple(awa_twin.KNOBS)
# Simulated steps kept (edited and not); the oldest are dropped past it.
MAX_CACHE = 500
# The largest side, in pixels, of an image sent to the browser; larger images are block-averaged.
MAX_IMAGE_SIDE = 150
# Macroparticles the twin tracks per step.
PARTICLES = 2000
# The camera's pixel size [mm], which an edit may replace.
PIXEL_KNOB = "pixel_mm"
# the quick twin (`quick=1`): fewer macroparticles and the coarse space charge of lume-rftrack's own twin (an 8x8x16
# grid, a kick every 3 mm: about 25% small at YAG4 at 2 nC), for a look before the full run
QUICK_PARTICLES = 500
QUICK_SPACE_CHARGE = {"grid": (8, 8, 16), "dt_mm": 3}
# its RF-Track threads: 500 macroparticles track fastest on about 4 (10-14 s a step; 22-29 s on 12, 36 s on 16)
QUICK_THREADS = 4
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
            if u.path == "/api/curve":
                q = urllib.parse.parse_qs(u.query)
                return self._json(
                    VIEWER.curve(
                        q["scan"][0], json.loads(q.get("edits", ["{}"])[0]), _quick(q)
                    )
                )
            if u.path == "/api/step":
                q = urllib.parse.parse_qs(u.query)
                return self._json(
                    VIEWER.step(
                        q["scan"][0],
                        int(q["step"][0]),
                        json.loads(q.get("edits", ["{}"])[0]),
                        _quick(q),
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
        twin: what runs the twin: `run(currents)` returns an `awa_twin.Beam`; an
            `awa_twin.Twin`, or a function that builds one, called on the first request that needs it (its
            `n_particles` attribute, if it has one, is what `datasets()` says the twin has until then)
        fit_values (dict): a fit file as `fit.load()` returns it: the trim kick per ampere every
            step is run with (default `pv_map.TRIM_T_MM_PER_A`) and the screens' offsets, added to
            the twin's position to compare it with the data (default none)
        quick: a quicker twin, as `twin`, for the requests with `quick` (None: they run `twin`)
        store (preprocess.Store): where the steps' measurements are kept (default the data's, `preprocess.default_dir()`)
    """

    def __init__(self, data, twin, fit_values=None, quick=None, store=None):
        self.data = pathlib.Path(data)
        # each step measured once and kept (`preprocess.Store`: made on first use, beside the data by default)
        self._store = store or preprocess.Store(self.data)
        self._twin = twin
        self.quick_twin = quick
        self._build = threading.Lock()
        self._fit = fit_values
        self._steps = scans.datasets(self.data)
        self._cache = {}
        self._datasets = {}
        self._lock = threading.Lock()
        # one simulation at a time: a request for another stops the one under way (`_cancel()`)
        self._compute = threading.Lock()
        # the step being simulated, (scan, index, edits, quick), or None
        self._running = None

    def curve(self, scan: str, edits: dict, quick: bool = False) -> dict:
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
        q = self._quick(quick)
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
        return {
            # the quick twin's when there is one: the full twin is not built for a list of datasets
            "beamline": (self.quick_twin or self.twin).elements(),
            # the EEX branch to EYG1, drawn when its dataset is on view (None for a twin with no positions)
            "eex": _eex_geometry(self.quick_twin or self.twin),
            "data": str(self.data),
            "particles": getattr(self._twin, "n_particles", None),
            # the quick twin's, if there is one (`quick=1`)
            "quick": (
                None
                if self.quick_twin is None
                else {
                    "particles": getattr(self.quick_twin, "n_particles", None),
                    "space_charge": getattr(self.quick_twin, "space_charge", None),
                }
            ),
            "space_charge": getattr(self._twin, "space_charge", None),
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
                        "screen": d["screen"],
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

    def step(self, scan: str, index: int, edits: dict, quick: bool = False) -> dict:
        """The twin's beam and the measured image at `scan`'s step `index` with `edits` (see the
        module's docstring; computed if need be).

        Raises:
            KeyError: unknown `scan`
            IndexError: `index` is not a step of `scan`
            TypeError: `edits` is not an object
            ValueError: `edits` has a key that is not editable, or a value that is not a number
        """
        d = self._dataset(scan)
        if not 0 <= index < len(d["steps"]):
            raise IndexError(f"{scan} has {len(d['steps'])} steps")
        _supported(d, scan)
        e = _edits(edits)
        q = self._quick(quick)
        return self._step(scan, index, e, q)

    @property
    def twin(self):
        """The full twin, built on first use if it was given as a function that builds it."""
        with self._build:
            if not hasattr(self._twin, "run"):
                self._twin = self._twin()
            return self._twin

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
        for t in (self.quick_twin, self._twin):
            if hasattr(t, "cancel"):
                t.cancel()

    def _compute_step(self, key: tuple, d: dict, t: list | None) -> dict:
        """`_step()`'s run of the twin for `key`, one at a time (`_compute`).

        Raises:
            ValueError: the run was stopped for a newer request (`_cancel()`)
        """
        scan, index, edits, quick = key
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
                    self.quick_twin if quick else self.twin,
                    self._fit_for(scan),
                    self._carry(d["steps"][index]),
                    self._launch(scan, d["steps"][index]),
                    self._eex(scan, d, d["steps"][index]),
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
                quick=quick,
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
        e = (
            _scanned(steps)
            if self._steps[scan][0].entry is None
            else _run_scanned(self._steps[scan][0])
        )
        a = _axis(self._steps[scan][0], e)
        b = all(m["beam"] for m in steps)
        res = {
            "steps": steps,
            "scanned": e,
            "axis": a,
            "screen": steps[0]["twin_screen"],
            "beam": b,
            "title": f"{scan}: {a}" + ("" if b else " (RF off: no beam)"),
        }
        if self._steps[scan][0].entry is None:
            res["title"] = f"{scan}: scan of {e}"
        if res["screen"] is None:
            res["title"] += f" ({steps[0]['screen_name']}: not run)"
        with self._lock:
            return self._datasets.setdefault(scan, res)

    def _eex(self, scan: str, d: dict, m: dict) -> dict:
        """The knobs the hints give a dataset on EYG1 (an edit wins over them), else {}: the EEX dipole's
        (`hints.eex_p_mev()`) and, for the K2 scan (`hints.k2_scan()`), L1's and L2's phases from K2's readback less
        its crest, and zone 2's quads off (their readbacks there are not fields)."""
        if d["screen"] != awa_twin.EEX_SCREEN:
            return {}
        res = {awa_twin.EEX_KNOB: hints.eex_p_mev()}
        k = hints.k2_scan(scan)
        if k:
            p = m["logged"].get("cavities/K2/phase")
            if p is not None:
                res.update({n: p - k["crest_deg"] for n in ("L1_phid", "L2_phid")})
            if k["quads_off"]:
                res.update({n: 0.0 for n in awa_twin.KNOBS if n.startswith("DQ") and n.endswith("_K1")})
        return res

    def _fit_for(self, scan: str) -> dict | None:
        """The fit's values for `scan`: the K2 scan's EYG1 offset from the hints (`hints.k2_scan()`) added."""
        k = hints.k2_scan(scan)
        if not k or self._fit is None:
            return self._fit
        o = k["eyg1_offset_mm"]
        return {**self._fit, "offsets": {**self._fit["offsets"], awa_twin.EEX_SCREEN: {"x": o[0], "y": o[1]}}}

    def _history(self) -> dict:
        """The history of every trim, quad and solenoid knob any step recorded, as the twin's knob
        values: {knob: [(time, value), ...]}, in order of time. A trim's is in kicks at
        `pv_map.TRIM_T_MM_PER_A`."""
        res = {}
        for scan in self._steps:
            for m in self._dataset(scan)["steps"]:
                for k, v in m["currents"].items():
                    if "_strength_" in k or k.endswith(("_K1", "_current")):
                        res.setdefault(k, []).append((m["time"], v))
        return {k: sorted(h) for k, h in res.items()}

    def _launch(self, scan: str, m: dict) -> dict:
        """The kicks [T mm] at DT1 and DT2 that stand for the beam's launch in the run of `scan`'s step `m` (the
        calibration's `launch_kicks`, by the step's launch group, `hints.launch_group()`, else its scan), or {}."""
        k = (self._fit or {}).get("launch_kicks") or {}
        return k.get(hints.launch_group(datetime.datetime.fromtimestamp(m["time"])) or scan, {})

    def _quick(self, quick: bool) -> bool:
        """Whether a request for `quick` runs the quick twin: only if there is one."""
        return bool(quick) and self.quick_twin is not None

    def _step(self, scan: str, index: int, edits: tuple, quick: bool = False) -> dict:
        """The result of `scan`'s step `index` with `edits` (on the quick twin if `quick`), from the cache or simulated,
        the simulation under way, if it is another's, stopped first (`_cancel()`)."""
        key = (scan, index, edits, quick)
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
        "--fit",
        default=str(FIT),
        help="a calibration file (fits/; or an old `trim_fit` file): the trim kick per ampere every step is run with and each "
        "screen's offset, added to the twin's position (default %(default)s; 'none' for neither)",
    )
    p.add_argument("--particles", type=int, default=PARTICLES)
    p.add_argument(
        "--no-quick",
        action="store_true",
        help="no quick twin (`QUICK_PARTICLES`, `QUICK_SPACE_CHARGE`): every request runs the full one",
    )
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument(
        "--quick-threads",
        type=int,
        default=QUICK_THREADS,
        help="the quick twin's RF-Track threads (default %(default)s)",
    )
    p.add_argument(
        "--threads",
        type=int,
        default=None,
        help="the full twin's RF-Track threads (default the twin's)",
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
    print(
        (
            "building the quick twin (a minute or more)..."
            if not a.no_quick
            else "building the twin..."
        ),
        flush=True,
    )
    global VIEWER

    def _full():
        print("building the full twin (a minute or more)...", flush=True)
        return twin_process.Pool(
            {
                "path": a.twin_dir,
                "n_particles": a.particles,
                "threads": a.threads,
                "aperture_mm": a.aperture_mm,
            }
        )

    _full.n_particles = a.particles
    VIEWER = Viewer(
        a.data,
        # with a quick twin the full one is built when first asked for
        _full if not a.no_quick else _full(),
        fit_values=None if a.fit == "none" else fit.load(a.fit),
        quick=(
            None
            if a.no_quick
            else twin_process.Pool(
                {
                    "path": a.twin_dir,
                    "n_particles": QUICK_PARTICLES,
                    "threads": a.quick_threads,
                    "aperture_mm": a.aperture_mm,
                    "space_charge": QUICK_SPACE_CHARGE,
                }
            )
        ),
    )
    print(f"AWA twin viewer: http://127.0.0.1:{a.port} (data {a.data})", flush=True)
    http.server.ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()


def _axis(step: scans.Step, scanned: str | None) -> str:
    """The label of what a dataset's `value` is: the setting that varies, with its unit."""
    if step.entry is None:
        return f"{scanned} [A]"
    if step.setting is None:
        return "entry"
    _, d, pv = step.setting.split("/")
    return f"{d} phase [deg]" if pv == "phase" else f"{d} setpoint [A]"


def _bins(beam, pixel_mm: float) -> int:
    """How many of the shown image's pixels (`pixel_mm`) a bin of the twin's image is a side: `BIN_PIXELS`, but no
    more than Scott's rule for a histogram of 2-D normal data, `BIN_SCOTT` sigma N^(-1/4) (the beam's smaller rms, its
    macroparticles), at least 1: on the shown pixels a few hundred macroparticles are speckle, and Scott's bins alone
    are coarse."""
    n = beam.x_mm.size
    if n < 2:
        return 1
    s = min(float(beam.x_mm.std()), float(beam.y_mm.std()))
    return max(1, min(BIN_PIXELS, int(round(BIN_SCOTT * s * n ** -0.25 / pixel_mm))))


def _carried(history: list, time: float) -> float | None:
    """The last value in `history` ([(time, value)], in order of time) before `time`, else None."""
    v = None
    for t, x in history:
        if t >= time:
            break
        v = x
    return v


def _charge(measured: dict) -> float | None:
    """The beam charge [pC] a step logged (the mean of its shots), or None."""
    q = measured["logged"].get(
        pv_map.CHARGE_PV, measured["logged"].get(pv_map.RUN_CHARGE)
    )
    return None if q is None else round(q * pv_map.CHARGE_PC_PER_UNIT, 6)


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
        if k not in EDIT_KNOBS and k not in (PIXEL_KNOB, TRIM_KNOB):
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
    if edits.get(awa_twin.CHARGE_KNOB, 1) <= 0:
        raise ValueError(f"edits: {awa_twin.CHARGE_KNOB!r} must be positive")
    return tuple(sorted((k, float(v)) for k, v in edits.items()))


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
        k: (edits[TRIM_KNOB], "edited") if TRIM_KNOB in edits else (own[k], "the fit's") if k in own else (t, w)
        for k in awa_twin.KNOBS
        if "_strength_" in k
    }


def _image(m: dict) -> dict:
    """`m` (a step of `preprocess.Store.dataset()`, `preprocess.measure()`'s values) with its images: `image`, about
    the beam, measured, and `screen_image`, the whole screen, shown (`preprocess.load()`: read from its file).
    """
    return preprocess.load(m)


def _logged(knob: str, value: float | None) -> float | None:
    """The logged value of `knob`, whose twin value is `value` (`pv_map.settings()`'s): a gun solenoid's current with
    its calibration (`pv_map.solenoid_current()`) taken back out, a trim's setpoint [A] (its kick at
    `pv_map.TRIM_T_MM_PER_A`)."""
    if value is None:
        return value
    if "_strength_" in knob:
        return value / pv_map.TRIM_T_MM_PER_A
    if knob.removesuffix("_current") not in pv_map.GUN_SOLENOIDS:
        return value
    return value / hints.gun_solenoid_scale()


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
            "measured": measured["rms_x_mm"] / measured["rms_y_mm"],
            "twin": None if modeled["rms_x_mm"] is None else modeled["rms_x_mm"] / modeled["rms_y_mm"],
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


def _quick(q: dict) -> bool:
    """Whether the query `q` asks for the quick twin (`quick=1`)."""
    return q.get("quick", ["0"])[0] == "1"


def _result(
    d: dict, index: int, edits: dict, twin, fit_values=None, carried=None, launch=None, hinted=None
) -> dict:
    """The step's measured image and numbers, the twin's with the step's currents, its run's `launch` (kicks [T mm]
    added to the step's, `Viewer._launch()`), the calibration's steering (`fit_values`' `steering`, added to every
    trim's), the `hinted` knobs in place of what it logged (`Viewer._eex()`) and
    `edits`, and the settings table."""
    m = _image(d["steps"][index])
    pixel = edits.get(PIXEL_KNOB, m["pixel_mm"])
    gains = _gains(edits, fit_values)

    def _scale(k):
        return gains[k][0] / pv_map.TRIM_T_MM_PER_A

    offset = (
        (fit_values or {}).get("offsets", {}).get(d["screen"])
        if m["position_mm"]
        else None
    )
    knobs = {
        k: v * _scale(k) if "_strength_" in k else v
        for k, v in {**(carried or {}), **m["currents"]}.items()
    }
    knobs.update(hinted or {})
    steering = (fit_values or {}).get("steering", {})
    for k, v in [*(launch or {}).items(), *steering.items()]:
        knobs[k] = knobs.get(k, 0.0) + v
    beam = twin.run({**knobs, **{k: v for k, v in edits.items() if k in EDIT_KNOBS}}, d["screen"])
    # a beam lost before the screen: the measured image and a blank twin's, with the error
    lost = None if beam.x_mm.size else f"the twin lost the beam before {d['screen']}"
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
        b = _bins(beam, pixel * k)
        ts = tuple(math.ceil(n / b) for n in shown.shape)
        modeled_image = numpy.flipud(awa_twin.render(beam, pixel * k * b, ts, (-o["x"], -o["y"])))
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
        b = _bins(beam, pixel * k)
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
                "measured": _profile(shown, 0, pixel * k, measured["centroid_x_mm"]),
                "twin": _profile(modeled_image, 0, pixel * k * b, 0.0),
            },
            "y": {
                "measured": _profile(shown, 1, pixel * k, measured["centroid_y_mm"]),
                "twin": _profile(modeled_image, 1, pixel * k * b, 0.0),
            },
        }
        frame = "beam"
    return {
        "value": m["value"],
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
            "twin": None if lost else {"x": modeled["centroid_x_mm"], "y": modeled["centroid_y_mm"]},
            "offset": offset,
        },
        # why the twin has no beam to show (None if it has one)
        "error": lost,
        "settings": _settings(
            d,
            m,
            edits,
            pixel,
            twin.defaults(),
            knobs,
            twin.positions() if hasattr(twin, "positions") else {},
            {"gains": gains, "steering": steering, "launch": launch or {}},
            carried or {},
            hinted or {},
        ),
    }


def _run_scanned(step: scans.Step) -> str | None:
    """The twin's element that a run file's dataset varies, or None if it is not one the twin maps."""
    if step.setting is None:
        return None
    _, d, pv = step.setting.split("/")
    if pv == "phase":
        return pv_map.RUN_CAVITIES.get(d)
    if d in pv_map.RUN_SOLENOIDS:
        return pv_map.RUN_SOLENOIDS[d]
    return pv_map.RUN_TRIMS[d].split("_")[0] if d in pv_map.RUN_TRIMS else None


def _scanned(steps: list) -> str:
    """The twin's solenoid that a dataset scans: the one whose logged readback follows the
    setpoints."""
    return min(
        pv_map.SOLENOIDS.items(),
        key=lambda kv: sum(
            abs(s["logged"].get(kv[0], math.inf) - s["value"])
            / max(abs(s["value"]), 1.0)
            for s in steps
        ),
    )[1]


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
    """The settings table: `{name, key, pv, unit, logged, logged_from, logged_unit, twin, edited, editable, scanned,
    note}` for
    each of the twin's knobs (`twin.KNOBS`, in the beamline's order), the trim kick per ampere, the camera's pixel size,
    and last the other logged PVs the twin does not use. `key` is the name of the edit, None if there is none; `twin`
    is what the twin ran with: the edit, else `ran` (the step's knobs as `_result()` gave them to the twin: the
    `hinted` one, `Viewer._eex()`, noted, else the logged value, else the value `carried` from an earlier step,
    `Viewer._carry()`), else the nominal one. `logged` is the step's, else the `carried` one with `logged_from`
    "previous". Only the knobs and logged PVs that act on the beam at the
    dataset's screen are listed (`_upstream()`, by `positions`, {element: z [m]}). A trim's row is logged as its
    setpoint [A] and notes its kick per ampere and what is added to its kick (`trims`: `gains` {knob: (T*mm/A, where
    from)}, `steering` and `launch` {knob: T*mm}); the trim kick per ampere's row is an edit of every trim's, blank
    until edited.
    """

    def _note(k, note):
        if k in hinted:
            note = "; ".join(x for x in (note, "the hints' (hints.yaml), in place of the logged") if x)
        if k in trims["gains"]:
            g = trims["gains"][k]
            a = [f"{n} {v[k]:+.3f} T*mm" for n, v in (("+ steering", trims["steering"]), ("+ the run's launch", trims["launch"]))
                 if k in v]
            note = "; ".join(x for x in (note, f"{g[0]:.3f} T*mm/A ({g[1]}) x the setpoint", *a) if x)
        if d["scanned"] and k.startswith(f"{d['scanned']}_"):
            return "; ".join(x for x in ("scanned", note if k in trims["gains"] else "") if x)
        return note

    pvs = {f"{e}_current": pv for pv, e in pv_map.SOLENOIDS.items()}
    pvs.update({f"{e}_current": dev for dev, e in pv_map.RUN_SOLENOIDS.items()})
    pvs.update({k: dev for dev, k in pv_map.RUN_TRIMS.items()})
    pvs[awa_twin.CHARGE_KNOB] = (
        pv_map.RUN_CHARGE if pv_map.RUN_CHARGE in m["logged"] else pv_map.CHARGE_PV
    )
    rows = [
        {
            "name": label,
            "key": k,
            "pv": pvs.get(k, k),
            "unit": unit,
            "logged": _logged(k, m["currents"].get(k, carried.get(k))),
            "logged_from": "previous" if k in carried and k not in m["currents"] else None,
            "logged_unit": "A" if k in trims["gains"] else unit,
            "twin": edits.get(k, ran.get(k, defaults[k])),
            "edited": k in edits,
            "editable": True,
            "scanned": bool(d["scanned"]) and k.startswith(f"{d['scanned']}_"),
            "note": _note(k, note),
        }
        for k, (label, unit, note) in awa_twin.KNOBS.items()
        if _upstream(k, d["screen"], positions)
    ]
    unused = [
        {
            "name": k,
            "key": None,
            "pv": k,
            "unit": "",
            "logged": v,
            "twin": None,
            "edited": False,
            "editable": False,
            "scanned": False,
            "note": "",
        }
        for k, v in sorted(m["logged"].items())
        if k not in pv_map.SOLENOIDS
        and k not in (pv_map.CHARGE_PV, pv_map.RUN_CHARGE)
        and _upstream(k, d["screen"], positions)
    ]
    rows.append(
        {
            "name": "trim kick per ampere",
            "key": TRIM_KNOB,
            "pv": TRIM_KNOB,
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
            "pv": PIXEL_KNOB,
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


def _trim_scale(fit_values: dict | None) -> float:
    """The trim kick per ampere [T*mm/A] the steps run with: the fit's, else the twin's default."""
    return pv_map.TRIM_T_MM_PER_A if fit_values is None else fit_values["scale"]


def _upstream(key: str, screen: str, positions: dict) -> bool:
    """Whether the element of `key` (a twin knob, `DT1_strength_x`, or a logged PV, `magnets/XCZ1001/bact`,
    `cavities/K3/phase`: a klystron's first linac, `pv_map.KLYSTRONS`) is upstream of `screen` by `positions` ({element:
    z [m]}); EYG1's beam is the twin's at `twin.EEX_FROM`, and the EEX dipole's knob and PV are EYG1's alone. True if
    the screen's or the element's position is not known."""
    p = key.split("/")
    if key == "EEX_D1_P_MeV" or p[:2] == ["magnets", "DPZ2001"]:
        return screen == "EYG1"
    if p[0] == "cavities" and p[1] in pv_map.KLYSTRONS:
        e = pv_map.KLYSTRONS[p[1]]["linacs"][pv_map.LINACS_FROM][0]
    elif p[0] == "magnets":
        e = (pv_map.RUN_SOLENOIDS.get(p[1]) or pv_map.RUN_TRIMS.get(p[1], "")).split("_")[0]
    else:
        e = key.split("_")[0]
    z = positions.get(awa_twin.EEX_FROM if screen == "EYG1" else screen)
    return z is None or e not in positions or positions[e] <= z


def _varied(steps: list) -> int:
    """How many trims vary over `steps` (their `currents`' `_strength_` knobs), by more than 1e-6: a centering run moves
    two, a trim scan one, a solenoid scan none (the charge and the readbacks' noise are not settings)."""
    k = {n for m in steps for n in m["currents"] if "_strength_" in n}
    return sum(
        1
        for n in k
        if (v := [m["currents"][n] for m in steps if n in m["currents"]]) and max(v) - min(v) > 1e-6
    )


if __name__ == "__main__":
    main()
