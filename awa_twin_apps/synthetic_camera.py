"""A simulated beam seen as an AWA camera sees it, and beam sizes measured the same way on the data and the simulation.

A camera's map (`camera()`) takes the beam's (x, y) [mm, x across, y up] to its frame's pixels: its quarter turn
(`pv_map.CAMERA_ROTATIONS_DEG`), and what `CAMERAS` says of the rest (a small angle, a flip, a scale per axis: 1 until
fitted). `frames()` makes a step's shots of a simulated beam (particles at the screen) with that map, at a level, noise
and the camera's 10-bit clip, for `measure()`, which runs the data's pipeline (`beam_image.cleaner()`,
`shot_positions()`, `improved()`) on them; `sizes()` turns an improved stack (data or simulation) into numbers in the
beam's frame that do not assume a Gaussian (the fit's and the thresholded image's 2x2 size matrices, the radii holding
50% and 80% of the beam), and `exposure()` gives the data's level, noise and counts for `frames()`; `stack()` averages
a camera's improved stacks (the data's steps) onto one center and `compare()` fits a simulation's to them, block by
block, for a chi2 and the two profiles.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import math
import types

import numpy
import scipy.ndimage

from awa_twin_apps import beam_image, pv_map

# `compare()`'s blocks [px a side]: about 0.5 mm on the zone 1 cameras
BLOCK_PX = 4
# What is known of a camera's map besides its quarter turn and pixel size, by the data's screen name: `angle_deg` the
# frame's further turn [deg, counterclockwise as the frame shows it], `flip` whether the frame shows the beam's x
# mirrored (before the turn), `scale_x` and `scale_y` the frame's pixels per mm along the beam's x and y relative to
# 1 / `resolution` (a screen seen at an angle stretches one). Missing ones are the identity.
# The angles, two ways, combined (weighted by their errors), 2026-11-29:
# - the trim scans of 2026-11-19 (the beam's fitted position against the trims' setpoints, trusted steps; the twin's x
#   trim moves its beam to -x, its y trim to +y, as every camera shows: no flip): the axes at right angles within 0.4
#   deg on DYG1-DYG3, their pixels per ampere agreeing within 2-4% (so the scales are 1); DYG1 0.35 +- 2, DYG2 2.0 +-
#   0.4, DYG3 -5.0 +- 2.5; DYG5 about -10 (+-6, its axes 83 deg apart: not set);
# - the screen holder's bright strip above the screen, a straight line in the frame (the dataset's median frame, its
#   brightest rows per column fitted to a line), taken as level in the machine (+-1 deg: whether it is, AWA): DYG1
#   +1.4 (a rough line, 6 px rms: +-1.5), DYG2 +1.2, DYG3 -1.8 (2-3 px rms over 350-380 columns). Only where the camera
#   is not turned: EYG1's strip is level in its frame though its camera is turned -90 from the beam, so the strip turns
#   with the screen's assembly there (and DYG5's has none to see). The screen circles, fitted as
#   ellipses, are round within 0.6-2% on DYG2 and DYG3: no stretch.
CAMERAS = {
    "DYG1": {
        "angle_deg": 1.0,
        "note": "strip +1.4 +- 1.5, trims 0.35 +- 2: 1.0 +- 1.2",
    },
    "DYG2": {
        "angle_deg": 1.9,
        "note": "trims (XCZ1001/YCZ1001 scans) 2.0 +- 0.4, strip 1.2 +- 1: 1.9 +- 0.4",
    },
    "DYG3": {
        "angle_deg": -2.2,
        "note": "trims (XCZ1005/YCZ1005 centering) -5.0 +- 2.5, strip -1.8 +- 1: -2.2 +- 0.9",
    },
    # 2026-11-30: the holder's strip above the screen (the centering runs' median frame, its brightest rows per column
    # fitted to a line) slopes -4.9 to -7.3 deg as more or less of it is taken (a camera turned +5 to +7); the trims
    # (the 247-step calibration's YAG4 positions, 8 steps of DT6 and DT5) turn by +5.2, from 0.35 mm of motion: rough
    "DYG4": {
        "angle_deg": 6.0,
        "note": "strip +4.9 to +7.3, trims +5.2 (8 steps, 0.35 mm): 6 +- 1.5",
    },
    # 2026-11-30: the screen's own lines (a grid of 2.8 mm squares at its center, the holder's edges above and below
    # it, in the centering run's median frame, each angle where its projection is sharpest) are level within 0.5 deg
    # (grid 0 +- 1, top edge +0.15 +- 0.4, bottom 0 +- 0.3); the trims (the 247-step calibration's YAG5 positions:
    # all their motion there is DT8's, 18 steps) turn by -6.3 +- 1.5, which a roll of DT8's coils (its planes swapped
    # and its x reversed already) would do as well: not taken
    "DYG5": {
        "angle_deg": 0.0,
        "note": "screen lines 0 +- 0.5; trims (DT8 alone) -6.3 +- 1.5, not taken",
    },
    # 2026-11-30: the K2 scan's beam (after the EEX dipole, the energy moves it in the bend's plane: across), its
    # trusted steps before the launch changed (39, x over 16 mm, y within 0.2 mm rms), runs -0.66 +- 0.3 deg from x
    # (a little curved: the dispersion's second order); its strip turns with the screen's assembly (see above)
    "EYG1": {
        "angle_deg": -0.7,
        "note": "K2 scan's dispersion -0.66 +- 0.3, assumed in the bend's plane: -0.7 +- 0.5",
    },
}
# the camera's range, 10 bits
CLIP_COUNTS = 1023.0
# `sizes()`' core: the pixels at this fraction of the stack's top (its `CORE_PERCENTILE` within the fit's window, after
# a Gaussian blur of `CORE_SMOOTH_PX`: a saturated beam's flat top, half the clip; a simulation's few macroparticles
# a pixel are not one bright pixel) or more, the region holding the most of them
CORE_FRACTION = 0.5
CORE_PERCENTILE = 99.0
CORE_SMOOTH_PX = 3.0
# `compare()`'s lineouts: this many blocks wide
LINEOUT_BLOCKS = 3
# `compare()`'s model error: this fraction of a block's counts, added to the data's spread
MODEL_ERROR = 0.05
# `compare()`'s error floor: the camera's noise [counts per pixel] (3-6 on the zone 1 cameras, `exposure()`)
NOISE_COUNTS = 4.0
# the fractions of the beam's counts whose radii `sizes()` gives
RADIUS_FRACTIONS = (0.5, 0.8)
# `stack()`: a pixel saturated in this share of the steps or more is saturated in the stack
SATURATED_SHARE = 0.25


def camera(metadata: dict) -> dict:
    """The map of the camera of `metadata` (a step's: `screen_name`, `center` (row, column), `radius`, `resolution`):
    {screen, center, radius, resolution, matrix}, `matrix` taking the beam's (x, y) [mm] to the frame's (u, v) [px]
    about `center` (u along the columns, v up the rows)."""
    s = metadata.get("screen_name")
    c = CAMERAS.get(s, {})
    t = math.radians(
        pv_map.CAMERA_ROTATIONS_DEG.get(pv_map.RUN_SCREENS.get(s), 0)
        + c.get("angle_deg", 0.0)
    )
    r = numpy.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    f = numpy.diag([-1.0 if c.get("flip") else 1.0, 1.0])
    k = numpy.diag([c.get("scale_x", 1.0), c.get("scale_y", 1.0)])
    return {
        "screen": s,
        "center": [float(x) for x in metadata["center"]],
        "radius": float(metadata.get("radius") or 0.0),
        "resolution": float(metadata["resolution"]),
        "matrix": r @ f @ k / float(metadata["resolution"]),
    }


def compare(
    data: dict,
    model: dict,
    block: int = BLOCK_PX,
    model_error: float = MODEL_ERROR,
    noise: float = NOISE_COUNTS,
    pedestal: bool = False,
) -> dict:
    """The profile of `model` against `data`, both `stack()`'s of one camera (the data's steps; a simulation's
    `measure()` of `frames()` made at the data's beam position and counts): the model moved by whole pixels onto the
    data's center, both summed in `block` x `block` pixel blocks inside the data's window (`_window()`, its first
    stack's fit), the blocks with a pixel the data saturated left out (where only the model saturates, its clipped
    counts are compared: the camera would show them, and the data's are under them), and the model fitted to the data as a * model
    (`scale`; with `pedestal`, + b: the data's background is off with `beam_image`'s `away`, and a free pedestal takes
    up the difference of the shapes) by least squares weighted by the block's error: the data's step-to-step spread (of
    their mean, and once more for the model's own noise, a stack of one), `model_error` of its value, and the camera's
    `noise` per pixel summed over the block (a floor: the tails' blocks are near nothing, and the two backgrounds' small
    differences there would otherwise outweigh the beam).

    Returns {chi2 (per block), blocks, scale, pedestal, x_mm, data_x, model_x, y_mm, data_y, model_y}: lineouts through
    the data's center, `LINEOUT_BLOCKS` blocks wide, along the frame's u and v (the beam's x and y but for `CAMERAS`'
    small angles) [mm from the center], NaN where a block was left out (a saturated core shows as a gap).
    """
    dy = int(round(data["row"] - model["row"]))
    dx = int(round(data["column"] - model["column"]))
    m = beam_image._shift(model["image"], dy, dx)
    w = data["window"] & ~data["saturated"]
    d, s, mm, n = (
        _blocks(a, w, block)
        for a in (data["image"], data["spread"] ** 2, m, w.astype(float))
    )
    ok = n == block * block
    sig2 = (
        s[ok] * (1 + 1 / max(data["n"], 1))
        + (model_error * d[ok]) ** 2
        + (noise * block * block) ** 2
    )
    a = (
        numpy.column_stack([mm[ok]] + ([numpy.ones(ok.sum())] if pedestal else []))
        / numpy.sqrt(sig2)[:, None]
    )
    p = numpy.linalg.lstsq(a, d[ok] / numpy.sqrt(sig2), rcond=None)[0]
    k, b = p[0], (p[1] if pedestal else 0.0)
    fit = k * mm + b * block * block
    r = ((d - fit)[ok] ** 2 / sig2).sum() / max(ok.sum() - len(p), 1)
    # a block's center, in pixels: its first pixel plus (block - 1) / 2; the lineouts' band about the center's block
    c = (block - 1) / 2
    br, bc = int(data["row"] // block), int(data["column"] // block)
    h = LINEOUT_BLOCKS // 2
    dd, ff = numpy.where(ok, d, numpy.nan), numpy.where(ok, fit, numpy.nan)
    with numpy.errstate(all="ignore"):
        return {
            "chi2": float(r),
            "blocks": int(ok.sum()),
            "scale": float(k),
            "pedestal": float(b),
            "x_mm": (numpy.arange(d.shape[1]) * block + c - data["column"])
            * data["resolution"],
            "data_x": dd[br - h : br + h + 1].mean(axis=0),
            "model_x": ff[br - h : br + h + 1].mean(axis=0),
            "y_mm": (data["row"] - (numpy.arange(d.shape[0]) * block + c))
            * data["resolution"],
            "data_y": dd[:, bc - h : bc + h + 1].mean(axis=1),
            "model_y": ff[:, bc - h : bc + h + 1].mean(axis=1),
        }


def exposure(r, imp: dict, mask: numpy.ndarray | None) -> dict:
    """A data step's camera, for `frames()`: {level, noise, counts}, the raw frames' median level and its noise (the
    robust standard deviation of neighboring pixels' difference inside the screen and `beam_image.BEAM_EXCLUDE_SIGMAS`
    of the beam away),
    and the counts of the improved stack `imp` (`beam_image.improved()`'s), its saturated pixels at
    the fit's value where higher, within the fit's window."""
    f = imp["fit"]
    y, x = numpy.mgrid[: r.images.shape[1], : r.images.shape[2]]
    far = (y - f["row"]) ** 2 + (x - f["column"]) ** 2 > (
        beam_image.BEAM_EXCLUDE_SIGMAS * f["sigma_major"]
    ) ** 2
    if mask is not None:
        far &= mask
    m = numpy.median(r.images[:, far])
    # the noise from neighbors along the rows (the 640 axis: the other one is interlaced), which the screen's glow and
    # the holder's slow structure drop out of
    b = far[1:] & far[:-1]
    d = (r.images[:, 1:] - r.images[:, :-1])[:, b] / math.sqrt(2)
    return {
        "level": float(m),
        "noise": float(1.4826 * numpy.median(numpy.abs(d - numpy.median(d)))),
        "counts": float(_filled(imp)[_window(imp)].sum()),
    }


def frames(
    cam: dict,
    x_mm: numpy.ndarray,
    y_mm: numpy.ndarray,
    counts: float,
    shape: tuple = (640, 480),
    shots: int = 1,
    jitter_mm: float = 0.0,
    level: float = 40.0,
    noise: float = 4.0,
    psf_px: float = 0.0,
    seed: int = 0,
):
    """A step of `shots` frames (`shape`) of the beam whose particles are at (`x_mm`, `y_mm`) on the screen, seen by
    camera `cam` (`camera()`): the particles' counts (`counts` in all, per shot), blurred by a Gaussian of `psf_px`,
    each shot moved by a normal jitter of `jitter_mm` in x and y, on `level` with a normal `noise`, clipped to the
    camera's range. As `beam_image.cleaner()`, `shot_positions()` and `improved()` read a step (no background).
    """
    g = numpy.random.default_rng(seed)
    md = {
        "screen_name": cam["screen"],
        "center": cam["center"],
        "radius": cam["radius"],
        "resolution": cam["resolution"],
    }
    e = (numpy.arange(shape[0] + 1) - 0.5, numpy.arange(shape[1] + 1) - 0.5)
    out = []
    for _ in range(shots):
        d = g.normal(0.0, jitter_mm, 2) if jitter_mm else (0.0, 0.0)
        row, col = to_pixels(cam, x_mm + d[0], y_mm + d[1])
        h = numpy.histogram2d(row, col, bins=e)[0] * (counts / len(x_mm))
        if psf_px:
            h = scipy.ndimage.gaussian_filter(h, psf_px, mode="constant")
        out.append(
            numpy.clip(h + level + noise * g.standard_normal(shape), 0.0, CLIP_COUNTS)
        )
    return types.SimpleNamespace(images=numpy.array(out), metadata=md, background=None)


def measure(
    r, opts: tuple = beam_image.DEFAULTS, static: dict | None = None
) -> dict | None:
    """The data's pipeline on step `r` (as `frames()` makes it, or a data step): `beam_image.improved()` of its shots,
    cleaned as `opts` and `static` say (`beam_image.cleaner()`: the data viewers' default, or, for a data step,
    `("away", False)` with its dataset's `beam_image.dataset_frames()` to take the screen's glow off), or None if it
    has no beam."""
    m = beam_image.screen_mask(r.images.shape[1:], r.metadata)
    c = beam_image.cleaner(r, m, opts, static or {})[0]
    p, o = beam_image.shot_positions(r, m, c)
    return beam_image.improved(r, m, c, p, o)


def sizes(imp: dict, cam: dict) -> dict | None:
    """The beam's sizes in its frame (x across, y up, [mm]) from an improved stack `imp` (`beam_image.improved()`'s)
    seen by camera `cam` (`camera()`), or None if it has no fit: `fit` the Gaussian's 2x2 size matrix, `rms10` that of
    the pixels above `beam_image.RMS_FRACTION` of the fit's peak (its saturated pixels at the fit's value where higher),
    each {xx, yy, xy [mm^2], sigma_x, sigma_y [mm], tilt_deg (the major axis' angle from x toward y)}, less the
    smoothing box's spread; `r50` and `r80` [mm] the radii about the fit's center holding those fractions of the counts
    within the fit's window (`RADIUS_FRACTIONS`), on the stack's own background (`improved()` takes it off; the fit's
    pedestal is not the background on a beam that is not a Gaussian: on a flat top it is below zero); `core` the 2x2
    size matrix of the core's pixels, unweighted (`CORE_FRACTION`: a saturated beam's flat top, the screen's halo about
    it left out; a uniform disk of radius R is R/2 a side); `saturated` the fit's."""
    f = imp and imp.get("fit")
    if not f:
        return None
    a = numpy.linalg.inv(cam["matrix"])
    box = beam_image.BOX_VARIANCE * a @ a.T
    _, _, _, s1, s2, t = f["model"][:6]
    # the fit's angle is from the columns toward the rows (down); v is up
    q = numpy.array([[math.cos(-t), -math.sin(-t)], [math.sin(-t), math.cos(-t)]])
    res = {
        "fit": _matrix(a @ q @ numpy.diag([s1**2, s2**2]) @ q.T @ a.T - box),
        "saturated": f["saturated"],
    }
    w = _window(imp)
    img = _filled(imp)
    ys, xs = numpy.nonzero(w)
    x, y = to_beam(cam, ys, xs)
    v = img[w]
    k = v > beam_image.RMS_FRACTION * f["peak"]
    res["rms10"] = _moments(x[k], y[k], v[k] - beam_image.RMS_FRACTION * f["peak"], box)
    res["core"] = _core(imp, cam, w)
    x0, y0 = to_beam(cam, f["row"], f["column"])
    d = numpy.hypot(x - x0, y - y0)
    o = numpy.argsort(d)
    c = numpy.cumsum(v[o])
    for p in RADIUS_FRACTIONS:
        # the first radius the counts reach the fraction at (they are below 0 in places, so the sum is not monotonic);
        # none for a window whose counts sum to 0 or less
        res["r%d" % round(100 * p)] = (
            float(d[o][numpy.argmax(c >= p * c[-1])]) if c[-1] > 0 else None
        )
    return res


def stack(imps: list, metadata: dict) -> dict:
    """Improved stacks (`beam_image.improved()`'s, with fits) of one camera (`metadata`, a step's) moved by whole
    pixels onto the first one's fitted center and averaged, for `compare()`: {image (the mean), spread (the standard
    deviation over them, 0 for one), saturated (a pixel saturated in `SATURATED_SHARE` of them or more: the union of
    many steps' saturated cores is much wider than any one's; a pixel saturated in fewer is a little low), window (the
    first's fit window inside the screen), row, column (the center), n, resolution}.

    Raises:
        ValueError: none of `imps` has a fit"""
    s = [x for x in imps if x and x.get("fit")]
    if not s:
        raise ValueError("no improved stack with a fit")
    r0, c0 = s[0]["fit"]["row"], s[0]["fit"]["column"]
    a, sat = [], numpy.zeros(s[0]["image"].shape)
    for x in s:
        dy, dx = int(round(r0 - x["fit"]["row"])), int(round(c0 - x["fit"]["column"]))
        a.append(beam_image._shift(x["image"], dy, dx))
        sat += beam_image._shift(x["saturated"].astype(float), dy, dx)
    m = beam_image.screen_mask(s[0]["image"].shape, metadata)
    w = _window(s[0])
    return {
        "image": numpy.mean(a, axis=0),
        "spread": numpy.std(a, axis=0),
        "saturated": sat >= SATURATED_SHARE * len(s),
        "window": w if m is None else w & m,
        "row": float(r0),
        "column": float(c0),
        "n": len(s),
        "resolution": float(metadata["resolution"]),
    }


def to_beam(cam: dict, row, col) -> tuple:
    """The beam's (x, y) [mm] at the frame's (`row`, `col`) [px] of camera `cam` (`camera()`)."""
    u = numpy.asarray(col, dtype=float) - cam["center"][1]
    v = cam["center"][0] - numpy.asarray(row, dtype=float)
    x, y = numpy.linalg.solve(cam["matrix"], numpy.array([u.ravel(), v.ravel()]))
    return x.reshape(u.shape), y.reshape(u.shape)


def to_pixels(cam: dict, x_mm, y_mm) -> tuple:
    """The frame's (row, column) [px] of the beam's (`x_mm`, `y_mm`) on camera `cam` (`camera()`)."""
    x, y = numpy.asarray(x_mm, dtype=float), numpy.asarray(y_mm, dtype=float)
    u, v = cam["matrix"] @ numpy.array([x.ravel(), y.ravel()])
    return (cam["center"][0] - v).reshape(x.shape), (cam["center"][1] + u).reshape(
        x.shape
    )


def _blocks(a: numpy.ndarray, w: numpy.ndarray, block: int) -> numpy.ndarray:
    """The sums of `a` where `w` over `block` x `block` blocks of pixels (the rows and columns past the last whole
    block dropped)."""
    r, c = a.shape[0] // block * block, a.shape[1] // block * block
    v = numpy.where(w, a, 0.0)[:r, :c]
    return v.reshape(r // block, block, c // block, block).sum(axis=(1, 3))


def _core(imp: dict, cam: dict, window: numpy.ndarray) -> dict:
    """`sizes()`' core of the improved stack `imp` within `window`, seen by camera `cam`."""
    a = scipy.ndimage.gaussian_filter(
        numpy.asarray(imp["image"], dtype=float), CORE_SMOOTH_PX
    )
    k = window & (a >= CORE_FRACTION * numpy.percentile(a[window], CORE_PERCENTILE))
    n, c = scipy.ndimage.label(k)
    if c > 1:
        k = n == 1 + int(numpy.argmax(numpy.bincount(n[k])[1:]))
    ys, xs = numpy.nonzero(k)
    x, y = to_beam(cam, ys, xs)
    return _moments(x, y, numpy.ones(len(x)), numpy.zeros((2, 2)))


def _filled(imp: dict) -> numpy.ndarray:
    """The improved stack with its saturated pixels at the fit's value where that is higher (their counts as read are
    clipped)."""
    img = numpy.array(imp["image"], dtype=float)
    s = imp["saturated"]
    if s is not None and s.any():
        yy, xx = numpy.nonzero(s)
        img[s] = numpy.maximum(
            img[s], beam_image._gauss_model(imp["fit"]["model"], yy, xx)
        )
    return img


def _matrix(m: numpy.ndarray) -> dict:
    """{xx, yy, xy, sigma_x, sigma_y, tilt_deg} of the 2x2 size matrix `m` [mm^2]."""
    return {
        "xx": float(m[0, 0]),
        "yy": float(m[1, 1]),
        "xy": float(m[0, 1]),
        "sigma_x": float(math.sqrt(max(m[0, 0], 0.0))),
        "sigma_y": float(math.sqrt(max(m[1, 1], 0.0))),
        "tilt_deg": float(
            math.degrees(0.5 * math.atan2(2 * m[0, 1], m[0, 0] - m[1, 1]))
        ),
    }


def _moments(x, y, w, box: numpy.ndarray) -> dict:
    """`_matrix()` of the weighted second moments of (`x`, `y`) less `box`."""
    s = w.sum()
    cx, cy = (w * x).sum() / s, (w * y).sum() / s
    dx, dy = x - cx, y - cy
    m = numpy.array(
        [
            [(w * dx * dx).sum() / s, (w * dx * dy).sum() / s],
            [(w * dx * dy).sum() / s, (w * dy * dy).sum() / s],
        ]
    )
    return _matrix(m - box)


def _window(imp: dict) -> numpy.ndarray:
    """True in the fit's window (`beam_image.GAUSS_WINDOW_SIGMAS` of its major sigma about its center, at least
    `beam_image.GAUSS_MIN_WINDOW`) of the improved stack, as `beam_image.improved()` takes it.
    """
    f = imp["fit"]
    h = int(
        max(
            beam_image.GAUSS_WINDOW_SIGMAS * f["sigma_major"],
            beam_image.GAUSS_MIN_WINDOW,
        )
    )
    w = numpy.zeros(imp["image"].shape, dtype=bool)
    w[
        max(int(f["row"]) - h, 0) : int(f["row"]) + h + 1,
        max(int(f["column"]) - h, 0) : int(f["column"]) + h + 1,
    ] = True
    return w
