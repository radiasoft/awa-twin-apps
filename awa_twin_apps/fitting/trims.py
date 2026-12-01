"""The trims' calibration: a centroid model of the beamline from the hybrids' first handover (after the gun's
solenoids) to YAG5, in torch so lume-applications' gradient tools can fit it, and the fits.

The model (`TrimModel`, a lume-base LUMEModel and a torch Module) tracks one particle per step, all the steps as one
batch: from the handover at `codes.hybrid`'s energy there, with the beam's launch of the step's run (`launch`, one row a
run: x, y [mm], x', y' [mrad], fitted; what is upstream of the handover, the laser's spot on the cathode, the gun and its
solenoids, may change from run to run); through the linacs' field map (`codes.hybrid`'s steps, each linac on or off per step, at its crest), the
linac solenoids' fields (hard-edged slices, the step's currents), zone 2's quads (the step's K1); a trim's kick, its
current [A] times its kick per ampere [T mm/A] (`TorchAffineTransform` scales on the inputs: the calibration), at its
centre, plus its steady steering (`steering`, fitted [T mm], in the twin's knob's units: what the beamline steers that
the model does not have, the earth's field, misaligned magnets or cavities, unlogged currents, as a constant kick at
each trim). No space charge: it does not move a centroid. Out: the centroid at the step's screen plus the screen's
offset (`offsets`, fitted) [mm].

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import numpy
import torch
from lume.model import LUMEModel
from lume_torch.variables import TorchNDVariable, TorchScalarVariable

from awa_twin_apps import pv_map
from awa_twin_apps.codes import beam, hybrid, state as code_state

# The handover the model starts at, and the beam's mean kinetic energy there [MeV]: the twin's at the 2026-11-19 state
# (2 nC, the gun solenoids calibrated, 2000 particles) with the gun at its default phase, 21.2 deg before its crest
# (8.688 at 1.5 past it; OPAL's 8.703).
HANDOVER = "after_solenoids"
HANDOVER_MEV = 8.316
# RF-Track's sign of an x kick: its correctors move the beam to -x for a positive strength_x and to +y for a positive
# strength_y, the convention the twin's kicks per ampere are in.
KICK_X_SIGN = -1.0
# The linacs' tracking step [m]: a centroid moves under 0.01 mm from `hybrid.LINAC_DZ`'s 1 mm, four times as fast.
LINAC_DZ = 0.005
# The screens a step may be on.
SCREENS = ("YAG1", "YAG2", "YAG3", "YAG4", "YAG5")
# The trims before YAG5 (the twin's correctors).
TRIMS = ("DT1", "DT2", "DT3", "DT4", "DT5", "DT6", "DT7", "DT8")
# The inputs: each trim's current [A] in x and y, each linac on (1) or off (0), the linac solenoids' currents [A],
# zone 2's quads' K1 [1/m^2], the step's screen's index in `SCREENS`, its run's index in the model's `runs`.
# (After `TRIMS`: it is built from it.)
INPUTS = (
    tuple(f"{n}_strength_{p}" for n in TRIMS for p in ("x", "y"))
    + tuple(f"L{i}_on" for i in range(1, 7))
    + ("SolL1_current", "SolL2_current", "SolL4_current")
    + tuple(f"DQ{i}_K1" for i in range(1, 8))
    + ("screen_index", "run_index")
)


class TrimModel(LUMEModel, torch.nn.Module):
    """See the module's docstring: inputs `INPUTS` (tensors (B,), a step each), out `screen_mu` (B, 2) [mm]."""

    def __init__(self, state=None, runs: tuple = ("all",)):
        torch.nn.Module.__init__(self)
        self.state = state or code_state.load()
        self.runs = tuple(runs)
        self.offsets = torch.nn.Parameter(torch.zeros(len(SCREENS), 2, dtype=torch.float64))
        self.launch = torch.nn.Parameter(torch.zeros(len(self.runs), 4, dtype=torch.float64))
        # each trim's steady kick [T mm] (x, y), added to its current's
        self.steering = torch.nn.Parameter(torch.zeros(len(TRIMS), 2, dtype=torch.float64))
        self._values = {}
        self._out = None
        self._lattice = _lattice(self.state)

    def reset(self):
        self._out = None

    @property
    def supported_variables(self):
        v = {n: TorchScalarVariable(name=n) for n in INPUTS}
        v["screen_mu"] = TorchNDVariable(name="screen_mu", shape=(2,), read_only=True, dtype=torch.float64)
        return v

    def _get(self, names):
        if self._out is None:
            self._out = self._track()
        return {"screen_mu": self._out}

    def _set(self, values):
        for k, x in values.items():
            self._values[k] = torch.as_tensor(x, dtype=torch.float64)
        self._out = None

    def _track(self):
        v = self._values
        n = len(v["screen_index"])
        g0 = HANDOVER_MEV / beam.M_E_MEV + 1
        l = self.launch[v["run_index"].long()] * 1e-3
        x, y = l[:, 0], l[:, 1]
        pz = torch.full((n,), float(numpy.sqrt(g0**2 - 1)), dtype=torch.float64)
        px, py = l[:, 2] * pz, l[:, 3] * pz
        t = torch.zeros(n, dtype=torch.float64)
        # each trim's kick in beta gamma: B L [T m] c / (m c^2 / e)
        u = 1e-3 * hybrid.C / (beam.M_E_MEV * 1e6)
        s = self.steering
        kicks = {
            k: (KICK_X_SIGN * (v[f"{k}_strength_x"] + s[i, 0]) * u, (v[f"{k}_strength_y"] + s[i, 1]) * u)
            for i, k in enumerate(TRIMS)
        }
        at = {}
        for kind, a, e, par in self._lattice:
            if kind == "kick":
                px, py = px + kicks[par][0], py + kicks[par][1]
            elif kind == "drift":
                x, y = x + px / pz * (e - a), y + py / pz * (e - a)
            elif kind == "screen":
                at[par] = torch.stack([x, y], dim=1) * 1e3
            elif kind == "linac":
                if par[1] == 0:
                    # the crest is for a particle entering at t = 0
                    t = torch.zeros_like(t)
                x, y, t, px, py, pz = _linac_step(x, y, t, px, py, pz, par, v[f"{par[0]}_on"])
            elif kind == "sol":
                x, y, px, py = _solenoid(x, y, px, py, pz, e - a, sum(b * v[f"{s}_current"] for s, b in par))
            else:
                x, px, y, py = _quad(x, px, y, py, pz, e - a, v[f"{par}_K1"])
        i = v["screen_index"].long()
        mu = torch.stack([at[s] for s in SCREENS])[i, torch.arange(n)]
        return mu + self.offsets[i]


