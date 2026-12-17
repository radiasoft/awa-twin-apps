"""What the AWA data has wrong or leaves out that its files do not say (`hints.yaml`): turned cameras and their
calibrations, trims driving another plane, the klystrons' linacs, which readbacks to trust, quads and trims reversed, the scans that put their device back, and the dates the backgrounds
and frames are good from.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import datetime
import functools
import pathlib
import re

import yaml

# The hints shipped with the package.
PATH = pathlib.Path(__file__).with_name("hints.yaml")


def background_trusted(saved: datetime.datetime, path=None) -> bool:
    """Whether a background saved at `saved` may be subtracted."""
    return saved.date() >= load(path)["backgrounds_trusted_from"]


def camera_calibration(screen: str, resolution: float, path=None) -> dict | None:
    """`screen`'s calibration {resolution, center, radius} where its file records `resolution`, if that is one the
    hints correct (`camera_calibrations`), else None."""
    c = load(path).get("camera_calibrations", {}).get(screen)
    if c is None or abs(float(resolution) - c["recorded"]) > 1e-9:
        return None
    return {
        "resolution": float(c["resolution"]),
        "center": list(c["center"]),
        "radius": float(c["radius"]),
    }


def charge_scale(saved: datetime.datetime, path=None) -> float:
    """The beam's charge over the ICT's reading for a step saved at `saved` (`charge_scales`, the span's holding it),
    1 outside every span."""
    for h in load(path)["charge_scales"].values():
        if h["from"] <= saved <= h["to"]:
            return float(h["scale"])
    return 1.0


def eex_p_mev(path=None) -> float:
    """The momentum [MeV/c] EEX dipole 1 bends by its design angle (`eex_dipole`)."""
    return float(load(path)["eex_dipole"]["p_mev"])


def frames_may_be_stale(saved: datetime.datetime, path=None) -> bool:
    """Whether a frame saved at `saved` may show the beam of the setting before."""
    return saved.date() < load(path)["stale_frames_before"]


def gun_from_zero_crossing_deg(path=None) -> float:
    """How far [deg] past its zero crossing the gun runs (`gun_phase`)."""
    return float(load(path)["gun_phase"]["from_zero_crossing_deg"])


def gun_solenoid_scale(path=None) -> float:
    """The gun's solenoids' field per ampere over the twin's field maps' (`gun_solenoids`)."""
    return float(load(path)["gun_solenoids"]["scale"])


def k2_scan(dataset: str, path=None) -> dict | None:
    """The K2 scan's hints (`k2_scan`: crest_deg, eyg1_offset_mm) if `dataset` is its, else None."""
    k = load(path)["k2_scan"]
    return k if dataset.startswith(k["datasets"]) else None


def laser_spot(path=None) -> dict:
    """The laser spot's shape (`laser_spot`): {scale_x, scale_y, thin, thin_deg}."""
    return {k: float(v) for k, v in load(path)["laser_spot"].items() if k != "evidence"}


def launch_group(saved: datetime.datetime, path=None) -> str | None:
    """The launch group (`launch_groups`) of a step saved at `saved`, or None."""
    for n, g in load(path)["launch_groups"].items():
        if g["from"] <= saved <= g["to"]:
            return n
    return None


def linac_solenoid_scale(path=None) -> float:
    """The linac solenoids' field per ampere over the twin's field map's (`linac_solenoids`)."""
    return float(load(path)["linac_solenoids"]["scale"])


def llrf_not_logged(g4_amplitude: float, path=None) -> list | None:
    """The linacs off at a step with a beam whose gun reads `g4_amplitude`: None if the LLRF readbacks were logged
    (the gun reads on), else the hint's (`llrf_not_logged`)."""
    h = load(path)
    if g4_amplitude >= h["klystrons"]["G4"]["off_below"]:
        return None
    return list(h["llrf_not_logged"]["linacs_off"])


@functools.cache
def load(path=None) -> dict:
    """The hints of `path` (default `PATH`).

    Raises:
        ValueError: a camera's rotation is not a multiple of 90
    """
    with open(path or PATH) as f:
        h = yaml.safe_load(f)
    for s, c in h["cameras"].items():
        if c["rotation_deg"] % 90:
            raise ValueError(
                f"{s}: rotation_deg {c['rotation_deg']} is not a multiple of 90"
            )
    return h


def quad_sign(quad: str, path=None) -> float:
    """The sign of the twin's quad `quad`'s (DQ1, ...) K1 per unit of its readback (`quad_signs`; +1 if it has none)."""
    return float(load(path).get("quad_signs", {}).get(quad, {}).get("sign", 1))


def restored_scan(dataset: str, path=None) -> bool:
    """Whether the run file `dataset` puts the devices it varies back to their values before it when it ends
    (`restored_scans`)."""
    return bool(re.search(load(path)["restored_scans"]["pattern"], dataset))


def state_not_logged(saved: datetime.datetime, path=None) -> dict:
    """The twin's knobs a step saved at `saved` did not log, as the hints give them (`state_not_logged`, the span's
    holding `saved`), or {} outside every span: the gun's solenoids' as logged times `gun_solenoid_scale()` (as
    `pv_map.solenoid_current()` makes a logged one the twin's), the charge [pC] (an ICT reading) times
    `charge_scale()` (as `pv_map.settings()` makes a logged one)."""
    for h in load(path)["state_not_logged"].values():
        if h["from"] <= saved <= h["to"]:
            # POSIT: the gun's solenoids, `pv_map.GUN_SOLENOIDS` (pv_map imports this module)
            s = {
                "SolBF_current": gun_solenoid_scale(path),
                "SolM_current": gun_solenoid_scale(path),
            }
            s["charge_pC"] = charge_scale(saved, path)
            return {k: float(v) * s.get(k, 1.0) for k, v in h["knobs"].items()}
    return {}


def steering_held(path=None) -> tuple:
    """The trims (the twin's correctors: DT2, ...) whose steady steering the trims' calibration holds at 0
    (`steering_held`)."""
    return tuple(load(path)["steering_held"]["trims"])


def trim_knob(device: str, default: str, path=None) -> str:
    """The twin's corrector knob `device` (a trim's PV device name) drives: the hint's, else `default`."""
    return load(path)["trims"].get(device, {}).get("twin", default)


def trim_sign(knob: str, path=None) -> float:
    """The sign of the twin knob `knob`'s kick per ampere (`trim_signs`; +1 if it has none)."""
    return float(load(path)["trim_signs"].get(knob, {}).get("sign", 1))


def trim_type(corrector: str, path=None) -> tuple:
    """(the type, its kick per ampere [T mm/A] or None) of the twin's `corrector` (DT1, ...) (`trim_types`).

    Raises:
        KeyError: `corrector` has no type
    """
    for n, t in load(path)["trim_types"].items():
        if corrector in t["trims"]:
            return n, t["t_mm_per_a"]
    raise KeyError(f"no trim type for {corrector}")
