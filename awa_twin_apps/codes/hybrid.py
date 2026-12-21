"""The twin's beam at a handover (`state["handover_m"]` `after_solenoids`: `Twin.handover()`) carried on in Cheetah to
YAG4 and through zone 2 to YAG5 (`carry()`; `run()` from the cathode, for the lattice report), for the size fit (`fitting/sizes.py --code hybrid`); its linacs' and
solenoids' steps are the trims' centroid model's too (`fitting/trims.py`).

From the handover the lattice is: the solenoids' on-axis fields (`SOLENOID_MAPS`: what is left of SolBF's and SolM's,
the linac solenoids) sliced into hard-edged `Solenoid`s of `SOL_DZ`; the linacs on (L1-L6, less the state's `linacs_off`) tracked through
their field map (`_linac()`: its on-axis field and the paraxial fields off axis, in steps of `LINAC_DZ`, each particle
at its own time, the linac at its crest for the beam's centre, off it by the state's lags), as Cheetah's `Cavity`
(Rosenzweig-Serafini) left the beam 10-60% too large downstream (at 1 pC too: its focusing at 9-18 MeV, not the space
charge); space charge (`SpaceChargeKick`, `SC_GRID`) after every step of at most `SC_DZ`, in the linacs too; zone 2's
quads from the twin's layout, at the state's K1. The mechanical momenta
at the handover, where a solenoid's field may still be, are made canonical, as a hard-edged slice's coordinates are
between slices.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import functools
import time

import numpy

from awa_twin_apps.codes import beam, state as code_state

# The speed of light [m/s].
C = 299792458.0
# The linacs' frequency [Hz].
FREQ = 1300.000246545728e6
# RF-Track's sign of an x kick: its correctors move the beam to -x for a positive strength_x and to +y for a positive
# strength_y, the convention the twin's kicks (its `<trim>_strength_<plane>` knobs [T mm]) are in.
KICK_X_SIGN = -1.0
# The linacs, by the klystron whose lag they take (the state's `linacs_off` left out).
LINACS = {"L1": "K2", "L2": "K2", "L3": "K3", "L4": "K4", "L5": "K3", "L6": "K4"}
# The tracking step through a linac's map [m].
LINAC_DZ = 0.001
# Where `LINAC_MAP`'s field is centred [m from its start] (lattices/opal/make_zone1.py's): a linac's position is its
# field's centre, as the twin's.
LINAC_FIELD_CENTER = 0.600
# The linacs' map (lattices/opal/awa_fieldmaps_2D, OPAL's 2DDynamic: its on-axis Ez first).
LINAC_MAP = "driveLinac2D.T7"
# The map's peak on axis [MV/m] (OPAL's VOLT).
LINAC_MV_M = 22.0
# The electron's rest energy [eV] and mass [kg].
M_E_EV = beam.M_E_MEV * 1e6
M_E_KG = 9.1093837015e-31
# Zone 2's design momentum [MeV/c], as the twin's quads' K1 are given at.
P_DESIGN_MEV = 60.0
# Space charge: the longest step between kicks [m] in zone 1 and in zone 2, and the grid.
SC_DZ = 0.02
SC_DZ_ZONE2 = 0.2
SC_GRID = (32, 32, 32)
# The solenoids' maps (lattices/opal/awa_fieldmaps_2D): file, peak on axis [T] at the reference current [A], the
# state's current, where the map's z = 0 is (the element's position less the map's offset to it).
SOLENOID_MAPS = (
    ("GUNSOL_BF550A.T7", 0.1201813, 550.0, "SolBF", None, 0.0),
    ("GUNSOL_M440A.T7", 0.2860568, 440.0, "SolM", "SolM", 0.31),
    ("LINSOL_LB_500A.T7", 0.4458, 500.0, "SolL1", "SolL1", 0.5),
    ("LINSOL_500A.T7", 0.4881, 500.0, "SolL2", "SolL2", 0.5),
    ("LINSOL_500A.T7", 0.4881, 500.0, "SolL4", "SolL4", 0.5),
)
# The solenoid slices' length [m].
SOL_DZ = 0.005


def carry(
    state: dict, particles: beam.Particles, z: float, charge_pc: float
) -> beam.Result:
    """`particles` (of `charge_pc` [pC] in all), at `z` [m] from the cathode, carried on in Cheetah to YAG5 at
    `state`: the beam at the state's screens past `z`."""
    import cheetah
    import torch

    t0 = time.time()
    b = _from_particles(particles, charge_pc)
    k0 = _k(field(state, z), b)
    p = b.particles.clone()
    # canonical: the field's vector potential's part (k = B/(2 B rho)) of each particle's transverse momentum
    p[:, 1] = p[:, 1] + k0 * p[:, 2]
    p[:, 3] = p[:, 3] - k0 * p[:, 0]
    b = cheetah.ParticleBeam(
        particles=p,
        energy=b.energy,
        particle_charges=b.particle_charges,
        dtype=torch.float64,
    )
    env, scr = [], {}
    yag4 = code_state.positions()["YAG4"]
    for kind, a, e, x in elements(state, z):
        b = _drift(b, a - z, SC_DZ if a <= yag4 else SC_DZ_ZONE2)
        z = a
        env.append(_point(z, b))
        if kind == "screen":
            scr[x] = beam.from_particle_group(b.to_openpmd_particlegroup())
            continue
        b = _linac(b, *x) if kind == "cavity" else _element(kind, e - a, x, b)
        z = e
        env.append(_point(z, b))
    e = {
        k: numpy.array([q[i] for q in env])
        for i, k in enumerate(("z_m", "rms_x_mm", "rms_y_mm", "energy_mev"))
    }
    return beam.Result(
        scr, e, time.time() - t0, "Cheetah, space charge " + "x".join(map(str, SC_GRID))
    )


