"""hints: the data's quirks from hints.yaml

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_hints():
    import datetime
    import types

    import numpy

    from awa_twin_apps import hints, pv_map
    from pykern import pkunit

    # AWA's frame: every camera's stored frame turned -90 from the twin's (x, y)
    pkunit.pkeq(
        {s: -90 for s in ("YAG1", "YAG2", "YAG3", "YAG4", "YAG5", "YAG7", "EYG1")},
        pv_map.CAMERA_ROTATIONS_DEG,
    )
    # zone 1's trims (and DT9, DT10, DT12) drive the other plane's knob; DT7's and DT8's their names'
    pkunit.pkeq(
        ("DT1_strength_y", "DT1_strength_x"),
        (pv_map.RUN_TRIMS["XCZ1001"], pv_map.RUN_TRIMS["YCZ1001"]),
    )
    pkunit.pkeq("DT1_strength_y", hints.trim_knob("XCZ1001", "DT1_strength_x"))
    pkunit.pkeq(
        ("DT9_strength_y", "DT9_strength_x"),
        (pv_map.RUN_TRIMS["XCZ2003"], pv_map.RUN_TRIMS["YCZ2003"]),
    )
    pkunit.pkeq(
        ("DT7_strength_x", "DT7_strength_y", "DT8_strength_x", "ET2_strength_x"),
        tuple(
            pv_map.RUN_TRIMS[k] for k in ("XCZ2001", "YCZ2001", "XCZ2002", "XCZ2006")
        ),
    )
    pkunit.pkok(
        not hints.background_trusted(datetime.datetime(2026, 11, 19, 22)),
        "2026-11-19 backgrounds",
    )
    pkunit.pkok(
        hints.frames_may_be_stale(datetime.datetime(2026, 11, 19, 22)),
        "2026-11-19 frames",
    )
    pkunit.pkok(
        not hints.frames_may_be_stale(datetime.datetime(2026, 12, 1)), "later frames"
    )
    pkunit.pkeq(
        "2026-11-19 21:51-22:22",
        hints.launch_group(datetime.datetime(2026, 11, 19, 22, 5)),
    )
    pkunit.pkeq(None, hints.launch_group(datetime.datetime(2026, 11, 19, 20, 30)))
    # the centering runs before 21:24 did not log the gun's solenoids (scaled as logged ones) or the charge
    k = hints.state_not_logged(datetime.datetime(2026, 11, 19, 20, 41))
    pkunit.pkeq(2000.0, k["charge_pC"])
    pkunit.pkok(
        abs(k["SolBF_current"] - 551.9 * hints.gun_solenoid_scale()) < 1e-9, "{}", k
    )
    pkunit.pkeq({}, hints.state_not_logged(datetime.datetime(2026, 11, 19, 21, 51)))
    # 2026-12-03's first BAX run did not log the bucking solenoid: only it is given
    pkunit.pkeq(
        {"SolBF_current": 551.7 * hints.gun_solenoid_scale()},
        hints.state_not_logged(datetime.datetime(2026, 12, 3, 16, 30)),
    )
    pkunit.pkeq({}, hints.state_not_logged(datetime.datetime(2026, 12, 3, 16, 52)))
    # the beam's charge over the ICT's: 2026-12-03's fitted, else the ICT's
    pkunit.pkeq(1.8, hints.charge_scale(datetime.datetime(2026, 12, 3, 21)))
    pkunit.pkeq(1.0, hints.charge_scale(datetime.datetime(2026, 11, 19, 22)))
    s = types.SimpleNamespace(
        readbacks={pv_map.RUN_CHARGE: numpy.array([1.0e-9])},
        step=types.SimpleNamespace(time=datetime.datetime(2026, 12, 3, 21).timestamp()),
    )
    pkunit.pkeq(1800.0, pv_map.settings(s)["charge_pC"])
    pkunit.pkeq(None, hints.llrf_not_logged(2580.0))
    # EYG1's calibration in the 2026-11-19 files (DYG6's) corrected; its own, and another screen's, kept
    pkunit.pkeq(
        0.1048168007,
        hints.camera_calibration("EYG1", 0.12489831475678526)["resolution"],
    )
    pkunit.pkeq(None, hints.camera_calibration("EYG1", 0.1048168007))
    pkunit.pkeq(None, hints.camera_calibration("DYG6", 0.12489831475678526))
    pkunit.pkeq(["L4", "L6"], hints.llrf_not_logged(7.0))
    # the laser spot's shape: the twin's LASER_SHAPE_KNOBS without "laser_"
    pkunit.pkeq({"scale_x", "scale_y", "thin", "thin_deg"}, set(hints.laser_spot()))
    pkunit.pkeq(("DT2",), hints.steering_held())
    # in AWA's frame every quad's K1 the other way from its readback's but DQ2's
    pkunit.pkeq(1.0, hints.quad_sign("DQ2"))
    pkunit.pkeq(-1.0, hints.quad_sign("DQ1"))
    pkunit.pkeq(
        0.5 * pv_map.quad_k1_per_unit("QDZ2002"), pv_map.quad_k1("QDZ2002", 0.5)
    )
    pkunit.pkeq(
        -0.5 * pv_map.quad_k1_per_unit("QDZ2001"), pv_map.quad_k1("QDZ2001", 0.5)
    )
    # AWA's gradient per unit and l_eff, the twin's rigidity and lengths: DQ4 0.893 T/m, l_eff the twin's 0.168402
    pkunit.pkok(
        abs(
            pv_map.quad_k1_per_unit("QDZ2004")
            - 0.893 / (60 / 299.792458) * 0.168402 / 0.168402
        )
        < 1e-12,
        "DQ4's K1 per unit",
    )
    # the twin's quads' lengths are its lattice's
    import re

    t = (
        pkunit.data_dir().dirpath().dirpath()
        / "lattices/rftrack/twin/sources/zone2_source.py"
    ).read()
    pkunit.pkeq(
        pv_map.QUAD_TWIN_LENGTH_M,
        {
            n: float(l)
            # either quote: the source is black-formatted (double quotes) or as generated (single)
            for n, l in re.findall(
                r"""name=["'](DQ\d+)["'],\n(?:.*\n)*?\s+l=([\d.]+),""", t
            )
        },
    )
    # the scans GUI's files put their trim back; the centering runs and 2026-11-19's scans leave it
    pkunit.pkok(hints.restored_scan("YCZ1001_DYG2_20261203_164940"), "GUI scan")
    pkunit.pkok(
        not hints.restored_scan("centering_DYG1_20261203_180734"), "centering run"
    )
    pkunit.pkok(
        not hints.restored_scan("AWA_prep_data_1 (XCZ1001 scan)"), "2026-11-19 scan"
    )
    pkunit.pkok(hints.restored_scan("QDZ2005_EYG1_20261203_203303"), "GUI quad scan")

    # a quad whose supply is off (ctrl 0) has no field, whatever it reads back
    def _k1(ctrl):
        r = {
            "magnets/QDZ2005/bact": numpy.array([2.68]),
            "magnets/QDZ2005/ctrl": numpy.array([ctrl]),
        }
        return pv_map.settings(types.SimpleNamespace(readbacks=r))["DQ5_K1"]

    pkunit.pkeq(-2.68 * pv_map.quad_k1_per_unit("QDZ2005"), _k1(1.0))
    pkunit.pkeq(0.0, _k1(0.0))


def test_rotation_multiple_of_90():
    from awa_twin_apps import hints, pv_map
    from pykern import pkunit

    d = pkunit.work_dir()
    p = d.join("hints.yaml")
    p.write("cameras:\n  DYG1: {rotation_deg: 45}\ntrims: {}\n")
    with pkunit.pkexcept("multiple of 90"):
        hints.load(str(p))
