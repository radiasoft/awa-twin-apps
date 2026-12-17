"""awa_twin_apps.data_viewer.server: datasets, steps and tables of synthetic run files"""


def test_datasets_step_table():
    import numpy
    from pykern import pkunit

    from awa_twin_apps.data_viewer import server
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    _beam_in_raw(d)
    v = server.Viewer(
        d,
        [
            {
                "name": "DT1",
                "kind": "corrector",
                "zone": 1,
                "z_m": 0.7,
                "width_m": 0.04,
            },
            {"name": "YAG2", "kind": "screen", "zone": 1, "z_m": 6.3, "width_m": 0.05},
            {
                "name": "DT3",
                "kind": "corrector",
                "zone": 1,
                "z_m": 4.3,
                "width_m": 0.04,
            },
        ],
    )
    b = {e["name"]: e for e in v.datasets()["beamline"]}
    pkunit.pkeq(["magnets/XCZ1001/bctrl", "magnets/YCZ1001/bctrl"], b["DT1"]["pvs"])
    pkunit.pkeq(("DYG2", []), (b["YAG2"]["camera"], b["YAG2"]["pvs"]))
    d = {x["scan"]: x for x in v.datasets()["datasets"]}
    pkunit.pkeq(["eyg", "off", "run"], sorted(d))
    pkunit.pkeq(
        ("run", "DYG2", [-1.0, 0.0, 1.0]),
        (d["run"]["kind"], d["run"]["screen"], d["run"]["values"]),
    )
    # the title every viewer's selector shows (`titles.dataset()`, the twin viewer's too)
    pkunit.pkok(d["run"]["title"].startswith("run: "), "{}", d["run"]["title"])
    pkunit.pkok(
        d["off"]["title"].endswith("(RF off: no beam)"), "{}", d["off"]["title"]
    )
    for mode in server.MODES:
        if mode == "background":
            continue
        s = v.step("run", 2, mode, True)
        pkunit.pkeq([200, 160], s["shape"])
    # the fit view is the stack the position and trust are measured on, whatever the page asks: the camera's pixels,
    # masked, cleaned as `preprocess.POSITIONED`, the kept position
    f = v.step("run", 2, "fit", False, None, ("none", False), "beam")
    pkunit.pkeq(
        ("camera", 1, True),
        (f["frame"], f["downsample"], bool(numpy.isnan(f["image"]).any())),
    )
    k = server.preprocess.Store(v._data_dir).dataset("run", v._steps("run"))
    pkunit.pkeq(k["steps"][2]["position"], f["position"])
    s = v.step("run", 2, "improved", True, None, server.preprocess.POSITIONED)
    pkunit.pkeq(s["fit"]["x"], f["fit"]["x"])
    pkunit.pkeq(
        k["trust"][2]["flags"], v.trust("run", 2, server.preprocess.POSITIONED)["flags"]
    )
    # the beam is at column 100 (80 + 20 per ampere), row 110, the center at row 60, column 50
    p = v.step("run", 2, "clean", True)["position"]
    pkunit.pkok(abs(p["column"] - 100) < 1 and abs(p["row"] - 110) < 1, "{}", p)
    pkunit.pkok(abs(p["x"] - 5.0) < 0.2 and abs(p["y"] + 5.0) < 0.2, "{}", p)
    # the mask blanks the frame outside the screen
    pkunit.pkok(numpy.isnan(v.step("run", 2, "raw", True)["image"]).any(), "no mask")
    pkunit.pkok(not numpy.isnan(v.step("run", 2, "raw", False)["image"]).any(), "mask")
    t = v.table("run")
    pkunit.pkeq([-1.0, 0.0, 1.0], t["value"])
    pkunit.pkok(abs(t["pvs"]["beam x [mm]"][2] - 5.0) < 0.2, "{}", t["pvs"])
    pkunit.pkeq(3, len(t["pvs"]["magnets/XCZ1001/bctrl"]))
    # the shots: both have the beam, and the median is the beam's
    r = v.shots("run", 2)
    pkunit.pkeq([0, 1], [x["shot"] for x in r["shots"]])
    pkunit.pkeq([False, False], [x["outlier"] for x in r["shots"]])
    pkunit.pkok(abs(r["median"]["x"] - 5.0) < 0.2, "{}", r["median"])
    pkunit.pkeq(2, v.step("run", 2, "clean", True, 1)["shots"])
    pkunit.pkeq(1, v.step("run", 2, "processed", True, 1)["shot"])
    with pkunit.pkexcept("no shot 5"):
        v.step("run", 2, "raw", True, 5)
    with pkunit.pkexcept("no step 9"):
        v.step("run", 9, "raw", True)
    with pkunit.pkexcept("unknown image mode"):
        v.step("run", 0, "bad", True)
    with pkunit.pkexcept("no dataset"):
        v.table("nope")