def elements(state: dict, z_start: float) -> list:
    """The lattice from `z_start` to YAG5: (kind, z_start, z_end, parameter) in order; kinds `sol` (its field [T]),
    `cavity` (its field map's extent; its phase from crest [deg] and the kicks in its map: (lag, ((z from the map's
    start, (x, y)), ...))), `screen` (its name), `quad` (its K1 [1/m^2] at `P_DESIGN_MEV`, its length and its offset
    [mm]: (k1, l, (x, y)), the offset the state's `quad_offsets_mm`, else 0), `kick` (a trim's kick [T mm] (x, y), the
    twin's knobs' convention, at its center: the state's `trims_t_mm`, if any; one in a linac's map is its `cavity`'s,
    applied where it is, as the twin's)."""
    p = code_state.positions()
    two = _layout()
    kicks = [
        ("kick", z, z, tuple(k))
        for n, z in two["trims"]
        if (k := state.get("trims_t_mm", {}).get(n)) and any(k) and z > z_start
    ]
    cav = []
    for n, k in LINACS.items():
        if n in state["linacs_off"]:
            continue
        a = p[n] - LINAC_FIELD_CENTER
        if a >= z_start:
            # its map's extent, the stretch `_linac()` tracks through
            e = a + _linac_map()[0][-1]
            i = [x for x in kicks if a <= x[1] < e]
            kicks = [x for x in kicks if x not in i]
            cav.append(
                (
                    "cavity",
                    a,
                    e,
                    (
                        state["lags_deg"].get(k, 0.0),
                        tuple((x[1] - a, x[3]) for x in i),
                    ),
                )
            )
    scr = [
        ("screen", z, z, n)
        for n, z in {
            **{s: p[s] for s in p if s.startswith("YAG")},
            **two["screens"],
        }.items()
        if n in state["screens"] and z > z_start
    ]
    o = state.get("quad_offsets_mm", {})
    quads = [
        ("quad", z, z + l, (state["quads_k1"].get(n, 0.0), l, tuple(o.get(n, (0, 0)))))
        for n, z, l in two["quads"]
    ]
    out = list(cav) + scr + kicks + [q for q in quads if q[3][0]]
    z, end = z_start, p["YAG4"]
    while z < end - 1e-9:
        c = [x for x in cav if x[1] <= z + 1e-9 < x[2]]
        if c:
            z = c[0][2]
            continue
        n = min([x[1] for x in cav if x[1] > z + 1e-9] + [end])
        dz = min(SOL_DZ, n - z)
        b = field(state, z + dz / 2)
        if abs(b) > 1e-7:
            out.append(("sol", z, z + dz, b))
        z += dz
    return sorted(out, key=lambda e: (e[1], e[0] != "screen"))


