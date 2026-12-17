"""Repairs AWA run files in place: a stale step's trims are set to those its frame was taken at.

`check_data.check()` labels each step of the run files saved before `hints.stale_frames_before`. A `stale` step's
trims (their `bctrl` and `bact`) are replaced by the setting before it (the step its frame shows), and its entry gets
the attributes `adjusted` (what was changed, from what, and why, as JSON) and `adjusted_by`. A `stale?` step (its two
settings too near to tell) is left as it is and marked `untrusted` with the reason. The `extra` attributes and the
`xopt` record are left: they are what the optimizer asked for and saw.

A file gets `fix_data` (the date it was repaired) and is skipped once it has it, so running this twice changes nothing.
The originals are not kept: back them up first.

With `--untrusted FILE ENTRY REASON` it marks that one entry instead (`untrust()`), a step found bad by hand: its
entry gets `untrusted` (the reason) and `adjusted_by`, and nothing else changes (its file's `fix_data` is not set, so
the repair above still runs on it). Marking an entry again with the same reason changes nothing.

Usage: python utils/fix_data.py DATA [--dry-run] [--untrusted FILE ENTRY REASON]

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys

import h5py
import numpy

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_data  # noqa: E402

from awa_twin_apps import hints  # noqa: E402

# What marks an entry or a file as repaired by this.
BY = "utils/fix_data.py"


def fix(data: pathlib.Path, dry_run: bool = False) -> list:
    """Repairs the run files of `data` (`check_data.check()`); returns what was done, one line per step changed or
    marked (and nothing is written if `dry_run`)."""
    done = []
    edits = {}
    for x in check_data.check(data).values():
        for s in x["steps"]:
            if s["entry"] and hints.frames_may_be_stale(
                datetime.datetime.fromisoformat(s["time"])
            ):
                if "stale" in s["flags"] or "stale?" in s["flags"]:
                    edits.setdefault(x["path"], []).append(s)
    for p, steps in edits.items():
        with h5py.File(p, "r" if dry_run else "r+") as f:
            if "fix_data" in f.attrs:
                done.append(
                    f"{pathlib.Path(p).name}: already repaired ({f.attrs['fix_data']})"
                )
                continue
            for s in steps:
                done.append(
                    f"{pathlib.Path(p).name} {s['entry']}: "
                    + _step(f[s["entry"]], s, dry_run)
                )
            if not dry_run:
                f.attrs["fix_data"] = datetime.date.today().isoformat()
    return done


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("data", type=pathlib.Path, help="the directory of the data files")
    p.add_argument(
        "--dry-run", action="store_true", help="say what would change; write nothing"
    )
    p.add_argument(
        "--untrusted",
        nargs=3,
        metavar=("FILE", "ENTRY", "REASON"),
        help="mark one entry of a file of DATA untrusted, for REASON, in place of the repair",
    )
    a = p.parse_args()
    if a.untrusted:
        print(
            untrust(a.data / a.untrusted[0], a.untrusted[1], a.untrusted[2], a.dry_run)
        )
        return
    for line in fix(a.data, a.dry_run):
        print(line)


def untrust(path: pathlib.Path, entry: str, reason: str, dry_run: bool = False) -> str:
    """Marks `entry` of the run file `path` untrusted for `reason` (its attributes `untrusted` and `adjusted_by`), so
    no fit uses it; returns what was done.

    Raises:
        KeyError: `path` has no `entry`
        ValueError: `entry` is untrusted already, for another reason
    """
    with h5py.File(path, "r" if dry_run else "r+") as f:
        g = f[entry]
        old = g.attrs.get("untrusted")
        if old is not None:
            if old == reason:
                return f"{path.name} {entry}: untrusted already"
            raise ValueError(
                f"{path.name} {entry}: untrusted already, for another reason: {old}"
            )
        if not dry_run:
            g.attrs["untrusted"] = reason
            g.attrs["adjusted_by"] = BY
    return f"{path.name} {entry}: untrusted ({reason})"


def _step(group: h5py.Group, step: dict, dry_run: bool) -> str:
    """Repairs or marks one entry (`group`) for its `step` of `check_data.check()`; returns what was done."""
    if "stale?" in step["flags"]:
        if not dry_run:
            # POSIT: starts with beam_image.STALE_REASON
            group.attrs["untrusted"] = (
                "stale? (check_data: its two settings put the beam too near each other to tell)"
            )
            group.attrs["adjusted_by"] = BY
        return "untrusted (stale?)"
    b = step["before"]
    changed = {}
    for d, v in b["setting"].items():
        m = group["devices"]["magnets"][d]
        new = {"bctrl": v, "bact": b["readback"].get(d)}
        old = {}
        for pv, x in new.items():
            if x is None or pv not in m:
                continue
            old[pv] = float(numpy.mean(m[pv][()]))
            if not dry_run:
                m[pv][...] = x
        changed[d] = {"from": old, "to": {k: x for k, x in new.items() if k in old}}
    if not dry_run:
        group.attrs["adjusted"] = json.dumps(
            {
                "reason": "stale frame: it shows the beam of the setting before (check_data), as awa_tools read the"
                + " image before the trims moved",
                "frame_setting_from": {"index": b["index"], "time": b["time"]},
                "trims": changed,
            }
        )
        group.attrs["adjusted_by"] = BY
    return "trims set to the frame's: " + ", ".join(
        f"{d} {c['from'].get('bctrl', float('nan')):.3f} -> {c['to'].get('bctrl', float('nan')):.3f}"
        for d, c in changed.items()
    )


if __name__ == "__main__":
    main()
