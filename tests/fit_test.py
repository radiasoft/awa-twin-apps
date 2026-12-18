"""awa_twin_apps.fit: the line fit"""


def test_for_data():
    """The newest calibration fitted on the data's delivery, matched by the directory's name; else the newest."""
    import json

    from pykern import pkunit

    from awa_twin_apps import fit

    d = pkunit.empty_work_dir()
    for n, data in (
        (9, "/a/2026_11_19_X"),
        (10, "/b/2026_11_19_X"),
        (11, "/a/2026_12_03_Y"),
        (2, "/a/2026_12_03_Y"),
    ):
        d.join(f"trim_calibration_{n}_source.json").write(
            json.dumps({"kind": "trims", "data": [data]})
        )
    d.join("size_fit.json").write("{}")
    pkunit.pkeq(
        "trim_calibration_10_source.json",
        fit.for_data("/elsewhere/2026_11_19_X", d).name,
    )
    pkunit.pkeq(
        "trim_calibration_11_source.json", fit.for_data("/x/2026_12_03_Y/", d).name
    )
    pkunit.pkeq(
        "trim_calibration_11_source.json", fit.for_data("/x/2027_01_01_Z", d).name
    )
    with pkunit.pkexcept(FileNotFoundError):
        fit.for_data("/x", pkunit.empty_work_dir())
    # the repo's: each day its own
    pkunit.pkeq(
        "trim_calibration_28_source.json",
        fit.for_data("/x/2026_12_03_BAX_Centering_and_Phase").name,
    )
    pkunit.pkeq(
        "trim_calibration_27_source.json",
        fit.for_data("/x/2026_11_19_CenteringAndDataCollection").name,
    )


def test_line():
    from pykern import pkunit

    from awa_twin_apps import fit

    v = [-2.0, -1.0, 0.0, 1.0, 2.0]
    r = fit.line(v, [1.0 + 3.0 * x for x in v])
    pkunit.pkeq((3.0, 1.0, 5), (round(r["slope"], 9), round(r["offset"], 9), r["used"]))
    pkunit.pkok(r["rms"] < 1e-9, "{}", r)
    # a point beyond the limit (a clipped beam) is left out
    r = fit.line(v + [3.0], [1.0 + 3.0 * x for x in v] + [90.0], limit=18.0)
    pkunit.pkeq((3.0, 5), (round(r["slope"], 9), r["used"]))


def test_line_too_few():
    from pykern import pkunit

    from awa_twin_apps import fit

    with pkunit.pkexcept("fewer than 3"):
        fit.line([0.0, 1.0, 2.0], [1.0, 2.0, 90.0], limit=5.0)
    with pkunit.pkexcept("fewer than 3"):
        fit.line([1.0, 1.0, 1.0], [1.0, 2.0, 3.0])


def test_load():
    import json

    from pykern import pkunit

    from awa_twin_apps import fit

    p = pkunit.empty_work_dir().join("f.json")
    p.write(
        json.dumps(
            {
                "frame": fit.FRAME,
                "scales": {
                    "DT1_strength_x": {"value": 0.30, "error": 0.01},
                    "DT5_strength_x": {"value": 0.20, "error": 0.02},
                    # too uncertain to count
                    "DT6_strength_x": {"value": -0.7, "error": 0.4},
                    # a long trim: its own scale, not the common one (its error is over the common one's limit)
                    "DT8_strength_x": {"value": 0.92, "error": 0.06},
                    # a coil wired the other way: its own, not in the common one
                    "DT8_strength_y": {"value": -0.57, "error": 0.04},
                },
                "offsets": {
                    "YAG2 x": {"value": -0.2, "error": 0.3, "used": 5},
                    "YAG2 y": {"value": -3.9, "error": 0.3, "used": 5},
                },
            }
        )
    )
    r = fit.load(p)
    # weights 1/error^2: 10000 and 2500
    pkunit.pkok(abs(r["scale"] - (0.30 * 10000 + 0.20 * 2500) / 12500) < 1e-9, "{}", r)
    pkunit.pkeq({"YAG2": {"x": -0.2, "y": -3.9}}, r["offsets"])
    # each trim's own scale where it is determined (DT6's is not)
    pkunit.pkeq(
        {
            "DT1_strength_x": 0.30,
            "DT5_strength_x": 0.20,
            "DT8_strength_x": 0.92,
            "DT8_strength_y": -0.57,
        },
        r["scales"],
    )
    p.write(
        json.dumps(
            {
                "frame": fit.FRAME,
                "scales": {"a": {"value": 1.0, "error": 0.5}},
                "offsets": {},
            }
        )
    )
    with pkunit.pkexcept("no trim scale"):
        fit.load(p)