def field(state: dict, z: float) -> float:
    """The solenoids' on-axis Bz [T] at `z` [m] at the state's currents."""
    return float(
        sum(
            numpy.interp(z, zz, b * state["solenoids_a"][n], 0.0, 0.0)
            for zz, b, n in _maps()
        )
    )


def half_drift(x, y, t, px, py, pz, dz: float):
    """Half a step `dz` of free flight: positions and times."""
    import torch

    g = torch.sqrt(1 + px**2 + py**2 + pz**2)
    h = dz / 2
    return x + px / pz * h, y + py / pz * h, t + h * g / (pz * C)


def linac_crest(pz: float) -> float:
    """The phase [rad] at which one particle on axis at `pz` [beta gamma], entering the map at t = 0, gains the most
    energy (`linac_pz()`, all of a search's phases at once)."""
    g = numpy.deg2rad(numpy.arange(0, 360, 10.0))
    best = g[numpy.argmax(linac_pz(pz, g))]
    for s in (2.0, 0.5, 0.1):
        c = best + numpy.deg2rad(numpy.arange(-5, 6) * s)
        best = c[numpy.argmax(linac_pz(pz, c))]
    return float(best)


@functools.cache
def linac_curvature(dz: float | None = None) -> tuple:
    """(d2Ez/dz2 [V/m^3], d3Ez/dz3 [V/m^4]) on axis at each step's middle through `LINAC_MAP` at `dz` (default
    `LINAC_DZ`), at `linac_steps()`' steps: the fields' third order off axis (`linac_kick()`).
    """
    zz, _, _, d2, d3 = _linac_map()
    n = int(round(zz[-1] / (dz or LINAC_DZ)))
    m = (numpy.arange(n) + 0.5) * float(zz[-1] / n)
    s = LINAC_MV_M * 1e6
    return (
        tuple(float(v) for v in numpy.interp(m, zz, d2) * s),
        tuple(float(v) for v in numpy.interp(m, zz, d3) * s),
    )


def linac_kick(x, y, px, py, pz, t, ez, dez, dz: float, phi, d2ez=None, d3ez=None):
    """The momenta [beta gamma] after the linac's fields (`ez` [V/m] on axis and its derivatives `dez` [V/m^2] and
    `d2ez`, `d3ez` (`linac_curvature()`) at the step's middle) act over `dz`, at phase `phi`. Off axis the fields are
    the on-axis field e's expansion in r, to third order with `d2ez` and `d3ez`, the first without (the trims'
    centroids, `fitting.trims`: Ez = e, Er = -(r/2) e1, B_theta = (w/c^2)(r/2) e): with K = w/c,
    Ez = e - (r^2/4)(e2 + K^2 e), Er = -(r/2) e1 + (r^3/16)(e3 + K^2 e1) in phase with it, and
    B_theta = (w/c^2)((r/2) e - (r^3/16)(e2 + K^2 e)) a quarter period out (e1-e3 its derivatives in z). The third
    order is within 0.1% of the map's 2D field's peak at 15 mm off axis, where the first misses by 1.5%.
    """
    import torch

    w = 2 * numpy.pi * FREQ
    th = w * t + phi
    g = torch.sqrt(1 + px**2 + py**2 + pz**2)
    vz = C * pz / g
    dt = dz / vz
    # q/(m c) for an electron, per V/m and per second: d(beta gamma)/dt = (q/(m c)) E
    k = -1.602176634e-19 / (M_E_KG * C)
    c, s = torch.cos(th), torch.sin(th)
    if d2ez is None:
        f = -0.5 * dez * c + vz / (2 * C**2) * w * ez * s
        return px + k * x * f * dt, py + k * y * f * dt, pz + k * ez * c * dt
    r2 = x**2 + y**2
    a = (w / C) ** 2
    # the transverse force over r
    f = (-0.5 * dez + r2 / 16 * (d3ez + a * dez)) * c + vz / C**2 * w * (
        0.5 * ez - r2 / 16 * (d2ez + a * ez)
    ) * s
    return (
        px + k * x * f * dt,
        py + k * y * f * dt,
        pz + k * (ez - r2 / 4 * (d2ez + a * ez)) * c * dt,
    )


