"""hints: the data's quirks from hints.yaml

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_hints():
    import datetime

    from awa_twin_apps import hints, pv_map
    from pykern import pkunit

    pkunit.pkeq({"YAG5": 0, "EYG1": -90}, pv_map.CAMERA_ROTATIONS_DEG)
    pkunit.pkeq(("DT8_strength_y", "DT8_strength_x"), (pv_map.RUN_TRIMS["XCZ2002"], pv_map.RUN_TRIMS["YCZ2002"]))
    pkunit.pkeq("DT8_strength_y", hints.trim_knob("XCZ2002", "DT8_strength_x"))
    pkunit.pkeq(("DT7_strength_y", "DT7_strength_x"), (pv_map.RUN_TRIMS["XCZ2001"], pv_map.RUN_TRIMS["YCZ2001"]))
    pkunit.pkeq("DT1_strength_x", hints.trim_knob("XCZ1001", "DT1_strength_x"))
    pkunit.pkok(not hints.background_trusted(datetime.datetime(2026, 11, 19, 22)), "2026-11-19 backgrounds")
    pkunit.pkok(hints.frames_may_be_stale(datetime.datetime(2026, 11, 19, 22)), "2026-11-19 frames")
    pkunit.pkok(not hints.frames_may_be_stale(datetime.datetime(2026, 12, 1)), "later frames")
    pkunit.pkeq("2026-11-19 21:51-22:22", hints.launch_group(datetime.datetime(2026, 11, 19, 22, 5)))
    pkunit.pkeq(None, hints.launch_group(datetime.datetime(2026, 11, 19, 20, 30)))
    # the centering runs before 21:24 did not log the gun's solenoids (scaled as logged ones) or the charge
    k = hints.state_not_logged(datetime.datetime(2026, 11, 19, 20, 41))
    pkunit.pkeq(2000.0, k["charge_pC"])
    pkunit.pkok(abs(k["SolBF_current"] - 551.9 * hints.gun_solenoid_scale()) < 1e-9, "{}", k)
    pkunit.pkeq({}, hints.state_not_logged(datetime.datetime(2026, 11, 19, 21, 51)))
    pkunit.pkeq(None, hints.llrf_not_logged(2580.0))
    # EYG1's calibration in the 2026-11-19 files (DYG6's) corrected; its own, and another screen's, kept
    pkunit.pkeq(0.1048168007, hints.camera_calibration("EYG1", 0.12489831475678526)["resolution"])
    pkunit.pkeq(None, hints.camera_calibration("EYG1", 0.1048168007))
    pkunit.pkeq(None, hints.camera_calibration("DYG6", 0.12489831475678526))
    pkunit.pkeq(["L4", "L6"], hints.llrf_not_logged(7.0))
    # the laser spot's shape: the twin's LASER_SHAPE_KNOBS without "laser_"
    pkunit.pkeq({"scale_x", "scale_y", "thin", "thin_deg"}, set(hints.laser_spot()))
    pkunit.pkeq(("DT2",), hints.steering_held())
    # DQ2 reversed: its K1 the other way from its readback's; DQ1 as logged
    pkunit.pkeq(-1.0, hints.quad_sign("DQ2"))
    pkunit.pkeq(-0.5 * pv_map.QUAD_K1_PER_UNIT, pv_map.quad_k1("QDZ2002", 0.5))
    pkunit.pkeq(0.5 * pv_map.QUAD_K1_PER_UNIT, pv_map.quad_k1("QDZ2001", 0.5))
    # the scans GUI's files put their trim back; the centering runs and 2026-11-19's scans leave it
    pkunit.pkok(hints.restored_scan("YCZ1001_DYG2_20261203_164940"), "GUI scan")
    pkunit.pkok(not hints.restored_scan("centering_DYG1_20261203_180734"), "centering run")
    pkunit.pkok(not hints.restored_scan("AWA_prep_data_1 (XCZ1001 scan)"), "2026-11-19 scan")


def test_rotation_multiple_of_90():
    from awa_twin_apps import hints, pv_map
    from pykern import pkunit

    d = pkunit.work_dir()
    p = d.join("hints.yaml")
    p.write("cameras:\n  DYG1: {rotation_deg: 45}\ntrims: {}\n")
    with pkunit.pkexcept("multiple of 90"):
        hints.load(str(p))
