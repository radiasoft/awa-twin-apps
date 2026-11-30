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
# Zone 1 — Volume (0-11.4 m)
# ============================================================================

ZONE1_DEFAULTS = {  # <-- THE list of adjustable parameters
    # Solenoid currents [A]
    "DS1current": 550,
    "DS3current": 440,
    "DS4current": 1,
    "DS5current": 1,
    "DS6current": 1,
    # RF amplitudes [V/m]
    "gunAmp": 80e6,
    "L1Amp": 22e6,
    "L2Amp": 22e6,
    "L3Amp": 22e6,
    "L4Amp": 22e6,
    "L5Amp": 22e6,
    "L6Amp": 22e6,
    # RF phases [phi_deg, t0]
    "gunPhi": [0.0, np.nan],
    "L1Phi": [0.0, np.nan],
    "L2Phi": [0.0, np.nan],
    "L3Phi": [0.0, np.nan],
    "L4Phi": [0.0, np.nan],
    "L5Phi": [0.0, np.nan],
    "L6Phi": [0.0, np.nan],
    # Integrated corrector strengths [T.mm] — [vertical, horizontal]
    "DT1_V": 0.0,
    "DT1_H": 0.0,
    "DT2_V": 0.0,
    "DT2_H": 0.0,
    "DT3_V": 0.0,
    "DT3_H": 0.0,
    "DT4_V": 0.0,
    "DT4_H": 0.0,
    "DT5_V": 0.0,
    "DT5_H": 0.0,
    "DT6_V": 0.0,
    "DT6_H": 0.0,
    "DT7_V": 0.0,
    "DT7_H": 0.0,
    # Misalignments [dx, dy, dz, rz, ry, rx] — one per element
    "Gunmisal": np.zeros(6),
    "SolBFmisal": np.zeros(6),
    "SolMmisal": np.zeros(6),
    "SolL1misal": np.zeros(6),
    "SolL2misal": np.zeros(6),
    "SolL4misal": np.zeros(6),
    "L1misal": np.zeros(6),
    "L2misal": np.zeros(6),
    "L3misal": np.zeros(6),
    "L4misal": np.zeros(6),
    "L5misal": np.zeros(6),
    "L6misal": np.zeros(6),
    "YAG1misal": np.zeros(6),
    "YAG2misal": np.zeros(6),
    "YAG3misal": np.zeros(6),
    "YAG4misal": np.zeros(6),
}

