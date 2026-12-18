"""The AWA screens' beam images, measured: what the data viewers show and what the twin is to be calibrated on.

A step (`read_step()`, with a screen's calibration corrected where its files carry another screen's, `CALIBRATIONS`,
and a back-mounted screen's pixel size, `resolution()`)
is de-interlaced (`deinterlace()`) and cleaned (`cleaner()`: the file's background if it is free of the beam, else only
the frame's level), its shots' beams found (`shot_positions()`) and the step's taken from the good ones (`step_median()`),
and its good shots stacked and fitted with a Gaussian and halo (`improved()`). `dataset_table()` does every step of a
dataset, with the flags that need the other steps (`untrust()`) and whether each is trusted for calibration
(`UNTRUSTED`). No web code: the data viewer (`awa_twin_apps.data_viewer.server`) and the image viewer serve it.

Positions and sizes in mm (`x`, `y`, `sigma_x`, ...) are in AWA's frame, as awa_tools' `img[x, y]`: x along a frame's
rows' index (its first axis, the camera's 640 side), y along its columns' (the 480 side), from the screen's center.
The camera's small angle (`synthetic_camera.CAMERAS`) is not taken back: the beam's frame (`synthetic_camera.to_beam()`)
does that.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import datetime
import math
import warnings

import numpy
import scipy.ndimage
import scipy.spatial

from awa_twin_apps import hints, scans

BACKGROUND_BLOCK = 48
# the side, in pixels, of the clean frame's smoothing box
BOX_PX = 5
# the variance [px^2, per axis] the clean frame's smoothing box adds to a beam
BOX_VARIANCE = (BOX_PX**2 - 1) / 12.0
# the fraction of the smoothed peak above which the beam's weight is taken
CORE_FRACTION = 0.6
# the fraction of the peak above which the weight is the beam's, for its position
POSITION_FRACTION = 0.2
# the half side, in pixels, of the window the beam's centroid starts in
CORE_PX = 40
# a step's beam is diffuse if it is wider than this many times the median width of the dataset's beams (of at least
# `FAINT_MIN_STEPS` steps): a wash or a scraped arc in a scan of a compact beam. A width of its own says nothing: the
# early DYG2 files' compact beam is 2.2 mm, the K2 scan's 1-2 mm. The widest steps are 1.83 times their dataset's
# (XCZ1001), 1.38 (K2), at most 1.23 elsewhere (2026-11-24).
DIFFUSE_RATIO = 2.0
# a beam within this many of its widths (at least this many pixels, as the mask clips a beam
# there and narrows it) of the edge of the masked screen is clipped by it
EDGE_MIN_PX = 15.0
EDGE_WIDTHS = 2.0
# and a fitted beam whose center is within this many of its fitted sigmas (major axis) of either edge is clipped: the
# core the position measures can be much narrower than the beam (a broad glow, K2 step 50)
EDGE_FIT_SIGMAS = 1.0
# the rounds of re-centering the window on the beam's centroid
ITERATIONS = 4
# the fraction of a screen's radius inside which the frame is kept
MASK_FRACTION = 0.95
# the window around the beam's centroid is this many rms sizes, within these limits [px]
MAX_WINDOW_PX = 150
MIN_WINDOW_PX = 20
WINDOW_SIGMAS = 2.0
# the peak of the smoothed clean frame must be this many noise sigmas high
PEAK_SIGMAS = 3.0
# and at least this many counts, or it is the camera's noise floor and not a beam (the camera is 10 bits)
MIN_PEAK_COUNTS = 50.0
# a fit whose pedestal is below zero by more than this fraction of its peak is no fit: with only the frame's level taken
# off, real beams' pedestals are -3% to +8% of their peaks (2026-11-24: K2, XCZ1001, YCZ1001, DYG1, DYG3-5); a faint
# streak fitted as a long Gaussian sinks it (K2 steps 46 and 47: -26% and -11%)
MAX_NEGATIVE_PEDESTAL = 0.08
# the side [px] of the box the clean frame is smoothed with for the position
POSITION_BOX_PX = 9
# the side [px] of the box the start of the beam's search is found in
COARSE_BOX_PX = 31
# a shot is an outlier if it is this many median widths from the median position (with this many
# shots with a beam, at least)
OUTLIER_MIN_SHOTS = 3
OUTLIER_WIDTHS = 3.0
# a frame is saturated if this many pixels inside the screen read at least this many counts (the
# camera's range is 10 bits, 1023)
SATURATED_COUNTS = 1000
SATURATED_PIXELS = 20
# a frame is interlaced (the frame grabber's two fields are read at different times, and the beam's pulse lands in one)
# if the lines of one field, every other one along axis 1 (the 480 axis), hold less than this fraction of the light over
# the dark level
INTERLACE_SHARE = 0.35
# the ways the clean image gets its background: `auto` the file's background if it passes
# `_background_usable()`, else `block`, the median of blocks of the frame itself; `away` each pixel's median over
# the dataset's frames whose beam was away from it (`_away()`: the light that does not move with the beam, the
# screen's glow, without the beam's halo; needs the beam to move); `dataset` the median of the dataset's frames
# (needs the beam to move); `file` the file's own; `none` only the frame's median level
BACKGROUNDS = ("auto", "away", "block", "dataset", "file", "none")
# A background for measuring (`preprocess.MEASURED`), not one of the viewers' choices (`BACKGROUNDS`): the file's where
# it is usable (free of the beam, trusted), else `away`. The file's is the dark current of its own moment; `away` is the
# dataset's, and on 2026-12-03 the dark current's streaks change between steps (YAG1's trim scans: rms above 5% of the
# peak 2.3-2.6 mm with the file's, 4-5 mm with `away`'s streaks); 2026-11-19's files' hold the beam, so it is `away`.
FILE_OR_AWAY = "file_or_away"
# `away` (`_away()`): a pixel is away from a frame's beam outside its footprint, which is the light about its peak
# above a fraction of the peak over the frame's level (smoothed by `AWAY_SMOOTH_PX`) widened by `AWAY_MARGIN_PX`: the
# fraction `AWAY_GLOW_FACTOR` times the frame's glow (the 90th percentile of the screen's light over the level, as a
# fraction of the peak), within `AWAY_FOOTPRINT`,
# and at least `AWAY_WIDTHS` of its widths (`_position()`'s rms) from it; a pixel's median is of at least
# `AWAY_MIN_FRAMES` frames, else the frames' level. 4 widths keep YAG1's halo of 2026-11-19 (sigma 4.5 mm about a 3 mm
# core) out; the footprint DYG2's saturated, elongated beam (2026-11-19 20:17: still 600 counts over the level 40-75 px
# from its center, where its core is 8 px wide), and the halo of a beam on a dim screen (DYG3's glow is 6% of the peak:
# at 50% its halo, +35 counts 3-6 mm out, stayed in the frame). DYG2's glow is 38% of the peak (DYG1's 11%, the K2
# scan's 10%), and a threshold below it would take the glow in. `AWAY_HOLD`: the frame made holds the beam, and is not used, if
# it is more than this fraction of the beams' median peak above its level where a beam was.
AWAY_FOOTPRINT = (0.1, 0.5)
AWAY_GLOW_FACTOR = 1.3
AWAY_HOLD = 0.5
AWAY_MARGIN_PX = 25
AWAY_MIN_FRAMES = 5
AWAY_SMOOTH_PX = 9
AWAY_WIDTHS = 4.0
# a file background holds the beam (`_background_usable()`) if the frame less the background leaves a hole deeper
# than this fraction of the beam it leaves (`_hole()`), keeps a peak under the second fraction of the frame's, or keeps
# a beam whose part
# above half its peak, smoothed with a box of the fourth's side [px] (the clean frame's edges are ragged), fills less
# than the third fraction of its convex hull (or not its own centroid). Tried on 2026-11-19 (backgrounds holding the
# beam: 8 of 87 pass) and 2026-12-03 (dark current behind the beam: 166 of 182 YAG2-5 steps pass; the YAG3 MSol scan's
# 300 and 350 A steps, saturated in both, fail). The hole, on the plain difference since 2026-12-11: the steps with
# backgrounds that do not hold the beam 0.03-0.22 (YAG1's trim scans 0.08-0.21), those that do 0.3-1.8 (the phasing
# runs on EYG1, QDZ2001 on EYG1); the BAX runs' YAG1 0.1-1.4, the dark current's focused spot behind the beam.
# The shape test checked 2026-12-18: centering_DYG1_20261203_180734's steps 19 and 20 (solidity 0.69, 0.67) are
# rightly rejected, their backgrounds holding the beam. Keeping the file's background on the 21 steps the shape test
# alone rejects (all DYG1, 2026-12-03: centering_DYG1 and the BAX runs) brought in backgrounds that hold the beam (the
# difference a ring or a crescent): do not loosen it.
BACKGROUND_HOLE = 0.25
BACKGROUND_KEEPS = 0.1
BACKGROUND_SMOOTH_PX = 9
BACKGROUND_SOLIDITY = 0.7
# a pixel is hot or dead if it is this many noise sigmas out of its 8 neighbors' range (and by this fraction of its
# height over the frame's level) in at least this
# fraction of the dataset's frames (at least `PIXEL_FRAMES` of them), at most `PIXEL_SAMPLE` read
PIXEL_FRACTION = 0.6
PIXEL_FRAMES = 3
PIXEL_ISOLATION = 0.25
PIXEL_SAMPLE = 30
PIXEL_SIGMAS = 6.0
# the options of the clean image: (background, fix hot and dead pixels)
# the Gaussian fit: Levenberg-Marquardt rounds; the narrowest beam [px] it accepts; its window, in fitted
# sigmas (at least this many pixels) about the beam; the fraction of the peak above which `rms10` is taken
GAUSS_ITERATIONS = 60
GAUSS_HALO_SIGMAS = 2.0
GAUSS_HALO_START = 4.0
GAUSS_MIN_SIGMA = 2.0
GAUSS_WINDOW_PIXELS = 50
GAUSS_START_FRACTION = 0.05
GAUSS_MIN_WINDOW = 25
GAUSS_WINDOW_SIGMAS = 3.5
RMS_FRACTION = 0.1
# the beam is left out of the background plane's fit beyond this many sigmas
BEAM_EXCLUDE_SIGMAS = 4.0
PLANE_STEP = 4
DEFAULTS = ("auto", False)
# a step's beam is too faint to be the beam (`no beam`) if its peak is under this fraction of the dataset's typical
# beam: that percentile of its steps' peaks (with a beam), of at least this many steps. Faint features where the beam is
# off the screen (Trim1_x scan steps 1-5 and 23-25: 0.23-0.25) and the K2 scan's faint steps (0.05-0.47) are under it;
# the faintest real beams are over it (K2 step 38 0.58, DYG4 0.5, XCZ1001's arc 0.67)
FAINT_FRACTION = 0.4
# ... and its light (peak times width squared) under this fraction of that percentile of its steps' light: a beam
# spread wide carries the charge at a lower peak. 2026-12-03's centering_DYG1 180734: YAG1's broad steps 0.35-0.39 by
# peak, 0.59-1.2 by light; the features where the beam is off the screen 0.40-0.41 by light (Trim1_x steps 2-3, a K2
# phasing step on EYG1)
FAINT_LIGHT_FRACTION = 0.5
FAINT_PERCENTILE = 75
FAINT_MIN_STEPS = 3
# the flags of a step that make it not trusted: nothing to fit a model to (`no beam`, `no fit`, `diffuse`), a
# measurement that is not the beam (`edge`, `jump`), or one its file marks untrusted (`marks()`: `marked`, `stale?`).
# `saturated` and `outliers` do not: the first only bounds the size and the second shots were left out of the step's
# median.
UNTRUSTED = ("diffuse", "edge", "jump", "marked", "no beam", "no fit", "stale?")
# POSIT: utils/fix_data.py's reason for a step check_data could not tell stale starts with this (`marks()`)
STALE_REASON = "stale?"
# a step jumps if its beam is this many median widths from the median of its neighbors' (this many on each
# side) and its width is out of this range of theirs
JUMP_NEIGHBORS = 2
JUMP_WIDTHS = 6.0
JUMP_WIDTH_RATIO = (0.4, 2.5)
# screens whose files carry a wrong calibration, and the one to use instead (only the screen named: DYG2's own files keep
# DYG2's): `file` the file's (center (row, column)
# and radius [px]) that is replaced, within `CALIBRATION_MATCH_PX`, so a file with a calibration of its own keeps it.
# EYG1's files carry DYG6's numbers; its own are of the holder's bright rim, fitted to the median of the K2 scan's
# frames (2026-11-23), and 25 mm over the radius, as for the other screens (a 50 mm YAG).
CALIBRATIONS = {
    "EYG1": {
        "file": {"center": [329.29, 247.35], "radius": 200.16},
        "center": [382.1, 290.9],
        "radius": 270.3,
        "resolution": 0.0925,
        "note": "the holder's rim fitted to the K2 scan's frames; the files carry DYG6's",
    },
    # DYG3's first file (centering_DYG3_..220607) carries DYG2's; its second file and awa_tools' Zone1.yaml have this
    # center (the radius and pixel size are still DYG2's in both; the frames' own circle is 203.6 px, the same within
    # 0.2%, so they hold for AWA's 50 mm screen seen from the front, as every file's 25 mm over its radius assumes)
    "DYG3": {
        "file": {"center": [395.13, 241.36], "radius": 203.86},
        "center": [387.41, 288.17],
        "radius": 203.86,
        "resolution": 0.12263,
        "note": "the center of the second DYG3 file and awa_tools' YAML; the first file carries DYG2's",
    },
}
CALIBRATION_MATCH_PX = 1.0
# How far across [mm] each screen's YAG is in its camera's frame, the files' and awa_tools' calibrations 25 mm over the
# screen's radius (`YAG_ACROSS_MM`, a YAG seen from the front): one mounted in the back of its holder is less (AWA,
# 2026-11-30: 44.5 mm), so its pixels are smaller (`resolution()`). AWA's run notes of 2026-12-03: DYG1-DYG4 in front,
# DYG5 in back; EYG1's not known.
SCREEN_ACROSS_MM = {"DYG5": 44.5}
YAG_ACROSS_MM = 50.0


def clean_frame(
    image: numpy.ndarray, mask: numpy.ndarray | None = None
) -> numpy.ndarray:
    """`image` less its background, smoothed with a `BOX_PX` box. The background is the median of
    each `BACKGROUND_BLOCK` block (of the pixels inside `mask` if given, the global median where a
    block has few), smoothed over a block so it has no steps."""
    k = BACKGROUND_BLOCK
    r, c = image.shape[0] // k * k, image.shape[1] // k * k
    if r == 0 or c == 0:
        return _box(image - numpy.median(image), BOX_PX)
    v = image if mask is None else numpy.where(mask, image, numpy.nan)
    blocks = v[:r, :c].reshape(r // k, k, c // k, k)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        b = numpy.nanmedian(blocks, axis=(1, 3))
        level = numpy.nanmedian(v)
    b = numpy.where(
        numpy.isfinite(b) & (numpy.isfinite(blocks).sum(axis=(1, 3)) > k * k // 4),
        b,
        level,
    )
    b = numpy.repeat(numpy.repeat(b, k, axis=0), k, axis=1)
    b = numpy.pad(b, ((0, image.shape[0] - r), (0, image.shape[1] - c)), mode="edge")
    return _box(image - _box(b, k + 1), BOX_PX)


def cleaner(r: scans.StepData, mask, opts: tuple, static: dict) -> tuple:
    """(the function that cleans a frame of step `r` as `opts` says, a note on the background used).

    `opts` is (background, pixels): the background is one of `BACKGROUNDS`, pixels whether the
    dataset's hot and dead pixels (`static["bad"]`) are replaced by their neighbors' median first. A
    background that cannot be had (the beam did not move for `dataset`, no file background) falls back to
    `block`, and the note says so.

    A step whose file has no background, or one that holds the beam (`_background_usable()`), has no background to
    choose but `away`: whatever else `opts` says, only the frame's median level is taken off (`none`), as the frame's
    own blocks and the dataset's median take a broad or still beam for the background. `away` (`static["away"]`,
    `dataset_frames()`) is made without the beam, so it is the step's whatever its file holds; where the beam did not
    move away from a pixel often enough it is the frames' level there, and if it moved too little anywhere it is
    `none` (`static["away_note"]` says why). `FILE_OR_AWAY` is `file` where the step's file background is usable, else
    `away`. `file_background` of the function says if the step had the choice."""
    bg, pixels = opts
    bad = static.get("bad") if pixels else None
    usable, why = False, "no file background"
    if r.background is not None:
        usable, why = _background_usable(r.images.mean(axis=0), r.background, mask)
    if bg == FILE_OR_AWAY:
        bg = "file" if usable else "away"
    if not usable and bg != "away":
        bg = "none"
    note = {
        "auto": "block median",
        "away": "the dataset's frames where the beam was away",
        "block": "block median",
        "dataset": "the dataset's median frame",
        "file": "the file's background",
        "none": "none (the frame's median level)",
    }[bg]
    if not usable and bg != "away":
        note = f"none (the frame's median level): {why}"
    sub = None
    if bg == "away":
        if static.get("away") is not None:
            sub = static["away"]
        else:
            bg, note = "none", "none (the frame's median level): " + static.get(
                "away_note", "the beam did not move away enough for `away`"
            )
    elif bg in ("auto", "file"):
        # POSIT: the file's background is a raw camera frame, interlaced as the step's frames are; `dataset` and
        # `away` are made of de-interlaced frames (`dataset_frames()`)
        sub, note = r.background, why
    elif bg == "dataset":
        if static.get("median") is not None and static["moved"]:
            sub = static["median"]
        else:
            note = (
                "block median (the beam did not move enough for the dataset's median)"
            )
    if pixels and bad is None:
        note += "; no pixel map (fewer than %d frames)" % PIXEL_FRAMES
    elif pixels:
        note += f"; {int(bad.sum())} hot or dead pixels replaced"

    def _prep(frame):
        f = _fix_pixels(deinterlace(frame, mask), bad)
        if sub is None:
            return f
        # the file's background with the frame's dark lines filled as the frame's are: else they keep the dark current
        # the frame's filled lines carry, and a comb of it is left
        s = deinterlace(sub, mask, frame) if sub is r.background else sub
        return f - (_fix_pixels(s, bad) if bad is not None else s)

    def _clean(frame):
        f = _prep(frame)
        if sub is not None or bg == "none":
            return _box(f - numpy.median(f if mask is None else f[mask]), BOX_PX)
        return clean_frame(f, mask)

    # `prep`: the frame with its pixels fixed and the file's or the dataset's background off, nothing more
    # (`improved()` fits its own background); `levels`: whether that has taken the background off
    _clean.prep, _clean.has_background = _prep, sub is not None
    _clean.file_background = usable
    return _clean, note


def dataset_frames(steps: list) -> dict:
    """What the frames of a dataset share, from up to `PIXEL_SAMPLE` of its steps (evenly chosen), `{median,
    away, away_note, bad, moved, frames}`: the median of their mean frames (the beam drops out where it moves), the
    median of each pixel over the frames whose beam was away from it (`_away()`: None, with `away_note` saying why, if
    no pixel has enough or it holds the beam), the hot and
    dead pixels (`_bad_pixels()`), whether the beam moved by more than twice its width (the std of its
    block-cleaned position over the median width: else the median still holds it), and how many frames.
    """
    n = len(steps)
    pick = numpy.unique(numpy.linspace(0, n - 1, min(n, PIXEL_SAMPLE)).astype(int))
    frames, found, masks = [], [], []
    for j in pick:
        r = read_step(steps[j])
        m = screen_mask(r.mean.shape, r.metadata)
        f = deinterlace(r.images.mean(axis=0), m)
        frames.append(f)
        found.append(_position(f, m, r.metadata))
        masks.append(m)
    pos = [p for p in found if p]
    moved = False
    if len(pos) >= 2:
        sd = max(
            numpy.std([p["row"] for p in pos]), numpy.std([p["column"] for p in pos])
        )
        moved = bool(sd > 2.0 * numpy.median([p["width_px"] for p in pos]))
    med = numpy.median(frames, axis=0) if len(frames) >= 2 else None
    a, n = (
        _away(frames, found, med, masks)
        if med is not None
        else (None, "fewer than 2 frames")
    )
    return {
        "median": med,
        "away": a,
        "away_note": n,
        "bad": _bad_pixels(frames),
        "moved": moved,
        "frames": len(frames),
    }


def dataset_table(
    steps: list, opts: tuple, static: dict, fits: bool, each=None
) -> dict:
    """The table of `Viewer.table()` for `steps`, cleaned as `opts` says (`cleaner()`), with the fits if `fits`;
    `each(index, r, mask, clean, imp)` is called with each step's data, mask, clean function and stack (`improved()`'s,
    None without `fits`), for a caller that keeps them (`preprocess`)."""
    pvs, flags, found, cameras, n = {}, [], [], [], len(steps)
    for i, s in enumerate(steps):
        r = read_step(s)
        m = screen_mask(r.mean.shape, r.metadata)
        clean = cleaner(r, m, opts, static)[0]
        pos, out = shot_positions(r, m, clean)
        p = step_median(pos, out)
        imp = improved(r, m, clean, pos, out) if fits else None
        if each:
            each(i, r, m, clean, imp)
        p, x, y = step_beam(p, imp, fits)
        f = (imp or {}).get("fit")
        v = {k: float(a.mean()) for k, a in r.readbacks.items()}
        flags.append(x + marks(r.metadata))
        found.append(y)
        cameras.append(r.metadata.get("screen_name"))
        if p and "x" in p:
            v["beam x [mm]"], v["beam y [mm]"] = p["x"], p["y"]
            v["beam spread x [mm]"], v["beam spread y [mm]"] = p["std_mm"]
        if p and "width_mm" in p:
            v["beam rms [mm]"] = p["width_mm"]
        if p:
            v["beam shots used"] = p["good"]
        if f:
            for k, c in (
                ("sigma_x_mm", "beam sigma x [mm]"),
                ("sigma_y_mm", "beam sigma y [mm]"),
                ("rms10_x_mm", "beam rms10 x [mm]"),
                ("rms10_y_mm", "beam rms10 y [mm]"),
                ("halo_sigma_mm", "beam halo sigma [mm]"),
            ):
                if k in f:
                    v[c] = f[k]
            v["beam fit saturated [%]"] = 100 * f["saturated"]
            if "halo_fraction" in f:
                v["beam halo fraction [%]"] = 100 * f["halo_fraction"]
        for k, x in v.items():
            pvs.setdefault(k, [None] * n)[i] = x
    res = [None if x is None else [x[0], x[1], x[2], x[4]] for x in found]
    untrust(flags, found, cameras)
    # a step `untrust()` finds too faint to be the beam has none: its beam's columns go
    for i, x in enumerate(found):
        if x is None and res[i] is not None:
            for k, v in pvs.items():
                if k.startswith("beam "):
                    v[i] = None
    if fits:
        pvs["beam trusted"] = [
            0 if any(f in UNTRUSTED for f in x) else 1 for x in flags
        ]
    return {
        "fits": fits,
        "value": [s.value for s in steps],
        "time": [s.time for s in steps],
        "flags": flags,
        "found": res,
        "cameras": cameras,
        "pvs": dict(sorted(pvs.items())),
    }


def deinterlace(
    frame: numpy.ndarray, mask: numpy.ndarray | None, like: numpy.ndarray | None = None
) -> numpy.ndarray:
    """`frame` with the lines of its dark field replaced by the mean of their two neighbors (of the field with the beam)
    if it is interlaced (`interlace()`), else `frame`; the field and whether it is interlaced are `like`'s if given (a
    background filled as the frame it is taken from)."""
    d = interlace(frame if like is None else like, mask)
    if d is None:
        return frame
    n = frame.shape[1]
    j = numpy.arange(d["dark"], n, 2)
    # at the frame's edge a line has one neighbor
    lo, hi = numpy.where(j > 0, j - 1, j + 1), numpy.where(j < n - 1, j + 1, j - 1)
    out = frame.astype(float)
    out[:, j] = (out[:, lo] + out[:, hi]) / 2
    return out


def improved(
    r: scans.StepData,
    mask: numpy.ndarray | None,
    clean,
    positions: list,
    outliers: list,
) -> dict | None:
    """The step's improved image and the beam in it, or None if no shot has a beam.

    Each shot that is not an outlier is cleaned (`clean`), shifted by whole pixels so its beam is at
    the median position of those shots, and the shifted frames are averaged. The beam is then fitted
    (`_gauss_fit()`) without the pixels that were saturated (`SATURATED_COUNTS`) in half of the shots
    or more, as they hide the core's width; its size is also the rms of the pixels above `RMS_FRACTION`
    of its peak (`rms10`). Returns {image, saturated (its pixels saturated in half of the shots or more, inside the screen), shots (used), position (the shots' median, `step_median()`),
    fit (`_gauss_fit()` with x, y [mm] and the sigmas in mm where the screen is known, and `rms10_x`,
    `rms10_y` [px, mm], `saturated` the fraction of the fit window masked, `clipped_peak` and `filled_peak` the highest
    saturated pixel as read and at the fit's value where that is higher)}, or None. The image stays clipped: the twin's is
    to be clipped the same way to compare."""
    med = step_median(positions, outliers)
    if med is None:
        return None
    good = [i for i, (p, o) in enumerate(zip(positions, outliers)) if p and not o]
    stack = numpy.zeros(r.images.shape[1:])
    sat = numpy.zeros(r.images.shape[1:])
    for i in good:
        dy = int(round(med["row"] - positions[i]["row"]))
        dx = int(round(med["column"] - positions[i]["column"]))
        stack += _shift(clean(r.images[i]), dy, dx)
        # on the de-interlaced frame: its filled lines next to clipped ones are clipped too
        sat += _shift(deinterlace(r.images[i], mask) >= SATURATED_COUNTS, dy, dx)
    stack, sat = stack / len(good), sat / len(good)
    valid = sat < 0.5 if mask is None else (sat < 0.5) & mask
    limit = r.metadata.get("radius")
    fit = _gauss_fit(
        stack,
        valid,
        med["row"],
        med["column"],
        max(1.5 * med["width_px"], 4.0),
        False,
        limit,
        (med["row"], med["column"]),
        # without the second pass this is the final fit
        None if getattr(clean, "prep", None) else MAX_NEGATIVE_PEDESTAL,
    )
    res = {
        "image": stack,
        "shots": len(good),
        "position": med,
        "fit": None,
        "saturated": (sat >= 0.5) & (True if mask is None else mask),
    }
    if fit is None:
        return res if stack[valid].max() >= MIN_PEAK_COUNTS else None
    # the block median of `clean` follows a beam as big as the blocks, so the background is fitted
    # again, a plane over the screen away from the beam (`BEAM_EXCLUDE_SIGMAS`), and the beam refitted
    prep = getattr(clean, "prep", None)
    if prep is not None:
        raw = numpy.zeros(stack.shape)
        for i in good:
            dy = int(round(med["row"] - positions[i]["row"]))
            dx = int(round(med["column"] - positions[i]["column"]))
            raw += _shift(prep(r.images[i]), dy, dx)
        raw /= len(good)
        stack = _box(
            raw
            - _plane(
                raw,
                mask,
                fit["row"],
                fit["column"],
                BEAM_EXCLUDE_SIGMAS * fit["sigma_major"],
            ),
            BOX_PX,
        )
        again = _gauss_fit(
            stack,
            valid,
            fit["row"],
            fit["column"],
            fit["sigma_major"],
            True,
            limit,
            (med["row"], med["column"]),
            MAX_NEGATIVE_PEDESTAL,
        )
        if again is None:
            return (
                {**res, "image": stack}
                if stack[valid].max() >= MIN_PEAK_COUNTS
                else None
            )
        fit, res["image"] = again, stack
    # a Gaussian under `MIN_PEAK_COUNTS` high on the stack's fitted background is the camera's noise floor, not a
    # beam, whatever the shots' own peaks were (a poor choice of background leaves some)
    if fit["peak"] < MIN_PEAK_COUNTS:
        return None
    h = int(max(GAUSS_WINDOW_SIGMAS * fit["sigma_major"], GAUSS_MIN_WINDOW))
    ys = slice(max(int(fit["row"]) - h, 0), int(fit["row"]) + h + 1)
    xs = slice(max(int(fit["column"]) - h, 0), int(fit["column"]) + h + 1)
    win, ok = stack[ys, xs], valid[ys, xs]
    inside = numpy.ones(ok.shape, dtype=bool) if mask is None else mask[ys, xs]
    fit["saturated"] = float(
        ((sat[ys, xs] >= 0.5) & inside).sum() / max(inside.sum(), 1)
    )
    t = RMS_FRACTION * fit["peak"]
    yy, xx = numpy.mgrid[ys, xs][:, : win.shape[0], : win.shape[1]]
    w = numpy.where(ok & (win > t), win - t, 0.0)
    if w.sum() > 0:
        cy, cx = (w * yy).sum() / w.sum(), (w * xx).sum() / w.sum()
        # POSIT: AWA's x is along the rows' index, y along the columns' (the module's docstring)
        fit["rms10_x"] = float(math.sqrt((w * (yy - cy) ** 2).sum() / w.sum()))
        fit["rms10_y"] = float(math.sqrt((w * (xx - cx) ** 2).sum() / w.sum()))
    p, k = r.metadata.get("resolution"), r.metadata.get("center")
    if p:
        for n in (
            "halo_sigma",
            "sigma_x",
            "sigma_y",
            "sigma_major",
            "sigma_minor",
            "rms10_x",
            "rms10_y",
        ):
            if n in fit:
                fit[n + "_mm"] = fit[n] * p
    if p and k:
        fit["x"] = (fit["row"] - k[0]) * p
        fit["y"] = (fit["column"] - k[1]) * p
    fit["edge"] = _near_edge(
        fit["row"],
        fit["column"],
        EDGE_FIT_SIGMAS * fit["sigma_major"],
        stack.shape,
        r.metadata,
    )
    # the highest saturated pixel inside the screen, and the fit's highest value over them (where higher), for the facts
    f = (sat >= 0.5) & (True if mask is None else mask)
    yy, xx = numpy.nonzero(f)
    fit["clipped_peak"] = float(res["image"][f].max()) if f.any() else None
    fit["filled_peak"] = (
        float(numpy.maximum(res["image"][f], _gauss_model(fit["model"], yy, xx)).max())
        if f.any()
        else None
    )
    res["fit"] = fit
    return res


def interlace(frame: numpy.ndarray, mask: numpy.ndarray | None) -> dict | None:
    """`{dark, share}` if `frame` is interlaced: `dark` the field (0 or 1, the first line of it along axis 1) without
    the beam and `share` its fraction of the light over the frame's median, under `INTERLACE_SHARE`; else None (and for
    a frame with no light, as both fields of the noise hold half)."""
    m = numpy.ones(frame.shape, bool) if mask is None else mask
    h = numpy.where(m, frame - numpy.median(frame[m]), 0.0).clip(0)
    a, b = float(h[:, 0::2].sum()), float(h[:, 1::2].sum())
    if a + b <= 0 or min(a, b) / (a + b) >= INTERLACE_SHARE:
        return None
    return {"dark": 1 if a > b else 0, "share": min(a, b) / (a + b)}


def marks(metadata: dict) -> list:
    """The flags a step's file marks it with (`read_step()`'s metadata `untrusted`, utils/fix_data.py's reason): `stale?`
    where it left the step out as check_data could not tell (its frame may show the setting before, too near to tell),
    `marked` where it was marked by hand (`fix_data.py --untrusted`: its reason says why).
    """
    u = metadata.get("untrusted")
    if not u:
        return []
    return ["stale?"] if str(u).startswith(STALE_REASON) else ["marked"]


def read_step(step: scans.Step) -> scans.StepData:
    """`scans.read(step)` with its screen's calibration replaced if `CALIBRATIONS` has one for the file's, its pixel
    size a back-mounted screen's (`resolution()`; the metadata's `calibration_note` says either), and without its background if the hints do not trust it
    (`hints.background_trusted()`: those of 2026-11-19 hold the beam; the metadata's `background_note` says so).
    """
    r = scans.read(step)
    if r.background is not None and not hints.background_trusted(
        datetime.datetime.fromtimestamp(step.time)
    ):
        r.background = None
        r.mean = r.images.mean(axis=0)
        r.metadata = {
            **r.metadata,
            "background_note": "the file's background is not used: the hints do not trust it",
        }
    c = CALIBRATIONS.get(r.metadata.get("screen_name"))
    f = c and c["file"]
    if (
        f
        and "center" in r.metadata
        and math.hypot(
            r.metadata["center"][0] - f["center"][0],
            r.metadata["center"][1] - f["center"][1],
        )
        <= CALIBRATION_MATCH_PX
        and abs(r.metadata.get("radius", 0) - f["radius"]) <= CALIBRATION_MATCH_PX
    ):
        r.metadata = {
            **r.metadata,
            "center": c["center"],
            "radius": c["radius"],
            "resolution": c["resolution"],
            "calibration_note": c["note"],
        }
    p = resolution(r.metadata)
    if p != r.metadata.get("resolution"):
        n = r.metadata.get("calibration_note")
        r.metadata = {
            **r.metadata,
            "resolution": p,
            "calibration_note": (n + "; " if n else "")
            + f"mounted in the back: {SCREEN_ACROSS_MM[r.metadata['screen_name']]} mm across",
        }
    return r


def resolution(metadata: dict) -> float | None:
    """The screen's pixel size [mm] of `metadata` (a step's or awa_tools' YAML's: `screen_name`, `radius` [px],
    `resolution`): the given one, or for a screen mounted in the back (`SCREEN_ACROSS_MM`) the same scaled to its
    width (the given one is a front-mounted YAG's, `YAG_ACROSS_MM` across)."""
    p = metadata.get("resolution")
    a = SCREEN_ACROSS_MM.get(metadata.get("screen_name"))
    if a is None or p is None:
        return p
    return float(p) * a / YAG_ACROSS_MM


def screen_mask(shape: tuple, metadata: dict) -> numpy.ndarray | None:
    """True inside `MASK_FRACTION` of the screen's radius, None if the screen is not known."""
    if "center" not in metadata or "radius" not in metadata:
        return None
    y, x = numpy.mgrid[: shape[0], : shape[1]]
    c = metadata["center"]
    return (y - c[0]) ** 2 + (x - c[1]) ** 2 < (MASK_FRACTION * metadata["radius"]) ** 2


def shot_positions(r: scans.StepData, mask: numpy.ndarray | None, clean=None) -> tuple:
    """(each shot's `_position()`, whether each is an outlier (`_outliers()`)) for the step `r`, with
    `clean` the frame cleaner (`cleaner()`'s)."""
    p = [_position(f, mask, r.metadata, clean) for f in r.images]
    return p, _outliers(p)


def step_beam(p: dict | None, imp: dict | None, fits: bool) -> tuple:
    """(beam, flags, found) of a step whose beam is `p` (`step_median()`'s) and stack `imp` (`improved()`'s, if `fits`):
    the beam is None if the fits were made and the stack has no beam in it, whatever its shots' peaks were, and `edge` is
    added if the fit is near an edge (`improved()`); `found` is
    where the beam is and how wide, in pixels (whatever the calibration), and whether it was fitted, for `untrust()`.
    """
    if fits and imp is None:
        p = None
    if p is None:
        return None, ["no beam"], None
    f = (imp or {}).get("fit") or {}
    return (
        p,
        p["flags"]
        + (["edge"] if f.get("edge") and "edge" not in p["flags"] else [])
        + (["outliers"] if p["good"] < p["shots"] else []),
        (
            p["row"],
            p["column"],
            p["width_px"],
            not fits or imp.get("fit") is not None,
            p["peak"],
        ),
    )


def step_median(positions: list, outliers: list) -> dict | None:
    """The step's beam, from the shots that are not outliers: the median of their `row`, `column`,
    `width_px`, `width_mm`, `x` and `y`, their spread (`std_px` (row, column) and `std_mm` (x, y), the
    standard deviations), how many shots there are and how many were used (`shots`, `good`), the
    flags most of the used shots have. None if no shot has a beam.
    """
    good = [p for p, o in zip(positions, outliers) if p and not o]
    if not good:
        return None
    res = {
        k: float(numpy.median([p[k] for p in good]))
        for k in ("row", "column", "width_px", "width_mm", "x", "y", "peak")
        if k in good[0]
    }
    res["std_px"] = [float(numpy.std([p[k] for p in good])) for k in ("row", "column")]
    if "x" in res:
        res["std_mm"] = [float(numpy.std([p[k] for p in good])) for k in ("x", "y")]
    res["shots"], res["good"] = len(positions), len(good)
    res["flags"] = sorted(
        {
            f
            for p in good
            for f in p["flags"]
            if sum(f in q["flags"] for q in good) * 2 > len(good)
        }
    )
    return res


def untrust(flags: list, found: list, cameras: list | None = None) -> None:
    """Adds `no beam`, `diffuse`, `no fit` and `jump` to the steps' `flags` (lists, in place). `found` has, for each step, None (no
    beam) or (row, column, width [px], whether the beam was fitted (True if the fits were not made), peak [counts]);
    `cameras` each step's camera (`screen_name`), if known: each test is of a camera's steps among themselves (a
    centering run's are on several: on 2026-12-03 DYG3's and DYG5's saturated beams, peak 1023, made YAG1's broad
    unsaturated one, peak 280, `no beam` by the run's percentile).

    `no beam` (in place of the step's flags, and its beam then None for the rest): its peak is under `FAINT_FRACTION` of
    the `FAINT_PERCENTILE` of the steps' peaks and its light (peak times width squared) under `FAINT_LIGHT_FRACTION` of
    theirs (with `FAINT_MIN_STEPS` with a beam, at least), so it is something faint where the beam is not, not the beam
    (the beam off the screen), nor the beam spread wide. `diffuse`: its width is over `DIFFUSE_RATIO` of the
    median of the steps' widths (with `FAINT_MIN_STEPS` with a beam, at least).

    `no fit`: a beam was found but no Gaussian could be fitted to it. `jump`: the beam is more than `JUMP_WIDTHS`
    median widths from the median position of the `JUMP_NEIGHBORS` steps on each side, and its width is not within
    `JUMP_WIDTH_RATIO` of their median. Both are needed: a scan or a run moves the beam by a lot between steps, but
    a different, much narrower or wider thing than the beam of its neighbors is something else (a hot spot, a
    stray). A step without enough neighbors with a beam is not tested."""
    c = cameras or [None] * len(found)
    for k in dict.fromkeys(c):
        i = [j for j, x in enumerate(c) if x == k]
        f = [found[j] for j in i]
        # `flags`' lists are changed in place; `found`'s entries the test drops are put back
        _untrust_camera([flags[j] for j in i], f)
        for j, x in zip(i, f):
            found[j] = x


def _away(
    frames: list, positions: list, median: numpy.ndarray, masks: list | None = None
) -> tuple:
    """(each pixel's median over the `frames` whose beam (`positions`, `_position()`'s, None for a frame with none:
    all of it is away) does not cover it (`_footprint()`), where `AWAY_MIN_FRAMES` frames are, else the frames' level
    (`median`'s median inside the screen: not `median` there, which holds a beam that stayed put, so subtracting it
    took the beam away; nor its median over the whole frame, which the dark outside the screen pulls down), None) of
    the frames in the screens `masks` (None: the whole frame); (None, why) if no pixel has enough frames, or
    the result is over `AWAY_HOLD` of the beams' median peak above its level where a beam was (it holds the beam).
    """
    import scipy.ndimage

    masks = masks or [None] * len(frames)
    feet = [
        None if p is None else _footprint(f, m, p)
        for f, p, m in zip(frames, positions, masks)
    ]
    a = numpy.array(
        [
            f if x is None else numpy.where(x[0], numpy.nan, f)
            for f, x in zip(frames, feet)
        ]
    )
    ok = numpy.isfinite(a).sum(axis=0) >= AWAY_MIN_FRAMES
    if not ok.any():
        return None, "the beam did not move away enough for `away`"
    with warnings.catch_warnings():
        # the pixels of too few frames are all-NaN slices
        warnings.simplefilter("ignore", RuntimeWarning)
        m = masks[0]
        res = numpy.where(
            ok,
            numpy.nanmedian(a, axis=0),
            float(numpy.median(median if m is None else median[m])),
        )
    feet = [x for x in feet if x is not None]
    if not feet:
        return res, None
    was = numpy.any([x[0] for x in feet], axis=0)
    h = numpy.where(
        was,
        scipy.ndimage.uniform_filter(res, AWAY_SMOOTH_PX)
        - numpy.median(res if m is None else res[m]),
        -numpy.inf,
    )
    pk = float(numpy.median([x[1] for x in feet]))
    if h.max() > AWAY_HOLD * pk:
        i = numpy.unravel_index(h.argmax(), h.shape)
        return None, (
            f"the beam-away frame holds the beam ({h.max():.0f} counts over its level at row {i[0]}, column {i[1]},"
            + f" {h.max() / pk:.0%} of the beams' peak)"
        )
    return res, None


def _background_usable(raw: numpy.ndarray, background: numpy.ndarray, mask) -> tuple:
    """(whether the file's `background` is fit to subtract from `raw`, a note on it). It is not if it
    holds the beam: both are cleaned (`clean_frame()`), and the difference's peak is under `BACKGROUND_KEEPS` of
    the frame's (the background is the beam), it has a hole deeper than `BACKGROUND_HOLE` of the beam it leaves
    (`_hole()`: the background's beam where the frame's has moved from), or what is left, smoothed with a `BACKGROUND_SMOOTH_PX`
    box, is not a disk (`_disk()`: under
    `BACKGROUND_SOLIDITY`, or hollow: the ring or crescent a beam in the background leaves). The frame's peak may be
    the dark current's, in the background too (2026-12-03: a saturated hot spot), so it is not where the beam is
    looked for."""
    cr, cb = clean_frame(raw, mask), clean_frame(background, mask)
    if mask is not None:
        cr, cb = numpy.where(mask, cr, 0.0), numpy.where(mask, cb, 0.0)
    d = cr - cb
    keeps, hole = d.max() / cr.max(), _hole(raw, background, mask)
    if keeps < BACKGROUND_KEEPS or hole > BACKGROUND_HOLE:
        return (
            False,
            f"the file's background holds the beam (keeps {keeps:.0%} of the peak, hole {hole:.0%})",
        )
    s, c = _disk(_box(d, BACKGROUND_SMOOTH_PX))
    if s < BACKGROUND_SOLIDITY or not c:
        return (
            False,
            f"the file's background holds the beam (what is left is not a disk: solidity {s:.2f}"
            + ("" if c else ", hollow")
            + ")",
        )
    return True, "the file's background"


def _bad_pixels(frames: list) -> numpy.ndarray | None:
    """The hot and dead pixels of `frames` (their mean frames): those that stand out of all their 8
    neighbors, above the brightest or below the dimmest by `PIXEL_SIGMAS` noise sigmas, in at least
    `PIXEL_FRACTION` of the frames. The noise is the median absolute deviation of the differences from the
    neighbors' median. A pixel inside a smooth beam, which a beam that stays in one place would give in
    every frame, is between its neighbors and is not one. None with fewer than `PIXEL_FRAMES` frames.
    """
    if len(frames) < PIXEL_FRAMES:
        return None
    hits = numpy.zeros(frames[0].shape)
    for f in frames:
        n = _neighbors(f)
        s = 1.4826 * numpy.median(numpy.abs(f - n - numpy.median(f - n)))
        hi, lo = _neighbor_extremes(f)
        t, level = PIXEL_SIGMAS * max(s, 1e-9), numpy.median(f)
        # out of the neighbors' range by more than the noise and by a good part of its height over the
        # frame's level: the top pixel of a bright, smooth beam is above its neighbors by a few percent of
        # that height
        hits += ((f - hi > t) & (f - hi > PIXEL_ISOLATION * (f - level))) | (
            (lo - f > t) & (lo - f > PIXEL_ISOLATION * (level - f))
        )
    return hits >= PIXEL_FRACTION * len(frames)


def _box(image: numpy.ndarray, n: int) -> numpy.ndarray:
    """`image` smoothed with an `n` by `n` box (an integral image), the same shape."""
    p = numpy.pad(image, n // 2, mode="edge")
    c = numpy.pad(p.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    h, w = image.shape
    return (
        c[n : n + h, n : n + w] - c[:h, n : n + w] - c[n : n + h, :w] + c[:h, :w]
    ) / (n * n)


def _centroid(s: numpy.ndarray, i: int, j: int, t: float) -> tuple:
    """(row, column, rms size per axis) of the weight of `s` above `t` about (`i`, `j`): the centroid in a window that
    starts `CORE_PX` about it and is then set to `WINDOW_SIGMAS` of the weight's own rms size about the centroid,
    `ITERATIONS` times, within `MIN_WINDOW_PX` and `MAX_WINDOW_PX`."""
    ci, cj, h, sd = float(i), float(j), CORE_PX, 0.0
    for _ in range(ITERATIONS):
        ys = slice(int(max(ci - h, 0)), int(ci + h + 1))
        xs = slice(int(max(cj - h, 0)), int(cj + h + 1))
        w = numpy.clip(s[ys, xs] - t, 0.0, None)
        if w.sum() <= 0:
            break
        rows, cols = numpy.mgrid[ys, xs][:, : w.shape[0], : w.shape[1]]
        ci, cj = (w * rows).sum() / w.sum(), (w * cols).sum() / w.sum()
        sd = math.sqrt((w * ((rows - ci) ** 2 + (cols - cj) ** 2)).sum() / w.sum() / 2)
        h = min(max(WINDOW_SIGMAS * sd, MIN_WINDOW_PX), MAX_WINDOW_PX)
    return ci, cj, sd


def _disk(image: numpy.ndarray) -> tuple:
    """(solidity, whether it covers its centroid) of `image`'s part above half its peak that holds the peak: its
    pixels over its convex hull's area, 1 for one too small to have a hull."""
    m, _ = scipy.ndimage.label(image > 0.5 * image.max())
    m = m == m[numpy.unravel_index(image.argmax(), image.shape)]
    p = numpy.argwhere(m)
    try:
        s = min(1.0, len(p) / scipy.spatial.ConvexHull(p).volume)
    except (scipy.spatial.QhullError, ValueError):
        s = 1.0
    return s, bool(m[tuple(numpy.round(p.mean(axis=0)).astype(int))])


def _fix_pixels(frame: numpy.ndarray, bad: numpy.ndarray | None) -> numpy.ndarray:
    """`frame` with the pixels in `bad` replaced by the median of their 3x3 neighbors."""
    if bad is None or not bad.any():
        return frame
    return numpy.where(bad, _neighbors(frame), frame)


def _footprint(frame: numpy.ndarray, mask, p: dict) -> tuple:
    """(the pixels of `frame` its beam `p` (`_position()`'s) covers, its peak over the frame's level): the light about
    the peak above `AWAY_GLOW_FACTOR` of the frame's glow, within `AWAY_FOOTPRINT` of the peak (smoothed by
    `AWAY_SMOOTH_PX`, inside `mask`), widened by `AWAY_MARGIN_PX`, and the disk of `AWAY_WIDTHS` of its widths.
    """
    import scipy.ndimage

    w = scipy.ndimage.uniform_filter(frame, AWAY_SMOOTH_PX) - numpy.median(
        frame if mask is None else frame[mask]
    )
    if mask is not None:
        w = numpy.where(mask, w, 0.0)
    r = min(max(int(round(p["row"])), 0), frame.shape[0] - 1)
    c = min(max(int(round(p["column"])), 0), frame.shape[1] - 1)
    near = (slice(max(r - 10, 0), r + 11), slice(max(c - 10, 0), c + 11))
    pk = float(w[near].max())
    y, x = numpy.mgrid[: frame.shape[0], : frame.shape[1]]
    out = numpy.hypot(y - p["row"], x - p["column"]) <= AWAY_WIDTHS * p["width_px"]
    if pk <= 0:
        return out, pk
    g = numpy.percentile(w if mask is None else w[mask], 90) / pk
    lab, _ = scipy.ndimage.label(
        w > min(max(AWAY_GLOW_FACTOR * g, AWAY_FOOTPRINT[0]), AWAY_FOOTPRINT[1]) * pk
    )
    k = lab[near].max()
    if k:
        out |= scipy.ndimage.distance_transform_edt(lab != k) <= AWAY_MARGIN_PX
    return out, pk


def _gauss_fit(
    image: numpy.ndarray,
    valid: numpy.ndarray,
    row: float,
    col: float,
    sigma: float,
    halo: bool = False,
    limit: float | None = None,
    center: tuple | None = None,
    max_negative: float | None = None,
) -> dict | None:
    """A rotated 2-D Gaussian on a flat pedestal fitted to the pixels of `valid` of `image`, a
    background-removed frame with the beam in it, about (`row`, `col`), starting from `sigma` [px].

    The window is `GAUSS_WINDOW_SIGMAS` sigmas of the beam. With `halo` a second, round Gaussian on the
    same center, several times as wide, is then fitted too, in a window of `GAUSS_HALO_SIGMAS` of its
    own, and the first is the beam's core: a saturated core on a wide halo is not one Gaussian, and the
    width of a single one depends on how much of the halo the window holds.

    With `limit` [px], a fit whose sigma is larger than that (the screen's radius) is no fit. With `center` (row,
    column) the Gaussian is fitted about that point and not moved from it. With `max_negative` a fit whose pedestal is
    below zero by more than that fraction of its peak is no fit: the background is already off the frame, so a beam
    on a pedestal far below it sits in a hole the background removal made (a pedestal above, a halo or streaks, is
    common and is not tested).

    Returns {row, column, sigma_x, sigma_y (the standard deviations along AWA's x and y, the rows and the columns,
    less what the clean frame's smoothing box adds), sigma_major, sigma_minor, angle [rad: that of the
    major axis from the columns toward the rows], peak,
    pedestal, pixels (used), and with a halo: halo_peak, halo_sigma, halo_fraction (its share of the
    intensity)}, or None if the fit does not converge to a beam inside the window."""
    fit = _gauss_fit_window(
        image, valid, row, col, sigma, None, limit, center, max_negative
    )
    if fit is None:
        # a flat-topped beam (a simulated space-charge beam's) has a logarithm of almost no curvature: the start
        # from it is hundreds of pixels wide and the fit from there runs away; from a round start it does not
        fit = _gauss_fit_window(
            image, valid, row, col, sigma, None, limit, center, max_negative, True
        )
    if fit is None or not halo:
        return fit
    both = _gauss_fit_window(
        image,
        valid,
        fit["row"],
        fit["column"],
        fit["sigma_major"],
        fit,
        limit,
        center,
        max_negative,
    )
    return both or fit


def _gauss_fit_window(
    image, valid, row, col, sigma, core, limit, center, max_negative, flat_start=False
) -> dict | None:
    """`_gauss_fit()` for one window: that of `GAUSS_WINDOW_SIGMAS` about `sigma` with no `core`, else the
    one of `GAUSS_HALO_SIGMAS` of the halo, fitted with the `core` fit (`_gauss_fit()`'s result) as the
    start. With no `core` the start is `_gauss_start()`'s, or with `flat_start` (or none from it) a round
    Gaussian of `sigma` at (`row`, `col`)."""
    if core is None:
        h = int(max(GAUSS_WINDOW_SIGMAS * sigma, GAUSS_MIN_WINDOW))
    else:
        h = int(GAUSS_HALO_SIGMAS * GAUSS_HALO_START * core["sigma_major"])
    ys = slice(max(int(row) - h, 0), int(row) + h + 1)
    xs = slice(max(int(col) - h, 0), int(col) + h + 1)
    # every `s`th pixel of a big window, which is enough to see a beam of at least ten pixels
    s = max(1, h // GAUSS_WINDOW_PIXELS)
    d, ok = image[ys, xs][::s, ::s], valid[ys, xs][::s, ::s]
    if ok.sum() < 30 or not (d[ok] > 0).any():
        return None
    yy, xx = numpy.mgrid[ys, xs][:, : image[ys, xs].shape[0], : image[ys, xs].shape[1]]
    yy, xx = yy[::s, ::s], xx[::s, ::s]

    if core is None:
        p = None if flat_start else _gauss_start(d, ok, yy, xx)
        if p is None:
            p = numpy.array([d[ok].max(), row, col, sigma, sigma, 0.0, 0.0])
        p = numpy.append(p, [0.0, 1.0])
        if center is not None:
            p[1], p[2] = center
        free = [0, 3, 4, 5, 6] if center is not None else [0, 1, 2, 3, 4, 5, 6]
    else:
        p = numpy.array(
            [
                core["peak"],
                core["row"],
                core["column"],
                core["sigma_major"],
                core["sigma_minor"],
                core["angle"],
                core["pedestal"],
                0.05 * max(core["peak"], 1.0),
                GAUSS_HALO_START * core["sigma_major"],
            ]
        )
        free = [0, 3, 4, 5, 6, 7, 8] if center is not None else list(range(9))
    p = _levenberg(lambda q: (_gauss_model(q, yy, xx) - d)[ok], p, free)
    a, y0, x0, s1, s2, t, off, a2, s3 = p
    if (
        a <= 0
        or not (GAUSS_MIN_SIGMA < s1 < 3 * h)
        or not (GAUSS_MIN_SIGMA < s2 < 3 * h)
    ):
        return None
    if not (ys.start <= y0 <= ys.stop and xs.start <= x0 <= xs.stop):
        return None
    # a "beam" wider than the screen is a streak or a wash across it, not a blob a Gaussian describes
    if limit is not None and max(s1, s2) > limit:
        return None
    if max_negative is not None and off < -max_negative * a:
        return None
    c, s = numpy.cos(t), numpy.sin(t)
    # the variances along the columns and along the rows: AWA's y and x (the module's docstring)
    vc = s1**2 * c**2 + s2**2 * s**2 - BOX_VARIANCE
    vr = s1**2 * s**2 + s2**2 * c**2 - BOX_VARIANCE
    res = {
        "row": float(y0),
        "column": float(x0),
        "sigma_x": float(math.sqrt(max(vr, 0.25))),
        "sigma_y": float(math.sqrt(max(vc, 0.25))),
        "sigma_major": float(math.sqrt(max(max(s1, s2) ** 2 - BOX_VARIANCE, 0.25))),
        "sigma_minor": float(math.sqrt(max(min(s1, s2) ** 2 - BOX_VARIANCE, 0.25))),
        # the direction of the major axis, in (-pi/2, pi/2]: the fit's own angle is that of its first axis, which
        # is the minor one half the time
        "angle": float(
            (t + (math.pi / 2 if s2 > s1 else 0.0) + math.pi / 2) % math.pi
            - math.pi / 2
        ),
        "peak": float(a),
        "pedestal": float(off),
        "pixels": int(ok.sum()) * s * s,
        # the parameters of `_gauss_model()`, to draw the fit with
        "model": [float(x) for x in p],
    }
    if core is not None:
        # the halo must be real, and wider than the core, or the fit is the core's
        if a2 <= 0 or s3 < 1.5 * max(s1, s2) or s3 > 3 * h:
            return None
        core_i, halo_i = a * s1 * s2, a2 * s3**2
        res.update(
            halo_peak=float(a2),
            halo_sigma=float(s3),
            halo_fraction=float(halo_i / (core_i + halo_i)),
        )
    return res


def _gauss_model(p, yy: numpy.ndarray, xx: numpy.ndarray) -> numpy.ndarray:
    """The fitted beam at rows `yy` and columns `xx`: a rotated Gaussian (peak `a` at (`y0`, `x0`), sigmas `s1`, `s2`,
    angle `t`) on a pedestal `off`, plus a round halo (peak `a2`, sigma `s3`), `p` = (a, y0, x0, s1, s2, t, off, a2, s3).
    """
    a, y0, x0, s1, s2, t, off, a2, s3 = p
    u = (xx - x0) * numpy.cos(t) + (yy - y0) * numpy.sin(t)
    w = -(xx - x0) * numpy.sin(t) + (yy - y0) * numpy.cos(t)
    m = off + a * numpy.exp(-0.5 * ((u / s1) ** 2 + (w / s2) ** 2))
    return m + a2 * numpy.exp(-0.5 * ((xx - x0) ** 2 + (yy - y0) ** 2) / s3**2)


def _gauss_start(
    d: numpy.ndarray, ok: numpy.ndarray, yy: numpy.ndarray, xx: numpy.ndarray
) -> numpy.ndarray | None:
    """A start for `_gauss_fit()`'s parameters (amplitude, row, column, sigma 1, sigma 2, angle, 0):
    the logarithm of the pixels of `d` in `ok` above `GAUSS_START_FRACTION` of their maximum is fitted
    with a quadratic in the position, weighted by their value (a Gaussian's logarithm is one). It
    reaches the beam's amplitude and width from its wings when its core is not in `ok`, which a fit
    from a flat guess does not. None if the quadratic is not a peak."""
    use = ok & (d > GAUSS_START_FRACTION * d[ok].max())
    if use.sum() < 30:
        return None
    x, y, w = xx[use] - xx[use].mean(), yy[use] - yy[use].mean(), d[use]
    a = numpy.column_stack([numpy.ones(w.size), x, y, x * x, y * y, x * y]) * w[:, None]
    c = numpy.linalg.lstsq(a, numpy.log(w) * w, rcond=None)[0]
    h = -numpy.array([[2 * c[3], c[5]], [c[5], 2 * c[4]]])
    if numpy.linalg.eigvalsh(h).min() <= 0:
        return None
    x0, y0 = numpy.linalg.solve(h, [c[1], c[2]])
    amp = math.exp(
        c[0] + c[1] * x0 + c[2] * y0 + c[3] * x0**2 + c[4] * y0**2 + c[5] * x0 * y0
    )
    vals, vecs = numpy.linalg.eigh(numpy.linalg.inv(h))
    return numpy.array(
        [
            amp,
            y0 + yy[use].mean(),
            x0 + xx[use].mean(),
            math.sqrt(vals[1]),
            math.sqrt(vals[0]),
            math.atan2(vecs[1, 1], vecs[0, 1]),
            0.0,
        ]
    )


def _hole(raw: numpy.ndarray, background: numpy.ndarray, mask) -> float:
    """The depth of the deepest hole the file's `background` leaves in `raw`, over the height of the beam it leaves:
    both de-interlaced on `raw`'s field (`deinterlace()`), their difference smoothed with a `BACKGROUND_SMOOTH_PX` box
    and its median level over the screen (`mask`) taken off. On the plain difference, not the frames cleaned of their
    blocks' medians: a broad beam raises its blocks' medians and the clean frame dips beside it, a hole that is not
    there (2026-12-03's YAG1 trim scans at MSol 444 A: 17-25% of the peak, against 8-14% here).
    """
    s = _box(
        deinterlace(raw, mask) - deinterlace(background, mask, raw),
        BACKGROUND_SMOOTH_PX,
    )
    s = s - numpy.median(s if mask is None else s[mask])
    if mask is not None:
        s = numpy.where(mask, s, 0.0)
    return float(-s.min() / s.max()) if s.max() > 0 else math.inf


def _levenberg(resid, p: numpy.ndarray, free: list) -> numpy.ndarray:
    """The parameters `p` (only those indexed by `free` change) that minimize the sum of squares of
    `resid(p)`, by Levenberg-Marquardt with a numerical Jacobian, `GAUSS_ITERATIONS` rounds at most.
    """
    r = resid(p)
    cost, lam = r @ r, 1e-2
    for _ in range(GAUSS_ITERATIONS):
        j = numpy.empty((r.size, len(free)))
        for n, k in enumerate(free):
            q = p.copy()
            e = 1e-4 * max(abs(p[k]), 1.0)
            q[k] += e
            j[:, n] = (resid(q) - r) / e
        jt = j.T @ j
        try:
            dp = numpy.linalg.solve(jt + lam * numpy.diag(numpy.diag(jt)), -j.T @ r)
        except numpy.linalg.LinAlgError:
            break
        q = p.copy()
        q[free] += dp
        q[3], q[4] = abs(q[3]), abs(q[4])
        rq = resid(q)
        c = rq @ rq
        if c < cost:
            done = cost - c < 1e-9 * cost
            p, r, cost, lam = q, rq, c, lam / 3
            if done:
                break
        else:
            lam *= 4
            if lam > 1e8:
                break
    return p


def _near_edge(
    row: float, column: float, d: float, shape: tuple, metadata: dict
) -> bool:
    """Whether (`row`, `column`) is within `d` [px] of the edge of the masked screen (`MASK_FRACTION` of its radius) or
    of the frame (of `shape`): the screen's circle can reach past the frame (EYG1's), whose sides then clip the beam.
    """
    if min(row, column, shape[0] - 1 - row, shape[1] - 1 - column) < d:
        return True
    k, r = metadata.get("center"), metadata.get("radius")
    return bool(
        k and r and math.hypot(row - k[0], column - k[1]) + d > MASK_FRACTION * r
    )


def _neighbor_extremes(image: numpy.ndarray) -> tuple:
    """(the brightest, the dimmest) of the 8 neighbors of each pixel of `image`."""
    p = numpy.pad(image, 1, mode="edge")
    h, w = image.shape
    n = numpy.stack(
        [
            p[i : i + h, j : j + w]
            for i in range(3)
            for j in range(3)
            if (i, j) != (1, 1)
        ]
    )
    return n.max(axis=0), n.min(axis=0)


def _neighbors(image: numpy.ndarray) -> numpy.ndarray:
    """The median of the 3x3 neighbors (not the pixel itself) of each pixel of `image`."""
    p = numpy.pad(image, 1, mode="edge")
    h, w = image.shape
    n = [
        p[i : i + h, j : j + w] for i in range(3) for j in range(3) if (i, j) != (1, 1)
    ]
    return numpy.median(numpy.stack(n), axis=0)


def _outliers(positions: list) -> list:
    """For each of `positions` (`_position()`'s results), whether that shot is an outlier: it has
    no beam, or, with `OUTLIER_MIN_SHOTS` or more shots, its centroid is more than `OUTLIER_WIDTHS`
    of the shots' median width from the median centroid."""
    found = [p for p in positions if p]
    if len(found) < OUTLIER_MIN_SHOTS:
        return [p is None for p in positions]
    r = numpy.median([p["row"] for p in found])
    c = numpy.median([p["column"] for p in found])
    w = numpy.median([p["width_px"] for p in found])
    return [
        p is None
        or bool(math.hypot(p["row"] - r, p["column"] - c) > OUTLIER_WIDTHS * w)
        for p in positions
    ]


def _plane(
    image: numpy.ndarray,
    mask: numpy.ndarray | None,
    row: float,
    col: float,
    radius: float,
) -> numpy.ndarray:
    """The plane (`a + b*row + c*column`) fitted to `image` over the screen (`mask`) outside `radius` of
    (`row`, `column`), every `PLANE_STEP`th pixel; a plane of the median if too little is outside.
    """
    y, x = numpy.mgrid[: image.shape[0], : image.shape[1]]
    use = (y - row) ** 2 + (x - col) ** 2 > radius**2
    if mask is not None:
        use &= mask
    use[::PLANE_STEP, :] &= True
    sub = numpy.zeros(use.shape, dtype=bool)
    sub[::PLANE_STEP, ::PLANE_STEP] = True
    use &= sub
    if use.sum() < 100:
        return numpy.full(image.shape, numpy.median(image))
    a = numpy.column_stack([numpy.ones(use.sum()), y[use], x[use]])
    c = numpy.linalg.lstsq(a, image[use], rcond=None)[0]
    return c[0] + c[1] * y + c[2] * x


def _position(
    frame: numpy.ndarray, mask: numpy.ndarray | None, metadata: dict, clean=None
) -> dict | None:
    """The beam's position and size in `frame` (a camera frame; `metadata` has its screen), or None if
    the clean frame has no peak above its noise.

    The clean frame (inside the screen's circle) is smoothed by `POSITION_BOX_PX`; its noise is the
    median absolute deviation, and the peak must be `PEAK_SIGMAS` above it and `MIN_PEAK_COUNTS` high.
    The beam is the weight
    above `CORE_FRACTION` of the peak, taken in a window that starts `CORE_PX` about the peak and
    is then set to `WINDOW_SIGMAS` of the weight's own rms size about its centroid, repeated
    `ITERATIONS` times. A compact beam is its core; a diffuse one (a halo, a scraped or streaked
    beam) widens the window until it holds the whole of it, so its position is the center of the
    distribution, not of its brightest streak.

    Returns {row, column [px], width_px (rms per axis), width_mm with the pixel size, x, y [mm] from the screen's
    center in AWA's frame (the module's docstring), peak [counts] and `peak_sigmas` (the peak over the noise) and `flags`: `edge` (within
    `EDGE_WIDTHS` widths of the masked screen's edge or of the frame's) and `saturated` (`SATURATED_PIXELS` pixels at
    `SATURATED_COUNTS` or more)}."""
    c = clean(frame) if clean else clean_frame(frame, mask)
    s = _box(c if mask is None else numpy.where(mask, c, 0.0), POSITION_BOX_PX)
    v = s if mask is None else s[mask]
    sigma = 1.4826 * numpy.median(numpy.abs(v - numpy.median(v)))
    # the start is the peak of a much more heavily smoothed frame, so a small bright lobe does not win over the body
    # of the beam; the beam's peak is then the brightest point of the finer smoothing near it
    i, j = numpy.unravel_index(
        _box(c if mask is None else numpy.where(mask, c, 0.0), COARSE_BOX_PX).argmax(),
        s.shape,
    )
    near = s[
        max(i - CORE_PX, 0) : i + CORE_PX + 1, max(j - CORE_PX, 0) : j + CORE_PX + 1
    ]
    peak = near.max()
    if peak < PEAK_SIGMAS * sigma or peak < MIN_PEAK_COUNTS:
        return None
    # the width is that of the core (the part above `CORE_FRACTION` of the peak); the position is the center of mass of
    # the whole beam (above `POSITION_FRACTION`), which a lobe of a lumpy beam does not pull off as it does the core's
    _, _, sd = _centroid(s, i, j, max(CORE_FRACTION * peak, 2 * sigma))
    ci, cj, _ = _centroid(s, i, j, max(POSITION_FRACTION * peak, 2 * sigma))
    res = {
        "row": float(ci),
        "column": float(cj),
        "width_px": float(sd),
        "peak": float(peak),
        "peak_sigmas": float(peak / sigma) if sigma > 0 else None,
        "flags": [],
    }
    p, k = metadata.get("resolution"), metadata.get("center")
    if p:
        res["width_mm"] = sd * p
    if p and k:
        res["x"] = (ci - k[0]) * p
        res["y"] = (cj - k[1]) * p
    if _near_edge(ci, cj, max(EDGE_WIDTHS * sd, EDGE_MIN_PX), frame.shape, metadata):
        res["flags"].append("edge")
    c = frame[mask] if mask is not None else frame.ravel()
    if (c >= SATURATED_COUNTS).sum() >= SATURATED_PIXELS:
        res["flags"].append("saturated")
    return res


def _shift(image: numpy.ndarray, dy: int, dx: int) -> numpy.ndarray:
    """`image` moved by `dy` rows and `dx` columns (down and right for positive), the vacated pixels 0."""
    out = numpy.zeros(image.shape, dtype=float)
    h, w = image.shape
    if abs(dy) >= h or abs(dx) >= w:
        return out
    out[max(dy, 0) : h + min(dy, 0), max(dx, 0) : w + min(dx, 0)] = image[
        max(-dy, 0) : h + min(-dy, 0), max(-dx, 0) : w + min(-dx, 0)
    ]
    return out


def _untrust_camera(flags: list, found: list) -> None:
    """`untrust()`'s tests of one camera's steps."""
    pk = [f[4] for f in found if f]
    if len(pk) >= FAINT_MIN_STEPS:
        t = FAINT_FRACTION * numpy.percentile(pk, FAINT_PERCENTILE)
        u = FAINT_LIGHT_FRACTION * numpy.percentile(
            [f[4] * f[2] ** 2 for f in found if f], FAINT_PERCENTILE
        )
        for i, f in enumerate(found):
            if f and f[4] < t and f[4] * f[2] ** 2 < u:
                flags[i][:] = ["no beam"]
                found[i] = None
    wid = [f[2] for f in found if f]
    if len(wid) >= FAINT_MIN_STEPS:
        t = DIFFUSE_RATIO * numpy.median(wid)
        for i, f in enumerate(found):
            if f and f[2] > t:
                flags[i].append("diffuse")
    scale = JUMP_WIDTHS * (numpy.median(wid) if wid else 0.0)
    for i, f in enumerate(found):
        if f is None:
            continue
        if not f[3]:
            flags[i].append("no fit")
        near = [
            found[j]
            for j in range(
                max(i - JUMP_NEIGHBORS, 0), min(i + JUMP_NEIGHBORS + 1, len(found))
            )
            if j != i and found[j]
        ]
        if len(near) < 2:
            continue
        d = math.hypot(
            f[0] - numpy.median([q[0] for q in near]),
            f[1] - numpy.median([q[1] for q in near]),
        )
        w = f[2] / numpy.median([q[2] for q in near])
        if d > scale and not JUMP_WIDTH_RATIO[0] <= w <= JUMP_WIDTH_RATIO[1]:
            flags[i].append("jump")
