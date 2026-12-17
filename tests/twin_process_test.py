"""twin_process: the twin in worker processes, a run stopped and the spare taking over

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""


class SlowTwin:
    """A stand-in twin: a run takes `sleep` seconds and its beam is at x = `a`; it says which process ran it, and
    prints RF-Track's progress halfway through zone 1 (`track_plan()`: 1 m, no zone 2).
    """

    def __init__(self, n_particles=5):
        self.n_particles = n_particles

    def defaults(self):
        return {"a": 0.0}

    def elements(self):
        return []

    def run(self, values, screen):
        import os
        import time

        import numpy

        from awa_twin_apps import twin

        if set(values) - {"a", "sleep"}:
            raise KeyError(f"not a knob: {sorted(values)}")
        if getattr(self, "on_track", None):
            self.on_track()
        os.write(1, b"info: tracking in progress, t = 500.0 mm/c\n")
        time.sleep(values.get("sleep", 0.0))
        return twin.Beam(
            numpy.array([values.get("a", 0.0)]), numpy.array([float(os.getpid())]), 1.0
        )

    def screens(self):
        return ["YAG1", "YAG2"]

    def track_plan(self, screen):
        return {"zone1_end_m": 1.0, "zone2": False}


def test_pool():
    import threading
    import time

    from pykern import pkunit

    from awa_twin_apps import twin_process

    p = twin_process.Pool({"n_particles": 7}, factory=SlowTwin)
    try:
        pkunit.pkeq(
            (7, ["YAG1", "YAG2"], {"a": 0.0}),
            (p.n_particles, p.screens(), p.defaults()),
        )
        b = p.run({"a": 1.0})
        pkunit.pkeq(1.0, b.x_mm[0])
        # cached: the same beam, not run again
        pkunit.pkeq(True, p.run({"a": 1.0}) is b)
        with pkunit.pkexcept(KeyError):
            p.run({"a": 1.0}, "YAG9")
        with pkunit.pkexcept(KeyError):
            p.run({"b": 1.0})
        # a long run stopped: it raises `Cancelled` at once, and the spare, already built, runs the next
        out = {}

        def _long():
            try:
                p.run({"a": 2.0, "sleep": 60.0})
            except twin_process.Cancelled as e:
                out["cancelled"] = e

        t = threading.Thread(target=_long)
        pkunit.pkeq(None, p.progress())
        t.start()
        time.sleep(1.0)
        # under way: half of zone 1, by its log
        pkunit.pkeq(50.0, p.progress())
        s = time.time()
        p.cancel()
        t.join(10)
        pkunit.pkok("cancelled" in out, "not cancelled: {}", out)
        c = p.run({"a": 3.0})
        pkunit.pkok(
            time.time() - s < 10, "the spare was not ready: {} s", time.time() - s
        )
        pkunit.pkeq(3.0, c.x_mm[0])
        # another process than the first run's
        pkunit.pkok(c.y_mm[0] != b.y_mm[0], "the same process ran it: {}", c.y_mm[0])
        # nothing under way: cancel stops nothing, the worker stays
        p.cancel()
        pkunit.pkeq(c.y_mm[0], p.run({"a": 4.0}).y_mm[0])
    finally:
        p.close()


def test_percent():
    from pykern import pkunit

    from awa_twin_apps import twin_process

    one = {"zone1_end_m": 2.0, "zone2": False}
    two = {"zone1_end_m": 2.0, "zone2": True}
    pkunit.pkeq(0.0, twin_process._percent(one, "nothing yet"))
    pkunit.pkeq(25.0, twin_process._percent(one, "t = 100.0 mm/c ... t = 500.0 mm/c"))
    pkunit.pkeq(99.0, twin_process._percent(one, "t = 2050.0 mm/c"))
    # zone 2: zone 1's share done once its bar shows, then the bar's
    pkunit.pkeq(95.0 * 0.5, twin_process._percent(two, "t = 1000.0 mm/c"))
    pkunit.pkeq(
        95.0 + 5.0 * 0.4,
        twin_process._percent(two, "t = 1990.0 mm/c [####......]  40.0%"),
    )
    # zone 1 not tracked again (only the bar): done
    pkunit.pkeq(95.0, twin_process._percent(two, "[..........]  -0.0%"))
    # a bar before zone 1's times is not zone 2's
    pkunit.pkeq(95.0 * 0.25, twin_process._percent(two, "[####] 100.0% t = 500.0 mm/c"))