def inputs(steps: list, runs: tuple = ("all",)) -> dict:
    """The model's inputs ({name: tensor (B,)}) of `steps` (`fitting.steps.load()`'s), their runs' indices in `runs`
    (a step's `run`; a step without one is the first run's)."""
    def _v(s, n):
        if n == "screen_index":
            return SCREENS.index(s["screen"])
        if n == "run_index":
            return runs.index(s["run"]) if "run" in s else 0
        if n.endswith("_on"):
            return 0.0 if s["knobs"].get(f"{n[:-3]}_P_actual", 1.0) == 0 else 1.0
        if "_strength_" in n:
            return s["trims_a"].get(n, 0.0)
        return s["knobs"].get(n, 0.0)

    return {n: torch.tensor([_v(s, n) for s in steps], dtype=torch.float64) for n in INPUTS}


def launch_kicks(wrapped) -> dict:
    """Each run's launch (`wrapped.model.launch`, at the handover) as the kicks [T mm] at DT1 and DT2 that put the beam
    where it does on every screen (least squares over YAG1-YAG5, x and y): what the twin, which starts at the cathode
    and has no launch, takes in their place. {run: {DT1_strength_x, DT1_strength_y, DT2_strength_x, DT2_strength_y}}.
    With no launch, no kick and no offset the centroids are 0, so each is the launch's or the kicks' alone."""
    m = wrapped.model
    knobs = ("DT1_strength_x", "DT1_strength_y", "DT2_strength_x", "DT2_strength_y")
    unit = model(m.state, per_a={n: 1.0 for n in INPUTS if "_strength_" in n}, runs=m.runs)
    k = {f"{n}_current": v for n, v in m.state["solenoids_a"].items()}
    k.update({f"{n}_P_actual": 0.0 for n in m.state["linacs_off"]})

    def _at(trims, run):
        return [{"knobs": k, "position_mm": (0, 0), "run": run, "screen": s, "trims_a": trims} for s in SCREENS]

    with torch.no_grad():
        unit.set(inputs([x for n in knobs for x in _at({n: 1.0}, m.runs[0])], m.runs))
        a = unit.get(["screen_mu"])["screen_mu"].numpy().reshape(len(knobs), -1).T
        unit.model.launch.copy_(m.launch.detach())
        unit.set(inputs([x for r in m.runs for x in _at({}, r)], m.runs))
        b = unit.get(["screen_mu"])["screen_mu"].numpy().reshape(len(m.runs), -1)
    return {r: dict(zip(knobs, (float(v) for v in numpy.linalg.lstsq(a, b[i], rcond=None)[0])))
            for i, r in enumerate(m.runs)}


