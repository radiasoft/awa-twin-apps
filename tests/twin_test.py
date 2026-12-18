"""awa_twin_apps.twin: comparing a beam with a camera image, and running the AWA twin"""

# test_twin_run()'s macroparticles
_TWIN_PARTICLES = 300


def test_gun_3d():
    """AWA's 3D gun map converted (utils/field_maps_3d.py) and built (zone_model._gun_3d): cropped to the cathode's
    side, scaled to the 1D gun's peak and turned to its phase, an RF_FieldMap_1d of the same on-axis Ez
    """
    import importlib.util
    import pathlib
    import sys

    import numpy
    from pykern import pkunit
    from pykern.pkcollections import PKDict

    from awa_twin_apps import twin

    sys.path.insert(0, str(twin.twin_dir(None)))
    import RF_Track as rft
    import zone_model

    u = importlib.util.spec_from_file_location(
        "field_maps_3d",
        pathlib.Path(__file__).parents[1] / "utils" / "field_maps_3d.py",
    )
    c = importlib.util.module_from_spec(u)
    u.loader.exec_module(c)
    d = pathlib.Path(pkunit.empty_work_dir())
    # a 10 mm grid, x and y +-30 mm, z +-20 mm: Ez on the cathode's side only, turned 0.7 rad, B a standing wave's
    g = (
        numpy.linspace(-0.03, 0.03, 7),
        numpy.linspace(-0.03, 0.03, 7),
        numpy.linspace(-0.02, 0.02, 5),
    )
    x, y, z = (a.ravel() for a in numpy.meshgrid(*g, indexing="ij"))
    ez = 3e7 * numpy.cos(z / 0.04) * (1 - (x**2 + y**2)) * numpy.exp(0.7j)

    def _write(behind):
        e = numpy.where((z >= 0) | behind, ez, 0)
        for n, f in (("E", [0 * e, 0 * e, e]), ("B", [1e-9j * e, 0 * e, 0 * e])):
            a = numpy.column_stack(
                [x, y, z, *(v.real for v in f), *(v.imag for v in f)]
            )
            (d / c.FILES[n]).write_text(
                "x y z ...\n7 7 5\n"
                + "\n".join(" ".join(f"{v:.9g}" for v in r) for r in a)
                + "\n"
            )

    _write(False)
    f = numpy.load(c.convert(d, d / "out"))
    # +-20 mm of 10 mm steps, and z from the cathode
    pkunit.pkeq((5, 5, 3, 3), f["E"].shape)
    pkunit.pkeq(-0.02, round(float(f["x0_m"]), 9))
    s = PKDict(
        rescale_mode="peak",
        target_field=8e7,
        cubic=False,
        frequency_hz=1.3e9,
        phase_deg=0.0,
    )
    e = zone_model._gun_3d(s, d / "out")
    o = rft.RF_FieldMap_1d(
        (8e7 * numpy.cos(g[2][2:] / 0.04)).astype(complex), 0.01, 0.02, 1.3e9, +1
    )
    for t in (0.0, 50.0, 100.0):
        pkunit.pkok(
            abs(e.get_field(0, 0, 5, t)[0][2] - o.get_field(0, 0, 5, t)[0][2])
            < 1e-3 * 8e7,
            "t={} 3d={} 1d={}",
            t,
            e.get_field(0, 0, 5, t)[0],
            o.get_field(0, 0, 5, t)[0],
        )
    with pkunit.pkexcept(ValueError):
        zone_model._gun_3d(PKDict(s, rescale_mode="factor"), d / "out")
    # field behind the cathode is not dropped
    _write(True)
    with pkunit.pkexcept(ValueError):
        c.convert(d, d / "out")


