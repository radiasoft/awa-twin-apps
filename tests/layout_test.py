"""awa_twin_apps.layout: the elements of the zone source files"""


def test_elements():
    from pykern import pkunit

    from awa_twin_apps import layout

    d = pkunit.empty_work_dir().join("twin")
    s = d.join("sources")
    s.ensure(dir=True)
    # a field map whose field is over 5% of its peak from 0.3 to 0.5 m of its 1 m
    s.join("zone1_lib").ensure(dir=True).join("x.dat").write(
        "".join(f"{z / 10 - 0.5} {1.0 if 3 <= z <= 5 else 0.01}\n" for z in range(11))
    )
    s.join("zone1_source.py").write(
        "ELEMENTS = [\n"
        "    PKDict(name='Gun', elemedge=-0.4, kind='cavity_fieldmap', file='x.dat'),\n"
        "    PKDict(name='DT1', elemedge=0.7, kind='corrector', l=0.04),\n"
        "    PKDict(name='YAG4', elemedge=11.4, kind='screen'),\n"
        "]\n"
    )
    s.join("zone2_source.py").write(
        "ELEMENTS = [\n"
        "    PKDict(name='D_YAG4_DT8', elemedge=0.0, kind='drift', l=0.5),\n"
        "    PKDict(name='DQ1', elemedge=0.8, kind='quadrupole_k1', l=0.1, bad=foo()),\n"
        "]\n"
    )
    e = layout.elements(d)
    # drifts are left out, zone 2 starts at zone 1's YAG4, a non-literal argument is ignored, a field map is where its
    # field is (its file's start, -0.4, plus 0.4) and as wide
    pkunit.pkeq(
        [("Gun", 1, 0.0), ("DT1", 1, 0.7), ("YAG4", 1, 11.4), ("DQ1", 2, 12.2)],
        [(x["name"], x["zone"], round(x["z_m"], 6)) for x in e],
    )
    pkunit.pkeq([0.2, 0.04, 0.05, 0.1], [round(x["width_m"], 6) for x in e])
    s.join("zone1_source.py").write(
        "ELEMENTS = [\n    PKDict(name='Gun', elemedge=0, kind='screen'),\n]\n"
    )
    with pkunit.pkexcept("no YAG4"):
        layout.elements(d)
    s.join("zone1_source.py").write("X = 1\n")
    with pkunit.pkexcept("no ELEMENTS"):
        layout.elements(d)
