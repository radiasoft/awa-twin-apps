"""What a code's run gives: the particles at each screen and the envelope along z, in one form for every code, saved
and read back so a run is made once.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import dataclasses
import json
import pathlib

import numpy

# The electron's rest energy [MeV].
M_E_MEV = 0.51099895069


@dataclasses.dataclass
class Particles:
    """Macroparticles at a screen: x, y [m], px, py, pz [beta gamma], t [s]."""

    x: numpy.ndarray
    y: numpy.ndarray
    px: numpy.ndarray
    py: numpy.ndarray
    pz: numpy.ndarray
    t: numpy.ndarray

    def stats(self) -> dict:
        """{n, mean_x_mm, mean_y_mm, rms_x_mm, rms_y_mm, energy_mev (the mean kinetic energy)}; None for no particles."""
        if not len(self.x):
            return None
        g = numpy.sqrt(1 + self.px**2 + self.py**2 + self.pz**2)
        return {
            "n": int(len(self.x)),
            "mean_x_mm": float(self.x.mean() * 1e3),
            "mean_y_mm": float(self.y.mean() * 1e3),
            "rms_x_mm": float(self.x.std() * 1e3),
            "rms_y_mm": float(self.y.std() * 1e3),
            "energy_mev": float((g.mean() - 1) * M_E_MEV),
        }


@dataclasses.dataclass
class Result:
    """A code's run: `screens` {name: Particles}, `envelope` {z_m, rms_x_mm, rms_y_mm, energy_mev: arrays} along z,
    `seconds` it took, `note` (what it is: the code, its grid, ...)."""

    screens: dict
    envelope: dict
    seconds: float
    note: str


def from_particle_group(p) -> Particles:
    """An openPMD-beamphysics `ParticleGroup` as `Particles`."""
    m = M_E_MEV * 1e6
    return Particles(
        x=numpy.asarray(p.x),
        y=numpy.asarray(p.y),
        px=numpy.asarray(p.px) / m,
        py=numpy.asarray(p.py) / m,
        pz=numpy.asarray(p.pz) / m,
        t=numpy.asarray(p.t),
    )


def load(path: pathlib.Path) -> Result | None:
    """The `Result` saved at `path` (`save()`'s .npz and .json), or None if there is none."""
    p = pathlib.Path(path)
    j = p.with_suffix(".json")
    if not j.exists():
        return None
    m = json.loads(j.read_text())
    a = numpy.load(p.with_suffix(".npz"))
    s = {
        n: Particles(**{k: a[f"{n}/{k}"] for k in ("x", "y", "px", "py", "pz", "t")})
        for n in m["screens"]
    }
    return Result(
        s, {k: a[f"envelope/{k}"] for k in m["envelope"]}, m["seconds"], m["note"]
    )


def save(result: Result, path: pathlib.Path) -> None:
    """`result` to `path` (.npz of the arrays, .json of the rest: written last, so it says the run is whole)."""
    p = pathlib.Path(path)
    a = {
        f"{n}/{k}": getattr(x, k)
        for n, x in result.screens.items()
        for k in ("x", "y", "px", "py", "pz", "t")
    }
    a.update({f"envelope/{k}": numpy.asarray(v) for k, v in result.envelope.items()})
    numpy.savez(p.with_suffix(".npz"), **a)
    p.with_suffix(".json").write_text(
        json.dumps(
            {
                "screens": list(result.screens),
                "envelope": list(result.envelope),
                "seconds": result.seconds,
                "note": result.note,
                "stats": {n: x.stats() for n, x in result.screens.items()},
            },
            indent=1,
        )
    )
