"""RF-Track: the twin (`awa_twin_apps.twin`, our copy of AWA's RF-Track lattice), zone 1 and zone 2, from the cathode
file.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import time

import numpy

from awa_twin_apps.codes import beam, state as code_state

# The apertures' radius [mm]: wide, so no code clips the beam where another does not.
APERTURE_MM = 60.0
# The phase knobs of each klystron's linacs (the twin's `<linac>_phid`).
LINAC_PHASES = {
    "Gun": ["Gun_phid"],
    "K2": ["L1_phid", "L2_phid"],
    "K3": ["L3_phid", "L5_phid"],
    "K4": ["L4_phid", "L6_phid"],
}
# mm/c to s.
MM_C_S = 1e-3 / 299792458.0


def run(state: dict, cathode, out=None, threads: int = 14) -> beam.Result:
    """The twin at `state` from `cathode` (its particles, all of them) to YAG5."""
    t0 = time.time()
    t, v = twin(state, cathode, threads)
    t.run(v, "YAG5")
    s, env = {}, []
    for z, z0 in ((t._zone1, 0.0), (t._zone2, t.positions()["YAG4"])):
        bl = z.simulator.beamline
        for n, b in zip(t._zone_model.screen_names(bl), bl.get_bunch_at_screens()):
            if n in state["screens"]:
                s[n] = _particles(b)
        env.append(_envelope(bl, z0))
    e = {k: numpy.concatenate([x[k] for x in env]) for k in env[0]}
    g = t.space_charge.get("grid")
    return beam.Result(
        s,
        e,
        time.time() - t0,
        f"RF-Track (the twin), space charge {'x'.join(map(str, g))}",
    )


def twin(state: dict, cathode, threads: int = 14) -> tuple:
    """(the twin from `cathode` (its particles, all of them) on `threads`, its knobs' values for `state`)."""
    from awa_twin_apps import twin as awa_twin

    v = values(state)
    for k in v:
        awa_twin.KNOBS.setdefault(k, (k, "deg", "from the autophased phase"))
    return (
        awa_twin.Twin(
            code_state.TWIN_DIR,
            state["particles"],
            threads,
            APERTURE_MM,
            cathode=str(cathode),
        ),
        v,
    )


def values(state: dict) -> dict:
    """The twin's knobs for `state`: the solenoids' currents, the phases off crest, the charge, linacs off, zone 2's
    quads (off unless `quads_k1` names them)."""
    v = {f"{k}_current": x for k, x in state["solenoids_a"].items()}
    v["charge_pC"] = state["charge_pc"]
    for k, x in state["lags_deg"].items():
        if x:
            v.update({p: x for p in LINAC_PHASES[k]})
    v.update({f"{n}_P_actual": 0.0 for n in state["linacs_off"]})
    v.update(
        {f"DQ{i}_K1": float(state["quads_k1"].get(f"DQ{i}", 0.0)) for i in range(1, 11)}
    )
    return v


def _envelope(beamline, z0: float) -> dict:
    """{z_m, rms_x_mm, rms_y_mm, energy_mev} along `beamline` (a Volume's or a Lattice's transport table), from `z0`:
    a Volume's S is in mm, a Lattice's in m."""
    import RF_Track as rft

    v = isinstance(beamline, rft.Volume)
    a = numpy.asarray(
        beamline.get_transport_table(
            "%mean_S %sigma_X %sigma_Y %mean_K" if v else "%S %sigma_x %sigma_y %mean_K"
        )
    )
    return {
        "z_m": a[:, 0] * (1e-3 if v else 1.0) + z0,
        "rms_x_mm": a[:, 1],
        "rms_y_mm": a[:, 2],
        "energy_mev": a[:, 3],
    }


def _particles(b) -> beam.Particles:
    """An RF-Track bunch's good particles as `beam.Particles`."""
    import RF_Track as rft

    q = (
        "%X %Px %Y %Py %Pz %t"
        if isinstance(b, rft.Bunch6dT)
        else "%x %Px %y %Py %Pz %t"
    )
    a = numpy.asarray(b.get_phase_space(q)).reshape(-1, 6)
    m = beam.M_E_MEV
    return beam.Particles(
        x=a[:, 0] * 1e-3,
        y=a[:, 2] * 1e-3,
        px=a[:, 1] / m,
        py=a[:, 3] / m,
        pz=a[:, 4] / m,
        t=a[:, 5] * MM_C_S,
    )
