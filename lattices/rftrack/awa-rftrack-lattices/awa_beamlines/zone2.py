import copy
from pathlib import Path

import numpy as np
import RF_Track as rft

from rftrack_utils import preproc

# Path to field map directory
FIELD_MAPS_DIR = Path(__file__).resolve().parents[1] / "data" / "field_maps_1d"


# ============================================================================
# Zone 2 — Lattice (11.4-15.0 m)
# ============================================================================

ZONE2_DEFAULTS = {
    # Quadrupole focusing strengths [1/m^2]
    "DQ1_k1": 0.0,
    "DQ2_k1": 0.0,
    "DQ3_k1": 0.0,
    "DQ4_k1": 0.0,
    "DQ5_k1": 0.0,
    "DQ6_k1": 0.0,
    "DQ7_k1": 0.0,
    "DQ8_k1": 0.0,
    "DQ9_k1": 0.0,
    "DQ10_k1": 0.0,
    # Integrated corrector strengths [T.mm] — [vertical, horizontal]
    "DT8_V": 0.0,
    "DT8_H": 0.0,
    "DT9_V": 0.0,
    "DT9_H": 0.0,
    "DT10_V": 0.0,
    "DT10_H": 0.0,
    "DT12_V": 0.0,
    "DT12_H": 0.0,
    "ET2_V": 0.0,
    "ET2_H": 0.0,
    # Misalignments [dx, dy, dz, rz, ry, rx] — one per element
    "DQ1misal": np.zeros(6),
    "DQ2misal": np.zeros(6),
    "DQ3misal": np.zeros(6),
    "DQ4misal": np.zeros(6),
    "DQ5misal": np.zeros(6),
    "DQ6misal": np.zeros(6),
    "DQ7misal": np.zeros(6),
    "DQ8misal": np.zeros(6),
    "DQ9misal": np.zeros(6),
    "DQ10misal": np.zeros(6),
    "DT8misal": np.zeros(6),
    "DT9misal": np.zeros(6),
    "DT10misal": np.zeros(6),
    "DT12misal": np.zeros(6),
    "ET2misal": np.zeros(6),
    "YAG5misal": np.zeros(6),
    "YAG7misal": np.zeros(6),
}

# kind: "drift" reads length | "quadrupole" reads length+k1 (P_Q=nan, set at
# autophase) | "corrector" reads length+V+H | "screen" reads size.
# Drift lengths: L = s2 - s1 - l2/2 - l1/2 (gap between element bodies).
ZONE2_ELEMENTS = [
    dict(name="D_YAG4_DT8", kind="drift", length=0.555448),
    dict(
        name="DT8",
        kind="corrector",
        length=0.085852,
        V="DT8_V",
        H="DT8_H",
        misal="DT8misal",
    ),
    dict(name="D_DT8_DQ1", kind="drift", length=0.147574),
    dict(name="DQ1", kind="quadrupole", length=0.1016, k1="DQ1_k1", misal="DQ1misal"),
    dict(name="D_DQ1_DQ2", kind="drift", length=0.143),
    dict(name="DQ2", kind="quadrupole", length=0.1016, k1="DQ2_k1", misal="DQ2misal"),
    dict(name="D_DQ2_DQ3", kind="drift", length=0.2824),
    dict(name="DQ3", kind="quadrupole", length=0.1016, k1="DQ3_k1", misal="DQ3misal"),
    dict(name="D_DQ3_DT9", kind="drift", length=0.134974),
    dict(
        name="DT9",
        kind="corrector",
        length=0.085852,
        V="DT9_V",
        H="DT9_H",
        misal="DT9misal",
    ),
    dict(name="D_DT9_DT10", kind="drift", length=0.142748),
    dict(
        name="DT10",
        kind="corrector",
        length=0.085852,
        V="DT10_V",
        H="DT10_H",
        misal="DT10misal",
    ),
    dict(name="D_DT10_DQ4", kind="drift", length=0.123773),
    dict(name="DQ4", kind="quadrupole", length=0.168402, k1="DQ4_k1", misal="DQ4misal"),
    dict(name="D_DQ4_DQ5", kind="drift", length=0.094998),
    dict(name="DQ5", kind="quadrupole", length=0.168402, k1="DQ5_k1", misal="DQ5misal"),
    dict(name="D_DQ5_DQ6", kind="drift", length=0.085598),
    dict(name="DQ6", kind="quadrupole", length=0.168402, k1="DQ6_k1", misal="DQ6misal"),
    dict(name="D_DQ6_DQ7", kind="drift", length=0.104698),
    dict(name="DQ7", kind="quadrupole", length=0.168402, k1="DQ7_k1", misal="DQ7misal"),
    dict(name="D_DQ7_DT12", kind="drift", length=1.638073),
    dict(
        name="DT12",
        kind="corrector",
        length=0.085852,
        V="DT12_V",
        H="DT12_H",
        misal="DT12misal",
    ),
    dict(name="D_DT12_YAG5", kind="drift", length=0.293674),
    dict(name="YAG5", kind="screen", size=44.0, misal="YAG5misal"),
    dict(name="D_YAG5_DQ8", kind="drift", length=0.1841),
    dict(name="DQ8", kind="quadrupole", length=0.0762, k1="DQ8_k1", misal="DQ8misal"),
    dict(name="D_DQ8_DQ9", kind="drift", length=0.2731),
    dict(name="DQ9", kind="quadrupole", length=0.0762, k1="DQ9_k1", misal="DQ9misal"),
    dict(name="D_DQ9_ET2", kind="drift", length=0.071374),
    dict(
        name="ET2",
        kind="corrector",
        length=0.085852,
        V="ET2_V",
        H="ET2_H",
        misal="ET2misal",
    ),
    dict(name="D_ET2_DQ10", kind="drift", length=0.074674),
    dict(
        name="DQ10", kind="quadrupole", length=0.0762, k1="DQ10_k1", misal="DQ10misal"
    ),
    dict(name="D_DQ10_YAG7", kind="drift", length=0.3904),
    dict(name="YAG7", kind="screen", size=70.0, misal="YAG7misal"),
]


def zone2Builder(params=None):
    """Build zone 2 from the ZONE2_ELEMENTS table (sequential Lattice)."""
    d = copy.deepcopy(ZONE2_DEFAULTS)
    if params:
        d.update(params)

    Rg = 15e-3
    zone2 = rft.Lattice()

    for e in ZONE2_ELEMENTS:
        kind = e["kind"]
        if kind == "drift":
            elem = rft.Drift(e["length"])
        elif kind == "quadrupole":
            # P_Q = nan: delay rigidity calculation till autophase
            elem = rft.Quadrupole(e["length"], d[e["k1"]])
        elif kind == "corrector":
            elem = rft.Corrector(e["length"], d[e["V"]], d[e["H"]])
        elif kind == "screen":
            elem = rft.Screen()
            elem.set_width(e["size"])
            elem.set_height(e["size"])
        else:
            raise ValueError(f"{e['name']}: unknown element kind {kind!r}")

        elem.set_aperture(Rg, Rg, "circular")
        elem.set_name(e["name"])
        m = d.get(e.get("misal"), np.zeros(6))  # drifts carry no misalignment
        # append(elem, x, y, z, roll(z), pitch(x), yaw(y), anchor)
        zone2.append(elem, m[0], m[1], m[2], m[5], m[3], m[4], "center")

    return zone2
