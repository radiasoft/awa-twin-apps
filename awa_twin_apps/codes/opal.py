"""OPAL: zone 1 (the cathode to YAG4) at RF-Track's positions (`lattices/opal/zone1_rftrack.in`, `make_zone1.py`),
from the cathode file, with monitors at the screens and at the hybrids' handovers (`state["handover_m"]`).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import pathlib
import sys
import time

import h5py
import numpy

from awa_twin_apps.codes import beam, state as code_state

# The lattice's own screens (it ends at YAG4).
SCREENS = ("YAG1", "YAG2", "YAG3", "YAG4")
# The state's solenoids as the lattice's current parameters.
SOLENOIDS = {
    "SolBF": "i_bf",
    "SolM": "i_m",
    "SolL1": "i_sl1",
    "SolL2": "i_sl2",
    "SolL4": "i_sl4",
}
# The OPAL lattice's positions.
SOURCE = "rftrack"


def handover(out: pathlib.Path, name: str) -> beam.Particles:
    """The beam at the handover monitor `name` (of `state["handover_m"]`) of the run in `out`."""
    return read_monitor(pathlib.Path(out) / f"{name}.h5")


def read_monitor(path: pathlib.Path) -> beam.Particles:
    """An OPAL monitor file's particles (its last step)."""
    with h5py.File(path, "r") as f:
        g = f[sorted(f, key=lambda n: int(n.split("#")[1]))[-1]]
        return beam.Particles(
            **{k: g[k][:] for k in ("x", "y", "px", "py", "pz")}, t=g["time"][:]
        )


def run(state: dict, cathode, out, ranks: int = 14) -> beam.Result:
    """OPAL at `state` from `cathode` in `out` (made if need be) on `ranks` MPI ranks.

    Raises:
        subprocess.CalledProcessError: OPAL failed (`out`/opal.log says why)
    """
    run_zone1 = _run_zone1()
    t0 = time.time()
    out = pathlib.Path(out)
    lattice = run_zone1.lattice

    def _with_handovers(source, values):
        t = lattice(source, values)
        h = state["handover_m"]
        m = "".join(
            f'{n}: MONITOR, ORIGIN = {{0, 0, {z}}}, OUTFN = "{n}.h5";\n'
            for n, z in h.items()
        )
        t = t.replace("YAG1: MONITOR", m + "YAG1: MONITOR", 1)
        return t.replace(
            "Z1: Line = (GUN, SolBF, SolM, ",
            f"Z1: Line = (GUN, SolBF, SolM, {', '.join(h)}, ",
            1,
        )

    run_zone1.lattice = _with_handovers
    try:
        run_zone1.run(SOURCE, str(out), values(state, cathode), np=ranks)
    finally:
        run_zone1.lattice = lattice
    s = {n: read_monitor(out / f"{n}.h5") for n in SCREENS if n in state["screens"]}
    g = state["grid"]
    return beam.Result(
        s,
        _envelope(out / "z1.stat"),
        time.time() - t0,
        f"OPAL, space charge {g[0]}x{g[0]}x{g[1]}",
    )


def values(state: dict, cathode) -> dict:
    """The lattice's REAL parameters for `state`, and the cathode file."""
    v = {SOLENOIDS[k]: x for k, x in state["solenoids_a"].items()}
    v.update(
        gun_lag_deg=state["lags_deg"].get("Gun", 0.0),
        k2_lag_deg=state["lags_deg"].get("K2", 0.0),
        k3_lag_deg=state["lags_deg"].get("K3", 0.0),
        mx=state["grid"][0],
        mt=state["grid"][1],
        cathode=str(cathode),
        charge_C=state["charge_pc"] * 1e-12,
    )
    v.update(
        {f"l{i}_on": 0 if f"L{i}" in state["linacs_off"] else 1 for i in range(1, 7)}
    )
    return v


def _envelope(path: pathlib.Path) -> dict:
    """{z_m, rms_x_mm, rms_y_mm, energy_mev} of an OPAL .stat file (SDDS: its &column names, then the rows)."""
    lines = path.read_text().split("\n")
    names, block = [], None
    for l in lines:
        if l.startswith("&"):
            block = l.strip()
        elif block == "&column" and l.strip().startswith("name="):
            names.append(l.split("=")[1].rstrip(","))
    rows = []
    for l in lines:
        p = l.split()
        if len(p) == len(names):
            try:
                rows.append([float(x) for x in p])
            except ValueError:
                pass
    a = numpy.array(rows)
    c = {n: a[:, names.index(n)] for n in ("s", "rms_x", "rms_y", "energy")}
    return {
        "z_m": c["s"],
        "rms_x_mm": c["rms_x"] * 1e3,
        "rms_y_mm": c["rms_y"] * 1e3,
        "energy_mev": c["energy"],
    }


def _run_zone1():
    """lattices/opal/run_zone1.py, the lattice's runner."""
    d = str(code_state.LATTICES / "opal")
    if d not in sys.path:
        sys.path.insert(0, d)
    import run_zone1

    return run_zone1
