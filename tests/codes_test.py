"""codes: the state, the results' files, each code's settings from the state, the hybrid's lattice

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_beam_save_load():
    import numpy

    from awa_twin_apps.codes import beam
    from pykern import pkunit

    r = numpy.random.default_rng(0)
    p = beam.Particles(
        *(r.normal(0, 1e-3, 100) for _ in range(5)), t=r.normal(0, 1e-12, 100)
    )
    x = beam.Result(
        {"YAG1": p},
        {"z_m": numpy.arange(3.0), "rms_x_mm": numpy.ones(3)},
        1.5,
        "a note",
    )
    f = pkunit.work_dir().join("result")
    beam.save(x, f)
    y = beam.load(f)
    pkunit.pkeq(x.note, y.note)
    pkunit.pkok(numpy.array_equal(p.x, y.screens["YAG1"].x), "x read back")
    pkunit.pkeq(p.stats(), y.screens["YAG1"].stats())
    pkunit.pkeq(None, beam.load(pkunit.work_dir().join("none")))


def test_hybrid_elements():
    from awa_twin_apps.codes import hybrid, state
    from pykern import pkunit

    s = state.load()
    e = hybrid.elements(s, s["handover_m"]["after_solenoids"])
    pkunit.pkeq(
        ["L1", "L2", "L3", "L5"], [n for n in hybrid.LINACS if n not in s["linacs_off"]]
    )
    pkunit.pkeq(4, sum(1 for x in e if x[0] == "cavity"))
    pkunit.pkeq(
        ["YAG1", "YAG2", "YAG3", "YAG4", "YAG5"], [x[3] for x in e if x[0] == "screen"]
    )
    pkunit.pkok(all(a[1] <= b[1] for a, b in zip(e, e[1:])), "in order")
    # past L6's map (it ends at 10.87 m)
    late = hybrid.elements(s, 10.95)
    pkunit.pkeq(["YAG4", "YAG5"], [x[3] for x in late if x[0] == "screen"])
    pkunit.pkok(
        not [x for x in late if x[0] == "cavity"], "no linac after the last field map"
    )


def test_state_values():
    from awa_twin_apps.codes import opal, rftrack, state
    from pykern import pkunit

    s = state.load()
    v = rftrack.values(s)
    pkunit.pkeq(s["solenoids_a"]["SolM"], v["SolM_current"])
    pkunit.pkeq(0.0, v["L4_P_actual"])
    pkunit.pkeq(0.0, v["DQ3_K1"])
    # the gun at AWA's operating phase; the linacs on crest have no phase knob
    pkunit.pkeq(s["lags_deg"]["Gun"], v["Gun_phid"])
    pkunit.pkok("L1_phid" not in v, "no phase knob on crest")
    o = opal.values(s, "c.h5")
    pkunit.pkeq((0, 1, 0), (o["l4_on"], o["l5_on"], o["l6_on"]))
    pkunit.pkeq(s["grid"], [o["mx"], o["mt"]])
    with pkunit.pkexcept("unknown"):
        d = pkunit.work_dir().join("s.yaml")
        d.write(
            state.DEFAULT.read_text().replace("lags_deg:\n", "lags_deg:\n  K9: 0.0\n")
        )
        state.load(str(d))


def test_linac_gain():
    import numpy

    from awa_twin_apps.codes import beam, hybrid
    from pykern import pkunit

    # one particle on axis at 8.7 MeV through a linac's map at its crest gains its 8.98 MeV, and none off it by 90 deg
    g = (8.7 + beam.M_E_MEV) / beam.M_E_MEV
    pz = float(numpy.sqrt(g**2 - 1))
    phi = hybrid.linac_crest(pz)

    def _gain(a):
        return float((numpy.sqrt(1 + hybrid.linac_pz(pz, a) ** 2) - g) * beam.M_E_MEV)

    pkunit.pkok(8.9 < _gain(phi) < 9.0, f"on crest {_gain(phi)}")
    pkunit.pkok(
        abs(_gain(phi + numpy.pi / 2)) < 0.5, f"90 deg off {_gain(phi + numpy.pi / 2)}"
    )


def test_linac_gradient():
    import cheetah
    import torch

    from awa_twin_apps.codes import hybrid
    from pykern import pkunit

    # a beam through a linac: its rms size has a gradient with respect to the linac's lag
    b = cheetah.ParticleBeam.from_parameters(
        num_particles=200,
        sigma_x=torch.tensor(1e-3),
        sigma_y=torch.tensor(1e-3),
        sigma_tau=torch.tensor(1e-4),
        energy=torch.tensor(9.2e6),
        total_charge=torch.tensor(1e-15),
        dtype=torch.float64,
    )
    lag = torch.tensor(5.0, dtype=torch.float64, requires_grad=True)
    out = hybrid._linac(b, lag)
    out.sigma_x.backward()
    pkunit.pkok(
        lag.grad is not None and torch.isfinite(lag.grad) and lag.grad != 0,
        f"grad {lag.grad}",
    )


def test_sc_off_axis():
    import cheetah
    import torch

    from awa_twin_apps.codes import hybrid
    from pykern import pkunit

    # a beam 15 mm off axis, five sigmas past Cheetah's grid about 0, has the space charge it has centred
    b = cheetah.ParticleBeam.from_parameters(
        num_particles=2000,
        sigma_x=torch.tensor(2e-3),
        sigma_y=torch.tensor(2e-3),
        sigma_tau=torch.tensor(5e-4),
        energy=torch.tensor(9.2e6),
        total_charge=torch.tensor(2e-9),
        dtype=torch.float64,
    )
    p = b.particles.clone()
    p[:, 0] += 15e-3
    o = cheetah.ParticleBeam(
        particles=p,
        energy=b.energy,
        particle_charges=b.particle_charges,
        dtype=torch.float64,
    )
    c = hybrid._sc(b, 0.5).particles
    s = hybrid._sc(o, 0.5).particles
    pkunit.pkok(
        float((c[:, 1] - b.particles[:, 1]).abs().max()) > 1e-6,
        "no space charge on the centred beam",
    )
    pkunit.pkok(
        torch.allclose(s[:, 1], c[:, 1], atol=1e-12)
        and torch.allclose(s[:, 0] - 15e-3, c[:, 0], atol=1e-12),
        "off axis, the space charge differs",
    )
