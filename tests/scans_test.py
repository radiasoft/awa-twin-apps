"""awa_twin_apps.scans: finding the datasets under a data directory and reading a step"""


def test_datasets():
    from pykern import pkunit

    from awa_twin_apps import scans

    d = _write_data(pkunit.empty_work_dir())
    res = scans.datasets(d)
    pkunit.pkeq(["Cam_AScan", "Cam_BScan"], list(res))
    a = res["Cam_AScan"]
    # in order of setpoint, not of time or name
    pkunit.pkeq([10.0, 20.0], [s.value for s in a])
    pkunit.pkeq(
        ["Cam_AScan_sol_10_200.h5", "Cam_AScan_sol_20_100.h5"], [s.path.name for s in a]
    )
    # the background of the same setpoint, found by value though its time differs
    pkunit.pkeq(
        ["Cam_AScan_sol_10_195.5_background.npy", "Cam_AScan_sol_20_90_background.npy"],
        [s.background.name for s in a],
    )
    b = res["Cam_BScan"]
    pkunit.pkeq([5.0], [s.value for s in b])
    pkunit.pkeq(None, b[0].background)


def test_datasets_not_a_directory():
    from pykern import pkunit

    from awa_twin_apps import scans

    with pkunit.pkexcept("not a directory"):
        scans.datasets(pkunit.empty_work_dir().join("missing"))


def test_datasets_runs():
    from pykern import pkunit

    from awa_twin_apps import scans

    d = _write_run(pkunit.empty_work_dir())
    res = scans.datasets(d)
    # a run file with one comment is named by its stem; with two, by the stem and comment
    pkunit.pkeq(["run_a", "run_b (X scan)", "run_b (Y scan)"], list(res))
    a = res["run_a"]
    pkunit.pkeq(3, len(a))
    # the setting that varies most is the value, in the order taken (not sorted)
    pkunit.pkeq([0.5, -1.0, 1.0], [s.value for s in a])
    pkunit.pkeq(
        ["0000_20261119_204200", "0001_20261119_204201", "0002_20261119_204202"],
        [s.entry for s in a],
    )
    pkunit.pkok(
        a[0].time < a[1].time < a[2].time,
        "times not increasing: {}",
        [s.time for s in a],
    )
    pkunit.pkeq([-1.0, 0.0, 1.0], [s.value for s in res["run_b (X scan)"]])
    # nothing varies in Y scan's own entries except its trim
    pkunit.pkeq([0.0, 2.0], [s.value for s in res["run_b (Y scan)"]])
    # run files of the same stem (each BAX run's bax.h5) are named by their directories, but for the data's own
    for n in ("rep0", "rep1"):
        d.join(n, "run_b.h5").write_binary(
            d.join("run_b.h5").read_binary(), ensure=True
        )
    pkunit.pkeq(
        [
            "rep0 (X scan)",
            "rep0 (Y scan)",
            "rep1 (X scan)",
            "rep1 (Y scan)",
            "run_a",
            "run_b (X scan)",
            "run_b (Y scan)",
        ],
        list(scans.datasets(d)),
    )


def test_read():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import scans

    d = _write_data(pkunit.empty_work_dir())
    s = scans.datasets(d)["Cam_AScan"][0]
    r = scans.read(s)
    pkunit.pkeq((3, 6, 8), r.images.shape)
    pkunit.pkeq(numpy.float64, r.images.dtype)
    numpy.testing.assert_array_equal(r.mean, r.images.mean(axis=0) - 2.0)
    numpy.testing.assert_array_equal(r.background, numpy.full((6, 8), 2.0))
    pkunit.pkeq((2, 2), r.processed.shape)
    # the per-shot PVs only, not the stacks
    pkunit.pkeq(["PV:A", "PV:B"], sorted(r.readbacks))
    numpy.testing.assert_array_equal(r.readbacks["PV:A"], [1.0, 2.0, 3.0])
    pkunit.pkeq({"xcenter": 4, "ycenter": 3, "xwidth": 4, "ywidth": 2}, r.roi)
    pkunit.pkeq(
        {"resolution": 0.047, "screen_name": "Cam_BF", "target_charge": 5e-10},
        {k: r.metadata[k] for k in ("resolution", "screen_name", "target_charge")},
    )