# kind: "cavity" reads amp+phi | "solenoid" reads current/ref | "screen" reads size
# s=center position
ZONE1_ELEMENTS = [
    dict(
        name="Gun",
        kind="cavity",
        s=0.000,
        fieldmap="rf_gunG4.dat",
        amp="gunAmp",
        phi="gunPhi",
        misal="Gunmisal",
        display_length=0.5,
    ),
    dict(
        name="SolBF",
        kind="solenoid",
        s=0.000,
        fieldmap="sol_bucking-focusing_pm550A.dat",
        current="DS1current",
        ref=550,
        misal="SolBFmisal",
        display_length=0.15,
    ),
    dict(
        name="SolM",
        kind="solenoid",
        s=0.000,
        fieldmap="sol_matching_m440A.dat",
        current="DS3current",
        ref=440,
        misal="SolMmisal",
        display_length=0.15,
    ),
    dict(
        name="DT1",
        kind="trim",
        s=0.701802,
        length=0.0381,
        Kx="DT1_H",
        Ky="DT1_V",
        misal=None,
    ),
    dict(
        name="L1",
        kind="cavity",
        s=1.180,
        fieldmap="linac.dat",
        amp="L1Amp",
        phi="L1Phi",
        misal="L1misal",
        display_length=0.5,
    ),
    dict(
        name="DT2",
        kind="trim",
        s=1.63525,
        length=0.0381,
        Kx="DT2_H",
        Ky="DT2_V",
        misal=None,
    ),
    dict(
        name="SolL1",
        kind="solenoid",
        s=2.044,
        fieldmap="sol_linacLB_500A.dat",
        current="DS4current",
        ref=500,
        misal="SolL1misal",
        display_length=0.15,
    ),
    dict(name="YAG1", kind="screen", s=2.900, size=50.8, misal="YAG1misal"),
    dict(
        name="L2",
        kind="cavity",
        s=3.910,
        fieldmap="linac.dat",
        amp="L2Amp",
        phi="L2Phi",
        misal="L2misal",
        display_length=0.5,
    ),
    dict(
        name="DT3",
        kind="trim",
        s=4.3053,
        length=0.0381,
        Kx="DT3_H",
        Ky="DT3_V",
        misal=None,
    ),
    dict(
        name="SolL2",
        kind="solenoid",
        s=4.620,
        fieldmap="sol_linac_500A.dat",
        current="DS5current",
        ref=500,
        misal="SolL2misal",
        display_length=0.15,
    ),
    dict(
        name="L3",
        kind="cavity",
        s=5.460,
        fieldmap="linac.dat",
        amp="L3Amp",
        phi="L3Phi",
        misal="L3misal",
        display_length=0.5,
    ),
    dict(name="YAG2", kind="screen", s=6.292, size=50.8, misal="YAG2misal"),
    dict(
        name="SolL4",
        kind="solenoid",
        s=6.381,
        fieldmap="sol_linac_500A.dat",
        current="DS6current",
        ref=500,
        misal="SolL4misal",
        display_length=0.15,
    ),
    dict(
        name="DT4",
        kind="trim",
        s=5.84835,
        length=0.0381,
        Kx="DT4_H",
        Ky="DT4_V",
        misal=None,
    ),
    dict(
        name="DT5",
        kind="trim",
        s=7.0358,
        length=0.0381,
        Kx="DT5_H",
        Ky="DT5_V",
        misal=None,
    ),
    dict(
        name="L4",
        kind="cavity",
        s=7.590,
        fieldmap="linac.dat",
        amp="L4Amp",
        phi="L4Phi",
        misal="L4misal",
        display_length=0.5,
    ),
    dict(
        name="L5",
        kind="cavity",
        s=8.930,
        fieldmap="linac.dat",
        amp="L5Amp",
        phi="L5Phi",
        misal="L5misal",
        display_length=0.15,
    ),
    dict(name="YAG3", kind="screen", s=9.525, size=50.8, misal="YAG3misal"),
    dict(
        name="DT6",
        kind="trim",
        s=9.7917,
        length=0.0381,
        Kx="DT6_H",
        Ky="DT6_V",
        misal=None,
    ),
    dict(
        name="L6",
        kind="cavity",
        s=10.340,
        fieldmap="linac.dat",
        amp="L6Amp",
        phi="L6Phi",
        misal="L6misal",
        display_length=0.5,
    ),
    dict(
        name="DT7",
        kind="trim",
        s=11.120374,
        length=0.085852,
        Kx="DT7_H",
        Ky="DT7_V",
        misal=None,
    ),  # TODO: check this is long trim
    dict(name="YAG4", kind="screen", s=11.372, size=50.8, misal="YAG4misal"),
]

# name -> display_length (m), for elements in ZONE1_ELEMENTS that define one.
# RF-Track element objects are copied internally, so this override can't ride
# along as an element attribute — pass it to myVisitor(display_length_overrides=...)
# and it is looked up there by element name instead.
ZONE1_DISPLAY_LENGTHS = {
    e["name"]: e["display_length"] for e in ZONE1_ELEMENTS if "display_length" in e
}

