"""The AWA data measured once and kept: per dataset, an HDF5 file of what the viewers would otherwise work out from the
raw frames every time they start or open it.

`Store.dataset()` is the measurement every program uses (`MEASURED`: the file's background, else the beam-away one, the hot and
dead pixels fixed): each step's logged values and twin settings, the improved stack (the good shots on the beam, in the
camera's pixels, and its saturated pixels: the viewers' sizes fit view), the same about its beam and over the
whole screen turned to the beam's orientation (the twin viewer's), the beam's position in the beam's frame, its Gaussian
fit and sizes (`measure()`; the fit's positions), and the steps' trust (`beam_image.dataset_table()` with the fits). `Store.frames()` and `Store.table()` are the data and image viewers': what the dataset's frames share
(`beam_image.dataset_frames()`: the median, the beam-away background, the hot and dead pixels) and the table of every
step (`beam_image.dataset_table()`, for each background asked for).

A file is made on first use and kept in the directory beside the data, a shared data directory's for each day's in it
(`default_dir()`), and made again when it is
stale: the data files changed (their size or time), or the code that makes it did (`implementation()`: a hash of this
module, `beam_image`, `pv_map`, `scans`, the hints and the quads' device YAML, and `VERSION` for what they do not
show). `awa-preprocess DATA` makes every
dataset's ahead of the viewers.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import functools
import hashlib
import json
import multiprocessing
import os
import pathlib
import re
import threading

import numpy

from awa_twin_apps import beam_image, hints, pv_map, scans
from awa_twin_apps import twin as awa_twin

# what the files' directory beside the data is called: `<data dir><DIR_SUFFIX>`, a shared data directory's
# `<name>-data` as `<name><DIR_SUFFIX>` (awa-data's awa-preprocessed, which its days' directories share)
DIR_SUFFIX = scans.PREPROCESSED_SUFFIX
# how a step is measured (`beam_image.cleaner()`'s opts): the file's background where it is usable, else the dataset's
# beam-away background (`beam_image.FILE_OR_AWAY`; the frame's level where the beam did not move away enough), the hot
# and dead pixels fixed (they change sizes by 3-12% on a few steps)
MEASURED = (beam_image.FILE_OR_AWAY, True)
# how a step's position and trust are measured (`_positioned()`, `beam_image.dataset_table()`): the file's background
# where it is trusted and free of the beam, else only the frame's level, the hot and dead pixels fixed. Not `MEASURED`'s beam-away background: on 2026-11-19 it
# held a beam that sat still (DYG2's lobe, DYG3's halo) and moved the centroids, and the fit was worse for it (YAG3 0.57
# against 0.66 mm rms), and widened beams near the screen's edge past its `edge` test (six steps); a centroid of the core
# needs no more background than that
POSITIONED = ("auto", True)
# the tables `awa-preprocess` makes ahead (`Store.table()`'s `opts` and `fits`): the ones the data and image viewers
# open with, without the fits (the image viewer judges a step's neighbors in the `MEASURED` one)
PREPARED_TABLES = ((("auto", False), False), (MEASURED, False))
# the environment variables that cap numpy's threads (its BLAS's): each worker of `main()` gets one
THREAD_LIMITS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
# a change to what is kept that the hashed modules do not show (the twin's default screen, `twin.SCREEN`; a format)
VERSION = 2
# the half side [px] of the image about the beam a step keeps (`measure()`: what the twin viewer's numbers are of)
WINDOW_PX = 100


class Store:
    """The preprocessed files of the datasets of `data` (a directory of `scans.datasets()`), in `out` (default
    `default_dir(data)`), each made on first use, kept in memory once read. A viewer's threads may ask for the same file
    at once: one makes it, the others wait for it (`_making()`)."""

    def __init__(self, data, out=None):
        self.data = pathlib.Path(data)
        self.out = pathlib.Path(out) if out else default_dir(self.data)
        self._lock = threading.Lock()
        self._datasets = {}
        self._frames = {}
        self._paths = {}

    def dataset(self, name: str, steps: list) -> dict:
        """`name`'s steps (`steps`, `scans.datasets()`'s) measured (`MEASURED`): {steps, trust}, each step
        `measure()`'s values with its images read when first asked for (`load()`, `stack()`), `trust` each step's
        {flags, trusted} (a run file's; None for a scan file)."""
        with self._lock:
            if name in self._datasets:
                return self._datasets[name]
        p = self._path(name, "")
        static = {} if steps[0].entry is None else self.frames(name, steps)
        with self._making(p):
            if not _fresh(p, steps):
                _write_dataset(p, steps, static)
            res = _read_dataset(p)
        with self._lock:
            return self._datasets.setdefault(name, res)

    def frames(self, name: str, steps: list) -> dict:
        """`beam_image.dataset_frames()` of `name`'s `steps`, from its file (made if need be)."""
        with self._lock:
            if name in self._frames:
                return self._frames[name]
        p = self._path(name, ".frames")
        with self._making(p):
            if not _fresh(p, steps):
                _write_frames(p, steps)
            res = _read_frames(p)
        with self._lock:
            return self._frames.setdefault(name, res)

    def table(
        self,
        name: str,
        steps: list,
        opts: tuple = beam_image.DEFAULTS,
        fits: bool = False,
    ) -> dict:
        """`beam_image.dataset_table()` of `name`'s `steps` cleaned as `opts` (with what the frames share,
        `frames()`, if `opts` needs it), with the fits if `fits`, from its file (made if need be): the data viewers'
        table of every step, and the steps' neighbors the image viewer judges a step's trust with.
        """
        p = self._path(name, _table_kind(opts, fits))
        static = (
            self.frames(name, steps)
            if opts[0] in ("away", "dataset", beam_image.FILE_OR_AWAY) or opts[1]
            else {}
        )
        with self._making(p):
            if not _fresh(p, steps):

                def _fill(f):
                    f["values"] = json.dumps(
                        beam_image.dataset_table(steps, opts, static, fits),
                        default=_json,
                    )

                _write(p, steps, _fill)
            import h5py

            with h5py.File(p, "r") as f:
                return json.loads(f["values"][()])

    def _making(self, path: pathlib.Path) -> threading.Lock:
        """The lock of the file `path`: held while it is checked, made and read, so it is made once."""
        with self._lock:
            return self._paths.setdefault(path, threading.Lock())

    def _path(self, name: str, kind: str) -> pathlib.Path:
        return self.out / f"{re.sub(r'[^A-Za-z0-9_.-]+', '_', name)}{kind}.h5"


def default_dir(data) -> pathlib.Path:
    """The directory the files of `data` are kept in: a shared data directory's, `<name><DIR_SUFFIX>` beside
    `<name>-data`, for it and every directory in it (awa-data's awa-preprocessed, for each day's too: one store, each
    dataset measured once, its files named by the dataset); else `<data><DIR_SUFFIX>` beside `data`.
    """
    d = pathlib.Path(data).resolve()
    for p in (d, *d.parents):
        if p.name.endswith("-data"):
            return p.parent / (p.name.removesuffix("-data") + DIR_SUFFIX)
    return d.parent / (d.name + DIR_SUFFIX)


def implementation() -> str:
    """What made the files: a hash of `VERSION` and what this module, `beam_image`, `pv_map`, `scans`,
    `synthetic_camera`, `hints.yaml` and the quads' device YAML (`pv_map.QUAD_DEVICES`: a step's quads' K1 come from
    it) say (`_meaning()`: not their comments, docstrings or layout, so a change to those leaves the files fresh).
    """
    from awa_twin_apps import synthetic_camera

    h = hashlib.sha256(str(VERSION).encode())
    for p in (
        *(
            pathlib.Path(m.__file__)
            for m in (beam_image, pv_map, scans, synthetic_camera)
        ),
        hints.PATH,
        pv_map.QUAD_DEVICES,
        pathlib.Path(__file__),
    ):
        h.update(_meaning(p, p.stat().st_mtime_ns))
    return h.hexdigest()[:16]


def load(m: dict) -> dict:
    """The step `m` (of `Store.dataset()`) with its images: `image` (about the beam, `WINDOW_PX`; a scan file's
    processed one) and `screen_image` (the whole screen; None for a scan file), read from its file the first time.
    """
    if "image" not in m:
        i, s = m["_load"]()
        m["screen_image"] = s
        # set last: another thread takes `image` as the sign the rest is there
        m["image"] = i
    return m


def main():
    p = argparse.ArgumentParser(
        description="Measure the AWA data once and keep it for the viewers"
    )
    p.add_argument("data", type=pathlib.Path, help="the directory of the data files")
    p.add_argument(
        "--out",
        type=pathlib.Path,
        help="where the files go (default beside the data: <name>-preprocessed for <name>-data and each"
        + " directory in it, else <data>-preprocessed)",
    )
    p.add_argument(
        "--force", action="store_true", help="make every file again, fresh or not"
    )
    p.add_argument(
        "--jobs",
        type=int,
        default=4,
        help="datasets made at once, a core each (default %(default)s)",
    )
    a = p.parse_args()
    s = Store(a.data, a.out)
    d = scans.datasets(s.data)
    print(
        f"{len(d)} datasets into {s.out} (implementation {implementation()})",
        flush=True,
    )
    # one thread each: numpy's own threads (one a core, in every process) would make jobs x cores of them. The workers
    # are started fresh (spawn), so they read the limit when they import numpy.
    for k in THREAD_LIMITS:
        os.environ[k] = "1"
    with concurrent.futures.ProcessPoolExecutor(
        a.jobs, mp_context=multiprocessing.get_context("spawn")
    ) as x:
        f = {x.submit(_make, s.data, s.out, n, a.force): n for n in d}
        bad = 0
        for r in concurrent.futures.as_completed(f):
            try:
                print(f"{f[r]}: {r.result()}", flush=True)
            except Exception as e:
                bad += 1
                print(f"{f[r]}: FAILED {type(e).__name__}: {e}", flush=True)
    if bad:
        raise SystemExit(f"{bad} datasets failed")


def measure(step: scans.Step, static: dict) -> tuple:
    """(values, image, screen_image) of `step`: what it logged and the camera saw, measured as `MEASURED` says with
    what the dataset's frames share (`static`, `Store.frames()`; `beam_image`: the screens' calibrations corrected, the
    frames de-interlaced and cleaned, the good shots stacked).

    `values`: the setpoint (`value`), the logged readbacks' means (`logged`; a run file's without the magnets and
    screens the twin does not map), the twin's knobs they give (`currents`, `pv_map.settings()`), the camera's pixel
    size (`pixel_mm`), `image_kind`, `shots`, the beam's position (`position`, `beam_image.step_median()`'s, cleaned as
    `POSITIONED`) and the same [mm] from the YAG's center in the beam's frame (`position_mm`: {x, y}, x across, y up;
    None with no beam), its Gaussian fit in the camera's pixels (`fit`), its
    sizes in the beam's frame (`sizes`, `synthetic_camera.sizes()`; None without a fit), the stack's beam and shots
    used (`stack`: {position, shots}, `beam_image.improved()`'s; None with no beam), whether the RF is on (`beam`), the
    twin's screen of the camera (`twin_screen`; None if the twin has none) and its name (`screen_name`), the step's
    `time`.

    A run file's image is the improved one (the good shots stacked on the beam, clipped where the camera saturated),
    cut to `WINDOW_PX` about the beam, and `screen_image` the same over the whole screen, both in the beam's frame
    (`_beam_frame()`: the camera's quarter turn and small angle taken back, x across and y up, the first row the top,
    the camera's pixel size; with no screen geometry only the quarter turn, `pv_map.CAMERA_ROTATIONS_DEG`); a scan
    file's is its processed one, with no screen image.

    Raises:
        ValueError: the step has no camera resolution
    """
    r = beam_image.read_step(step)
    if step.entry is None:
        return _measured(step, r, None, None, None)
    m = beam_image.screen_mask(r.mean.shape, r.metadata)
    clean, _ = beam_image.cleaner(r, m, MEASURED, static)
    p, o = beam_image.shot_positions(r, m, clean)
    return _measured(
        step, r, clean, beam_image.improved(r, m, clean, p, o), _positioned(r, static)
    )


def missing(data, out=None) -> str | None:
    """None if every dataset of `data` has its files (`awa-preprocess`'s, in `out`, default `default_dir(data)`) and
    they are fresh, else what to run: the viewers need them made ahead, and do not make them themselves (each viewer is
    a process, and two would make the same files at once)."""
    s = Store(data, out)
    d = scans.datasets(s.data)
    n = [k for k, v in d.items() if not all(_fresh(p, v) for p in _paths(s, k))]
    if not n:
        return None
    return f"{len(n)} of {len(d)} datasets not preprocessed or stale (e.g. {n[0]}): run `awa-preprocess {data}` first"


def stack(m: dict) -> dict | None:
    """The improved stack of the step `m` (of `Store.dataset()`) as `beam_image.improved()` gives it: {image (the
    camera's pixels, clipped), saturated, position, fit, shots}, its arrays read from its file; None with no beam.
    """
    if not m.get("stack"):
        return None
    i, s = m["_stack"]()
    return {
        "image": i,
        "saturated": s,
        "position": m["stack"]["position"],
        "fit": m["fit"],
        "shots": m["stack"]["shots"],
    }


def _beam_frame(image: numpy.ndarray, metadata: dict, position: dict | None) -> tuple:
    """(`image`, a camera frame, about the beam's `position` ({x, y} [mm], `_beam_position_mm()`; None: the screen's
    center) over 2 `WINDOW_PX` points a side, the same over the whole screen about its center, cut outside
    `beam_image.MASK_FRACTION` of its radius (as `_screen()`)), both in the beam's frame: a grid of the camera's pixel
    size, x across and y up (the first row the top), each point the camera's pixel there (`synthetic_camera.to_pixels()`:
    the quarter turn and the `CAMERAS` angle) linearly interpolated, 0 off the frame."""
    import scipy.ndimage

    from awa_twin_apps import synthetic_camera

    c = synthetic_camera.camera(metadata)
    d = c["resolution"]

    def _grid(x0, y0, v):
        x, y = numpy.meshgrid(x0 + v * d, y0 - v * d)
        rows, cols = synthetic_camera.to_pixels(c, x, y)
        return (
            scipy.ndimage.map_coordinates(
                image, [rows, cols], order=1, mode="constant", cval=0.0
            ),
            x,
            y,
        )

    p = position or {"x": 0.0, "y": 0.0}
    w = _grid(p["x"], p["y"], numpy.arange(-WINDOW_PX, WINDOW_PX))[0]
    n = int(numpy.ceil(c["radius"]))
    s, x, y = _grid(0.0, 0.0, numpy.arange(-n, n + 1))
    return w, numpy.where(
        numpy.hypot(x, y) <= beam_image.MASK_FRACTION * c["radius"] * d, s, 0.0
    )


def _beam_position_mm(q: dict | None, metadata: dict) -> dict | None:
    """The beam's {x, y} [mm] in the beam's frame at the improved image's pixel `q` (row, column): the camera's quarter
    turn and its small angle taken back (`synthetic_camera.to_beam()`, as the viewers' beam frame), or None.
    """
    from awa_twin_apps import synthetic_camera

    if q is None:
        return None
    x, y = synthetic_camera.to_beam(
        synthetic_camera.camera(metadata), q["row"], q["column"]
    )
    return {"x": float(x), "y": float(y)}


def _fresh(path: pathlib.Path, steps: list) -> bool:
    """Whether the file `path` was made by this `implementation()` from the data files of `steps` as they are."""
    if not path.exists():
        return False
    import h5py

    try:
        with h5py.File(path, "r") as f:
            return f.attrs.get("implementation") == implementation() and json.loads(
                f.attrs.get("sources", "null")
            ) == _sources(steps)
    except OSError:
        return False


def _improved(r: scans.StepData, clean, imp: dict | None) -> tuple:
    """(the improved image `imp` (`beam_image.improved()`'s of the step `r`) cut to `WINDOW_PX` about its beam, the
    beam's pixel {row, column} or None, its Gaussian fit or None, the same image over the whole screen (`_screen()`)):
    with no beam in the stack, the mean frame cleaned (`clean`), cut about its middle.
    """
    if imp is None or "x" not in imp["position"]:
        i = clean(r.images.mean(axis=0))
        return (
            _window(i, i.shape[0] / 2, i.shape[1] / 2),
            None,
            None,
            _screen(i, r.metadata),
        )
    q = imp["position"]
    return (
        _window(imp["image"], q["row"], q["column"]),
        {"row": float(q["row"]), "column": float(q["column"])},
        imp["fit"],
        _screen(imp["image"], r.metadata),
    )


def _json(value):
    """`json.dumps()`' default: numpy's scalars and arrays as Python's."""
    if isinstance(value, numpy.generic):
        return value.item()
    if isinstance(value, numpy.ndarray):
        return value.tolist()
    raise TypeError(f"not JSON: {type(value)}")


def _logged(logged: dict) -> dict:
    """`logged` (a run file's readbacks) less the ones that are not worth a row: the magnets and screens the twin
    does not map."""
    keep = set(pv_map.RUN_SOLENOIDS) | set(pv_map.RUN_TRIMS) | {"DPZ2001"}
    return {
        k: v
        for k, v in logged.items()
        if not k.startswith(("magnets/", "screens/")) or k.split("/")[1] in keep
    }


def _make(data, out, name: str, force: bool) -> str:
    """`awa-preprocess`' work for one dataset, in a process of its own: the frames, the measurement (`Store.dataset()`),
    and the tables of `PREPARED_TABLES`."""
    s = Store(data, out)
    steps = scans.datasets(s.data)[name]
    p = _paths(s, name)
    if force:
        for x in p:
            x.unlink(missing_ok=True)
    done = [x.name for x in p if not _fresh(x, steps)]
    s.frames(name, steps)
    s.dataset(name, steps)
    for o, f in PREPARED_TABLES:
        s.table(name, steps, o, f)
    return ", ".join(done) if done else "fresh"


@functools.cache
def _meaning(path: pathlib.Path, mtime_ns: int) -> bytes:
    """What the file `path` says, as of `mtime_ns` (its time, so a changed file is read again): a Python module's syntax
    tree without its docstrings (comments and layout are not in it), a YAML file's values (`ast.dump()`, sorted JSON).
    """
    if path.suffix != ".py":
        import yaml

        def _keys(v):
            # JSON's keys are strings: YAML's may be dates or numbers
            if isinstance(v, dict):
                return {str(k): _keys(x) for k, x in v.items()}
            return [_keys(x) for x in v] if isinstance(v, list) else v

        return json.dumps(
            _keys(yaml.safe_load(path.read_text())), sort_keys=True, default=str
        ).encode()
    t = ast.parse(path.read_text())
    for n in ast.walk(t):
        b = getattr(n, "body", None)
        if (
            isinstance(
                n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            )
            and b
            and isinstance(b[0], ast.Expr)
            and isinstance(b[0].value, ast.Constant)
            and isinstance(b[0].value.value, str)
        ):
            n.body = b[1:] or [ast.Pass()]
    return ast.dump(t).encode()


def _measured(
    step: scans.Step, r: scans.StepData, clean, imp: dict | None, position: dict | None
) -> tuple:
    """`measure()` of `step`, read (`r`), cleaned (`clean`, `beam_image.cleaner()`'s) and stacked (`imp`,
    `beam_image.improved()`'s; None with no beam), both None for a scan file's step, at its `position` (`_positioned()`'s:
    `position`, and `position_mm` in the beam's frame; None with no beam).

    Raises:
        ValueError: the step has no camera resolution
    """
    if "resolution" not in r.metadata:
        raise ValueError(f"{step.path.name} has no camera resolution")
    res = {
        "value": step.value,
        "logged": {k: float(v.mean()) for k, v in r.readbacks.items()},
        "currents": pv_map.settings(r),
        "pixel_mm": float(r.metadata["resolution"]),
        "image_kind": "processed",
        "shots": int(r.images.shape[0]),
        "position": None,
        "position_mm": None,
        "fit": None,
        "sizes": None,
        "stack": None,
        "beam": True,
        "twin_screen": awa_twin.SCREEN,
        "screen_name": r.metadata.get("screen_name"),
        "time": step.time,
    }
    if step.entry is None:
        return res, r.processed.astype(numpy.float32), None
    res["image_kind"] = "improved"
    res["logged"] = _logged(res["logged"])
    res["beam"] = res["logged"].get("cavities/G4/amplitude", 0.0) > scans.RF_ON
    res["twin_screen"] = pv_map.RUN_SCREENS.get(res["screen_name"])
    i, q, f, full = _improved(r, clean, imp)
    pos = position if q else None
    p = _beam_position_mm(pos or q, r.metadata)
    if all(k in r.metadata for k in ("center", "radius", "resolution")):
        i, full = _beam_frame(
            imp["image"] if q else clean(r.images.mean(axis=0)), r.metadata, p
        )
    else:
        deg = pv_map.CAMERA_ROTATIONS_DEG.get(res["twin_screen"], 0)
        i, full = _turned(i, None, deg)[0], _turned(full, None, deg)[0]
    res.update(
        position=pos,
        position_mm=p,
        fit=f,
        sizes=_sizes(imp, r.metadata),
        stack=(
            None
            if imp is None
            else {"position": imp["position"], "shots": imp["shots"]}
        ),
    )
    return res, i.astype(numpy.float32), full.astype(numpy.float32)


def _paths(store: Store, name: str) -> list:
    """The files `awa-preprocess` makes of dataset `name` in `store` (`_make()`): its frames, its measurement and the
    tables of `PREPARED_TABLES`."""
    return [store._path(name, ".frames"), store._path(name, "")] + [
        store._path(name, _table_kind(o, f)) for o, f in PREPARED_TABLES
    ]


def _positioned(r: scans.StepData, static: dict) -> dict | None:
    """The beam of step `r` cleaned as `POSITIONED` (with `static`, `Store.frames()`): the median of its good shots'
    cores (`beam_image.step_median()`: what the stack's position is, `beam_image.improved()`), or None.
    """
    m = beam_image.screen_mask(r.mean.shape, r.metadata)
    c, _ = beam_image.cleaner(r, m, POSITIONED, static)
    return beam_image.step_median(*beam_image.shot_positions(r, m, c))


def _read_arrays(path: pathlib.Path, index: int) -> tuple:
    import h5py

    with h5py.File(path, "r") as f:
        g = f[f"steps/{index}"]
        return g["image"][()], (g["screen_image"][()] if "screen_image" in g else None)


def _read_dataset(path: pathlib.Path) -> dict:
    import h5py

    with h5py.File(path, "r") as f:
        values = json.loads(f["values"][()])
        trust = json.loads(f["trust"][()])
    for i, v in enumerate(values):
        v["_load"] = functools.partial(_read_arrays, path, i)
        v["_stack"] = functools.partial(_read_stack, path, i)
    return {"steps": values, "trust": trust}


def _read_frames(path: pathlib.Path) -> dict:
    import h5py

    with h5py.File(path, "r") as f:
        res = json.loads(f["values"][()])
        for k in ("median", "away", "bad"):
            res[k] = f[k][()] if k in f else None
    return res


def _read_stack(path: pathlib.Path, index: int) -> tuple:
    import h5py

    with h5py.File(path, "r") as f:
        g = f[f"steps/{index}"]
        return g["stack"][()], g["saturated"][()]


def _screen(image: numpy.ndarray, metadata: dict) -> numpy.ndarray:
    """`image` (a camera frame) cut to the square about the screen's circle (`metadata`'s `center` and `radius`), 0
    where it runs off the frame, and outside `beam_image.MASK_FRACTION` of the radius, as the beam is measured: the
    holder's bright ring is at the rim (on EYG1 140 counts in the outer 2%, more than the beam), and would be the
    lineouts' too. The whole detector, the screen's center in the middle; the frame itself without a screen
    geometry."""
    if "center" not in metadata or "radius" not in metadata:
        return image
    n = int(numpy.ceil(metadata["radius"]))
    r0, c0 = (int(round(v)) for v in metadata["center"])
    out = numpy.zeros((2 * n + 1, 2 * n + 1), dtype=float)
    a, b = max(r0 - n, 0), min(r0 + n + 1, image.shape[0])
    c, e = max(c0 - n, 0), min(c0 + n + 1, image.shape[1])
    out[a - (r0 - n) : b - (r0 - n), c - (c0 - n) : e - (c0 - n)] = image[a:b, c:e]
    y, x = numpy.mgrid[-n : n + 1, -n : n + 1]
    return numpy.where(
        x**2 + y**2 <= (beam_image.MASK_FRACTION * metadata["radius"]) ** 2, out, 0.0
    )


def _sizes(imp: dict | None, metadata: dict) -> dict | None:
    """`synthetic_camera.sizes()` of the stack `imp` in the beam's frame, or None with no fit or no screen geometry."""
    from awa_twin_apps import synthetic_camera

    if not (imp and imp.get("fit")) or not all(
        k in metadata for k in ("center", "radius", "resolution")
    ):
        return None
    return synthetic_camera.sizes(imp, synthetic_camera.camera(metadata))


def _sources(steps: list) -> list:
    """The data files of `steps`, with their size and time: what a file is made from."""
    return [
        [str(p), p.stat().st_size, p.stat().st_mtime_ns]
        for p in sorted({pathlib.Path(s.path).resolve() for s in steps})
    ]


def _table_kind(opts: tuple, fits: bool) -> str:
    """A table's file's kind: its background, pixel fix and fits."""
    return f".table-{opts[0]}-{int(bool(opts[1]))}-{int(bool(fits))}"


def _turned(image: numpy.ndarray, position: dict | None, deg: int) -> tuple:
    """`image` (rows down, columns across) and `position` ({x, y} [mm], x across, y up) of a camera turned by `deg`
    degrees (a multiple of 90) turned back: a camera turned by 90 shows the beam's (x, y) as (-y, x).

    Raises:
        ValueError: `deg` is not a multiple of 90
    """
    if not deg:
        return image, position
    if deg % 90:
        raise ValueError(f"a camera turned by {deg} degrees, not a multiple of 90")
    for _ in range((deg // 90) % 4):
        image = numpy.rot90(image, -1)
        if position is not None:
            position = {"x": position["y"], "y": -position["x"]}
    return image, position


def _window(image: numpy.ndarray, row: float, column: float) -> numpy.ndarray:
    """`image` cut to `WINDOW_PX` about (`row`, `column`), kept inside the image."""
    x0 = min(
        max(int(round(column)) - WINDOW_PX, 0), max(image.shape[1] - 2 * WINDOW_PX, 0)
    )
    y0 = min(
        max(int(round(row)) - WINDOW_PX, 0), max(image.shape[0] - 2 * WINDOW_PX, 0)
    )
    return image[y0 : y0 + 2 * WINDOW_PX, x0 : x0 + 2 * WINDOW_PX]


def _write(path: pathlib.Path, steps: list, fill) -> None:
    """The file `path`, made by `fill(h5py.File)`, stamped with what made it, written whole or not at all."""
    import h5py

    path.parent.mkdir(parents=True, exist_ok=True)
    # the process's and the thread's own: another viewer, or another thread, may be making the same file
    t = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with h5py.File(t, "w") as f:
        fill(f)
        f.attrs["implementation"] = implementation()
        f.attrs["sources"] = json.dumps(_sources(steps))
    os.replace(t, path)


def _write_dataset(path: pathlib.Path, steps: list, static: dict) -> None:
    """The file of `Store.dataset()`: each step `measure()`d, a run file's in one pass with its position and trust
    (`beam_image.dataset_table()` with the fits, as `POSITIONED`), its stack as `MEASURED`.
    """
    values = []

    def _fill(f):
        def _step(i, r, clean, imp, position):
            v, image, screen = _measured(steps[i], r, clean, imp, position)
            values.append(v)
            g = f.create_group(f"steps/{i}")
            g.create_dataset(
                "image", data=image, compression="gzip", compression_opts=4
            )
            if screen is not None:
                g.create_dataset(
                    "screen_image", data=screen, compression="gzip", compression_opts=4
                )
            if imp is not None:
                g.create_dataset(
                    "stack",
                    data=imp["image"].astype(numpy.float32),
                    compression="gzip",
                    compression_opts=4,
                )
                g.create_dataset(
                    "saturated",
                    data=imp["saturated"],
                    compression="gzip",
                    compression_opts=4,
                )

        trust = None
        if steps[0].entry is None:
            for i, s in enumerate(steps):
                _step(i, beam_image.read_step(s), None, None, None)
        else:

            def _each(i, r, m, clean, imp):
                c, _ = beam_image.cleaner(r, m, MEASURED, static)
                p, o = beam_image.shot_positions(r, m, c)
                _step(
                    i, r, c, beam_image.improved(r, m, c, p, o), imp and imp["position"]
                )

            t = beam_image.dataset_table(steps, POSITIONED, static, True, _each)
            trust = [
                {"flags": x, "trusted": t["pvs"]["beam trusted"][i] == 1}
                for i, x in enumerate(t["flags"])
            ]
        # datasets, not attributes: a dataset's values pass an attribute's 64 kB
        f["values"] = json.dumps(values, default=_json)
        f["trust"] = json.dumps(trust, default=_json)

    _write(path, steps, _fill)


def _write_frames(path: pathlib.Path, steps: list) -> None:
    def _fill(f):
        r = beam_image.dataset_frames(steps)
        for k in ("median", "away", "bad"):
            if r.get(k) is not None:
                f.create_dataset(k, data=r[k], compression="gzip", compression_opts=4)
        f["values"] = json.dumps(
            {k: r[k] for k in ("away_note", "moved", "frames")}, default=_json
        )

    _write(path, steps, _fill)


if __name__ == "__main__":
    main()
