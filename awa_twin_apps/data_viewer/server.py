"""AWA data viewer: browse AWA screen data step by step, without the twin.

Run `awa-data-viewer DATA [--port N]` and open http://127.0.0.1:8060. `DATA` is a directory of scan
files or run files (`awa_twin_apps.scans.datasets()`): each dataset is a list of steps, each step a
camera frame (the mean of its shots) and every logged value. The page shows the frame, the beam's
position, the values of the step (those that changed since the previous step highlighted) and a
chart of the values you pick against the step.

The frame is shown as the camera saved it (`raw`, the file's `background`, the file's `processed`
image) or `clean`: the mean raw frame less a block-median background, which does not need a
background frame (the saved backgrounds of the centering runs often hold the beam), smoothed. The
beam's position is the centroid of the bright core of the clean frame, inside the screen circle.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import http
import http.server
import json
import math
import mimetypes
import pathlib
import threading
import urllib.parse

import numpy
import scipy.ndimage

from awa_twin_apps import beam_image
from awa_twin_apps import geometry
from awa_twin_apps import layout
from awa_twin_apps import scans
from awa_twin_apps import synthetic_camera
from awa_twin_apps import preprocess
from awa_twin_apps import pv_map
from awa_twin_apps import titles
from awa_twin_apps import twin as awa_twin

# the side, in pixels, of the blocks whose median is the clean frame's background

DEFAULT_PORT = 8060

# the largest side, in pixels, of an image sent to the browser; larger ones are block-averaged
MAX_IMAGE_SIDE = 400

# the steps whose cleaned frames, positions and stacks a viewer keeps (`Viewer._beam()`)
BEAMS_KEPT = 16

MODES = ("clean", "improved", "fit", "raw", "processed", "background")
# the views of the improved stack: `fit` is the one the beam's position and trust are measured on
# (`preprocess.POSITIONED`, as `awa-preprocess` measures them), in the camera's pixels at full resolution, masked,
# whatever the page's options
STACKED = ("improved", "fit")
# the frames the improved image is shown in: the camera's pixels, or the beam's (x across, y up, mm: `_beam_frame()`)
FRAMES = ("beam", "camera")

STATIC = pathlib.Path(__file__).resolve().parent / "static"

VIEWER = None


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        try:
            b = api(VIEWER, u.path, urllib.parse.parse_qs(u.query))
        except (KeyError, IndexError, TypeError, ValueError) as e:
            return self._send(
                json.dumps({"error": str(e)}).encode(),
                "application/json",
                status=http.HTTPStatus.BAD_REQUEST,
            )
        if b is None:
            return self._static(u.path)
        self._send(b, "application/json")

    def log_message(self, format, *args):  # quieter than the default: errors only
        pass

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
    """The datasets under a directory, and their steps' frames and tables."""

    def __init__(
        self,
        data: pathlib.Path,
        beamline: list | None = None,
        datasets: dict | None = None,
        store=None,
    ):
        """The datasets under `data` (`scans.datasets()`, unless `datasets` has them already), what their frames share
        kept in `store` (`preprocess.Store`, default the data's)."""
        self._beamline = _devices(beamline or [])
        self._data = scans.datasets(data) if datasets is None else datasets
        self._lock = threading.Lock()
        self._tables = {}
        self._data_dir = pathlib.Path(data)
        self._beams = {}
        # a lock per table being made (`table()`)
        self._building = {}
        self._geometry = None
        self._statics = {}
        self._store = store or preprocess.Store(self._data_dir)

    def datasets(self) -> dict:
        """The datasets, `{datasets: [{scan, title, steps, kind, screen, comment, setting, values, background}]}`
        (`title` as every viewer's selector shows it, `titles.dataset()`; `background` whether the file has a background
        frame), and
        the beamline's elements, `beamline`: `{name, kind, zone, z_m, width_m, pvs, camera}`, with
        `pvs` the table's names of the element's devices and `camera` the screen they are of.
        """
        res = []
        for n, s in self._data.items():
            r = beam_image.read_step(s[0]) if s else None
            res.append(
                {
                    "scan": n,
                    "title": (
                        titles.dataset(n, s, self._store.dataset(n, s)["steps"])[
                            "title"
                        ]
                        if s
                        else n
                    ),
                    "steps": len(s),
                    "kind": "run" if s and s[0].entry else "scan",
                    "screen": r and r.metadata.get("screen_name"),
                    "comment": r and r.metadata.get("comment"),
                    "setting": s[0].setting if s else None,
                    "values": [x.value for x in s],
                    # read from its first step: the steps of a dataset come from one file
                    "background": r is not None and r.background is not None,
                }
            )
        return {"datasets": res, "beamline": self._beamline}

    def geometry(self, group: int | None = None) -> dict:
        """The screens' geometry (`geometry.check()` of each screen and calibration): `{groups:
        [{screen, calibration, steps, datasets, fit, file_strength, delta_px, delta_mm,
        radius_ratio, verdict}]}`. With `group`, also its `image` (the median frame's local contrast
        less its shrinking, `downsample`, `shape`), to draw the file's circle and the fit on.
        Reading the frames takes about 20 s; it is done once, on the first call."""
        with self._lock:
            if self._geometry is None:
                g = geometry.groups(self._data_dir)
                self._geometry = [
                    {**x, "check": geometry.check(x["median"], x["calibration"])}
                    for x in g
                ]
        res = {
            "groups": [
                {
                    "screen": x["screen"],
                    "calibration": x["calibration"],
                    "steps": len(x["steps"]),
                    "datasets": sorted({n for n, _ in x["steps"]}),
                    **x["check"],
                }
                for x in self._geometry
            ]
        }
        if group is not None:
            if not 0 <= group < len(self._geometry):
                raise IndexError(f"no geometry group {group}")
            k = geometry.SHRINK
            im = geometry.local_contrast(
                _downsample(self._geometry[group]["median"], k)
            )
            res["image"] = numpy.round(im, 1)
            res["downsample"] = k
            res["shape"] = list(self._geometry[group]["median"].shape)
        return res

    def shots(self, scan: str, index: int, opts: tuple = beam_image.DEFAULTS) -> dict:
        """The shots of step `index` of `scan`: `{shots, median}`, `shots` one `{shot, position, ict,
        outlier}` per shot, `median` the step's beam (`beam_image.step_median()`) from the shots that are not outliers
        (`beam_image._outliers()`)."""
        b = self._beam(scan, index, opts)
        r, p, o = b["r"], b["positions"], b["outliers"]
        ict = next((v for k, v in r.readbacks.items() if k.startswith("icts/")), None)
        return {
            "scan": scan,
            "step": index,
            "shots": [
                {
                    "shot": i,
                    "position": p[i],
                    "ict": None if ict is None else float(ict[i]),
                    "outlier": o[i],
                }
                for i in range(r.images.shape[0])
            ],
            "median": beam_image.step_median(p, o),
        }

    def step(
        self,
        scan: str,
        index: int,
        mode: str,
        mask: bool,
        shot: int | None = None,
        opts: tuple = beam_image.DEFAULTS,
        frame: str = "camera",
        full: bool = False,
    ) -> dict:
        """Step `index` of `scan`: its frame in `mode` (of shot `shot`, the mean of the shots if
        None), the beam's position in it and the camera's geometry (`pixel_mm`, `center` (row,
        column), `radius` [px]), the backgrounds that act on it (`backgrounds`), the beam's position in the beam's
        frame (`beam_position`: the camera's quarter turn and `synthetic_camera.CAMERAS`' angle taken back) and, in
        the improved view, its sizes there (`sizes`: `synthetic_camera.sizes()`) and the fit's center there
        (`fit_center`).

        `mode` "fit" is the improved stack the beam's position and trust are measured on (cleaned as
        `preprocess.POSITIONED`, as `awa-preprocess` measures them): `opts`, `mask`, `shot`, `frame` and `full` are not
        the page's to choose there, it is the camera's pixels at full resolution, outside the screen masked, the beam's
        position the one the trims' fits use (`preprocess.Store.dataset()`'s), its Gaussian fit that stack's. (The size
        fits' image is the stack cleaned as `preprocess.MEASURED`.)

        With `frame` "beam" the improved image (and its saturated pixels) is sent in the beam's frame (`_beam_frame()`:
        resampled for the eye; the fit and the numbers are the camera's pixels'), its grid in `axes` [mm]; `frame` in
        the answer says which it is (the camera's for the other views and a screen with no geometry). With `full` the
        raw frame is sent at the camera's resolution, not block-averaged, so its interlacing shows.

        Raises:
            ValueError: an unknown `mode` or `frame`"""
        if mode not in MODES:
            raise ValueError(f"unknown image mode: {mode}")
        if frame not in FRAMES:
            raise ValueError(f"unknown frame: {frame}")
        if mode == "fit":
            opts, mask, shot, frame = preprocess.POSITIONED, True, None, "camera"
        s = self._steps(scan)
        b = self._beam(scan, index, opts, mode in STACKED)
        r, m, clean = b["r"], b["mask"], b["clean"]
        if shot is not None and not 0 <= shot < r.images.shape[0]:
            raise IndexError(f"{scan} step {index} has no shot {shot}")
        fit, position, sat = None, None, None
        if mode in STACKED:
            imp = b["improved"]
            if imp is None:
                # no shot with a beam to stack: the mean frame, cleaned, with no beam marked
                i = clean(r.images.mean(axis=0))
            else:
                # clipped as the camera read it: the twin's image is to be clipped the same way, not the data's filled
                i, fit, position = imp["image"], imp["fit"], imp["position"]
                sat = imp["saturated"]
                if mode == "fit":
                    # the position the fits use, kept by `awa-preprocess` (the stack's, measured the same way)
                    x = self._kept(scan, index)
                    position = (x and x["step"].get("position")) or position
        else:
            i = _frame(r, mode, m, shot, clean)
        if i is None:
            raise ValueError(f"{scan} step {index} has no {mode} image")
        if mask and m is not None and i.shape == m.shape:
            i = numpy.where(m, i, numpy.nan)
        axes = None
        if frame == "beam" and mode == "improved" and _has_geometry(r.metadata):
            i, sat, axes = _beam_frame(i, sat, r.metadata)
        k = (
            1
            if (full and mode == "raw") or mode == "fit"
            else max(1, math.ceil(max(i.shape) / MAX_IMAGE_SIDE))
        )
        p = position or (
            None
            if mode in STACKED
            else (
                beam_image.step_median(b["positions"], b["outliers"])
                if shot is None
                else b["positions"][shot]
            )
        )
        return {
            "scan": scan,
            "step": index,
            "mode": mode,
            "value": s[index].value,
            "time": s[index].time,
            "shots": int(r.images.shape[0]),
            "shot": shot,
            "screen": r.metadata.get("screen_name"),
            "comment": r.metadata.get("comment"),
            "pixel_mm": r.metadata.get("resolution"),
            "center": r.metadata.get("center"),
            "radius": r.metadata.get("radius"),
            "calibration_note": r.metadata.get("calibration_note"),
            "image": numpy.round(_downsample(i, k), 1),
            # the improved image's saturated pixels (`beam_image.improved()`), as the fraction of each block of the image sent
            "saturated": (
                None
                if sat is None
                else numpy.round(_downsample(sat.astype(float), k), 2)
            ),
            # a shot's pixels at `beam_image.SATURATED_COUNTS` or more inside the screen's circle, as the camera saved them
            "saturated_pixels": (
                None
                if shot is None
                else int(
                    (
                        (r.images[shot] >= beam_image.SATURATED_COUNTS)
                        & (True if m is None else m)
                    ).sum()
                )
            ),
            # whether the frame of the step (or of the shot) is interlaced (`beam_image.interlace()`): the clean frame is de-interlaced
            "interlace": beam_image.interlace(
                r.images.mean(axis=0) if shot is None else r.images[shot], m
            ),
            "downsample": k,
            "shape": list(i.shape),
            "background_note": b["note"],
            # whether the step has a background to choose (`beam_image.cleaner()`), and which: with no file background
            # free of the beam only `away` changes anything
            "background_choice": b["clean"].file_background,
            "backgrounds": (
                list(beam_image.BACKGROUNDS)
                if b["clean"].file_background
                else ["away", "none"]
            ),
            "fit": fit,
            "sizes": _sizes(imp if mode in STACKED else None, r.metadata),
            # the improved view has the step's beam only if the stack has one (`beam_image.improved()`)
            "position": p,
            "beam_position": _beam_position(p, r.metadata),
            "fit_center": _beam_position(fit, r.metadata) if fit else None,
            "frame": "beam" if axes else "camera",
            # the beam frame's grid, of the image as sent (after `downsample`): x of its first column and the step, y of
            # its first row and the step (negative: y up) [mm]
            "axes": (
                None
                if axes is None
                else {
                    "x0": axes["x0"] + (k - 1) * axes["dx"] / 2,
                    "dx": axes["dx"] * k,
                    "y0": axes["y0"] + (k - 1) * axes["dy"] / 2,
                    "dy": axes["dy"] * k,
                }
            ),
        }

    def table(
        self, scan: str, opts: tuple = beam_image.DEFAULTS, fits: bool = False
    ) -> dict:
        """The values of every step of `scan`: `{value, time, flags, found, pvs: {name: [per step]}}`, `found` each step's
        beam (row, column, width [px], peak [counts]) or None.

        The beam's columns are of the step's good shots (`beam_image.step_median()`): `beam x [mm]` and `beam y [mm]` (x
        across the image, y up it, with the screen's center known), `beam spread x [mm]` and `y` (the shots' standard
        deviation), `beam rms [mm]` (its size) and `beam shots used`. `flags` is each step's list of quality flags
        (`beam_image._position()`'s, `outliers` if shots were left out, and `no beam`, `diffuse`, `no fit` and `jump` from
        `beam_image.untrust()`).

        The Gaussian fits take most of the time, so they are made only if `fits` (`fits` of the result says if they
        were): the `sigma`, `rms10` and `halo` columns, the `no fit` flag, `no beam` for a stack with no beam in it, and
        `beam trusted` (1 for a step to calibrate on, 0 for one with a flag of `beam_image.UNTRUSTED`), which is not
        known without them. Built on first use, then kept; a table with the fits serves a request without. It is made
        outside the viewer's lock, so steps are served while it is (the data viewer makes the fits in the background):
        one request makes it and the others wait for it."""
        k = (scan, opts, fits)
        with self._lock:
            t = self._tables.get((scan, opts, True)) or self._tables.get(k)
            if t is not None:
                return t
            b = self._building.setdefault(k, threading.Lock())
        with b:
            with self._lock:
                t = self._tables.get(k)
            if t is None:
                # kept with the data (`preprocess.Store.table()`): seconds a dataset
                t = self._store.table(scan, self._steps(scan), opts, fits)
                with self._lock:
                    self._tables[k] = t
        return t

    def trust(self, scan: str, index: int, opts: tuple = beam_image.DEFAULTS) -> dict:
        """Whether step `index` of `scan` is one to calibrate on, from its own fit, without the fits of every step:
        `{flags, trusted, fit}`, `flags` as the table's. `jump` needs the other steps' beams, which come from the table
        (`table()`, made without the fits if it has not been made with them): there a neighbor whose stack has no beam
        still has one. A step cleaned as `preprocess.POSITIONED` has the trust the fits use (`preprocess.Store.dataset()`:
        its neighbors' with their fits)."""
        k = self._kept(scan, index) if opts == preprocess.POSITIONED else None
        if k is not None:
            imp = self._beam(scan, index, opts, True)["improved"]
            return {
                "flags": k["trust"]["flags"],
                "trusted": k["trust"]["trusted"],
                "fit": (imp or {}).get("fit"),
            }
        t = self.table(scan, opts)
        imp = self._beam(scan, index, opts, True)["improved"]
        b = self._beam(scan, index, opts)
        _, f, x = beam_image.step_beam(
            beam_image.step_median(b["positions"], b["outliers"]), imp, True
        )
        found = [
            None if y is None else (y[0], y[1], y[2], True, y[3]) for y in t["found"]
        ]
        found[index] = x
        flags = [[] for _ in found]
        flags[index] = f + beam_image.marks(b["r"].metadata)
        beam_image.untrust(flags, found, t.get("cameras"))
        return {
            "flags": flags[index],
            "trusted": not any(y in beam_image.UNTRUSTED for y in flags[index]),
            "fit": (imp or {}).get("fit"),
        }

    def _beam(self, scan: str, index: int, opts: tuple, improved: bool = False) -> dict:
        """Step `index` of `scan` read and cleaned as `opts` says: `{r, mask, clean, note, positions, outliers}`
        (`beam_image.cleaner()`, `beam_image.shot_positions()`), and its stack `improved` (`beam_image.improved()`) if `improved`. The last `BEAMS_KEPT`
        steps are kept, so the views and the trust of a step share them."""
        k = (scan, index, opts)
        with self._lock:
            b = self._beams.get(k)
        if b is None:
            r = self._read(scan, index)
            m = beam_image.screen_mask(r.mean.shape, r.metadata)
            clean, note = beam_image.cleaner(r, m, opts, self._static(scan, opts))
            b = {"r": r, "mask": m, "clean": clean, "note": note}
        if improved and "improved" not in b and opts == preprocess.MEASURED:
            # kept by `awa-preprocess`: the stack the fits use
            x = self._kept(scan, index)
            if x is not None:
                b["improved"] = preprocess.stack(x["step"])
        if "positions" not in b and not (improved and "improved" in b):
            b["positions"], b["outliers"] = beam_image.shot_positions(
                b["r"], b["mask"], b["clean"]
            )
        if improved and "improved" not in b:
            b["improved"] = beam_image.improved(
                b["r"], b["mask"], b["clean"], b["positions"], b["outliers"]
            )
        with self._lock:
            self._beams[k] = b
            while len(self._beams) > BEAMS_KEPT:
                self._beams.pop(next(iter(self._beams)))
        return b

    def _kept(self, scan: str, index: int) -> dict | None:
        """Step `index` of `scan` as `preprocess.Store.dataset()` keeps it: {step, trust}; None for a scan file's."""
        s = self._steps(scan)
        if s[index].entry is None:
            return None
        d = self._store.dataset(scan, s)
        return {"step": d["steps"][index], "trust": d["trust"][index]}

    def _read(self, scan: str, index: int) -> scans.StepData:
        s = self._steps(scan)
        if not 0 <= index < len(s):
            raise IndexError(f"{scan} has no step {index}")
        return beam_image.read_step(s[index])

    def _static(self, scan: str, opts: tuple) -> dict:
        """What `scan`'s frames share (`_static()`): read once, only if `opts` needs it."""
        if opts[0] not in ("away", "dataset") and not opts[1]:
            return {}
        if scan not in self._statics:
            # kept with the data (`preprocess.Store.frames()`): the beam-away background is seconds a dataset
            self._statics[scan] = self._store.frames(scan, self._steps(scan))
        return self._statics[scan]

    def _steps(self, scan: str) -> list:
        if scan not in self._data:
            raise KeyError(f"no dataset {scan}")
        return self._data[scan]