def _beam_in_raw(d):
    """The run files' raw frames hold the beam (they are zeros as `_write_run` writes them: the
    beam is in the processed image), on a noisy floor."""
    import h5py
    import numpy

    x, y = numpy.mgrid[0:200, 0:160]
    r = numpy.random.default_rng(1)
    for p in d.listdir("*.h5"):
        with h5py.File(str(p), "r+") as f:
            for k in f:
                im = f[k]["images"][next(iter(f[k]["images"]))]
                a = im["processed"][()].astype("float64")
                del im["raw"]
                im["raw"] = (a + 50 + 3 * r.standard_normal(a.shape)).astype("float32")


def test_outliers():
    from pykern import pkunit

    from awa_twin_apps import beam_image

    def _p(r, c):
        return {"row": r, "column": c, "width_px": 8.0}

    # three or more shots: the one 100 px away is an outlier, so is one without a beam
    pkunit.pkeq(
        [False, False, True, True],
        beam_image._outliers([_p(100, 100), _p(101, 99), _p(200, 100), None]),
    )
    # fewer than three with a beam: only a shot without one
    pkunit.pkeq([False, True], beam_image._outliers([_p(100, 100), None]))
    pkunit.pkeq([False, False], beam_image._outliers([_p(100, 100), _p(200, 100)]))


def test_marks():
    from pykern import pkunit

    from awa_twin_apps import beam_image

    pkunit.pkeq([], beam_image.marks({}))
    pkunit.pkeq(
        ["stale?"],
        beam_image.marks({"untrusted": "stale? (check_data: too near to tell)"}),
    )
    pkunit.pkeq(
        ["marked"],
        beam_image.marks(
            {"untrusted": "no beam on the frame (a streak, by eye 2026-12-14)"}
        ),
    )
    pkunit.pkok("marked" in beam_image.UNTRUSTED, "marked is not untrusted")


def test_median_and_flags():
    import types

    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    # four shots of a 4-pixel-sigma beam on a 640 x 480 frame, screen centered (320, 240) with radius
    # 200 and 0.1 mm a pixel: three at column 250, one 100 pixels off; the first is saturated
    y, x = numpy.mgrid[0:640, 0:480]

    def _shot(row, col, peak=500.0):
        return peak * numpy.exp(-((y - row) ** 2 + (x - col) ** 2) / 2 / 16) + 30

    shots = [_shot(300, 250), _shot(301, 251), _shot(299, 249), _shot(300, 350)]
    shots[0][300:305, 250:255] = 1023.0
    r = types.SimpleNamespace(
        images=numpy.array(shots),
        metadata={"resolution": 0.1, "center": [320.0, 240.0], "radius": 200.0},
    )
    m = beam_image.screen_mask((640, 480), r.metadata)
    p, o = beam_image.shot_positions(r, m)
    pkunit.pkeq([False, False, False, True], o)
    s = beam_image.step_median(p, o)
    pkunit.pkeq((4, 3), (s["shots"], s["good"]))
    pkunit.pkok(abs(s["column"] - 250) < 1 and abs(s["row"] - 300) < 1, "{}", s)
    # x is across, y up: 10 px right of the center is 1 mm, 20 px above it 2 mm
    pkunit.pkok(abs(s["x"] - 1.0) < 0.1 and abs(s["y"] - 2.0) < 0.1, "{}", s)
    pkunit.pkok(s["std_mm"][0] < 0.2, "{}", s)
    # a flag the used shots mostly lack is not the step's: only one of the three is saturated
    pkunit.pkeq([], s["flags"])
    pkunit.pkeq(["saturated"], p[0]["flags"])
    # a beam at the screen's edge is flagged, as is a wide one
    e = beam_image._position(_shot(320, 240 + 185), m, r.metadata)
    pkunit.pkeq(["edge"], e["flags"])
    # a beam much wider than the dataset's others is diffuse, whatever its own width
    f = [[] for _ in range(4)]
    beam_image.untrust(
        f, [(100, 100 + 10 * i, w, True, 500.0) for i, w in enumerate((10, 11, 9, 30))]
    )
    pkunit.pkeq([[], [], [], ["diffuse"]], f)
    # no shot with a beam: no step beam
    pkunit.pkeq(None, beam_image.step_median([None, None], [True, True]))


def test_geometry():
    from pykern import pkunit

    from awa_twin_apps.data_viewer import server
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    _beam_in_raw(d)
    v = server.Viewer(d)
    r = v.geometry()["groups"]
    # the RF-off run is left out; DYG2 and EYG1 have one calibration each
    pkunit.pkeq(["DYG2", "EYG1"], [g["screen"] for g in r])
    pkunit.pkeq([3, 3], [g["steps"] for g in r])
    pkunit.pkeq(["eyg"], r[1]["datasets"])
    pkunit.pkeq(
        {"fit", "file_strength", "delta_px", "delta_mm", "verdict"},
        set(r[0]) & {"fit", "file_strength", "delta_px", "delta_mm", "verdict"},
    )
    g = v.geometry(0)
    pkunit.pkeq((100, 80), (len(g["image"]), len(g["image"][0])))
    with pkunit.pkexcept("no geometry group 5"):
        v.geometry(5)


