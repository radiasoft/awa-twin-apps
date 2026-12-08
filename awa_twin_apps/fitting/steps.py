"""The steps of AWA run files a fit uses: each trusted step with a beam on a twin screen, its beam's position and the
machine's settings then.

A step is left out when the data viewers do not trust it (`preprocess.Store`'s trust), when `utils/fix_data.py` marked
it `untrusted` (a frame that may be stale), or when it has no beam. Its settings are what it logged, and what it did
not log as at the latest earlier step of any run file that did (the centering runs log only the trims they move),
as before a scan that puts its device back (`hints.restored_scan()`): the
trims, quads and solenoids (`CARRIED`; a linac's power, and the charge, are each step's own: where the LLRF readbacks
were not logged, the hints' state, `hints.llrf_not_logged()`); where the hints give what a span of steps did not log
(`hints.state_not_logged()`: the gun's solenoids and the charge), theirs; the trims in amperes, as their setpoints, so a
fit's calibration is per ampere.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import datetime
import pathlib

import h5py

from awa_twin_apps import hints, pv_map, preprocess, scans

# The knobs a step that did not log them takes from the latest earlier step that did, by their names' endings.
CARRIED = ("_current", "_K1")


def load(data: pathlib.Path, screens=None) -> list:
    """The fit's steps of the run files of `data` (on `screens`, the twin's names, if given), in time order: each
    {scan, run (its launch group, `hints.launch_group()`, else its scan), index, time, screen, position_mm (x, y),
    trims_a {knob: A}, knobs {other knob: value}, adjusted}."""
    d = {k: v for k, v in scans.datasets(data).items() if v and v[0].entry}
    store = preprocess.Store(data)
    rows = []
    for name, steps in d.items():
        x = store.dataset(name, steps)
        for i, m in enumerate(x["steps"]):
            rows.append((name, i, steps[i], m, x["trust"] and x["trust"][i]))
    rows.sort(key=lambda r: r[3]["time"])
    history, before, res = {}, None, []
    for name, i, step, m, trust in rows:
        if before is None or before[0] != name:
            _restore(history, before)
            before = (name, dict(history), set())
        for k, v in m["currents"].items():
            # the trims a scan file sets (its solenoids' readbacks move by noise): unknown before it, or changed
            if "_strength_" in k and history.get(k) != v:
                before[2].add(k)
            if "_strength_" in k or k.endswith(CARRIED):
                history[k] = v
        if not _usable(step, m, trust) or (screens and m["twin_screen"] not in screens):
            continue
        k = {**history, **_linacs(m), **hints.state_not_logged(datetime.datetime.fromtimestamp(m["time"]))}
        res.append(
            {
                "scan": name,
                "run": hints.launch_group(datetime.datetime.fromtimestamp(m["time"])) or name,
                "index": i,
                "time": m["time"],
                "screen": m["twin_screen"],
                "position_mm": (m["position_mm"]["x"], m["position_mm"]["y"]),
                "trims_a": {n: v / pv_map.TRIM_T_MM_PER_A for n, v in k.items() if "_strength_" in n},
                "knobs": {n: v for n, v in k.items() if "_strength_" not in n},
                "adjusted": _attr(step, "adjusted") is not None,
            }
        )
    return res


def _attr(step: scans.Step, name: str):
    """The attribute `name` of `step`'s entry in its file, or None."""
    with h5py.File(step.path, "r") as f:
        return f[step.entry].attrs.get(name)


def _linacs(m: dict) -> dict:
    """`m`'s knobs, its linacs' power from its LLRF readbacks, or the hints' state where they were not logged
    (`hints.llrf_not_logged()`)."""
    off = hints.llrf_not_logged(m["logged"].get("cavities/G4/amplitude", 0.0))
    if off is None:
        return m["currents"]
    k = {n: v for n, v in m["currents"].items() if not n.endswith("_P_actual")}
    return {**k, **{f"{n}_P_actual": 0.0 for n in off}}


def _restore(history: dict, before: tuple | None) -> None:
    """Puts back in `history` the devices the run file of `before` (its name, `history` before it, the trims it
    set) set, the trims, if it is a scan that restores them (`hints.restored_scan()`): as before it, or unknown."""
    if before is None or not hints.restored_scan(before[0]):
        return
    for k in before[2]:
        if k in before[1]:
            history[k] = before[1][k]
        else:
            history.pop(k, None)


def _usable(step: scans.Step, m: dict, trust: dict | None) -> bool:
    """Whether a step is fitted: a beam on a twin screen, trusted, not marked untrusted."""
    if not m["position_mm"] or not m["twin_screen"] or (trust and not trust["trusted"]):
        return False
    return _attr(step, "untrusted") is None
