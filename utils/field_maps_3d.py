"""Converts AWA's 3D field maps of the gun (Ace3p's, text) into the twin's (`zone_model.GUN_3D_FILE`), cropped.

AWA's RF-Track lattices (awa-rftrack-lattices, their `data/field_maps_3d/`) have the G4 gun's complex E and B fields,
`G4_Efield-map.dat` and `G4_Bfield-map.dat`: two header lines (the columns' names; nx ny nz), then a row per point,
x y z [m], the fields' real parts, then their imaginary parts, x slowest, z fastest. The twin's keeps the cathode's
side (the twin's gun begins at the cathode; the field behind it, z < 0, is only in the cathode's recess, r 17-18 mm
and within 3 mm of it, outside the gun's aperture, `APERTURE_MM`) and the points within `HALF_MM` of the
axis (the gun's aperture is 15 mm), as complex (nx, ny, nz, 3) arrays `E` [V/m] and `B` [T], and the grid's `x0_m`,
`y0_m` and step `h_m`; unscaled, the twin scales it as it builds the gun.

Usage: python utils/field_maps_3d.py SOURCE OUT_DIR

SOURCE is AWA's lattices' zip (awa-rftrack-lattices-main.zip) or their `data/field_maps_3d/` directory.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import io
import pathlib
import zipfile

import numpy

# The gun's aperture [mm]: the field behind the cathode outside it is dropped
APERTURE_MM = 15
# The largest field behind the cathode (z < 0) within `APERTURE_MM`, a fraction of the largest, the crop drops
BEHIND_CATHODE = 1e-6
# AWA's files of the gun's fields, E and B
FILES = {"E": "G4_Efield-map.dat", "B": "G4_Bfield-map.dat"}
# The crop's half width [mm] in x and y
HALF_MM = 20


def convert(source: pathlib.Path, out: pathlib.Path) -> pathlib.Path:
    """Writes the twin's gun map (`GUN_3D_FILE` in `out`) from AWA's at `source` (their zip or directory); its path.

    Raises:
        ValueError: the E and B grids differ, the grid is not even and centred, or there is field behind the cathode
            within the gun's aperture
    """
    import sys

    sys.path.insert(
        0, str(pathlib.Path(__file__).parents[1] / "lattices" / "rftrack" / "twin")
    )
    import zone_model

    f = {k: _read(source, v) for k, v in FILES.items()}
    if not all(numpy.array_equal(a, b) for a, b in zip(f["E"][0], f["B"][0])):
        raise ValueError("the E and B maps' grids differ")
    x, y, z = f["E"][0]
    h = x[1] - x[0]
    for a in (x, y, z):
        if not numpy.allclose(numpy.diff(a), h) or not numpy.isclose(a[0], -a[-1]):
            raise ValueError(f"not an even grid centred on the axis, step {h} m")
    c = len(x) // 2
    k = slice(c - round(HALF_MM * 1e-3 / h), c + round(HALF_MM * 1e-3 / h) + 1)
    z0 = int(numpy.argmin(numpy.abs(z)))
    m = max(numpy.abs(v[1]).max() for v in f.values())
    a = numpy.hypot(*numpy.meshgrid(x, y, indexing="ij")) <= APERTURE_MM * 1e-3
    for n, v in f.items():
        if numpy.abs(v[1][a, :z0]).max() > BEHIND_CATHODE * m:
            raise ValueError(
                f"the {n} field is not 0 behind the cathode within the aperture"
            )
    r = out / zone_model.GUN_3D_FILE
    out.mkdir(parents=True, exist_ok=True)
    numpy.savez(
        r,
        E=f["E"][1][k, k, z0:],
        B=f["B"][1][k, k, z0:],
        x0_m=x[k][0],
        y0_m=y[k][0],
        h_m=h,
    )
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "source",
        type=pathlib.Path,
        help="AWA's lattices' zip or their data/field_maps_3d/ directory",
    )
    p.add_argument("out", type=pathlib.Path, help="the twin's 3D field maps' directory")
    a = p.parse_args()
    print(convert(a.source, a.out))


def _read(source: pathlib.Path, name: str) -> tuple:
    """((x, y, z) [m], the complex field (nx, ny, nz, 3)) of AWA's map `name` in `source` (a zip or a directory)."""
    if source.is_dir():
        t = (source / name).read_text()
    else:
        with zipfile.ZipFile(source) as z:
            t = z.read(
                next(n for n in z.namelist() if n.endswith("/field_maps_3d/" + name))
            ).decode()
    s = io.StringIO(t)
    s.readline()
    n = tuple(int(v) for v in s.readline().split()[:3])
    a = numpy.loadtxt(s)
    if len(a) != numpy.prod(n):
        raise ValueError(f"{name}: {len(a)} rows, not {n}")
    g = tuple(numpy.unique(a[:, i]) for i in range(3))
    if tuple(len(v) for v in g) != n:
        raise ValueError(f"{name}: the grid is not {n}")
    return g, (a[:, 3:6] + 1j * a[:, 6:9]).reshape(*n, 3)


if __name__ == "__main__":
    main()
