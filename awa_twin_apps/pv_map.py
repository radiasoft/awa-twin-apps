"""The AWA data's PVs to the twin's knobs: which recorded device is which twin element, and how its reading converts.

`settings()` makes a step's twin knobs from what it logged: solenoid currents, trim kicks and quad strengths (scaled by
the constants here), and the charge. Each constant says where its number comes from (fitted, nominal or provisional).
The klystrons (`KLYSTRONS`) are only recorded, not mapped: their LLRF readbacks are not calibrated to a field or a phase
from crest, so the twin runs its linacs at their nominal fields, autophased (until AWA's LLRF calibration). A screen whose
camera is turned is in `CAMERA_ROTATIONS_DEG`. The layout follows slaclab/virtual-accelerator's PV mappings
(`models/cu_hxr.py`): a device's PV, its twin knob, and a scale.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import datetime
import functools
import pathlib

import numpy
import yaml

from awa_twin_apps import hints
from awa_twin_apps import twin as awa_twin

# The logged PV of the beam charge, and its pC per logged unit: the AWA scans log the integrating
# current transformer in coulombs (it matches the `target_charge` of 5e-10 the camera records).
CHARGE_PC_PER_UNIT = 1e12
CHARGE_PV = "AWAVXI11ICT:Ch1"
# A run file's ICT, in coulombs too though it is named nC (2e-9 is about 2 nC; 2e-9 nC would be no beam), and the twin's
# charge from it is rounded to `RUN_CHARGE_STEP_PC`: a new charge re-tracks zone 1 (25-50 s), and each step's charge
# differs (one shot: 1.97 +- 0.34 nC over centering_DYG1_20261119_215101)
RUN_CHARGE = "icts/ICT1/charge_nC"
RUN_CHARGE_STEP_PC = 100.0
# The klystrons as the data records them: their LLRF PVs (awa_tools' YAML; the phase its setpoint since awa_tools'
# update of 2026-12-07, the readback, PhRBV, before), the linacs each feeds (awa_tools' YAML and the AWA notes agree
# since that update: K3 L3 and L5, K4 L4 and L6), and the readback amplitude below which its linacs are taken as off
# (K4 reads about 14 against K2's 5680), the one use the twin makes of them (see the module's docstring). The
# amplitude's scale to a field [V/m] and the phase's to the crest are not known (K2's crest in the K2 scan only:
# `hints.yaml` `k2_scan`).
KLYSTRONS = {
    "G4": {
        "amplitude_pv": "LLRF:K1:AmpRBV",
        "phase_pv": "LLRF:K1:PhSet",
        "linacs": ["Gun"],
        "off_below": 100.0,
    },
    "K2": {
        "amplitude_pv": "LLRF:K2:AmpRBV",
        "phase_pv": "LLRF:K2:PhSet",
        "linacs": ["L1", "L2"],
        "off_below": 100.0,
    },
    "K3": {
        "amplitude_pv": "LLRF:K3:AmpRBV",
        "phase_pv": "LLRF:K3:PhSet",
        "linacs": ["L3", "L5"],
        "off_below": 100.0,
    },
    "K4": {
        "amplitude_pv": "LLRF:K4:AmpRBV",
        "phase_pv": "LLRF:K4:PhSet",
        "linacs": ["L4", "L6"],
        "off_below": 100.0,
    },
}
# AWA's device YAML of zone 2 (awa_tools'), whose quads' `hardware` `counters_to_gradient` [T/m per unit of `bact`] and
# `l_eff` [m] make their K1 (`quad_k1_per_unit()`)
QUAD_DEVICES = pathlib.Path(__file__).resolve().parent / "va" / "yaml" / "Zone2.yaml"
# The rigidity [T m] the twin's zone 2 turns a quad's K1 into its gradient with: its BUNCH's pc_mev, 60 MeV/c
# (lattices/rftrack/twin/sources/zone2_source.py), whatever the beam's momentum
QUAD_RIGIDITY_T_M = 60.0 / 299.792458
# The twin's quads' lengths [m] (lattices/rftrack/twin/sources/zone2_source.py; tests/hints_test.py checks), so a quad's
# K1 keeps AWA's integrated gradient: AWA's `l_eff` is the same since awa_tools 45cf94e (2026-12-16; before, DQ1-DQ3
# 0.15, DQ4-DQ7 0.12, DQ8-DQ10 0.0845)
QUAD_TWIN_LENGTH_M = {
    **{f"DQ{n}": 0.1016 for n in (1, 2, 3)},
    **{f"DQ{n}": 0.168402 for n in (4, 5, 6, 7)},
    **{f"DQ{n}": 0.0762 for n in (8, 9, 10)},
}
# The cavities of a run file to the twin's: K2-K4 are at the positions of LINAC1-3 (1.19, 3.85 and
# 5.40 m); G4 is the gun. Only to name the element a scan varies: the cavities are not mapped.
RUN_CAVITIES = {"G4": "Gun", "K2": "L1", "K3": "L2", "K4": "L3"}
# The quads of a run file to the twin's: `QDZ2001`-`QDZ2010` are DQ1-DQ10 (zone 2).
RUN_QUADS = {f"QDZ20{n:02d}": f"DQ{n}_K1" for n in range(1, 11)}
# The klystrons whose logged LLRF amplitude can turn their linacs off (`settings()`): not the gun's, G4.
RUN_KLYSTRONS = ("K2", "K3", "K4")
# The screens of a run file to the twin's: the YAGs DYG1-DYG4 are YAG1-YAG4 (zone 1), and DYG5 and
# DYG6 are YAG5 and YAG7 (zone 2; DYG6 is probable, by position). Zone 2 has no dipole, so DYG5 is
# the dipole-off, straight-through beam.
RUN_SCREENS = {
    "DYG1": "YAG1",
    "DYG2": "YAG2",
    "DYG3": "YAG3",
    "DYG4": "YAG4",
    "DYG5": "YAG5",
    "DYG6": "YAG7",
    # the EEX branch, from zone 2's beam (`twin._eex()`)
    "EYG1": "EYG1",
}
# POSIT: after `RUN_SCREENS`, which it maps the hints' cameras by.
# The twin's screens whose camera is turned, by the degrees it is turned (a multiple of 90; `hints.yaml` `cameras`,
# with the evidence: every camera -90, AWA's frame, since 2026-12-18): its frames show the beam's (x, y) turned by that, (-y, x) for 90. The data
# viewers show the camera's view; the twin viewer and the fits turn it back.
CAMERA_ROTATIONS_DEG = {
    RUN_SCREENS[k]: v["rotation_deg"] for k, v in hints.load()["cameras"].items()
}
# The magnet names of a run file to the twin's solenoid: the beamline table's positions, 0, 2.07,
# 4.59 and 6.62 m (SLZ1001-3 are the twin's SolL1, SolL2 and SolL4, the beamline's DS4-DS6).
RUN_SOLENOIDS = {
    "BFSol": "SolBF",
    "MSol": "SolM",
    "SLZ1001": "SolL1",
    "SLZ1002": "SolL2",
    "SLZ1003": "SolL4",
}
# The AWA trims (see `RUN_TRIMS`) in the data of `scans.datasets()`' run files, keyed by the device
# name `<X|Y>CZ<zone><n>`, to the twin's corrector: DT1-DT6 are `XCZ1001`...`XCZ1006` and DT7 is
# `XCZ2001`; zone 2's `XCZ2002`-`XCZ2006` are DT8, DT9, DT10, DT12 and ET2 (the beamline table's
# order). `XC` kicks in x, `YC` in y.
RUN_TRIMS = {
    f"{p}CZ{n}": f"{e}_strength_{p.lower()}"
    for e, n in zip(
        (
            "DT1",
            "DT2",
            "DT3",
            "DT4",
            "DT5",
            "DT6",
            "DT7",
            "DT8",
            "DT9",
            "DT10",
            "DT12",
            "ET2",
        ),
        (
            "1001",
            "1002",
            "1003",
            "1004",
            "1005",
            "1006",
            "2001",
            "2002",
            "2003",
            "2004",
            "2005",
            "2006",
        ),
    )
    for p in ("X", "Y")
}
# A trim whose PV names the other plane drives the hints' knob (`hints.yaml` `trims`: XCZ2001 and YCZ2001, DT7, and
# XCZ2002 and YCZ2002, DT8, the other way round); zone 2's other trims as named
RUN_TRIMS.update({k: hints.trim_knob(k, v) for k, v in RUN_TRIMS.items()})
# The gun's solenoids, whose logged currents are run times `hints.gun_solenoid_scale()` (`solenoid_current()`).
GUN_SOLENOIDS = ("SolBF", "SolM")
# The linac solenoids, whose logged currents are run times `hints.linac_solenoid_scale()` (`solenoid_current()`).
LINAC_SOLENOIDS = ("SolL1", "SolL2", "SolL4")
# The logged solenoid readback [A] -> the twin's solenoid (its `<name>_current` variable). DS1 is
# the bucking-focusing solenoid, DS3 the matching solenoid and DS5 the second linac solenoid,
# by the twin's naming of the AWA power supplies.
SOLENOIDS = {
    "AWA:Drive:DS1:RB": "SolBF",
    "AWA:Drive:DS3:RB": "SolM",
    "AWA:Drive:DS5:RB": "SolL2",
}
# The kick [T*mm] of a trim per ampere of its setpoint, fitted to the trim scans of 2026-11-19 by an
# early per-trim fit (twin apertures of 25 mm): 0.275 and 0.258 for DT1 x and y, 0.284 and
# 0.277 for DT5, +-0.01 to 0.04; the mean of those is 0.269. DT3 and DT6 are not determined.
TRIM_T_MM_PER_A = 0.27
# How far [A] a trim's readback `bact` may be from its setpoint `bctrl` before the setpoint is taken as stale and the
# readback used (`settings()`): a readback is within about 0.07 A at 0 A and 0.06 A at 1 A of its setpoint. 2026-12-03
# 17:40-18:07: YCZ1001's setpoint logged -1 A, its readback 0.03-0.04 A (the beam on DYG2 where 0 A puts it).
TRIM_STALE_A = 0.3


def quad_k1(device: str, readback: float) -> float:
    """The twin's K1 [1/m^2] of the run file's quad `device` (`RUN_QUADS`) at its readback `readback`:
    `quad_k1_per_unit()` times it, with the hints' sign (`hints.quad_sign()`)."""
    return (
        hints.quad_sign(RUN_QUADS[device].split("_")[0])
        * quad_k1_per_unit(device)
        * readback
    )


