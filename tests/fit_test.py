"""awa_twin_apps.fit: the line fit"""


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
        {"DT1_strength_x": 0.30, "DT5_strength_x": 0.20, "DT8_strength_x": 0.92, "DT8_strength_y": -0.57},
        r["scales"],
    )
    p.write(json.dumps({"scales": {"a": {"value": 1.0, "error": 0.5}}, "offsets": {}}))
    with pkunit.pkexcept("no trim scale"):
        fit.load(p)