ZONE1_ELEMENTS_3d = [
    dict(
        name="Gun",
        kind="cavity3d",
        s=0.000,
        fieldmap="G4-map",
        amp="gunAmp",
        phi="gunPhi",
        misal="Gunmisal",
    ),
    dict(
        name="SolBF",
        kind="solenoid",
        s=0.000,
        fieldmap="sol_bucking-focusing_pm550A.dat",
        current="DS1current",
        ref=550,
        misal="SolBFmisal",
    ),
    dict(
        name="SolM",
        kind="solenoid",
        s=0.000,
        fieldmap="sol_matching_m440A.dat",
        current="DS3current",
        ref=440,
        misal="SolMmisal",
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
        misal="SolL1misal",
    ),
    dict(name="YAG1", kind="screen", s=2.900, size=50.8, misal="YAG1misal"),
    dict(
        name="L2",
        kind="cavity",
        s=3.910,
        fieldmap="linac.dat",
        amp="L2Amp",
        phi="L2Phi",
        misal="L2misal",
    ),
    dict(
        name="SolL2",
        kind="solenoid",
        s=4.620,
        fieldmap="sol_linac_500A.dat",
        current="DS5current",
        ref=500,
        misal="SolL2misal",
    ),
    dict(
        name="L3",
        kind="cavity",
        s=5.460,
        fieldmap="linac.dat",
        amp="L3Amp",
        phi="L3Phi",
        misal="L3misal",
    ),
    dict(name="YAG2", kind="screen", s=6.292, size=50.8, misal="YAG2misal"),
    dict(
        name="SolL4",
        kind="solenoid",
        s=6.381,
        fieldmap="sol_linac_500A.dat",
        current="DS6current",
        ref=500,
        misal="SolL4misal",
    ),
    dict(
        name="L4",
        kind="cavity",
        s=7.590,
        fieldmap="linac.dat",
        amp="L4Amp",
        phi="L4Phi",
        misal="L4misal",
    ),
    dict(
        name="L5",
        kind="cavity",
        s=8.930,
        fieldmap="linac.dat",
        amp="L5Amp",
        phi="L5Phi",
        misal="L5misal",
    ),
    dict(name="YAG3", kind="screen", s=9.525, size=50.8, misal="YAG3misal"),
    dict(
        name="L6",
        kind="cavity",
        s=10.340,
        fieldmap="linac.dat",
        amp="L6Amp",
        phi="L6Phi",
        misal="L6misal",
    ),
    dict(name="YAG4", kind="screen", s=11.372, size=50.8, misal="YAG4misal"),
]


def zone1Builder(params=None, verbose=True):
    """Build zone 1 from the ZONE1_ELEMENTS table."""
    d = copy.deepcopy(ZONE1_DEFAULTS)
    if params:
        d.update(params)

    Rg = 15e-3
    zone1 = rft.Volume()

    for e in ZONE1_ELEMENTS:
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
                verbose=verbose,
            )
        elif kind == "cavity3d":
            elem, s = preproc.init_cav_3D_EMfield(
                _field_map(e["fieldmap"] + "_Bfield.dat"),
                _field_map(e["fieldmap"] + "_Efield.dat"),
                freq=1.3e9,
                maxEz=d[e["amp"]],
                phid=d[e["phi"]][0],
                t0=d[e["phi"]][1],
                rescale=True,
                position_shift=e["s"],
                SW=True,
                verbose=verbose,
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
        elif kind == "trim":
            elem = rft.Corrector(e["length"], d[e["Kx"]], d[e["Ky"]])
            s = e["s"]
        else:
            raise ValueError(f"{e['name']}: unknown element kind {kind!r}")

        elem.set_aperture(Rg, Rg, "circular")
        elem.set_name(e["name"])
        m = d.get(e["misal"], np.zeros(6))
        # add(elem, x, y, z, roll(z), pitch(x), yaw(y))
        zone1.add(elem, m[0], m[1], s + m[2], m[5], m[3], m[4])

    zone1.set_s0(0.0)
    zone1.set_s1(ZONE1_ELEMENTS[-1]["s"])
    zone1.odeint_algorithm = "rkf45"  # pick your favourite algorithm, 'rk2', 'rkf45', 'leapfrog', and 'analytic' are valid options
    zone1.dt_mm = 0.5  # mm/c, integration step size
    zone1.odeint_epsabs = 1e-6
    return zone1
