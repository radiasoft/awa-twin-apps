"""Fits the trims' calibration (`trims.TrimModel`) to the beam's centroids at the trusted steps of a data directory,
and writes the calibration file the twin reads.

Fitted: the kick per ampere of each trim plane the data varies (`MIN_RANGE_A` or more; the others keep their type's,
`hints.trim_type()`: a trim held still cannot be told from a screen's offset), each trim's steady steering (a constant
kick, its `TorchAffineTransform`'s offset), each screen's offset, and the source of the beam's launch at the handover
(`source.responses()`, the twin's): the laser's offset on the cathode for each run (a run file's dataset, or the
hints' group of runs at one state: the laser may move between runs) and one tilt of the gun for all of them. With
`tied`, one kick per ampere for each trim type (short, long) in place of one per trim plane, each plane's sign the
hints' (`hints.trim_sign()`); a plane the data does not vary takes its type's fitted kick too (DT7's the long trims',
not `pv_map.TRIM_T_MM_PER_A`). With `per_day` (trim types, e.g. short), a tied fit's gain of each of those types is
one per day of the steps (`_day()`), the rest shared: what changes from day to day (the beam's energy at the trims, until
the LLRF is calibrated) apart from what does not.

Each gain starts at its type's kick per ampere with its plane's sign (`pv_map.TRIM_T_MM_PER_A` where the type's is not
known), so no fit has to carry a gain through zero, and each parameter is held toward its start by a prior, so one the
data hardly constrains stays near it: a gain's magnitude `GAIN_PRIOR` from its type's (none for a type whose kick is not
known), a steering kick `STEERING_PRIOR_T_MM`, an offset `OFFSET_PRIOR_MM`, a laser offset `LASER_PRIOR_MM`, the gun's
tilt `GUN_PRIOR_MRAD`, each costing as much as a miss of 1 mm at one step. The steering and the offsets cannot be told
apart by the data (a constant kick and a screen's offset both move every step on the screen alike): the narrow prior on
the offsets puts the beam's orbit, not the screens, where the data says it is, so the twin's beam is where the camera
sees it (its apertures cut where the machine's do), with the smallest steering that does it. Nor can the source be told
from the steady steering at DT1 and DT2 (each moves the beam as a launch does): the priors share it out, so the source
is the smallest that fits, not a measurement of the laser and the gun.

Methods: `lsq` (scipy's least squares, its Jacobian by autograd), `adam` (lume-applications' `calibrate_model`: Adam
through PyTorch Lightning; not tied), `nm` (scipy's Nelder-Mead on the same loss).

With `gun` (pitch, yaw [mrad]: the beam's shape fixes it, `sizes.py`'s `gun_pitch`, `gun_yaw`, which the centroids
cannot tell from the steering) the gun's tilt is held there and only the laser's offsets are fitted for the source.
The command holds it at 0 (`--gun`'s default; `--fit-gun` fits it): no fit has found one (the size fit's, 2026-12-02,
0.011 mrad, about none; the centroids cannot tell it from DT1's and DT2's steering).
The steps are the data's less a solenoid scan's (`steady()`: those whose gun solenoids are off their run's setting)
and those with a quad on before their screen.
With `hold_steering` (trims, e.g. DT2: never powered in the data, its steering cannot be told from DT1's and the
source's) those trims' steering is held at 0; the command holds the hints' (`hints.steering_held()`) unless told.

Usage: awa-calibrate-trims DATA... OUT.json [--method lsq|adam|nm] [--steps N] [--tied [--per-day TYPE ...]]
    [--particles N] [--gun PITCH YAW | --fit-gun] [--hold-steering TRIM ...] [--misalign ELEMENT ...]
    [--misalign-prior MM]

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import time

import numpy
import torch

from awa_twin_apps import fit as awa_fit, hints, pv_map
from awa_twin_apps.fitting import source as fit_source, steps as fit_steps, trims

# The priors' widths: a gain's, relative to its type's; an offset's [mm], how
# well the cameras' centres are the screens' (the frames' own screen edges, holder rings and DYG5's grid agree with the
# files' within 0.5-1.4 mm, 2026-12-01); a steering kick's [T mm], the earth's field over a few metres (50 uT over 2-8 m
# is 0.1-0.4 T mm); the gun's tilt [mrad] and the laser's offset on the cathode [mm] (its spot is 1.67 mm rms), as wide
# as the fitted launch's were (2 mm, 2 mrad).
GAIN_PRIOR = 0.5
GUN_PRIOR_MRAD = 2.0
LASER_PRIOR_MM = 2.0
# The prior's width on an element's offset [mm] (`--misalign`; `--misalign-prior` sets another): the linac solenoids',
# linacs' and quads' surveyed alignment is not known to us; a millimetre is a common tolerance. The quad scans measure
# K1 times the beam's offset in a quad, and DQ1-DQ3's is 5-6 mm (2026-12-14): held to 1 mm, the offsets' part goes to
# the steering and the quads' strength.
MISALIGN_PRIOR_MM = 1.0
# Runs (their files' names' starts) that steer the laser on the cathode, which the trims' model has no way to: BAX's
# evaluation steps move the laser's mirrors M1, M2 (by 0.1 each, 2026-12-03) with MSol, the beam on YAG1 6-15 mm from
# where its run's one launch puts it; it scans no trim (`steady()`).
LASER_STEERED = ("bax_",)
# The least range [A] of a trim plane's currents over the steps for its kick per ampere to be fitted.
MIN_RANGE_A = 0.1
OFFSET_PRIOR_MM = 1.0
# The most |K1| [1/m^2] of a quad before a step's screen for a trims' fit (`steady()`): a quad that is on moves the beam
# by its offset, which the trims' model does not have (2026-12-03's quad scans, and DQ5 at 15 in the centering run's
# YAG5 steps at 20:48, missed by 4-10 mm on DYG5); off, their readbacks read within 0.03.
QUAD_K1_OFF = 0.05
STEERING_PRIOR_T_MM = 0.3
# The steps with the largest misses the summary lists (`worst`): the ones to look at for a frame that is not the beam
# (a streak, a stale frame) or a jitter, which pull a least-squares fit by their squares
WORST_STEPS = 10


def fit(
    steps: list,
    method: str = "lsq",
    max_steps: int | None = None,
    tied: bool = False,
    response=None,
    gun: tuple | None = None,
    hold_steering: tuple = (),
    misaligned: tuple = (),
    per_day: tuple = (),
    misalign_prior_mm: float = MISALIGN_PRIOR_MM,
) -> tuple:
    """(the calibration, a summary) of `steps` (`steps.load()`'s) by `method`, with one gain per trim type if `tied`
    (one per day for the types `per_day`),
    each run's launch from the source if `response` (`source.responses()` of `runs()`; else no launch), the gun's tilt
    held at `gun` (pitch, yaw [mrad]) if given, the steering of the trims `hold_steering` held at 0, the elements
    `misaligned` (`trims.MISALIGNABLE`) offset, their offsets fitted (`misalign_mm`, each with a prior of
    `misalign_prior_mm`); the calibration
    is `trims.parameters()` with `fitted` (the trim planes fitted), `per_a_sigma` (each fitted gain's standard error)
    and, if `tied`, `types` {type: [kick per ampere, its standard error]} (a `per_day` type's the latest day's) and
    `days` {type: {day: [kick per ampere, its standard error]}} for the `per_day` types; the summary {method, tied,
    source, seconds, rms_mm (each screen's and all, and each day's), steps, gun_fixed (`gun`, or None), steering_held
    (`hold_steering`), misaligned, misalign_prior_mm, per_day, misses_mm (each step's miss, the twin's position less the
    camera's [mm] (x, y), by `_label()`), worst (the `WORST_STEPS` largest misses, largest first: {step, screen,
    miss_mm (x, y), mm (its length)})}.

    Raises:
        ValueError: `tied` with `adam`, or `per_day` not `tied`
    """
    if tied and method == "adam":
        raise ValueError(
            "a tied fit is by lsq or nm (calibrate_model sets the inputs once)"
        )
    if per_day and not tied:
        raise ValueError("per_day is a tied fit's")
    p = _Problem(
        steps,
        tied,
        response,
        gun,
        hold_steering,
        misaligned,
        per_day,
        misalign_prior_mm,
    )
    t0 = time.time()
    {"lsq": _lsq, "adam": _adam, "nm": _nm}[method](p, max_steps)
    with torch.no_grad():
        r = p.residuals().numpy()[: 2 * len(steps)].reshape(-1, 2)
    scr = numpy.array([s["screen"] for s in steps])
    d = numpy.array([_day(s) for s in steps]) if per_day else None
    n = numpy.hypot(r[:, 0], r[:, 1])
    summary = {
        "method": method,
        "tied": tied,
        "source": response is not None,
        "gun_fixed": None if gun is None else [float(v) for v in gun],
        "seconds": round(time.time() - t0, 1),
        "steering_held": list(hold_steering),
        "misaligned": list(misaligned),
        "misalign_prior_mm": misalign_prior_mm,
        "per_day": list(per_day),
        "steps": len(steps),
        "rms_mm": {
            **{
                s: float(numpy.sqrt((r[scr == s] ** 2).sum(axis=1).mean()))
                for s in trims.SCREENS
                if (scr == s).any()
            },
            **(
                {}
                if d is None
                else {
                    x: float(numpy.sqrt((r[d == x] ** 2).sum(axis=1).mean()))
                    for x in p.days
                }
            ),
            "all": float(numpy.sqrt((r**2).sum(axis=1).mean())),
        },
        "misses_mm": {
            _label(i, s): [float(v) for v in r[i]] for i, s in enumerate(steps)
        },
        "worst": [
            {
                "step": _label(i, steps[i]),
                "screen": steps[i]["screen"],
                "miss_mm": [float(v) for v in r[i]],
                "mm": float(n[i]),
            }
            for i in numpy.argsort(-n)[:WORST_STEPS]
        ],
    }
    return p.calibration(), summary


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument(
        "data",
        type=pathlib.Path,
        nargs="+",
        help="the directories of the (repaired) run files, fitted together",
    )
    a.add_argument(
        "out", type=pathlib.Path, help="the calibration file to write (JSON)"
    )
    a.add_argument("--method", choices=("lsq", "adam", "nm"), default="lsq")
    a.add_argument("--steps", type=int, help="the most iterations (method's default)")
    a.add_argument(
        "--tied",
        action="store_true",
        help="one kick per ampere for each trim type, the hints' signs",
    )
    a.add_argument(
        "--per-day",
        nargs="+",
        default=(),
        choices=("long", "short"),
        metavar="TYPE",
        help="with --tied: one kick per ampere per day of the data for these trim types (short, long)",
    )
    a.add_argument(
        "--particles",
        type=int,
        default=fit_source.PARTICLES,
        help="the twin's macroparticles for the source's responses (default %(default)s)",
    )
    g = a.add_mutually_exclusive_group()
    g.add_argument(
        "--fit-gun",
        action="store_true",
        help="fit the gun's tilt with the laser's offsets (else it is held at --gun)",
    )
    g.add_argument(
        "--gun",
        nargs=2,
        type=float,
        default=(0.0, 0.0),
        metavar=("PITCH", "YAW"),
        help="hold the gun's tilt [mrad] here (a size fit's gun_pitch, gun_yaw; default 0 0); fit only the laser's "
        + "offsets",
    )
    a.add_argument(
        "--hold-steering",
        nargs="*",
        default=hints.steering_held(),
        choices=trims.TRIMS,
        metavar="TRIM",
        help="hold these trims' steering at 0 (default the hints' steering_held: %(default)s; none if given none)",
    )
    a.add_argument(
        "--misalign",
        nargs="*",
        default=(),
        choices=trims.MISALIGNABLE,
        metavar="ELEMENT",
        help="fit these elements' offsets (x, y): linac solenoids, linacs, zone 2's quads (%(choices)s)",
    )
    a.add_argument(
        "--misalign-prior",
        type=float,
        default=MISALIGN_PRIOR_MM,
        metavar="MM",
        help="the prior's width on each --misalign offset [mm] (default %(default)s)",
    )
    o = a.parse_args()
    if o.per_day and not o.tied:
        a.error("--per-day needs --tied")
    if o.fit_gun:
        o.gun = None
    s = steady(
        sorted(
            (x for d in o.data for x in fit_steps.load(d, trims.SCREENS)),
            key=lambda x: x["time"],
        ),
        tuple(o.misalign),
    )
    c, summary = fit(
        s,
        o.method,
        o.steps,
        o.tied,
        fit_source.responses(s, runs(s), o.particles),
        o.gun,
        tuple(o.hold_steering),
        tuple(o.misalign),
        tuple(o.per_day),
        o.misalign_prior,
    )
    o.out.write_text(
        json.dumps(
            {
                "kind": "trims",
                # its x and y the twin's, AWA's (`fit.load()` turns a file without it)
                "frame": awa_fit.FRAME,
                "made": datetime.datetime.now().isoformat(timespec="seconds"),
                # the deliveries' names, which `fit.for_data()` matches: a path is this machine's
                "data": [d.resolve().name for d in o.data],
                "model": f"fitting.trims.TrimModel from {trims.HANDOVER}, the launch from the source"
                + (
                    ""
                    if o.gun is None
                    else f", the gun's tilt held at {o.gun[0]}, {o.gun[1]} mrad"
                )
                + (
                    ""
                    if not o.hold_steering
                    else f", steering held at 0 at {', '.join(o.hold_steering)}"
                )
                + (
                    ""
                    if not o.misalign
                    else f", offset {', '.join(o.misalign)} (prior {o.misalign_prior} mm)"
                )
                + (
                    ""
                    if not o.per_day
                    else f", a kick per ampere per day for {', '.join(o.per_day)}"
                ),
                **c,
                "summary": summary,
            },
            indent=1,
        )
    )
    # every step's miss is in the file, too many to print
    print(json.dumps({k: v for k, v in summary.items() if k != "misses_mm"}, indent=1))
    print(f"wrote {o.out}")


def runs(steps: list) -> tuple:
    """The runs of `steps`, in the order of their first steps (("all",) if a step has none): the order of a fit's
    laser offsets and of its source responses."""
    if all("run" in s for s in steps):
        return tuple(dict.fromkeys(s["run"] for s in steps))
    return ("all",)


def steady(steps: list, misaligned: tuple = ()) -> list:
    """`steps` less those of runs that steer the laser (`LASER_STEERED`), less those whose gun solenoids are off their run's setting (the median of its steps') by more than
    `source.SETTING_A`: a solenoid scan's steps (2026-12-03's MSol and BAX scans), whose launch changes with them, where
    a run has one source response; and less those with a quad before their screen on (`QUAD_K1_OFF`) that is not
    `misaligned` (a fit's offset quads, whose offsets move the beam as the model has it).
    """
    k = fit_source.GUN_SOLENOIDS
    m = {
        r: numpy.median(
            [[s["knobs"][n] for n in k] for s in steps if s.get("run", "all") == r],
            axis=0,
        )
        for r in runs(steps)
    }
    q = _quads_before()
    return [
        s
        for s in steps
        if not s.get("scan", "").startswith(LASER_STEERED)
        and all(
            abs(s["knobs"].get(f"{n}_K1", 0.0)) <= QUAD_K1_OFF
            for n in q[s["screen"]]
            if n not in misaligned
        )
        and all(
            abs(s["knobs"][n] - m[s.get("run", "all")][i]) <= fit_source.SETTING_A
            for i, n in enumerate(k)
        )
    ]


class _Problem:
    """A trims' fit: the model, its inputs and targets, what is fitted (`params`), its residuals, its calibration."""

    def __init__(
        self,
        steps: list,
        tied: bool,
        response=None,
        gun=None,
        hold_steering: tuple = (),
        misaligned: tuple = (),
        per_day: tuple = (),
        misalign_prior_mm: float = MISALIGN_PRIOR_MM,
    ):
        r = runs(steps)
        self.x = trims.inputs(steps, r)
        self.tgt = torch.tensor([s["position_mm"] for s in steps], dtype=torch.float64)
        knobs = [n for n in trims.INPUTS if "_strength_" in n]
        self.free = [
            n for n in knobs if float(self.x[n].max() - self.x[n].min()) >= MIN_RANGE_A
        ]
        self.tied = tied
        self.misalign_prior_mm = misalign_prior_mm
        # each knob's (type, its kick per ampere or None, its sign)
        self.kind = {
            n: (*hints.trim_type(n.split("_")[0]), hints.trim_sign(n)) for n in knobs
        }
        start = {
            n: s * (k or pv_map.TRIM_T_MM_PER_A) for n, (_, k, s) in self.kind.items()
        }
        self.types = sorted({self.kind[n][0] for n in self.free}) if tied else []
        # the planes a tied fit's type gains drive: every plane of a fitted type, varied or not
        self.typed = [n for n in knobs if self.kind[n][0] in self.types]
        # the days of the steps (none unless `per_day`), each step's, and the gains fitted: each type's, or for a
        # `per_day` type one per day (`labels`, of type `label_types`); `label_of[t][day]` the gain of type t that day
        self.days = sorted({_day(s) for s in steps}) if per_day else []
        self.day = torch.tensor(
            [self.days.index(_day(s)) for s in steps] if per_day else [0] * len(steps)
        )
        self.labels, self.label_types, self.label_of = [], [], {}
        for t in self.types:
            n = len(self.days) if t in per_day else 1
            i = len(self.labels)
            self.labels += [f"{t} {d}" for d in self.days] if t in per_day else [t]
            self.label_types += [t] * n
            self.label_of[t] = torch.tensor(
                list(range(i, i + n)) if n > 1 else [i] * max(1, len(self.days))
            )
        self.m = trims.model(
            per_a={**start, **{n: 1.0 for n in self.typed}},
            runs=r,
            response=response,
            misaligned=misaligned,
        )
        for n, t in self.m.transforms.items():
            t.scale.requires_grad_(n in self.free and not tied)
        self.factors = torch.nn.Parameter(
            torch.tensor(
                [self._type_start(t) for t in self.label_types], dtype=torch.float64
            )
        )
        g = [self.factors] if tied else [self.m.transforms[n].scale for n in self.free]
        self.steering = [
            self.m.transforms[n].offset
            for n in knobs
            if n.split("_")[0] not in hold_steering
        ]
        m = self.m.model
        self.gun_fixed = gun is not None
        if self.gun_fixed:
            with torch.no_grad():
                m.gun.copy_(torch.as_tensor(gun, dtype=torch.float64))
        s = (
            []
            if m.response is None
            else [m.laser] + ([] if self.gun_fixed else [m.gun])
        )
        self.params = (
            g + [m.offsets, *s] + self.steering + ([m.misalign] if misaligned else [])
        )

    def calibration(self) -> dict:
        """`trims.parameters()` with the fitted gains (a tied fit's: each plane's type's, with its sign; a `per_day`
        type's the latest day's), `fitted`, `per_a_sigma`, `misalign_sigma_mm` if elements are offset, and `types` (and
        `days` for the `per_day` types) for a tied fit."""
        c = trims.parameters(self.m)
        s = self.sigmas()
        if self.m.model.misaligned:
            # POSIT: the offsets are the last of `params`
            v = numpy.sqrt(
                numpy.diag(self._covariance())[-2 * len(self.m.model.misaligned) :]
            ).reshape(-1, 2)
            c["misalign_sigma_mm"] = {
                e: [float(x) for x in v[i]]
                for i, e in enumerate(self.m.model.misaligned)
            }
        if not self.tied:
            return {**c, "fitted": self.free, "per_a_sigma": dict(zip(self.free, s))}
        # each type's [gain, its standard error] on the latest day (its only one if not `per_day`)
        f = {
            t: [
                float(self.factors[int(self.label_of[t][-1])].detach()),
                s[int(self.label_of[t][-1])],
            ]
            for t in self.types
        }
        k = {n: self.kind[n][2] * f[self.kind[n][0]][0] for n in self.typed}
        d = {
            t: {
                x: [float(self.factors[int(i)].detach()), s[int(i)]]
                for x, i in zip(self.days, self.label_of[t])
            }
            for t in self.types
            if len(set(self.label_of[t].tolist())) > 1
        }
        return {
            **c,
            "per_a": {**c["per_a"], **k},
            "fitted": self.free,
            "per_a_sigma": {n: f[self.kind[n][0]][1] for n in self.free},
            "types": f,
            **({"days": d} if d else {}),
        }

    def residuals(self) -> torch.Tensor:
        """Each step's miss [mm] (x, y), then the priors' (`_priors()`)."""
        if self.tied:
            x = {
                n: (
                    self.x[n]
                    * self.kind[n][2]
                    * self.factors[self.label_of[self.kind[n][0]][self.day]]
                    if n in self.typed
                    else v
                )
                for n, v in self.x.items()
            }
        else:
            x = self.x
        self.m.set(x)
        return torch.cat(
            [
                (self.m.get(["screen_mu"])["screen_mu"] - self.tgt).reshape(-1),
                self._priors(),
            ]
        )

    def sigmas(self) -> list:
        """Each fitted gain's (or type's, `labels`') standard error [T mm/A]: from the residuals' Jacobian J at the fit (the priors'
        rows included), the covariance (J^T J)^-1 s^2, s^2 the residuals' sum of squares over their count less the
        parameters'."""
        c = self._covariance()
        return [
            float(numpy.sqrt(c[i, i]))
            for i in range(len(self.labels) if self.tied else len(self.free))
        ]

    def _covariance(self) -> numpy.ndarray:
        """The fitted parameters' covariance (`params`' order, flattened): (J^T J)^-1 s^2, J the residuals' Jacobian at
        the fit (the priors' rows included), s^2 the residuals' sum of squares over their count less the
        parameters'."""
        r = self.residuals()
        j = _jacobian(r, self.params)
        rr = r.detach().numpy()
        return numpy.linalg.pinv(j.T @ j) * (rr @ rr) / max(1, len(rr) - j.shape[1])

    def _priors(self) -> torch.Tensor:
        """The priors' residuals: each fitted gain's (or type's) magnitude's against its type's (`GAIN_PRIOR`; none for
        a type whose kick is not known), each offset's (`OFFSET_PRIOR_MM`), each steering
        kick's not held (`STEERING_PRIOR_T_MM`), and with a source response each laser offset's (`LASER_PRIOR_MM`) and the gun's
        tilt's (`GUN_PRIOR_MRAD`; none if it is held), each misaligned element's offset's (`misalign_prior_mm`).
        """
        if self.tied:
            g = [
                (self.factors[i].abs() / k - 1) / GAIN_PRIOR
                for i, t in enumerate(self.label_types)
                if (k := self._type_kick(t))
            ]
        else:
            g = [
                (self.m.transforms[n].scale.abs() / self.kind[n][1] - 1) / GAIN_PRIOR
                for n in self.free
                if self.kind[n][1]
            ]
        m = self.m.model
        o = m.offsets.reshape(-1) / OFFSET_PRIOR_MM
        l = [] if m.response is None else [m.laser.reshape(-1) / LASER_PRIOR_MM]
        if m.response is not None and not self.gun_fixed:
            l.append(m.gun / GUN_PRIOR_MRAD)
        s = [torch.stack(self.steering) / STEERING_PRIOR_T_MM] if self.steering else []
        a = [m.misalign.reshape(-1) / self.misalign_prior_mm]
        return torch.cat([*([torch.stack(g)] if g else []), o, *l, *s, *a])

    def _type_kick(self, t: str):
        """Trim type `t`'s kick per ampere from the hints, or None."""
        return hints.load()["trim_types"][t]["t_mm_per_a"]

    def _type_start(self, t: str) -> float:
        return self._type_kick(t) or pv_map.TRIM_T_MM_PER_A


def _adam(p: _Problem, max_steps):
    """lume-applications' `calibrate_model` (Adam) of the model against each step's centroid: its loss is summed over
    the steps, each step's the squared miss plus its share of the priors' (the loss function sees one step at a time,
    not the parameters: the priors' part is spread over the steps)."""
    from lume_applications.model_calibration import calibrate_model

    n = len(p.tgt)

    def _loss(a, b):
        return ((a - b) ** 2).sum() + (p._priors() ** 2).sum() / n

    k = len(p.free)
    o = torch.optim.Adam(
        [{"params": p.params[:k], "lr": 0.002}, {"params": p.params[k:], "lr": 0.05}]
    )
    calibrate_model(
        p.m,
        p.x,
        {"screen_mu": p.tgt},
        o,
        steps=max_steps or 300,
        loss_fn=_loss,
        accelerator="cpu",
        logger=False,
        enable_checkpointing=False,
        enable_progress_bar=False,
        enable_model_summary=False,
    )


def _day(step: dict) -> str:
    """The day (YYYY-MM-DD, local time, as the hints' times) of `step` (`steps.load()`'s)."""
    return datetime.datetime.fromtimestamp(step["time"]).date().isoformat()


def _flat(params) -> numpy.ndarray:
    return torch.cat([a.detach().reshape(-1) for a in params]).numpy()


def _jacobian(r: torch.Tensor, params: list) -> numpy.ndarray:
    """d`r`/d`params` (a batched backward pass of every residual), (len(r), parameters)."""
    g = torch.autograd.grad(
        r,
        params,
        grad_outputs=torch.eye(len(r), dtype=torch.float64),
        is_grads_batched=True,
    )
    return torch.cat([a.reshape(len(r), -1) for a in g], dim=1).detach().numpy()


def _label(index: int, step: dict) -> str:
    """`step`'s name in a summary: its dataset and index ("XCZ1001_DYG1_20261203_164044 #4"), else its `index` among
    the fitted steps (a step made by hand has no dataset)."""
    return f"{step['scan']} #{step['index']}" if "scan" in step else f"step {index}"


def _lsq(p: _Problem, max_steps):
    """scipy's least squares, the Jacobian by autograd."""
    import scipy.optimize

    def _r(v):
        _put(p.params, v)
        with torch.no_grad():
            return p.residuals().numpy()

    def _j(v):
        _put(p.params, v)
        return _jacobian(p.residuals(), p.params)

    s = scipy.optimize.least_squares(
        _r, _flat(p.params), jac=_j, max_nfev=max_steps or 50, x_scale="jac"
    )
    _put(p.params, s.x)


def _nm(p: _Problem, max_steps):
    """scipy's Nelder-Mead on the residuals' sum of squares."""
    import scipy.optimize

    def _f(v):
        _put(p.params, v)
        with torch.no_grad():
            return float((p.residuals() ** 2).sum())

    s = scipy.optimize.minimize(
        _f,
        _flat(p.params),
        method="Nelder-Mead",
        options={
            "maxfev": max_steps or 3000,
            "xatol": 1e-5,
            "fatol": 1e-4,
            "adaptive": True,
        },
    )
    _put(p.params, s.x)


def _put(params, v) -> None:
    """The parameters' values from the flat array `v`."""
    i = 0
    with torch.no_grad():
        for a in params:
            n = a.numel()
            a.copy_(torch.as_tensor(v[i : i + n], dtype=torch.float64).reshape(a.shape))
            i += n


def _quads_before() -> dict:
    """{screen: the quads before it} of the twin's layout (`trims.SCREENS`)."""
    from awa_twin_apps import layout
    from awa_twin_apps.codes import state

    e = layout.elements(state.TWIN_DIR)
    z = {x["name"]: x["z_m"] for x in e if x["name"] in trims.SCREENS}
    return {
        s: [x["name"] for x in e if x["kind"] == "quadrupole" and x["z_m"] < v]
        for s, v in z.items()
    }


if __name__ == "__main__":
    main()