def api(viewer: Viewer, path: str, query: dict) -> bytes | None:
    """The JSON answer of `viewer` to the request of `path` (`/api/...`) with `query` (`urllib.parse.parse_qs()`'s),
    or None if `path` is not one of the API's. `/api/step` with `trust=1` also has the step's `trust` (`Viewer.trust()`).
    Raises KeyError, IndexError, TypeError or ValueError for a bad request."""
    q = query
    if path == "/api/datasets":
        v = viewer.datasets()
    elif path == "/api/geometry":
        v = viewer.geometry(int(q["group"][0]) if "group" in q else None)
    elif path == "/api/shots":
        v = viewer.shots(q["scan"][0], int(q["step"][0]), _options(q))
    elif path == "/api/step":
        v = viewer.step(
            q["scan"][0],
            int(q["step"][0]),
            q.get("mode", ["clean"])[0],
            q.get("mask", ["1"])[0] == "1",
            int(q["shot"][0]) if "shot" in q else None,
            _options(q),
            q.get("frame", ["camera"])[0],
            q.get("full", ["0"])[0] == "1",
        )
        if q.get("trust", ["0"])[0] == "1":
            v["trust"] = viewer.trust(
                q["scan"][0],
                int(q["step"][0]),
                preprocess.POSITIONED if v["mode"] == "fit" else _options(q),
            )
    elif path == "/api/table":
        v = viewer.table(q["scan"][0], _options(q), q.get("fits", ["0"])[0] == "1")
    else:
        return None
    return json.dumps(_clean(v), allow_nan=False).encode()


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("data", type=pathlib.Path, help="the directory of the AWA data")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument(
        "--twin-dir",
        type=pathlib.Path,
        help="the AWA twin's twin/ directory, whose zone source files give the beamline "
        + f"(default {awa_twin.TWIN_DIR}; none: no schematic)",
    )
    a = p.parse_args()
    m = preprocess.missing(a.data)
    if m:
        p.error(m)
    global VIEWER
    try:
        VIEWER = Viewer(a.data, _beamline(a.twin_dir))
    except ValueError as e:
        p.error(str(e))
    print(f"AWA data viewer: http://127.0.0.1:{a.port} (data {a.data})", flush=True)
    http.server.ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()