def linac_pz(pz: float, phi):
    """The pz [beta gamma] of one particle on axis at `pz`, entering the map at t = 0, after the linac at phase `phi`
    [rad]: a float, or an array of phases (one particle each) for an array of pz."""
    import torch

    dz, ez, dez = linac_steps()
    f = torch.as_tensor(numpy.atleast_1d(phi), dtype=torch.float64)
    z = torch.zeros_like(f)
    x, y, px, py, p, t = z, z, z, z, z + pz, z
    with torch.no_grad():
        for i in range(len(ez)):
            x, y, t = half_drift(x, y, t, px, py, p, dz)
            px, py, p = linac_kick(x, y, px, py, p, t, ez[i], dez[i], dz, f)
            x, y, t = half_drift(x, y, t, px, py, p, dz)
    return float(p[0]) if numpy.ndim(phi) == 0 else p.numpy()


@functools.cache
def linac_steps(dz: float | None = None) -> tuple:
    """(the step [m], Ez [V/m] and dEz/dz [V/m^2] on axis at each step's middle) through `LINAC_MAP` at `dz` (default
    `LINAC_DZ`)."""
    zz, e, de, _, _ = _linac_map()
    n = int(round(zz[-1] / (dz or LINAC_DZ)))
    dz = float(zz[-1] / n)
    m = (numpy.arange(n) + 0.5) * dz
    s = LINAC_MV_M * 1e6
    return (
        dz,
        tuple(float(v) for v in numpy.interp(m, zz, e) * s),
        tuple(float(v) for v in numpy.interp(m, zz, de) * s),
    )


def run(state: dict, cathode, threads: int = 14) -> beam.Result:
    """The twin (`codes.rftrack`'s) from `cathode` to the state's `after_solenoids` handover, carried on in Cheetah to
    YAG5 (`carry()`), as the size fit runs it; its envelope the twin's to the handover, then Cheetah's.
    """
    from awa_twin_apps.codes import rftrack

    t0 = time.time()
    z = float(state["handover_m"]["after_solenoids"])
    t, v = rftrack.twin(state, cathode, threads)
    p, q = t.handover(v, z)
    # POSIT: Twin.handover() leaves zone 1's tracking stopped at `z`, its transport table up to there
    e0 = rftrack._envelope(t._zone1.simulator.beamline, 0.0)
    r = carry(state, p, z, q)
    k = e0["z_m"] < z
    return beam.Result(
        r.screens,
        {n: numpy.concatenate([e0[n][k], r.envelope[n]]) for n in r.envelope},
        time.time() - t0,
        f"RF-Track to {z} m, then Cheetah, space charge " + "x".join(map(str, SC_GRID)),
    )