def test_read_entry():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import scans

    d = _write_run(pkunit.empty_work_dir())
    r = scans.read(scans.datasets(d)["run_a"][1])
    # the frames as stored
    pkunit.pkeq((2, 4, 3), r.images.shape)
    numpy.testing.assert_array_equal(r.images[0], numpy.arange(12.0).reshape(4, 3))
    numpy.testing.assert_array_equal(r.background, numpy.full((4, 3), 2.0))
    numpy.testing.assert_array_equal(r.mean, r.images.mean(axis=0) - 2.0)
    pkunit.pkeq((4, 3), r.processed.shape)
    pkunit.pkeq(None, r.roi)
    pkunit.pkeq(
        {
            "screen_name": "DYG2",
            "resolution": 0.12,
            "radius": 200.0,
            "center": [3.0, 2.0],
        },
        {k: r.metadata[k] for k in ("screen_name", "resolution", "radius", "center")},
    )
    pkunit.pkeq(
        ["magnets/XCZ1001/bact", "magnets/XCZ1001/bctrl", "screens/DYG2/yag"],
        sorted(r.readbacks),
    )
    numpy.testing.assert_array_equal(r.readbacks["magnets/XCZ1001/bctrl"], [-1.0, -1.0])
    # no background in the entry
    pkunit.pkeq(None, scans.read(scans.datasets(d)["run_a"][0]).background)


def test_read_without_background():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import scans

    d = _write_data(pkunit.empty_work_dir())
    r = scans.read(scans.datasets(d)["Cam_BScan"][0])
    pkunit.pkeq(None, r.background)
    numpy.testing.assert_array_equal(r.mean, r.images.mean(axis=0))


def test_run_values_phase_noise():
    import numpy
    from pykern import pkunit
    from awa_twin_apps import scans

    def a(phase, trim=None):
        r = {
            "cavities/G4/phase": numpy.array([phase]),
            "cavities/G4/amplitude": numpy.array([2560.0]),
        }
        if trim is not None:
            r["magnets/XCZ1003/bctrl"] = numpy.array([trim])
        return r

    # a phase drifting 1.1 deg, the trims each logged in some entries only (an optimizer run): no setting
    pkunit.pkeq(
        (None, [0.0, 1.0, 2.0]), scans._run_values([a(96.0), a(96.6, 0.1), a(97.1)])
    )
    # a phase scan
    pkunit.pkeq(
        "cavities/G4/phase", scans._run_values([a(80.0), a(100.0), a(120.0)])[0]
    )
    # a trim in every entry comes first
    pkunit.pkeq(
        "magnets/XCZ1003/bctrl", scans._run_values([a(80.0, 0.0), a(100.0, 0.5)])[0]
    )


def test_sample_data():
    """The AWA sample data, if `$AWA_DATA` names it."""
    import os

    import pytest
    from pykern import pkunit

    from awa_twin_apps import scans

    if not os.environ.get("AWA_DATA"):
        pytest.skip("no $AWA_DATA")
    res = scans.datasets(os.environ["AWA_DATA"])
    pkunit.pkeq(["Yag1_Sol4Scan", "Yag1_SolMScan"], list(res))
    pkunit.pkeq([[70.0], [270.0, 278.0]], [[s.value for s in x] for x in res.values()])
    pkunit.pkok(
        all(s.background for x in res.values() for s in x), "a step has no background"
    )
    r = scans.read(res["Yag1_SolMScan"][0])
    pkunit.pkeq((4, 1200, 1920), r.images.shape)
    pkunit.pkeq((750, 750), r.processed.shape)
    pkunit.pkeq(1000, r.roi["xwidth"])
    pkunit.pkeq(0.047, r.metadata["resolution"])
    pkunit.pkeq(
        {"AWA:Drive:DS1:RB", "AWA:Drive:DS3:RB", "AWA:Drive:DS5:RB"},
        {k for k in r.readbacks if k.startswith("AWA:Drive")},
    )


