import copy
from pathlib import Path

import numpy as np
import RF_Track as rft

from rftrack_utils import preproc

# Path to field map directory
FIELD_MAPS_DIR = Path(__file__).resolve().parents[1] / "data" / "field_maps_1d"


def _field_map(name: str) -> str:
    """Absolute path (as str) to a field-map file under data/field_maps_1d/."""
    return str(FIELD_MAPS_DIR / name)


# ============================================================================
# Cathode-to-YAG1 - Volume (0-4 m)
# ============================================================================

CATHODE2YAG1_DEFAULTS = {  # <-- THE list of adjustable parameters
    # Solenoid currents [A]
    "DS1current": 550,
    "DS3current": 440,
    "DS4current": 1,
    # RF amplitudes [V/m]
    "gunAmp": 80e6,
    "L1Amp": 22e6,
    # RF phases [phi_deg, t0]
    "gunPhi": [0.0, np.nan],
    "L1Phi": [0.0, np.nan],
    # Misalignments [dx, dy, dz, rx, ry, rz] — one per element
    "gunmisal": np.zeros(6),
    "DS1misal": np.zeros(6),
    "DS3misal": np.zeros(6),
    "DS4misal": np.zeros(6),
    "L1misal": np.zeros(6),
    "YAG1misal": np.zeros(6),
}

# kind: "cavity" reads amp+phi | "solenoid" reads current/ref | "screen" reads size
# s=None for solenoids whose position comes from the field map itself.
CATHODE2YAG1_ELEMENTS = [
    dict(
        name="Gun",
        kind="cavity",
        s=0.000,
        fieldmap="rf_gunG4.dat",
        amp="gunAmp",
        phi="gunPhi",
        misal="gunmisal",
    ),
    dict(
        name="SolBF",
        kind="solenoid",
        s=0.000,
        fieldmap="sol_bucking-focusing_pm550A.dat",
        current="DS1current",
        ref=550,
        misal="DS1misal",
    ),
    dict(
        name="SolM",
        kind="solenoid",
        s=0.000,
        fieldmap="sol_matching_m440A.dat",
        current="DS3current",
        ref=440,
        misal="DS3misal",
    ),
    dict(
        name="L1",
        kind="cavity",
        s=1.180,
        fieldmap="linac.dat",
        amp="L1Amp",
        phi="L1Phi",
        misal="L1misal",
    ),
    dict(
        name="SolL1",
        kind="solenoid",
        s=2.044,
        fieldmap="sol_linacLB_500A.dat",
        current="DS4current",
        ref=500,
        misal="DS4misal",
    ),
    dict(name="YAG1", kind="screen", s=2.900, size=50.8, misal="YAG1misal"),
]


def cathode2YAG1_1d(params=None):
    """Build the cathode-to-YAG1 region (0-4 m) from CATHODE2YAG1_ELEMENTS."""
    d = copy.deepcopy(CATHODE2YAG1_DEFAULTS)

    if params:
        d.update(params)

    Rg = 15e-3
    region1 = rft.Volume()

    for e in CATHODE2YAG1_ELEMENTS:
        kind = e["kind"]
        if kind == "cavity":
            elem, s = preproc.init_cavSW_1D(
                _field_map(e["fieldmap"]),
                freq=1.3e9,
                maxEz=d[e["amp"]],
                phid=d[e["phi"]][0],
                t0=d[e["phi"]][1],
                rescale=True,
                position_shift=e["s"],
            )
        elif kind == "solenoid":
            kw = {} if e["s"] is None else {"position_shift": e["s"]}
            elem, s = preproc.init_solenoid_1D(
                _field_map(e["fieldmap"]),
                maxBz=d[e["current"]] / e["ref"] * 1e-4,
                rescale=False,
                **kw,
            )
        elif kind == "screen":
            elem = rft.Screen()
            elem.set_width(e["size"])
            elem.set_height(e["size"])
            s = e["s"]
        else:
            raise ValueError(f"{e['name']}: unknown element kind {kind!r}")

        elem.set_aperture(Rg, Rg, "circular")
        elem.set_name(e["name"])
        m = d.get(e["misal"], np.zeros(6))
        # add(elem, x, y, z, roll(z), pitch(x), yaw(y))
        region1.add(elem, m[0], m[1], s + m[2], m[5], m[3], m[4])

    region1.set_s0(0.0)  # entrance boundary
    region1.set_s1(4.0)  # exit boundary
    return region1
