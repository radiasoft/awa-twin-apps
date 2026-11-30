"""local_fieldmaps/G4gun.T7: the G4 gun's 2D map for OPAL (2DDynamic) and Impact-T (type 112, without the first line),
from the on-axis Ez the twin uses (rftrack/twin/sources/zone1_lib/CAVITY-fieldMapFile.rf_gunG4.dat, AWA's
rf_gunG4.dat, which matches AWA's 3D G4_EzonAxis): resampled to 1001 points (the file repeats a z), expanded off axis
to second order (Ez = E - r^2/4 (E'' + k^2 E), Er = -r/2 E', H_theta = omega r E / (2 c^2 mu0)) on the r grid of
AWA's G3 map (awa_fieldmaps_2D/driveGun.T7), and normalized to that map's peak on axis (OPAL and Impact-T scale it).
The expansion of driveGun.T7's own axis reproduces driveGun.T7 to 2% at 5 mm (`check()`).

Usage: python g4_map.py [ONAXIS [OUT]]
"""

import os
import sys

import numpy

C = 299792458.0
HERE = os.path.dirname(os.path.abspath(__file__))
MU0_PER = 1e6 / (4e-7 * numpy.pi)


def check(z, r, f, d):
    """The expansion of `d`'s axis against `d` (a 2DDynamic map, read by `read()`) at a few radii"""
    ez, er, _ = expand(z, d[0, :, 0], f, r)
    for i in (5, 10, 20):
        print("r = %.1f mm: Ez %.2e, Er %.2e off (Er up to %.3f)" % (
            r[i] * 1e3, numpy.abs(ez[i] - d[i, :, 0]).max(), numpy.abs(er[i] - d[i, :, 1]).max(),
            numpy.abs(d[i, :, 1]).max()))


def expand(z, e, f, r):
    """(Ez, Er, B_theta [T per unit of E]) on (`r`, `z`) of the on-axis `e` at frequency `f`"""
    k = 2 * numpy.pi * f / C
    d1 = numpy.gradient(e, z)
    d2 = numpy.gradient(d1, z)
    q = r[:, None]
    return (
        e[None, :] - q**2 / 4 * (d2 + k**2 * e)[None, :],
        -q / 2 * d1[None, :],
        (2 * numpy.pi * f) * q / (2 * C**2) * e[None, :],
    )


def read(path):
    """(z [m], r [m], f [Hz], data (r, z, 4)) of a 2DDynamic XZ map"""
    with open(path) as o:
        o.readline()
        z0, z1, nz = (float(x) for x in o.readline().split())
        f = float(o.readline()) * 1e6
        r0, r1, nr = (float(x) for x in o.readline().split())
        d = numpy.loadtxt(o)
    nz, nr = int(nz) + 1, int(nr) + 1
    return numpy.linspace(z0, z1, nz) / 100, numpy.linspace(r0, r1, nr) / 100, f, d.reshape(nr, nz, 4)


def main(onaxis, out):
    z, r, f, d = read(os.path.join(HERE, "awa_fieldmaps_2D", "driveGun.T7"))
    check(z, r, f, d)
    a = numpy.loadtxt(onaxis)
    _, i = numpy.unique(a[:, 0], return_index=True)
    zz = numpy.linspace(a[0, 0], a[-1, 0], 1001)
    e = numpy.interp(zz, a[i, 0], a[i, 1])
    ez, er, bt = expand(zz, e / numpy.abs(e).max() * d[0, :, 0].max(), f, r)
    with open(out, "w") as o:
        o.write("2DDynamic XZ\n%.15E %.15f %d\n%.12f\n%.15E %.15f %d\n" % (
            zz[0] * 100, zz[-1] * 100, len(zz) - 1, f / 1e6, r[0] * 100, r[-1] * 100, len(r) - 1))
        for j in range(len(r)):
            for k in range(len(zz)):
                o.write("  %.8f  %.8f  %.8f  %.8f\n" % (
                    ez[j, k], er[j, k], numpy.hypot(ez[j, k], er[j, k]), bt[j, k] * MU0_PER))
    print("wrote", out)


if __name__ == "__main__":
    main(
        sys.argv[1] if len(sys.argv) > 1 else os.path.join(
            HERE, "..", "rftrack", "twin", "sources", "zone1_lib", "CAVITY-fieldMapFile.rf_gunG4.dat"),
        sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "local_fieldmaps", "G4gun.T7"),
    )
