"""A dataset's title, as every viewer's dataset selector shows it (the twin viewer's, the data viewer's, the image
viewer's): its name and what it varies, with what the twin makes of it.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import math

from awa_twin_apps import pv_map, scans


def dataset(scan: str, steps: list, measured: list) -> dict:
    """What a dataset is: {title (`scan`, what it varies and its unit; "RF off: no beam" if a step has no beam, the
    screen's name and "not run" if the twin has no screen for it), scanned (the twin's element it varies, or None),
    axis (what its steps' values are, with the unit), screen (the twin's screen, or None), beam (every step has one)}.

    Args:
        scan (str): the dataset's name
        steps (list): its `scans.Step`s
        measured (list): its steps' measurements (`preprocess.Store.dataset()`'s steps: logged, beam, twin_screen)
    """
    e = _scanned(measured) if steps[0].entry is None else _run_scanned(steps[0])
    a = _axis(steps[0], e)
    b = all(m["beam"] for m in measured)
    res = {
        "scanned": e,
        "axis": a,
        "screen": measured[0]["twin_screen"],
        "beam": b,
        "title": (
            f"{scan}: scan of {e}"
            if steps[0].entry is None
            else f"{scan}: {a}" + ("" if b else " (RF off: no beam)")
        ),
    }
    if res["screen"] is None:
        res["title"] += f" ({measured[0]['screen_name']}: not run)"
    return res


def _axis(step: scans.Step, scanned: str | None) -> str:
    """The label of what a dataset's `value` is: the setting that varies, with its unit."""
    if step.entry is None:
        return f"{scanned} [A]"
    if step.setting is None:
        return "entry"
    _, d, pv = step.setting.split("/")
    return f"{d} phase [deg]" if pv == "phase" else f"{d} setpoint [A]"


def _run_scanned(step: scans.Step) -> str | None:
    """The twin's element that a run file's dataset varies, or None if it is not one the twin maps."""
    if step.setting is None:
        return None
    _, d, pv = step.setting.split("/")
    if pv == "phase":
        return pv_map.RUN_CAVITIES.get(d)
    if d in pv_map.RUN_SOLENOIDS:
        return pv_map.RUN_SOLENOIDS[d]
    # a trim's knob is `<trim>_strength_<plane>`, a quad's `<quad>_K1`: the element is before the first "_"
    for m in (pv_map.RUN_TRIMS, pv_map.RUN_QUADS):
        if d in m:
            return m[d].split("_")[0]
    return None


def _scanned(steps: list) -> str:
    """The twin's solenoid that a dataset scans: the one whose logged readback follows the setpoints."""
    return min(
        pv_map.SOLENOIDS.items(),
        key=lambda kv: sum(
            abs(s["logged"].get(kv[0], math.inf) - s["value"])
            / max(abs(s["value"]), 1.0)
            for s in steps
        ),
    )[1]