def test_load_calibration():
    import json

    from pykern import pkunit

    from awa_twin_apps import fit

    p = pkunit.empty_work_dir().join("c.json")
    c = {
        "kind": "trims",
        "frame": fit.FRAME,
        "per_a": {"DT1_strength_x": 0.24},
        "offsets_mm": {"YAG5": [0.1, -0.2]},
        "steering_T_mm": {"DT6_strength_y": 0.5},
        "types": {"short": [0.244, 0.002]},
    }
    p.write(json.dumps(c))
    r = fit.load(p)
    pkunit.pkeq(
        (0.244, {"YAG5": {"x": 0.1, "y": -0.2}}, {}),
        (r["scale"], r["offsets"], r["misalignments"]),
    )
    # a calibration's fitted offsets, as the twin's misalignments take them
    p.write(json.dumps({**c, "misalign_mm": {"DQ1": [5.3, -7.9]}}))
    pkunit.pkeq({"DQ1": {"dx_mm": 5.3, "dy_mm": -7.9}}, fit.load(p)["misalignments"])


def test_load_frame_before():
    import json

    from pykern import pkunit

    from awa_twin_apps import fit

    p = pkunit.empty_work_dir().join("c.json")
    # a calibration in the frame before AWA's (no `frame`): turned 90 on reading
    p.write(
        json.dumps(
            {
                "kind": "trims",
                "per_a": {"DT1_strength_x": 0.24, "DT1_strength_y": 0.25},
                "offsets_mm": {"YAG5": [0.1, -0.2], "EYG1": [1.0, 2.0]},
                "steering_T_mm": {"DT6_strength_y": 0.5},
                "misalign_mm": {"DQ1": [5.3, -7.9]},
                "source": {
                    "gun_mrad": {"pitch": 0.3, "yaw": 0.4},
                    "laser_mm": {"run": {"x": 1.0, "y": 2.0}},
                },
                "types": {"short": [0.244, 0.002]},
            }
        )
    )
    r = fit.load(p)
    # a knob's value (x, y) -> (y, -x); a trim with no scale of its own its common one's
    pkunit.pkeq(0.25, r["scales"]["DT1_strength_x"])
    pkunit.pkeq(-0.24, r["scales"]["DT1_strength_y"])
    pkunit.pkeq(-0.244, r["scales"]["DT2_strength_y"])
    pkunit.pkeq({"DT6_strength_x": 0.5}, r["steering"])
    # a position (x, y) -> (-y, x), but EYG1's, whose camera's frame did not turn
    pkunit.pkeq(
        {"YAG5": {"x": 0.2, "y": 0.1}, "EYG1": {"x": 1.0, "y": 2.0}}, r["offsets"]
    )
    pkunit.pkeq({"DQ1": {"dx_mm": 7.9, "dy_mm": 5.3}}, r["misalignments"])
    # the gun's (pitch, yaw) -> (-yaw, pitch)
    pkunit.pkeq(
        {
            "laser_x_mm": -2.0,
            "laser_y_mm": 1.0,
            "gun_pitch_mrad": -0.4,
            "gun_yaw_mrad": 0.3,
        },
        r["source"]["run"],
    )