def test_background_and_pixels():
    import types

    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image
    from awa_twin_apps.data_viewer import server

    r = numpy.random.default_rng(5)
    y, x = numpy.mgrid[0:200, 0:200]

    def _blob(row, col):
        return 400.0 * numpy.exp(-((y - row) ** 2 + (x - col) ** 2) / 2 / 16)

    # a static pattern (a streak) and a beam: a background of the pattern alone is fit to subtract,
    # one that holds the beam (here where the frame's has moved from) is not
    pattern = 60.0 * (abs(y - 40) < 3) + 20.0 * x / 200
    raw = pattern + _blob(110, 100) + 3 * r.standard_normal(x.shape)
    ok, _ = beam_image._background_usable(raw, pattern, None)
    pkunit.pkeq(True, ok)
    ok, n = beam_image._background_usable(raw, pattern + _blob(110, 100), None)
    pkunit.pkeq(False, ok)
    pkunit.pkre("holds the beam", n)
    ok, n = beam_image._background_usable(raw, pattern + _blob(60, 150), None)
    pkunit.pkeq(False, ok)
    # dark current, in the background too: a hot spot saturated in both, brighter than the beam, is fit to subtract
    dark = pattern + numpy.minimum(
        3000.0 * numpy.exp(-((y - 160) ** 2 + (x - 40) ** 2) / 2 / 9), 1023.0
    )
    ok, n = beam_image._background_usable(
        numpy.minimum(dark + _blob(110, 100), 1023.0), dark, None
    )
    pkunit.pkeq(True, ok, "{}", n)
    # a background holding the beam's core leaves a ring
    r2 = (y - 110) ** 2 + (x - 100) ** 2
    ok, n = beam_image._background_usable(
        pattern + 400.0 * numpy.exp(-r2 / 2 / 256),
        pattern + 380.0 * numpy.exp(-r2 / 2 / 100),
        None,
    )
    pkunit.pkeq(False, ok)
    pkunit.pkre("not a disk", n)
    # hot and dead pixels: fixed in every frame, found, and replaced by their neighbors' median; the
    # beam, which moves, is not
    frames = []
    for i in range(5):
        f = 50.0 + 2 * r.standard_normal(x.shape) + _blob(60 + 20 * i, 60 + 20 * i)
        f[10, 10], f[100, 150] = 900.0, 0.0
        frames.append(f)
    bad = beam_image._bad_pixels(frames)
    pkunit.pkeq(
        [(10, 10), (100, 150)], sorted(map(tuple, numpy.argwhere(bad).tolist()))[:2]
    )
    pkunit.pkok(bad[60:70, 60:70].sum() == 0, "the beam is not a pixel")
    pkunit.pkok(
        abs(beam_image._fix_pixels(frames[0], bad)[10, 10] - 50) < 10, "not fixed"
    )
    pkunit.pkeq(None, beam_image._bad_pixels(frames[:2]))
    # a beam that stays put in every frame is not a pixel, however sharp it is
    still = [
        50.0 + 2 * r.standard_normal(x.shape) + _blob(100, 100) * 1.5 for _ in range(5)
    ]
    pkunit.pkok(
        beam_image._bad_pixels(still)[90:110, 90:110].sum() == 0,
        "the beam is not a pixel",
    )
    # the light that stays while the beam moves: each pixel's median over the frames whose beam is away from it is the
    # pattern alone, under the beam too, where the plain median keeps some of it (the beam sits there in two frames)
    moving = [
        pattern + _blob(110 + 15 * i, 30 + 30 * i) + 3 * r.standard_normal(x.shape)
        for i in range(5)
    ]
    moving += [
        pattern + _blob(110, 100) + 3 * r.standard_normal(x.shape) for _ in range(2)
    ]
    pos = [
        {"row": 110 + 15 * i, "column": 30 + 30 * i, "width_px": 4.0} for i in range(5)
    ]
    pos += [{"row": 110, "column": 100, "width_px": 4.0}] * 2
    med = numpy.median(moving, axis=0)
    a, n = beam_image._away(moving, pos, med)
    pkunit.pkeq(None, n)
    pkunit.pkok(
        abs(a[110, 100] - pattern[110, 100]) < 5,
        "away {} pattern {}",
        a[110, 100],
        pattern[110, 100],
    )
    pkunit.pkok(
        abs(a[110, 30] - pattern[110, 30]) < 5,
        "away {} pattern {}",
        a[110, 30],
        pattern[110, 30],
    )
    # too few frames away anywhere: none
    pkunit.pkeq(None, beam_image._away(moving[:3], pos[:3], med)[0])
    # a pixel with too few frames away is the frames' level inside the screen, not over the whole frame (whose dark
    # outside the screen pulls it down)
    sm = numpy.zeros(x.shape, dtype=bool)
    sm[60:160, 0:200] = True
    dark = [numpy.where(sm, f, 0.0) for f in moving]
    a, _ = beam_image._away(dark, pos, numpy.median(dark, axis=0), [sm] * len(dark))
    pkunit.pkok(
        abs(a[110, 30] - numpy.median(numpy.median(dark, axis=0)[sm])) < 1e-9
        or abs(a[110, 30] - pattern[110, 30]) < 10,
        "{}",
        a[110, 30],
    )
    pkunit.pkok(
        numpy.median(a[sm]) > 5, "the level is the screen's: {}", numpy.median(a[sm])
    )
    # a beam wider than its core: its tail (here a second blob beside the core, as DYG2's elongated beam), within its
    # footprint, is not in the frame, though it is beyond 4 widths
    tail = [f + 0.8 * _blob(p["row"], p["column"] + 14) for f, p in zip(moving, pos)]
    a, n = beam_image._away(tail, pos, med)
    pkunit.pkok(
        abs(a[110, 114] - pattern[110, 114]) < 10,
        "away {} pattern {}",
        a[110, 114],
        pattern[110, 114],
    )
    # a beam with light beyond its footprint (here a second spot, apart from it) in most frames, where other frames'
    # beams were: the frame made holds it there, and is not used, and why
    sit = [
        pattern
        + _blob(110, 100)
        + 0.7 * _blob(110, 150)
        + 3 * r.standard_normal(x.shape)
        for _ in range(6)
    ]
    sit += [
        pattern + _blob(110, 150) + 3 * r.standard_normal(x.shape) for _ in range(5)
    ]
    spos = [{"row": 110, "column": 100, "width_px": 4.0}] * 6 + [
        {"row": 110, "column": 150, "width_px": 4.0}
    ] * 5
    a, n = beam_image._away(sit, spos, numpy.median(sit, axis=0))
    pkunit.pkeq(None, a)
    pkunit.pkre("holds the beam", n)
    # `away` is the step's background even when its file's holds the beam (the others are then only the frame's level)
    s = types.SimpleNamespace(
        images=numpy.array([raw]), background=pattern + _blob(110, 100), metadata={}
    )
    c, n = beam_image.cleaner(s, None, ("away", False), {"away": pattern})
    pkunit.pkre("beam was away", n)
    pkunit.pkok(abs(c.prep(raw) - _blob(110, 100)).max() < 15, "away not taken off")
    c, n = beam_image.cleaner(s, None, ("block", False), {"away": pattern})
    pkunit.pkre("holds the beam", n)
    c, n = beam_image.cleaner(s, None, ("away", False), {})
    pkunit.pkre("did not move away", n)
    # the measure's background: `away` where the file's holds the beam, the file's where it is usable
    c, n = beam_image.cleaner(
        s, None, (beam_image.FILE_OR_AWAY, False), {"away": pattern}
    )
    pkunit.pkre("beam was away", n)
    s.background = pattern
    c, n = beam_image.cleaner(
        s, None, (beam_image.FILE_OR_AWAY, False), {"away": pattern + 50.0}
    )
    pkunit.pkok(c.file_background, "the file's background was not usable")
    pkunit.pkok(
        abs(c.prep(raw) - _blob(110, 100)).max() < 15, "the file's not taken off"
    )
    # the options of a query
    pkunit.pkeq(("auto", False), server._options({}))
    pkunit.pkeq(("away", False), server._options({"bg": ["away"]}))
    pkunit.pkeq(
        ("dataset", True), server._options({"bg": ["dataset"], "pixels": ["1"]})
    )
    with pkunit.pkexcept("unknown background"):
        server._options({"bg": ["x"]})


