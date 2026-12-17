"""The beam's launch at the trims' handover from the source: how a laser offset on the cathode and a tilt of the gun
move the beam's centroid there, from the twin (its `LASER_OFFSET_KNOBS` and `GUN_TILT_KNOBS`).

A run's launch (`trims.TrimModel`'s: x, y [mm], x', y' [mrad] at `trims.HANDOVER`) is linear in the laser's offset on
the cathode (x, y [mm]) and the gun's tilt about the cathode (pitch, yaw [mrad]: rotations about x and y) over the
range a calibration needs (central differences agree within 2%, 2026-12-02), so a run's launch is its response matrix
(`response()`, (4, 4): rows the launch's, columns `trims.SOURCE`) times them. The gun's solenoids rotate the beam, so
the matrix depends on their currents: one is made for each setting the runs have (`responses()`). The twin runs at its
own gun phase and charge (the centroid's response hardly depends on the charge).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import numpy

from awa_twin_apps.fitting import trims

# The gun's solenoids, whose currents the response depends on.
GUN_SOLENOIDS = ("SolBF_current", "SolM_current")
# The central differences' steps, in each of `trims.SOURCE`'s units: the laser's offset [mm], the gun's tilt [mrad].
STEPS = (0.5, 0.5, 1.0, 1.0)
# The macroparticles the twin tracks.
PARTICLES = 2000
# A run's gun solenoids' currents are one setting if they agree within this [A].
SETTING_A = 1.0


def response(knobs: dict, particles: int = PARTICLES, twin=None) -> numpy.ndarray:
    """The launch's response (4, 4) to the source at the twin's `knobs` (the gun's solenoids): rows x, y [mm], x', y'
    [mrad] at the handover, columns per unit of each of `trims.SOURCE` (the twin's knobs of the same names), from
    `twin` (one of `particles` if None)."""
    from awa_twin_apps import twin as awa_twin
    from awa_twin_apps.codes import state as code_state

    t = twin or awa_twin.Twin(n_particles=particles)
    z = float(code_state.load()["handover_m"][trims.HANDOVER])
    cols = []
    for n, d in zip(trims.SOURCE, STEPS):
        cols.append(
            (_launch(t, {**knobs, n: d}, z) - _launch(t, {**knobs, n: -d}, z)) / (2 * d)
        )
    return numpy.array(cols).T


def responses(steps: list, runs: tuple, particles: int = PARTICLES) -> numpy.ndarray:
    """Each of `runs`' response (runs, 4, 4) (`response()`) at its steps' gun solenoids' currents (their median), one
    made for each setting.

    Raises:
        ValueError: a run whose steps' gun solenoids differ by more than `SETTING_A`
    """
    from awa_twin_apps import twin as awa_twin

    t = awa_twin.Twin(n_particles=particles)
    made = []
    res = []
    for r in runs:
        k = _setting(steps, r)
        m = [
            v
            for s, v in made
            if all(abs(s[n] - k[n]) <= SETTING_A for n in GUN_SOLENOIDS)
        ]
        if not m:
            m = [response(k, particles, t)]
            made.append((k, m[0]))
        res.append(m[0])
    return numpy.array(res)


def _launch(twin, knobs: dict, z_m: float) -> numpy.ndarray:
    """The beam's centroid at `z_m` (x, y [mm], x', y' [mrad]) from `twin` at `knobs`."""
    p, _ = twin.handover(knobs, z_m)
    return numpy.array(
        [
            p.x.mean() * 1e3,
            p.y.mean() * 1e3,
            (p.px / p.pz).mean() * 1e3,
            (p.py / p.pz).mean() * 1e3,
        ]
    )


def _setting(steps: list, run: str) -> dict:
    """The gun solenoids' currents of `run`'s steps (their median).

    Raises:
        ValueError: they differ by more than `SETTING_A`
    """
    v = numpy.array(
        [
            [s["knobs"][k] for k in GUN_SOLENOIDS]
            for s in steps
            if s.get("run", "all") == run
        ]
    )
    if (v.max(axis=0) - v.min(axis=0) > SETTING_A).any():
        raise ValueError(
            f"run {run}: its gun solenoids change by more than {SETTING_A} A"
        )
    return dict(zip(GUN_SOLENOIDS, (float(x) for x in numpy.median(v, axis=0))))