def test_image_stats():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import twin

    rng = numpy.random.default_rng(1)
    r, c = 200, 300
    y, x = numpy.mgrid[0:r, 0:c]
    # centroid (+10, -5) pixels from the center, sigma 12 (x) and 20 (y) pixels
    cx, cy = (c - 1) / 2 + 10, (r - 1) / 2 - 5
    image = 1000 * numpy.exp(-((x - cx) ** 2 / 2 / 12**2 + (y - cy) ** 2 / 2 / 20**2))
    # an offset and a noise floor, with negatives as after a background subtraction
    image = image + 30 + rng.normal(0, 8, image.shape)
    s = twin.image_stats(image, 0.05)
    pkunit.pkok(abs(s["centroid_x_mm"] - 0.5) < 0.01, "centroid x {}", s)
    pkunit.pkok(abs(s["centroid_y_mm"] + 0.25) < 0.01, "centroid y {}", s)
    pkunit.pkok(abs(s["rms_x_mm"] / (12 * 0.05) - 1) < 0.03, "rms x {}", s)
    pkunit.pkok(abs(s["rms_y_mm"] / (20 * 0.05) - 1) < 0.03, "rms y {}", s)
    # the counts of a gaussian: 1000 * 2 pi sigma_x sigma_y, less what is outside the window
    pkunit.pkok(
        abs(s["counts"] / (1000 * 2 * numpy.pi * 12 * 20) - 1) < 0.02, "counts {}", s
    )
    # no beam, a flat frame: no centroid or size
    s = twin.image_stats(numpy.full((r, c), 30.0), 0.05)
    pkunit.pkeq((0.0, None, None), (s["counts"], s["centroid_x_mm"], s["rms_y_mm"]))
    # one bright pixel: a beam of no size
    s = twin.image_stats(numpy.where((y == 100) & (x == 150), 31.0, 30.0), 0.05)
    pkunit.pkeq((1.0, 0.0), (s["counts"], s["rms_y_mm"]))


def test_misalignments():
    """A quad offset 1 mm steers the beam by its kick (turned by twice its roll), and a roll couples the planes; a misalignment the twin cannot
    have is refused before it builds. Two builds and two tracks of 300 macroparticles, about 40 s: only with
    `$AWA_TWIN_TEST` set."""
    import math
    import os

    import pytest
    from pykern import pkunit

    from awa_twin_apps import twin

    with pkunit.pkexcept("not an element of the twin"):
        twin.Twin(n_particles=300, misalignments={"DQ99": {"dx_mm": 1.0}})
    with pkunit.pkexcept("not one of"):
        twin.Twin(n_particles=300, misalignments={"DQ1": {"dx": 1.0}})
    with pkunit.pkexcept("gun's tilt is its own"):
        twin.Twin(n_particles=300, misalignments={"Gun": {"dx_mm": 1.0}})
    if not os.environ.get("AWA_TWIN_TEST"):
        pytest.skip("the twin's tracking: set $AWA_TWIN_TEST")
    k = {"DQ1_K1": 2.0}
    a = twin.Twin(n_particles=300, threads=4).run(k, "YAG5")
    t = twin.Twin(
        n_particles=300,
        threads=4,
        misalignments={"DQ1": {"dx_mm": 1.0, "roll_mrad": 400.0}},
    )
    b = t.run(k, "YAG5")
    # thin lens: K1 L dx over the drift to YAG5 (DQ1 0.1016 m long, its centre 4.28 m before YAG5): 0.86 mm, the kick
    # turned by twice the roll, cos(0.8) of it in x
    p = t.positions()
    e = 2.0 * 0.1016 * 1.0 * (p["YAG5"] - p["DQ1"] - 0.0508) * math.cos(0.8)
    d = b.x_mm.mean() - a.x_mm.mean()
    pkunit.pkok(
        abs(d / e - 1) < 0.15, "DQ1 1 mm off moved the beam {} mm, the kick's {}", d, e
    )
    # the roll couples the beam's larger y into x (x rms 0.41 to 0.58 mm, y 0.71 to 0.64, 2026-12-14)
    pkunit.pkok(
        b.x_mm.std() > 1.25 * a.x_mm.std() and b.y_mm.std() < a.y_mm.std(),
        "the roll did not couple: x rms {} {}, y rms {} {}",
        a.x_mm.std(),
        b.x_mm.std(),
        a.y_mm.std(),
        b.y_mm.std(),
    )
    pkunit.pkeq({"DQ1": {"dx_mm": 1.0, "roll_mrad": 400.0}}, t.misalignments)