def test_step_options():
    from pykern import pkunit

    from awa_twin_apps.data_viewer import server
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    _beam_in_raw(d)
    v = server.Viewer(d)
    # the options reach the step and the table; with three steps whose beam moves by 20 px a step, the
    # dataset's median can be used, and the note says what was done
    for o in (("block", False), ("none", False), ("dataset", True), ("file", False)):
        r = v.step("run", 2, "clean", True, None, o)
        pkunit.pkok(r["position"] is not None, "no beam with {}", o)
    pkunit.pkre(
        "no file background",
        v.step("run", 2, "clean", True, None, ("file", False))["background_note"],
    )
    t = v.table("run", ("dataset", False))
    pkunit.pkok(
        abs(t["pvs"]["beam x [mm]"][2] - 5.0) < 0.3, "{}", t["pvs"]["beam x [mm]"]
    )


def test_improved():
    import types

    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    r = numpy.random.default_rng(7)
    y, x = numpy.mgrid[0:640, 0:480]

    def _shot(row, col):
        # sigma 6 px across (columns) and 9 px down, a peak of 3000 counts clipped at 1023 as the
        # camera does, on a level of 40
        g = 3000.0 * numpy.exp(-0.5 * (((x - col) / 6.0) ** 2 + ((y - row) / 9.0) ** 2))
        return numpy.minimum(g + 40.0 + 4 * r.standard_normal(x.shape), 1023.0)

    shots = [_shot(300, 250), _shot(302, 247), _shot(298, 253), _shot(300, 420)]
    md = {"resolution": 0.1, "center": [320.0, 240.0], "radius": 220.0}
    s = types.SimpleNamespace(images=numpy.array(shots), metadata=md, background=None)
    m = beam_image.screen_mask((640, 480), md)
    clean = beam_image.cleaner(s, m, ("block", False), {})[0]
    p, o = beam_image.shot_positions(s, m, clean)
    pkunit.pkeq([False, False, False, True], o)
    i = beam_image.improved(s, m, clean, p, o)
    pkunit.pkeq(3, i["shots"])
    f = i["fit"]
    # the shots are shifted to one position, so the sizes are the beam's, not widened by the jitter,
    # and the saturated core is left out of the fit rather than flattening it
    pkunit.pkok(abs(f["row"] - 300) < 2 and abs(f["column"] - 250) < 2, "{}", f)
    pkunit.pkok(
        abs(f["sigma_x"] - 6.0) < 0.6 and abs(f["sigma_y"] - 9.0) < 0.9, "{}", f
    )
    pkunit.pkok(abs(f["sigma_x_mm"] - 0.6) < 0.06, "{}", f)
    pkunit.pkok(f["saturated"] > 0.01, "{}", f)
    pkunit.pkok(abs(f["x"] - 1.0) < 0.2 and abs(f["y"] - 2.0) < 0.2, "{}", f)
    pkunit.pkok(f["rms10_y_mm"] > f["rms10_x_mm"] > 0, "{}", f)
    # no beam: nothing to improve
    pkunit.pkeq(None, beam_image.improved(s, m, clean, [None], [True]))
    # the shift: down and right for positive, vacated pixels 0
    a = numpy.arange(12.0).reshape(3, 4)
    pkunit.pkeq(
        [[0, 0, 0, 0], [0, 0, 1, 2], [0, 4, 5, 6]], beam_image._shift(a, 1, 1).tolist()
    )
    pkunit.pkeq(0.0, beam_image._shift(a, 5, 0).sum())


