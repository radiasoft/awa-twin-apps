"""hints: the data's quirks from hints.yaml

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_hints():
    import datetime

    from awa_twin_apps import hints, pv_map
    from pykern import pkunit

    pkunit.pkeq({"YAG5": 180, "EYG1": -90}, pv_map.CAMERA_ROTATIONS_DEG)
    pkunit.pkeq(("DT8_strength_y", "DT8_strength_x"), (pv_map.RUN_TRIMS["XCZ2002"], pv_map.RUN_TRIMS["YCZ2002"]))
    pkunit.pkeq("DT8_strength_y", hints.trim_knob("XCZ2002", "DT8_strength_x"))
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
    pkunit.pkeq(["L4", "L6"], hints.llrf_not_logged(7.0))
    # the laser spot's shape: the twin's LASER_SHAPE_KNOBS without "laser_"
    pkunit.pkeq({"scale_x", "scale_y", "thin", "thin_deg"}, set(hints.laser_spot()))
    pkunit.pkeq(("DT2",), hints.steering_held())


def test_rotation_multiple_of_90():
    from awa_twin_apps import hints, pv_map
    from pykern import pkunit

    d = pkunit.work_dir()
    p = d.join("hints.yaml")
    p.write("cameras:\n  DYG1: {rotation_deg: 45}\ntrims: {}\n")
    with pkunit.pkexcept("multiple of 90"):
        hints.load(str(p))