def _beam_frame(
    image: numpy.ndarray, saturated: numpy.ndarray | None, metadata: dict
) -> tuple:
    """(`image`, `saturated` (or None), axes) resampled onto the beam's frame for the eye: a grid of the camera's pixel size
    [mm] over the screen's circle, about its center, x across and y up (the first row the top), each point the camera's
    pixel there (`synthetic_camera.to_pixels()`: the quarter turn and the `CAMERAS` angle) linearly interpolated (the
    saturated pixels the nearest one), NaN off the frame; axes {x0, dx, y0, dy} [mm] of its first column and row.
    """
    c = synthetic_camera.camera(metadata)
    d = c["resolution"]
    n = int(math.ceil(c["radius"]))
    v = numpy.arange(-n, n + 1) * d
    x, y = numpy.meshgrid(v, v[::-1])
    rows, cols = synthetic_camera.to_pixels(c, x, y)
    i = scipy.ndimage.map_coordinates(
        image, [rows, cols], order=1, mode="constant", cval=numpy.nan
    )
    s = (
        None
        if saturated is None
        else scipy.ndimage.map_coordinates(
            saturated.astype(float), [rows, cols], order=0, mode="constant", cval=0.0
        )
        > 0.5
    )
    return (
        i,
        s,
        {"x0": float(v[0]), "dx": float(d), "y0": float(v[-1]), "dy": -float(d)},
    )