def _drift(b, length: float, dz: float):
    """A drift of `length` [m] with a space-charge kick every `dz` at most."""
    import cheetah
    import torch

    if length <= 1e-12:
        return b
    n = max(1, int(numpy.ceil(length / dz)))
    for _ in range(n):
        b = cheetah.Drift(
            length=torch.tensor(length / n, dtype=torch.float64), dtype=torch.float64
        ).track(b)
        b = _sc(b, length / n)
    return b


def _element(kind: str, length: float, x, b):
    """`b` through a quad, a solenoid slice of `length` or a trim's kick, parameter `x` (`elements()`'s)."""
    import cheetah
    import torch

    f = torch.float64
    if kind == "kick":
        # the kick in beta gamma, B L [T m] c / (m c^2 / e), over the beam's reference beta gamma (Cheetah's px, py)
        g = float(b.energy) / M_E_EV
        u = 1e-3 * C / M_E_EV / float(numpy.sqrt(g**2 - 1))
        p = b.particles.clone()
        p[..., 1] = p[..., 1] + KICK_X_SIGN * x[0] * u
        p[..., 3] = p[..., 3] + x[1] * u
        return cheetah.ParticleBeam(
            particles=p,
            energy=b.energy,
            particle_charges=b.particle_charges,
            dtype=f,
        )
    if kind == "quad":
        pm = float(numpy.sqrt(float(b.energy) ** 2 - M_E_EV**2)) / 1e6
        b = cheetah.Quadrupole(
            length=torch.tensor(length, dtype=f),
            k1=torch.tensor(x[0] * P_DESIGN_MEV / pm, dtype=f),
            misalignment=torch.tensor(x[2], dtype=f) * 1e-3,
            dtype=f,
        ).track(b)
        return _sc(b, length)
    b = cheetah.Solenoid(
        length=torch.tensor(length, dtype=f), k=torch.tensor(_k(x, b), dtype=f), dtype=f
    ).track(b)
    return _sc(b, length)


def _from_particles(p: beam.Particles, charge_pc: float):
    """A code's particles at a plane (each with its time there) as a Cheetah beam: z from each particle's
    time behind the mean, SI momenta."""
    import cheetah
    import torch

    pp = numpy.sqrt(p.px**2 + p.py**2 + p.pz**2)
    beta = (pp / numpy.sqrt(1 + pp**2)).mean()
    si = M_E_KG * C
    xp = numpy.stack(
        [
            p.x,
            p.px * si,
            p.y,
            p.py * si,
            -(p.t - p.t.mean()) * beta * C,
            p.pz * si,
            numpy.ones(len(pp)),
        ],
        axis=1,
    )
    p0 = pp.mean() * M_E_EV
    return cheetah.ParticleBeam.from_xyz_pxpypz(
        torch.tensor(xp, dtype=torch.float64),
        energy=torch.tensor(numpy.hypot(p0, M_E_EV), dtype=torch.float64),
        particle_charges=torch.full(
            (len(pp),), charge_pc * 1e-12 / len(pp), dtype=torch.float64
        ),
        dtype=torch.float64,
    )


def _from_track(x, y, px, py, pz, t, charges):
    """The tracker's particles (momenta [beta gamma], times [s]) as a Cheetah beam at their mean momentum: z from each
    one's time behind the mean."""
    import cheetah
    import torch

    pp = torch.sqrt(px**2 + py**2 + pz**2)
    beta = (pp / torch.sqrt(1 + pp**2)).mean()
    si = M_E_KG * C
    xp = torch.stack(
        [
            x,
            px * si,
            y,
            py * si,
            -(t - t.mean()) * beta * C,
            pz * si,
            torch.ones_like(x),
        ],
        dim=1,
    )
    p0 = pp.mean() * M_E_EV
    return cheetah.ParticleBeam.from_xyz_pxpypz(
        xp,
        energy=torch.sqrt(p0**2 + M_E_EV**2),
        particle_charges=charges,
        dtype=torch.float64,
    )


