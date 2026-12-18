"""fitting: the trims' calibration recovers known gains and offsets from positions its own model made

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_calibrate_synthetic():
    import numpy
    import torch

    from awa_twin_apps.fitting import calibrate, trims
    from pykern import pkunit

    r = numpy.random.default_rng(1)
    steps = []
    for i in range(24):
        s = "YAG3" if i % 2 else "YAG5"
        steps.append(
            {
                "screen": s,
                "trims_a": {
                    "DT5_strength_x": r.uniform(-0.6, 0.6),
                    "DT5_strength_y": r.uniform(-0.6, 0.6),
                    "DT8_strength_x": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                },
                "knobs": {"L4_P_actual": 0.0, "L6_P_actual": 0.0},
                "position_mm": (0.0, 0.0),
            }
        )
    truth = {"DT5_strength_x": 0.31, "DT5_strength_y": 0.24, "DT8_strength_x": -0.5}
    m = trims.model(per_a=truth)
    with torch.no_grad():
        m.model.offsets[2] = torch.tensor([1.5, -2.0])
        m.model.offsets[4] = torch.tensor([-3.0, 0.5])
        m.set(trims.inputs(steps))
        mu = m.get(["screen_mu"])["screen_mu"].numpy()
    for s, p in zip(steps, mu):
        s["position_mm"] = (float(p[0]), float(p[1]))
    c, summary = calibrate.fit(steps, "lsq")
    pkunit.pkeq(sorted(truth), sorted(c["fitted"]))
    for k, v in truth.items():
        # within 5%: the priors hold the offsets toward 0 and the gains a little toward the nominal
        pkunit.pkok(
            abs(c["per_a"][k] / v - 1) < 0.05, f"{k} {c['per_a'][k]} against {v}"
        )
    pkunit.pkok(summary["rms_mm"]["all"] < 0.3, f"rms {summary['rms_mm']}")
    # each step's miss, and a step 5 mm off (a frame that is not the beam) the worst
    pkunit.pkeq(len(steps), len(summary["misses_mm"]))
    steps[7]["position_mm"] = (
        steps[7]["position_mm"][0] + 5.0,
        steps[7]["position_mm"][1],
    )
    _, summary = calibrate.fit(steps, "lsq")
    w = summary["worst"]
    pkunit.pkeq(("step 7", steps[7]["screen"]), (w[0]["step"], w[0]["screen"]))
    pkunit.pkeq(sorted((x["mm"] for x in w), reverse=True), [x["mm"] for x in w])
    pkunit.pkeq(min(calibrate.WORST_STEPS, len(steps)), len(w))


def test_calibrate_tied():
    import numpy
    import torch

    from awa_twin_apps import hints
    from awa_twin_apps.fitting import calibrate, trims
    from pykern import pkunit

    # one kick per ampere per trim type, with the hints' signs: the tied fit recovers both types'
    r = numpy.random.default_rng(2)
    steps = []
    for i in range(24):
        s = "YAG3" if i % 2 else "YAG5"
        steps.append(
            {
                "screen": s,
                "trims_a": {
                    "DT5_strength_x": r.uniform(-0.6, 0.6),
                    "DT5_strength_y": r.uniform(-0.6, 0.6),
                    "DT8_strength_x": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                    "DT8_strength_y": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                },
                "knobs": {"L4_P_actual": 0.0, "L6_P_actual": 0.0},
                "position_mm": (0.0, 0.0),
            }
        )
    # each trim's kick its type's, with the hints' sign
    truth = {
        k: v * hints.trim_sign(k)
        for k, v in {
            "DT5_strength_x": 0.29,
            "DT5_strength_y": 0.29,
            "DT8_strength_x": 0.6,
            "DT8_strength_y": 0.6,
        }.items()
    }
    m = trims.model(per_a=truth)
    with torch.no_grad():
        m.set(trims.inputs(steps))
        mu = m.get(["screen_mu"])["screen_mu"].numpy()
    for s, p in zip(steps, mu):
        s["position_mm"] = (float(p[0]), float(p[1]))
    c, summary = calibrate.fit(steps, "lsq", tied=True)
    pkunit.pkok(
        abs(c["types"]["short"][0] / 0.29 - 1) < 0.05, f"short {c['types']['short']}"
    )
    pkunit.pkok(
        abs(c["types"]["long"][0] / 0.6 - 1) < 0.05, f"long {c['types']['long']}"
    )
    pkunit.pkok(
        all(numpy.sign(c["per_a"][k]) == numpy.sign(v) for k, v in truth.items()),
        "signs {}",
        c["per_a"],
    )
    # without a source response, no launch: nothing upstream of the handover is fitted
    pkunit.pkeq((False, False), ("source" in c, summary["source"]))


def test_calibrate_steering():
    import numpy
    import torch

    from awa_twin_apps import hints
    from awa_twin_apps.fitting import calibrate, trims
    from pykern import pkunit

    # a steady kick at DT6 (unmodelled steering) and no screen offsets: the fit puts it in the steering, not in large
    # offsets, and the gains come back
    r = numpy.random.default_rng(3)
    steps = []
    for i in range(30):
        s = ("YAG3", "YAG4", "YAG5")[i % 3]
        steps.append(
            {
                "screen": s,
                "trims_a": {
                    "DT5_strength_x": r.uniform(-0.6, 0.6),
                    "DT5_strength_y": r.uniform(-0.6, 0.6),
                    "DT8_strength_x": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                    "DT8_strength_y": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                },
                "knobs": {"L4_P_actual": 0.0, "L6_P_actual": 0.0},
                "position_mm": (0.0, 0.0),
            }
        )
    # each trim's kick its type's, with the hints' sign
    truth = {
        k: v * hints.trim_sign(k)
        for k, v in {
            "DT5_strength_x": 0.29,
            "DT5_strength_y": 0.29,
            "DT8_strength_x": 0.6,
            "DT8_strength_y": 0.6,
        }.items()
    }
    m = trims.model(
        per_a=truth, steering={"DT6_strength_x": 0.25, "DT6_strength_y": -0.2}
    )
    with torch.no_grad():
        m.set(trims.inputs(steps))
        mu = m.get(["screen_mu"])["screen_mu"].numpy()
    for s, p in zip(steps, mu):
        s["position_mm"] = (float(p[0]), float(p[1]))
    c, summary = calibrate.fit(steps, "lsq", tied=True)
    pkunit.pkok(summary["rms_mm"]["all"] < 0.1, "rms {}", summary["rms_mm"])
    pkunit.pkok(
        max(abs(v) for o in c["offsets_mm"].values() for v in o) < 0.5,
        "offsets {}",
        c["offsets_mm"],
    )
    pkunit.pkok(
        max(abs(v) for v in c["steering_T_mm"].values()) > 0.05,
        "steering {}",
        c["steering_T_mm"],
    )
    pkunit.pkok(
        abs(c["types"]["short"][0] / 0.29 - 1) < 0.05, f"short {c['types']['short']}"
    )
    # every trim's steering held: none fitted (none to stack in the priors)
    c, _ = calibrate.fit(steps, "lsq", tied=True, hold_steering=trims.TRIMS)
    pkunit.pkeq(0.0, max(abs(v) for v in c["steering_T_mm"].values()))


def test_calibrate_misalign():
    import numpy
    import torch

    from awa_twin_apps import hints
    from awa_twin_apps.fitting import calibrate, trims
    from pykern import pkunit

    # DQ5 and SolL4 offset; scanned (DQ5's K1 on YAG5, SolL4's current on YAG3 and YAG5) the beam moves with them,
    # which the fit's offsets recover, the steering held (steering upstream puts the beam off an element's axis as its
    # offset does: free, it takes their place); a trim scanned with them keeps its kick per ampere
    r = numpy.random.default_rng(3)
    steps = []
    for i in range(30):
        s = ("YAG3", "YAG5")[i % 2]
        steps.append(
            {
                "screen": s,
                "trims_a": {
                    "DT5_strength_x": r.uniform(-0.6, 0.6),
                    "DT5_strength_y": r.uniform(-0.6, 0.6),
                },
                "knobs": {
                    "SolL4_current": r.uniform(0, 300),
                    "DQ5_K1": r.uniform(-3, 3) if s == "YAG5" else 0.0,
                    "L4_P_actual": 0.0,
                    "L6_P_actual": 0.0,
                },
                "position_mm": (0.0, 0.0),
            }
        )
    truth = {"DQ5": (0.6, -0.4), "SolL4": (-0.5, 0.3)}
    m = trims.model(
        per_a={
            "DT5_strength_x": 0.27,
            "DT5_strength_y": 0.27 * hints.trim_sign("DT5_strength_y"),
        },
        misaligned=tuple(truth),
    )
    with torch.no_grad():
        m.model.misalign.copy_(torch.tensor(list(truth.values()), dtype=torch.float64))
        m.set(trims.inputs(steps))
        mu = m.get(["screen_mu"])["screen_mu"].numpy()
    for s, p in zip(steps, mu):
        s["position_mm"] = (float(p[0]), float(p[1]))
    c, summary = calibrate.fit(
        steps, "lsq", tied=True, hold_steering=trims.TRIMS, misaligned=tuple(truth)
    )
    pkunit.pkok(summary["rms_mm"]["all"] < 0.05, "rms {}", summary["rms_mm"])
    for e, v in truth.items():
        pkunit.pkok(
            numpy.allclose(c["misalign_mm"][e], v, atol=0.1),
            "{} {} != {}",
            e,
            c["misalign_mm"][e],
            v,
        )
    pkunit.pkok(
        abs(c["types"]["short"][0] / 0.27 - 1) < 0.05, f"short {c['types']['short']}"
    )
    pkunit.pkeq(set(truth), set(c["misalign_sigma_mm"]))
    pkunit.pkeq(calibrate.MISALIGN_PRIOR_MM, summary["misalign_prior_mm"])
    # a wider prior: the offsets as well found, and its width in the summary
    c, summary = calibrate.fit(
        steps,
        "lsq",
        tied=True,
        hold_steering=trims.TRIMS,
        misaligned=tuple(truth),
        misalign_prior_mm=5.0,
    )
    for e, v in truth.items():
        pkunit.pkok(
            numpy.allclose(c["misalign_mm"][e], v, atol=0.1),
            "{} {} != {}",
            e,
            c["misalign_mm"][e],
            v,
        )
    pkunit.pkeq(5.0, summary["misalign_prior_mm"])


def test_calibrate_per_day():
    import datetime

    import numpy
    import torch

    from awa_twin_apps import hints
    from awa_twin_apps.fitting import calibrate, trims
    from pykern import pkunit

    # two days, the short trims kicking 0.29 T mm/A on the first and 0.25 on the second, the long 0.6 on both: a gain
    # per day for the short trims finds both; the long trims' is shared
    r = numpy.random.default_rng(5)
    t = [
        datetime.datetime(2026, 11, 19, 21).timestamp(),
        datetime.datetime(2026, 12, 3, 19).timestamp(),
    ]
    steps = []
    for i in range(48):
        s = ("YAG3", "YAG4", "YAG5")[i % 3]
        steps.append(
            {
                "screen": s,
                "time": t[i % 2] + i,
                "trims_a": {
                    "DT5_strength_x": r.uniform(-0.6, 0.6),
                    "DT5_strength_y": r.uniform(-0.6, 0.6),
                    "DT8_strength_x": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                    "DT8_strength_y": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                },
                "knobs": {"L4_P_actual": 0.0, "L6_P_actual": 0.0},
                "position_mm": (0.0, 0.0),
            }
        )
    for d, g in enumerate((0.29, 0.25)):
        m = trims.model(
            per_a={
                k: v * hints.trim_sign(k)
                for k, v in {
                    "DT5_strength_x": g,
                    "DT5_strength_y": g,
                    "DT8_strength_x": 0.6,
                    "DT8_strength_y": 0.6,
                }.items()
            }
        )
        q = [x for i, x in enumerate(steps) if i % 2 == d]
        with torch.no_grad():
            m.set(trims.inputs(q))
            mu = m.get(["screen_mu"])["screen_mu"].numpy()
        for x, p in zip(q, mu):
            x["position_mm"] = (float(p[0]), float(p[1]))
    c, summary = calibrate.fit(steps, "lsq", tied=True, per_day=("short",))
    pkunit.pkok(summary["rms_mm"]["all"] < 0.1, "rms {}", summary["rms_mm"])
    pkunit.pkeq(["2026-11-19", "2026-12-03"], sorted(c["days"]["short"]))
    pkunit.pkok(
        abs(c["days"]["short"]["2026-11-19"][0] / 0.29 - 1) < 0.03,
        "11-19 {}",
        c["days"],
    )
    pkunit.pkok(
        abs(c["days"]["short"]["2026-12-03"][0] / 0.25 - 1) < 0.03,
        "12-03 {}",
        c["days"],
    )
    # the types' gains are the latest day's, which the viewer runs
    pkunit.pkeq(c["days"]["short"]["2026-12-03"], c["types"]["short"])
    pkunit.pkok(abs(c["types"]["long"][0] / 0.6 - 1) < 0.03, "long {}", c["types"])
    pkunit.pkok("long" not in c["days"], "long per day {}", c["days"])
    with pkunit.pkexcept(ValueError):
        calibrate.fit(steps, "lsq", per_day=("short",))


def test_calibrate_source():
    import numpy
    import torch

    from awa_twin_apps import hints
    from awa_twin_apps.fitting import calibrate, trims
    from pykern import pkunit

    # two runs, each launch made from the source through its own response (one gun tilt, a laser offset each): the fit
    # puts the beam where it was. The source itself is not recovered: the steady steering at DT1 and DT2 moves the beam
    # as a launch does, so the priors share it out.
    r = numpy.random.default_rng(4)
    steps = []
    for i in range(48):
        s = ("YAG3", "YAG4", "YAG5")[i % 3]
        steps.append(
            {
                "run": "a" if i % 2 else "b",
                "screen": s,
                "trims_a": {
                    "DT5_strength_x": r.uniform(-0.6, 0.6),
                    "DT5_strength_y": r.uniform(-0.6, 0.6),
                    "DT8_strength_x": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                    "DT8_strength_y": r.uniform(-0.6, 0.6) if s == "YAG5" else 0.0,
                },
                "knobs": {"L4_P_actual": 0.0, "L6_P_actual": 0.0},
                "position_mm": (0.0, 0.0),
            }
        )
    runs = calibrate.runs(steps)
    # rows x, y [mm], x', y' [mrad]; columns laser x, y [mm], gun pitch, yaw [mrad]: the twin's with the gun's solenoids
    # on, and one with them off (no rotation)
    response = numpy.array(
        [
            [
                [0.18, 0.46, -0.72, 0.37],
                [-0.46, 0.18, -0.37, -0.72],
                [-0.32, -0.86, 0.51, -0.11],
                [0.86, -0.32, 0.11, 0.49],
            ],
            [
                [0.9, 0.0, 0.0, 0.6],
                [0.0, 0.9, -0.6, 0.0],
                [-0.2, 0.0, 0.0, 1.0],
                [0.0, -0.2, -1.0, 0.0],
            ],
        ]
    )
    # each trim's kick its type's, with the hints' sign
    truth = {
        k: v * hints.trim_sign(k)
        for k, v in {
            "DT5_strength_x": 0.29,
            "DT5_strength_y": 0.29,
            "DT8_strength_x": 0.6,
            "DT8_strength_y": 0.6,
        }.items()
    }
    gun = (0.8, -0.5)
    laser = {"a": (0.6, -0.4), "b": (-0.3, 0.7)}
    m = trims.model(per_a=truth, runs=runs, response=response)
    with torch.no_grad():
        m.model.gun.copy_(torch.tensor(gun))
        m.model.laser.copy_(torch.tensor([laser[x] for x in runs]))
        m.set(trims.inputs(steps, runs))
        mu = m.get(["screen_mu"])["screen_mu"].numpy()
    for s, p in zip(steps, mu):
        s["position_mm"] = (float(p[0]), float(p[1]))
    c, summary = calibrate.fit(steps, "lsq", tied=True, response=response)
    pkunit.pkok(summary["source"], "summary {}", summary)
    pkunit.pkok(summary["rms_mm"]["all"] < 0.1, "rms {}", summary["rms_mm"])
    g = c["source"]["gun_mrad"]
    pkunit.pkok(abs(g["pitch"]) > 0.1 and abs(g["yaw"]) > 0.1, "gun {}", g)
    pkunit.pkeq(sorted(laser), sorted(c["source"]["laser_mm"]))
    pkunit.pkeq(response.tolist(), [c["source"]["response"][k] for k in runs])
    # the gun's tilt held (the beam's shape fixes it): only the laser's offsets are the source's parameters
    q = calibrate._Problem(steps, True, response, gun=(0.1, -0.2))
    pkunit.pkeq([0.1, -0.2], q.m.model.gun.detach().tolist())
    pkunit.pkok(all(a is not q.m.model.gun for a in q.params), "the gun is fitted")
    pkunit.pkeq(
        len(calibrate._Problem(steps, True, response).residuals()) - 2,
        len(q.residuals()),
    )


def test_steady():
    from awa_twin_apps.fitting import calibrate
    from pykern import pkunit

    def _step(run, screen, msol, dq5, scan="centering_DYG1"):
        return {
            "scan": scan,
            "run": run,
            "screen": screen,
            "knobs": {
                "SolBF_current": 550.0,
                "SolM_current": msol,
                "DQ5_K1": dq5,
                "DQ8_K1": -0.83,
            },
        }

    s = [
        _step("a", "YAG1", 430.0, 15.0),
        _step("a", "YAG5", 430.0, 0.01),
        _step("a", "YAG5", 430.0, 15.0),
        _step("a", "YAG1", 440.0, 0.0),
        _step("a", "YAG1", 430.0, 0.0),
        _step("a", "YAG1", 430.0, 0.0, "bax_G_grid_full_rep1"),
    ]
    # a quad on before the screen (DQ5 before YAG5, not YAG1; DQ8 after YAG5), a solenoid off its run's setting, and a
    # run that steers the laser (BAX)
    pkunit.pkeq([0, 1, 4], [i for i, x in enumerate(s) if x in calibrate.steady(s)])


def test_sizes():
    """The size fit's measure of a beam (the synthetic camera, as the data) and its misses."""
    import numpy
    from pykern import pkunit

    from awa_twin_apps import synthetic_camera
    from awa_twin_apps import twin as awa_twin
    from awa_twin_apps.fitting import sizes

    synthetic_camera.CAMERAS = {}
    o = {
        "screen": "YAG5",
        "run": "r",
        "sigma_mm": [1.5, 2.5],
        "error_mm": [0.15, 0.25],
        "rho": -0.2,
        "rho_error": 0.05,
        "counts": 4e4,
        "shape": [640, 480],
        "metadata": {
            "screen_name": "DYG1",
            "center": [320.0, 240.0],
            "radius": 220.0,
            "resolution": 0.1,
        },
    }
    r = numpy.random.default_rng(1)
    b = awa_twin.Beam(r.normal(3.0, 1.5, 100000), r.normal(-2.0, 2.5, 100000), 1900.0)
    # a dim screen's counts are raised (`COUNTS_MIN`): the sigmas, about the beam's own center, come back
    z = sizes.size(b, o)
    pkunit.pkok(abs(z[0] / 1.5 - 1) < 0.05 and abs(z[1] / 2.5 - 1) < 0.05, "{}", z)
    pkunit.pkeq(None, sizes.size(awa_twin.Beam(numpy.empty(0), numpy.empty(0), 0.0), o))
    p = sizes.nominal()
    numpy.testing.assert_allclose(
        sizes._residuals(p, [o], [z]),
        [(z[0] - 1.5) / 0.15, (z[1] - 2.5) / 0.25] + [0] * len(sizes.PARAMETERS),
    )
    # a beam the camera does not show costs ten errors a sigma; a parameter off by its prior one
    pkunit.pkeq(
        [10.0, 10.0, 1.0],
        list(sizes._residuals({**p, "charge": 1.2}, [o], [None])[[0, 1, 5]].round(9)),
    )
    # an upright beam's correlation is about 0; with `tilt` it is fitted too
    pkunit.pkok(abs(z[2]) < 0.03, "{}", z)
    numpy.testing.assert_allclose(
        sizes._residuals(p, [o], [z], True)[2], (z[2] + 0.2) / 0.05
    )
    # the core of a uniform disk (radius 4 mm) is 2 mm a side, where its Gaussian is wider
    a, u = r.uniform(0, 2 * numpy.pi, 200000), numpy.sqrt(r.uniform(0, 1, 200000)) * 4.0
    d = awa_twin.Beam(u * numpy.cos(a), u * numpy.sin(a), 1900.0)
    z = sizes.size(d, {**o, "measure": "core", "counts": 2e6})
    pkunit.pkok(
        abs(z[0] / 2.0 - 1) < 0.05 and abs(z[1] / 2.0 - 1) < 0.05 and abs(z[2]) < 0.03,
        "{}",
        z,
    )
    # the linacs' parameters act on the run's knobs: the linac solenoids' currents, the linacs' power (one off stays off)
    # the gun's tilt is in mrad about 0: its knobs, its prior, its first simplex step
    k = sizes._knobs({}, {**p, "gun_yaw": 0.3})
    pkunit.pkeq((0.0, 0.3), (k["gun_pitch_mrad"], k["gun_yaw_mrad"]))
    pkunit.pkeq(
        0.3, round(float(sizes._residuals({**p, "gun_yaw": 0.3}, [o], [z])[-1]), 9)
    )
    pkunit.pkeq(
        [[0.0, 1.0], [0.2, 1.0], [0.0, 1.2]],
        sizes._simplex([0.0, 1.0], [False, False], ("gun_yaw", "charge"))
        .round(9)
        .tolist(),
    )
    k = sizes._knobs(
        {"SolL1_current": 3.0, "SolM_current": 400.0, "L4_P_actual": 0.0},
        {**p, "linac_sol": 1.5, "linac_gain": 1.1},
    )
    pkunit.pkeq(
        (4.5, 400.0, 0.0), (k["SolL1_current"], k["SolM_current"], k["L4_P_actual"])
    )
    pkunit.pkok(abs(k["L1_P_actual"] - 1.21) < 1e-12, "{}", k["L1_P_actual"])
    k = sizes._knobs(
        {"SolBF_current": 550.0, "SolM_current": 400.0, "SolL1_current": 3.0},
        {**p, "gun_sol": 1.1, "gun_gain": 0.9},
    )
    pkunit.pkok(
        abs(k["SolBF_current"] - 605.0) < 1e-9
        and abs(k["SolM_current"] - 440.0) < 1e-9,
        "{}",
        k,
    )
    pkunit.pkok(
        abs(k["Gun_P_actual"] - 0.81) < 1e-12 and k["SolL1_current"] == 3.0, "{}", k
    )
