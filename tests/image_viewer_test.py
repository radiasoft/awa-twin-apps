"""test the image viewer's reload of the data viewer's analysis

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


def test_reload():
    import os

    from pykern import pkunit

    from awa_twin_apps.image_viewer import server
    from server_test import _write_run

    r = server.Reloader(_write_run(pkunit.empty_work_dir()))
    m, v = r.current()
    pkunit.pkeq(None, r.version()["error"])
    # a newer file is loaded again, with a new viewer: newer than every file watched (the version is the newest's)
    f = m.__file__
    t = os.stat(f).st_mtime
    n = r.version()["version"] + 1
    try:
        os.utime(f, (t, n))
        m2, v2 = r.current()
        pkunit.pkok(v2 is not v, "not reloaded")
        pkunit.pkeq(n, r.version()["version"])
    finally:
        os.utime(f, (t, t))