@functools.cache
def quad_k1_per_unit(device: str) -> float:
    """The twin's K1 [1/m^2] of quad `device` (`RUN_QUADS`) per unit of its readback `bact`: AWA's gradient per unit
    (`QUAD_DEVICES`' `counters_to_gradient`: `bact` times it is the gradient in T/m, PROVISIONAL, not confirmed by AWA)
    over the twin's rigidity (`QUAD_RIGIDITY_T_M`), times AWA's `l_eff` over the twin's length (`QUAD_TWIN_LENGTH_M`):
    the same integrated focusing. The quad scans' sizes on DYG5 agree for DQ4-DQ7 (`fits/README.md`).

    Raises:
        KeyError: `device` is not in `RUN_QUADS` or `QUAD_DEVICES`
    """
    m = yaml.safe_load(QUAD_DEVICES.read_text())["magnets"][device]["metadata"]
    return (
        m["hardware"]["counters_to_gradient"]
        / QUAD_RIGIDITY_T_M
        * m["l_eff"]
        / QUAD_TWIN_LENGTH_M[RUN_QUADS[device].split("_")[0]]
    )


def run_devices() -> dict:
    """The run file's device and entry each knob's logged value comes from (`settings()`): {knob: "<device> <entry>"},
    e.g. {"DT1_strength_x": "XCZ1001 bctrl"}, the device's name in awa_tools' device YAML and the key of its PV
    there. The knobs nothing logs (the laser, the gun's tilt, the phases, ...) are not in it.
    """
    # POSIT: the entries `settings()` reads each knob from
    res = {f"{e}_current": f"{d} bact" for d, e in RUN_SOLENOIDS.items()}
    res.update({k: f"{d} bctrl" for d, k in RUN_TRIMS.items()})
    res.update({k: f"{d} bact" for d, k in RUN_QUADS.items()})
    res.update(
        {
            f"{n}_P_actual": f"{k} amplitude"
            for k in RUN_KLYSTRONS
            for n in KLYSTRONS[k]["linacs"]
        }
    )
    res[awa_twin.CHARGE_KNOB] = " ".join(RUN_CHARGE.split("/")[1:])
    return res


