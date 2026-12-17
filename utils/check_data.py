"""Checks a directory of AWA data files and reports what is wrong with them; changes nothing.

Per step of each dataset (`scans.datasets()`), the flags:

- `stale`: the frame shows the beam where the setting before put it, not this step's (a run file's trims; see
  `stale_labels()`), and `stale?` where the two settings put the beam too near each other to tell;
- `background holds beam`: the step's own background has the beam in it (`beam_image`'s test);
- `repeated frame`: two of its shots, or its frame and the step before's, are the same to the last pixel;
- `saturated`: more than `beam_image.SATURATED_PIXELS` pixels at the camera's top;
- the data viewers' trust flags (`no beam`, `diffuse`, `no fit`, `jump`, `edge`, `outliers`, ...).

Per dataset: how many steps' frames are interlaced (one field dark, `beam_image.interlace()`: the frame grabbers'),
and its hot and dead pixels (`beam_image.dataset_frames()`).

Usage: python utils/check_data.py DATA [--json PATH]

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib

import numpy

from awa_twin_apps import beam_image, preprocess, scans

# The least distance [mm] the setting before and this one put the beam apart, for a step to be judged stale or not.
AMBIGUOUS_MM = 1.0
# The longest gap [s] between two run files of the same screen and trims for their steps to be labelled together.
GROUP_GAP_S = 600.0
# Rounds of relabelling, at most.
LABEL_ROUNDS = 20
# The fewest trusted steps of a group to fit its positions' lines to.
MIN_GROUP_STEPS = 6


def check(data: pathlib.Path) -> dict:
    """{dataset: {path, interlaced, bad_pixels, steps}} of `data`; each step {index, entry, time, screen, setting,
    readback, position_mm, flags, before}: `setting` and `readback` the step's trims {device: bctrl or bact} (a run
    file's), `before` the trims its frame shows if it is stale (`_before()`)."""
    d = scans.datasets(data)
    store = preprocess.Store(data)
    res = {}
    for name, steps in d.items():
        res[name] = _dataset(name, steps, store)
    _stale(res)
    return res


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("data", type=pathlib.Path, help="the directory of the data files")
    p.add_argument("--json", type=pathlib.Path, help="also write the report as JSON")
    a = p.parse_args()
    r = check(a.data)
    print(report(r))
    if a.json:
        a.json.write_text(json.dumps(r, indent=1, default=str))


def report(checked: dict) -> str:
    """`check()`'s result as text: per dataset, its flagged steps and a count of each flag."""
    out = []
    for name, x in checked.items():
        n = {}
        for s in x["steps"]:
            for f in s["flags"]:
                n[f] = n.get(f, 0) + 1
        out.append(
            f"{name}: {len(x['steps'])} steps, {x['interlaced']} interlaced, {x['bad_pixels']} hot/dead pixels"
            + ("; " + ", ".join(f"{k} {v}" for k, v in sorted(n.items())) if n else "")
        )
        for s in x["steps"]:
            if s["flags"]:
                out.append(f"  {s['index']:3d} {', '.join(s['flags'])}")
    return "\n".join(out)


def stale_labels(
    current: numpy.ndarray, before: numpy.ndarray, position: numpy.ndarray
) -> tuple:
    """(stale, ambiguous), booleans per step, of steps with trims `current` (steps, trims), the setting before
    `before` (the same shape) and the beam's `position` (steps, 2) [mm].

    The beam's position is taken as linear in the trims (one line per axis through all the steps), fitted to each
    step at the setting its frame is labelled with; each step is then labelled with the nearer of its two settings,
    until the labels settle. A step whose two settings put the beam within `AMBIGUOUS_MM` of each other is not
    stale; one the fit misses by about as much at either is ambiguous."""
    one = numpy.ones((len(current), 1))
    c, b = numpy.hstack([current, one]), numpy.hstack([before, one])
    stale = numpy.zeros(len(current), bool)
    for _ in range(LABEL_ROUNDS):
        k = numpy.linalg.lstsq(numpy.where(stale[:, None], b, c), position, rcond=None)[
            0
        ]
        ec = numpy.hypot(*(position - c @ k).T)
        eb = numpy.hypot(*(position - b @ k).T)
        moved = numpy.hypot(*((c - b) @ k).T)
        new = (eb < ec) & (moved > AMBIGUOUS_MM)
        if (new == stale).all():
            break
        stale = new
    return stale, (moved > AMBIGUOUS_MM) & (numpy.abs(ec - eb) < AMBIGUOUS_MM)


def _before(step: dict, every: list) -> dict:
    """The trims of `step` as they were before it, {setting, readback, index, time}: those of the latest earlier step
    (of any run file) that logged them, else its own."""
    q = step
    for e in reversed(every[: every.index(step)]):
        if all(k in e["setting"] for k in step["setting"]):
            q = e
            break
    return {
        "setting": {k: q["setting"][k] for k in step["setting"]},
        "readback": {k: q["readback"].get(k) for k in step["setting"]},
        "index": q["index"],
        "time": q["time"],
    }


