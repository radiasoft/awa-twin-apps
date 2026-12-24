"""va.ioc: the machine's magnets, knobs and frames, with a stand-in for the twin

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_beams():
    import time

    import numpy

    from awa_twin_apps import twin
    from awa_twin_apps.va import ioc
    from pykern import pkunit

    class _Twin:
        def run(self, knobs, screen):
            time.sleep(0.2)
            return twin.Beam(numpy.array([knobs["a"]]), numpy.zeros(1), 1.0)

    def _wait():
        for _ in range(50):
            if not b.busy():
                return
            time.sleep(0.05)

    b = ioc.Beams(_Twin())
    pkunit.pkeq((None, False), b({"a": 1.0}, "YAG1"))
    pkunit.pkok(b.busy(), "the run started")
    # a second setting waits for the first's run to end
    pkunit.pkeq((None, False), b({"a": 2.0}, "YAG1"))
    _wait()
    x, c = b({"a": 1.0}, "YAG1")
    pkunit.pkeq((1.0, True), (float(x.x_mm[0]), c))
    pkunit.pkeq(1, len(b.runs))
    # while the twin runs a new setting: the latest beam at the screen, not current
    x, c = b({"a": 3.0}, "YAG1")
    pkunit.pkeq((1.0, False), (float(x.x_mm[0]), c))
    _wait()
    x, c = b({"a": 3.0}, "YAG1")
    pkunit.pkeq((3.0, True), (float(x.x_mm[0]), c))


def test_design():
    from awa_twin_apps import pv_map, twin
    from awa_twin_apps.va import ioc
    from pykern import pkunit

    # a design with every magnet's knob on (the twin's own design leaves the trims at 0)
    d = {k: 0.0 for k in twin.KNOBS}
    d.update(
        {
            twin.CHARGE_KNOB: 500.0,
            "SolM_current": 300.0,
            "SolL1_current": 2.0,
            "DQ4_K1": -3.0,
        }
    )
    d.update({k: 0.1 for k in pv_map.RUN_TRIMS.values()})
    f = {"scale": 0.27, "scales": {"DT1_strength_y": 0.3}, "offsets": {}}
    s = ioc.design(d, f)
    pkunit.pkeq((None, 500.0), (s["launch"], s["charge_pc"]))
    pkunit.pkeq(ioc.load_config()["exposure"], s["exposure"])
    # the machine's knobs at the design's currents are the design (every magnet awa_tools' YAML has)
    k = ioc.Machine(ioc.YAML_DIR, None, s, fit_values=f).knobs()
    n = {*pv_map.RUN_TRIMS.values(), *pv_map.RUN_QUADS.values()} | {
        f"{x}_current" for x in pv_map.RUN_SOLENOIDS.values()
    }
    pkunit.pkok(
        len(n & set(k)) > 20,
        "the design's magnets are the machine's: {}",
        sorted(n & set(k)),
    )
    for x in n & set(k):
        pkunit.pkok(abs(k[x] - d[x]) < 1e-9, "{}: {} != design {}", x, k[x], d[x])
    # every linac on
    pkunit.pkeq([], [x for x in k if x.endswith("_P_actual")])
    pkunit.pkeq(500.0, k[twin.CHARGE_KNOB])


def test_load_config():
    from pykern import pkunit

    from awa_twin_apps.va import ioc

    d = pkunit.empty_work_dir()
    c = ioc.load_config()
    # the defaults are what the IOC did before they were in a file
    pkunit.pkeq(
        {"solenoid": 0.1, "quad": 1.0, "dipole": 1.0, "trim": 1.0}, c["settle_s"]
    )
    pkunit.pkeq([0.05, 0.1], c["trim_readback_offset_a"])
    pkunit.pkeq([0.59, 0.76], c["jitter_mm"]["YAG5"])
    pkunit.pkeq(({}, {}), (c["start"]["magnets"], c["misalignments"]))
    pkunit.pkeq("C", c["ict_unit"])

    def _load(text):
        d.join("c.yaml").write(text)
        return ioc.load_config(str(d.join("c.yaml")))

    # one value changes, the rest stay; the open mappings take new keys
    c = _load(
        "settle_s: {quad: 2}\njitter_mm: {YAG1: [0.1, 0.2]}\nstart: {magnets: {XCZ1001: 0.3}}\n"
        + "misalignments: {DQ1: {dx_mm: 0.5}}\n"
    )
    pkunit.pkeq(
        {"solenoid": 0.1, "quad": 2.0, "dipole": 1.0, "trim": 1.0}, c["settle_s"]
    )
    pkunit.pkeq(
        ([0.1, 0.2], [0.59, 0.76]), (c["jitter_mm"]["YAG1"], c["jitter_mm"]["YAG5"])
    )
    pkunit.pkeq({"XCZ1001": 0.3}, c["start"]["magnets"])
    pkunit.pkeq({"DQ1": {"dx_mm": 0.5}}, c["misalignments"])
    # a typo, or a value of the wrong form, fails at once
    with pkunit.pkexcept("settle: not a key"):
        _load("settle: {quad: 2}\n")
    with pkunit.pkexcept("settle_s.quads: not a key"):
        _load("settle_s: {quads: 2}\n")
    with pkunit.pkexcept("trim_readback_offset_a"):
        _load("trim_readback_offset_a: [0.1]\n")
    with pkunit.pkexcept("misalignments.DQ1"):
        _load("misalignments: {DQ1: 0.5}\n")
    with pkunit.pkexcept("screen_in_s"):
        _load("screen_in_s: soon\n")
    with pkunit.pkexcept("ict_unit: 'pC' is not one of"):
        _load("ict_unit: pC\n")
    with pkunit.pkexcept("ict_unit"):
        _load("ict_unit: 1\n")


def test_machine():
    import time

    import numpy

    from awa_twin_apps import twin
    from awa_twin_apps.va import ioc
    from pykern import pkunit

    c = ioc.load_config()
    c["settle_s"] = {k: 0.2 for k in c["settle_s"]}
    # the actuators at once and no readback offset here: test_devices has them
    c["screen_in_s"] = c["screen_out_s"] = 0.0
    c["trim_readback_offset_a"] = [0.0, 0.0]
    asked = []

    def _beam(knobs, screen):
        asked.append((dict(knobs), screen))
        # a beam 1 mm to +x and 0.5 mm up, 2000 macroparticles of 0.2 mm; with the trim past 0.5 A the twin is
        # still running the setting, and this is its latest beam
        g = numpy.random.default_rng(1)
        b = twin.Beam(
            1.0 + 0.2 * g.standard_normal(2000),
            0.5 + 0.2 * g.standard_normal(2000),
            1000.0,
        )
        return b, knobs.get("DT1_strength_y", 0.0) <= 0.5

    m = ioc.Machine(
        pkunit.data_dir(),
        _beam,
        {
            "magnets": {"XCZ1001": 0.5},
            "cavities": {"K4": {"amplitude": 14.0, "phase": 10.0}},
            "charge_pc": 1000.0,
            "exposure": {"level": 50.0, "noise": 2.0, "counts": 20000.0},
        },
        fit_values={
            "scale": 0.27,
            "scales": {"DT1_strength_y": 0.3},
            "offsets": {},
            "steering": {"DT7_strength_y": -0.2},
        },
        config=c,
    )
    v = m.supported_variables
    pkunit.pkok(v["AWA:Drive:XCZ1001:RB"].read_only, "a readback is read only")
    pkunit.pkok(not v["AWA:Drive:XCZ1001:Ctrl"].read_only, "a setpoint is writable")
    pkunit.pkeq((64 * 48,), v["AWANIFG:ImgData"].shape)
    for n in ioc.FRAME_GRABBER_PVS.values():
        pkunit.pkok(n in v, "{} is served", n)
    pkunit.pkok("XXXX" not in v, "a placeholder is not served")
    # lume-pva's Runner asks for every variable with the dict of them
    pkunit.pkeq(set(v), set(m.get(v)))
    # the starting state: the trim's kick its current times its own scale, K4 (amplitude 14) off
    k = m.knobs()
    pkunit.pkeq(0.15, round(k["DT1_strength_y"], 9))
    # the calibration's steady steering is added to its trim's kick
    pkunit.pkeq(-0.2, k["DT7_strength_y"])
    pkunit.pkeq(0.0, k["L4_P_actual"])
    pkunit.pkeq(1000.0, k[twin.CHARGE_KNOB])
    # no screen selected: no frame
    pkunit.pkeq(False, m.capture())
    m.set({"AWACamSw:NIFG:Source": 0.0})
    # the screen out: a frame without a beam
    pkunit.pkeq(True, m.capture())
    f = m.get(["AWANIFG:ImgData"])["AWANIFG:ImgData"]
    pkunit.pkok(f.max() < 80, "no beam with the screen out: max {}", f.max())
    pkunit.pkeq(0, len(asked))
    m.set({"AWA:DO1:Ch00": 1.0})
    pkunit.pkeq(True, m.capture())
    # awa_tools' img[x, y], (n_col, n_row), as the run files store it: the beam's x along its first axis, y its
    # second (AWA's frame)
    f = m.get(["AWANIFG:ImgData"])["AWANIFG:ImgData"].reshape(48, 64).T
    # the beam at x 1 mm, y 0.5 mm: 10 px along the first axis from the center's 32, 5 px along the second from 24
    r, c = numpy.unravel_index(numpy.argmax(scipy_smooth(f)), f.shape)
    pkunit.pkok(abs(r - 42) <= 1 and abs(c - 29) <= 1, "beam at {} {}", r, c)
    # the display's frame is AWA's view, img.T with its last row at the top: 64 wide
    pkunit.pkeq(
        f.T[::-1].tolist(),
        m.get([ioc.DISPLAY_IMAGE_PV])[ioc.DISPLAY_IMAGE_PV].reshape(48, 64).tolist(),
    )
    pkunit.pkok(f.max() <= 1023, "clipped to 10 bits")
    d = m.get(list(ioc.DIAGNOSTIC_PVS.values()))
    pkunit.pkeq(2.0, d["TWIN:FRAMES"])
    pkunit.pkeq(1.0, d["TWIN:BEAM:CURRENT"])
    pkunit.pkok(
        abs(d["TWIN:BEAM:X_MM"] - 1.0) < 0.02,
        "the beam's true x: {}",
        d["TWIN:BEAM:X_MM"],
    )
    # without `smooth` a histogram in the twin viewer's bins (`ioc._bin_px()`); with it, smoothed, wider
    # (`ioc._smoothing_px()`)
    w = _frame_rms(f - 50.0)
    m._smooth = True
    pkunit.pkeq(True, m.capture())
    s = m.get(["AWANIFG:ImgData"])["AWANIFG:ImgData"].reshape(48, 64).T
    pkunit.pkok(
        _frame_rms(s - 50.0) > 1.01 * w,
        "smoothed {} not wider than {}",
        _frame_rms(s - 50.0),
        w,
    )
    m._smooth = False
    # a new setpoint: the readback, kick and READY follow only after their settle_s
    m.set({"AWA:Drive:XCZ1001:Ctrl": 2.0})
    pkunit.pkeq(2.0, m.get(["AWA:Drive:XCZ1001:Ctrl"])["AWA:Drive:XCZ1001:Ctrl"])
    pkunit.pkeq(
        "Not Ready", m.get(["AWA:Drive:XCZ1001:READY"])["AWA:Drive:XCZ1001:READY"]
    )
    pkunit.pkeq(0.15, round(m.knobs()["DT1_strength_y"], 9))
    time.sleep(0.3)
    pkunit.pkeq("Ready", m.get(["AWA:Drive:XCZ1001:READY"])["AWA:Drive:XCZ1001:READY"])
    pkunit.pkok(
        abs(m.get(["AWA:Drive:XCZ1001:RB"])["AWA:Drive:XCZ1001:RB"] - 2.0) < 0.01,
        "the readback settled",
    )
    # the twin has not run the new setting: a frame of its latest beam, not current
    n = m.frames
    pkunit.pkeq(True, m.capture())
    pkunit.pkeq(n + 1, m.frames)
    pkunit.pkeq(0.0, m.get(["TWIN:BEAM:CURRENT"])["TWIN:BEAM:CURRENT"])
    # the shutter closed: a frame without the beam, and no charge
    m.set({"Laser:Shutter:Ctrl": 0.0})
    pkunit.pkeq(True, m.capture())
    pkunit.pkok(
        m.get(["AWANIFG:ImgData"])["AWANIFG:ImgData"].max() < 80,
        "no beam with the shutter closed",
    )
    pkunit.pkeq(0.0, m.get(["AWAVXI11ICT:Ch1"])["AWAVXI11ICT:Ch1"])
    m.set({"Laser:Shutter:Ctrl": 1.0})
    q = m.get(["AWAVXI11ICT:Ch1"])["AWAVXI11ICT:Ch1"]
    pkunit.pkok(0.8e-9 < q < 1.2e-9, "the ICT reads the charge in C: {}", q)
    # reset: back to the starting step's
    m.reset()
    pkunit.pkeq(0.5, m.get(["AWA:Drive:XCZ1001:Ctrl"])["AWA:Drive:XCZ1001:Ctrl"])


def test_binned():
    from awa_twin_apps.va import ioc
    from pykern import pkunit
    import numpy

    h = numpy.zeros((7, 5))
    h[0, 0], h[3, 4], h[6, 4] = 4.0, 8.0, 2.0
    b = ioc._binned(h, 2)
    pkunit.pkeq(h.shape, b.shape)
    # each 2x2 bin's counts spread evenly over its pixels in the frame (5 columns, 7 rows): (3, 4)'s over 2, (6, 4)'s
    # over 1
    pkunit.pkeq([1.0, 1.0], list(b[0:2, 0]))
    pkunit.pkeq([4.0, 4.0], list(b[2:4, 4]))
    pkunit.pkeq(2.0, b[6, 4])
    pkunit.pkeq(14.0, float(b.sum()))


def test_state():
    from awa_twin_apps import pv_map
    from awa_twin_apps.va import ioc
    from pykern import pkunit

    d = pkunit.empty_work_dir()
    c = ioc.load_config()
    # settled at once, to compare the machine written with the one read (which starts settled)
    c["settle_s"] = {k: 0.0 for k in c["settle_s"]}
    m = ioc.Machine(
        pkunit.data_dir(),
        None,
        {
            "magnets": {"XCZ1001": 0.5},
            "cavities": {"K4": {"amplitude": 14.0, "phase": 10.0}},
            "charge_pc": 1800.0,
            "exposure": {"level": 50.0, "noise": 2.0, "counts": 20000.0},
            "launch": "dec3",
        },
        config=c,
    )
    # a client's changes: the trim, the YAG put in, the shutter closed
    m.set(
        {"AWA:Drive:XCZ1001:Ctrl": 1.25, "AWA:DO1:Ch00": 1.0, "Laser:Shutter:Ctrl": 0.0}
    )
    ioc.write_state(d.join("s.yaml"), m)
    s = ioc.read_state(d.join("s.yaml"), c)
    pkunit.pkeq(
        ("dec3", None, 1800.0), (s["launch"], s["fit"], round(s["charge_pc"], 6))
    )
    pkunit.pkeq(14.0, s["pvs"]["LLRF:K4:AmpRBV"])
    pkunit.pkok(
        not any(p in s["pvs"] for p in ioc.FRAME_GRABBER_PVS.values()),
        "no frame grabber PVs",
    )
    pkunit.pkok("AWA:Drive:XCZ1001:RB" not in s["pvs"], "no readbacks")
    # the machine from the file is the machine written, settled, the YAG in at once
    n = ioc.Machine(pkunit.data_dir(), None, s, config=c)
    pkunit.pkeq(m.state(), n.state())
    pkunit.pkeq(m.knobs(), n.knobs())
    pkunit.pkok(
        abs(n.get(["AWA:Drive:XCZ1001:RB"])["AWA:Drive:XCZ1001:RB"] - 1.25) < 0.2,
        "settled",
    )
    pkunit.pkok(n._actuators["AWA:DO1:Ch00"].inserted(), "the YAG in")
    # a starting override (the configuration's, --set) is over the file's
    s["magnets"]["XCZ1001"] = -0.5
    pkunit.pkeq(
        -0.5,
        ioc.Machine(pkunit.data_dir(), None, s, config=c).get(
            ["AWA:Drive:XCZ1001:Ctrl"]
        )["AWA:Drive:XCZ1001:Ctrl"],
    )
    # a PV the machine does not serve, or a client cannot set, and a file without a charge or with another key
    for p in ("NOT:A:PV", "AWA:Drive:XCZ1001:RB"):
        with pkunit.pkexcept(ValueError):
            ioc.Machine(
                pkunit.data_dir(), None, {**s, "pvs": {**s["pvs"], p: 1.0}}, config=c
            )
    d.join("t.yaml").write("pvs: {AWA:Drive:XCZ1001:Ctrl: 1.0}\n")
    with pkunit.pkexcept(ValueError):
        ioc.read_state(d.join("t.yaml"))
    d.join("t.yaml").write(f"pvs: {{{pv_map.CHARGE_PV}: 1.0e-9}}\nrun: x\n")
    with pkunit.pkexcept(KeyError):
        ioc.read_state(d.join("t.yaml"))


def scipy_smooth(f):
    import scipy.ndimage

    return scipy.ndimage.uniform_filter(f.astype(float), 5)


def test_devices():
    import time

    import numpy

    from awa_twin_apps.va import ioc
    from pykern import pkunit

    g = numpy.random.default_rng(0)
    # a trim's readback sits its offset above its output, and it is still ready (within its tolerance)
    t = ioc._Supply(1.0, 0.3, g, settle_s=0.0, offset=0.08)
    r = numpy.mean([t.readback() for _ in range(200)])
    pkunit.pkok(abs(r - 1.08) < 0.01, f"readback {r}")
    pkunit.pkok(t.ready(), "ready")
    # a magnet's output and readback ramp to the new setpoint over its settle time; the beam's takes it once settled
    s = ioc._Supply(0.0, 0.001, g, settle_s=0.4)
    s.set(1.0)
    time.sleep(0.2)
    pkunit.pkok(0.3 < s.output() < 0.7, "ramping: {}", s.output())
    pkunit.pkok(0.3 < s.readback() < 0.7, "the readback ramps: {}", s.readback())
    pkunit.pkok(not s.ready(), "not ready while ramping")
    pkunit.pkeq(0.0, s.settled_output())
    time.sleep(0.25)
    pkunit.pkeq((1.0, 1.0), (s.output(), s.settled_output()))
    pkunit.pkok(s.ready(), "ready once settled")
    # a mirror turning back takes its backlash longer
    m = ioc._Supply(0.0, 0.001, g, speed=10.0, backlash_s=0.3)
    m.set(1.0)
    pkunit.pkeq(0.1, round(m.settle, 9))
    time.sleep(0.15)
    m.set(1.5)
    pkunit.pkeq(0.05, round(m.settle, 9))
    time.sleep(0.1)
    m.set(1.0)
    pkunit.pkeq(0.35, round(m.settle, 9))
    # a screen's actuator: in its in time after it is pushed in, out its out time after it is pulled
    a = ioc._Actuator(0.2, 0.1)
    pkunit.pkok(not a.inserted(), "starts out")
    a.set(1)
    pkunit.pkok(not a.inserted(), "not in at once")
    time.sleep(0.25)
    pkunit.pkok(a.inserted(), "in")
    a.set(0)
    pkunit.pkok(a.inserted(), "still in while it is pulled")
    time.sleep(0.15)
    pkunit.pkok(not a.inserted(), "out")
    pkunit.pkeq(
        ("solenoid", "quad", "dipole", "trim"),
        tuple(ioc._magnet_kind(n) for n in ("MSol", "QDZ2001", "DPZ2001", "XCZ1001")),
    )


def test_units():
    from awa_twin_apps import pv_map, twin
    from awa_twin_apps.va import ioc
    from pykern import pkunit

    def _beam(knobs, screen):
        return None, True

    v = ioc.Machine(
        ioc.YAML_DIR,
        _beam,
        ioc.design({k: 0.0 for k in twin.KNOBS} | {twin.CHARGE_KNOB: 1000.0}),
    ).supported_variables
    # the EGU served where AWA's units are known, none where not (the LLRF's amplitude, a mirror's position)
    for p, u in (
        ("SOLN:ZONE1:090:BCTRL", "A"),
        ("SOLN:ZONE1:090:BACT", "A"),
        (pv_map.CHARGE_PV, "C"),
        ("LLRF:K1:PhSet", "deg"),
        (ioc.DIAGNOSTIC_PVS["x_mm"], "mm"),
        (ioc.DIAGNOSTIC_PVS["frames"], None),
        ("LLRF:K1:AmpRBV", None),
        ("L:LR:m1.VAL", None),
    ):
        pkunit.pkeq(u, v[p].unit, "{}", p)
    # the ICT in nC, when the configuration asks
    c = ioc.load_config()
    c["ict_unit"] = "nC"
    m = ioc.Machine(
        ioc.YAML_DIR,
        _beam,
        ioc.design({k: 0.0 for k in twin.KNOBS} | {twin.CHARGE_KNOB: 1000.0}),
        config=c,
    )
    pkunit.pkeq("nC", m.supported_variables[pv_map.CHARGE_PV].unit)
    q = m.get([pv_map.CHARGE_PV])[pv_map.CHARGE_PV]
    pkunit.pkok(0.8 < q < 1.2, "the ICT reads the charge in nC: {}", q)


def test_upstream_screens():
    import numpy

    from awa_twin_apps import twin
    from awa_twin_apps.va import ioc
    from pykern import pkunit

    c = ioc.load_config()
    c["screen_in_s"] = c["screen_out_s"] = 0.0
    c["jitter_mm"] = {}

    def _beam(knobs, screen):
        g = numpy.random.default_rng(1)
        return twin.Beam(g.normal(0, 1, 2000), g.normal(0, 1, 2000), 1000.0), True

    m = ioc.Machine(
        ioc.YAML_DIR,
        _beam,
        ioc.design({k: 0.0 for k in twin.KNOBS} | {twin.CHARGE_KNOB: 1000.0}),
        config=c,
    )

    def _peak(screen, yags):
        m.set(
            {
                "AWACamSw:NIFG:Source": float(screen),
                **{f"AWA:DO1:Ch0{i}": float(i in yags) for i in range(3)},
            }
        )
        m.capture()
        return float(m.get(["AWANIFG:ImgData"])["AWANIFG:ImgData"].max())

    # DYG2 (video 1) in alone shows the beam; with DYG1 in before it, none (the frame's level and noise only)
    b = _peak(1, (1,))
    pkunit.pkok(b > 200, "DYG2's beam: {}", b)
    pkunit.pkeq(
        -1.0, m.get([ioc.DIAGNOSTIC_PVS["blocked"]])[ioc.DIAGNOSTIC_PVS["blocked"]]
    )
    pkunit.pkok(_peak(1, (0, 1)) < 0.5 * b, "DYG1 in blocks DYG2")
    # which screen blocks it: DYG1's video number
    pkunit.pkeq(
        0.0, m.get([ioc.DIAGNOSTIC_PVS["blocked"]])[ioc.DIAGNOSTIC_PVS["blocked"]]
    )
    # a screen after it does not: DYG1 shows the beam with DYG2 in too
    pkunit.pkok(_peak(0, (0, 1)) > 200, "DYG2 in does not block DYG1")
    pkunit.pkeq(
        -1.0, m.get([ioc.DIAGNOSTIC_PVS["blocked"]])[ioc.DIAGNOSTIC_PVS["blocked"]]
    )


def _frame_rms(f):
    """A frame's beam's rms along its second axis [px], the background taken off (counts above noise only)."""
    import numpy

    w = numpy.where(f > 10.0, f, 0.0).sum(axis=0)
    c = numpy.arange(len(w))
    m = (w * c).sum() / w.sum()
    return float(numpy.sqrt((w * (c - m) ** 2).sum() / w.sum()))
