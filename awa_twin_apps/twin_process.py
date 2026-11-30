"""The AWA twin in processes of its own, so a server stays responsive while it tracks and a track can be stopped.

RF-Track holds Python's lock while it tracks (a server in the same process answers nothing for the minutes a track
takes), and its threads do not survive a fork (a forked child of a built twin hangs). So a `Pool` keeps the twin built
in a worker process (`_serve()`, an `awa_twin.Twin`), and a spare built beside it: `cancel()` kills the worker if it
is tracking, the spare takes its place, and another spare is built (a build is a minute or more). `Pool` answers as
`awa_twin.Twin` does (`run()`, `defaults()`, `elements()`, `positions()`, `screens()`), its beams cached by values and
screen (the worker's twin tracks as far as the screen asked for, and keeps what it tracked).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import collections
import multiprocessing
import threading

from awa_twin_apps import twin as awa_twin

# the runs a `Pool` keeps, by values
MAX_CACHE = 500
# how often a waiting `run()` looks for its answer, or for having been cancelled [s]
POLL_S = 0.2


class Cancelled(Exception):
    """A run stopped by `Pool.cancel()`: a newer request wanted the twin."""


class Pool:
    """An `awa_twin.Twin` in a worker process, with a spare built beside it.

    Args:
        twin_kwargs (dict): `awa_twin.Twin`'s arguments (`path`, `n_particles`, `threads`, `aperture_mm`,
            `space_charge`)
        factory (callable): what builds the twin in the worker, from `twin_kwargs` (default `awa_twin.Twin`; it must
            be importable by the worker)
        spare (bool): keep a spare built (a cancelled run is then followed at once, not after a build)
    """

    def __init__(self, twin_kwargs: dict, factory=None, spare: bool = True):
        self._kwargs = dict(twin_kwargs)
        self._factory = factory or awa_twin.Twin
        self._spare_on = spare
        self._lock = threading.Lock()
        self._cache = collections.OrderedDict()
        self._active = self._start()
        self._spare = self._start() if spare else None
        self._busy = False
        self._generation = 0
        i = self._active.ready()
        self.n_particles = i["n_particles"]
        self.space_charge = i["space_charge"]
        self.threads = i["threads"]
        self._info = i

    def cancel(self) -> None:
        """Stops the run under way, if any: its `run()` raises `Cancelled`, and the next run is the spare's."""
        with self._lock:
            self._generation += 1
            if not self._busy:
                return
            self._active.kill()
            self._active = self._spare or self._start()
            self._spare = self._start() if self._spare_on else None
            self._busy = False

    def close(self) -> None:
        """Stops the workers."""
        with self._lock:
            for w in (self._active, self._spare):
                if w is not None:
                    w.kill()

    def defaults(self) -> dict:
        return dict(self._info["defaults"])

    def elements(self) -> list:
        return list(self._info["elements"])

    def positions(self) -> dict:
        return dict(self._info["positions"])

    def run(self, values: dict, screen: str = awa_twin.SCREEN) -> awa_twin.Beam:
        """The beam at `screen` with the twin's knobs at `values`, as `awa_twin.Twin.run()`, tracked by the worker
        (one run at a time: the caller keeps it so).

        Raises:
            Cancelled: `cancel()` stopped it
            KeyError: a knob or screen the twin does not have (from the worker)
            ValueError: the worker's
        """
        s = self._info["screens"]
        if screen not in s:
            raise KeyError(f"not a screen of the twin: {screen}")
        k = (tuple(sorted((n, round(float(v), 6)) for n, v in values.items())), screen)
        with self._lock:
            if k in self._cache:
                self._cache.move_to_end(k)
                return self._cache[k]
            g = self._generation
            w = self._active
            self._busy = True
        try:
            r = w.run(values, screen, lambda: self._generation != g)
        finally:
            with self._lock:
                if self._active is w:
                    self._busy = False
        if r is None:
            raise Cancelled("a newer request wanted the twin")
        with self._lock:
            self._cache[k] = r
            while len(self._cache) > MAX_CACHE:
                self._cache.popitem(last=False)
        return r

    def screens(self) -> list:
        return list(self._info["screens"])

    def _start(self):
        return _Worker(self._factory, self._kwargs)


class _Worker:
    """One worker process (`_serve()`), started at once; `ready()` waits for its twin to be built."""

    def __init__(self, factory, kwargs: dict):
        c = multiprocessing.get_context("spawn")
        self._conn, child = c.Pipe()
        self._proc = c.Process(target=_serve, args=(child, factory, kwargs), daemon=True)
        self._proc.start()
        child.close()
        self._info = None
        self._lock = threading.Lock()

    def kill(self) -> None:
        if self._proc.is_alive():
            self._proc.kill()
        self._proc.join(5)
        self._conn.close()

    def ready(self) -> dict:
        """The twin's facts, once built: {defaults, elements, positions, screens, n_particles, space_charge, threads}.

        Raises:
            ValueError: the worker could not build it
        """
        with self._lock:
            if self._info is None:
                self._info = _answer(self._conn.recv())
            return self._info

    def run(self, values: dict, screen: str, cancelled) -> awa_twin.Beam | None:
        """The beam at `screen` with `values`, or None if `cancelled()` turned true (or the worker died) meanwhile."""
        try:
            self.ready()
            self._conn.send(("run", values, screen))
            while not self._conn.poll(POLL_S):
                if cancelled() or not self._proc.is_alive():
                    return None
            return _answer(self._conn.recv())
        except (EOFError, OSError, BrokenPipeError):
            return None


def _answer(message):
    """The worker's answer, or its error raised again here."""
    kind, value = message
    if kind == "error":
        raise value[0](value[1])
    return value


def _serve(conn, factory, kwargs: dict) -> None:
    """The worker: builds the twin, says it is ready with its facts, then tracks each run it is sent as far as its
    screen and sends back the beam there."""
    try:
        t = factory(**kwargs)
        s = t.screens()
        conn.send(
            (
                "ok",
                {
                    "defaults": t.defaults(),
                    "elements": t.elements(),
                    "positions": t.positions() if hasattr(t, "positions") else {},
                    "screens": s,
                    "n_particles": getattr(t, "n_particles", None),
                    "space_charge": getattr(t, "space_charge", None),
                    "threads": getattr(t, "threads", None),
                },
            )
        )
    except Exception as e:
        conn.send(("error", (ValueError, f"building the twin: {e}")))
        return
    while True:
        try:
            _, values, screen = conn.recv()
        except EOFError:
            return
        try:
            conn.send(("ok", t.run(values, screen)))
        except (KeyError, ValueError) as e:
            conn.send(("error", (type(e), str(e))))
