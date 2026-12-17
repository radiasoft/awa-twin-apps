"""The cathode's electrons as a particle file, the laser input every code is given alike.

A cathode file is an openPMD-beamphysics particle file (`write()`, `load()`): each macroparticle at the cathode (z = 0)
with its emission time `t` [s], momenta [eV/c] and charge `weight` [C]. `twin_particles()` makes one from the twin's
own generator (its source's `BUNCH`: the laser's spot and plateau, the Fermi-Dirac momenta), and `with_image()` gives
one the transverse profile of a laser image instead: a distgen `file2d` image (`image()`: a VCC camera's frame, two
header lines of each axis' full width and center) sampled pixel by pixel, scaled to an rms spot size. Emission time
and momenta are kept: photoemission's do not depend on where on the cathode the electron leaves.

Each code reads it: the twin (`twin.Twin`'s `cathode`) through `rftrack_bunch()`, OPAL (`lattices/opal/run_zone1.py`'s
`cathode=`) through `write_opal()`, Impact-T as the `ParticleGroup` itself (its `initial_particles`).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import numpy

# The speed of light [m/s].
C = 299792458.0
# The electron's charge [C].
E = 1.602176634e-19
# The electron's mass [MeV/c^2] (RF-Track's).
MASS_MEV = 0.51099895069
# What an image's axis units are in mm.
UNITS_MM = {"m": 1e3, "mm": 1.0, "um": 1e-3}


def image(path) -> dict:
    """The laser image of a distgen `file2d` file: two header lines (`x <width> <center> [<units>]`, then y) and the
    rows of pixels, the first the lowest y.

    Returns:
        dict: `image` (rows of y, columns of x, negatives as zero), `x_mm` and `y_mm` (each column's and row's center)

    Raises:
        ValueError: a header line is not of x or y, or its units are unknown
    """
    with open(path) as f:
        h = [f.readline().split() for _ in range(2)]
    res = {"image": numpy.clip(numpy.loadtxt(path, skiprows=2, ndmin=2), 0.0, None)}
    for (a, n), w in zip((("x", 1), ("y", 0)), h):
        u = w[3].strip("[]") if len(w) > 3 else "m"
        if w[0] != a or u not in UNITS_MM:
            raise ValueError(
                f"{path}: header {' '.join(w)!r} is not {a}'s width, center and units"
            )
        k = res["image"].shape[n]
        res[f"{a}_mm"] = (
            float(w[2]) + (numpy.arange(k) - (k - 1) / 2) * float(w[1]) / k
        ) * UNITS_MM[u]
    return res


def load(path):
    """The cathode file at `path` (`write()`'s) as a `beamphysics.ParticleGroup`."""
    import beamphysics

    return beamphysics.ParticleGroup(str(path))


def rftrack_bunch(particles, charge_nc: float | None = None, n: int | None = None):
    """`particles` (a cathode `ParticleGroup`) as RF-Track's cathode bunch: the twin's generator's form, each
    macroparticle at the cathode with its creation time; its first `n` (all by default), their charge scaled to
    `charge_nc` [nC] (theirs by default).

    Raises:
        ValueError: `particles` has fewer than `n`, or are not all at one z
    """
    import RF_Track as rft

    p = particles
    k = len(p) if n is None else n
    if k > len(p):
        raise ValueError(f"{k} macroparticles asked of a cathode file of {len(p)}")
    if numpy.ptp(p.z) > 0:
        raise ValueError("a cathode file's particles are all at the cathode, one z")
    w = p.weight[:k]
    if charge_nc is not None:
        w = w * (charge_nc * 1e-9 / w.sum())
    m = numpy.column_stack(
        [
            p.x[:k] * 1e3,
            p.px[:k] * 1e-6,
            p.y[:k] * 1e3,
            p.py[:k] * 1e-6,
            p.z[:k] * 1e3,
            p.pz[:k] * 1e-6,
            numpy.full(k, MASS_MEV),
            numpy.full(k, -1.0),
            w / E,
            p.t[:k] * C * 1e3,
        ]
    )
    return rft.Bunch6dT(m)


def twin_particles(n: int, charge_nc: float, path=None):
    """The twin's cathode bunch (its zone 1 source's generator, `BUNCH`, at its seed) of `n` macroparticles and
    `charge_nc` [nC] as a cathode `ParticleGroup`; `path` the twin's directory (`twin.twin_dir()`).
    """
    import sys

    import RF_Track as rft

    from awa_twin_apps import twin

    d = str(twin.twin_dir(path))
    if d not in sys.path:
        sys.path.insert(0, d)
    import zone_model

    s = zone_model._load_generated_module("zone1_source")
    s.BUNCH.np = n
    s.BUNCH.q_total_nc = charge_nc
    rft.rng_set_seed(s.BUNCH.random_seed)
    m = numpy.asarray(
        s.build_bunch().get_phase_space("%X %Px %Y %Py %Z %Pz %m %Q %N %t0")
    )
    return _particle_group(
        x=m[:, 0] * 1e-3,
        px=m[:, 1] * 1e6,
        y=m[:, 2] * 1e-3,
        py=m[:, 3] * 1e6,
        z=m[:, 4] * 1e-3,
        pz=m[:, 5] * 1e6,
        t=m[:, 9] * 1e-3 / C,
        weight=numpy.abs(m[:, 7] * m[:, 8]) * E,
    )


def with_image(particles, laser: dict, rms_mm: float | None = None, seed: int = 0):
    """`particles` with their transverse positions drawn from the laser image `laser` (`image()`'s): each pixel's
    share its intensity's, uniform within it, centered on the image's centroid, scaled so the spot's rms (the mean of x's
    and y's squares, rooted) is `rms_mm` [mm] (the image's own by default). Time, momenta and charge are kept.
    """
    img = laser["image"]
    w = img.ravel() / img.sum()
    rng = numpy.random.default_rng(seed)
    i = rng.choice(w.size, size=len(particles), p=w)
    r, c = numpy.unravel_index(i, img.shape)
    dx, dy = (numpy.abs(numpy.diff(laser[a][:2]))[0] for a in ("x_mm", "y_mm"))
    x = laser["x_mm"][c] + (rng.random(len(i)) - 0.5) * dx
    y = laser["y_mm"][r] + (rng.random(len(i)) - 0.5) * dy
    x, y = x - x.mean(), y - y.mean()
    if rms_mm is not None:
        f = rms_mm / numpy.sqrt((x.var() + y.var()) / 2)
        x, y = x * f, y * f
    p = particles.copy()
    p.x = x * 1e-3
    p.y = y * 1e-3
    return p


def write(particles, path) -> None:
    """`particles` (a cathode `ParticleGroup`) to the openPMD file `path` (`load()` reads it)."""
    particles.write(str(path))


def write_opal(particles, path) -> int:
    """`particles` as OPAL's emitted `FROMFILE` distribution (time in place of z, momenta as beta gamma) at `path`;
    returns how many."""
    particles.write_opal(str(path), dist_type="emitted")
    return len(particles)


def _particle_group(**data):
    import beamphysics

    n = len(data["x"])
    return beamphysics.ParticleGroup(
        data={**data, "status": numpy.ones(n), "species": "electron"}
    )
