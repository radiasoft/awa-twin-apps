"""utils/check_data: stale frames labelled from the steps' positions against their trims

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_stale_labels():
    import pathlib
    import sys

    import numpy

    from pykern import pkunit

    sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "utils"))
    import check_data

    r = numpy.random.default_rng(0)
    cur = r.uniform(-1, 1, (20, 2))
    before = numpy.vstack([[0.0, 0.0], cur[:-1]])
    stale = numpy.zeros(20, bool)
    stale[[3, 4, 11, 15]] = True
    # 4 mm per ampere in x, 3 in y, a 0.05 mm noise; a stale frame shows the setting before
    shown = numpy.where(stale[:, None], before, cur)
    pos = shown * [4.0, 3.0] + [1.0, -2.0] + r.normal(0, 0.05, (20, 2))
    s, a = check_data.stale_labels(cur, before, pos)
    pkunit.pkeq(list(numpy.flatnonzero(stale)), list(numpy.flatnonzero(s & ~a)))
    pkunit.pkok(not (a & ~stale & s).any(), "no fresh step labelled stale")


def test_untrust():
    import pathlib
    import sys

    import h5py

    from pykern import pkunit

    sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "utils"))
    import fix_data

    p = pathlib.Path(pkunit.empty_work_dir()) / "run.h5"
    with h5py.File(p, "w") as f:
        f.create_group("0001_x")
    # a dry run writes nothing; a mark is the reason and who made it; the same mark again changes nothing
    pkunit.pkre("untrusted", fix_data.untrust(p, "0001_x", "bad", dry_run=True))
    with h5py.File(p, "r") as f:
        pkunit.pkeq(None, f["0001_x"].attrs.get("untrusted"))
    fix_data.untrust(p, "0001_x", "bad")
    with h5py.File(p, "r") as f:
        pkunit.pkeq(
            ("bad", fix_data.BY),
            (f["0001_x"].attrs["untrusted"], f["0001_x"].attrs["adjusted_by"]),
        )
    pkunit.pkre("already", fix_data.untrust(p, "0001_x", "bad"))
    with pkunit.pkexcept("another reason"):
        fix_data.untrust(p, "0001_x", "worse")
    with pkunit.pkexcept(KeyError):
        fix_data.untrust(p, "0002_x", "bad")
