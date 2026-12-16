"""titles: the element a run file's dataset varies

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_run_scanned():
    import types
    from pykern import pkunit
    from awa_twin_apps import titles

    def s(setting):
        return types.SimpleNamespace(setting=setting)

    pkunit.pkeq("DQ5", titles._run_scanned(s("magnets/QDZ2005/bctrl")))
    pkunit.pkeq("DT6", titles._run_scanned(s("magnets/YCZ1006/bctrl")))
    pkunit.pkeq(None, titles._run_scanned(s("magnets/DPZ2001/bctrl")))
    pkunit.pkeq(None, titles._run_scanned(s(None)))
