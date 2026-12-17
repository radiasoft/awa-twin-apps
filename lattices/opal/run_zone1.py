"""Run zone1_<source>.in (make_zone1.py) in a directory of its own with some of its REAL parameters replaced.

Usage: python run_zone1.py SOURCE DIR [NAME=VALUE...] [dist=FLATTOP] [cathode=FILE] [--np N]
  e.g. python run_zone1.py rftrack /tmp/z1 charge_C=1e-9 spot_m=2e-3 k2_lag_deg=-60 --np 14
`dist` is the laser's distribution TYPE (GAUSS in the file; FLATTOP: spot_m is its radius). `cathode` is a cathode file
(awa_twin_apps.laser's) for the laser in place of `Dist`'s: its particles, emitted at their times with their momenta
(OPAL's FROMFILE), as many as it has (`n_particles`), at its charge unless `charge_C` is given.
Writes DIR/z1.in and DIR/opal.log (and DIR/cathode.txt); the screens' particles are DIR/YAG1.h5 ... YAG4.h5.
"""

import os
import re
import subprocess
import sys

# the cathode file's particles as OPAL reads them, in the run's directory
CATHODE_TXT = "cathode.txt"
HERE = os.path.dirname(os.path.abspath(__file__))


def lattice(source: str, values: dict) -> str:
    """zone1_<source>.in with the REAL parameters of `values` replaced (and the laser's TYPE, `dist`, or `Dist` read
    from `CATHODE_TXT` if `cathode` is true)

    Raises:
        KeyError: a name of `values` is not a parameter of the file
    """
    t = open(os.path.join(HERE, f"zone1_{source}.in")).read()
    v = dict(values)
    d = v.pop("dist", None)
    if v.pop("cathode", None):
        t, n = re.subn(
            r"^Dist: DISTRIBUTION,[^;]*;",
            f'Dist: DISTRIBUTION, TYPE = FROMFILE, FNAME = "{CATHODE_TXT}", EMITTED = True, NBIN = 1,\n'
            + "    EMISSIONSTEPS = 200, EMISSIONMODEL = NONE;",
            t,
            flags=re.M | re.S,
        )
        if n != 1:
            raise KeyError(f"no Dist in zone1_{source}.in")
    if d:
        t, n = re.subn(
            r"^Dist: DISTRIBUTION, TYPE = \w+,",
            f"Dist: DISTRIBUTION, TYPE = {d},",
            t,
            flags=re.M,
        )
        if n != 1:
            raise KeyError(f"no Dist in zone1_{source}.in")
    for k, x in v.items():
        t, n = re.subn(
            rf"^REAL {re.escape(k)} = [^;]*;", f"REAL {k} = {x};", t, flags=re.M | re.I
        )
        if n != 1:
            raise KeyError(f"no parameter {k} in zone1_{source}.in")
    return t


def run(source: str, out: str, values: dict, np: int = 1) -> str:
    """Run the lattice in `out` (made if need be); returns `out`

    Raises:
        subprocess.CalledProcessError: OPAL failed (see `out`/opal.log)
    """
    os.makedirs(out, exist_ok=True)
    v = dict(values)
    if v.get("cathode"):
        sys.path.insert(0, os.path.join(HERE, "..", ".."))
        from awa_twin_apps import laser

        p = laser.load(v["cathode"])
        v["n_particles"] = laser.write_opal(p, os.path.join(out, CATHODE_TXT))
        v.setdefault("charge_C", float(p.weight.sum()))
    for d in ("awa_fieldmaps_2D", "local_fieldmaps"):
        p = os.path.join(out, d)
        if not os.path.exists(p):
            os.symlink(os.path.join(HERE, d), p)
    with open(os.path.join(out, "z1.in"), "w") as o:
        o.write(lattice(source, v))
    c = ["opal", "z1.in"] if np <= 1 else ["mpirun", "-np", str(np), "opal", "z1.in"]
    with open(os.path.join(out, "opal.log"), "w") as o:
        subprocess.run(c, cwd=out, stdout=o, stderr=subprocess.STDOUT, check=True)
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    n = 1
    if "--np" in a:
        i = a.index("--np")
        n = int(a[i + 1])
        del a[i : i + 2]
    run(a[0], a[1], dict(x.split("=", 1) for x in a[2:]), n)