def _beam_position(position: dict | None, metadata: dict) -> dict | None:
    """The beam's {x, y} [mm] in the beam's frame (`synthetic_camera.to_beam()`: x across, y up, the camera's quarter
    turn and its `CAMERAS` angle taken back) at `position`'s pixel, or None with no position or no screen geometry.
    """
    if not position or not _has_geometry(metadata):
        return None
    x, y = synthetic_camera.to_beam(
        synthetic_camera.camera(metadata), position["row"], position["column"]
    )
    return {"x": float(x), "y": float(y)}


def _beamline(twin_dir) -> list:
    """The beamline's elements (`layout.elements()`), [] if the twin's sources are not found."""
    try:
        return layout.elements(awa_twin.twin_dir(twin_dir))
    except (ImportError, ValueError) as e:
        print(f"no beamline schematic: {e}", flush=True)
        return []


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


def _devices(beamline: list) -> list:
    """`beamline` with the table's names of each element's devices (`pvs`) and, for a screen, the
    data's camera (`camera`), from `pv_map.RUN_*`: a trim's setpoint, a solenoid's or quad's
    readback, a cavity's phase and amplitude."""
    pvs = {}
    for d, k in pv_map.RUN_TRIMS.items():
        pvs.setdefault(k.split("_")[0], []).append(f"magnets/{d}/bctrl")
    for d, e in pv_map.RUN_QUADS.items():
        pvs.setdefault(e.split("_")[0], []).append(f"magnets/{d}/bact")
    for d, e in pv_map.RUN_SOLENOIDS.items():
        pvs.setdefault(e, []).append(f"magnets/{d}/bact")
    for d, e in pv_map.RUN_CAVITIES.items():
        pvs.setdefault(e, []).extend(
            f"cavities/{d}/{p}" for p in ("amplitude", "phase")
        )
    cameras = {e: d for d, e in pv_map.RUN_SCREENS.items()}
    return [
        {**e, "pvs": sorted(pvs.get(e["name"], [])), "camera": cameras.get(e["name"])}
        for e in beamline
    ]