def _write_data(root):
    """A data directory: `Cam_AScan` at 10 and 20 (in a subdirectory, with decoy files) and
    `Cam_BScan` at 5 without a background. Shots are 3 of 6x8."""
    import h5py
    import numpy

    d = root.join("data", "sub")
    d.ensure(dir=True)
    root.join("data", "README.txt").write("not a scan")
    root.join("data", ".DS_Store").write("")

    def _file(name, shots):
        with h5py.File(str(d.join(name)), "w") as f:
            f["images"] = (numpy.arange(3 * 6 * 8).reshape(3, 6, 8) + shots).astype(
                "uint16"
            )
            f["processed_image"] = numpy.zeros((2, 2), dtype="float32")
            f["PV:A"] = numpy.array([1.0, 2.0, 3.0])
            f["PV:B"] = numpy.array([4.0, 5.0, 6.0])
            f["not_per_shot"] = numpy.array([1.0, 2.0])
            f["images"].attrs[
                "roi"
            ] = "{'xcenter': 4, 'ycenter': 3, 'xwidth': 4, 'ywidth': 2}"
            f["images"].attrs["resolution"] = numpy.float64(0.047)
            f["images"].attrs["screen_name"] = "Cam_BF"
            f["images"].attrs["target_charge"] = numpy.float64(5e-10)

    _file("Cam_AScan_sol_20_100.h5", 0)
    _file("Cam_AScan_sol_10_200.h5", 0)
    _file("Cam_BScan_sol_5_300.h5", 0)
    for name in (
        "Cam_AScan_sol_10_195.5_background.npy",
        "Cam_AScan_sol_20_90_background.npy",
        # another setpoint's, which must not match
        "Cam_AScan_sol_30_199_background.npy",
    ):
        numpy.save(str(d.join(name)), numpy.full((6, 8), 2.0))
    return root.join("data")


def _write_run(root):
    """A data directory with two run files of `save_data()` entries (2 shots of 4x3 [x, y] frames):
    `run_a`, 3 entries, `XCZ1001`'s setpoints 0.5, -1 and 1, and `run_b`, a scan of two comments;
    a file that is not HDF5 and one that holds no entries are decoys."""
    import h5py
    import numpy

    d = root.join("data")
    d.ensure(dir=True)
    d.join("notes.h5").write("not hdf5")
    with h5py.File(str(d.join("empty.h5")), "w") as f:
        f["x"] = 1

    def _entry(f, key, comment, stamp, trim, background):
        g = f.create_group(key)
        g.attrs["comment"] = comment
        g.attrs["timestamp"] = stamp
        g["shot_times"] = numpy.array([1.0, 2.0])
        m = g.create_group("devices/magnets/XCZ1001")
        m["bctrl"] = numpy.full(2, trim)
        m["bact"] = numpy.full(2, trim + 0.1)
        g["devices/magnets/XCZ1001/bctrl"].attrs["pv_name"] = "XCORR:ZONE1:110:BCTRL"
        s = g.create_group("devices/screens/DYG2")
        s.attrs["resolution"] = 0.12
        s.attrs["radius"] = 200.0
        s.attrs["center"] = numpy.array([3.0, 2.0])
        s["yag"] = numpy.ones(2)
        i = g.create_group("images/DYG2")
        i["raw"] = (numpy.arange(24).reshape(2, 4, 3)).astype("uint16")
        i["processed"] = numpy.zeros((2, 4, 3), dtype="float32")
        if background:
            i["background"] = numpy.full((4, 3), 2.0, dtype="float32")

    with h5py.File(str(d.join("run_a.h5")), "w") as f:
        for i, (t, b) in enumerate(((0.5, False), (-1.0, True), (1.0, True))):
            _entry(
                f,
                f"{i:04d}_20261119_20420{i}",
                "centering",
                f"2026-11-19T20:42:{8 + 10 * i:02d}",
                t,
                b,
            )
        f.create_group("xopt")
    with h5py.File(str(d.join("run_b.h5")), "w") as f:
        for i, t in enumerate((-1.0, 0.0, 1.0)):
            _entry(
                f,
                f"{i:04d}_20261119_213437",
                "X scan",
                f"2026-11-19T21:34:{37 + i}",
                t,
                False,
            )
        for i, t in enumerate((0.0, 2.0)):
            _entry(
                f,
                f"{i + 3:04d}_20261119_213537",
                "Y scan",
                f"2026-11-19T21:35:{37 + i}",
                t,
                False,
            )
    return d