def test_zone2_rotation():
    """A zone 2 element is rotated by its angle about its center, as AWA's own zone 2 places it (RF-Track's
    `Lattice.append(..., "center")`): the entrance moves by half the length times the angle.
    """
    import math
    import sys

    import numpy
    from pykern import pkunit

    from awa_twin_apps import twin

    sys.path.insert(0, str(twin.TWIN_DIR))
    import zone_model

    m = zone_model._load_generated_module("zone2_source")
    zone_model._misalign(m, {"DQ1": {"pitch_mrad": 50.0, "dx_mm": 1.0}})
    i = [s.name for s in m.ELEMENTS].index("DQ1")
    l = m.ELEMENTS[i].l
    o = m.build_beamline().get_elements_offsets()[i]
    # (x, y, z) of the entrance [mm], then the rotation as a quaternion (w, x, y, z)
    pkunit.pkok(
        abs(2 * math.acos(o[3]) - 0.05) < 1e-9,
        "rotated {} rad, not 0.05",
        2 * math.acos(o[3]),
    )
    pkunit.pkok(abs(o[4] - math.sin(0.025)) < 1e-9, "not about x: {}", o[3:])
    pkunit.pkok(abs(o[0] - 1.0) < 1e-9, "x {} mm, not 1", o[0])
    pkunit.pkok(
        abs(abs(o[1]) - 1000 * l / 2 * math.sin(0.05)) < 1e-6,
        "the entrance's y {} mm: not about the center",
        o[1],
    )
    pkunit.pkok(
        numpy.all(m.build_beamline().get_elements_offsets()[i + 1, :3] == 0),
        "the next element moved",
    )


def test_particle_stats_and_render():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import twin

    b = twin.Beam(
        x_mm=numpy.array([-1.0, 1.0, 1.0, 3.0]),
        y_mm=numpy.array([0.0, 0.0, 0.5, -0.5]),
        charge_pc=12.0,
    )
    s = twin.particle_stats(b)
    pkunit.pkeq(4.0, s["counts"])
    pkunit.pkeq(1.0, s["centroid_x_mm"])
    pkunit.pkeq(12.0, s["charge_pc"])
    # 10x20 pixels of 0.5 mm: x in [-5, 5), y in [-2.5, 2.5)
    im = twin.render(b, 0.5, (10, 20))
    pkunit.pkeq((10, 20), im.shape)
    pkunit.pkeq(4.0, im.sum())
    # x = 3.0 is column 16, y = -0.5 is row 4
    pkunit.pkeq(1.0, im[4, 16])


def test_render_matches_particles():
    """A dense beam rendered as an image has the sizes of its particles."""
    import numpy
    from pykern import pkunit

    from awa_twin_apps import twin

    rng = numpy.random.default_rng(2)
    n = 400_000
    b = twin.Beam(
        x_mm=rng.normal(0.3, 1.2, n), y_mm=rng.normal(-0.2, 0.8, n), charge_pc=1.0
    )
    s = twin.particle_stats(b)
    r = twin.image_stats(twin.render(b, 0.05, (400, 400)), 0.05)
    for k in ("centroid_x_mm", "centroid_y_mm"):
        pkunit.pkok(abs(r[k] - s[k]) < 0.02, "{} {} {}", k, r, s)
    for k in ("rms_x_mm", "rms_y_mm"):
        pkunit.pkok(abs(r[k] / s[k] - 1) < 0.02, "{} {} {}", k, r, s)


def test_sample_beam_sizes():
    """The processed images of the AWA sample data, if `$AWA_DATA` names it: a beam of a few mm
    at the window's center."""
    import os

    import pytest
    from pykern import pkunit

    from awa_twin_apps import scans, twin

    if not os.environ.get("AWA_DATA"):
        pytest.skip("no $AWA_DATA")
    for steps in scans.datasets(os.environ["AWA_DATA"]).values():
        for s in steps:
            r = scans.read(s)
            m = twin.image_stats(r.processed, r.metadata["resolution"])
            for k in ("rms_x_mm", "rms_y_mm"):
                pkunit.pkok(2.0 < m[k] < 6.0, "{} {} {}", s.path.name, k, m)
            for k in ("centroid_x_mm", "centroid_y_mm"):
                pkunit.pkok(abs(m[k]) < 0.5, "{} {} {}", s.path.name, k, m)


def test_settings():
    import datetime
    import types

    import numpy
    from pykern import pkunit

    from awa_twin_apps import hints, pv_map

    d = types.SimpleNamespace(
        readbacks={
            "AWA:Drive:DS1:RB": numpy.array([552.0, 553.0]),
            "AWA:Drive:DS3:RB": numpy.array([270.0, 270.0]),
            "AWAVXI11ICT:Ch1": numpy.array([5.0e-10, 5.2e-10]),
        },
        # a day whose charge is the ICT's (`hints.charge_scale()`)
        step=types.SimpleNamespace(
            time=datetime.datetime(2026, 11, 19, 22).timestamp()
        ),
    )
    s = pv_map.settings(d)
    # the charge is the ICT's mean, in pC
    pkunit.pkok(abs(s.pop("charge_pC") - 510.0) < 1e-6, "{}", s)
    # the gun's solenoids' currents calibrated (`hints.yaml` `gun_solenoids`)
    g = hints.gun_solenoid_scale()
    pkunit.pkeq({"SolBF_current": 552.5 * g, "SolM_current": 270.0 * g}, s)
    del d.readbacks["AWAVXI11ICT:Ch1"]
    pkunit.pkeq(
        {"SolBF_current": 552.5 * g, "SolM_current": 270.0 * g}, pv_map.settings(d)
    )