def _dataset(name: str, steps: list, store: preprocess.Store) -> dict:
    t = store.dataset(name, steps)
    trust = t["trust"]
    out, last, interlaced = [], None, 0
    for i, s in enumerate(steps):
        r = beam_image.read_step(s)
        m = beam_image.screen_mask(r.mean.shape, r.metadata)
        f = list(trust[i]["flags"]) if trust else []
        if (
            r.background is not None
            and not beam_image._background_usable(
                r.images.mean(axis=0), r.background, m
            )[0]
        ):
            f.append("background holds beam")
        if any(numpy.array_equal(r.images[0], x) for x in r.images[1:]) or (
            last is not None and numpy.array_equal(r.images[0], last)
        ):
            f.append("repeated frame")
        last = r.images[-1]
        if (
            "saturated" not in f
            and (
                (r.images >= beam_image.SATURATED_COUNTS).sum(axis=(1, 2))
                > beam_image.SATURATED_PIXELS
            ).any()
        ):
            f.append("saturated")
        interlaced += bool(beam_image.interlace(r.images.mean(axis=0), m))
        p = t["steps"][i]["position_mm"]
        out.append(
            {
                "index": i,
                "entry": s.entry,
                "time": datetime.datetime.fromtimestamp(s.time).isoformat(),
                "screen": r.metadata.get("screen_name"),
                "setting": _trims(r.readbacks, "bctrl") if s.entry else {},
                "readback": _trims(r.readbacks, "bact") if s.entry else {},
                "position_mm": p if p and (not trust or trust[i]["trusted"]) else None,
                "flags": f,
                "before": None,
            }
        )
    b = beam_image.dataset_frames(steps)["bad"]
    return {
        "path": str(steps[0].path),
        "bad_pixels": int(b.sum()) if b is not None else None,
        "interlaced": interlaced,
        "steps": out,
    }


def _groups(checked: dict) -> list:
    """The run files' steps to label together: those of the same screen and trims (the ones a file varies), files
    no more than `GROUP_GAP_S` apart, in time order; each (the trims varied, the steps).
    """
    files = []
    for x in checked.values():
        s = [q for q in x["steps"] if q["entry"]]
        if s:
            v = sorted(
                k for k in s[0]["setting"] if len({q["setting"].get(k) for q in s}) > 1
            )
            files.append((s[0]["time"], s[-1]["time"], s[0]["screen"], v, s))
    files.sort(key=lambda f: f[0])
    res = []
    for f in files:
        g = res[-1] if res else None
        if (
            g
            and g["key"] == (f[2], f[3])
            and (
                datetime.datetime.fromisoformat(f[0])
                - datetime.datetime.fromisoformat(g["end"])
            ).total_seconds()
            <= GROUP_GAP_S
        ):
            g["steps"] += f[4]
            g["end"] = f[1]
        else:
            res.append({"key": (f[2], f[3]), "end": f[1], "steps": list(f[4])})
    return [(g["key"][1], g["steps"]) for g in res if g["key"][1]]


def _stale(checked: dict) -> None:
    """Adds `stale` (and `stale?`) to the run files' steps' flags, and `before`, the setting a stale frame shows."""
    every = sorted(
        (q for x in checked.values() for q in x["steps"] if q["entry"]),
        key=lambda q: q["time"],
    )
    for k, g in _groups(checked):
        rows = []
        for q in g:
            # a step that did not log a trim its file varies (2026-12-03) cannot be labelled
            if q["position_mm"] is None or any(j not in q["setting"] for j in k):
                continue
            b = _before(q, every)
            rows.append(
                (q, [q["setting"][j] for j in k], [b["setting"][j] for j in k], b)
            )
        if len(rows) < MIN_GROUP_STEPS:
            continue
        stale, amb = stale_labels(
            numpy.array([r[1] for r in rows]),
            numpy.array([r[2] for r in rows]),
            numpy.array(
                [[r[0]["position_mm"]["x"], r[0]["position_mm"]["y"]] for r in rows]
            ),
        )
        for r, s, a in zip(rows, stale, amb):
            if a:
                r[0]["flags"].append("stale?")
            elif s:
                r[0]["flags"].append("stale")
                r[0]["before"] = r[3]


def _trims(readbacks: dict, pv: str) -> dict:
    """{device: value} of the trims a run file's step logged: their `pv` (bctrl, the setpoint, or bact)."""
    return {
        k.split("/")[1]: float(numpy.mean(v))
        for k, v in readbacks.items()
        if k.startswith("magnets/")
        and k.endswith("/" + pv)
        and k.split("/")[1][1:3] == "CZ"
    }


if __name__ == "__main__":
    main()