def test_trust():
    from pykern import pkunit

    from awa_twin_apps import beam_image
    from awa_twin_apps.data_viewer import server
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    _beam_in_raw(d)
    v = server.Viewer(d)
    # a step's own trust is the table's with the fits
    t = v.table("run", beam_image.DEFAULTS, True)
    for i in range(3):
        r = v.trust("run", i)
        pkunit.pkeq(t["flags"][i], r["flags"])
        pkunit.pkeq(t["pvs"]["beam trusted"][i] == 1, r["trusted"])
    pkunit.pkok(v.trust("run", 2)["fit"] is not None, "no fit")
    # the API has it on request
    import json

    q = {"scan": ["run"], "step": ["2"], "mode": ["clean"]}
    pkunit.pkok("trust" not in json.loads(server.api(v, "/api/step", q)), "trust")
    pkunit.pkok(
        "trust" in json.loads(server.api(v, "/api/step", {**q, "trust": ["1"]})),
        "no trust",
    )
    pkunit.pkeq(None, server.api(v, "/index.html", {}))


def test_step_improved():
    from pykern import pkunit

    from awa_twin_apps import beam_image
    from awa_twin_apps.data_viewer import server
    from server_test import _write_run

    d = _write_run(pkunit.empty_work_dir())
    _beam_in_raw(d)
    v = server.Viewer(d)
    r = v.step("run", 2, "improved", True)
    pkunit.pkeq((200, 160), tuple(r["shape"]))
    pkunit.pkok(r["fit"] is not None and r["fit"]["sigma_x"] > 2, "{}", r["fit"])
    pkunit.pkeq(2, r["position"]["good"])
    # the sizes in the beam's frame, which a camera turned by no more than its quarter turn gives as the fit's
    z = r["sizes"]
    pkunit.pkok(
        abs(z["fit"]["sigma_x"] - r["fit"]["sigma_x_mm"])
        < 0.02 * r["fit"]["sigma_x_mm"]
        and z["r80"] > z["r50"] > 0,
        "{} {}",
        z,
        r["fit"],
    )
    # the beam's position in the beam's frame: the camera's x, y turned back by its `CAMERAS` angle (no quarter turn)
    import math

    from awa_twin_apps import synthetic_camera

    t = math.radians(
        synthetic_camera.CAMERAS.get(r["screen"], {}).get("angle_deg", 0.0)
    )
    p, b = r["position"], r["beam_position"]
    x, y = p["x"] * math.cos(t) + p["y"] * math.sin(t), -p["x"] * math.sin(t) + p[
        "y"
    ] * math.cos(t)
    pkunit.pkok(
        abs(b["x"] - x) < 1e-6 and abs(b["y"] - y) < 1e-6, "{} {} {}", r["screen"], b, p
    )
    # which backgrounds act on the step: all, or with no file background free of the beam `away` and `none`
    pkunit.pkok(
        r["backgrounds"] in (list(beam_image.BACKGROUNDS), ["away", "none"]),
        "{}",
        r["backgrounds"],
    )
    c = v.step("run", 2, "clean", True)
    pkunit.pkeq(None, c["fit"])
    pkunit.pkeq(None, c["sizes"])
    # the improved image in the beam's frame: mm axes, the fit's center there; the other views stay the camera's
    f = v.step("run", 2, "improved", True, frame="beam")
    pkunit.pkeq("beam", f["frame"])
    pkunit.pkok(f["axes"]["dx"] > 0 > f["axes"]["dy"], "{}", f["axes"])
    pkunit.pkok(
        abs(f["fit_center"]["x"] - f["beam_position"]["x"]) < 0.2,
        "{} {}",
        f["fit_center"],
        f["beam_position"],
    )
    pkunit.pkeq(("camera", None), (c["frame"], c["axes"]))
    pkunit.pkeq("camera", v.step("run", 2, "clean", True, frame="beam")["frame"])
    with pkunit.pkexcept("unknown frame"):
        v.step("run", 2, "improved", True, frame="x")
    # the fits are made on request: without them no fit columns and no trust, with them both
    t = v.table("run")
    pkunit.pkeq(
        (False, False, False),
        (t["fits"], "beam sigma x [mm]" in t["pvs"], "beam trusted" in t["pvs"]),
    )
    t = v.table("run", beam_image.DEFAULTS, True)
    pkunit.pkeq(
        (True, True, True),
        (t["fits"], "beam sigma x [mm]" in t["pvs"], "beam trusted" in t["pvs"]),
    )
    # a table with the fits serves a request without
    pkunit.pkeq(True, v.table("run")["fits"])