def _k(b: float, beam_) -> float:
    """Cheetah's solenoid strength B/(2 B rho) [1/m] at the beam's reference momentum."""
    p = float(numpy.sqrt(float(beam_.energy) ** 2 - M_E_EV**2))
    return b / (2 * p / C)


@functools.cache
def _layout() -> dict:
    """Zone 2's screens {name: z} and quads [(name, z start, length)], and the trims of both zones [(name, z of its
    center)], from the twin's layout (`layout.elements()`)."""
    from awa_twin_apps import layout

    e = layout.elements(code_state.TWIN_DIR)
    two = [x for x in e if x["zone"] == 2]
    return {
        "screens": {x["name"]: x["z_m"] for x in two if x["kind"] == "screen"},
        "quads": [
            (x["name"], x["z_m"], x["width_m"])
            for x in two
            if x["kind"] == "quadrupole"
        ],
        "trims": [
            (x["name"], x["z_m"] + x["width_m"] / 2)
            for x in e
            if x["kind"] == "corrector"
        ],
    }


def _linac(b, lag_deg, kicks=()):
    """The Cheetah beam `b` (at the linac map's start) through a linac at `lag_deg` (a float, or a torch tensor to
    differentiate by) from its crest, to the map's end, with `kicks` in it (((z from the map's start [m], (x, y) [T mm],
    the twin's knobs' convention), ...): each at the middle of its step); in torch, so gradients pass through it.

    Each particle is stepped through the map at its own time t: half a drift, the kick of the fields at the step's
    middle, half a drift. On axis Ez = E0 e(z) cos(w t + phi); off it, to first order in r, Er = -(r/2) dEz/dz and
    B_theta = (r/2c^2) dEz/dt, so the transverse force is q x [-(1/2) E0 e' cos + (vz/2c^2) w E0 e sin] (y alike). The
    phase phi is where the beam's centre (one particle on axis at its mean momentum) gains the most energy (found
    without gradients: a reference), plus the lag. Space charge every `SC_DZ`, through Cheetah (the particles handed
    to it and back, `_to_track()`, `_from_track()`)."""
    import torch

    dz, ez, dez = linac_steps()
    d2, d3 = linac_curvature()
    x, y, px, py, pz, t = _to_track(b)
    q = b.particle_charges
    with torch.no_grad():
        crest = linac_crest(float(pz.mean()))
    phi = crest + torch.deg2rad(torch.as_tensor(lag_deg, dtype=torch.float64))
    every = max(1, int(round(SC_DZ / dz)))
    n = len(ez)
    # each kick in beta gamma, B L [T m] c / (m c^2 / e), by its step
    u = 1e-3 * C / M_E_EV
    k = {}
    for z, (kx, ky) in kicks:
        s = min(n - 1, int(z / dz))
        k[s] = (
            k.get(s, (0, 0))[0] + KICK_X_SIGN * kx * u,
            k.get(s, (0, 0))[1] + ky * u,
        )
    for i in range(n):
        x, y, t = half_drift(x, y, t, px, py, pz, dz)
        px, py, pz = linac_kick(
            x, y, px, py, pz, t, ez[i], dez[i], dz, phi, d2[i], d3[i]
        )
        if i in k:
            px, py = px + k[i][0], py + k[i][1]
        x, y, t = half_drift(x, y, t, px, py, pz, dz)
        if (i + 1) % every == 0 or i == n - 1:
            c = _sc(
                _from_track(x, y, px, py, pz, t, q), dz * ((i + 1) % every or every)
            )
            # Cheetah's times are from the bunch's centre: the linac's phase needs the clock it was on
            t0 = t.mean()
            x, y, px, py, pz, t = _to_track(c)
            t = t + t0
    return _from_track(x, y, px, py, pz, t, q)