def test_settings_run():
    import datetime
    import types

    import numpy
    from pykern import pkunit

    from awa_twin_apps import twin

    from awa_twin_apps import pv_map

    d = types.SimpleNamespace(
        readbacks={
            "magnets/BFSol/bact": numpy.array([551.0, 553.0]),
            "magnets/BFSol/bctrl": numpy.array([0.0, 0.0]),
            "magnets/SLZ1002/bact": numpy.array([1.5, 1.5]),
            "magnets/XCZ1001/bctrl": numpy.array([-1.0, -1.0]),
            # a readback near the setpoint leaves it; one far from it (a stale setpoint) is taken
            "magnets/XCZ1001/bact": numpy.array([-0.94, -0.95]),
            "magnets/YCZ1001/bctrl": numpy.array([-1.0, -1.0]),
            "magnets/YCZ1001/bact": numpy.array([0.04, 0.04]),
            "magnets/YCZ1003/bctrl": numpy.array([0.5, 0.5]),
            "magnets/XCZ2001/bctrl": numpy.array([2.0, 2.0]),
            # zone 2's trims and quads (K1 from the readback, the sign `hints.quad_sign()`'s); zone 1's XC trims drive y,
            # XCZ2001 and XCZ2002 DT7's and DT8's x (`pv_map.RUN_TRIMS`, AWA's frame)
            "magnets/XCZ2002/bctrl": numpy.array([1.0, 1.0]),
            "magnets/QDZ2001/bact": numpy.array([0.0, 0.0]),
            "magnets/QDZ2004/bact": numpy.array([0.04, 0.04]),
            # not mapped: the dipole and the cavities that are on
            "magnets/DPZ2001/bact": numpy.array([-7.5, -7.5]),
            # the charge, in coulombs, to the nearest 100 pC
            "icts/ICT1/charge_nC": numpy.array([1.93e-9, 1.97e-9]),
            "cavities/K2/phase": numpy.array([77.0, 77.0]),
        },
        # a day whose charge is the ICT's (`hints.charge_scale()`)
        step=types.SimpleNamespace(
            time=datetime.datetime(2026, 11, 19, 22).timestamp()
        ),
    )
    k = pv_map.TRIM_T_MM_PER_A
    pkunit.pkeq(
        {
            "SolBF_current": pv_map.solenoid_current("SolBF", 552.0),
            "SolL2_current": pv_map.solenoid_current("SolL2", 1.5),
            "DT1_strength_y": -k,
            "DT1_strength_x": 0.04 * k,
            "DT3_strength_x": 0.5 * k,
            "DT7_strength_x": 2.0 * k,
            "DT8_strength_x": k,
            "DQ1_K1": 0.0,
            "DQ4_K1": -0.04 * pv_map.quad_k1_per_unit("QDZ2004"),
            "charge_pC": 2000.0,
        },
        pv_map.settings(d),
    )
    # every mapped knob is one the viewer can run
    pkunit.pkok(
        set(pv_map.settings(d)) <= set(twin.KNOBS),
        "{}",
        set(pv_map.settings(d)) - set(twin.KNOBS),
    )


def test_twin_dir():
    from pykern import pkunit

    from awa_twin_apps import twin

    with pkunit.pkexcept("no zone_model.py"):
        twin.twin_dir(pkunit.empty_work_dir())


