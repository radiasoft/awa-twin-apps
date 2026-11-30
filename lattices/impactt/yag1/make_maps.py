"""1T1.T7 ... 1T7.T7 beside ImpactT.in and ImpactT_g4.in: the OPAL maps of ../../opal (their first line, OPAL's map
type, dropped: Impact-T's type 112 and 3 read the grid from the first line). Made, not kept (.gitignore).

Usage: python make_maps.py
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
OPAL = os.path.join(HERE, "..", "..", "opal")
# Impact-T's file id -> the OPAL map
MAPS = {
    1: "awa_fieldmaps_2D/driveGun.T7",
    2: "awa_fieldmaps_2D/driveLinac2D.T7",
    3: "local_fieldmaps/G4gun.T7",
    5: "awa_fieldmaps_2D/GUNSOL_M440A.T7",
    6: "awa_fieldmaps_2D/LINSOL_LB_500A.T7",
    7: "awa_fieldmaps_2D/GUNSOL_BF550A.T7",
}


def main():
    for i, m in MAPS.items():
        # bytes: AWA's maps end their lines with CR LF, kept as they are
        with open(os.path.join(OPAL, m), "rb") as s, open(os.path.join(HERE, f"1T{i}.T7"), "wb") as o:
            s.readline()
            o.write(s.read())
        print(f"1T{i}.T7 <- {m}")


if __name__ == "__main__":
    main()
