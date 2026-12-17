"""ImpactT_<source>.in: Impact-T lattices of zone 1 (the cathode to YAG4), one per position set of
../../zone1_positions.json, the same elements as ../../opal/make_zone1.py's (the twin's G4 gun, AWA's maps, the
2026-11-19 21:51-22:22 solenoid readbacks, K4's linacs L4 and L6 off: left out), the gun and the field scales
matched to the twin ( the gun's peak 80 MV/m, the linacs' 22 MV/m, a magnet's map in
Gauss at its reference current). Every cavity's phase is 0: autophase each (in order) before a run. Also writes the
maps (1T<id>.T7, `MAPS`: OPAL's, its first line dropped) beside the inputs; made, not kept. Impact-T gives NaN from
the first step with an element's edge before the cathode (z < 0), so a SolM peaking before GUNSOL_M440A's own peak
(`SOLM_PEAK`) has a map of its own (`SHIFTED_SOLM`), GUNSOL_M440A from that far into it, at edge 0.

`codes.impactt` runs it (rftrack) when the maps are not there.

Usage: python make_zone1.py [SOURCE...]  (rftrack, opal, yaml; default rftrack, the one the codes run)
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# the gun's and linacs' scale: their peak field [MV/m] over their map's peak on axis
GUN_SCALE = 37.6136
LINAC_SCALE = 10.6116
# the linacs' map length [m] (driveLinac2D.T7), centered at the element's position
LINAC_L = 1.20713
LINAC_FREQ = "1300.000246545728e6"
# the linac solenoids' maps span 1 m, centered at the element's position
LINAC_SOL_L = 1.0
# Impact-T's file id -> the map (../../opal's)
MAPS = {
    2: "awa_fieldmaps_2D/driveLinac2D.T7",
    3: "local_fieldmaps/G4gun.T7",
    4: "awa_fieldmaps_2D/LINSOL_500A.T7",
    5: "awa_fieldmaps_2D/GUNSOL_M440A.T7",
    6: "awa_fieldmaps_2D/LINSOL_LB_500A.T7",
    7: "awa_fieldmaps_2D/GUNSOL_BF550A.T7",
}
# a source's SolM map when it peaks before `SOLM_PEAK` (`_shifted_solm`)
SHIFTED_SOLM = {"rftrack": 8, "yaml": 9}
# the 2026-11-19 21:51-22:22 readbacks [A] (../../opal/make_zone1.py's)
CURRENTS = {"SOLBF": 551.9, "SOLM": 399.3, "SOLL1": 3.61, "SOLL2": 1.2, "SOLL4": 1.0}
ON_LINACS = ("L1", "L2", "L3", "L5")
SCREENS = ("YAG1", "YAG2", "YAG3", "YAG4")
# GUNSOL_M440A peaks at this z with its edge at 0
SOLM_PEAK = 0.310
ZSTOP = 11.45


def lattice(source: str, positions: dict) -> str:
    """The Impact-T input of zone 1 at `source`'s positions (the OPAL ones where it has none)"""

    def _at(name):
        e = positions[name]
        return e[source] if e.get(source) is not None else e["opal"]

    def _sol(name, length, edge, ref, file_id):
        return f"{length} 10 20 3 {edge:.6f} {CURRENTS[name] / ref * 1e-4:.6e} {file_id}.0 0.05 0 0 0 0 0 /!name:{name}"

    e = [
        "0 0 0 -5 0 0 -1000.0 /!name:2d_to_3d_spacecharge",
        *(
            f"0 1 {81 + i} -2 0.0 1 {_at(s):.4f} /!name:{s}"
            for i, s in enumerate(SCREENS)
        ),
        f"0.28449 10 20 112 0.0 {GUN_SCALE} 1300.013338990260e6 0.0 3.0 0.1 0 0 0 0 0 /!name:GUN",
        _sol("SOLBF", 1.0, 0.0, 550.0, 7),
        _sol(
            "SOLM",
            1.0,
            max(0.0, _at("SolM") - SOLM_PEAK),
            440.0,
            SHIFTED_SOLM.get(source, 5) if _at("SolM") < SOLM_PEAK else 5,
        ),
        *(
            f"{LINAC_L} 10 20 112 {_at(n) - LINAC_L / 2:.6f} {LINAC_SCALE} {LINAC_FREQ} 0.0 2.0 0.1 0 0 0 0 0"
            + f" /!name:{n}"
            for n in ON_LINACS
        ),
        *(
            _sol(n.upper(), LINAC_SOL_L, _at(n) - LINAC_SOL_L / 2, 500.0, f)
            for n, f in (("SolL1", 6), ("SolL2", 4), ("SolL4", 4))
        ),
        f"0 0 0 -99 0 0.0 {ZSTOP} /!name:stop",
    ]
    return (
        f"""! Zone 1, the cathode to YAG4, at the {source} positions (lattices/zone1_positions.json): made by make_zone1.py
1 1
1.0e-12 1000000 1
6 20000 1 0 1 0 0.02
32 32 32 1 0.015 0.015 45.0
16 0 0 300 7.0e-12
1. 0.0 0.0 1. 1. 0.0 0.
1. 0.0 0.0 1. 1. 0.0 0.
1. 0.0 0.0 1. 1. 0.0 0.
1.3 1.23 0.510998950e+06 -1.0 1.3e9 0.0
"""
        + "\n".join(e)
        + "\n"
    )


