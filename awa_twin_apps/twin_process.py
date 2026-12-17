"""The AWA twin in processes of its own, so a server stays responsive while it tracks and a track can be stopped.

RF-Track holds Python's lock while it tracks (a server in the same process answers nothing for the minutes a track
takes), and its threads do not survive a fork (a forked child of a built twin hangs). So a `Pool` keeps the twin built
in a worker process (`_serve()`, an `awa_twin.Twin`), and a spare built beside it: `cancel()` kills the worker if it
is tracking, the spare takes its place, and another spare is built (a build is a minute or more). `Pool` answers as
`awa_twin.Twin` does (`run()`, `defaults()`, `elements()`, `positions()`, `screens()`), its beams cached by values and
screen (the worker's twin tracks as far as the screen asked for, and keeps what it tracked).

A worker's output (RF-Track's progress: a Volume's `t = ... mm/c`, a Lattice's `[###...]  86.1%`) goes to a log file
of its own, emptied at each run and headed by the run's plan (`awa_twin.Twin.track_plan()`), marked where the run
starts tracking (`TRACK_TAG`, `awa_twin.Twin.on_track`: a rebuild of zone 1 before it prints Lattice bars of its own),
from which `progress()` reads how far the run under way has got (as sirepo's
`template.rftrack.background_percent_complete()` does).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import collections
import ctypes
import json
import multiprocessing
import os
import re
import tempfile
import threading

from awa_twin_apps import twin as awa_twin

# the runs a `Pool` keeps, by values
MAX_CACHE = 500
# what heads a worker's log for the run under way, before its plan (JSON, `awa_twin.Twin.track_plan()`)
PLAN_TAG = "awa-twin-plan "
# how often a waiting `run()` looks for its answer, or for having been cancelled [s]
POLL_S = 0.2
# a Lattice's progress bar's percent, and a Volume's time [mm/c] (c t: the distance from the cathode, nearly, of a
# beam near c), in RF-Track's output
PROGRESS_PERCENT_RE = re.compile(r"\]\s+(-?[0-9.]+)%")
PROGRESS_T_RE = re.compile(r"t = (-?[0-9.eE+]+) mm/c")
# what marks a worker's log where the run starts tracking (`awa_twin.Twin.on_track`)
TRACK_TAG = "awa-twin-tracking\n"
# the share of a run to a zone 2 screen that is zone 2 (a Lattice): the rest is zone 1 (a Volume, its space charge at
# low energy). YAG5 at 2000 macroparticles: 77 s, zone 2 a few of them, zone 1 to YAG3 69 s, to YAG1 21 s
ZONE2_SHARE = 0.05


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

    def progress(self) -> float | None:
        """How far the run under way has got [%, under 100], from its worker's log; None with no run under way."""
        with self._lock:
            if not self._busy:
                return None
            w = self._active
        return w.progress()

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
        f, self._log = tempfile.mkstemp(prefix="awa-twin-", suffix=".log")
        os.close(f)
        self._proc = c.Process(
            target=_serve, args=(child, factory, kwargs, self._log), daemon=True
        )
        self._proc.start()
        child.close()
        self._info = None
        self._lock = threading.Lock()

    def kill(self) -> None:
        if self._proc.is_alive():
            self._proc.kill()
        self._proc.join(5)
        self._conn.close()
        try:
            os.remove(self._log)
        except FileNotFoundError:
            pass

    def progress(self) -> float | None:
        """`_percent()` of the run under way, from the log after its last `TRACK_TAG` (0 before it): None if it has no
        plan yet."""
        try:
            with open(self._log, "rb") as f:
                t = f.read().decode(errors="replace")
        except FileNotFoundError:
            return None
        if not t.startswith(PLAN_TAG):
            return None
        i = t.rfind(TRACK_TAG)
        if i < 0:
            return 0.0
        return _percent(
            json.loads(t[len(PLAN_TAG) : t.index("\n")]), t[i + len(TRACK_TAG) :]
        )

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


def _percent(plan: dict, text: str) -> float:
    """How far a run of `plan` (`awa_twin.Twin.track_plan()`) has got [%, 0 to 99] by RF-Track's progress in `text`
    (its log since it started tracking): zone 1, its last time over its end (`PROGRESS_T_RE`; 0 before it prints one),
    then, once a bar follows the last time (or shows with none: zone 1 is not tracked again if its knobs did not change),
    zone 2, its bar's last percent (`PROGRESS_PERCENT_RE`), `ZONE2_SHARE` of the whole if the plan tracks it. Not 100:
    that is when the beam comes back."""
    t = list(PROGRESS_T_RE.finditer(text))
    b = list(PROGRESS_PERCENT_RE.finditer(text))
    if b and (not t or b[-1].start() > t[-1].start()):
        z, w = 1.0, min(1.0, max(0.0, float(b[-1].group(1)) / 100.0))
    else:
        z, w = (
            min(1.0, max(0.0, float(t[-1].group(1)) / (plan["zone1_end_m"] * 1e3)))
            if t
            else 0.0
        ), 0.0
    if not plan["zone2"]:
        return min(99.0, 100.0 * z)
    return min(99.0, 100.0 * ((1 - ZONE2_SHARE) * z + ZONE2_SHARE * w))


def _serve(conn, factory, kwargs: dict, log: str) -> None:
    """The worker: its output to `log` (the C library's too: RF-Track's progress), builds the twin, says it is ready
    with its facts, then tracks each run it is sent as far as its screen and sends back the beam there, `log` emptied
    first and headed by the run's plan (`PLAN_TAG`, `awa_twin.Twin.track_plan()`, if the twin has it).
    """
    os.dup2(os.open(log, os.O_WRONLY | os.O_APPEND), 1)

    def _tracking():
        ctypes.CDLL(None).fflush(None)
        os.write(1, TRACK_TAG.encode())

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
            # what the C library still holds of the build or the last run (RF-Track's last progress) goes out before
            # the log is emptied, not after it into this run's
            ctypes.CDLL(None).fflush(None)
            os.ftruncate(1, 0)
            if hasattr(t, "track_plan"):
                os.write(
                    1, (PLAN_TAG + json.dumps(t.track_plan(screen)) + "\n").encode()
                )
                t.on_track = _tracking
            conn.send(("ok", t.run(values, screen)))
        except (KeyError, ValueError) as e:
            conn.send(("error", (type(e), str(e))))