def test_beam_frame():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import synthetic_camera
    from awa_twin_apps.data_viewer import server

    # a camera turned 90 degrees (YAG5's, turned for the test): a beam long in x is long down its rows; in the beam's
    # frame it is long in x again
    from awa_twin_apps import pv_map

    md = {
        "screen_name": "DYG5",
        "center": [320.0, 240.0],
        "radius": 200.0,
        "resolution": 0.1,
    }
    g = numpy.random.default_rng(6)
    old = pv_map.CAMERA_ROTATIONS_DEG.get("YAG5")
    pv_map.CAMERA_ROTATIONS_DEG["YAG5"] = 90
    try:
        c = synthetic_camera.camera(md)
        r = synthetic_camera.frames(
            c,
            g.normal(1.0, 2.0, 100000),
            g.normal(0.0, 0.7, 100000),
            2.0e5,
            level=0.0,
            noise=0.0,
        )
        i = r.images[0]
        rows, cols = numpy.nonzero(i > 0.2 * i.max())
        pkunit.pkok(
            rows.std() > 2 * cols.std(),
            "camera: rows {} cols {}",
            rows.std(),
            cols.std(),
        )
        b, s, a = server._beam_frame(i, None, md)
    finally:
        if old is None:
            del pv_map.CAMERA_ROTATIONS_DEG["YAG5"]
        else:
            pv_map.CAMERA_ROTATIONS_DEG["YAG5"] = old
    pkunit.pkeq(None, s)
    y, x = numpy.nonzero(numpy.nan_to_num(b) > 0.2 * numpy.nanmax(b))
    xm, ym = a["x0"] + x * a["dx"], a["y0"] + y * a["dy"]
    pkunit.pkok(xm.std() > 2 * ym.std(), "beam frame: x {} y {}", xm.std(), ym.std())
    pkunit.pkok(
        abs(xm.mean() - 1.0) < 0.15 and abs(ym.mean()) < 0.15,
        "center {} {}",
        xm.mean(),
        ym.mean(),
    )


def test_gauss_fit_halo():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    y, x = numpy.mgrid[0:640, 0:480]
    r = numpy.random.default_rng(2)
    # a core of sigma 6 and 9 px on a round halo of sigma 35 px with most of the intensity
    g = (
        900.0 * numpy.exp(-0.5 * (((x - 250) / 6.0) ** 2 + ((y - 300) / 9.0) ** 2))
        + 150.0 * numpy.exp(-0.5 * ((x - 250) ** 2 + (y - 300) ** 2) / 35.0**2)
        + 3 * r.standard_normal(x.shape)
    )
    g = beam_image._box(g, 5)
    ok = numpy.ones(g.shape, dtype=bool)
    f = beam_image._gauss_fit(g, ok, 300, 250, 10, halo=True)
    pkunit.pkok(abs(f["sigma_x"] - 6) < 0.6 and abs(f["sigma_y"] - 9) < 0.9, "{}", f)
    pkunit.pkok(abs(f["halo_sigma"] - 35) < 4, "{}", f)
    pkunit.pkok(0.6 < f["halo_fraction"] < 0.95, "{}", f)
    # without it the single Gaussian has to take the halo as part of the beam or a pedestal
    s = beam_image._gauss_fit(g, ok, 300, 250, 10)
    pkunit.pkok("halo_sigma" not in s, "{}", s)
    # a frame without a beam has no fit
    pkunit.pkeq(
        None,
        beam_image._gauss_fit(
            numpy.zeros((200, 200)), numpy.ones((200, 200), bool), 100, 100, 8
        ),
    )


