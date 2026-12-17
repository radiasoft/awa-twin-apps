"""awa_twin_apps.laser: cathode files, laser images, and the twin's cathode bunch from a file"""


def test_image_and_with_image():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import laser

    d = pkunit.empty_work_dir()
    # 40 x 60 pixels of 10 um: a bright block in the upper right (high x, high y), the first row the lowest y
    img = numpy.zeros((40, 60))
    img[30:38, 40:56] = 5.0
    img[0, 0] = -3.0
    p = d.join("laser.txt")
    with open(p, "w") as f:
        f.write("x 600.0 0 [um]\ny 400.0 0  [um]\n")
        numpy.savetxt(f, img)
    a = laser.image(str(p))
    pkunit.pkeq((40, 60), a["image"].shape)
    pkunit.pkeq(0.0, a["image"].min())
    pkunit.pkok(
        abs(a["x_mm"][1] - a["x_mm"][0] - 0.01) < 1e-12, "x pixel {}", a["x_mm"][:2]
    )
    pkunit.pkok(
        abs(a["x_mm"].mean()) < 1e-12 and abs(a["y_mm"].mean()) < 1e-12, "centered"
    )
    q = laser.with_image(_particles(20000), a, rms_mm=1.5, seed=1)
    x, y = q.x * 1e3, q.y * 1e3
    pkunit.pkok(
        abs(x.mean()) < 1e-9 and abs(y.mean()) < 1e-9,
        "centroid {} {}",
        x.mean(),
        y.mean(),
    )
    pkunit.pkok(
        abs(numpy.sqrt((x.var() + y.var()) / 2) - 1.5) < 1e-9,
        "rms {} {}",
        x.std(),
        y.std(),
    )
    # the block is 16 pixels wide in x and 8 in y: x's rms twice y's, uniform within it
    pkunit.pkok(abs(x.std() / y.std() - 2) < 0.03, "aspect {}", x.std() / y.std())
    pkunit.pkeq(0.0, float(numpy.abs(q.t - _particles(20000).t).max()))
    with pkunit.pkexcept(ValueError):
        with open(d.join("bad.txt"), "w") as f:
            f.write("x 600.0 0 [furlong]\ny 400.0 0 [um]\n1 2\n3 4\n")
        laser.image(str(d.join("bad.txt")))


def test_write_load_rftrack_bunch():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import laser

    d = pkunit.empty_work_dir()
    p = _particles(500)
    laser.write(p, str(d.join("c.h5")))
    q = laser.load(str(d.join("c.h5")))
    for k in ("x", "y", "px", "py", "pz", "t", "weight"):
        pkunit.pkeq(0.0, float(numpy.abs(getattr(q, k) - getattr(p, k)).max()), k)
    b = laser.rftrack_bunch(q, charge_nc=2.0, n=300)
    m = numpy.asarray(b.get_phase_space("%X %Px %Y %Py %Z %Pz %m %Q %N %t0"))
    pkunit.pkeq(300, len(m))
    pkunit.pkok(numpy.allclose(m[:, 0], p.x[:300] * 1e3), "x")
    pkunit.pkok(numpy.allclose(m[:, 5], p.pz[:300] * 1e-6), "pz")
    pkunit.pkok(numpy.allclose(m[:, 9], p.t[:300] * laser.C * 1e3), "t0")
    pkunit.pkok(
        abs(abs(b.get_total_charge()) * laser.E / 2e-9 - 1) < 1e-9,
        "charge {}",
        b.get_total_charge(),
    )
    with pkunit.pkexcept(ValueError):
        laser.rftrack_bunch(q, n=501)
    n = laser.write_opal(q, str(d.join("c.txt")))
    pkunit.pkeq(500, n)
    t = numpy.loadtxt(str(d.join("c.txt")), skiprows=1)
    pkunit.pkok(numpy.allclose(t[:, 4], p.t), "OPAL's time column")


def _particles(n):
    import numpy

    from awa_twin_apps import laser

    rng = numpy.random.default_rng(3)
    r = 3.34e-3 * numpy.sqrt(rng.random(n))
    a = 2 * numpy.pi * rng.random(n)
    return laser._particle_group(
        x=r * numpy.cos(a),
        y=r * numpy.sin(a),
        z=numpy.zeros(n),
        t=rng.random(n) * 6e-12,
        px=rng.normal(0, 300, n),
        py=rng.normal(0, 300, n),
        pz=numpy.abs(rng.normal(600, 200, n)),
        weight=numpy.full(n, 1.5e-9 / n),
    )