def _downsample(image: numpy.ndarray, k: int) -> numpy.ndarray:
    """`image` block-averaged by `k` in each direction (NaN where a block has any)."""
    if k == 1:
        return image
    r, c = image.shape[0] // k * k, image.shape[1] // k * k
    return image[:r, :c].reshape(r // k, k, c // k, k).mean(axis=(1, 3))


def _frame(
    r: scans.StepData,
    mode: str,
    mask: numpy.ndarray | None,
    shot: int | None = None,
    clean=None,
) -> numpy.ndarray | None:
    """The frame of `r` in `mode` for shot `shot` (the mean of the shots if None), or None if the
    step has none. A scan file has one processed image for all its shots."""
    if mode == "background":
        return r.background
    if mode == "processed":
        if shot is None or r.processed_shots is None:
            return r.processed
        return r.processed_shots[shot]
    m = r.images.mean(axis=0) if shot is None else r.images[shot]
    if mode == "clean":
        return clean(m) if clean else beam_image.clean_frame(m, mask)
    return m


def _has_geometry(metadata: dict) -> bool:
    return all(k in metadata for k in ("center", "radius", "resolution"))


def _options(q: dict) -> tuple:
    """The clean image's options (`beam_image.DEFAULTS`' form) of the query `q`.

    Raises:
        ValueError: an unknown background"""
    b = q.get("bg", [beam_image.DEFAULTS[0]])[0]
    if b not in beam_image.BACKGROUNDS:
        raise ValueError(f"unknown background: {b}")
    return b, q.get("pixels", ["0"])[0] == "1"


def _sizes(improved: dict | None, metadata: dict) -> dict | None:
    """`synthetic_camera.sizes()` of an improved stack (`beam_image.improved()`'s) in the beam's frame, or None with no
    fit or no screen geometry."""
    if not (improved and improved.get("fit")) or not _has_geometry(metadata):
        return None
    return synthetic_camera.sizes(improved, synthetic_camera.camera(metadata))


if __name__ == "__main__":
    main()
