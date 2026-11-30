"""awa_twin_apps.geometry: the circle of a screen in a frame"""


def test_check_and_fit_circle():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import geometry

    r = numpy.random.default_rng(3)
    y, x = numpy.mgrid[0:400, 0:400]
    # a screen: a disc of radius 100 at (200, 210) on a sloping background, with noise and a
    # bright streak across the top that is not a circle
    im = 50.0 + 0.05 * x + 40.0 * (((y - 200) ** 2 + (x - 210) ** 2) < 100**2)
    im[20:30, :] += 300.0
    im = im + 4.0 * r.standard_normal(im.shape)
    c = {"center": [200.0, 210.0], "radius": 100.0, "resolution": 0.1}
    a = geometry.check(im, c)
    pkunit.pkeq("agrees", a["verdict"])
    pkunit.pkok(abs(a["fit"]["radius"] - 100) < 4, "{}", a)
    pkunit.pkok(a["file_strength"] > 0.8 * a["fit"]["strength"], "{}", a)
    # a file circle 30 pixels to the left: the circle is found where it is, and the offset
    # is the fit less the file's, x to the columns
    b = geometry.check(im, {**c, "center": [200.0, 180.0]})
    pkunit.pkeq("differs", b["verdict"])
    pkunit.pkok(abs(b["delta_px"][1] - 30) < 6 and abs(b["delta_px"][0]) < 6, "{}", b)
    pkunit.pkok(abs(b["delta_mm"][0] - 3.0) < 0.6, "{}", b)
    pkunit.pkok(b["file_strength"] < 0.3 * b["fit"]["strength"], "{}", b)
    # noise has no edge
    n = geometry.check(4.0 * r.standard_normal((400, 400)), c)
    pkunit.pkeq("no clear edge", n["verdict"])
