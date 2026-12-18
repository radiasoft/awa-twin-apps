"""Fits of the twin to the data, small enough to be solved directly.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import json
import pathlib
import re

import numpy

# The calibrations (`fitting/calibrate.py`'s), `trim_calibration_<number>_<kind>.json`: the larger the number, the newer.
CALIBRATIONS = pathlib.Path(__file__).resolve().parent / "fits"
# The frame a fit file's x and y are in (its `frame`, as `fitting/calibrate.py` writes it): the twin's, AWA's
# (`hints.yaml`, 2026-12-18). A file without it is in the frame before, turned 90 from AWA's, and `load()` turns it
# (`_awa_frame()`).
FRAME = "awa"
# The most uncertain [T*mm/A] a trim's fitted scale may be to count in `load()`'s common scale.
MAX_SCALE_ERROR = 0.05
# The most uncertain, relative to itself, a trim's fitted scale may be to be used for that trim (`load()`'s `scales`).
MAX_SCALE_RELATIVE_ERROR = 0.25


def for_data(data, fits=CALIBRATIONS) -> pathlib.Path:
    """The newest calibration in `fits` fitted on the delivery `data` (a data directory: a calibration's `data` holds
    the directories it was fitted on, matched by name, so another machine's copy of the delivery matches), else the
    newest of all."""
    c = sorted(
        (int(m.group(1)), p)
        for p in pathlib.Path(fits).glob("trim_calibration_*.json")
        if (m := re.fullmatch(r"trim_calibration_(\d+)_\w+\.json", p.name))
    )
    if not c:
        raise FileNotFoundError(f"no trim_calibration_*.json in {fits}")
    n = pathlib.Path(data).expanduser().resolve().name
    for _, p in reversed(c):
        if n in {
            pathlib.Path(d).name for d in json.loads(p.read_text()).get("data", [])
        }:
            return p
    return c[-1][1]


def line(values, positions, limit: float | None = None) -> dict:
    """The least squares line `position = offset + slope * value` through the points whose
    |position| is within `limit` (all if None): a beam far off the screen's center is clipped by the
    YAG's edge and the frame's.

    Returns:
        dict: `slope`, `offset`, `rms` (of the residuals of the points used), `used` (their count)

    Raises:
        ValueError: fewer than 3 points to fit, or all at one value
    """
    v = numpy.asarray(values, dtype=numpy.float64)
    p = numpy.asarray(positions, dtype=numpy.float64)
    ok = numpy.isfinite(p) if limit is None else numpy.abs(p) <= limit
    if ok.sum() < 3 or numpy.ptp(v[ok]) == 0:
        raise ValueError(f"fewer than 3 points to fit (limit {limit})")
    a = numpy.vstack([v[ok], numpy.ones(ok.sum())]).T
    (slope, offset), *_ = numpy.linalg.lstsq(a, p[ok], rcond=None)
    return {
        "slope": float(slope),
        "offset": float(offset),
        "rms": float(numpy.std(p[ok] - a @ [slope, offset])),
        "used": int(ok.sum()),
    }


def load(path) -> dict:
    """A fit file for the viewer: `{scale, scales, offsets, path}`, and `source` and `steering` from a calibration
    (`fitting/calibrate.py`'s, `kind` trims: `_calibration()`); else a `trim_fit` file, as follows.

    `scale` [T*mm/A] is the mean of the fitted trim scales that are positive and determined (an error under
    `MAX_SCALE_ERROR`), weighted by 1/error^2: what the viewer runs a trim with that has none of its own. `scales`
    {knob: T*mm/A} are the trims' own, where within `MAX_SCALE_RELATIVE_ERROR` of their size (a long trim's differs
    from the short ones': DT8's is about 3 times DT1's), below zero too (a coil wired the other way: DT8's x, 2026-11-26).
    `offsets` is {screen: {x, y}} [mm]: the measured beam's position with every trim at zero, less
    the twin's, which the viewer adds to the twin's position to compare it with the data. All in AWA's frame
    (`FRAME`): a file in the frame before is turned (`_awa_frame()`).

    Raises:
        ValueError: no trim scale is determined
    """
    path = pathlib.Path(path)
    r = json.loads(path.read_text())
    res = _calibration(r, path) if r.get("kind") == "trims" else _trim_fit(r, path)
    return res if r.get("frame") == FRAME else _awa_frame(res)


def _awa_frame(fit_values: dict) -> dict:
    """`fit_values` (`load()`'s) of a file in the frame before AWA's (before 2026-12-18, `FRAME`) in AWA's, the same
    twin turned 90 (its runs' beams the same, turned): a screen's offset, an element's misalignment and the laser's
    offset (x, y) -> (-y, x); the gun's tilt (pitch, yaw) -> (-yaw, pitch) (its response turns as a position: the
    yaw's is the pitch's turned 90); a trim knob's value (x, y) -> (y, -x) (a positive x knob moves the beam to -x, a y
    knob to +y), so each trim's scale (where the file has none, its common `scale`) and steady steering. EYG1's offset
    and ET2's knobs are as they were: EYG1's camera is the one whose frame did not turn, and ET2, past YAG5, has no
    data."""
    from awa_twin_apps import pv_map

    def _knobs(values, default):
        r = {k: v for k, v in values.items() if k.startswith("ET")}
        for n in {k.rsplit("_", 1)[0] for k in pv_map.RUN_TRIMS.values()}:
            if n.startswith("ET"):
                continue
            x, y = values.get(n + "_x", default), values.get(n + "_y", default)
            if x is not None:
                r[n + "_y"] = -x
            if y is not None:
                r[n + "_x"] = y
        return r

    def _turned(x, y):
        return -y, x

    s = {}
    for r, v in fit_values.get("source", {}).items():
        x, y = _turned(v["laser_x_mm"], v["laser_y_mm"])
        p, w = _turned(v["gun_pitch_mrad"], v["gun_yaw_mrad"])
        s[r] = {
            **v,
            "laser_x_mm": x,
            "laser_y_mm": y,
            "gun_pitch_mrad": p,
            "gun_yaw_mrad": w,
        }
    return {
        **fit_values,
        "scales": _knobs(fit_values["scales"], fit_values["scale"]),
        "offsets": {
            k: (
                v
                if k == "EYG1"
                else dict(zip(("x", "y"), _turned(v.get("x", 0.0), v.get("y", 0.0))))
            )
            for k, v in fit_values["offsets"].items()
        },
        **({"source": s} if "source" in fit_values else {}),
        **(
            {"steering": _knobs(fit_values["steering"], None)}
            if "steering" in fit_values
            else {}
        ),
        **(
            {
                "misalignments": {
                    e: dict(zip(("dx_mm", "dy_mm"), _turned(v["dx_mm"], v["dy_mm"])))
                    for e, v in fit_values["misalignments"].items()
                }
            }
            if "misalignments" in fit_values
            else {}
        ),
    }


def _calibration(r: dict, path: pathlib.Path) -> dict:
    """A calibration file (`fitting/calibrate.py`) for the viewer: `scale` its short trims' kick per ampere (or the
    nominal), `scales` every trim plane's (signed), `offsets` {screen: {x, y}}, `source` {run: {knob: value}} (each run's
    laser offset and the gun's tilt, the twin's `LASER_OFFSET_KNOBS` and `GUN_TILT_KNOBS`; none in an older file),
    `steering` {knob: T mm} (each trim's steady kick, added to every step's; none in an older file), `misalignments`
    {element: {dx_mm, dy_mm}} (the fitted offsets, `misalign_mm`, as the twin's `misalignments` take them; {} for
    none), `path`."""
    from awa_twin_apps import pv_map

    t = r.get("types", {}).get("short")
    return {
        "scale": float(t[0]) if t else pv_map.TRIM_T_MM_PER_A,
        "scales": {k: float(v) for k, v in r["per_a"].items()},
        "offsets": {k: {"x": v[0], "y": v[1]} for k, v in r["offsets_mm"].items()},
        "path": str(path),
        "source": _source(r.get("source")),
        "steering": r.get("steering_T_mm", {}),
        # POSIT: an offset moves the element the same way in `fitting.trims.TrimModel` and `twin.Twin` (DQ4 at K1 6.4
        # by (+2, +1) mm moves the beam on YAG5 by (+5.73, -3.03) mm in both, 2026-12-14)
        "misalignments": {
            e: {"dx_mm": float(v[0]), "dy_mm": float(v[1])}
            for e, v in r.get("misalign_mm", {}).items()
        },
    }


def _source(s: dict | None) -> dict:
    """A calibration's `source` as the twin's knobs for each run: {run: {laser_x_mm, laser_y_mm, gun_pitch_mrad,
    gun_yaw_mrad}}; {} for none."""
    if not s:
        return {}
    g = {"gun_pitch_mrad": s["gun_mrad"]["pitch"], "gun_yaw_mrad": s["gun_mrad"]["yaw"]}
    return {
        r: {"laser_x_mm": v["x"], "laser_y_mm": v["y"], **g}
        for r, v in s["laser_mm"].items()
    }


def _trim_fit(r: dict, path: pathlib.Path) -> dict:
    """A `trim_fit` file (before the calibrations) for the viewer (`load()`).

    Raises:
        ValueError: no trim scale is determined
    """
    s = [
        (v["value"], 1.0 / v["error"] ** 2)
        for v in r["scales"].values()
        if v["value"] > 0 and 0 < v["error"] < MAX_SCALE_ERROR
    ]
    if not s:
        raise ValueError(f"{path}: no trim scale with an error under {MAX_SCALE_ERROR}")
    offsets = {}
    for k, v in r["offsets"].items():
        screen, axis = k.split()
        offsets.setdefault(screen, {})[axis] = v["value"]
    return {
        "scale": float(sum(v * w for v, w in s) / sum(w for _, w in s)),
        "scales": {
            k: float(v["value"])
            for k, v in r["scales"].items()
            if v["error"] <= MAX_SCALE_RELATIVE_ERROR * abs(v["value"])
        },
        "offsets": offsets,
        "path": str(path),
    }
