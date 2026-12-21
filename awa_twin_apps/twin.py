"""Run the AWA twin at a scan step's logged settings, and compare its YAG1 beam with the image.

The twin is the repository's copy of `lume-rftrack`'s `examples/awa-zone-twin` (`TWIN_DIR`, with the local changes
`lattices/README.md` lists). It is not an installed package, so `twin_dir()` finds its `twin/` directory and `Twin`
imports `zone_model` from there. A step's logged PVs are made the twin's knobs by `pv_map.settings()` (which device is which element and
how its reading converts); a step is run by setting those on the twin, which tracks zone 1, and taking the bunch at
the screen (`SCREEN`).

The twin's beam is its macroparticles' (x, y) at the screen [mm]; `render()` histograms them as
a camera image at the camera's pixel size, and `particle_stats()` and `image_stats()` give the
same quantities of the twin and of the measured image to compare.

The measured image to compare is the scan file's `processed_image` (see `scans.StepData`): the
beam alone, centered in its window, at the camera's pixel size. Its centroid is therefore the
window's center, not the beam's position on the screen, so only sizes and shapes are compared;
render the twin centered on its own centroid (`render(..., center_mm=)`).

Assumed, not verified: the image's columns are x and its rows y, with the same signs as the
twin's x and y.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import collections
import dataclasses
import pathlib
import sys
import threading

import numpy

from awa_twin_apps import hints, layout

# The radius [mm] of every element's circular aperture the twin is built with: wider than any of the machine's (not known;
# asked of AWA), so the twin never loses a beam the machine keeps. The generated source's own 15 mm loses a
# beam steered 20 mm, which the machine passes, and 25 mm (the YAGs' radius) lost zone 1's off-course beam before YAG5
# and EYG1.
APERTURE_MM = 60.0
# Scott's rule's factor for a histogram of 2-D normal data (`histogram_bin()`: 3.5 sigma N^(-1/4))
BIN_SCOTT = 3.5
# How far inside the tilted gun's entrance plane [mm] a particle of the cathode bunch starts (`_on_cathode()`): on the
# plane it may be taken to be outside the gun.
CATHODE_INSIDE_MM = 1e-6
# The cathode bunch's charge [pC], a knob that is not a variable of the twin: `Twin` builds the
# cathode bunch again at the charge asked for.
CHARGE_KNOB = "charge_pC"
# The EEX branch to EYG1 (`_eex()`), a knob that is not a variable of the twin: the momentum [MeV/c] EEX dipole 1 bends
# by its design angle, so its field (DPZ2001's current is not calibrated to one), and its nominal value (zone 2's
# design momentum, as its quads' K1 convert with)
EEX_KNOB = "EEX_D1_P_MeV"
EEX_P_MEV = 60.0
# The EEX branch's screen, run from the twin's beam at `EEX_FROM` (zone 2's YAG5, straight through) drifted back to
# EEX dipole 1's entrance. Its geometry is OPAL's (`awa-opal-lattices/awaDrive_Yag4toEEXend.in`): dipole 1's center
# 1.0858 m after DQ7's (14.3828 and 15.4686 m there and in awa_tools), so 4.052774 m after YAG4 in zone 2's frame (DQ7's
# center there is 2.966974 m, its edge 2.882773 plus half of 0.168402); a rectangular bend of -20 deg, 0.3 m long with
# a 50 mm gap, its entrance face normal to the beam (OPAL's E1 = 0); EYG1 1.15 m after its center along the bent leg
# (OPAL leaves the EYG screens out: the older Impact-T EEX files' position, assumed unchanged). Between the dipole and
# YAG5 the straight line has only DT12 (4.732174 m after YAG4), whose kick is taken back out.
EEX_SCREEN = "EYG1"
EEX_FROM = "YAG5"
EEX_ANGLE_RAD = -0.3490658503988659
EEX_D1_LENGTH_M = 0.3
EEX_D1_HGAP_M = 0.025
EEX_D1_FINT = 0.5
EEX_YAG5_TO_D1_M = 5.068774 - (4.052774 - 0.15)
EEX_YAG5_TO_DT12_M = 5.068774 - 4.732174
EEX_D1_TO_SCREEN_M = 1.15 - 0.15
# The twin's gun phase [deg, `Gun_phid`: from its autophased crest] where the beam's charge starts, as AWA's gun phase
# scan finds its zero crossing: no charge at -49, 18 pC at -48, half at -45, all at -43 (2 nC, the 2026-11-19 gun
# solenoids, RF-Track 2.7.3). The gun runs `hints.gun_from_zero_crossing_deg()` past it (the knob's nominal value),
# 50 deg, AWA's rule, 1.5 past the crest: the beam's energy at 0.55 m 8.69 MeV. The charge ends at about 74 (half), a
# window as wide as AWA's scan's (`hints.yaml` `gun_phase`). OPAL's edge is within
# about 2 deg (all the charge at -44, 77% at -46), so the codes share the lag (`lattices/state_2026-11-19.yaml`).
GUN_ZERO_CROSSING_DEG = -48.5
# The gun's tilt about the cathode (its entrance): pitch and yaw [mrad], rotations about x and y. Zone 1 is built again
# when it changes (`zone_model.build_chain()`'s `gun_tilt`: a Volume places an element once).
GUN_TILT_KNOBS = ("gun_pitch_mrad", "gun_yaw_mrad")
# The laser's offset on the cathode, x and y [mm]: the cathode bunch, the generator's or a cathode file's, is moved by it.
LASER_OFFSET_KNOBS = ("laser_x_mm", "laser_y_mm")
# The laser spot's shape on the cathode (`_shaped()`, before the offset): the cathode bunch, the generator's or a cathode
# file's, stretched about its center in x and y, and thinned on one side: `laser_thin` of a round spot's particles taken
# from the side toward `laser_thin_deg` (from +x toward +y), more toward its edge. Nominal: `hints.laser_spot()`.
LASER_SHAPE_KNOBS = ("laser_scale_x", "laser_scale_y", "laser_thin", "laser_thin_deg")
# A thinned particle is moved onto a kept one at this seed (the same bunch for the same settings), jittered by the spot's
# radius over the root of the macroparticles (about their spacing: closer, two born on one point space charge may push
# one back behind the cathode, lost)
LASER_THIN_SEED = 3
# The cathode bunch's generator settings a viewer may set besides the charge, knobs that are not variables of the twin
# (`Twin` builds the bunch again with them, as for `CHARGE_KNOB`): knob -> (the source's `BUNCH` settings it sets, the
# knob's unit in theirs). The laser spot is RF-Track's round radial disk (`dist_x` 'r'), so one rms sets both planes;
# the pulse is a plateau (`dist_z`), `lt` its length and `rt` its rise; the photons' energy less the work function is
# the electrons' excess energy at emission (the intrinsic emittance). A cathode file (`cathode`) has its own spot and
# pulse: only the charge applies to it.
SOURCE_KNOBS = {
    "laser_sigma_mm": (("sig_x", "sig_y"), 1.0),
    "laser_length_ps": (("lt",), 1e-3),
    "laser_rise_ps": (("rt",), 1e-3),
    "work_function_eV": (("phi_eff",), 1.0),
}
# The knobs a viewer may set, in beam order: name -> (label, unit, note). They are the twin's
# variables, `CHARGE_KNOB`, `SOURCE_KNOBS`, `LASER_SHAPE_KNOBS`, `LASER_OFFSET_KNOBS` and `GUN_TILT_KNOBS`. Only the elements upstream of a screen can change its beam (`Twin.positions()`). A cavity's `P_actual` is relative (1 is the power of its field map) and its
# `phid` is from the autophased phase.
KNOBS = {
    CHARGE_KNOB: ("Charge", "pC", "of the cathode bunch; the logged ICT's"),
    "laser_sigma_mm": (
        "Laser spot rms",
        "mm",
        "the cathode's round disk, its radius twice this (fitted)",
    ),
    "laser_scale_x": (
        "Laser spot x scale",
        "",
        "the spot stretched in x about its center (1: round)",
    ),
    "laser_scale_y": (
        "Laser spot y scale",
        "",
        "the spot stretched in y about its center (1: round)",
    ),
    "laser_thin": (
        "Laser spot thinned",
        "",
        "the fraction taken from one side, more at its edge (0: round)",
    ),
    "laser_thin_deg": (
        "Laser spot thinned toward",
        "deg",
        "the thinned side's direction, from +x toward +y",
    ),
    "laser_x_mm": (
        "Laser offset x",
        "mm",
        "the spot's center on the cathode (the trims' calibration's, per run)",
    ),
    "laser_y_mm": (
        "Laser offset y",
        "mm",
        "the spot's center on the cathode (the trims' calibration's, per run)",
    ),
    "laser_length_ps": ("Laser pulse length", "ps", "the plateau's"),
    "laser_rise_ps": ("Laser pulse rise", "ps", "the plateau's rise and fall"),
    "work_function_eV": (
        "Cathode work function",
        "eV",
        "the photons' energy less it is the excess energy at emission",
    ),
    "SolBF_current": ("SolBF current", "A", ""),
    "Gun_P_actual": ("Gun power", "W", "relative: 1 is the field map's power"),
    "Gun_phid": (
        "Gun phase",
        "deg",
        "from the autophased crest; nominal 50 past the zero crossing (AWA's rule)",
    ),
    "gun_pitch_mrad": (
        "Gun pitch",
        "mrad",
        "its tilt about x, about the cathode (the trims' calibration's)",
    ),
    "gun_yaw_mrad": (
        "Gun yaw",
        "mrad",
        "its tilt about y, about the cathode (the trims' calibration's)",
    ),
    "SolM_current": ("SolM current", "A", ""),
    "L1_P_actual": ("L1 power", "W", "relative: 1 is the field map's power"),
    "L1_phid": ("L1 phase", "deg", "from the autophased phase"),
    "DT1_strength_x": ("DT1 kick x", "T*mm", ""),
    "DT1_strength_y": ("DT1 kick y", "T*mm", ""),
    "SolL1_current": ("SolL1 current", "A", ""),
    "DT2_strength_x": ("DT2 kick x", "T*mm", ""),
    "DT2_strength_y": ("DT2 kick y", "T*mm", ""),
    "L2_P_actual": (
        "L2 power",
        "W",
        "relative: 1 is the field map's power",
    ),
    "L2_phid": ("L2 phase", "deg", "from the autophased phase"),
    "SolL2_current": ("SolL2 current", "A", ""),
    "DT3_strength_x": ("DT3 kick x", "T*mm", ""),
    "DT3_strength_y": ("DT3 kick y", "T*mm", ""),
    "L3_P_actual": (
        "L3 power",
        "W",
        "relative: 1 is the field map's power",
    ),
    "SolL4_current": ("SolL4 current", "A", ""),
    "DT4_strength_x": ("DT4 kick x", "T*mm", ""),
    "DT4_strength_y": ("DT4 kick y", "T*mm", ""),
    "L4_P_actual": (
        "L4 power",
        "W",
        "relative: 1 is the field map's power",
    ),
    "DT5_strength_x": ("DT5 kick x", "T*mm", ""),
    "DT5_strength_y": ("DT5 kick y", "T*mm", ""),
    "L5_P_actual": (
        "L5 power",
        "W",
        "relative: 1 is the field map's power",
    ),
    "DT6_strength_x": ("DT6 kick x", "T*mm", ""),
    "DT6_strength_y": ("DT6 kick y", "T*mm", ""),
    "L6_P_actual": (
        "L6 power",
        "W",
        "relative: 1 is the field map's power",
    ),
    "DT7_strength_x": ("DT7 kick x", "T*mm", ""),
    "DT7_strength_y": ("DT7 kick y", "T*mm", ""),
    "DT8_strength_x": ("DT8 kick x", "T*mm", "zone 2"),
    "DT8_strength_y": ("DT8 kick y", "T*mm", "zone 2"),
    "DQ1_K1": ("DQ1 K1", "1/m^2", "zone 2"),
    "DQ2_K1": ("DQ2 K1", "1/m^2", "zone 2"),
    "DQ3_K1": ("DQ3 K1", "1/m^2", "zone 2"),
    "DT9_strength_x": ("DT9 kick x", "T*mm", "zone 2"),
    "DT9_strength_y": ("DT9 kick y", "T*mm", "zone 2"),
    "DT10_strength_x": ("DT10 kick x", "T*mm", "zone 2"),
    "DT10_strength_y": ("DT10 kick y", "T*mm", "zone 2"),
    "DQ4_K1": ("DQ4 K1", "1/m^2", "zone 2"),
    "DQ5_K1": ("DQ5 K1", "1/m^2", "zone 2"),
    "DQ6_K1": ("DQ6 K1", "1/m^2", "zone 2"),
    "DQ7_K1": ("DQ7 K1", "1/m^2", "zone 2"),
    "DT12_strength_x": ("DT12 kick x", "T*mm", "zone 2"),
    "DT12_strength_y": ("DT12 kick y", "T*mm", "zone 2"),
    "DQ8_K1": ("DQ8 K1", "1/m^2", "zone 2"),
    "DQ9_K1": ("DQ9 K1", "1/m^2", "zone 2"),
    "ET2_strength_x": ("ET2 kick x", "T*mm", "zone 2"),
    "ET2_strength_y": ("ET2 kick y", "T*mm", "zone 2"),
    "DQ10_K1": ("DQ10 K1", "1/m^2", "zone 2"),
    EEX_KNOB: (
        "EEX dipole momentum",
        "MeV/c",
        "the momentum EEX dipole 1 (DPZ2001) bends by 20 deg: its field, not calibrated from its current; EYG1 only",
    ),
}
# Simulated steps kept; the oldest are dropped past it.
MAX_CACHE = 500
# how far past a zone 1 screen its run is tracked [m] (`Twin.run()`: it stops there, not at the zone's end)
PAST_SCREEN_M = 0.05
# The twin's screen the camera looks at.
SCREEN = "YAG1"
# The twin's `twin/` directory: the repository's copy (lattices/README.md), the default of every program.
TWIN_DIR = pathlib.Path(__file__).resolve().parents[1] / "lattices" / "rftrack" / "twin"
# `image_stats()` measures the beam inside this many rms sizes of its centroid.
WINDOW = 4.0
# The fraction of the peak above which pixels give `image_stats()` its first guess of the beam.
_FIRST_GUESS = 0.05
# The times `image_stats()` refines the beam's window.
_ITERATIONS = 3
# The synoptic's kind of each RF-Track class the twin draws; others (drifts, ...) are not drawn.
# RF-Track's space-charge engine and thread count are the process's (`rft.cvar.SC_engine`, `number_of_threads`): a
# `Twin` installs its own before it tracks, one `Twin` at a time
_RFTRACK = threading.Lock()
_KINDS = {
    "Corrector": "corrector",
    "Quadrupole": "quadrupole",
    "RF_FieldMap": "cavity",
    "RF_FieldMap_1d": "cavity",
    "RF_FieldMap_2d": "cavity",
    "RF_FieldMap_CINT": "cavity",
    "Screen": "screen",
    "Static_Magnetic_FieldMap_1d": "solenoid",
}
# The drawn width [m] of a cavity, solenoid or screen (a field map's length includes its fringe
# field: `Twin.elements()` draws the twin's own at its field's extent); every other kind is drawn at the element's
# length.
_WIDTHS = {"cavity": 0.3, "screen": 0.05, "solenoid": 0.15}


@dataclasses.dataclass(frozen=True)
class Beam:
    """The twin's beam at the screen: the macroparticles' positions [mm] and total charge [pC]."""

    x_mm: numpy.ndarray
    y_mm: numpy.ndarray
    charge_pc: float


class Twin:
    """AWA zone 1 chained into zone 2, built once and run step by step, one run at a time.

    Zone 1 (the photoinjector and booster, with space charge) is tens of seconds a run and zone 2
    (the transport line: drifts, correctors, quads; no dipole) a fraction of a second, so a run that
    changes only zone 2's knobs, with zone 1's as in the one before, tracks only zone 2.

    Args:
        path (str): the twin's `twin/` directory (see `twin_dir()`)
        n_particles (int): macroparticles the twin tracks
        threads (int): RF-Track's threads for this twin's tracks, at most its maximum; default the twin's (a few hundred
            macroparticles track fastest on about 4, 2000 with a fine space-charge grid on about 12)
        aperture_mm (float): the radius [mm] of every element's circular aperture, default
            `APERTURE_MM`; None keeps the generated sources' own, 15 mm
        space_charge (dict): zone 1's space charge, over its source's `SETTINGS.space_charge` (`grid`, `dt_mm`, ...:
            lume-rftrack's `apply_space_charge()`), e.g. a coarser one for a quick look; None keeps the source's
        cathode (str): a cathode file (`laser.write()`'s): its first `n_particles` are the cathode bunch, in place of
            the source's generator's, at each run's charge; None, the generator's
        misalignments (dict): elements moved and rotated from their places, {element name: {dx_mm, dy_mm, dz_mm,
            roll_mrad, pitch_mrad, yaw_mrad}} (`zone_model.MISALIGNMENT_KEYS`, any left out 0; zone 1's rotated about
            their entrance, zone 2's as RF-Track's Lattice does), e.g. a magnet's error the fits should find; not the
            gun (its tilt and the laser's offset are knobs). None, none
        field_maps_3d (str): a directory of 3D field maps (utils/field_maps_3d.py's): the gun built from AWA's 3D map
            (`zone_model.build_chain()`'s); None, from the 1D map

    Raises:
        KeyError: a misaligned element the twin does not have, or a key not in `zone_model.MISALIGNMENT_KEYS`
        ValueError: `cathode` has fewer than `n_particles`, or the gun misaligned
    """

    def __init__(
        self,
        path=None,
        n_particles=2000,
        threads=None,
        aperture_mm=APERTURE_MM,
        space_charge=None,
        cathode=None,
        misalignments=None,
        field_maps_3d=None,
    ):
        self.field_maps_3d = None if field_maps_3d is None else str(field_maps_3d)
        self.n_particles = n_particles
        self.misalignments = {k: dict(v) for k, v in (misalignments or {}).items()}
        self._aperture_mm = aperture_mm
        self._space_charge_arg = space_charge
        self._lock = threading.Lock()
        self._cache = collections.OrderedDict()
        self._path = twin_dir(path)
        self._positions = None
        sys.path.insert(0, str(self._path))
        import zone_model

        self._zone_model = zone_model
        self.threads = threads
        with _RFTRACK:
            self._build((0.0, 0.0))
        # the cathode bunch's source, to build it again at another charge
        self._source = zone_model._load_generated_module("zone1_source")
        self._source.BUNCH.np = n_particles
        # the source settings the initial bunch was built with (`_source_values()`; None: built again next run): the
        # generator's, not shaped (`_shaped()`)
        self._source_set = self._source_values(
            {
                CHARGE_KNOB: self._source.BUNCH.q_total_nc * 1000.0,
                **self._source_defaults(),
                **dict(zip(LASER_SHAPE_KNOBS, (1.0, 1.0, 0.0, 0.0))),
            }
        )
        self._cathode = None
        if cathode is not None:
            from awa_twin_apps import laser

            self._cathode = laser.load(cathode)
            if len(self._cathode) < n_particles:
                raise ValueError(
                    f"cathode {cathode} has {len(self._cathode)} macroparticles, fewer than {n_particles}"
                )
            self._zone1.simulator.initial_bunch = self._bunch(self._source_set)
        # the nominal value of each knob, which every run starts from (the gun at AWA's operating phase)
        s = {
            CHARGE_KNOB: self._source.BUNCH.q_total_nc * 1000.0,
            **self._source_defaults(),
            **{k: 0.0 for k in GUN_TILT_KNOBS},
        }
        self._defaults = {
            k: (
                s[k]
                if k in s
                else (
                    EEX_P_MEV
                    if k == EEX_KNOB
                    else (
                        GUN_ZERO_CROSSING_DEG + hints.gun_from_zero_crossing_deg()
                        if k == "Gun_phid"
                        else float(self._chain.supported_variables[k].default_value)
                    )
                )
            )
            for k in KNOBS
        }
        self._screens = [
            n
            for z in (self._zone1, self._zone2)
            for n in zone_model.screen_names(z.simulator.beamline)
        ] + [EEX_SCREEN]
        # what zone 1 was last set to, and how far it was tracked, to leave it be when only zone 2's knobs change
        self._zone1_set = None
        # zone 1's screens, and where its tracking ends when the beam is wanted beyond them (`_track()`)
        self._zone1_screens = zone_model.screen_names(self._zone1.simulator.beamline)
        self._zone1_end = float(self._source.SETTINGS.tracking_range_m[1])
        # called (no arguments) as a run starts tracking, after any rebuild of zone 1 or its bunch (`_track()`): a
        # worker marks its log there (`twin_process`), so RF-Track's progress from the build is not the run's
        self.on_track = None

    def defaults(self) -> dict:
        """The nominal value of each of `KNOBS`, as built: {variable: value}."""
        return dict(self._defaults)

    def elements(self) -> list:
        """The drawn elements of both zones' beamlines (see `elements()`), in order of position: zone 2's (a Lattice,
        whose elements are not placed) at their positions from the cathode (`positions()`), and a field map (a cavity,
        a solenoid) where its field is, as `layout.elements()` places it (RF-Track's placement is its file's start,
        0.3-0.75 m before its field)."""
        p = self.positions()
        f = {
            e["name"]: e
            for e in layout.elements(self._path)
            if e["kind"] in ("cavity", "solenoid")
        }
        two = [
            {**e, "z_m": p[e["name"]]}
            for e in elements(self._zone2.simulator.beamline)
            if e["name"] in p
        ]
        one = [
            (
                {**e, "z_m": f[e["name"]]["z_m"], "width_m": f[e["name"]]["width_m"]}
                if e["name"] in f
                else e
            )
            for e in elements(self._zone1.simulator.beamline)
        ]
        return sorted(one + two, key=lambda x: x["z_m"])

    def handover(self, values: dict, z_m: float) -> tuple:
        """(the beam at `z_m` [m] from the cathode as `codes.beam.Particles`: each macroparticle's x, y [m], momenta
        [beta gamma] and time behind the mean [s] at that plane, its charge [pC]) with the twin's variables at `values`
        (as `run()`): zone 1 tracked to there, for another code to carry on (`codes.hybrid.carry()`). Not cached; the
        next run tracks zone 1 again.

        Raises:
            KeyError: a variable that is not in `KNOBS`
        """
        import RF_Track as rft

        from awa_twin_apps import laser
        from awa_twin_apps.codes import beam as code_beam

        unknown = set(values) - set(KNOBS)
        if unknown:
            raise KeyError(f"not a knob: {sorted(unknown)}")
        full = {**self._defaults, **{k: float(v) for k, v in values.items()}}
        one = {k: v for k, v in full.items() if k in self._zone1.supported_variables}
        with self._lock, _RFTRACK:
            rft.cvar.SC_engine = self._sc_engine
            rft.cvar.number_of_threads = self.threads
            self._set_gun(full)
            self._set_source(full)
            self._zone1.simulator.beamline.set_s1(z_m)
            self._zone1.set(one)
            self._zone1_set = None
            b = self._zone1.simulator.tracked_bunch
            m = numpy.asarray(b.get_phase_space("%X %Px %Y %Py %Z %Pz")).reshape(-1, 6)
            q = abs(b.get_total_charge()) / rft.nC * 1000.0
        mass = code_beam.M_E_MEV
        bg = numpy.sqrt(m[:, 1] ** 2 + m[:, 3] ** 2 + m[:, 5] ** 2) / mass
        beta = (bg / numpy.sqrt(1 + bg**2)).mean()
        # RF-Track's bunch is at one time, each particle at its own z [mm]: a particle ahead crosses the plane earlier
        t = -(m[:, 4] - m[:, 4].mean()) / 1e3 / (beta * laser.C)
        p = code_beam.Particles(
            m[:, 0] / 1e3,
            m[:, 2] / 1e3,
            m[:, 1] / mass,
            m[:, 3] / mass,
            m[:, 5] / mass,
            t,
        )
        return p, q

    def positions(self) -> dict:
        """The position [m] from the cathode of each element of both zones, by name (`layout.elements()`)."""
        if self._positions is None:
            self._positions = {e["name"]: e["z_m"] for e in layout.elements(self._path)}
        return dict(self._positions)

    def run(self, values: dict, screen: str = SCREEN) -> Beam:
        """The beam at `screen` (a screen of the twin, `screens()`; it has no macroparticles if the
        beam was lost before it) with the twin's variables at `values` ({variable: value}, of
        `KNOBS`, e.g. from `settings()`) and every other knob at its nominal value, so a run does not
        depend on the ones before it. The twin is tracked only as far as `screen` (a zone 1 screen's run stops just
        past it, `PAST_SCREEN_M`, and leaves zone 2 be). Cached by values and how far it tracked: a nearer screen
        comes from the cache, a farther one tracks again.

        Raises:
            KeyError: a variable that is not in `KNOBS`, or a screen that is not the twin's
        """
        if screen not in self._screens:
            raise KeyError(f"not a screen of the twin: {screen}")
        full = {**self._defaults, **{k: float(v) for k, v in values.items()}}
        unknown = set(values) - set(KNOBS)
        if unknown:
            raise KeyError(f"not a knob: {sorted(unknown)}")
        k = tuple(sorted((n, round(v, 6)) for n, v in full.items()))
        i = self._screens.index(screen)
        with self._lock:
            c = self._cache.get(k)
            if c is not None and c[1] >= i:
                self._cache.move_to_end(k)
                return c[0][i]
            self._cache[k] = self._track(full, screen)
            self._cache.move_to_end(k)
            while len(self._cache) > MAX_CACHE:
                self._cache.popitem(last=False)
            return self._cache[k][0][i]

    def screens(self) -> list:
        """The names of the twin's screens, in beam order."""
        return list(self._screens)

    def set_cathode(self, particles) -> None:
        """Make `particles` (a cathode `ParticleGroup`: `laser.load()`'s, `laser.twin_particles()`'s) the cathode bunch
        of the runs from now on, its first `n_particles` at each run's charge, and forget the runs before (a fit that
        changes the laser spot).

        Raises:
            ValueError: `particles` has fewer than `n_particles`
        """
        if len(particles) < self.n_particles:
            raise ValueError(
                f"a cathode of {len(particles)} macroparticles, fewer than {self.n_particles}"
            )
        with self._lock:
            self._cathode = particles
            # the next run builds the bunch again (`_set_source()`), and tracks zone 1 again
            self._source_set = None
            self._zone1_set = None
            self._cache.clear()

    def track_plan(self, screen: str) -> dict:
        """How far a run to `screen` tracks (`_track()`): {zone1_end_m: where zone 1's tracking stops, from the cathode
        (`PAST_SCREEN_M` past a zone 1 screen, else the zone's end), zone2: whether zone 2 is tracked after it}.
        """
        n = screen in self._zone1_screens
        return {
            "zone1_end_m": (
                self.positions()[screen] + PAST_SCREEN_M if n else self._zone1_end
            ),
            "zone2": not n,
        }

    def _beams(self, zone2: bool = True, full: dict | None = None) -> list:
        """The beams at the screens of zone 1 and, if `zone2`, of zone 2 (else it was not tracked,
        and its screens have no macroparticles), and at the EEX branch's (`_eex()`, with the knobs `full`).
        """
        import RF_Track as rft

        res, start = [], None
        for z in (self._zone1, self._zone2):
            for n, b in zip(
                self._zone_model.screen_names(z.simulator.beamline),
                z.simulator.beamline.get_bunch_at_screens(),
            ):
                if z is self._zone2 and not zone2:
                    res.append(Beam(numpy.empty(0), numpy.empty(0), 0.0))
                    continue
                if n == EEX_FROM:
                    start = b
                xy = b.get_phase_space(
                    "%X %Y" if isinstance(b, rft.Bunch6dT) else "%x %y"
                )
                xy = numpy.asarray(xy).reshape(-1, 2)
                res.append(
                    Beam(
                        x_mm=numpy.array(xy[:, 0]),
                        y_mm=numpy.array(xy[:, 1]),
                        charge_pc=abs(b.get_total_charge()) / rft.nC * 1000.0,
                    )
                )
        f = full or self._defaults
        res.append(
            Beam(numpy.empty(0), numpy.empty(0), 0.0)
            if start is None or not start.get_ngood()
            else _eex(
                start,
                f.get("DT12_strength_x", 0.0),
                f.get("DT12_strength_y", 0.0),
                f.get(EEX_KNOB, EEX_P_MEV),
            )
        )
        return res

    def _build(self, gun_tilt: tuple) -> None:
        """Build the chain (`zone_model.build_chain()`) with the gun tilted by `gun_tilt` (pitch, yaw [mrad]), its space
        charge, apertures, misalignments and field maps this twin's. The caller holds `_RFTRACK`.
        """
        import RF_Track as rft

        self._chain = self._zone_model.build_chain(
            self.n_particles,
            self.threads,
            gun_tilt,
            self.misalignments,
            self.field_maps_3d,
        )
        self._zone1, self._zone2 = self._chain.lume_model_instances
        self._gun_tilt = tuple(gun_tilt)
        # the source's space charge, or `space_charge` over it: the engine this twin tracks with (`_track()`)
        self.space_charge = dict(
            self._zone_model._load_generated_module(
                "zone1_source"
            ).SETTINGS.space_charge
        )
        if self._space_charge_arg:
            import lume_rftrack.utils

            self.space_charge.update(self._space_charge_arg)
            lume_rftrack.utils.apply_space_charge(
                self._zone1.simulator.beamline, self.space_charge
            )
        self._sc_engine = rft.cvar.SC_engine
        # `build_chain()` set it, capped at RF-Track's maximum
        self.threads = int(rft.cvar.number_of_threads)
        if self._aperture_mm is None:
            return
        for z in (self._zone1, self._zone2):
            bl = z.simulator.beamline
            for i in range(bl.size()):
                bl[i].set_aperture(
                    self._aperture_mm / 1000.0, self._aperture_mm / 1000.0, "circular"
                )

    def _bunch(self, source: tuple):
        """The cathode bunch of `source` (`_source_values()`): the cathode file's (`cathode`) first `n_particles` at its
        charge, else the source's generator's with its settings, at its seed; shaped (`LASER_SHAPE_KNOBS`,
        `_shaped()`), moved by the laser's offset (`LASER_OFFSET_KNOBS`), and onto the tilted gun's cathode
        (`_on_cathode()`).

        Raises:
            ValueError: a work function not below the photons' energy (no emission)
        """
        import RF_Track as rft

        v = dict(source)
        if self._cathode is not None:
            from awa_twin_apps import laser

            b = laser.rftrack_bunch(
                self._cathode, v[CHARGE_KNOB] / 1000.0, self.n_particles
            )
        else:
            g = self._source.BUNCH
            if v["work_function_eV"] >= g.e_photon:
                raise ValueError(
                    f"a work function of {v['work_function_eV']} eV emits nothing: the photons' is {g.e_photon}"
                )
            g.q_total_nc = v[CHARGE_KNOB] / 1000.0
            for k, (names, unit) in SOURCE_KNOBS.items():
                for n in names:
                    g[n] = v[k] * unit
            rft.rng_set_seed(g.random_seed)
            b = self._source.build_bunch()
        return _on_cathode(
            _offset(
                _shaped(b, *(v[k] for k in LASER_SHAPE_KNOBS)),
                *(v[k] for k in LASER_OFFSET_KNOBS),
            ),
            *self._gun_tilt,
        )

    def _set_gun(self, full: dict) -> None:
        """Build the chain again with `full`'s gun tilt (`GUN_TILT_KNOBS`), unless it has it already: the cathode bunch
        is built again and zone 1 tracked again next. The caller holds `_RFTRACK`."""
        t = tuple(float(full[k]) for k in GUN_TILT_KNOBS)
        if t == self._gun_tilt:
            return
        self._build(t)
        self._source_set = None
        self._zone1_set = None

    def _set_source(self, full: dict) -> None:
        """Make zone 1's initial bunch the cathode bunch of `full`'s charge and source settings, the same seed, unless
        it has it already. The twin tracks it next."""
        s = self._source_values(full)
        if s == self._source_set:
            return
        self._zone1.simulator.initial_bunch = self._bunch(s)
        self._source_set = s

    def _source_defaults(self) -> dict:
        """The nominal value of each of `SOURCE_KNOBS`, the source's `BUNCH`'s in the knob's unit, of
        `LASER_SHAPE_KNOBS`, the hints' (`hints.laser_spot()`), and of `LASER_OFFSET_KNOBS`, 0.
        """
        h = hints.laser_spot()
        return {
            **{
                k: float(self._source.BUNCH[n[0]]) / u
                for k, (n, u) in SOURCE_KNOBS.items()
            },
            # POSIT: each of LASER_SHAPE_KNOBS is "laser_" and the hints' name
            **{k: h[k[len("laser_") :]] for k in LASER_SHAPE_KNOBS},
            **{k: 0.0 for k in LASER_OFFSET_KNOBS},
        }

    def _source_values(self, full: dict) -> tuple:
        """The cathode bunch's settings in `full` (the charge, `SOURCE_KNOBS`, `LASER_SHAPE_KNOBS` and
        `LASER_OFFSET_KNOBS`), rounded, sorted: a key for the bunch built."""
        return tuple(
            sorted(
                (k, round(float(full[k]), 9))
                for k in (
                    CHARGE_KNOB,
                    *SOURCE_KNOBS,
                    *LASER_SHAPE_KNOBS,
                    *LASER_OFFSET_KNOBS,
                )
            )
        )

    def _track(self, full: dict, screen: str) -> tuple:
        """(the beams at the screens, the index of the farthest one tracked) with every knob at `full`, tracked as far
        as `screen`: to a zone 1 screen, zone 1 only, stopped `PAST_SCREEN_M` past it (the screens after it, and zone
        2's, have no macroparticles); else zone 1 to its end, tracked again only if its knobs, the charge or its end
        changed, and zone 2 always (every one of its knobs is set, so nothing carries over).

        A beam lost entirely before the end of a zone cannot be handed on, and the chain raises
        `ValueError` where it converts the empty bunch: the screens hold what reached them, and
        zone 2's have no macroparticles if zone 1's beam was lost."""
        one = {k: v for k, v in full.items() if k in self._zone1.supported_variables}
        two = {k: v for k, v in full.items() if k in self._zone2.supported_variables}
        p = self.track_plan(screen)
        near = not p["zone2"]
        end = p["zone1_end_m"]
        z = (self._source_values(full), tuple(sorted(one.items())), end)
        import RF_Track as rft

        with _RFTRACK:
            rft.cvar.SC_engine = self._sc_engine
            rft.cvar.number_of_threads = self.threads
            self._set_gun(full)
            self._set_source(full)
            self._zone1.simulator.beamline.set_s1(end)
            if self.on_track:
                self.on_track()
            try:
                if near:
                    if z != self._zone1_set:
                        self._zone1.set(one)
                elif z != self._zone1_set:
                    self._chain.set({**one, **two})
                else:
                    self._chain.set(two)
            except ValueError:
                pass
            self._zone1_set = z
            if near:
                return self._beams(False, full), self._screens.index(screen)
            return self._beams(_tracked(self._zone1), full), len(self._screens) - 1


def elements(beamline) -> list:
    """The elements of `beamline` (a Volume) to draw, in order of position: `{name, kind, z_m,
    width_m}`, the kind being `corrector`, `quadrupole`, `cavity`, `screen` or `solenoid`. An
    element is at its absolute z, its Volume placement; unnamed elements and drifts are left out.
    """
    res = []
    for i in range(beamline.size()):
        e = beamline[i]
        k = _KINDS.get(type(e).__name__)
        if k is None or not e.get_name():
            continue
        res.append(
            {
                "name": e.get_name(),
                "kind": k,
                "z_m": float(e.get_offsets().get_origin().flatten()[2]) / 1000.0,
                "width_m": _WIDTHS.get(k) or float(e.get_length()),
            }
        )
    return sorted(res, key=lambda x: x["z_m"])


def eex_geometry(positions: dict) -> dict:
    """Where the EEX branch is (`_eex()`'s geometry) for a drawing: `{dipole: {name, z_m, width_m}, angle_deg, screen:
    {name, along_m}}`, the dipole's centre from zone 1's YAG4 (`positions`, `Twin.positions()`), the screen's distance
    along the bent leg from the dipole's centre."""
    return {
        "dipole": {
            "name": "EEX D1",
            "z_m": positions["YAG4"] + 4.052774,
            "width_m": EEX_D1_LENGTH_M,
        },
        "angle_deg": float(numpy.degrees(EEX_ANGLE_RAD)),
        "screen": {
            "name": EEX_SCREEN,
            "along_m": EEX_D1_TO_SCREEN_M + EEX_D1_LENGTH_M / 2,
        },
    }


def histogram_bin(beam: Beam, pixel_mm: float, most: int) -> int:
    """How many pixels (`pixel_mm`) a side of a bin of `beam`'s histogram is: `most`, but no more than Scott's rule for
    a histogram of 2-D normal data, `BIN_SCOTT` sigma N^(-1/4) (the beam's smaller rms, its macroparticles), at least 1:
    on a camera's pixels a few hundred macroparticles are speckle, and Scott's bins alone are coarse (the twin viewer's
    image, the virtual accelerator's frames)."""
    n = beam.x_mm.size
    if n < 2:
        return 1
    s = min(float(beam.x_mm.std()), float(beam.y_mm.std()))
    return max(1, min(most, int(round(BIN_SCOTT * s * n**-0.25 / pixel_mm))))


def image_stats(image: numpy.ndarray, pixel_mm: float, window=WINDOW) -> dict:
    """The centroid and rms size [mm] of the beam in `image`, a (rows, columns) camera image, and
    its counts.

    The moments are taken inside `window` rms sizes of the centroid, less a baseline that is the
    median of the pixels outside it, so the noise floor and any offset stay out of the sizes
    without cutting the beam's tails. The window starts from the pixels above 5% of the peak and is
    refined three times. The centroid is from the image center (x to the columns, y to the rows);
    `counts` are the baseline-subtracted counts in the window. An image with no beam (nothing above its median, or no
    counts left in the window) has no centroid or size: they are None, and `counts` 0.
    """
    im = numpy.asarray(image, dtype=numpy.float64)
    first = numpy.clip(im - numpy.median(im), 0.0, None)
    c = _moments(numpy.where(first >= _FIRST_GUESS * first.max(), first, 0.0), 0, 0)
    for _ in range(_ITERATIONS):
        if c is None:
            break
        x0, x1 = _bounds(c["x"], c["sx"], window, im.shape[1])
        y0, y1 = _bounds(c["y"], c["sy"], window, im.shape[0])
        outside = numpy.ones(im.shape, dtype=bool)
        outside[y0:y1, x0:x1] = False
        baseline = numpy.median(im[outside]) if outside.any() else 0.0
        w = im[y0:y1, x0:x1] - baseline
        c = _moments(w, x0, y0)
    if c is None:
        return {
            "counts": 0.0,
            "centroid_x_mm": None,
            "centroid_y_mm": None,
            "rms_x_mm": None,
            "rms_y_mm": None,
        }
    return {
        "counts": c["total"],
        "centroid_x_mm": (c["x"] - (im.shape[1] - 1) / 2.0) * pixel_mm,
        "centroid_y_mm": (c["y"] - (im.shape[0] - 1) / 2.0) * pixel_mm,
        "rms_x_mm": c["sx"] * pixel_mm,
        "rms_y_mm": c["sy"] * pixel_mm,
    }


def particle_stats(beam: Beam) -> dict:
    """The centroid and rms size [mm] of `beam`, with its charge [pC] and macroparticle count,
    as `image_stats()` names them (`counts` is the macroparticle count)."""
    return {
        "counts": float(beam.x_mm.size),
        "centroid_x_mm": float(beam.x_mm.mean()),
        "centroid_y_mm": float(beam.y_mm.mean()),
        "rms_x_mm": float(beam.x_mm.std()),
        "rms_y_mm": float(beam.y_mm.std()),
        "charge_pc": beam.charge_pc,
    }


def render(
    beam: Beam, pixel_mm: float, shape: tuple, center_mm=(0.0, 0.0)
) -> numpy.ndarray:
    """`beam` as a camera image of `shape` (rows, columns) at `pixel_mm` per pixel, in particle
    counts per pixel, with (x, y) = `center_mm` at the image center (the beam axis by default; the
    beam's centroid, to compare with a measured image that is centered on its beam)."""
    r, c = shape
    cx, cy = center_mm
    return numpy.histogram2d(
        beam.y_mm,
        beam.x_mm,
        bins=[r, c],
        range=[
            [cy - r * pixel_mm / 2, cy + r * pixel_mm / 2],
            [cx - c * pixel_mm / 2, cx + c * pixel_mm / 2],
        ],
    )[0]


def twin_dir(path=None) -> pathlib.Path:
    """The twin's `twin/` directory: `path`, else the repository's copy (`TWIN_DIR`).

    Raises:
        ValueError: it has no `zone_model.py`
    """
    p = pathlib.Path(path or TWIN_DIR)
    if not (p / "zone_model.py").is_file():
        raise ValueError(
            f"no zone_model.py in the twin directory {p}: give the twin's "
            "twin/ directory"
        )
    return p


def _bounds(center: float, sigma: float, window: float, n: int) -> tuple:
    """The pixel range `[start, stop)` of `window` sigmas about `center`, within `n` pixels and at
    least a pixel wide."""
    a = max(int(numpy.floor(center - window * sigma)), 0)
    b = min(int(numpy.ceil(center + window * sigma)) + 1, n)
    return (a, b) if b > a else (a, min(a + 1, n))


def _eex(bunch, kick_x: float, kick_y: float, p_mev: float) -> Beam:
    """The beam at EYG1 from `bunch` (the twin's at `EEX_FROM`, straight through): drifted back to EEX dipole 1's
    entrance with DT12's kicks (`kick_x`, `kick_y` [T*mm]) taken out, then through the dipole (bending `p_mev` [MeV/c]
    by `EEX_ANGLE_RAD`) and the drift to the screen. Free of space charge: 1-2 m of a beam of tens of MeV.
    """
    import RF_Track as rft

    x = numpy.array(bunch.get_phase_space("%x %xp %y %yp %t %Pc")).reshape(-1, 6)
    # back from YAG5 to DT12, its kick (the slope [mrad] is the kick [T*mm] over the rigidity [T*m]) out, back on to
    # the dipole's entrance
    for c, k in ((0, kick_x), (2, kick_y)):
        x[:, c] -= x[:, c + 1] * EEX_YAG5_TO_DT12_M
        x[:, c + 1] -= k / (x[:, 5] / 299.792458)
        x[:, c] -= x[:, c + 1] * (EEX_YAG5_TO_D1_M - EEX_YAG5_TO_DT12_M)
    b = rft.Bunch6d(rft.electronmass, bunch.get_population(), -1.0, x)
    # a rectangular magnet of physical length L: the arc is L / sinc(angle)
    a = abs(EEX_ANGLE_RAD)
    # the reference P/Q has the electron's sign (as zone 2's quads convert theirs: pc over the charge, -1)
    d = rft.SBend(
        EEX_D1_LENGTH_M * a / numpy.sin(a), EEX_ANGLE_RAD, -p_mev, 0.0, EEX_ANGLE_RAD
    )
    d.set_hgap(EEX_D1_HGAP_M)
    d.set_fint(EEX_D1_FINT)
    lat = rft.Lattice()
    lat.append(d)
    lat.append(rft.Drift(EEX_D1_TO_SCREEN_M))
    out = lat.track(b)
    xy = numpy.array(out.get_phase_space("%x %y")).reshape(-1, 2)
    return Beam(
        x_mm=xy[:, 0],
        y_mm=xy[:, 1],
        charge_pc=abs(out.get_total_charge()) / rft.nC * 1000.0,
    )


def _moments(w: numpy.ndarray, x0: int, y0: int) -> dict | None:
    """The centroid `x`, `y` and rms sizes `sx`, `sy` [pixels, in the full image] and `total` of
    the weights `w`, whose top left pixel is at (`x0`, `y0`); None if they do not sum above 0 (no beam).
    """
    total = float(w.sum())
    if not total > 0:
        return None
    res = {"total": total}
    for axis, p, o in (("x", w.sum(axis=0), x0), ("y", w.sum(axis=1), y0)):
        i = numpy.arange(p.size) + o
        c = float((p * i).sum() / total)
        res[axis] = c
        res["s" + axis] = float(numpy.sqrt(max((p * (i - c) ** 2).sum() / total, 0.0)))
    return res


def _offset(bunch, x_mm: float, y_mm: float):
    """`bunch` (an RF-Track Bunch6dT at the cathode) moved by `x_mm`, `y_mm`."""
    if not (x_mm or y_mm):
        return bunch
    p = numpy.asarray(bunch.get_phase_space()).reshape(-1, 6).copy()
    p[:, 0] += x_mm
    p[:, 2] += y_mm
    # the six columns only: set_phase_space keeps each particle's mass, charge and emission time (all ten columns
    # abort RF-Track 2.7.3)
    bunch.set_phase_space(numpy.ascontiguousarray(p))
    return bunch


def _on_cathode(bunch, pitch_mrad: float, yaw_mrad: float):
    """`bunch` (an RF-Track Bunch6dT at the cathode, Z 0) put on the cathode of the gun tilted by `pitch_mrad`,
    `yaw_mrad` (`zone_model.zone1_model()`'s `gun_tilt`, about the gun's entrance): each particle's Z the tilted
    entrance plane's at its X, Y (Y pitch - X yaw, a fraction of a micron) or the zone's start, 0, whichever is later
    (RF-Track's Volume loses a particle before its start: the half of the cathode there starts in the gun, within a
    micron of its plane, a few hundred eV in its field), `CATHODE_INSIDE_MM` further in, and its momentum turned with
    the plane. Left flat, the half of the cathode behind the tilted entrance has no field and its particles are lost
    as they are emitted (a fifth to a quarter of them at 0.2-0.3 mrad)."""
    if not (pitch_mrad or yaw_mrad):
        return bunch
    p = numpy.asarray(bunch.get_phase_space()).reshape(-1, 6).copy()
    a, b = -yaw_mrad * 1e-3, pitch_mrad * 1e-3
    # POSIT: the signs, RF-Track's: a pitch loses the particles of Y > 0, a yaw those of X < 0, with Z left 0
    p[:, 4] = numpy.maximum(a * p[:, 0] + b * p[:, 2], 0.0) + CATHODE_INSIDE_MM
    p[:, 1] -= a * p[:, 5]
    p[:, 3] -= b * p[:, 5]
    bunch.set_phase_space(numpy.ascontiguousarray(p))
    return bunch


def _shaped(bunch, scale_x: float, scale_y: float, thin: float, thin_deg: float):
    """`bunch` (an RF-Track Bunch6dT at the cathode, its spot about 0) stretched by `scale_x`, `scale_y` and thinned:
    each particle, at s along the direction `thin_deg` (from +x toward +y) over the spot's radius R, is moved off with
    probability min(1, k max(s, 0) / R), k making `thin` of a uniform round spot's go (its far half's mean s is
    4 / (3 pi) R; at most 2 / (3 pi), 0.21, all at k 1), onto a kept particle, R over the root of the particles about
    it: the charge kept, the spot's density shaped."""
    if scale_x == 1 and scale_y == 1 and not thin:
        return bunch
    p = numpy.asarray(bunch.get_phase_space()).reshape(-1, 6).copy()
    p[:, 0] *= scale_x
    p[:, 2] *= scale_y
    if thin:
        r = numpy.random.default_rng(LASER_THIN_SEED)
        a = numpy.radians(thin_deg)
        s = (
            numpy.maximum(p[:, 0] * numpy.cos(a) + p[:, 2] * numpy.sin(a), 0.0)
            / numpy.hypot(p[:, 0], p[:, 2]).max()
        )
        g = r.random(len(p)) < numpy.minimum(1.0, 2 * thin / (4 / (3 * numpy.pi)) * s)
        j = r.choice(numpy.flatnonzero(~g), g.sum())
        w = numpy.hypot(p[:, 0], p[:, 2]).max() / numpy.sqrt(len(p))
        p[g, 0] = p[j, 0] + r.normal(0, w, g.sum())
        p[g, 2] = p[j, 2] + r.normal(0, w, g.sum())
    bunch.set_phase_space(numpy.ascontiguousarray(p))
    return bunch


def _tracked(zone) -> bool:
    """True if `zone`'s tracked bunch has macroparticles left at its end."""
    return numpy.asarray(zone.simulator.tracked_bunch.get_phase_space()).shape[0] > 0