def scanned_knob(scan: str) -> str | None:
    """The twin's knob of the trim or quad a scan file is named for (`<device>_<screen>_<date>`), else None."""
    d = scan.split("_")[0]
    return RUN_TRIMS.get(d) or RUN_QUADS.get(d)


def settings(step_data) -> dict:
    """The twin's knobs for a step (`step_data` is a `scans.StepData`), as {variable: value}.

    A scan file's: the solenoid currents [A] (the mean of each logged readback in `SOLENOIDS`)
    as {`<solenoid>_current`}, and the beam charge [pC] from the logged ICT (`CHARGE_PV`) as
    `awa_twin.CHARGE_KNOB`, if there is one.

    A run file's (the readbacks are keyed `magnets/<device>/<pv>`): the solenoid currents from the
    readback `bact` of `RUN_SOLENOIDS`, the trim kicks, `TRIM_T_MM_PER_A` times the setpoint `bctrl` of `RUN_TRIMS`
    (its readback `bact` where the setpoint is stale, `_trim_a()`), and the quads' K1 of their readback `bact` (`quad_k1()`, `RUN_QUADS`; 0 where their supply's `ctrl` is 0, off), and
    the linacs of a klystron that is off (its logged LLRF amplitude under its `off_below`, K2-K4 of `KLYSTRONS`, their
    linacs) at no power, `<linac>_P_actual` 0, and the charge [pC] from ICT1 (`RUN_CHARGE`, to the nearest
    `RUN_CHARGE_STEP_PC`, at least that). Either file's charge is the ICT's times `hints.charge_scale()` at the step's
    time. Not mapped: the dipole (the twin has none) and
    the klystrons that are on (their LLRF amplitude and phase are not calibrated to the twin's field and autophased
    phase: the linacs run at their nominal ones). Each solenoid's current is `solenoid_current()`'s.
    """
    res = {
        f"{SOLENOIDS[k]}_current": solenoid_current(SOLENOIDS[k], float(v.mean()))
        for k, v in step_data.readbacks.items()
        if k in SOLENOIDS
    }
    for k, v in step_data.readbacks.items():
        p = k.split("/")
        if len(p) != 3 or p[0] != "magnets":
            continue
        if p[1] in RUN_SOLENOIDS and p[2] == "bact":
            res[f"{RUN_SOLENOIDS[p[1]]}_current"] = solenoid_current(
                RUN_SOLENOIDS[p[1]], float(v.mean())
            )
        elif p[1] in RUN_TRIMS and p[2] == "bctrl":
            res[RUN_TRIMS[p[1]]] = TRIM_T_MM_PER_A * _trim_a(
                float(v.mean()), step_data.readbacks.get(f"magnets/{p[1]}/bact")
            )
        elif p[1] in RUN_QUADS and p[2] == "bact":
            res[RUN_QUADS[p[1]]] = quad_k1(p[1], float(v.mean()))
    for d, n in RUN_QUADS.items():
        # a supply that is off (`ctrl` 0) has no field, whatever its readback (2026-11-19's K2 scan: 1-6 A, the beam
        # on EYG1 still)
        c = step_data.readbacks.get(f"magnets/{d}/ctrl")
        if c is not None and float(c.mean()) < 0.5:
            res[n] = 0.0
    for k in RUN_KLYSTRONS:
        a = step_data.readbacks.get(f"cavities/{k}/amplitude")
        if a is not None and float(a.mean()) < KLYSTRONS[k]["off_below"]:
            for n in KLYSTRONS[k]["linacs"]:
                res[f"{n}_P_actual"] = 0.0
    if CHARGE_PV in step_data.readbacks:
        # rounded, so the conversion's rounding error is not shown (5e-10 C is 500 pC)
        res[awa_twin.CHARGE_KNOB] = round(
            float(step_data.readbacks[CHARGE_PV].mean())
            * CHARGE_PC_PER_UNIT
            * _charge_scale(step_data),
            6,
        )
    if RUN_CHARGE in step_data.readbacks:
        q = (
            float(step_data.readbacks[RUN_CHARGE].mean())
            * CHARGE_PC_PER_UNIT
            * _charge_scale(step_data)
        )
        res[awa_twin.CHARGE_KNOB] = (
            max(1, round(q / RUN_CHARGE_STEP_PC)) * RUN_CHARGE_STEP_PC
        )
    return res


