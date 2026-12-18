"""synthetic_camera: the camera's map, and sizes measured through the data's pipeline

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

MD = {
    "screen_name": "DYG1",
    "center": [320.0, 240.0],
    "radius": 220.0,
    "resolution": 0.1,
}


def test_compare():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import synthetic_camera

    g = numpy.random.default_rng(4)
    c = synthetic_camera.camera(MD)

    def _imp(sx, sy, x0, y0, seed, counts=2.0e5):
        x, y = g.normal(x0, sx, 100000), g.normal(y0, sy, 100000)
        return synthetic_camera.measure(
            synthetic_camera.frames(c, x, y, counts, seed=seed)
        )

    # "data": five steps of a 1.2 x 0.8 mm beam at different places, stacked onto one center
    d = synthetic_camera.stack(
        [_imp(1.2, 0.8, 0.3 * i, -0.2 * i, i) for i in range(5)], MD
    )
    pkunit.pkeq(5, d["n"])
    # the same beam elsewhere fits, at its intensity; one 30% wider does not
    s = synthetic_camera.compare(
        d, synthetic_camera.stack([_imp(1.2, 0.8, 2.0, 1.0, 9)], MD)
    )
    pkunit.pkok(
        s["chi2"] < 3.0 and abs(s["scale"] - 1) < 0.05,
        "{}",
        {k: s[k] for k in ("chi2", "scale", "blocks")},
    )
    w = synthetic_camera.compare(
        d, synthetic_camera.stack([_imp(1.56, 1.04, 2.0, 1.0, 9)], MD)
    )
    pkunit.pkok(w["chi2"] > 5 * s["chi2"], "{} {}", w["chi2"], s["chi2"])
    # the lineouts are centered on the data's beam
    for a in "xy":
        k = numpy.isfinite(s["data_" + a])
        pkunit.pkok(
            abs(numpy.average(s[a + "_mm"][k], weights=s["data_" + a][k])) < 0.15,
            "{}",
            a,
        )
    with pkunit.pkexcept(ValueError):
        synthetic_camera.stack([None], MD)


def test_flat_top():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import synthetic_camera

    # a uniform disc of 7.6 mm radius (a space-charge beam's flat top, 3.8 mm rms) at 2 nC: the Gaussian fit's start
    # from the logarithm has almost no curvature there, and the fit from it ran away (no beam)
    g = numpy.random.default_rng(5)
    r, a = 7.6 * numpy.sqrt(g.random(20000)), 2 * numpy.pi * g.random(20000)
    c = synthetic_camera.camera({**MD, "resolution": 0.116})
    m = synthetic_camera.measure(
        synthetic_camera.frames(
            c, r * numpy.cos(a), r * numpy.sin(a), 3.0e6, level=74.0, noise=3.1
        )
    )
    f = m and m.get("fit")
    pkunit.pkok(f, "no fit of a flat top")
    pkunit.pkok(4.0 < f["sigma_x_mm"] < 6.5 and 4.0 < f["sigma_y_mm"] < 6.5, "{}", f)


def test_map():
    from awa_twin_apps import synthetic_camera as _sc

    # the test's frames are drawn without a camera angle (`synthetic_camera.CAMERAS`' measured ones)
    _sc.CAMERAS = {}
    import numpy
    from pykern import pkunit

    from awa_twin_apps import synthetic_camera

    c = synthetic_camera.camera(MD)
    # AWA's frame (`hints.yaml`: every camera -90): x along the stored frame's first axis, y along its second
    r, k = synthetic_camera.to_pixels(c, 1.0, 2.0)
    pkunit.pkeq((330.0, 260.0), (float(r), float(k)))
    # a camera turned 90 degrees (`pv_map.CAMERA_ROTATIONS_DEG`, here YAG5's for the test) shows the beam's (x, y) as
    # (-y, x)
    from awa_twin_apps import pv_map

    old = pv_map.CAMERA_ROTATIONS_DEG.get("YAG5")
    pv_map.CAMERA_ROTATIONS_DEG["YAG5"] = 90
    try:
        d = synthetic_camera.camera({**MD, "screen_name": "DYG5"})
    finally:
        if old is None:
            del pv_map.CAMERA_ROTATIONS_DEG["YAG5"]
        else:
            pv_map.CAMERA_ROTATIONS_DEG["YAG5"] = old
    r, k = synthetic_camera.to_pixels(d, 1.0, 0.0)
    pkunit.pkok(abs(r - 310.0) < 1e-9 and abs(k - 240.0) < 1e-9, "{} {}", r, k)
    # a further angle, a flip and a scale per axis go there and back
    k = synthetic_camera.CAMERAS.get("DYG2")
    synthetic_camera.CAMERAS["DYG2"] = {
        "angle_deg": 7.0,
        "flip": True,
        "scale_x": 1.1,
        "scale_y": 0.8,
    }
    try:
        e = synthetic_camera.camera({**MD, "screen_name": "DYG2"})
        x, y = numpy.array([0.3, -2.0, 5.0]), numpy.array([1.5, 0.2, -3.0])
        b = synthetic_camera.to_beam(e, *synthetic_camera.to_pixels(e, x, y))
        pkunit.pkok(numpy.allclose(b, (x, y)), "{}", b)
        # the flip mirrors the beam's x, then the angle turns it counterclockwise and the camera's quarter turn (-90)
        # back: from 180 to 187, then 97 degrees
        r, c = synthetic_camera.to_pixels(e, 1.0, 0.0)
        pkunit.pkok(
            abs(numpy.degrees(numpy.arctan2(320.0 - r, c - 240.0)) - 97.0) < 1e-6,
            "{} {}",
            r,
            c,
        )
    finally:
        if k is None:
            del synthetic_camera.CAMERAS["DYG2"]
        else:
            synthetic_camera.CAMERAS["DYG2"] = k


def test_sizes():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import synthetic_camera

    g = numpy.random.default_rng(3)

    def _gauss(sx, sy, tilt_deg, n=200000):
        t = numpy.radians(tilt_deg)
        a, b = g.normal(0, sx, n), g.normal(0, sy, n)
        return a * numpy.cos(t) - b * numpy.sin(t), a * numpy.sin(t) + b * numpy.cos(t)

    def _measure(x, y, counts, md=MD, **kw):
        c = synthetic_camera.camera(md)
        r = synthetic_camera.frames(c, x, y, counts, shots=3, **kw)
        return synthetic_camera.sizes(synthetic_camera.measure(r), c)

    # a tilted Gaussian of 1.2 and 0.7 mm under the clip: the fit, rms10 and the radii are the beam's
    x, y = _gauss(1.2, 0.7, 30.0)
    s = _measure(x, y, 2.0e5)
    f = s["fit"]
    pkunit.pkok(abs(f["tilt_deg"] - 30.0) < 2.0, "{}", f)
    pkunit.pkok(
        abs(f["xx"] - numpy.var(x)) < 0.04 * numpy.var(x)
        and abs(f["yy"] - numpy.var(y)) < 0.04 * numpy.var(y)
        and abs(f["xy"] - numpy.cov(x, y)[0, 1]) < 0.05 * numpy.var(x),
        "{}",
        f,
    )
    pkunit.pkeq(0.0, s["saturated"])
    # a 2-D Gaussian holds half its counts within sqrt(2 ln 2) of its radius, here of the geometric sigma
    r50 = numpy.sqrt(2 * numpy.log(2) * 1.2 * 0.7)
    pkunit.pkok(abs(s["r50"] - r50) < 0.05 * r50, "{} {}", s["r50"], r50)
    # three times brighter, its core saturated: the fit leaves the clipped pixels out and the radii fill them
    t = _measure(x, y, 6.0e5)
    pkunit.pkok(t["saturated"] > 0.01, "{}", t)
    pkunit.pkok(
        abs(t["fit"]["sigma_x"] - f["sigma_x"]) < 0.05 * f["sigma_x"], "{} {}", t, f
    )
    pkunit.pkok(abs(t["r50"] - s["r50"]) < 0.05 * s["r50"], "{} {}", t, s)
    # on a turned camera (YAG5's, turned 90 for the test) the sizes are still the beam's x and y
    from awa_twin_apps import pv_map

    old = pv_map.CAMERA_ROTATIONS_DEG.get("YAG5")
    pv_map.CAMERA_ROTATIONS_DEG["YAG5"] = 90
    try:
        u = _measure(x, y, 2.0e5, md={**MD, "screen_name": "DYG5"})
    finally:
        if old is None:
            del pv_map.CAMERA_ROTATIONS_DEG["YAG5"]
        else:
            pv_map.CAMERA_ROTATIONS_DEG["YAG5"] = old
    pkunit.pkok(
        abs(u["fit"]["sigma_x"] - f["sigma_x"]) < 0.03 * f["sigma_x"], "{} {}", u, f
    )
    pkunit.pkok(abs(u["fit"]["tilt_deg"] - f["tilt_deg"]) < 2.0, "{} {}", u, f)
    # a uniform disk of 3 mm radius: its radii are R sqrt(fraction), which no Gaussian width says
    a, r = g.uniform(0, 2 * numpy.pi, 200000), 3.0 * numpy.sqrt(g.uniform(0, 1, 200000))
    d = _measure(r * numpy.cos(a), r * numpy.sin(a), 5.0e5)
    pkunit.pkok(abs(d["r50"] - 3.0 * numpy.sqrt(0.5)) < 0.1, "{}", d)
    pkunit.pkok(abs(d["r80"] - 3.0 * numpy.sqrt(0.8)) < 0.1, "{}", d)