def model(state: dict | None = None, per_a: dict | None = None, runs: tuple = ("all",)):
    """The `TrimModel` of `runs` (a launch each) wrapped with a `TorchAffineTransform` on each trim's current (its kick
    per ampere [T mm/A]: `per_a`'s, else `pv_map.TRIM_T_MM_PER_A`)."""
    from lume_applications.model_calibration import TorchAffineTransform, TorchModelWithTransforms

    p = per_a or {}
    return TorchModelWithTransforms(
        TrimModel(state, runs),
        {n: TorchAffineTransform(scale=p.get(n, pv_map.TRIM_T_MM_PER_A)) for n in INPUTS if "_strength_" in n},
    )


def parameters(wrapped) -> dict:
    """The calibration of `wrapped` (`model()`'s): {per_a {trim knob: T mm/A}, offsets_mm {screen: [x, y]}, launch
    {run: {x_mm, y_mm, xp_mrad, yp_mrad}}, steering_T_mm {trim knob: T mm}}."""
    m = wrapped.model
    return {
        "per_a": {n: float(t.scale.detach()) for n, t in wrapped.transforms.items()},
        "offsets_mm": {s: [float(v) for v in m.offsets[i].detach()] for i, s in enumerate(SCREENS)},
        "launch": {
            r: dict(zip(("x_mm", "y_mm", "xp_mrad", "yp_mrad"), (float(v) for v in m.launch[i].detach())))
            for i, r in enumerate(m.runs)
        },
        "steering_T_mm": {
            f"{t}_strength_{p}": float(m.steering[i, j].detach()) for i, t in enumerate(TRIMS) for j, p in enumerate(("x", "y"))
        },
    }


def _lattice(state: dict) -> list:
    """The centroid model's steps from the handover to YAG5, in order: (kind, z start, z end, parameter); kinds
    `drift`, `kick` (its trim), `screen` (its name), `linac` (its name, the step's index, the step, Ez, dEz/dz, its
    crest), `sol` ([(solenoid, Bz [T/A])]: its slice's field per ampere of each), `quad` (its name)."""
    from awa_twin_apps import layout

    z0 = float(state["handover_m"][HANDOVER])
    p = code_state.positions()
    el = layout.elements(code_state.TWIN_DIR)
    kicks = [("kick", e["z_m"] + e["width_m"] / 2, None, e["name"]) for e in el if e["name"] in TRIMS]
    screens = [("screen", e["z_m"], None, e["name"]) for e in el if e["name"] in SCREENS]
    quads = [("quad", e["z_m"], e["z_m"] + e["width_m"], e["name"]) for e in el
             if e["kind"] == "quadrupole" and e["name"] in {f"DQ{i}" for i in range(1, 8)}]
    dz, ez, dez = hybrid.linac_steps(LINAC_DZ)
    g0 = HANDOVER_MEV / beam.M_E_MEV + 1
    linacs, pz = [], float(numpy.sqrt(g0**2 - 1))
    for n in ("L1", "L2", "L3", "L4", "L5", "L6"):
        a = p[n] - hybrid.LINAC_L / 2
        c = hybrid.linac_crest(pz)
        linacs.append((n, a, c))
        pz = hybrid.linac_pz(pz, c) if n not in state["linacs_off"] else pz
    marks = sorted(kicks + screens, key=lambda x: x[1])
    out, z = [], z0

    def _to(a):
        nonlocal z
        while marks and marks[0][1] <= a:
            m = marks.pop(0)
            if m[1] > z:
                out.append(("drift", z, m[1], None))
                z = m[1]
            out.append(m)
        if a > z:
            out.append(("drift", z, a, None))
            z = a

    for n, a, c in linacs:
        for b, e, f in _sol_slices(z, a):
            _to(b)
            out.append(("sol", b, e, f))
            z = e
        for i in range(len(ez)):
            _to(a + i * dz)
            out.append(("linac", a + i * dz, a + (i + 1) * dz, (n, i, dz, ez[i], dez[i], c)))
            z = a + (i + 1) * dz
    for q in quads:
        _to(q[1])
        out.append(q)
        z = q[2]
    _to(max(e["z_m"] for e in el if e["name"] == "YAG5") + 1e-9)
    return out