def solenoid_current(solenoid: str, amps: float) -> float:
    """The twin's `<solenoid>_current` for a logged current `amps` [A]: `amps` times `solenoid_scale()`."""
    return amps * solenoid_scale(solenoid)


def solenoid_scale(solenoid: str) -> float:
    """A solenoid's field per ampere over the twin's field map's: a gun solenoid's (`GUN_SOLENOIDS`)
    `hints.gun_solenoid_scale()`, a linac solenoid's (`LINAC_SOLENOIDS`) `hints.linac_solenoid_scale()`, else 1.
    """
    if solenoid in GUN_SOLENOIDS:
        return hints.gun_solenoid_scale()
    if solenoid in LINAC_SOLENOIDS:
        return hints.linac_solenoid_scale()
    return 1.0


def _charge_scale(step_data) -> float:
    """The hints' scale of the ICT's charge (`hints.charge_scale()`) at `step_data`'s step's time."""
    return hints.charge_scale(datetime.datetime.fromtimestamp(step_data.step.time))


def _trim_a(setpoint: float, readback) -> float:
    """A trim's current [A]: its `setpoint`, or its `readback` (logged values, or None) if that is more than
    `TRIM_STALE_A` from it (the setpoint stale)."""
    if readback is None:
        return setpoint
    r = float(numpy.mean(readback))
    return r if abs(r - setpoint) > TRIM_STALE_A else setpoint
