"""preprocess: each dataset measured once, kept in a file, made again when the data or the code changes

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_default_dir():
    """The store beside the data, `awa-data`'s `awa-preprocessed`, its days' too; a store inside the data left out of
    its datasets"""
    import pathlib
    import shutil

    from pykern import pkunit

    from awa_twin_apps import preprocess, scans
    from server_test import _write_run

    w = pkunit.empty_work_dir()
    d = pathlib.Path(w)
    pkunit.pkeq(d / "awa-preprocessed", preprocess.default_dir(d / "awa-data"))
    pkunit.pkeq(d / "exp-preprocessed", preprocess.default_dir(d / "exp"))
    pkunit.pkeq(d / "data-preprocessed", preprocess.default_dir(d / "data"))
    # a day's directory in a shared one shares its store
    pkunit.pkeq(d / "awa-preprocessed", preprocess.default_dir(d / "awa-data" / "day1"))
    # a day's directory, `data`, in the shared one
    r = pathlib.Path(_write_run(w.join("awa-data").ensure(dir=True)))
    n = set(scans.datasets(d / "awa-data"))
    # a store inside the shared directory (`--out`, or a day's from before the days shared one), holding a copy of a run
    # file
    shutil.copytree(r, d / "awa-data" / "data-preprocessed")
    pkunit.pkeq(n, set(scans.datasets(d / "awa-data")))


def test_meaning():
    """A file's comments, docstrings and layout are not in `implementation()`'s hash; its code and values are"""
    import pathlib

    from pykern import pkunit

    from awa_twin_apps import preprocess

    d = pathlib.Path(pkunit.empty_work_dir())

    def _m(name, text):
        p = d / name
        p.write_text(text)
        return preprocess._meaning(p, p.stat().st_mtime_ns + len(text))

    a = _m("a.py", 'def f(x):\n    """f"""\n    return x + 1\n')
    pkunit.pkeq(
        a,
        _m(
            "b.py",
            'def f(x):\n    """another"""\n    # a comment\n    return (x\n        + 1)\n',
        ),
    )
    pkunit.pkok(a != _m("c.py", "def f(x):\n    return x + 2\n"), "a code change")
    y = _m("a.yaml", "# hints\n2026-11-19:\n  a: 1  # one\n")
    pkunit.pkeq(y, _m("b.yaml", "2026-11-19: {a: 1}\n"))
    pkunit.pkok(y != _m("c.yaml", "2026-11-19: {a: 2}\n"), "a value change")


def test_missing():
    from awa_twin_apps import synthetic_camera as _sc

    _sc.CAMERAS = {}
    import os

    from pykern import pkunit

    from awa_twin_apps import preprocess, scans
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    out = pkunit.work_dir().join("pre")
    # the viewers refuse data not preprocessed, and say what to run
    pkunit.pkre(
        "3 of 3 datasets not preprocessed.*run `awa-preprocess .*` first",
        preprocess.missing(d, out),
    )
    preprocess._make(d, out, "run", False)
    pkunit.pkre("2 of 3 datasets", preprocess.missing(d, out))
    for n in scans.datasets(d):
        preprocess._make(d, out, n, False)
    pkunit.pkeq(None, preprocess.missing(d, out))
    # the data changed: stale
    t = scans.datasets(d)["run"][0].path.stat().st_mtime_ns + 10**9
    os.utime(scans.datasets(d)["run"][0].path, ns=(t, t))
    pkunit.pkre("not preprocessed or stale", preprocess.missing(d, out))


def test_store():
    from awa_twin_apps import synthetic_camera as _sc

    # the test's frames are drawn without a camera angle (`synthetic_camera.CAMERAS`' measured ones)
    _sc.CAMERAS = {}
    import os

    import numpy
    from pykern import pkunit

    from awa_twin_apps import preprocess, scans
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    steps = scans.datasets(d)["run"]
    out = pkunit.work_dir().join("pre")
    s = preprocess.Store(d, out)
    r = s.dataset("run", steps)
    p = s._path("run", "")
    pkunit.pkok(p.exists(), "no file {}", p)
    pkunit.pkeq(len(steps), len(r["steps"]))
    pkunit.pkeq(len(steps), len(r["trust"]))
    m = r["steps"][2]
    pkunit.pkeq(("improved", "YAG2"), (m["image_kind"], m["twin_screen"]))
    pkunit.pkok(abs(m["position_mm"]["x"] - 5.0) < 0.1, "{}", m["position_mm"])
    # the images are read when asked for, and are what `measure()` makes
    pkunit.pkeq(False, "image" in m)
    preprocess.load(m)
    v, image, screen = preprocess.measure(steps[2], s.frames("run", steps))
    pkunit.pkok(
        numpy.allclose(m["image"], image) and numpy.allclose(m["screen_image"], screen),
        "images differ",
    )
    pkunit.pkeq(v["fit"]["sigma_x"], m["fit"]["sigma_x"])
    # the stack the fit is of, in the camera's pixels, with its saturated pixels
    k = preprocess.stack(m)
    pkunit.pkeq(v["fit"]["x"], k["fit"]["x"])
    pkunit.pkeq(k["image"].shape, k["saturated"].shape)
    pkunit.pkok(v["sizes"] is not None, "no sizes")
    # the position is the shots' cores cleaned as `POSITIONED`, in the beam's frame
    pkunit.pkok(
        abs(v["position"]["column"] - 100) < 1 and abs(v["position"]["row"] - 110) < 1,
        "{}",
        v["position"],
    )
    # the beam's frame is the camera's x, y (AWA's frame) with its small angle taken back: none for YAG2
    pkunit.pkok(
        abs(v["position_mm"]["x"] - v["position"]["x"]) < 1e-6
        and abs(v["position_mm"]["y"] - v["position"]["y"]) < 1e-6,
        "{} {}",
        v["position_mm"],
        v["position"],
    )
    # another store reads the file as it is
    t = p.stat().st_mtime_ns
    preprocess.Store(d, out).dataset("run", steps)
    pkunit.pkeq(t, p.stat().st_mtime_ns)
    # the data changed: made again
    os.utime(steps[0].path, ns=(t + 10**9, t + 10**9))
    preprocess.Store(d, out).dataset("run", scans.datasets(d)["run"])
    pkunit.pkok(p.stat().st_mtime_ns != t, "not made again for new data")
    # the code changed: made again
    t = p.stat().st_mtime_ns
    v0 = preprocess.VERSION
    preprocess.VERSION = v0 + 1
    try:
        preprocess.Store(d, out).dataset("run", scans.datasets(d)["run"])
        pkunit.pkok(p.stat().st_mtime_ns != t, "not made again for new code")
    finally:
        preprocess.VERSION = v0
    # the whole screen is cut where the beam is measured: a ring at the rim (the holder's) is not in it
    ring = numpy.zeros((200, 200))
    yy, xx = numpy.mgrid[0:200, 0:200]
    ring[numpy.abs(numpy.hypot(yy - 100, xx - 100) - 79) < 1.5] = 500.0
    md = {"center": [100.0, 100.0], "radius": 80.0}
    pkunit.pkeq(0.0, float(preprocess._screen(ring, md).max()))
    ring[100, 100] = 7.0
    pkunit.pkeq(7.0, float(preprocess._screen(ring, md).max()))
    # the twin viewer's images are in the beam's frame, the small angle taken back too: a spot at the beam's (2, 1) mm
    # on DYG3's camera (turned -2.2 deg) is at (2, 1) mm in both, the window's center the beam's position
    from awa_twin_apps import synthetic_camera

    md3 = {
        "screen_name": "DYG3",
        "center": [100.0, 100.0],
        "radius": 80.0,
        "resolution": 0.1,
    }
    # (the test's frames above are drawn without the cameras' angles)
    synthetic_camera.CAMERAS = {"DYG3": {"angle_deg": -2.2}}
    c = synthetic_camera.camera(md3)
    rr, cc = synthetic_camera.to_pixels(c, 2.0, 1.0)
    spot = numpy.exp(-((yy - rr) ** 2 + (xx - cc) ** 2) / 8.0)
    w, sc = preprocess._beam_frame(spot, md3, {"x": 2.0, "y": 1.0})
    i = numpy.unravel_index(sc.argmax(), sc.shape)
    n = (sc.shape[0] - 1) // 2
    pkunit.pkeq((n - 10, n + 20), (int(i[0]), int(i[1])))
    pkunit.pkeq(
        (preprocess.WINDOW_PX, preprocess.WINDOW_PX),
        tuple(int(x) for x in numpy.unravel_index(w.argmax(), w.shape)),
    )
    # what the frames share, for the data viewers
    f = s.frames("run", steps)
    pkunit.pkeq(len(steps), f["frames"])
    pkunit.pkok(f["median"] is not None and f["median"].ndim == 2, "{}", f)
