"""Test awa_twin_apps.va.phoebus: the displays in phoebus/ are the generator's, well formed, and of served PVs

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_displays():
    from awa_twin_apps.va import ioc, phoebus
    from pykern import pkunit
    import re
    import xml.dom.minidom

    s = (
        set(ioc.DIAGNOSTIC_PVS.values())
        | set(ioc.FRAME_GRABBER_PVS.values())
        | {ioc.DISPLAY_IMAGE_PV}
    )
    for v in phoebus.devices().values():
        for d in v.values():
            s |= set(
                (
                    ((d or {}).get("controls_information") or {}).get("PVs") or {}
                ).values()
            )
    s.discard(ioc.PLACEHOLDER_PV)
    for n, t in phoebus.displays().items():
        pkunit.pkeq(
            t,
            (phoebus.DIR / n).read_text(),
            "phoebus/{} is not the generator's: python -m awa_twin_apps.va.phoebus",
            n,
        )
        if not n.endswith(".bob"):
            continue
        xml.dom.minidom.parseString(t)
        # the editors' PVs are their macros', in the main display
        u = phoebus.pvs(t) | set(
            re.findall(
                r"<(?:[XY]_)?(?:BCTRL|BACT|READY|YAG|AMPLITUDE|PHASE|SOURCE_PV)>([^<]+)<",
                t,
            )
        )
        pkunit.pkeq(set(), u - s, "{}: PVs the virtual accelerator does not serve", n)
    t = phoebus.displays()["virtual_accelerator.bob"]
    for b in ("L4", "MSol", "DT1", "DYG1", "QDZ2004", "DYG5"):
        pkunit.pkok(f"<name>btn_{b}</name>" in t, "no button for {}", b)