def test_untrust():
    from pykern import pkunit

    from awa_twin_apps import beam_image

    # (row, column, width [px], fitted, peak [counts]): a beam at (100, 100 + 4 per step), 8 px wide, step 4 a
    # 2 px wide thing 150 px away with no fit, step 7 the same place as its neighbors' but unfitted
    found = [(100.0, 100.0 + 4 * i, 8.0, True, 500.0) for i in range(10)]
    found[4] = (250.0, 120.0, 2.0, False, 500.0)
    found[7] = (100.0, 128.0, 8.0, False, 500.0)
    found[9] = None
    flags = [[] for _ in found]
    beam_image.untrust(flags, found)
    pkunit.pkeq(["jump", "no fit"], sorted(flags[4]))
    # unfitted alone is not a jump; a missing beam gets no flag here (it has `no beam` already)
    pkunit.pkeq(["no fit"], flags[7])
    pkunit.pkeq([], flags[9])
    pkunit.pkeq([[]] * 4, flags[:4])
    # a scan that moves the beam far between steps, with the same beam each time, is not jumping
    far = [(100.0 + 60 * i, 100.0, 8.0, True, 500.0) for i in range(6)]
    f2 = [[] for _ in far]
    beam_image.untrust(f2, far)
    pkunit.pkeq([[]] * 6, f2)
    # a step much fainter than the dataset's beam is no beam (its own flags go), and its beam is dropped
    faint = [(100.0, 100.0 + 4 * i, 8.0, True, 500.0) for i in range(6)]
    faint[2] = (100.0, 108.0, 8.0, True, 150.0)
    f3 = [[] for _ in faint]
    f3[2] = ["edge"]
    beam_image.untrust(f3, faint)
    pkunit.pkeq([[], [], ["no beam"], [], [], []], f3)
    pkunit.pkeq(None, faint[2])
    # a run on two cameras (a centering run's): a broad dim beam on one is judged by its own camera's steps, not the
    # other's saturated ones; a faint one among them still is no beam
    two = [(100.0, 100.0 + 4 * i, 8.0, True, 1023.0) for i in range(4)] + [
        (100.0, 100.0 + 4 * i, 30.0, True, 280.0) for i in range(4)
    ]
    two[6] = (100.0, 124.0, 30.0, True, 60.0)
    f4 = [[] for _ in two]
    beam_image.untrust(f4, two, ["DYG3"] * 4 + ["DYG1"] * 4)
    pkunit.pkeq([[]] * 6 + [["no beam"], []], f4)
    pkunit.pkeq(None, two[6])
    # a beam spread wide (2026-12-03's YAG1: a third of the narrow beam's peak, as much light) is the beam
    wide = [(100.0, 100.0 + 4 * i, 9.0, True, 710.0) for i in range(3)] + [
        (100.0, 100.0 + 4 * i, 15.0, True, 260.0) for i in range(3)
    ]
    f6 = [[] for _ in wide]
    beam_image.untrust(f6, wide, ["DYG1"] * 6)
    pkunit.pkeq([[]] * 6, f6)
    # judged among another camera's narrow beams (no cameras given), the broad ones are too wide: untrusted still
    f5 = [[] for _ in two]
    beam_image.untrust(f5, list(two))
    pkunit.pkeq(["diffuse"] * 3, [x[0] for x in f5[4:] if x])
    # the table's `beam trusted`: 1 unless a flag of `UNTRUSTED`
    pkunit.pkok(
        "no fit" in beam_image.UNTRUSTED and "saturated" not in beam_image.UNTRUSTED,
        "{}",
        beam_image.UNTRUSTED,
    )


def test_gauss_fit_angle():
    import math

    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    y, x = numpy.mgrid[0:300, 0:300]
    # an elongated beam, sigma 30 px along a direction 75 degrees from the columns toward the rows (nearly down the
    # image, as a tilted streak) and 6 across: the angle is that of the long axis, whichever the fit started on
    for deg in (75.0, -60.0, 10.0):
        t = math.radians(deg)
        u = (x - 150) * math.cos(t) + (y - 150) * math.sin(t)
        w = -(x - 150) * math.sin(t) + (y - 150) * math.cos(t)
        g = 500.0 * numpy.exp(-0.5 * ((u / 30.0) ** 2 + (w / 6.0) ** 2))
        for start in (6.0, 30.0):
            f = beam_image._gauss_fit(
                beam_image._box(g, 5), numpy.ones(g.shape, dtype=bool), 150, 150, start
            )
            d = (math.degrees(f["angle"]) - deg + 90.0) % 180.0 - 90.0
            pkunit.pkok(
                abs(d) < 5 and f["sigma_major"] > 3 * f["sigma_minor"], "{} {}", deg, f
            )


def test_gauss_fit_center():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    y, x = numpy.mgrid[0:300, 0:300]
    g = 500.0 * numpy.exp(-0.5 * (((x - 160) / 12.0) ** 2 + ((y - 150) / 8.0) ** 2))
    ok = numpy.ones(g.shape, dtype=bool)
    # free, the fit finds the beam; with a center it is fitted about that point and stays there, sizes from the
    # beam's shape on that side
    f = beam_image._gauss_fit(beam_image._box(g, 5), ok, 150, 150, 8)
    pkunit.pkok(abs(f["column"] - 160) < 1, "{}", f)
    c = beam_image._gauss_fit(
        beam_image._box(g, 5), ok, 150, 150, 8, False, None, (152.0, 156.0)
    )
    pkunit.pkeq((152.0, 156.0), (c["row"], c["column"]))
    # with the halo too
    h = beam_image._gauss_fit(
        beam_image._box(g, 5), ok, 150, 150, 8, True, None, (152.0, 156.0)
    )
    pkunit.pkeq((152.0, 156.0), (h["row"], h["column"]))


