"""AWA screen scans as saved by the AWA data acquisition, shared by the apps.

A scan is a set of files in one directory (or below it, at any depth), one setpoint of the scanned
solenoid per file, named `<camera>_<scan>_sol_<value>_<time>.h5`, e.g.
`Yag1_SolMScan_sol_270_1783720160.h5`: `<camera>_<scan>` names the dataset, `<value>` is the
setpoint [A] and `<time>` the Unix time the file was written. Each holds a stack of shots,
`images` (shots, rows, columns; uint16 camera counts), and one value per shot of every logged PV
(`AWA:Drive:DS3:RB`, ...), plus a `processed_image`. The `images` attributes carry the camera's
settings (`resolution`, `roi`, `target_charge`, `screen_name`, ...).

The camera background is a separate `<camera>_<scan>_sol_<value>_<time>_background.npy`, written
shortly before its setpoint's file, so it is matched by dataset and value, not by `<time>`.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import ast
import dataclasses
import datetime
import pathlib
import re

import h5py
import numpy

from awa_twin_apps import hints

# The attributes of `images` the loader returns as metadata (`StepData.metadata`), when present.
METADATA_ATTRIBUTES = (
    "alias",
    "background_file",
    "control_name",
    "resolution",
    "screen_name",
    "target_charge",
    "trig_time",
)
# a cavity's phase varies through a run (`_run_values()`) if its range is over this [deg]: an on cavity's readback
# drifts up to 1.1 through a run (the gun's and K2's on 2026-12-03's centering, an optimizer run whose trims are each
# logged in their stage only), and the phase scans span 40-100
PHASE_MIN_RANGE_DEG = 5.0
# The directories under a data directory `datasets()` leaves out: a preprocessed store's (`preprocess.DIR_SUFFIX`), were
# one put inside it (`awa-preprocess --out`, or a store made before a day's directory shared its `<name>-data`'s)
PREPROCESSED_SUFFIX = "-preprocessed"
# A cavity's LLRF amplitude setpoint above which it is on (off runs read 0-8, on 2500-6500)
RF_ON = 100.0
# An entry of a run file (`save_data()`): `<index>_<date>_<time>`, e.g. `0003_20261119_204208`
_ENTRY = re.compile(r"[0-9]{4}_[0-9]{8}_[0-9]{6}")
# A scan file's name: `<camera>_<scan>_sol_<value>_<time>[_background].(h5|npy)`
_NAME = re.compile(
    r"(?P<dataset>[A-Za-z0-9]+_[A-Za-z0-9]+)_sol_(?P<value>-?[0-9.]+?)_(?P<time>[0-9]+(?:\.[0-9]+)?)"
    r"(?P<background>_background)?\.(?P<suffix>h5|npy)"
)


@dataclasses.dataclass(frozen=True)
class Step:
    """One setpoint of a scan: its file, and the background matched to it (or None)."""

    dataset: str
    value: float
    time: float
    path: pathlib.Path
    background: pathlib.Path | None = None
    # the group of `path` holding the step, for a run file (many steps in a file), else None
    entry: str | None = None
    # the readback (`<kind>/<device>/<pv>`) that `value` is of, for a run file, None if it is the index
    setting: str | None = None


@dataclasses.dataclass
class StepData:
    """What a step's file holds.

    Attributes:
        step (Step): the step read
        images (numpy.ndarray): the shots, (shots, rows, columns), float64 camera counts
        background (numpy.ndarray): the camera background, (rows, columns), or None
        mean (numpy.ndarray): the shots' mean less the background (the raw mean without one);
            negative counts are kept. It is the whole frame, with the screen's holder (a ring and
            a bright strip), so it is not the beam alone: use `processed` for that.
        processed (numpy.ndarray): the file's own `processed_image`, as stored: a 750x750 window of
            the background-subtracted frame at the camera's own pixel size (no rescaling;
            matched to `mean` by template matching, correlation 0.96-0.97), centered on the beam
            and with everything but the beam zeroed
        readbacks (dict): the logged PVs, name -> one value per shot
        roi (dict): the camera's region of interest, `xcenter`, `ycenter`, `xwidth`, `ywidth`
            [pixels] in the full frame, or None
        metadata (dict): the `METADATA_ATTRIBUTES` the file has
    """

    step: Step
    images: numpy.ndarray
    background: numpy.ndarray | None
    mean: numpy.ndarray
    processed: numpy.ndarray
    readbacks: dict
    roi: dict | None
    metadata: dict
    # a run file's processed image of each shot, (shots, rows, columns); None for a scan file (it
    # has only the one `processed`)
    processed_shots: numpy.ndarray | None = None


def datasets(data: pathlib.Path) -> dict[str, list[Step]]:
    """The datasets under `data`: `{<camera>_<scan>: steps}`, the steps in order of setpoint
    (then time). A step's background is the one of the same dataset and setpoint nearest to its
    file in time, else None.

    A file not named like a scan file is a run file if it holds entries (`<index>_<date>_<time>`
    groups, as `save_data()` writes), each a step. A run is one dataset, named by the file's stem, or
    by its directory's name (not `data`'s) if another run file has the same stem (each BAX run is its
    directory's `bax.h5`), and the entries' comment if the file has several, its steps in the order they were taken:
    the value of a step is the setting that varies most through the run (a magnet's `bctrl` or a
    cavity's `phase`), else the entry's index. See `_run_datasets()`.

    Raises:
        ValueError: `data` is not a directory
    """
    data = pathlib.Path(data)
    if not data.is_dir():
        raise ValueError(f"not a directory: {data}")
    files, backgrounds, runs = [], {}, []
    for p in sorted(data.rglob("*")):
        if any(d.endswith(PREPROCESSED_SUFFIX) for d in p.relative_to(data).parts[:-1]):
            continue
        m = _NAME.fullmatch(p.name)
        if not m:
            if p.suffix == ".h5" and p.is_file():
                runs.append(p)
            continue
        k = (m["dataset"], float(m["value"]))
        t = float(m["time"])
        if m["suffix"] == "npy":
            if m["background"]:
                backgrounds.setdefault(k, []).append((t, p))
        elif not m["background"]:
            files.append((k, t, p))
    res = {}
    for k, t, p in files:
        res.setdefault(k[0], []).append(
            Step(k[0], k[1], t, p, _background(backgrounds.get(k, []), t))
        )
    res = {n: sorted(s, key=lambda x: (x.value, x.time)) for n, s in res.items()}
    n = [x.stem for x in runs]
    for p in runs:
        res.update(
            _run_datasets(
                p, p.stem if n.count(p.stem) == 1 or p.parent == data else p.parent.name
            )
        )
    return dict(sorted(res.items()))


def read(step: Step) -> StepData:
    """Everything `step`'s file (and background) holds."""
    if step.entry is not None:
        return _read_entry(step)
    with h5py.File(step.path, "r") as f:
        images = f["images"][()].astype(numpy.float64)
        processed = f["processed_image"][()]
        n = images.shape[0]
        readbacks = {
            k: f[k][()].astype(numpy.float64)
            for k in f
            if k not in ("images", "processed_image")
            and f[k].ndim == 1
            and f[k].shape[0] == n
        }
        a = f["images"].attrs
        metadata = {k: _plain(a[k]) for k in METADATA_ATTRIBUTES if k in a}
        roi = ast.literal_eval(a["roi"]) if "roi" in a else None
    background = None if step.background is None else numpy.load(step.background)
    mean = images.mean(axis=0)
    if background is not None:
        mean = mean - background
    return StepData(
        step=step,
        images=images,
        background=background,
        mean=mean,
        processed=processed,
        readbacks=readbacks,
        roi=roi,
        metadata=metadata,
    )


def _background(candidates: list, time: float) -> pathlib.Path | None:
    """The path of the candidate `(time, path)` nearest `time`, or None without any."""
    if not candidates:
        return None
    return min(candidates, key=lambda c: abs(c[0] - time))[1]


def _circular_range(values: list) -> float:
    """The range [degrees] of the angles `values` on a circle: 360 less the largest gap."""
    v = numpy.sort(numpy.mod(values, 360.0))
    return float(360.0 - numpy.max(numpy.diff(numpy.append(v, v[0] + 360.0))))


def _entry_arrays(g: h5py.Group) -> dict:
    """The one-value-per-shot datasets of the entry `g`'s devices, as {`<kind>/<device>/<pv>`: values}."""
    n = g["shot_times"].shape[0]
    res = {}
    for kind in g["devices"]:
        for dev in g["devices"][kind]:
            for pv, d in g["devices"][kind][dev].items():
                if isinstance(d, h5py.Dataset) and d.ndim == 1 and d.shape[0] == n:
                    res[f"{kind}/{dev}/{pv}"] = d[()].astype(numpy.float64)
    return res


def _entry_screen(g: h5py.Group) -> str:
    """The name of the screen the entry `g` imaged."""
    return next(iter(g["images"]))


def _plain(value):
    """An HDF5 attribute as a plain Python value: h5py returns numpy scalars and bytes."""
    if isinstance(value, bytes):
        return value.decode()
    return value.item() if isinstance(value, numpy.generic) else value


def _range(values: list) -> float:
    return float(numpy.ptp(values))


def _read_entry(step: Step) -> StepData:
    """A run file's entry. The frames are as stored, (640, 480), awa_tools' img[x, y]: the 640 axis
    the beam's x, the 480 axis its y, the twin's frame (`hints.yaml` cameras, AWA's); zone 1's XC
    trims move the beam along y, its YC trims along x (`hints.yaml` trims). The screen's `center`
    is its (first, second) index. The processed image is the mean of the shots'; the background is
    the entry's own, if it has one."""
    with h5py.File(step.path, "r") as f:
        g = f[step.entry]
        yag = _entry_screen(g)
        i = g["images"][yag]
        images = i["raw"][()].astype(numpy.float64)
        processed_shots = i["processed"][()].astype(numpy.float64)
        processed = processed_shots.mean(axis=0)
        background = (
            i["background"][()].astype(numpy.float64) if "background" in i else None
        )
        readbacks = _entry_arrays(g)
        a = g["devices"]["screens"][yag].attrs
        metadata = {
            k: _plain(a[k]) if numpy.ndim(a[k]) == 0 else numpy.asarray(a[k]).tolist()
            for k in ("center", "radius", "resolution")
            if k in a
        }
        # a calibration the file records wrongly, corrected (`hints.camera_calibration()`)
        c = "resolution" in metadata and hints.camera_calibration(
            yag, metadata["resolution"]
        )
        if c:
            metadata.update(c)
        metadata["screen_name"] = yag
        metadata["comment"] = _plain(g.attrs.get("comment", ""))
        # utils/fix_data.py's marks: a step it left out (`untrusted`, why) or repaired (`adjusted`, what)
        for k in ("untrusted", "adjusted"):
            if k in g.attrs:
                metadata[k] = _plain(g.attrs[k])
    mean = images.mean(axis=0)
    if background is not None:
        mean = mean - background
    return StepData(
        step=step,
        images=images,
        background=background,
        mean=mean,
        processed=processed,
        readbacks=readbacks,
        roi=None,
        metadata=metadata,
        processed_shots=processed_shots,
    )


def _rf_on(arrays: list, phase_key: str) -> bool:
    """True if the cavity of `phase_key` (`cavities/<name>/phase`) has an amplitude above `RF_ON`."""
    k = phase_key[: -len("phase")] + "amplitude"
    return all(k in a and a[k].mean() > RF_ON for a in arrays)


def _run_datasets(path: pathlib.Path, name: str) -> dict[str, list[Step]]:
    """`path`'s datasets if it is a run file, else {}: one per comment if it has several, else
    `name` (`datasets()`'s)."""
    try:
        with h5py.File(path, "r") as f:
            keys = [k for k in f if _ENTRY.fullmatch(k)]
            if not keys:
                return {}
            groups = {}
            for k in keys:
                g = f[k]
                if "images" not in g or "devices" not in g:
                    continue
                groups.setdefault(_plain(g.attrs.get("comment", "")), []).append((k, g))
            res = {}
            for c, entries in groups.items():
                n = name if len(groups) == 1 else f"{name} ({c})"
                k, v = _run_values([_entry_arrays(g) for _, g in entries])
                res[n] = [
                    Step(
                        n,
                        v[i],
                        datetime.datetime.fromisoformat(
                            _plain(g.attrs["timestamp"])
                        ).timestamp(),
                        path,
                        entry=e,
                        setting=k,
                    )
                    for i, (e, g) in enumerate(entries)
                ]
            return res
    except OSError:
        # not an HDF5 file
        return {}


def _run_values(arrays: list) -> tuple:
    """(the readback, its value per entry) of the setting that varies most through a run: a magnet's
    `bctrl` (the setpoint) first, else a cavity's `phase` with its amplitude above `RF_ON` (an off
    cavity's phase is noise; the range is circular, in degrees, and over `PHASE_MIN_RANGE_DEG`), else (None, the
    entry's index). A setting must be logged in every entry."""
    n = len(arrays)
    for suffix, rng, floor in (
        ("/bctrl", _range, 1e-9),
        ("/phase", _circular_range, PHASE_MIN_RANGE_DEG),
    ):
        best, size, key = None, floor, None
        for k in arrays[0] if arrays else ():
            if not k.endswith(suffix) or (suffix == "/phase" and not _rf_on(arrays, k)):
                continue
            v = [a[k].mean() for a in arrays if k in a]
            if len(v) == n and rng(v) > size:
                best, size, key = v, rng(v), k
        if best is not None:
            return key, [float(x) for x in best]
    return None, [float(i) for i in range(n)]
