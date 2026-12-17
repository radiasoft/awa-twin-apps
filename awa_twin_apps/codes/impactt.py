"""Impact-T: zone 1 (the cathode to YAG4) at RF-Track's positions (`lattices/impactt/zone1/ImpactT_rftrack.in`,
`make_zone1.py`), from the cathode file, through lume-impact. Each cavity is autophased in order (a single particle,
for the most energy), then set off its crest by the state's lag.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import time

import numpy

from awa_twin_apps.codes import beam, state as code_state

# The cavities of the input, in beam order, and the klystron each one's lag is of.
CAVITIES = {"GUN": "Gun", "L1": "K2", "L2": "K2", "L3": "K3", "L5": "K3"}
# The input's directory, its maps (1T*.T7) beside it.
DIR = code_state.LATTICES / "impactt" / "zone1"
# Steps over which the cathode's particles are emitted.
EMISSION_STEPS = 300
# The input's screens.
SCREENS = ("YAG1", "YAG2", "YAG3", "YAG4")
# The input's solenoids: the state's name, and the current [A] the input's field is for (make_zone1.CURRENTS).
SOLENOIDS = {
    "SOLBF": ("SolBF", 551.9),
    "SOLM": ("SolM", 399.3),
    "SOLL1": ("SolL1", 3.61),
    "SOLL2": ("SolL2", 1.2),
    "SOLL4": ("SolL4", 1.0),
}


def run(state: dict, cathode, out, ranks: int = 14) -> beam.Result:
    """Impact-T at `state` from `cathode` in `out` (made if need be, emptied) on `ranks` MPI ranks.

    Raises:
        ValueError: `state` switches off a linac the input has (it has only L1, L2, L3, L5, the 2026-11-19 linacs)
    """
    from awa_twin_apps import laser

    on = {"L1", "L2", "L3", "L5"} & set(state["linacs_off"])
    if on or set(state["linacs_off"]) != {"L4", "L6"}:
        raise ValueError(
            f"the Impact-T input has L1, L2, L3, L5 on and L4, L6 off; the state has {state['linacs_off']} off"
        )
    t0 = time.time()
    out = pathlib.Path(out)
    crest = _crests(state, out / "autophase")
    i = _impact(state, out / "run")
    for e, c in crest.items():
        i.ele[e]["theta0_deg"] = c + state["lags_deg"].get(CAVITIES[e], 0.0)
    i.initial_particles = laser.load(cathode)
    i.numprocs = ranks
    i.run()
    # Impact-T's screens hold the bunch at one time (each particle at its own z); the others' at one z (each at its own
    # time), which `codes.hybrid` takes the bunch's length from: drifted to the screen's mean z, as theirs
    s = {}
    for n in SCREENS:
        if n in state["screens"]:
            p = i.particles[n].copy()
            p.drift_to_z()
            s[n] = beam.from_particle_group(p)
    st = i.output["stats"]
    env = {
        "z_m": numpy.asarray(st["mean_z"]),
        "rms_x_mm": numpy.asarray(st["sigma_x"]) * 1e3,
        "rms_y_mm": numpy.asarray(st["sigma_y"]) * 1e3,
        "energy_mev": numpy.asarray(st["mean_kinetic_energy"]) / 1e6,
    }
    h = i.header
    return beam.Result(
        s,
        env,
        time.time() - t0,
        f"Impact-T, space charge {h['Nx']}x{h['Ny']}x{h['Nz']}, crests "
        + ", ".join(f"{e} {float(c):.1f}" for e, c in crest.items())
        + " deg",
    )


def _crests(state: dict, out: pathlib.Path) -> dict:
    """Each cavity's crest [deg], in beam order, each found with the ones before it on theirs."""
    from beamphysics import single_particle
    from impact.autophase import autophase

    i = _impact(state, out)
    i.numprocs = 1
    res = {}
    for e in CAVITIES:
        res[e] = autophase(
            i,
            ele_name=e,
            metric="mean_energy",
            maximize=True,
            initial_particles=single_particle(pz=1e-15, z=1e-15),
        )
        i.ele[e]["theta0_deg"] = res[e]
    return res


def _impact(state: dict, out: pathlib.Path):
    """The input in `out` (emptied), its maps beside it, the state's solenoid currents."""
    from impact import Impact

    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    if not any(f.endswith(".T7") for f in os.listdir(DIR)):
        # the maps are made from OPAL's, not kept (`make_zone1.py`)
        subprocess.run(
            [sys.executable, str(DIR / "make_zone1.py"), "rftrack"],
            check=True,
            capture_output=True,
        )
    for f in os.listdir(DIR):
        if f.endswith(".T7"):
            shutil.copy(DIR / f, out)
    i = Impact(
        str(DIR / "ImpactT_rftrack.in"),
        workdir=str(out),
        use_temp_dir=False,
        verbose=False,
    )
    i.header["Nemission"] = EMISSION_STEPS
    i.cathode_start = True
    for e, (n, a) in SOLENOIDS.items():
        i.ele[e]["b_field"] *= state["solenoids_a"][n] / a
    return i
