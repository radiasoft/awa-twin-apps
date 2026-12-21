"""Fits the twin's cathode bunch (its laser spot's size in x and y, its radial profile, and its charge), the gun (its
solenoids' strength, its field, its phase) and the linacs' focusing (their solenoids' strength, their energy gain) to the
beam's sizes on the screens at the trusted steps of a data directory, loosely: the screens' sizes are less trustworthy
than their positions.

The data: each screen's (`SCREENS`) trusted steps of the runs that logged the gun's solenoids and the charge (SolBF
over `SOLENOID_ON_A`, the charge over `CHARGE_MIN_PC`: the early runs of 2026-11-19 recorded the solenoid near 0 A and
the charge at 100 pC, values not logged),
grouped by run (`observations()`): the median of their sigmas in the beam's frame by `measure` (`MEASURES`: the
Gaussian's, or the core's, the saturated flat top without the screen's halo; `preprocess`' `sizes`, the improved stack
with the dataset's beam-away background) and of their correlation (the tilt, fitted with `tilt`), their spread, the
median charge, the run's knobs. YAG2 and
YAG4 are left out by default, as on 2026-11-19 their sizes were not to be trusted: YAG2's screen glowed around the core,
YAG4's beam was faint (its wings lost in the camera's noise). On 2026-12-03 both are sound (YAG4 2.4 times as bright,
YAG2 saturating on a third as many pixels): the hybrid fits YAG1-YAG4 together at the charge `hints.yaml` gives (0.99 of
it, 2026-12-20), with `SIGMA_FRACTION` 0.15 for each. YAG5's beam is flat in y there (y over x 0.67, against 1.05 on
YAG4, with the quads between at 0; its screen's disc is round): with YAG5, such a fit lowers the charge to 0.9 and
shrinks YAG2-YAG4 to fit YAG5's y. Each sigma's error is `SIGMA_FRACTION` of it, a screen's (YAG1's and YAG3's cores saturate), or its
steps' spread where larger.

The model (`size()`): the twin (RF-Track, full space charge) at the run's knobs, on the beam's orbit of the data's
calibration (`--fit`, `fit.load()`; `_steered()`): each trim at its setting times the calibration's kick per ampere
plus its steady steering, the run's source (the laser's offset on the cathode), the quads' fitted offsets (the twin's
and the hybrid's elements moved); with no calibration (`--fit none`) the trims off and the beam centered. Its
cathode bunch the twin's generator's (a uniform disk, 3.75 mm in radius: round, the generator's radial disk) with each
particle's radius r taken to R (r / R)^`profile` (1 the disk; over 1 peaked at the center: space charge flattens either into a disk by
YAG1, so it changes the sizes by 4% at most) and x and y scaled (`spot_x`, `spot_y`; the twin's own shaping of the spot,
`hints.yaml` `laser_spot`, left off: these are the spot), its emission times stretched about their mean by `pulse` (the
laser's pulse length over the twin's, 6 ps: the charge per ps, so the space charge, in the gun),
at the run's charge times `charge`, the gun's solenoids' (SolBF, SolM: their ratio, the bucking, kept) currents times
`gun_sol`, the gun's field times `gun_gain` (its power times its square), its phase `gun_phase` (`_knobs()`), the
linac solenoids' (SolL1, SolL2, SolL4) currents times `linac_sol`, the linacs' fields times `linac_gain` (their power times its square; the hybrid's field
map's peak), the gun tilted about the cathode by `gun_pitch` and `gun_yaw` [mrad] (`TILTS`: the twin's
`GUN_TILT_KNOBS`; a tilt makes the round beam a tilted oval, the tilt's axis its orientation), its beam at the screen put through the camera (`synthetic_camera.frames()`, at the data's counts, at least `COUNTS_MIN`) and
measured as the data is (`synthetic_camera.measure()`, `sizes()`): the same measure of the same kind of image.
With `code` "hybrid" the twin tracks only to `HANDOVER_M` (`Twin.handover()`) and Cheetah carries its beam on
(`codes.hybrid.carry()`, at the run's solenoids, linacs, quads and trims, `_state()`, its steps `HYBRID_STEPS`): the gun,
where the parameters act, in RF-Track (5 s), the rest in Cheetah (5 s; RF-Track alone takes 20-70 s to a screen).

Fitted by Nelder-Mead (`fit()`): the misses over their errors, and each parameter held toward its nominal by a prior
(`PRIORS`: a fraction of 1, or for `TILTS` mrad about 0), the screens' observations run at once in processes of their
own; the parameters not `free` stay at their nominal (`nominal()`: 1, the tilts 0) or at a previous fit's, `start`.

Installed (2026-12-01): the data's beam has a waist at YAG3 (Gaussian sigma 3.05 mm at YAG1, 1.4-2.0 at YAG3,
2.8-3.4 at YAG5; the cores alike, nearly upright), which no fit near the gun's crest made (1.6 sigma rms). With the
gun's phase free it comes 20.5-21.2 deg before the crest, the waist made, 0.61-0.72 sigma (the cores); held there with
the gun's field and the linac solenoids nominal, the spot 1.112 by 1.123 (of 1.67 mm) and the gun's solenoids 1.018
fit 0.67: the twin's (`hints.yaml` `gun_phase`, `gun_solenoids`; the source's spot, lattices/README.md, round at
1.875, x 1% over the fit's), so the parameters are 1 at them. The Gaussian measure fits worse at the same phase (1.09 sigma: YAG1's halo).
The gun's tilt (2026-12-02, `fits/size_fit_gun_tilt.json`, the hybrid, the cores and their tilts, the tilt alone free):
pitch and yaw -0.011 mrad, 0.60 sigma; 0.2 mrad either way leans the beams far more than the camera's. So it is held
at 0 unless freed (`DEFAULT_FREE`).

Usage: awa-calibrate-sizes DATA OUT.json [--code twin|hybrid] [--free NAME...] [--twin-dir DIR] [--particles N]
    [--jobs N] [--evals N] [--start FIT.json] [--tilt] [--measure fit|core] [--scans PREFIX...] [--fit FILE|none]

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
import multiprocessing
import os
import pathlib
import time

import numpy

from awa_twin_apps import (
    beam_image,
    fit as awa_fit,
    hints,
    preprocess,
    scans,
    synthetic_camera,
)
from awa_twin_apps import twin as awa_twin
from awa_twin_apps.codes import hybrid, state as code_state
from awa_twin_apps.fitting import steps as fit_steps

# a run whose charge logged less [pC] did not log it (2026-11-19 before 21:51: 100 pC)
CHARGE_MIN_PC = 200.0
# the models: the twin alone, or the twin to `HANDOVER_M` and Cheetah on
CODES = ("twin", "hybrid")
# the synthetic camera's counts at the least: a dim screen's (YAG4's 5e4) would hide a beam wider than the data's in the
# camera's noise, where a camera that does not saturate shows the same sigma at any counts (a guard: no screen fitted
# is as dim)
COUNTS_MIN = 5e5
# where the hybrid hands the twin's beam to Cheetah [m]: past the gun's solenoids (the state's `after_solenoids`)
HANDOVER_M = float(code_state.load()["handover_m"]["after_solenoids"])
# the hybrid's Cheetah steps, coarser than `codes.hybrid`'s (its space charge's grid and step, the linacs' and the
# solenoids' steps): 4.8 s where those take 46, the sizes at YAG1, YAG3 and YAG5 the same within 2-4% (1000
# macroparticles, 2026-11-30)
HYBRID_STEPS = {
    "SC_GRID": (16, 16, 16),
    "SC_DZ": 0.05,
    "LINAC_DZ": 0.005,
    "SOL_DZ": 0.02,
}
# the cathode's macroparticles: the twin viewer's full twin's
PARTICLES = 2000
# the size measures fitted (`synthetic_camera.sizes()`' keys): the Gaussian's, or the core's (its flat top: the halo
# about a saturated beam, the screen's light, left out)
MEASURES = ("fit", "core")
# the parameters and how far each is held toward 1 (a fraction: the miss it costs as much as one sigma's)
# `gun_phase` scales how far past its zero crossing the gun runs (`hints.gun_from_zero_crossing_deg()`, 50 deg, AWA's
# rule, 1.5 past the twin's crest: 0.546 is 27.3, 21.2 before it)
PARAMETERS = (
    "spot_x",
    "spot_y",
    "profile",
    "charge",
    "gun_sol",
    "gun_gain",
    "gun_phase",
    "linac_sol",
    "linac_gain",
    "pulse",
    "gun_pitch",
    "gun_yaw",
)
PRIORS = {
    "spot_x": 0.5,
    "spot_y": 0.5,
    "profile": 1.0,
    "charge": 0.2,
    "gun_sol": 0.3,
    "gun_gain": 0.2,
    "gun_phase": 0.4,
    "linac_sol": 0.5,
    "linac_gain": 0.2,
    "pulse": 0.5,
    "gun_pitch": 1.0,
    "gun_yaw": 1.0,
}
# the gun's solenoids `gun_sol` scales together
GUN_SOLENOIDS = ("SolBF", "SolM")
# the linacs whose power `linac_gain` scales (one off stays off), as the hybrid's field (`hybrid.LINAC_MV_M`), and the
# linac solenoids `linac_sol`
LINACS = ("L1", "L2", "L3", "L4", "L5", "L6")
LINAC_SOLENOIDS = ("SolL1", "SolL2", "SolL4")
# the screens fitted by default (not YAG2 or YAG4: see the module), and the error of each one's sigmas (a fraction):
# YAG1 and YAG3 saturate in the core
SCREENS = ("YAG1", "YAG3", "YAG5")
SIGMA_FRACTION = {"YAG1": 0.15, "YAG3": 0.15, "YAG5": 0.1}
# the error of a screen's correlation (`size()`'s rho, the size matrix's xy over sigma_x sigma_y) at the least: a
# tilt's 5-10 degrees on the 2026-11-19 beams, its steps' spread where larger
RHO_ERROR = 0.05
# steps of a run whose solenoids all agree within this [A] are one setting, one observation (a solenoid scan's steps
# are each their own; the readbacks' noise is under 1 A)
SETTING_A = 2.0
# a run whose bucking solenoid logged less [A] did not log the gun's state
SOLENOID_ON_A = 100.0
# RF-Track's threads in each process
THREADS = 3
# The parameters that are the gun's tilt [mrad] about 0 (the twin's `GUN_TILT_KNOBS`, in order), not a factor about 1,
# and their first simplex's step [mrad]
TILTS = ("gun_pitch", "gun_yaw")
TILT_STEP_MRAD = 0.2
# the parameters fitted unless told (`--free`): not the gun's tilt, held at 0 (no fit has found one: 0.011 mrad,
# `fits/size_fit_gun_tilt.json`)
DEFAULT_FREE = tuple(k for k in PARAMETERS if k not in TILTS)

# the process's twin and nominal cathode (`_start()`)
_WORKER = {}


def fit(
    obs: list,
    twin_dir,
    particles: int = PARTICLES,
    jobs: int | None = None,
    evals: int = 60,
    log=None,
    code: str = "twin",
    free: tuple = DEFAULT_FREE,
    start: dict | None = None,
    tilt: bool = False,
    misalignments: dict | None = None,
) -> dict:
    """The fit of `obs` (`observations()`) by Nelder-Mead of the parameters `free` from `start` ({name: value}, a
    previous fit's; each 1 if not there, the parameters not free held there too), the beams' tilts too if `tilt` (their
    correlations, `size()`'s rho), at most
    `evals` evaluations, with
    `particles` macroparticles, the observations run in `jobs` processes (one each by default) of `code` (`CODES`) with
    the twin at `twin_dir`, its elements moved by `misalignments` (a calibration's, {element: {dx_mm, dy_mm}}); each
    evaluation printed to `log` (a file) if given: {parameters {name: value}, start, misses (each
    observation's sigmas, the twin's and the data's [mm]), rms_sigmas (the misses over their errors), evaluations,
    seconds}."""
    import scipy.optimize

    ctx = multiprocessing.get_context("spawn")
    t0 = time.time()
    seen = []
    b = {**nominal(), **{k: float(v) for k, v in (start or {}).items()}}
    with concurrent.futures.ProcessPoolExecutor(
        jobs or len(obs),
        mp_context=ctx,
        initializer=_start,
        initargs=(str(twin_dir), particles, code, misalignments or {}),
    ) as x:

        def _cost(v):
            p = {**b, **dict(zip(free, (float(a) for a in v)))}
            if min(v for k, v in p.items() if k not in TILTS) <= 0.05:
                return 1e6
            m = list(x.map(_size, [(p, o) for o in obs]))
            r = _residuals(p, obs, m, tilt)
            c = float((r**2).sum())
            seen.append((c, p, m))
            if log:
                print(
                    json.dumps(
                        {
                            "eval": len(seen),
                            "cost": round(c, 4),
                            **{k: round(a, 4) for k, a in p.items()},
                            "model": m,
                        }
                    ),
                    file=log,
                    flush=True,
                )
            return c

        s = scipy.optimize.minimize(
            _cost,
            numpy.array([b[k] for k in free]),
            method="Nelder-Mead",
            options={
                "maxfev": evals,
                "initial_simplex": _simplex(
                    [b[k] for k in free], [k in (start or {}) for k in free], free
                ),
                "xatol": 0.01,
                "fatol": 0.01,
            },
        )
    c, p, m = min(seen, key=lambda a: a[0])
    _, p0, m0 = seen[0]
    return {
        "parameters": p,
        "free": list(free),
        "start": {"parameters": p0, "misses": _misses(obs, m0)},
        "misses": _misses(obs, m),
        "tilt": tilt,
        "rms_sigmas": float(numpy.sqrt(c / len(_residuals(p, obs, m, tilt)))),
        "evaluations": len(seen),
        "converged": bool(s.success),
        "seconds": round(time.time() - t0, 1),
    }


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument(
        "data", type=pathlib.Path, help="the directory of the (repaired) run files"
    )
    a.add_argument("out", type=pathlib.Path, help="the fit to write (JSON)")
    a.add_argument(
        "--twin-dir",
        type=pathlib.Path,
        default=code_state.TWIN_DIR,
        help="the twin (default %(default)s)",
    )
    a.add_argument(
        "--particles",
        type=int,
        default=PARTICLES,
        help="macroparticles (default %(default)s)",
    )
    a.add_argument("--jobs", type=int, help="processes, one an observation by default")
    a.add_argument(
        "--evals",
        type=int,
        default=60,
        help="the most evaluations (default %(default)s)",
    )
    a.add_argument(
        "--code", choices=CODES, default="twin", help="the model (default %(default)s)"
    )
    a.add_argument(
        "--fit",
        help="the calibration whose orbit the beam is on (fits/; default the newest of the data's delivery, "
        + "fit.for_data(); 'none' for the trims off and the beam centered)",
    )
    a.add_argument(
        "--free",
        nargs="+",
        choices=PARAMETERS,
        default=list(DEFAULT_FREE),
        help="the parameters fitted (default all but the gun's tilt: %(default)s)",
    )
    a.add_argument(
        "--start",
        type=pathlib.Path,
        help="a previous fit (JSON) whose parameters to start from",
    )
    a.add_argument(
        "--tilt", action="store_true", help="fit the beams' tilts (correlations) too"
    )
    a.add_argument(
        "--measure",
        choices=MEASURES,
        default="fit",
        help="the size measure (default %(default)s)",
    )
    a.add_argument(
        "--scans",
        nargs="+",
        default=[],
        metavar="PREFIX",
        help="only the datasets whose names start with one of these",
    )
    o = a.parse_args()
    if o.fit is None:
        o.fit = str(awa_fit.for_data(o.data))
    c = None if o.fit == "none" else awa_fit.load(o.fit)
    obs = observations(
        o.data, measure=o.measure, prefixes=tuple(o.scans), calibration=c
    )
    for k in preprocess.THREAD_LIMITS:
        os.environ[k] = "1"
    with open(o.out.with_suffix(".log"), "w") as log:
        r = fit(
            obs,
            o.twin_dir,
            o.particles,
            o.jobs,
            o.evals,
            log,
            o.code,
            tuple(o.free),
            _fitted(o.start) if o.start else None,
            o.tilt,
            (c or {}).get("misalignments"),
        )
    o.out.write_text(
        json.dumps(
            {
                "kind": "sizes",
                # its x and y the twin's, AWA's (`_fitted()` turns a file without it)
                "frame": awa_fit.FRAME,
                "made": datetime.datetime.now().isoformat(timespec="seconds"),
                # names, not this machine's paths: the delivery, the twin in the repository, the calibration
                "data": o.data.resolve().name,
                "twin": (
                    str(t.relative_to(code_state.LATTICES.parent))
                    if (t := o.twin_dir.resolve()).is_relative_to(
                        code_state.LATTICES.parent
                    )
                    else t.name
                ),
                "code": o.code,
                "particles": o.particles,
                "fit": pathlib.Path(o.fit).name,
                "observations": [
                    {k: v for k, v in x.items() if k not in ("knobs", "metadata")}
                    for x in obs
                ],
                **r,
            },
            indent=1,
        )
    )
    print(
        json.dumps(
            {
                k: r[k]
                for k in (
                    "parameters",
                    "misses",
                    "rms_sigmas",
                    "evaluations",
                    "seconds",
                )
            },
            indent=1,
        )
    )
    print(f"wrote {o.out}")


def nominal() -> dict:
    """Each parameter's nominal value, where its prior holds it: 1, a tilt (`TILTS`) 0."""
    return {k: 0.0 if k in TILTS else 1.0 for k in PARAMETERS}


def observations(
    data: pathlib.Path,
    screens=SCREENS,
    measure: str = "fit",
    prefixes: tuple = (),
    calibration: dict | None = None,
) -> list:
    """The data's beam sizes the fit is to (see the module), by `measure` (`MEASURES`), of the datasets whose names
    start with one of `prefixes` (all if none): each {screen, run, measure, steps, sigma_mm [x, y], spread_mm [x, y],
    error_mm [x, y], rho (the median correlation, `size()`'s) and its rho_error, charge_pc, counts (the Gaussian's
    counts, the median step's), shape (the frame's), knobs (the median step's twin knobs, on `calibration`'s orbit,
    `_steered()`; the trims off with none), metadata (the camera's: a step's)}, by screen, run and setting
    (`_settings()`: a solenoid scan's steps each their own). The steps whose gun solenoids or charge are the hints'
    (`hints.state_not_logged()`) are left out: the sizes are fitted where they were logged.
    """
    s = [
        x
        for x in fit_steps.load(data, screens)
        if (not prefixes or x["scan"].startswith(tuple(prefixes)))
        and x["knobs"].get("SolBF_current", 0.0) > SOLENOID_ON_A
        and x["knobs"].get("charge_pC", 0.0) > CHARGE_MIN_PC
        and not hints.state_not_logged(datetime.datetime.fromtimestamp(x["time"]))
    ]
    d = scans.datasets(data)
    store = preprocess.Store(data)
    groups = {}
    for x in s:
        m = store.dataset(x["scan"], d[x["scan"]])["steps"][x["index"]]
        if not (m.get("sizes") and m.get("fit")):
            continue
        groups.setdefault((x["screen"], x["run"]), []).append((x, m))
    res = []
    for (screen, run), g in [
        (k, a) for k, v in sorted(groups.items()) for a in _settings(v)
    ]:
        z = numpy.array(
            [
                [m["sizes"][measure]["sigma_x"], m["sizes"][measure]["sigma_y"]]
                for _, m in g
            ]
        )
        sig = numpy.median(z, axis=0)
        spread = z.std(axis=0)
        rho = numpy.array([_rho(m["sizes"][measure]) for _, m in g])
        f = SIGMA_FRACTION[screen]
        x, m = g[int(numpy.argsort(z[:, 0])[len(g) // 2])]
        r = beam_image.read_step(d[x["scan"]][x["index"]])
        res.append(
            {
                "screen": screen,
                "run": run,
                "measure": measure,
                "steps": len(g),
                "sigma_mm": [float(v) for v in sig],
                "spread_mm": [float(v) for v in spread],
                "error_mm": [float(max(f * a, b)) for a, b in zip(sig, spread)],
                "rho": float(numpy.median(rho)),
                "rho_error": float(max(RHO_ERROR, rho.std())),
                "charge_pc": float(
                    numpy.median([a["knobs"]["charge_pC"] for a, _ in g])
                ),
                "counts": float(
                    2
                    * numpy.pi
                    * m["fit"]["peak"]
                    * m["fit"]["sigma_major"]
                    * m["fit"]["sigma_minor"]
                ),
                "shape": list(r.images.shape[1:]),
                "knobs": _steered(x, calibration),
                "metadata": {
                    k: r.metadata[k]
                    for k in ("screen_name", "center", "radius", "resolution")
                },
            }
        )
    return res


def size(beam: awa_twin.Beam, obs: dict, seed: int = 0) -> list | None:
    """The sigmas [mm] (x, y, the beam's frame; `obs`' measure's, the Gaussian's by default) and their correlation rho (the size matrix's xy over the
    sigmas' product: its tilt, 0 upright or round, negative with the top leaning left) of the twin's `beam` as the camera
    of `obs` (`observations()`'s) would show it at the data's counts and measured as the data is, or None if it shows no
    beam."""
    if not beam.x_mm.size:
        return None
    c = synthetic_camera.camera(obs["metadata"])
    r = synthetic_camera.frames(
        c,
        beam.x_mm - beam.x_mm.mean(),
        beam.y_mm - beam.y_mm.mean(),
        max(obs["counts"], COUNTS_MIN),
        shape=tuple(obs["shape"]),
        seed=seed,
    )
    z = synthetic_camera.sizes(synthetic_camera.measure(r), c)
    if z is None:
        return None
    k = z[obs.get("measure", "fit")]
    return [float(k["sigma_x"]), float(k["sigma_y"]), _rho(k)]


def _fitted(path: pathlib.Path) -> dict:
    """The parameters a previous fit at `path` fitted, {name: value}, in AWA's frame (`awa_fit.FRAME`): a file in the
    frame before, turned 90 from it, turned (the spot's x and y scales swapped, the gun's tilt (pitch, yaw) -> (-yaw,
    pitch), as `fit.load()` turns a calibration's)."""
    f = json.loads(path.read_text())
    p = dict(f["parameters"])
    if f.get("frame") != awa_fit.FRAME:
        p.update(
            spot_x=p.get("spot_y", 1.0),
            spot_y=p.get("spot_x", 1.0),
            gun_pitch=-p.get("gun_yaw", 0.0),
            gun_yaw=p.get("gun_pitch", 0.0),
        )
    return {k: p[k] for k in f["free"]}


def _knobs(knobs: dict, p: dict) -> dict:
    """A run's twin `knobs` at the parameters `p`: the gun's solenoids' currents times `gun_sol`, its power (nominal 1
    where not logged) times `gun_gain` squared, its phase `gun_phase` times AWA's offset past the twin's zero crossing,
    the linac solenoids' currents times `linac_sol`, the linacs' power (nominal 1 where not logged; one off stays off)
    times `linac_gain` squared, the gun's tilt `gun_pitch`, `gun_yaw` [mrad] (`TILTS`).
    """
    k = dict(knobs)
    for n in GUN_SOLENOIDS:
        if f"{n}_current" in k:
            k[f"{n}_current"] *= p["gun_sol"]
    k["Gun_P_actual"] = k.get("Gun_P_actual", 1.0) * p["gun_gain"] ** 2
    k["Gun_phid"] = (
        awa_twin.GUN_ZERO_CROSSING_DEG
        + hints.gun_from_zero_crossing_deg() * p["gun_phase"]
    )
    for n in LINAC_SOLENOIDS:
        if f"{n}_current" in k:
            k[f"{n}_current"] *= p["linac_sol"]
    for n in LINACS:
        k[f"{n}_P_actual"] = k.get(f"{n}_P_actual", 1.0) * p["linac_gain"] ** 2
    k.update(zip(awa_twin.GUN_TILT_KNOBS, (p[n] for n in TILTS)))
    return k


def _misses(obs: list, model: list) -> list:
    return [
        {
            "screen": o["screen"],
            "run": o["run"],
            "twin_mm": m and m[:2],
            "data_mm": o["sigma_mm"],
            "error_mm": o["error_mm"],
            "twin_rho": m and m[2],
            "data_rho": o["rho"],
            "rho_error": o["rho_error"],
        }
        for o, m in zip(obs, model)
    ]


def _residuals(p: dict, obs: list, model: list, tilt: bool = False) -> numpy.ndarray:
    """The misses over their errors (a beam the camera does not show: 10 errors each), the tilts' (correlations') too
    if `tilt`, and the priors (each parameter's distance from its nominal, `nominal()`, over its prior).
    """
    r = []
    for o, m in zip(obs, model):
        for i in range(2):
            r.append(
                10.0 if m is None else (m[i] - o["sigma_mm"][i]) / o["error_mm"][i]
            )
        if tilt:
            r.append(10.0 if m is None else (m[2] - o["rho"]) / o["rho_error"])
    n = nominal()
    return numpy.array(r + [(p[k] - n[k]) / PRIORS[k] for k in PARAMETERS])


def _rho(fit: dict) -> float:
    """The correlation of a size matrix (`synthetic_camera.sizes()`' `fit`): xy over sigma_x sigma_y."""
    return float(fit["xy"] / (fit["sigma_x"] * fit["sigma_y"]))


def _settings(group: list) -> list:
    """The steps of `group` ([(fit step, measured step)], one screen's and run's) by setting: those whose solenoids'
    currents all agree within `SETTING_A` of the first's, in the order of their first step.
    """
    res = []
    for x, m in group:
        c = {k: v for k, v in x["knobs"].items() if k.endswith("_current")}
        for g in res:
            f = g[0][0]["knobs"]
            if all(abs(v - f.get(k, 0.0)) <= SETTING_A for k, v in c.items()):
                g.append((x, m))
                break
        else:
            res.append([(x, m)])
    return res


def _simplex(start: list, fitted: list, names: tuple) -> numpy.ndarray:
    """Nelder-Mead's first simplex from `start` (the parameters `names`): it and each parameter up, 5% if `fitted`
    (from a previous fit), else 20%; a tilt (`TILTS`) by `TILT_STEP_MRAD` (a quarter of it if fitted).
    """
    n = len(start)
    s = numpy.array(start, dtype=float)
    res = [s]
    for i in range(n):
        v = s.copy()
        if names[i] in TILTS:
            v[i] += TILT_STEP_MRAD * (0.25 if fitted[i] else 1.0)
        else:
            v[i] *= 1.0 + (0.05 if fitted[i] else 0.2)
        res.append(v)
    return numpy.vstack(res)


def _size(task: tuple) -> list | None:
    """`size()` of the twin of the process (`_start()`) at the parameters and observation of `task`."""
    p, o = task
    t, n = _WORKER["twin"], _WORKER["cathode"]
    from awa_twin_apps import laser

    r = numpy.hypot(n.x, n.y)
    f = (r / r.max()) ** (p["profile"] - 1.0)
    m = n.t.mean()
    t.set_cathode(
        laser._particle_group(
            x=n.x * f * p["spot_x"],
            y=n.y * f * p["spot_y"],
            z=n.z,
            px=n.px,
            py=n.py,
            pz=n.pz,
            t=m + (n.t - m) * p["pulse"],
            weight=n.weight,
        )
    )
    k = {a: v for a, v in _knobs(o["knobs"], p).items() if a in awa_twin.KNOBS}
    # the spot is the fit's (`spot_x`, `spot_y`), not the twin's shaping of it
    k.update(zip(awa_twin.LASER_SHAPE_KNOBS, (1.0, 1.0, 0.0, 0.0)))
    k[awa_twin.CHARGE_KNOB] = o["charge_pc"] * p["charge"]
    if _WORKER["code"] == "twin":
        return size(t.run(k, o["screen"]), o)
    import torch

    h, q = t.handover(k, HANDOVER_M)
    if hybrid.LINAC_MV_M != _WORKER["linac_mv_m"] * p["linac_gain"]:
        hybrid.LINAC_MV_M = _WORKER["linac_mv_m"] * p["linac_gain"]
        hybrid.linac_steps.cache_clear()
        hybrid.linac_curvature.cache_clear()
    with torch.no_grad():
        s = hybrid.carry(
            _state(k, _WORKER["misalignments"]), h, HANDOVER_M, q
        ).screens.get(o["screen"])
    return size(
        (
            awa_twin.Beam(s.x * 1e3, s.y * 1e3, q)
            if s is not None
            else awa_twin.Beam(numpy.empty(0), numpy.empty(0), 0.0)
        ),
        o,
    )


def _start(
    twin_dir: str, particles: int, code: str = "twin", misalignments: dict | None = None
) -> None:
    """A process's twin at `twin_dir` of `particles`, its elements moved by `misalignments`, the twin's nominal cathode
    bunch and the model `code`, for `_size()`."""
    from awa_twin_apps import laser

    _WORKER["code"] = code
    _WORKER["misalignments"] = misalignments or {}
    if code == "hybrid":
        import torch

        torch.set_num_threads(THREADS)
        # the process's own: set before the hybrid's first run (`codes.hybrid.linac_steps()` is cached)
        for k, v in HYBRID_STEPS.items():
            setattr(hybrid, k, v)
        _WORKER["linac_mv_m"] = hybrid.LINAC_MV_M
    _WORKER["twin"] = awa_twin.Twin(
        twin_dir, particles, THREADS, misalignments=misalignments or {}
    )
    _WORKER["cathode"] = laser.twin_particles(particles, 1.0, twin_dir)


def _state(knobs: dict, misalignments: dict | None = None) -> dict:
    """The codes' state (`codes.state`' default's) at a run's twin `knobs`: its solenoids, its linacs off (no power),
    its quads, its trims' kicks, and the quads' offsets of `misalignments` ({element: {dx_mm, dy_mm}}), for
    `codes.hybrid.carry()`."""
    s = code_state.load()
    s["solenoids_a"] = {
        n: float(knobs.get(f"{n}_current", v)) for n, v in s["solenoids_a"].items()
    }
    s["linacs_off"] = [
        f"L{i}" for i in range(1, 7) if knobs.get(f"L{i}_P_actual", 1.0) == 0.0
    ]
    s["quads_k1"] = {
        k[: -len("_K1")]: float(v)
        for k, v in knobs.items()
        if k.startswith("DQ") and k.endswith("_K1") and v
    }
    s["trims_t_mm"] = {
        k[: -len("_strength_x")]: (v, knobs.get(k[:-1] + "y", 0.0))
        for k, v in knobs.items()
        if k.endswith("_strength_x")
    }
    s["trims_t_mm"].update(
        {
            k[: -len("_strength_y")]: (0.0, v)
            for k, v in knobs.items()
            if k.endswith("_strength_y")
            and k[: -len("_strength_y")] not in s["trims_t_mm"]
        }
    )
    s["quad_offsets_mm"] = {
        k: (v["dx_mm"], v["dy_mm"])
        for k, v in (misalignments or {}).items()
        if k.startswith("DQ")
    }
    return s


def _steered(step: dict, calibration: dict | None) -> dict:
    """The twin's knobs of `step` (`fitting.steps`') on `calibration`'s orbit (`fit.load()`'s), as the twin viewer runs
    a step: each trim's kick [T mm] its current times the calibration's kick per ampere (the trim's own, else the common
    one) plus its steady steering, and the source of the step's run (the laser's offset, the gun's tilt); with no
    calibration, the trims off."""
    k = dict(step["knobs"])
    if calibration is None:
        return k
    s = calibration.get("steering", {})
    for n, v in s.items():
        k[n] = v
    for n, a in step["trims_a"].items():
        k[n] = a * calibration["scales"].get(n, calibration["scale"]) + s.get(n, 0.0)
    k.update((calibration.get("source") or {}).get(step["run"], {}))
    return k


if __name__ == "__main__":
    main()
