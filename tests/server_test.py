"""awa_twin_apps.twin_viewer.server: the viewer's steps and edits, and its HTTP API, with a stub
twin and synthetic scans"""


def test_datasets():
    from pykern import pkunit

    d = _viewer(pkunit.empty_work_dir())[0].datasets()["datasets"]
    pkunit.pkeq(["Cam_Sol4Scan", "Cam_SolMScan"], [x["scan"] for x in d])
    pkunit.pkeq([1, 2], [x["steps"] for x in d])
    pkunit.pkeq([[70.0], [100.0, 200.0]], [x["values"] for x in d])
    r = _viewer(pkunit.empty_work_dir())[0].datasets()
    # what the page draws the beamline from, and the twin's size
    pkunit.pkeq(["SolBF", "YAG1"], [x["name"] for x in r["beamline"]])
    pkunit.pkeq(2000, r["particles"])
    # the scanned solenoid is the one whose readback follows the setpoints
    pkunit.pkeq(["SolL2", "SolM"], [x["scanned"] for x in d])


def test_step():
    import math

    from pykern import pkunit

    from awa_twin_apps import pv_map, twin
    from awa_twin_apps.twin_viewer import server

    v, t = _viewer(pkunit.empty_work_dir())
    r = v.step("Cam_SolMScan", 1, {})
    # the twin ran with the logged currents (the gun's solenoids' calibrated) and charge (the ICT's, in pC)
    c = dict(t.calls[0])
    pkunit.pkok(abs(c.pop("charge_pC") - 500.0) < 1e-6, "{}", t.calls)
    pkunit.pkeq(
        {
            "SolBF_current": pv_map.solenoid_current("SolBF", 552.0),
            "SolM_current": pv_map.solenoid_current("SolM", 200.0),
            "SolL2_current": pv_map.solenoid_current("SolL2", 1.5),
        },
        c,
    )
    pkunit.pkeq(1, len(t.calls))
    pkunit.pkeq(200.0, r["value"])
    pkunit.pkeq("SolM", r["scanned"])
    # when the step was saved, and no launch group outside every hint's span
    pkunit.pkre(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$", r["time"])
    pkunit.pkeq(None, r["launch"])
    # the measured image is a 60 x 80 gaussian of sigma 6 (x) and 9 (y) pixels at 0.1 mm
    pkunit.pkok(abs(r["measured"]["rms_x_mm"] / 0.6 - 1) < 0.03, "{}", r["measured"])
    pkunit.pkok(abs(r["measured"]["rms_y_mm"] / 0.9 - 1) < 0.03, "{}", r["measured"])
    pkunit.pkeq((80, 60), (len(r["measured"]["image"]), len(r["measured"]["image"][0])))
    # the twin's over the same area, in bins of two of the shown pixels (`awa_twin.histogram_bin()`: Scott's rule, 9, does not cap it)
    b = round(r["twin"]["bin_mm"] / r["display_pixel_mm"])
    pkunit.pkeq(2, b)
    pkunit.pkeq(
        (math.ceil(80 / b), math.ceil(60 / b)),
        (len(r["twin"]["image"]), len(r["twin"]["image"][0])),
    )
    pkunit.pkeq(1.0, max(max(x) for x in r["measured"]["image"]))
    # the twin's rms size is the stub's, from the matching solenoid
    pkunit.pkok(abs(r["twin"]["rms_x_mm"] / 3.0 - 1) < 0.05, "{}", r["twin"])
    pkunit.pkeq(
        ["rms x", "rms y", "rms x / y", "charge"], [x["name"] for x in r["numbers"]]
    )
    # the charge is the ICT's, in pC, against the twin's
    c = {x["name"]: x for x in r["numbers"]}["charge"]
    pkunit.pkok(abs(c["measured"] - 500.0) < 1e-6, "{}", c)
    pkunit.pkeq(500.0, c["twin"])
    # every knob of the twin, then what was logged and not used, then the pixel size
    s = {x["name"]: x for x in r["settings"]}
    # the charge knob is the logged ICT's, which is not a row of its own
    pkunit.pkeq(
        (500.0, 500.0, "pC"),
        (s["Charge"]["logged"], s["Charge"]["twin"], s["Charge"]["unit"]),
    )
    # an unused entry's row: the twin's element (a klystron's linacs by the AWA notes), its device and entry, and why
    pkunit.pkeq(
        # XCZ1001 drives DT1's y (AWA's frame, `hints.yaml` trims)
        ("Gun", "L3, L5", "DT1 y", "SolM", "YAG1", "EEX dipole 1", None),
        tuple(
            server._element(k)
            for k in (
                "cavities/G4/phase",
                "cavities/K3/amplitude",
                "magnets/XCZ1001/bact",
                "magnets/MSol/ctrl",
                "screens/DYG1/yag",
                "magnets/DPZ2001/bact",
                "AWA:Drive:DS5:RB",
            )
        ),
    )
    pkunit.pkre("phase", server._unused_note("cavities/G4/phase"))
    pkunit.pkre("field", server._unused_note("cavities/G4/amplitude"))
    pkunit.pkeq("", server._unused_note("magnets/XCZ1001/bact"))
    # each row's run-file device and entry (awa_tools' device YAML), none for a knob nothing logs
    pkunit.pkeq(
        ("ICT1 charge_nC", "YCZ1001 bctrl", "MSol bact", None, None),
        tuple(
            s[n]["device"]
            for n in (
                "Charge",
                "DT1 kick x",
                "SolM current",
                "Laser offset x",
                "Gun phase",
            )
        ),
    )
    pkunit.pkeq(False, "AWAVXI11ICT:Ch1" in s)
    # the knobs (the EEX dipole's is EYG1's alone), then the trim kick scale and the pixel size
    pkunit.pkeq(
        [k for k in twin.KNOBS if k != "EEX_D1_P_MeV"] + ["trim_T_mm_per_A"],
        [x["key"] for x in r["settings"] if x["key"]][:-1],
    )
    # logged as read, run calibrated (`pv_map.solenoid_current()`)
    pkunit.pkeq(200.0, s["SolM current"]["logged"])
    pkunit.pkeq(pv_map.solenoid_current("SolM", 200.0), s["SolM current"]["twin"])
    pkunit.pkeq(True, s["SolM current"]["scanned"])
    pkunit.pkeq("scanned", s["SolM current"]["note"])
    pkunit.pkeq(False, s["SolBF current"]["scanned"])
    # a knob with no logged value is at its nominal one
    pkunit.pkeq(None, s["Gun phase"]["logged"])
    pkunit.pkeq(0.0, s["Gun phase"]["twin"])
    pkunit.pkeq(1.0, s["Gun power"]["twin"])
    # what the twin does not use is shown as logged
    pkunit.pkeq(None, s["LLRF:K1:Amp:SetPoint"]["twin"])
    pkunit.pkeq(None, s["LLRF:K1:Amp:SetPoint"]["key"])
    pkunit.pkeq("SolM_current", s["SolM current"]["key"])
    # a solenoid's readback is its row's logged value, not a row of its own
    pkunit.pkeq(False, "AWA:Drive:DS3:RB" in s)
    pkunit.pkeq(False, "SolM_current" in s)
    pkunit.pkeq(False, s["LLRF:K1:Amp:SetPoint"]["editable"])
    pkunit.pkeq(0.1, s["pixel size"]["twin"])


def test_step_cached():
    from pykern import pkunit

    v, t = _viewer(pkunit.empty_work_dir())
    pkunit.pkeq({"running": False}, v.progress())
    a = v.step("Cam_SolMScan", 0, {})
    pkunit.pkeq(True, v.step("Cam_SolMScan", 0, {}) is a)
    pkunit.pkeq(1, len(t.calls))
    # another step, or other edits, are other results
    v.step("Cam_SolMScan", 1, {})
    v.step("Cam_SolMScan", 0, {"SolBF_current": 500})
    pkunit.pkeq(3, len(t.calls))
    # a quick or slow request runs its twin, cached apart; with none it is the standard one's
    pkunit.pkeq(True, v.step("Cam_SolMScan", 0, {}, mode="quick") is a)
    pkunit.pkeq(True, v.step("Cam_SolMScan", 0, {}, mode="slow") is a)
    with pkunit.pkexcept("not one of"):
        v.step("Cam_SolMScan", 0, {}, mode="fast")
    from awa_twin_apps.twin_viewer import server

    q = _Twin()
    w = server.Viewer(v.data, t, quick=q)
    r = w.step("Cam_SolMScan", 0, {}, mode="quick")
    pkunit.pkeq((1, "quick"), (len(q.calls), r["mode"]))
    f = w.step("Cam_SolMScan", 0, {})
    pkunit.pkeq((1, "standard"), (len(q.calls), f["mode"]))
    pkunit.pkeq(True, w.step("Cam_SolMScan", 0, {}, mode="quick") is r)
    pkunit.pkeq(1, len(q.calls))
    # the standard and slow twins given as functions are built only for their runs: not for the datasets or a quick
    # step
    built = []

    def _builder(name, n):
        def _build():
            built.append(name)
            return t

        _build.n_particles = n
        return _build

    z = server.Viewer(
        v.data, _builder("standard", 7), quick=q, slow=_builder("slow", 21)
    )
    d = z.datasets()
    pkunit.pkeq(7, d["particles"])
    pkunit.pkeq(
        (7, 21, 1),
        (
            d["twins"]["standard"]["particles"],
            d["twins"]["slow"]["particles"],
            d["twins"]["slow"]["bin_pixels"],
        ),
    )
    z.step("Cam_SolMScan", 1, {}, mode="quick")
    pkunit.pkeq([], built)
    z.step("Cam_SolMScan", 1, {})
    pkunit.pkeq(["standard"], built)
    o = z.step("Cam_SolMScan", 1, {}, mode="slow")
    pkunit.pkeq(["standard", "slow"], built)
    # the slow twin's image in finer bins: one of the shown pixels (the standard's two)
    pkunit.pkeq(1, round(o["twin"]["bin_mm"] / o["display_pixel_mm"]))
    # an address's mode, its older quick, else quick
    pkunit.pkeq(
        ["slow", "quick", "standard", "quick"],
        [
            server._mode(x)
            for x in ({"mode": ["slow"]}, {"quick": ["1"]}, {"quick": ["0"]}, {})
        ],
    )


def test_lost_beam():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import twin
    from awa_twin_apps.twin_viewer import server

    class _Lost(_Twin):
        def run(self, values, screen="YAG1"):
            self.calls.append(dict(values))
            return twin.Beam(numpy.empty(0), numpy.empty(0), 0.0)

    t = _Lost()
    v = server.Viewer(_write_data(pkunit.empty_work_dir()), t)
    # the step is shown: the measured image, a blank twin's, and why
    r = v.step("Cam_SolMScan", 0, {})
    pkunit.pkre("lost the beam", r["error"])
    pkunit.pkok(numpy.array(r["measured"]["image"]).max() > 0, "no measured image")
    pkunit.pkeq(0.0, float(numpy.array(r["twin"]["image"]).max()))
    pkunit.pkeq(None, r["position"]["twin"])
    n = {x["name"]: x for x in r["numbers"]}
    pkunit.pkeq((None, None), (n["rms x"]["twin"], n["rms x / y"]["twin"]))
    # a size of 0 (a beam one pixel high) or none has no ratio, not an error
    pkunit.pkeq(
        (None, None, 2.0),
        (server._ratio(1.0, 0.0), server._ratio(None, 1.0), server._ratio(2.0, 1.0)),
    )
    # the curve has no twin point for it
    pkunit.pkeq(None, v.curve("Cam_SolMScan", {})["steps"][0]["twin"])
    # a beam the twin keeps has no error
    pkunit.pkeq(
        None, _viewer(pkunit.empty_work_dir())[0].step("Cam_SolMScan", 0, {})["error"]
    )


def test_edits():
    from pykern import pkunit

    v, t = _viewer(pkunit.empty_work_dir())
    base = v.step("Cam_SolMScan", 0, {})
    r = v.step("Cam_SolMScan", 0, {"SolM_current": 123, "pixel_mm": 0.2})
    # an edit replaces the logged current, and is what the twin ran with
    pkunit.pkeq(123.0, t.calls[-1]["SolM_current"])
    from awa_twin_apps import pv_map

    pkunit.pkeq(pv_map.solenoid_current("SolBF", 552.0), t.calls[-1]["SolBF_current"])
    s = {x["name"]: x for x in r["settings"]}
    pkunit.pkeq(
        (True, 100.0, 123.0),
        (
            s["SolM current"]["edited"],
            s["SolM current"]["logged"],
            s["SolM current"]["twin"],
        ),
    )
    pkunit.pkeq(False, s["SolBF current"]["edited"])
    pkunit.pkeq({"SolM_current": 123.0, "pixel_mm": 0.2}, r["edits"])
    # the pixel size scales the measured image only
    pkunit.pkok(
        abs(r["measured"]["rms_x_mm"] / base["measured"]["rms_x_mm"] - 2) < 1e-6,
        "{}",
        r["measured"],
    )
    pkunit.pkeq(0.2, s["pixel size"]["twin"])
    pkunit.pkeq(0.1, s["pixel size"]["logged"])


def test_knobs():
    """The Gun's and L1's power and phase, the kicks of DT1 and DT2 and SolL1 are edited like the
    solenoids, and are at their nominal values until they are."""
    from pykern import pkunit

    from awa_twin_apps import pv_map

    v, t = _viewer(pkunit.empty_work_dir())
    base = v.step("Cam_SolMScan", 0, {})
    s = {x["key"]: x for x in base["settings"] if x["key"]}
    pkunit.pkeq(
        (False, 1.0, None),
        (
            s["L1_P_actual"]["edited"],
            s["L1_P_actual"]["twin"],
            s["L1_P_actual"]["logged"],
        ),
    )
    pkunit.pkeq(1.0, s["SolL1_current"]["twin"])
    edits = {
        "Gun_P_actual": 1.1,
        "Gun_phid": 5,
        "L1_phid": -3,
        "DT1_strength_x": 0.2,
        "DT2_strength_y": -0.1,
        "SolL1_current": 20,
    }
    r = v.step("Cam_SolMScan", 0, edits)
    # what the twin is given: the logged currents and charge and the edits (it supplies the
    # nominal rest)
    c = dict(t.calls[-1])
    pkunit.pkok(abs(c.pop("charge_pC") - 500.0) < 1e-6, "{}", t.calls[-1])
    pkunit.pkeq(
        {
            **edits,
            "SolBF_current": pv_map.solenoid_current("SolBF", 552.0),
            "SolM_current": pv_map.solenoid_current("SolM", 100.0),
            "SolL2_current": pv_map.solenoid_current("SolL2", 1.5),
        },
        c,
    )
    s = {x["key"]: x for x in r["settings"] if x["key"]}
    for k, x in edits.items():
        pkunit.pkeq((True, float(x)), (s[k]["edited"], s[k]["twin"]))
    pkunit.pkeq(False, s["L1_P_actual"]["edited"])
    pkunit.pkeq(5.0, s["Gun_phid"]["twin"])
    pkunit.pkeq("deg", s["Gun_phid"]["unit"])
    pkunit.pkeq("T*mm", s["DT1_strength_x"]["unit"])


def test_charge_knob():
    """The charge is the logged ICT's until it is edited, and the twin runs with it."""
    from pykern import pkunit

    v, t = _viewer(pkunit.empty_work_dir())
    r = v.step("Cam_SolMScan", 0, {"charge_pC": 300})
    pkunit.pkeq(300.0, t.calls[-1]["charge_pC"])
    s = {x["key"]: x for x in r["settings"] if x["key"]}
    pkunit.pkeq(
        (True, 500.0, 300.0),
        (s["charge_pC"]["edited"], s["charge_pC"]["logged"], s["charge_pC"]["twin"]),
    )
    c = {x["name"]: x for x in r["numbers"]}["charge"]
    # the twin's beam is the edited charge, against the logged one
    pkunit.pkeq((500.0, 300.0), (c["measured"], c["twin"]))


def test_edits_refused():
    from pykern import pkunit

    v = _viewer(pkunit.empty_work_dir())[0]
    for edits, err in (
        ({"EMQ1": 1.0}, "not editable"),
        # the twin's variables, not the elements
        ({"SolM": 1.0}, "not editable"),
        ({"Gun_P_actual": -1.0}, "must not be negative"),
        ({"charge_pC": 0}, "must be positive"),
        ({"laser_sigma_mm": 0}, "must be positive"),
        ({"laser_scale_x": 0}, "must be positive"),
        ({"laser_thin": 1.0}, "from 0 to under 1"),
        ({"laser_thin": -0.1}, "from 0 to under 1"),
        ({"laser_length_ps": -1}, "must be positive"),
        ({"laser_rise_ps": -0.1}, "must not be negative"),
        ({"work_function_eV": 0}, "must be positive"),
        ({"source.energy_mev": 1.0}, "not editable"),
        ({"SolM_current": float("nan")}, "finite number"),
        ({"SolM_current": True}, "finite number"),
        ({"SolM_current": "1"}, "finite number"),
        ({"pixel_mm": 0}, "positive"),
        ([1], "must be an object"),
    ):
        with pkunit.pkexcept(err):
            v.step("Cam_SolMScan", 0, edits)
    with pkunit.pkexcept("has 2 steps"):
        v.step("Cam_SolMScan", 2, {})
    with pkunit.pkexcept("nope"):
        v.step("nope", 0, {})


def test_http():
    import http.server
    import json
    import threading
    import urllib.error
    import urllib.parse
    import urllib.request

    from pykern import pkunit

    from awa_twin_apps.twin_viewer import server

    server.VIEWER = _viewer(pkunit.empty_work_dir())[0]
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        u = f"http://127.0.0.1:{s.server_address[1]}"

        def _get(path):
            try:
                with urllib.request.urlopen(u + path) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                b = e.read()
                return e.code, json.loads(b) if b.startswith(b"{") else b.decode()

        c, d = _get("/api/datasets")
        pkunit.pkeq(200, c)
        pkunit.pkeq(2, len(d["datasets"]))
        c, r = _get("/api/step?scan=Cam_SolMScan&step=1")
        pkunit.pkeq(200, c)
        pkunit.pkeq(200.0, r["value"])
        e = urllib.parse.quote(json.dumps({"EMQ1": 1}))
        c, r = _get(f"/api/step?scan=Cam_SolMScan&step=1&edits={e}")
        pkunit.pkeq(400, c)
        pkunit.pkre("not editable", r["error"])
        e = urllib.parse.quote(json.dumps({"Gun_phid": 5, "L1_P_actual": 1.2}))
        c, r = _get(f"/api/step?scan=Cam_SolMScan&step=1&edits={e}")
        pkunit.pkeq(200, c)
        pkunit.pkeq({"Gun_phid": 5.0, "L1_P_actual": 1.2}, r["edits"])
        c, r = _get("/api/step?scan=Cam_SolMScan&step=9")
        pkunit.pkeq(400, c)
        # the page, and no way out of the static directory
        with urllib.request.urlopen(u + "/") as r:
            pkunit.pkeq(200, r.status)
            pkunit.pkre("text/html", r.headers["Content-Type"])
            pkunit.pkre("AWA Twin Viewer", r.read().decode())
        with urllib.request.urlopen(u + "/app.js") as r:
            pkunit.pkre("javascript", r.headers["Content-Type"])
        pkunit.pkeq(404, _get("/../server.py")[0])
        pkunit.pkeq(404, _get("/nope.html")[0])
    finally:
        s.shutdown()
        server.VIEWER = None


def test_run_dataset():
    from awa_twin_apps import synthetic_camera as _sc

    # the test's frames are drawn without a camera angle (`synthetic_camera.CAMERAS`' measured ones)
    _sc.CAMERAS = {}
    import numpy
    from pykern import pkunit

    from awa_twin_apps import pv_map
    from awa_twin_apps.twin_viewer import server

    t = _RunTwin()
    v = server.Viewer(_write_run(pkunit.empty_work_dir()), t)
    d = {x["scan"]: x for x in v.datasets()["datasets"]}
    pkunit.pkeq(["eyg", "off", "run"], sorted(d))
    r = d["run"]
    pkunit.pkeq(
        ("XCZ1001 setpoint [A]", "YAG2", True, [-1.0, 0.0, 1.0]),
        (r["axis"], r["screen"], r["beam"], r["values"]),
    )
    pkunit.pkeq("DT1", r["scanned"])
    # RF off is flagged; EYG1 is the EEX branch's screen
    pkunit.pkeq(False, d["off"]["beam"])
    pkunit.pkeq("EYG1", d["eyg"]["screen"])
    # a camera the twin has no screen for is listed but not run
    e = pv_map.RUN_SCREENS.pop("EYG1")
    try:
        # a store of its own: the mapping is changed here, not in pv_map.py, which the kept files are stamped with
        from awa_twin_apps import preprocess

        w = server.Viewer(
            v.data,
            _RunTwin(),
            store=preprocess.Store(v.data, pkunit.work_dir().join("unmapped")),
        )
        pkunit.pkeq(None, w._dataset("eyg")["screen"])
        with pkunit.pkexcept("no screen for its camera"):
            w.step("eyg", 0, {})
    finally:
        pv_map.RUN_SCREENS["EYG1"] = e
    s = v.step("run", 2, {})
    # the twin ran at YAG2 with the trim's kick, and the solenoid from its readback
    c = t.calls[0]
    pkunit.pkeq("YAG2", c[1])
    pkunit.pkeq(pv_map.TRIM_T_MM_PER_A, c[0]["DT1_strength_y"])
    pkunit.pkeq(pv_map.solenoid_current("SolM", 399.0), c[0]["SolM_current"])
    # the measured beam from the YAG's center, the twin's from its axis, in AWA's frame (the frame's (x, y) -> (-y, x))
    pkunit.pkok(abs(s["position"]["measured"]["x"] - 5.0) < 0.1, "{}", s["position"])
    pkunit.pkok(abs(s["position"]["measured"]["y"] - 5.0) < 0.1, "{}", s["position"])
    # both images over the whole screen, in mm from its center with y up, each beam where it is: the measured one's
    # peak at its position, the twin's at its own
    pkunit.pkeq("screen", s["frame"])
    x0, x1, y0, y1 = s["measured"]["extent_mm"]
    pkunit.pkok(
        abs(x0 + x1) < 1e-9 and abs(y0 + y1) < 1e-9 and y0 > 0 > y1,
        "{}",
        s["measured"]["extent_mm"],
    )

    def _peak(image, extent):
        a = numpy.array(image, dtype=float)
        i, j = numpy.unravel_index(numpy.nanargmax(a), a.shape)
        e0, e1, f0, f1 = extent
        return (
            e0 + (j + 0.5) * (e1 - e0) / a.shape[1],
            f0 + (i + 0.5) * (f1 - f0) / a.shape[0],
        )

    px, py = _peak(s["measured"]["image"], s["measured"]["extent_mm"])
    pkunit.pkok(
        abs(px - 5.0) < 1.0 and abs(py - 5.0) < 1.0, "measured peak {} {}", px, py
    )
    # the twin's in bins of its own (`awa_twin.histogram_bin()`), a whole number of the camera's
    b = s["twin"]["bin_mm"] / s["display_pixel_mm"]
    pkunit.pkok(abs(b - round(b)) < 1e-9 and b >= 1, "bin {}", s["twin"]["bin_mm"])
    tx, ty = _peak(s["twin"]["image"], s["twin"]["extent_mm"])
    o = s["position"]["offset"] or {"x": 0.0, "y": 0.0}
    pkunit.pkok(
        abs(tx - s["position"]["twin"]["x"] - o["x"]) < max(1.0, s["twin"]["bin_mm"])
        and abs(ty - s["position"]["twin"]["y"] - o["y"])
        < max(1.0, s["twin"]["bin_mm"]),
        "twin peak {} {} at {} + {}",
        tx,
        ty,
        s["position"]["twin"],
        o,
    )
    pkunit.pkok(
        abs(s["position"]["twin"]["y"] - 10.0 * pv_map.TRIM_T_MM_PER_A) < 0.1,
        "{}",
        s["position"],
    )
    pkunit.pkeq(["position x", "position y"], [n["name"] for n in s["numbers"]][:2])
    # the scanned element's rows are marked
    pkunit.pkeq(
        {"DT1_strength_x", "DT1_strength_y"},
        {x["key"] for x in s["settings"] if x["scanned"]},
    )
    # the trim scale edit scales the kick (twice the scale, twice the kick)
    v.step("run", 2, {"trim_T_mm_per_A": 2.0 * pv_map.TRIM_T_MM_PER_A})
    pkunit.pkeq(2.0 * pv_map.TRIM_T_MM_PER_A, t.calls[1][0]["DT1_strength_y"])
    # the curve: measured everywhere, the twin's where it has been simulated
    c = v.curve("run", {})
    pkunit.pkeq("XCZ1001 setpoint [A]", c["axis"])
    pkunit.pkeq([-1.0, 0.0, 1.0], [x["value"] for x in c["steps"]])
    pkunit.pkeq(
        [None, None, True], [None if x["twin"] is None else True for x in c["steps"]]
    )
    pkunit.pkeq(1, c["done"])
    pkunit.pkok(numpy.isfinite(c["steps"][0]["measured"]["x"]), "{}", c)


def test_run_screens():
    from awa_twin_apps import synthetic_camera as _sc

    _sc.CAMERAS = {}
    from pykern import pkunit

    from awa_twin_apps import pv_map
    from awa_twin_apps.twin_viewer import server

    # a run whose last step is on another camera (a centering run's): the dataset is listed at its first step's
    # screen, and each step runs, is offset and is listed at its own
    t = _RunTwin()
    v = server.Viewer(
        _write_run(pkunit.empty_work_dir(), ("DYG2", "DYG2", "DYG3")),
        t,
        fit_values={
            "scale": pv_map.TRIM_T_MM_PER_A,
            "offsets": {"YAG2": {"x": 1.0, "y": 0.0}, "YAG3": {"x": 2.0, "y": 0.0}},
        },
    )
    pkunit.pkeq("YAG2", v._dataset("run")["screen"])
    s = v.step("run", 2, {})
    pkunit.pkeq(("YAG3", "YAG3"), (t.calls[-1][1], s["screen"]))
    pkunit.pkeq({"x": 2.0, "y": 0.0}, s["position"]["offset"])
    v.step("run", 0, {})
    pkunit.pkeq("YAG2", t.calls[-1][1])


def test_observations():
    from awa_twin_apps import synthetic_camera as _sc

    # the test's frames are drawn without a camera angle (`synthetic_camera.CAMERAS`' measured ones)
    _sc.CAMERAS = {}
    from pykern import pkunit

    from awa_twin_apps.twin_viewer import server

    v = server.Viewer(_write_carry(pkunit.empty_work_dir()), _RunTwin())
    o = {(x["scan"], x["step"]): x for x in v.observations()}
    pkunit.pkeq(["a", "b"], sorted({x["scan"] for x in o.values()}))
    # a records XCZ1001 (DT1's y) only: YCZ1001 was never set, so 0
    pkunit.pkeq(0.7, o[("a", 2)]["trims"]["DT1_strength_y"])
    pkunit.pkeq(0.0, o[("a", 2)]["trims"]["DT1_strength_x"])
    # b records YCZ1001 only: XCZ1001 stays where a left it
    pkunit.pkeq(0.7, o[("b", 0)]["trims"]["DT1_strength_y"])
    pkunit.pkeq([0.2, 0.4], [o[("b", i)]["trims"]["DT1_strength_x"] for i in (0, 1)])
    pkunit.pkeq(True, o[("b", 0)]["time"] > o[("a", 2)]["time"])


def test_carry_and_fit():
    from awa_twin_apps import synthetic_camera as _sc

    # the test's frames are drawn without a camera angle (`synthetic_camera.CAMERAS`' measured ones)
    _sc.CAMERAS = {}
    from pykern import pkunit

    from awa_twin_apps import pv_map
    from awa_twin_apps.twin_viewer import server

    k = pv_map.TRIM_T_MM_PER_A
    t = _RunTwin()
    v = server.Viewer(_write_carry(pkunit.empty_work_dir()), t)
    # b records YCZ1001 only: the twin is run with XCZ1001 where a left it (0.7 A)
    v.step("b", 0, {})
    c = t.calls[-1][0]
    pkunit.pkeq(0.7 * k, c["DT1_strength_y"])
    pkunit.pkeq(0.2 * k, c["DT1_strength_x"])
    # with a fit: its kick per ampere replaces the default, its offset is added to the twin's position
    t = _RunTwin()
    f = {"scale": 0.5, "offsets": {"YAG2": {"x": 1.0, "y": -2.0}}, "path": "f.json"}
    v = server.Viewer(_write_carry(pkunit.empty_work_dir()), t, fit_values=f)
    pkunit.pkeq({"path": "f.json", "scale": 0.5}, v.datasets()["fit"])
    r = v.step("a", 2, {})
    pkunit.pkeq(0.7 * 0.5, t.calls[-1][0]["DT1_strength_y"])
    pkunit.pkeq({"x": 1.0, "y": -2.0}, r["position"]["offset"])
    n = {x["name"]: x for x in r["numbers"]}
    raw = r["position"]["twin"]
    pkunit.pkok(
        abs(n["position x (twin + offset)"]["twin"] - raw["x"] - 1.0) < 1e-9, "{}", n
    )
    pkunit.pkok(
        abs(n["position y (twin + offset)"]["twin"] - raw["y"] + 2.0) < 1e-9, "{}", n
    )
    # the curve is the twin's position plus the offset
    c = v.curve("a", {})
    pkunit.pkok(abs(c["steps"][2]["twin"]["x"] - raw["x"] - 1.0) < 1e-9, "{}", c)
    # an edit of the scale replaces the fit's
    v.step("a", 2, {"trim_T_mm_per_A": 1.0})
    pkunit.pkeq(0.7 * 1.0, t.calls[-1][0]["DT1_strength_y"])
    s = {x["key"]: x for x in r["settings"] if x["key"]}
    # the common row is an edit only; each trim's row is its setpoint [A], the kick the twin ran with, and its gain
    pkunit.pkeq(None, s["trim_T_mm_per_A"]["twin"])
    d = s["DT1_strength_y"]
    pkunit.pkok(abs(d["logged"] - 0.7) < 1e-9, "{}", d)
    pkunit.pkeq("A", d["logged_unit"])
    pkunit.pkok(abs(d["twin"] - 0.7 * 0.5) < 1e-9, "{}", d)
    pkunit.pkre(r"0\.500 T\*mm/A \(the fit's\) x the setpoint", d["note"])
    pkunit.pkok(abs(d["kick"]["setpoint"]["value"] - 0.7 * 0.5) < 1e-9, "{}", d)
    pkunit.pkeq(None, s["SolM_current"]["kick"])
    # the calibration's steady steering is added to every trim's kick, logged or not
    t = _RunTwin()
    v = server.Viewer(
        _write_carry(pkunit.empty_work_dir()),
        t,
        fit_values={
            **f,
            "steering": {"DT1_strength_y": 0.1, "DT7_strength_y": -0.2},
            "source": {
                "a": {"laser_x_mm": 0.4, "gun_yaw_mrad": -0.3},
                "b": {"laser_x_mm": 9.0},
            },
        },
    )
    r = v.step("a", 2, {})
    # the run's source (its laser offset and the gun's tilt) is the twin's, and shows in the settings
    pkunit.pkeq(
        (0.4, -0.3), (t.calls[-1][0]["laser_x_mm"], t.calls[-1][0]["gun_yaw_mrad"])
    )
    pkunit.pkeq(
        0.4, {x["key"]: x for x in r["settings"] if x["key"]}["laser_x_mm"]["twin"]
    )
    pkunit.pkok(
        abs(t.calls[-1][0]["DT1_strength_y"] - (0.7 * 0.5 + 0.1)) < 1e-12,
        "{}",
        t.calls[-1][0],
    )
    d = {x["key"]: x for x in r["settings"] if x["key"]}["DT1_strength_y"]
    pkunit.pkok(abs(d["twin"] - (0.7 * 0.5 + 0.1)) < 1e-12, "{}", d)
    pkunit.pkok(abs(d["kick"]["setpoint"]["value"] - 0.7 * 0.5) < 1e-12, "{}", d)
    pkunit.pkeq(
        (["setpoint", "steering"], 0.1),
        (sorted(d["kick"]), d["kick"]["steering"]["value"]),
    )
    # an edit of a part replaces that part only; the kick is the parts' sum
    r = v.step("a", 2, {"DT1_strength_y.steering": 0.3})
    pkunit.pkok(
        abs(t.calls[-1][0]["DT1_strength_y"] - (0.7 * 0.5 + 0.3)) < 1e-12,
        "{}",
        t.calls[-1][0],
    )
    d = {x["key"]: x for x in r["settings"] if x["key"]}["DT1_strength_y"]
    pkunit.pkeq(
        (True, False, True),
        (d["edited"], d["kick"]["setpoint"]["edited"], d["kick"]["steering"]["edited"]),
    )
    pkunit.pkok(abs(d["twin"] - (0.7 * 0.5 + 0.3)) < 1e-12, "{}", d)
    # an edit of the setpoint's kick keeps the steering
    v.step("a", 2, {"DT1_strength_y": 0.2})
    pkunit.pkok(
        abs(t.calls[-1][0]["DT1_strength_y"] - 0.3) < 1e-12, "{}", t.calls[-1][0]
    )
    with pkunit.pkexcept("not editable"):
        v.step("a", 2, {"SolM_current.steering": 0.1})
    pkunit.pkeq(-0.2, t.calls[-1][0]["DT7_strength_y"])


def test_carry_restored():
    from awa_twin_apps import synthetic_camera as _sc

    # the test's frames are drawn without a camera angle (`synthetic_camera.CAMERAS`' measured ones)
    _sc.CAMERAS = {}
    from pykern import pkunit

    from awa_twin_apps import pv_map
    from awa_twin_apps.twin_viewer import server

    k = pv_map.TRIM_T_MM_PER_A
    t = _RunTwin()
    # `c` leaves XCZ1001 at 0.3 A; the scan of it after (a restoring scan's name, `hints.restored_scan()`) ends at
    # 0.7 A and puts it back; `b` records YCZ1001 only
    s = "XCZ1001_DYG2_20261119_213430"
    v = server.Viewer(
        _write_carry(
            pkunit.empty_work_dir(),
            (
                ("c", "XCZ1001", ("21:30:00",), (0.3,)),
                (s, "XCZ1001", ("21:34:30", "21:34:31", "21:34:32"), (-1.0, 0.0, 0.7)),
                ("b", "YCZ1001", ("21:40:00", "21:40:01"), (0.2, 0.4)),
            ),
        ),
        t,
    )
    v.step("b", 0, {})
    pkunit.pkeq(0.3 * k, t.calls[-1][0]["DT1_strength_y"])
    # during the scan it is as the scan set it
    o = {(x["scan"], x["step"]): x for x in v.observations()}
    pkunit.pkeq(0.7, o[(s, 2)]["trims"]["DT1_strength_y"])
    pkunit.pkeq(0.3, o[("b", 0)]["trims"]["DT1_strength_y"])


def test_settings_upstream():
    """The settings list only the knobs and logged PVs whose elements are upstream of the dataset's screen."""
    from pykern import pkunit

    from awa_twin_apps.twin_viewer import server

    class _Placed(_RunTwin):
        def positions(self):
            return {
                "Gun": 0.0,
                "SolM": 0.0,
                "DT1": 0.7,
                "YAG2": 6.29,
                "L4": 6.99,
                "DT5": 7.04,
                "DT12": 16.06,
                "YAG5": 16.44,
            }

    v = server.Viewer(_write_run(pkunit.empty_work_dir()), _Placed())
    s = v.step("run", 2, {})
    k = {x["key"] or x.get("entry") or x["name"] for x in s["settings"]}
    for n in (
        "DT1_strength_x",
        "SolM_current",
        "charge_pC",
        "cavities/G4/amplitude",
        "trim_T_mm_per_A",
        "pixel_mm",
    ):
        pkunit.pkok(n in k, "{} not listed: {}", n, k)
    # a knob's own entry is its row, not an unused one
    for n in (
        "DT5_strength_x",
        "L4_P_actual",
        "DT12_strength_y",
        "EEX_D1_P_MeV",
        "magnets/XCZ1001/bctrl",
    ):
        pkunit.pkok(n not in k, "{} listed", n)
    # EYG1's beam is the twin's at YAG5, through the EEX dipole
    p = _Placed().positions()
    pkunit.pkeq(
        (True, True, False, True, False),
        (
            server._upstream("DT12_strength_x", "EYG1", p),
            server._upstream("EEX_D1_P_MeV", "EYG1", p),
            server._upstream("EEX_D1_P_MeV", "YAG5", p),
            server._upstream("cavities/K4/phase", "EYG1", p),
            server._upstream("magnets/DPZ2001/bact", "YAG2", p),
        ),
    )


class _RunTwin:
    """A stub twin for run files: a round beam of 1 mm rms, 10 mm in y per T*mm of DT1's y kick (XCZ1001's, AWA's
    frame) off the axis."""

    n_particles = 2000

    def __init__(self):
        self.calls = []

    def defaults(self):
        from awa_twin_apps import twin

        return {k: 0.0 for k in twin.KNOBS}

    def elements(self):
        return []

    def run(self, values, screen="YAG1"):
        import numpy

        from awa_twin_apps import twin

        self.calls.append((dict(values), screen))
        rng = numpy.random.default_rng(3)
        return twin.Beam(
            x_mm=rng.normal(0, 1.0, 20000),
            y_mm=rng.normal(10.0 * values.get("DT1_strength_y", 0.0), 1.0, 20000),
            charge_pc=500.0,
        )


class _Twin:
    """A stub twin: a round beam whose rms size [mm] is 1 + SolM / 100, and a record of its runs."""

    n_particles = 2000

    def __init__(self):
        self.calls = []

    def elements(self):
        return [
            {"name": "SolBF", "kind": "solenoid", "z_m": -0.5, "width_m": 0.15},
            {"name": "YAG1", "kind": "screen", "z_m": 2.9, "width_m": 0.05},
        ]

    def defaults(self):
        """Nominal values: the currents as the twin builds them, the cavities' power 1, no
        phase offset and no kicks."""
        from awa_twin_apps import twin

        nominal = {
            "SolBF": 550.0,
            "SolM": 440.0,
            "SolL1": 1.0,
            "SolL2": 1.0,
            "SolL4": 1.0,
        }
        return {
            k: (
                1000.0
                if k == twin.CHARGE_KNOB
                else (
                    nominal[k.split("_")[0]]
                    if k.endswith("_current")
                    else float(k.endswith("P_actual"))
                )
            )
            for k in twin.KNOBS
        }

    def run(self, values, screen="YAG1"):
        import numpy

        from awa_twin_apps import twin

        self.calls.append(dict(values))
        s = 1.0 + values["SolM_current"] / 100.0
        rng = numpy.random.default_rng(3)
        return twin.Beam(
            x_mm=rng.normal(0, s, 20000),
            y_mm=rng.normal(0, s, 20000),
            charge_pc=values.get("charge_pC", 1000.0),
        )


def _viewer(root):
    """A `Viewer` of synthetic scans (`_write_data`) with a stub twin, and the twin."""
    from awa_twin_apps.twin_viewer import server

    t = _Twin()
    return server.Viewer(_write_data(root), t), t


def _write_data(root):
    """`Cam_SolMScan` at 100 and 200 A (scanning DS3), and `Cam_Sol4Scan` at 70 A (scanning DS5).
    Each step's processed image is a 60 x 80 gaussian of sigma 6 (x) and 9 (y) pixels, at 0.1
    mm."""
    import h5py
    import numpy

    d = root.join("data")
    d.ensure(dir=True)
    y, x = numpy.mgrid[0:80, 0:60]
    processed = 1000 * numpy.exp(
        -((x - 29.5) ** 2 / 2 / 6**2 + (y - 39.5) ** 2 / 2 / 9**2)
    )

    def _file(name, ds3, ds5):
        with h5py.File(str(d.join(name)), "w") as f:
            f["images"] = numpy.zeros((2, 8, 8), dtype="uint16")
            f["processed_image"] = processed.astype("float32")
            for k, v in (
                ("AWA:Drive:DS1:RB", 552.0),
                ("AWA:Drive:DS3:RB", ds3),
                ("AWA:Drive:DS5:RB", ds5),
                ("AWAVXI11ICT:Ch1", 5e-10),
                ("LLRF:K1:Amp:SetPoint", 4.2),
            ):
                f[k] = numpy.full(2, v)
            f["images"].attrs[
                "roi"
            ] = "{'xcenter': 4, 'ycenter': 4, 'xwidth': 8, 'ywidth': 8}"
            f["images"].attrs["resolution"] = numpy.float64(0.1)

    _file("Cam_SolMScan_sol_100_10.h5", 100.0, 1.5)
    _file("Cam_SolMScan_sol_200_20.h5", 200.0, 1.5)
    _file("Cam_Sol4Scan_sol_70_30.h5", 250.0, 70.0)
    return d


def _write_run(root, run_cameras=("DYG2", "DYG2", "DYG2")):
    """A data directory of three run files, each a three-entry scan of XCZ1001 (-1, 0, 1 A) on one
    screen (`run`'s steps on `run_cameras`, as a centering run's are on several) with a gaussian beam of sigma 5 pixels at row 110, column 80 + 20 per ampere of a 200 x 160 frame, the YAG
    center at row 60, column 50 and 0.1 mm per pixel: `run` (DYG2, RF on), `off` (DYG2, RF off) and `zone2`
    (EYG1)."""
    import h5py
    import numpy

    d = root.join("data")
    d.ensure(dir=True)
    # stored (rows, columns); the beam is at column 80 + 20 * (the trim's setpoint)
    x, y = numpy.mgrid[0:200, 0:160]

    def _blob(trim):
        return (
            1000 * numpy.exp(-((x - 110) ** 2 + (y - 80 - 20 * trim) ** 2) / 2 / 25)
        ).astype("float32")

    for name, cameras, amp in (
        ("run", run_cameras, 2500.0),
        ("off", ("DYG2",) * 3, 7.0),
        ("eyg", ("EYG1",) * 3, 2500.0),
    ):
        with h5py.File(str(d.join(f"{name}.h5")), "w") as f:
            for i, (t, yag) in enumerate(zip((-1.0, 0.0, 1.0), cameras)):
                g = f.create_group(f"{i:04d}_20261119_21343{i}")
                g.attrs["comment"] = "X scan"
                g.attrs["timestamp"] = f"2026-11-19T21:34:3{i}"
                g["shot_times"] = numpy.array([1.0, 2.0])
                m = g.create_group("devices/magnets")
                m["XCZ1001/bctrl"] = numpy.full(2, t)
                m["MSol/bact"] = numpy.full(2, 399.0)
                g["devices/cavities/G4/amplitude"] = numpy.full(2, amp)
                s = g.create_group(f"devices/screens/{yag}")
                s.attrs["resolution"] = 0.1
                s.attrs["center"] = numpy.array([60.0, 50.0])
                s.attrs["radius"] = 80.0
                s["yag"] = numpy.ones(2)
                im = g.create_group(f"images/{yag}")
                # the beam in the raw frames too, on a dark level with noise (what the viewers measure)
                im["raw"] = (
                    0.6 * numpy.stack([_blob(t), _blob(t)])
                    + 50
                    + 3 * numpy.random.default_rng(i).standard_normal((2, 200, 160))
                ).astype("uint16")
                im["processed"] = numpy.stack([_blob(t), _blob(t)])
    return d


def _write_carry(root, files=None):
    """Run files on DYG2, `files` [(name, trim, times, values)], by default two: `a`, three entries at 21:34:30-32
    recording only XCZ1001 (-1, 0, 0.7 A), and `b`, two at 21:40:00-01 recording only YCZ1001 (0.2, 0.4 A).
    """
    import h5py
    import numpy

    d = root.join("data")
    d.ensure(dir=True)
    x, y = numpy.mgrid[0:200, 0:160]
    blob = (1000 * numpy.exp(-((x - 110) ** 2 + (y - 80) ** 2) / 2 / 25)).astype(
        "float32"
    )
    for name, trim, times, values in files or (
        ("a", "XCZ1001", ("21:34:30", "21:34:31", "21:34:32"), (-1.0, 0.0, 0.7)),
        ("b", "YCZ1001", ("21:40:00", "21:40:01"), (0.2, 0.4)),
    ):
        with h5py.File(str(d.join(f"{name}.h5")), "w") as f:
            for i, (h, t) in enumerate(zip(times, values)):
                g = f.create_group(f"{i:04d}_20261119_{h.replace(':', '')}")
                g.attrs["comment"] = "scan"
                g.attrs["timestamp"] = f"2026-11-19T{h}"
                g["shot_times"] = numpy.array([1.0, 2.0])
                g[f"devices/magnets/{trim}/bctrl"] = numpy.full(2, t)
                g["devices/magnets/MSol/bact"] = numpy.full(2, 399.0)
                g["devices/cavities/G4/amplitude"] = numpy.full(2, 2500.0)
                s = g.create_group("devices/screens/DYG2")
                s.attrs["resolution"] = 0.1
                s.attrs["center"] = numpy.array([60.0, 50.0])
                s["yag"] = numpy.ones(2)
                im = g.create_group("images/DYG2")
                # the beam in the raw frames too, on a dark level with noise (what the viewers measure)
                im["raw"] = (
                    0.6 * numpy.stack([blob, blob])
                    + 50
                    + 3 * numpy.random.default_rng(i).standard_normal((2, 200, 160))
                ).astype("uint16")
                im["processed"] = numpy.stack([blob, blob])
    return d


def test_turned():
    import numpy
    from pykern import pkunit

    from awa_twin_apps import preprocess

    # a beam at x 1, y 2 (x across, y up) seen by a camera turned 90 degrees, at (-2, 1): 2 left of the center, 1 up
    im = numpy.zeros((11, 11))
    im[5 - 1, 5 - 2] = 1.0
    t, p = preprocess._turned(im, {"x": -2.0, "y": 1.0}, 90)
    pkunit.pkeq({"x": 1.0, "y": 2.0}, p)
    # turned back, the pixel is 1 right of the center and 2 up
    pkunit.pkeq(
        (5 - 2, 5 + 1), tuple(int(x) for x in numpy.unravel_index(t.argmax(), t.shape))
    )
    # not turned, nothing changes
    pkunit.pkok(preprocess._turned(im, None, 0)[0] is im, "changed")
