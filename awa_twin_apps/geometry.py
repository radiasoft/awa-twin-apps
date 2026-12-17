"""Where the screens are in the camera frames: circles found in the frames, to check the
calibration (`center`, `radius`, `resolution`) the data files carry.

A YAG screen shows as a bright disc (and the ring of its holder) in the frame. `fit_circles()` finds
circles in an image with a Hough transform on its edges; `groups()` collects the frames of each
screen and calibration in a data directory and returns the median frame of each, in which the beam,
which moves between steps, drops out and the screen stays; `check()` compares the circle found with
the file's.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import math
import pathlib
import warnings

import numpy

from awa_twin_apps import scans

# The most frames of a group that are read (evenly chosen).
MAX_FRAMES = 25
# A fitted center within this many pixels of the file's is in agreement.
AGREE_PX = 8.0
# A fitted circle with less strength than this is not a clear edge.
CLEAR_STRENGTH = 3.0
# The fitted circle's center is searched within this many pixels of the file's, and its radius
# within these fractions of the file's.
CENTER_RANGE_PX = 64
RADIUS_RANGE = (0.94, 1.06)
# The frames are shrunk by this factor before the circle is searched for.
SHRINK = 2
# The smoothing [px] of the image before its edges are taken, and the box [px] whose mean is taken
# off it first (a screen's edge is a local contrast, on a background that varies).
SMOOTH_PX = 5
LOCAL_PX = 61
# The step [px, in the shrunk image] of the search.
STEP_PX = 2


def check(median: numpy.ndarray, calibration: dict) -> dict:
    """How the circle found in `median` (the median frame of one screen, see `groups()`) compares
    with `calibration` (`center` (row, column), `radius` [px], `resolution` [mm/px]).

    Returns {fit: {row, column, radius, strength}, file_strength, delta_px: [rows, columns] (the fit
    less the file's), delta_mm: [x, y] (x to the columns, y up the rows, the same sign as the beam's
    position), radius_ratio, verdict}. The verdict is `agrees` if the centers are within `AGREE_PX`,
    else `differs`, or `no clear edge` if the fit's strength is under `CLEAR_STRENGTH`.
    """
    c, r = calibration["center"], calibration["radius"]
    f = fit_circle(_shrink(median, SHRINK), [x / SHRINK for x in c], r / SHRINK)
    fit = {k: v * SHRINK if k != "strength" else v for k, v in f["fit"].items()}
    d = [fit["row"] - c[0], fit["column"] - c[1]]
    p = calibration["resolution"]
    if fit["strength"] < CLEAR_STRENGTH:
        v = "no clear edge"
    else:
        v = "agrees" if math.hypot(*d) <= AGREE_PX else "differs"
    return {
        "fit": fit,
        "file_strength": f["file_strength"],
        "delta_px": d,
        "delta_mm": [d[1] * p, -d[0] * p],
        "radius_ratio": fit["radius"] / r,
        "verdict": v,
    }


def fit_circle(image: numpy.ndarray, center: list, radius: float) -> dict:
    """The circle in `image` nearest the circle (`center` (row, column), `radius` [px]): `{fit:
    {row, column, radius, strength}, file_strength}`, `file_strength` that of the circle given.

    A circle's strength is the median of the absolute radial derivative of the image's local
    contrast (`local_contrast()`) around it, over the median gradient of the image: the edge of the
    screen's disc, or the ring of its holder, is an edge all the way round (a texture or a streak is
    not). The center is searched `CENTER_RANGE_PX` about the given one (a quarter of the circle
    inside the image is enough) and the radius within `RADIUS_RANGE` of the given one.
    """
    im = local_contrast(image)
    gy, gx = numpy.gradient(im)
    norm = numpy.median(numpy.hypot(gy, gx))
    a = numpy.linspace(0.0, 2.0 * numpy.pi, 180, endpoint=False)
    sin, cos = numpy.sin(a), numpy.cos(a)
    best = (-1.0, 0.0, 0.0, 0.0)
    span = int(CENTER_RANGE_PX / SHRINK)
    offsets = numpy.arange(-span, span + 1, STEP_PX)
    dy, dx = numpy.meshgrid(offsets, offsets, indexing="ij")
    for rr in numpy.arange(
        RADIUS_RANGE[0] * radius, RADIUS_RANGE[1] * radius + 1, STEP_PX
    ):
        s = _strengths(gy, gx, norm, center[0] + dy, center[1] + dx, rr, sin, cos)
        i = numpy.unravel_index(s.argmax(), s.shape)
        if s[i] > best[0]:
            best = (float(s[i]), center[0] + dy[i], center[1] + dx[i], float(rr))
    return {
        "fit": {
            "row": float(best[1]),
            "column": float(best[2]),
            "radius": best[3],
            "strength": best[0],
        },
        "file_strength": float(
            _strengths(
                gy,
                gx,
                norm,
                numpy.array([center[0]]),
                numpy.array([center[1]]),
                radius,
                sin,
                cos,
            )[0]
        ),
    }


def groups(data: pathlib.Path) -> list:
    """The screens of the run files under `data` with the beam on, one per screen and calibration
    (`center`, `radius`, `resolution`: DYG3 has two): `{screen, calibration, median, steps}`.

    `median` is the median of the mean frames of up to `MAX_FRAMES` of the group's steps (evenly
    chosen; the beam moves between steps, so it drops out), `steps` the group's `(dataset, index)`
    pairs. Only attributes are read to sort the steps; a group's frames are read, reduced and
    dropped one group at a time."""
    found = {}
    for name, steps in scans.datasets(data).items():
        for i, s in enumerate(steps):
            if s.entry is None:
                continue
            k = _key(s)
            if k is not None:
                found.setdefault(k, []).append((name, i, s))
    out = []
    for k, v in sorted(found.items()):
        pick = numpy.unique(
            numpy.linspace(0, len(v) - 1, min(len(v), MAX_FRAMES)).astype(int)
        )
        frames = [scans.read(v[j][2]).images.mean(axis=0) for j in pick]
        out.append(
            {
                "screen": k[0],
                "calibration": {
                    "center": list(k[1]),
                    "radius": k[2],
                    "resolution": k[3],
                },
                "median": numpy.median(frames, axis=0),
                "steps": [(n, i) for n, i, _ in v],
            }
        )
    return out


def local_contrast(image: numpy.ndarray) -> numpy.ndarray:
    """`image` less its `LOCAL_PX` box mean, smoothed by `SMOOTH_PX`: the screen's edge and the
    holder, without the slowly varying background."""
    im = numpy.asarray(image, dtype=float)
    return _box(im, SMOOTH_PX) - _box(im, LOCAL_PX)


def _box(image: numpy.ndarray, n: int) -> numpy.ndarray:
    """`image` smoothed with an `n` by `n` box (an integral image), the same shape."""
    p = numpy.pad(image, n // 2, mode="edge")
    c = numpy.pad(p.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    h, w = image.shape
    return (
        c[n : n + h, n : n + w] - c[:h, n : n + w] - c[n : n + h, :w] + c[:h, :w]
    ) / (n * n)


def _key(step: scans.Step) -> tuple | None:
    """(screen, center, radius, resolution) of the entry `step` if its gun amplitude is above
    `scans.RF_ON` (the beam is on), else None."""
    import h5py

    with h5py.File(step.path, "r") as f:
        g = f[step.entry]
        a = g.get("devices/cavities/G4/amplitude")
        if a is None or not numpy.mean(a[()]) > scans.RF_ON:
            return None
        y = next(iter(g["images"]))
        c = g["devices/screens"][y].attrs
        return (
            y,
            tuple(round(float(x), 1) for x in c["center"]),
            round(float(c["radius"]), 1),
            round(float(c["resolution"]), 5),
        )


def _shrink(image: numpy.ndarray, k: int) -> numpy.ndarray:
    """`image` block-averaged by `k` in each direction."""
    r, c = image.shape[0] // k * k, image.shape[1] // k * k
    return image[:r, :c].reshape(r // k, k, c // k, k).mean(axis=(1, 3))


def _strengths(gy, gx, norm, cy, cx, radius, sin, cos) -> numpy.ndarray:
    """The strength (see `fit_circle()`) of the circles of `radius` centered on each of the points
    `cy`, `cx` (arrays of one shape); 0 for a circle with less than a quarter of its points inside
    the image."""
    y = numpy.round(cy[..., None] + radius * sin).astype(int)
    x = numpy.round(cx[..., None] + radius * cos).astype(int)
    ok = (y >= 0) & (y < gy.shape[0]) & (x >= 0) & (x < gy.shape[1])
    yc, xc = y.clip(0, gy.shape[0] - 1), x.clip(0, gy.shape[1] - 1)
    g = numpy.where(ok, numpy.abs(gy[yc, xc] * sin + gx[yc, xc] * cos), numpy.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = numpy.nanmedian(g, axis=-1)
    return numpy.where(ok.sum(axis=-1) >= len(sin) / 4, m / norm, 0.0)