def test_gauss_fit_negative_pedestal():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    y, x = numpy.mgrid[0:300, 0:300]
    ok = numpy.ones(x.shape, dtype=bool)
    bump = numpy.exp(-0.5 * (((x - 150) / 10.0) ** 2 + ((y - 150) / 10.0) ** 2))
    # a bump on the background is a beam, and so is one on a positive pedestal; a bump of 60 in a hole of -50 is not
    for ped, peak, found in (
        (0.0, 300.0, True),
        (100.0, 300.0, True),
        (-50.0, 60.0, False),
        (-20.0, 300.0, True),
    ):
        f = beam_image._gauss_fit(
            beam_image._box(ped + peak * bump, 5),
            ok,
            150,
            150,
            8,
            False,
            None,
            None,
            0.4,
        )
        pkunit.pkeq(found, f is not None, "{} {} {}", ped, peak, f)


def test_deinterlace():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    # a beam in every other line along axis 1 (the field starting at line 1), the others at the dark level
    y, x = numpy.mgrid[0:60, 0:40]
    beam = 50.0 + 400.0 * numpy.exp(-((y - 30) ** 2 + (x - 20) ** 2) / (2 * 6.0**2))
    frame = beam.copy()
    frame[:, 0::2] = 50.0
    i = beam_image.interlace(frame, None)
    pkunit.pkeq(0, i["dark"])
    pkunit.pkok(i["share"] < 0.01, "{}", i)
    d = beam_image.deinterlace(frame, None)
    # the dark lines are filled from their neighbors: close to the beam, the beam's lines as they were
    pkunit.pkok(numpy.abs(d - beam).max() < 0.05 * 400, "{}", numpy.abs(d - beam).max())
    numpy.testing.assert_array_equal(d[:, 1::2], frame[:, 1::2])
    # a frame with both fields lit is left alone
    pkunit.pkeq(None, beam_image.interlace(beam, None))
    pkunit.pkok(beam_image.deinterlace(beam, None) is beam, "changed")


def test_deinterlace_background():
    import numpy
    import types
    from pykern import pkunit

    from awa_twin_apps import beam_image

    # beam and dark current both in the field starting at line 1 (axis 1), as the camera records them; the file's
    # background is the dark current alone, interlaced the same way
    y, x = numpy.mgrid[0:120, 0:80]
    beam = 400.0 * numpy.exp(-((y - 60) ** 2 + (x - 25) ** 2) / (2 * 5.0**2))
    dark = 150.0 * numpy.exp(-((y - 60) ** 2 + (x - 60) ** 2) / (2 * 12.0**2))
    bg = 50.0 + dark
    bg[:, 0::2] = 50.0
    frame = 50.0 + dark + beam
    frame[:, 0::2] = 50.0
    r = types.SimpleNamespace(images=frame[None], background=bg)
    clean, note = beam_image.cleaner(r, None, ("file", False), {})
    pkunit.pkeq("the file's background", note)
    p = clean.prep(frame)
    # the dark current is taken off both fields: no comb of it is left away from the beam
    pkunit.pkok(
        numpy.abs(p[:, 45:]).max() < 0.05 * 150, "{}", numpy.abs(p[:, 45:]).max()
    )
    # the field is `like`'s: a frame with both fields lit leaves the background alone
    pkunit.pkok(beam_image.deinterlace(bg, None, 50.0 + dark + beam) is bg, "changed")


def test_background_broad_beam():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import beam_image

    # a broad beam (sigma 50 px) on dark current the file's background holds as well: usable, though the frames
    # cleaned of their blocks' medians dip beside it (a hole of 26% of the peak there)
    y, x = numpy.mgrid[0:300, 0:300]
    g = numpy.random.default_rng(1)
    dark = 100.0 + 60.0 * numpy.exp(-((y - 200) ** 2 + (x - 90) ** 2) / (2 * 30.0**2))
    beam = 500.0 * numpy.exp(-((y - 150) ** 2 + (x - 150) ** 2) / (2 * 50.0**2))
    bg = dark + 3 * g.standard_normal(dark.shape)
    raw = dark + beam + 3 * g.standard_normal(dark.shape)
    pkunit.pkeq(
        (True, "the file's background"), beam_image._background_usable(raw, bg, None)
    )
    # a background holding the beam elsewhere leaves a hole as deep as the beam
    moved = dark + 500.0 * numpy.exp(-((y - 80) ** 2 + (x - 220) ** 2) / (2 * 25.0**2))
    pkunit.pkeq(False, beam_image._background_usable(raw, moved, None)[0])


def test_back_mounted_resolution():
    from pykern import pkunit

    from awa_twin_apps import beam_image

    # DYG5 is mounted in the back of its holder (44.5 mm across, not 50): its pixels are smaller than its file's
    pkunit.pkeq(
        0.12 * 44.5 / 50.0,
        beam_image.resolution({"screen_name": "DYG5", "resolution": 0.12}),
    )
    pkunit.pkeq(
        0.12, beam_image.resolution({"screen_name": "DYG4", "resolution": 0.12})
    )
    pkunit.pkeq(None, beam_image.resolution({"screen_name": "DYG5"}))
