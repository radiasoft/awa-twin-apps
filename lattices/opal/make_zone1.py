"""zone1_<source>.in: OPAL lattices of zone 1 (the cathode to YAG4), one per position set of ../zone1_positions.json.

The rest is the same in each: AWA's awaDrive_CathodetoYag4.in (its 2D maps, the combined bucking-focusing map
GUNSOL_BF550A as the twin has it) with the twin's G4 gun (local_fieldmaps/G4gun.T7, its on-axis map expanded off axis), monitors at the
screens, the linacs on crest (OPAL's autophase: LAG is the offset from crest), and the parameters as REAL lines at the
top (`PARAMETERS`: each `REAL name = value;` on a line of its own, for a run to replace). The 2026-11-19 21:51-22:22
state: the solenoid readbacks, K4's linacs (L4, L6) off. Run from a directory holding (or linking) awa_fieldmaps_2D
and local_fieldmaps.

Usage: python make_zone1.py [SOURCE...]  (rftrack, opal, yaml; default rftrack, the one the codes run)
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# the linacs' map length [m] (driveLinac2D.T7)
LINAC_L = 1.20713
# the linac solenoids' maps span 1 m, centered at the element's position
LINAC_SOL_L = 1.0
# OPAL's GUNSOL_M440A peaks at this z with ELEMEDGE 0
SOLM_PEAK = 0.310
# name, value, comment: the beam, the fields, the 2026-11-19 state
PARAMETERS = (
    ("n_particles", 20000, "particles"),
    ("charge_C", 2.0e-9, "bunch charge [C]"),
    (
        "spot_m",
        2.0e-3,
        "laser spot: the Gaussian's sigma (DIST GAUSS) or the radius (FLATTOP) [m]",
    ),
    ("cut_r", 3.0, "the Gaussian spot's cut [sigmas]"),
    ("t_fwhm", 6.0e-12, "laser plateau [s]"),
    ("t_rise", 0.3e-12, "laser rise and fall [s]"),
    (
        "e_kin",
        0.615,
        "emission's kinetic energy [eV]: half of 4.73 - 3.5, for the twin's thermal emittance (README)",
    ),
    ("mx", 8, "space-charge grid, transverse"),
    ("mt", 16, "space-charge grid, longitudinal"),
    ("gun_mv_m", 80.0, "gun peak field [MV/m]"),
    ("gun_lag_deg", 0.0, "gun phase from crest [deg]"),
    ("linac_mv_m", 22.0, "linac peak field [MV/m]"),
    ("k2_lag_deg", 0.0, "L1 and L2 phase from crest [deg]"),
    ("k3_lag_deg", 0.0, "L3 and L5 phase from crest [deg]"),
    ("k4_lag_deg", 0.0, "L4 and L6 phase from crest [deg]"),
    ("l1_on", 1, "linac on (1) or off (0: `OFF_FIELD` of its field)"),
    ("l2_on", 1, ""),
    ("l3_on", 1, ""),
    ("l4_on", 0, "K4 off (pv_map.KLYSTRONS)"),
    ("l5_on", 1, ""),
    ("l6_on", 0, ""),
    ("i_bf", 551.9, "BFSol readback [A]"),
    ("i_m", 399.3, "MSol readback [A]"),
    ("i_sl1", 3.61, "SLZ1001 [A]"),
    ("i_sl2", 1.2, "SLZ1002 [A]"),
    ("i_sl4", 1.0, "SLZ1003 [A]"),
    ("bf_scale", 1.0, "SolBF field per its current, relative to the map's"),
    ("m_scale", 1.0, "SolM field per its current, relative to the map's"),
)
# an off linac's field, of its on one: OPAL's autophase stops at a cavity of no field (22 V/m)
OFF_FIELD = 1.0e-6
# the linacs' klystrons (pv_map.KLYSTRONS)
KLYSTRON = {"L1": "k2", "L2": "k2", "L3": "k3", "L4": "k4", "L5": "k3", "L6": "k4"}
SCREENS = ("YAG1", "YAG2", "YAG3", "YAG4")


def lattice(source: str, positions: dict) -> str:
    """The OPAL input of zone 1 at `source`'s positions (the OPAL ones where it has none)"""

    def _at(name):
        e = positions[name]
        return e[source] if e.get(source) is not None else e["opal"]

    linacs = "\n".join(
        f'{n}: RFCavity, L = {LINAC_L}, FREQ = 1300.0, TYPE = "STANDING", FMAPFN = "${{p2}}/driveLinac2D.T7",\n'
        f"    VOLT = linac_mv_m*({n.lower()}_on + (1 - {n.lower()}_on)*{OFF_FIELD}), LAG = {KLYSTRON[n]}_lag_deg*Pi/180.0, "
        f"ORIGIN = {{0, 0, {_at(n):.5f} - {LINAC_L}/2.0}};"
        for n in ("L1", "L2", "L3", "L4", "L5", "L6")
    )
    sols = "\n".join(
        f'{n}: Solenoid, L = 1.0, ELEMEDGE = 0.0, KS = ({i}/500.0)*{k}, FMAPFN = "${{p2}}/{f}",\n'
        f"    ORIGIN = {{0, 0, {_at(n):.5f} - {LINAC_SOL_L}/2.0}};"
        for n, i, k, f in (
            ("SolL1", "i_sl1", 0.4458, "LINSOL_LB_500A.T7"),
            ("SolL2", "i_sl2", 0.4881, "LINSOL_500A.T7"),
            ("SolL4", "i_sl4", 0.4881, "LINSOL_500A.T7"),
        )
    )
    mons = "\n".join(
        f'{s}: MONITOR, ORIGIN = {{0, 0, {_at(s):.4f}}}, OUTFN = "{s}.h5";'
        for s in SCREENS
    )
    pars = "\n".join(
        f"REAL {n} = {v};" + (f"  // {c}" if c else "") for n, v, c in PARAMETERS
    )
    order = sorted(
        [
            (_at(n), n)
            for n in (
                "L1",
                "L2",
                "L3",
                "L4",
                "L5",
                "L6",
                "SolL1",
                "SolL2",
                "SolL4",
                *SCREENS,
            )
        ]
    )
    return f"""// Zone 1, the cathode to YAG4, at the {source} positions (lattices/zone1_positions.json): made by make_zone1.py
// from AWA's awaDrive_CathodetoYag4.in with the twin's G4 gun. Edit the generator, or this file for a one-off.
OPTION, PSDUMPFREQ = 100000;
OPTION, STATDUMPFREQ = 10;
OPTION, BOUNDPDESTROYFQ = 10;
OPTION, AUTOPHASE = 4;
OPTION, VERSION = 10900;
Title, string = "AWA zone 1, {source} positions";
{pars}
STRING p2 = "./awa_fieldmaps_2D";
STRING pl = "./local_fieldmaps";
REAL Edes = 1.4e-9;
REAL gamma = (Edes + EMASS)/EMASS;
REAL beta = sqrt(1 - (1/gamma^2));
REAL P0 = gamma*beta*EMASS;
{mons}
GUN: RFCavity, L = 0.28449, VOLT = gun_mv_m, ORIGIN = {{0, 0, 0}}, TYPE = "STANDING", FMAPFN = "${{pl}}/G4gun.T7",
    FREQ = 1300.013338990260, LAG = gun_lag_deg*Pi/180.0;
// one supply drives the bucking and focusing coils: AWA's combined map, peak 0.1201813 T at 550 A
SolBF: Solenoid, L = 1.0, ELEMEDGE = 0.0, KS = bf_scale*(i_bf/550.0)*0.1201813, FMAPFN = "${{p2}}/GUNSOL_BF550A.T7";
// GUNSOL_M440A peaks at {SOLM_PEAK} m with ELEMEDGE 0: moved to peak at {_at("SolM"):.6f}
SolM: Solenoid, L = 1.0, ELEMEDGE = {_at("SolM") - SOLM_PEAK:.6f}, KS = m_scale*(i_m/440.0)*0.2860568,
    FMAPFN = "${{p2}}/GUNSOL_M440A.T7";
{linacs}
{sols}
Z1: Line = (GUN, SolBF, SolM, {", ".join(n for _, n in order)});
Dist: DISTRIBUTION, TYPE = GAUSS, SIGMAX = spot_m, SIGMAY = spot_m, CUTOFFR = cut_r,
    TRISE = t_rise, TFALL = t_rise, TPULSEFWHM = t_fwhm, CUTOFFLONG = 4.0, NBIN = 1, EMISSIONSTEPS = 200,
    EMISSIONMODEL = ASTRA, EKIN = e_kin, EMITTED = True;
FS: Fieldsolver, FSTYPE = FFT, MX = mx, MY = mx, MT = mt, PARFFTX = true, PARFFTY = true, PARFFTT = true,
    BCFFTX = open, BCFFTY = open, BCFFTT = open, BBOXINCR = 1, GREENSF = INTEGRATED;
BEAM1: BEAM, PARTICLE = ELECTRON, pc = P0, NPART = n_particles, BFREQ = 1300.0, BCURRENT = charge_C*1.3e9,
    CHARGE = -1;
TRACK, LINE = Z1, BEAM = BEAM1, MAXSTEPS = 1000000, DT = {{1.0E-12, 1.0E-11}}, ZSTOP = {{1.0, 11.45}};
RUN, METHOD = "PARALLEL-T", BEAM = BEAM1, FIELDSOLVER = FS, DISTRIBUTION = Dist;
ENDTRACK;
"""


def main(sources):
    p = json.load(open(os.path.join(HERE, "..", "zone1_positions.json")))["elements"]
    for s in sources:
        f = os.path.join(HERE, f"zone1_{s}.in")
        with open(f, "w") as o:
            o.write(lattice(s, p))
        print("wrote", f)


if __name__ == "__main__":
    main(sys.argv[1:] or ["rftrack"])