@functools.cache
def _linac_map() -> tuple:
    """(z [m] from the map's start, Ez on axis over its peak, its first three derivatives [1/m, 1/m^2, 1/m^3]) of
    `LINAC_MAP`."""
    f = code_state.LATTICES / "opal" / "awa_fieldmaps_2D" / LINAC_MAP
    l = f.read_text().splitlines()
    g = l[1].split()
    n = int(g[2]) + 1
    ez = numpy.array([float(r.split()[0]) for r in l[4 : 4 + n]])
    zz = numpy.linspace(float(g[0]), float(g[1]), n) / 100
    e = ez / abs(ez).max()
    d = [e]
    for _ in range(3):
        d.append(numpy.gradient(d[-1], zz))
    return (zz, *d)


@functools.cache
def _maps() -> list:
    """Each solenoid's on-axis field per ampere: (z [m], Bz [T/A], its state name)."""
    p = code_state.positions()
    res = []
    for f, peak, ref, n, at, offset in SOLENOID_MAPS:
        l = (
            (code_state.LATTICES / "opal" / "awa_fieldmaps_2D" / f)
            .read_bytes()
            .decode()
            .splitlines()
        )
        r, g = l[1].split(), l[2].split()
        d = numpy.array(
            [[float(x) for x in t.split()] for t in l[3:] if t.strip()]
        ).reshape(-1, int(r[2]) + 1, 2)
        b = d[:, 0, 1]
        z0 = 0.0 if at is None else p[at] - offset
        zz = numpy.linspace(float(g[0]), float(g[1]), int(g[2]) + 1) / 100 + z0
        res.append((zz, b / abs(b).max() * peak / ref, n))
    return res


def _point(z: float, b) -> tuple:
    """(z, rms x, rms y [mm], mean kinetic energy [MeV]) of the beam `b` at `z`."""
    return (
        z,
        float(b.sigma_x) * 1e3,
        float(b.sigma_y) * 1e3,
        (float(b.energy) - M_E_EV) / 1e6,
    )


def _sc(b, length: float):
    """The Cheetah beam `b` after `length` [m] of its space charge (`SC_GRID`), centred on the grid for it: Cheetah's
    `SpaceChargeKick` puts its grid at 3 sigma about 0, not about the beam's centre, so a beam steered further off axis
    than that (a trim scan's 10-20 mm, a 2-3 mm beam) falls outside it and has no space charge (the beam a third the
    size at YAG4)."""
    import cheetah
    import torch

    if length <= 1e-12:
        return b
    p = b.particles.clone()
    # x, y, tau
    i = [0, 2, 4]
    m = p[:, i].mean(dim=0)
    p[:, i] = p[:, i] - m
    s = cheetah.SpaceChargeKick(
        effect_length=torch.tensor(length, dtype=torch.float64),
        grid_shape=SC_GRID,
        dtype=torch.float64,
    ).track(
        cheetah.ParticleBeam(
            particles=p,
            energy=b.energy,
            particle_charges=b.particle_charges,
            survival_probabilities=b.survival_probabilities,
            dtype=torch.float64,
        )
    )
    p = s.particles.clone()
    p[:, i] = p[:, i] + m
    return cheetah.ParticleBeam(
        particles=p,
        energy=s.energy,
        particle_charges=s.particle_charges,
        survival_probabilities=s.survival_probabilities,
        dtype=torch.float64,
    )


def _to_track(b) -> tuple:
    """A Cheetah beam's particles as the tracker's: x, y [m], px, py, pz [beta gamma], t [s] from the bunch's centre
    (Cheetah's `to_xyz_pxpypz()`: torch, so gradients pass)."""
    xp = b.to_xyz_pxpypz()
    si = M_E_KG * C
    pz = xp[:, 5] / si
    g = (1 + (xp[:, 1] / si) ** 2 + (xp[:, 3] / si) ** 2 + pz**2).sqrt()
    return (
        xp[:, 0],
        xp[:, 2],
        xp[:, 1] / si,
        xp[:, 3] / si,
        pz,
        -xp[:, 4] / (C * pz.mean() / g.mean()),
    )
