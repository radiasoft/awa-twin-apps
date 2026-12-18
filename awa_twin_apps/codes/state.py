"""The machine state the codes are run at (a YAML file, `lattices/state_*.yaml`), the elements' positions, and the
cathode bunch every code starts from.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import json
import pathlib

import yaml

# The default state.
DEFAULT = (
    pathlib.Path(__file__).resolve().parents[2] / "lattices" / "state_2026-11-19.yaml"
)
# The repo's lattices directory: the codes' inputs, the positions and the states.
LATTICES = DEFAULT.parent
# The twin (RF-Track) whose positions are the source of truth.
TWIN_DIR = LATTICES / "rftrack" / "twin"


def cathode(state: dict, out: pathlib.Path) -> pathlib.Path:
    """The cathode file of `state` (its `particles` at its `charge_pc`, the twin's generator) in `out`, made once."""
    from awa_twin_apps import laser

    p = pathlib.Path(out) / f"cathode_{state['particles']}_{state['charge_pc']:g}pC.h5"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        laser.write(
            laser.twin_particles(
                state["particles"], state["charge_pc"] / 1e3, TWIN_DIR
            ),
            p,
        )
    return p


def load(path=None) -> dict:
    """The state of `path` (default `DEFAULT`).

    Raises:
        ValueError: a lag of a klystron that is not Gun, K2, K3 or K4, or a linac off that is not L1-L6
    """
    with open(path or DEFAULT) as f:
        s = yaml.safe_load(f)
    bad = set(s["lags_deg"]) - {"Gun", "K2", "K3", "K4"}
    if bad:
        raise ValueError(f"lags_deg: unknown {sorted(bad)}")
    bad = set(s["linacs_off"]) - {f"L{i}" for i in range(1, 7)}
    if bad:
        raise ValueError(f"linacs_off: unknown {sorted(bad)}")
    return s


def positions() -> dict:
    """Zone 1's element positions [m] from the cathode, the twin's (`zone1_positions.json`), by name."""
    p = json.loads((LATTICES / "zone1_positions.json").read_text())["elements"]
    return {k: v["z_m"] for k, v in p.items()}