def main(sources):
    p = json.load(open(os.path.join(HERE, "..", "..", "zone1_positions.json")))[
        "elements"
    ]
    for s in sources:
        f = os.path.join(HERE, f"ImpactT_{s}.in")
        with open(f, "w") as o:
            o.write(lattice(s, p))
        print("wrote", f)
        if p["SolM"][s] is not None and p["SolM"][s] < SOLM_PEAK:
            _shifted_solm(
                SOLM_PEAK - p["SolM"][s], os.path.join(HERE, f"1T{SHIFTED_SOLM[s]}.T7")
            )
    _maps()


def _maps():
    for i, m in MAPS.items():
        # bytes: AWA's maps end their lines with CR LF, kept as they are
        with (
            open(os.path.join(HERE, "..", "..", "opal", m), "rb") as s,
            open(os.path.join(HERE, f"1T{i}.T7"), "wb") as o,
        ):
            s.readline()
            o.write(s.read())


def _shifted_solm(shift_m, path):
    """GUNSOL_M440A from `shift_m` into it: its field at z + `shift_m` on its own z grid from 0 (linear in z), its
    r grid as it is"""
    import numpy

    with open(os.path.join(HERE, "..", "..", "opal", MAPS[5]), "rb") as f:
        # its first line, ours, ends in LF; AWA's in CR LF
        l = f.read().decode().splitlines()
    r = l[1].split()
    z = l[2].split()
    nr = int(r[2]) + 1
    dz = float(z[1]) / int(z[2])
    d = numpy.array(
        [[float(x) for x in s.split()] for s in l[3:] if s.strip()]
    ).reshape(-1, nr, 2)
    # POSIT: the map's z grid starts at 0 (OPAL's T7 header), in cm
    s = shift_m * 100.0 / dz
    n = int((d.shape[0] - 1) - s)
    k = numpy.floor(numpy.arange(n + 1) + s).astype(int)
    w = (numpy.arange(n + 1) + s - k)[:, None, None]
    v = d[k] * (1 - w) + d[numpy.minimum(k + 1, d.shape[0] - 1)] * w
    with open(path, "wb") as o:
        o.write(
            "\r\n".join(
                [l[1], f" 0.000000000000000E+00 {n * dz:.13f} {n}"]
                + [f" {a:.9g} {b:.9g}" for a, b in v.reshape(-1, 2)]
            ).encode()
            + b"\r\n"
        )


if __name__ == "__main__":
    main(sys.argv[1:] or ["rftrack"])