def test_twin_run():
    """The AWA twin at 300 macroparticles, if `lume_rftrack` is a source tree with it. About 35 s: only with
    `$AWA_TWIN_TEST` set (the rest of the tests take seconds)."""
    import math
    import os

    import pytest
    from pykern import pkunit

    from awa_twin_apps import hints, twin

    if not os.environ.get("AWA_TWIN_TEST"):
        pytest.skip("the twin's tracking: set $AWA_TWIN_TEST")
    try:
        t = twin.Twin(n_particles=_TWIN_PARTICLES, threads=4)
    except ValueError:
        pytest.skip("no AWA twin directory")
    # the drawn elements: in order of position, with the gun's solenoids and the camera's screen
    e = t.elements()
    pkunit.pkeq(sorted(x["z_m"] for x in e), [x["z_m"] for x in e])
    k = {x["name"]: x["kind"] for x in e}
    pkunit.pkeq(
        ["solenoid", "cavity", "screen"], [k["SolBF"], k["Gun"], k[twin.SCREEN]]
    )
    # zone 2's too, past zone 1's, at their positions from the cathode
    z = {x["name"]: x["z_m"] for x in e}
    pkunit.pkeq(("corrector", "screen"), (k["DT8"], k["YAG5"]))
    pkunit.pkok(z["YAG4"] < z["DT8"] < z["YAG5"], "{}", z)
    pkunit.pkok(all(x["width_m"] > 0 for x in e), "{}", e)
    # a field map where its field is, as the layout places it (L1's at 1.1875 m, its file starts at 0.584)
    pkunit.pkok(abs(z["L1"] - 1.1875) < 1e-3, "{}", z)
    d = t.defaults()
    pkunit.pkeq(list(twin.KNOBS), list(d))
    pkunit.pkeq(
        (550.0, 440.0, 1.0, twin.GUN_ZERO_CROSSING_DEG + 50.0, 1000.0),
        (
            d["SolBF_current"],
            d["SolM_current"],
            d["Gun_P_actual"],
            d["Gun_phid"],
            d["charge_pC"],
        ),
    )
    # the cathode bunch's source settings, from the source's `BUNCH`
    pkunit.pkeq(
        (1.875, 6.0, 0.3, 3.5),
        tuple(
            round(d[k], 9)
            for k in (
                "laser_sigma_mm",
                "laser_length_ps",
                "laser_rise_ps",
                "work_function_eV",
            )
        ),
    )
    base = {"SolBF_current": 550.0, "SolM_current": 440.0, "SolL2_current": 1.0}
    a = t.run(base)
    pkunit.pkeq(a.x_mm.shape, a.y_mm.shape)
    pkunit.pkok(a.x_mm.size > 100, "too few particles at the screen: {}", a.x_mm.size)
    # within one macroparticle's charge: a particle may be lost at an aperture (RF-Track 2.7.4 loses one where 2.7.3
    # does not)
    pkunit.pkok(
        abs(a.charge_pc - 1000.0) <= 1000.0 / _TWIN_PARTICLES + 1e-6,
        "charge {}",
        a.charge_pc,
    )
    # the same values come from the cache, and the knobs not given are nominal
    pkunit.pkeq(True, t.run(dict(base)) is a)
    pkunit.pkeq(True, t.run({"SolM_current": 440.0}) is a)
    with pkunit.pkexcept("not a knob"):
        t.run({"SolM": 440.0})
    # the knobs reach their elements, in one track: a solenoid and the charge change the size, a corrector moves the
    # beam, the charge is the one asked for
    b = t.run(
        {**base, "SolM_current": 270.0, "DT1_strength_x": 0.05, "charge_pC": 520.0}
    )
    pkunit.pkok(
        abs(b.charge_pc - 520.0) <= 520.0 / _TWIN_PARTICLES + 1e-6,
        "charge {}",
        b.charge_pc,
    )
    pkunit.pkok(
        abs(b.x_mm.std() - a.x_mm.std()) > 0.02 * a.x_mm.std(),
        "rms x did not change: {} {}",
        a.x_mm.std(),
        b.x_mm.std(),
    )
    pkunit.pkok(abs(b.x_mm.mean() - a.x_mm.mean()) > 0.1, "DT1 did not move the beam")
    # the laser spot builds the cathode bunch again: a smaller spot, another size
    c = t.run({**base, "laser_sigma_mm": 1.5})
    pkunit.pkok(
        abs(c.x_mm.std() / a.x_mm.std() - 1) > 0.02,
        "the spot did not change the size: {}",
        c.x_mm.std(),
    )
    with pkunit.pkexcept("emits nothing"):
        t.run({**base, "work_function_eV": 5.0})
    # the laser spot's shape: nominal the hints', and shape D's (thinned, stretched) keeps the particles (moved, not taken: within 1%,
    # as a particle may be lost on the way) but not the size
    pkunit.pkeq(
        tuple(hints.laser_spot()[k[len("laser_") :]] for k in twin.LASER_SHAPE_KNOBS),
        tuple(d[k] for k in twin.LASER_SHAPE_KNOBS),
    )
    c = t.run(
        {
            **base,
            "laser_thin": 0.2,
            "laser_thin_deg": 150.0,
            "laser_scale_x": 0.97,
            "laser_scale_y": 1.08,
        }
    )
    pkunit.pkok(
        abs(a.x_mm.size - c.x_mm.size) <= 0.01 * c.x_mm.size,
        "particles {} {}",
        a.x_mm.size,
        c.x_mm.size,
    )
    pkunit.pkok(
        abs(c.y_mm.std() / a.y_mm.std() - 1) > 0.02,
        "the spot's shape did not change the size: {}",
        c.y_mm.std(),
    )
    # the laser's offset moves the cathode bunch, and the gun's tilt (zone 1 built again) moves the beam. The offset at
    # SolM 350 A: near 440 A the solenoids image the cathode's offset to almost nothing on YAG1 (0.5 mm moves the beam
    # 0.07 mm there, 0.72 mm at 350 A, turned toward y, 2026-12-14)
    s = {**base, "SolM_current": 350.0}
    o = t.run(s)
    c = t.run({**s, "laser_x_mm": 0.5})
    pkunit.pkok(
        math.hypot(c.x_mm.mean() - o.x_mm.mean(), c.y_mm.mean() - o.y_mm.mean()) > 0.3,
        "the laser offset did not move the beam: {} {}",
        (o.x_mm.mean(), o.y_mm.mean()),
        (c.x_mm.mean(), c.y_mm.mean()),
    )
    c = t.run({**base, "gun_yaw_mrad": 1.0})
    pkunit.pkok(
        abs(c.x_mm.mean() - a.x_mm.mean()) > 0.05,
        "the gun's tilt did not move the beam",
    )
    # the cathode bunch is born on the tilted gun's cathode: none of it is lost there (a fifth was, born behind it; within
    # 1%, as a particle may be lost on the way)
    pkunit.pkok(
        abs(a.x_mm.size - c.x_mm.size) <= 0.01 * a.x_mm.size,
        "particles {} {}",
        a.x_mm.size,
        c.x_mm.size,
    )
    # a run does not keep an earlier run's edits: without the cache it is the same as the first
    t._cache.clear()
    again = t.run(base)
    pkunit.pkok(
        abs(again.x_mm.std() / a.x_mm.std() - 1) < 1e-3,
        "an earlier edit stayed: {} {}",
        again.x_mm.std(),
        a.x_mm.std(),
    )


