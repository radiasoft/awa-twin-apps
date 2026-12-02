"""Fits the trims' calibration (`trims.TrimModel`) to the beam's centroids at the trusted steps of a data directory,
and writes the calibration file the twin reads.

Fitted: the kick per ampere of each trim plane the data varies (`MIN_RANGE_A` or more; the others keep their type's,
`hints.trim_type()`: a trim held still cannot be told from a screen's offset), each trim's steady steering (a constant
kick, its `TorchAffineTransform`'s offset), each screen's offset, the beam's launch
at the handover for each run (a run file's dataset, or the hints' group of runs at one state: what is upstream of the
handover may change between runs). With `tied`, one kick per ampere for each trim type (short, long) in place of one per
trim plane, each plane's sign the hints' (`hints.trim_sign()`); a plane the data does not vary takes its type's fitted
kick too (DT7's the long trims', not `pv_map.TRIM_T_MM_PER_A`).

Each gain starts at its type's kick per ampere with its plane's sign (`pv_map.TRIM_T_MM_PER_A` where the type's is not
known), so no fit has to carry a gain through zero, and each parameter is held toward its start by a prior, so one the
data hardly constrains stays near it: a gain's magnitude `GAIN_PRIOR` from its type's (none for a type whose kick is not
known), a steering kick `STEERING_PRIOR_T_MM`, an offset `OFFSET_PRIOR_MM`, the launch `LAUNCH_PRIOR` (mm, mrad),
each costing as much as a miss of 1 mm at one step. The steering and the offsets cannot be told apart by the data (a
constant kick and a screen's offset both move every step on the screen alike): the narrow prior on the offsets puts
the beam's orbit, not the screens, where the data says it is, so the twin's beam is where the camera sees it (its
apertures cut where the machine's do), with the smallest steering that does it.

Methods: `lsq` (scipy's least squares, its Jacobian by autograd), `adam` (lume-applications' `calibrate_model`: Adam
through PyTorch Lightning; not tied), `nm` (scipy's Nelder-Mead on the same loss).

Usage: awa-calibrate-trims DATA OUT.json [--method lsq|adam|nm] [--steps N] [--tied]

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

from awa_twin_apps import hints, pv_map
from awa_twin_apps.fitting import steps as fit_steps, trims

# The priors' widths: a gain's, relative to its type's; the launch's (x, y [mm], x', y' [mrad]); an offset's [mm], how
# well the cameras' centres are the screens' (the frames' own screen edges, holder rings and DYG5's grid agree with the
# files' within 0.5-1.4 mm, 2026-12-01); a steering kick's [T mm], the earth's field over a few metres (50 uT over 2-8 m
# is 0.1-0.4 T mm).
GAIN_PRIOR = 0.5
LAUNCH_PRIOR = (2.0, 2.0, 2.0, 2.0)
# The least range [A] of a trim plane's currents over the steps for its kick per ampere to be fitted.
MIN_RANGE_A = 0.1
OFFSET_PRIOR_MM = 1.0
STEERING_PRIOR_T_MM = 0.3


def fit(steps: list, method: str = "lsq", max_steps: int | None = None, tied: bool = False) -> tuple:
    """(the calibration, a summary) of `steps` (`steps.load()`'s) by `method`, with one gain per trim type if `tied`;
    the calibration is `trims.parameters()` with `fitted` (the trim planes fitted), `per_a_sigma` (each fitted gain's
    standard error), `launch_kicks` (each run's launch as DT1 and DT2 kicks, `trims.launch_kicks()`: the twin's) and,
    if `tied`, `types` {type: [kick per ampere, its standard error]}; the summary {method, tied, seconds, rms_mm (each
    screen's and all), steps}.

    Raises:
        ValueError: `tied` with `adam`
    """
    if tied and method == "adam":
        raise ValueError("a tied fit is by lsq or nm (calibrate_model sets the inputs once)")
    p = _Problem(steps, tied)
    t0 = time.time()
    {"lsq": _lsq, "adam": _adam, "nm": _nm}[method](p, max_steps)
    with torch.no_grad():
        r = p.residuals().numpy()[: 2 * len(steps)].reshape(-1, 2)
    scr = numpy.array([s["screen"] for s in steps])
    summary = {
        "method": method,
        "tied": tied,
        "seconds": round(time.time() - t0, 1),
        "steps": len(steps),
        "rms_mm": {
            **{s: float(numpy.sqrt((r[scr == s] ** 2).sum(axis=1).mean())) for s in trims.SCREENS if (scr == s).any()},
            "all": float(numpy.sqrt((r**2).sum(axis=1).mean())),
        },
    }
    return {**p.calibration(), "launch_kicks": trims.launch_kicks(p.m)}, summary


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("data", type=pathlib.Path, help="the directory of the (repaired) run files")
    a.add_argument("out", type=pathlib.Path, help="the calibration file to write (JSON)")
    a.add_argument("--method", choices=("lsq", "adam", "nm"), default="lsq")
    a.add_argument("--steps", type=int, help="the most iterations (method's default)")
    a.add_argument("--tied", action="store_true", help="one kick per ampere for each trim type, the hints' signs")
    o = a.parse_args()
    s = fit_steps.load(o.data, trims.SCREENS)
    c, summary = fit(s, o.method, o.steps, o.tied)
    o.out.write_text(
        json.dumps(
            {
                "kind": "trims",
                "made": datetime.datetime.now().isoformat(timespec="seconds"),
                "data": str(o.data.resolve()),
                "model": f"fitting.trims.TrimModel from {trims.HANDOVER}",
                **c,
                "summary": summary,
            },
            indent=1,
        )
    )
    print(json.dumps(summary, indent=1))
    print(f"wrote {o.out}")


class _Problem:
    """A trims' fit: the model, its inputs and targets, what is fitted (`params`), its residuals, its calibration."""

    def __init__(self, steps: list, tied: bool):
        runs = tuple(dict.fromkeys(s["run"] for s in steps)) if all("run" in s for s in steps) else ("all",)
        self.x = trims.inputs(steps, runs)
        self.tgt = torch.tensor([s["position_mm"] for s in steps], dtype=torch.float64)
        knobs = [n for n in trims.INPUTS if "_strength_" in n]
        self.free = [n for n in knobs if float(self.x[n].max() - self.x[n].min()) >= MIN_RANGE_A]
        self.tied = tied
        # each knob's (type, its kick per ampere or None, its sign)
        self.kind = {n: (*hints.trim_type(n.split("_")[0]), hints.trim_sign(n)) for n in knobs}
        start = {n: s * (k or pv_map.TRIM_T_MM_PER_A) for n, (_, k, s) in self.kind.items()}
        self.types = sorted({self.kind[n][0] for n in self.free}) if tied else []
        # the planes a tied fit's type gains drive: every plane of a fitted type, varied or not
        self.typed = [n for n in knobs if self.kind[n][0] in self.types]
        self.m = trims.model(per_a={**start, **{n: 1.0 for n in self.typed}}, runs=runs)
        for n, t in self.m.transforms.items():
            t.scale.requires_grad_(n in self.free and not tied)
        self.factors = torch.nn.Parameter(
            torch.tensor([self._type_start(t) for t in self.types], dtype=torch.float64)
        )
        g = [self.factors] if tied else [self.m.transforms[n].scale for n in self.free]
        self.steering = [self.m.transforms[n].offset for n in knobs]
        self.params = g + [self.m.model.offsets, self.m.model.launch] + self.steering

    def calibration(self) -> dict:
        """`trims.parameters()` with the fitted gains (a tied fit's: each plane's type's, with its sign), `fitted`,
        `per_a_sigma`, and `types` for a tied fit."""
        c = trims.parameters(self.m)
        s = self.sigmas()
        if not self.tied:
            return {**c, "fitted": self.free, "per_a_sigma": dict(zip(self.free, s))}
        f = {t: float(self.factors[i].detach()) for i, t in enumerate(self.types)}
        k = {n: self.kind[n][2] * f[self.kind[n][0]] for n in self.typed}
        return {
            **c,
            "per_a": {**c["per_a"], **k},
            "fitted": self.free,
            "per_a_sigma": {n: s[self.types.index(self.kind[n][0])] for n in self.free},
            "types": {t: [f[t], s[i]] for i, t in enumerate(self.types)},
        }

    def residuals(self) -> torch.Tensor:
        """Each step's miss [mm] (x, y), then the priors' (`_priors()`)."""
        if self.tied:
            x = {n: self.x[n] * self.kind[n][2] * self.factors[self.types.index(self.kind[n][0])]
                 if n in self.typed else v for n, v in self.x.items()}
        else:
            x = self.x
        self.m.set(x)
        return torch.cat([(self.m.get(["screen_mu"])["screen_mu"] - self.tgt).reshape(-1), self._priors()])

    def sigmas(self) -> list:
        """Each fitted gain's (or type's) standard error [T mm/A]: from the residuals' Jacobian J at the fit (the priors'
        rows included), the covariance (J^T J)^-1 s^2, s^2 the residuals' sum of squares over their count less the
        parameters'."""
        r = self.residuals()
        j = _jacobian(r, self.params)
        rr = r.detach().numpy()
        c = numpy.linalg.pinv(j.T @ j) * (rr @ rr) / max(1, len(rr) - j.shape[1])
        return [float(numpy.sqrt(c[i, i])) for i in range(len(self.types) if self.tied else len(self.free))]

    def _priors(self) -> torch.Tensor:
        """The priors' residuals: each fitted gain's (or type's) magnitude's against its type's (`GAIN_PRIOR`; none for
        a type whose kick is not known), each offset's (`OFFSET_PRIOR_MM`), each launch's (`LAUNCH_PRIOR`), each steering
        kick's (`STEERING_PRIOR_T_MM`)."""
        if self.tied:
            g = [(self.factors[i].abs() / k - 1) / GAIN_PRIOR for i, t in enumerate(self.types)
                 if (k := self._type_kick(t))]
        else:
            g = [(self.m.transforms[n].scale.abs() / self.kind[n][1] - 1) / GAIN_PRIOR for n in self.free
                 if self.kind[n][1]]
        o = self.m.model.offsets.reshape(-1) / OFFSET_PRIOR_MM
        l = (self.m.model.launch / torch.tensor(LAUNCH_PRIOR, dtype=torch.float64)).reshape(-1)
        s = torch.stack(self.steering) / STEERING_PRIOR_T_MM
        return torch.cat([*([torch.stack(g)] if g else []), o, l, s])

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
    o = torch.optim.Adam([{"params": p.params[:k], "lr": 0.002}, {"params": p.params[k:], "lr": 0.05}])
    calibrate_model(
        p.m, p.x, {"screen_mu": p.tgt}, o, steps=max_steps or 300, loss_fn=_loss, accelerator="cpu", logger=False,
        enable_checkpointing=False, enable_progress_bar=False, enable_model_summary=False,
    )


def _flat(params) -> numpy.ndarray:
    return torch.cat([a.detach().reshape(-1) for a in params]).numpy()


def _jacobian(r: torch.Tensor, params: list) -> numpy.ndarray:
    """d`r`/d`params` (a batched backward pass of every residual), (len(r), parameters)."""
    g = torch.autograd.grad(r, params, grad_outputs=torch.eye(len(r), dtype=torch.float64), is_grads_batched=True)
    return torch.cat([a.reshape(len(r), -1) for a in g], dim=1).detach().numpy()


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

    s = scipy.optimize.least_squares(_r, _flat(p.params), jac=_j, max_nfev=max_steps or 50, x_scale="jac")
    _put(p.params, s.x)


def _nm(p: _Problem, max_steps):
    """scipy's Nelder-Mead on the residuals' sum of squares."""
    import scipy.optimize

    def _f(v):
        _put(p.params, v)
        with torch.no_grad():
            return float((p.residuals() ** 2).sum())

    s = scipy.optimize.minimize(_f, _flat(p.params), method="Nelder-Mead",
                                options={"maxfev": max_steps or 3000, "xatol": 1e-5, "fatol": 1e-4, "adaptive": True})
    _put(p.params, s.x)


def _put(params, v) -> None:
    """The parameters' values from the flat array `v`."""
    i = 0
    with torch.no_grad():
        for a in params:
            n = a.numel()
            a.copy_(torch.as_tensor(v[i : i + n], dtype=torch.float64).reshape(a.shape))
            i += n


if __name__ == "__main__":
    main()