def _linac_step(x, y, t, px, py, pz, par, on):
    """One step through a linac's map (`hybrid`'s half drift, kick, half drift), its field times `on` per step."""
    _, _, dz, ez, dez, crest = par
    x, y, t = hybrid.half_drift(x, y, t, px, py, pz, dz)
    px, py, pz = hybrid.linac_kick(x, y, px, py, pz, t, ez * on, dez * on, dz, crest)
    x, y, t = hybrid.half_drift(x, y, t, px, py, pz, dz)
    return x, y, t, px, py, pz


def _quad(x, px, y, py, pz, length, k1):
    """A thick quad of `k1` [1/m^2] at `hybrid.P_DESIGN_MEV`, scaled to the particle's momentum (x' = px / pz)."""
    k = k1 * hybrid.P_DESIGN_MEV / (pz * beam.M_E_MEV) + 1e-12

    def _plane(u, pu, kk):
        s = torch.sqrt(torch.abs(kk))
        up = pu / pz
        f = kk > 0
        c = torch.where(f, torch.cos(s * length), torch.cosh(s * length))
        sn = torch.where(f, torch.sin(s * length) / s, torch.sinh(s * length) / s)
        d = torch.where(f, -s * torch.sin(s * length), s * torch.sinh(s * length))
        return c * u + sn * up, (d * u + c * up) * pz

    x, px = _plane(x, px, k)
    y, py = _plane(y, py, -k)
    return x, px, y, py


def _sol_slices(z: float, a: float) -> list:
    """The linac solenoids' slices (`hybrid.SOL_DZ`) from `z` to `a` where their field is: [(start, end, [(solenoid,
    Bz [T/A])])]."""
    res = []
    while z < a - 1e-9:
        dz = min(hybrid.SOL_DZ, a - z)
        m = z + dz / 2
        b = [(n, float(numpy.interp(m, zz, bb, 0.0, 0.0))) for zz, bb, n in hybrid._maps()
             if n in ("SolL1", "SolL2", "SolL4")]
        b = [x for x in b if abs(x[1]) > 1e-10]
        if b:
            res.append((z, z + dz, b))
        z += dz
    return res


def _solenoid(x, y, px, py, pz, length, bz):
    """A hard-edged solenoid slice of `bz` [T] (per step) and `length` [m]: the rotation and focusing of its field on
    an electron (k = qB/2p, q < 0: it turns the other way from a positive particle)."""
    k = -bz / (2 * pz * beam.M_E_MEV * 1e6 / hybrid.C) + 1e-15
    c, s = torch.cos(k * length), torch.sin(k * length)
    xp, yp = px / pz, py / pz
    x1 = c * c * x + s * c / k * xp + s * c * y + s * s / k * yp
    xp1 = -k * s * c * x + c * c * xp - k * s * s * y + s * c * yp
    y1 = -s * c * x - s * s / k * xp + c * c * y + s * c / k * yp
    yp1 = k * s * s * x - s * c * xp - k * s * c * y + c * c * yp
    return x1, y1, xp1 * pz, yp1 * pz