def test_eex():
    import numpy
    import RF_Track as rft
    from pykern import pkunit

    from awa_twin_apps import twin

    # at YAG5: on the axis at the dipole's momentum, 10 % more, 1 mm off in x and in y
    x = numpy.array(
        [
            [0.0, 0.0, 0.0, 0.0, 0.0, 60.0],
            [0.0, 0.0, 0.0, 0.0, 0.0, 66.0],
            [1.0, 0.0, 0.0, 0.0, 0.0, 60.0],
            [0.0, 0.0, 1.0, 0.0, 0.0, 60.0],
        ]
    )
    r = twin._eex(rft.Bunch6d(rft.electronmass, 4.0, -1.0, x), 0.0, 0.0, 60.0)
    # the reference stays on the axis; 10 % more momentum bends less, by the dispersion (about 0.4 m) times 1/11
    pkunit.pkok(abs(r.x_mm[0]) < 1e-6 and abs(r.y_mm[0]) < 1e-6, "{}", r)
    pkunit.pkok(-40 < r.x_mm[1] < -35, "{}", r.x_mm)
    pkunit.pkok(
        0.8 < r.x_mm[2] < 1.1 and 0.5 < r.y_mm[3] < 1.0, "{} {}", r.x_mm, r.y_mm
    )
    # a kick at DT12 is taken back out: the same beam kicked there by 0.1 T*mm lands where the unkicked one does
    k = x.copy()
    d = 0.1 / (k[:, 5] / 299.792458)
    k[:, 1] += d
    k[:, 0] += d * twin.EEX_YAG5_TO_DT12_M
    s = twin._eex(rft.Bunch6d(rft.electronmass, 4.0, -1.0, k), 0.1, 0.0, 60.0)
    pkunit.pkok(numpy.allclose(s.x_mm, r.x_mm, atol=1e-6), "{} {}", s.x_mm, r.x_mm)
