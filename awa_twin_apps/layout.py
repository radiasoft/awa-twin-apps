"""The AWA beamline's elements, in beam order, from the twin's zone source files.

`sources/zone1_source.py` and `sources/zone2_source.py` of the twin (lume-rftrack's
`examples/awa-zone-twin/twin`) each define `ELEMENTS`, a list of `PKDict(name=..., elemedge=...,
kind=..., ...)`. They are read here as syntax trees (nothing is run, so RF-Track is not needed):
only the keyword arguments that are literals are kept.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import ast
import pathlib

# The element's drawn width [m] where the source gives none (a field map's length is in its file).
WIDTHS = {"cavity": 0.3, "screen": 0.05, "solenoid": 0.15}
# The source's `kind` to the schematic's; drifts are left out.
_KINDS = {
    "cavity_fieldmap": "cavity",
    "corrector": "corrector",
    "quadrupole_k1": "quadrupole",
    "screen": "screen",
    "solenoid_fieldmap": "solenoid",
}
# The screen where zone 2 starts: its `D_YAG4_DT8` drift begins at zone 1's YAG4.
_ZONE_2_START = "YAG4"


def elements(twin_dir: pathlib.Path) -> list:
    """The elements of both zones, in order of position: `{name, kind, zone, z_m, width_m}`.

    Zone 1's `elemedge` is the position from the cathode [m]. Zone 2's is from its start, which is
    zone 1's YAG4 (POSIT: the generated zone 2 script begins with the drift from YAG4 to DT8, and
    the twin chains the zones at the YAG4 screen).

    Raises:
        ValueError: a source file is missing or has no `ELEMENTS`, or zone 1 has no YAG4
    """
    one = _read(pathlib.Path(twin_dir) / "sources" / "zone1_source.py", 1)
    start = next((e["z_m"] for e in one if e["name"] == _ZONE_2_START), None)
    if start is None:
        raise ValueError(f"zone 1 has no {_ZONE_2_START}")
    two = _read(pathlib.Path(twin_dir) / "sources" / "zone2_source.py", 2)
    for e in two:
        e["z_m"] += start
    return sorted(one + two, key=lambda e: e["z_m"])


def _read(path: pathlib.Path, zone: int) -> list:
    """The drawn elements of `path`'s `ELEMENTS`, `z_m` from the zone's start."""
    if not path.is_file():
        raise ValueError(f"no zone source file: {path}")
    for n in ast.parse(path.read_text()).body:
        if (
            isinstance(n, ast.Assign)
            and any(getattr(t, "id", None) == "ELEMENTS" for t in n.targets)
            and isinstance(n.value, ast.List)
        ):
            break
    else:
        raise ValueError(f"{path} has no ELEMENTS")
    res = []
    for c in n.value.elts:
        s = {k.arg: ast.literal_eval(k.value) for k in c.keywords if _literal(k.value)}
        k = _KINDS.get(s.get("kind"))
        if k:
            res.append(
                {
                    "name": s["name"],
                    "kind": k,
                    "zone": zone,
                    "z_m": float(s["elemedge"]),
                    "width_m": WIDTHS.get(k) or float(s["l"]),
                }
            )
    return res


def _literal(node) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except ValueError:
        return False
