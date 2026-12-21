"""LUME models for AWA zone1/zone2, chained with `lume.staged_model.StagedModel`.

Both zones' physics come from two scripts, the code Sirepo's rftrack app
generates for its "AWA Zone #1" and "AWA Zone #2" sims, kept in `sources/zone1_source.py`/`sources/zone2_source.py` (see
`_load_generated_module()` below), which build their beamlines with
RF-Track's own API. Reusing their `build_beamline()`/`build_bunch()`/
`autophase()` and `lume_rftrack`'s `apply_space_charge()`/`build_model()`
means this module doesn't re-derive the lattice, bunch, autophase, and
space-charge setup -- the two scripts are the single source of truth.

Each zone is the `lume_rftrack.model.LUMERFTrackModel` `build_model()`
returns, which is already a `StagedModel` stage: zone1's tracked bunch
becomes zone2's initial bunch on every `set()`, through
`ParticleGroup`. This module only registers each zone's own action
variables (`actions.py`) on it: zone1's field-map solenoids'
`<name>_current` (the coil current [A], set as RF-Track's own live scale of a
`Static_Magnetic_FieldMap_1d`'s field, converted with each map's
reference current, `actions.SOLENOID_REF_A`), zone2's quadrupoles' normalized `<name>_K1`
(`actions.QuadrupoleK1Variable`), and each zone's diagnostics and screen
images. Every one is set on, or read from, the live beamline; neither
zone ever rebuilds its beamline for a `set()`.

The gun is the sources' 1D field map (on-axis Ez), or AWA's 3D one
(`build_chain()`'s `field_maps_3d`, `_gun_3d()`): its complex E and B
on a grid, the asymmetries of its coupler and ports included; the
solenoids stay 1D, as AWA's own 3D lattice has them.

The linacs are AWA's 2D map (`LINAC_2D_FILE`, `_linac_2d()`), not the
sources' 1D one: RF-Track makes a 1D RF map's off-axis fields as a
travelling wave's, the accelerating field falling as 1 - K^2 r^2 / 4,
three times the standing wave's falloff (4.2% against the 2D map's
1.35% at 15 mm), so a beam steered off axis lost energy and grew.

An element's misalignment (`build_chain()`'s `misalignments`) is a
build's: it is put in the scripts' `ELEMENTS` (their dx, dy, dz, rx, ry,
rz) before they build their beamlines, as zone1's gun tilt is.

Zone1's track is slow: a space-charge-tracked run of 10,000
macroparticles (the sim's own `BUNCH.np`) takes real time, and building
it also reads ~10 field-map files and autophases. Zone2 has no field
maps, no autophase, and no space charge, and is fast.
"""

import functools
import pathlib

import actions
import numpy
import RF_Track as rft
from lume.staged_model import StagedModel
from pykern.pkcollections import PKDict

import lume_rftrack.model
import lume_rftrack.utils

# Neither generated script's SETTINGS.num_threads is used (only its
# `main()` reads it), so `build_chain()` sets the thread count -- capped at
# rft.max_number_of_threads so it stays valid on a machine with fewer cores.
# 8 is within 8% of the fastest zone1 build at 1000, 2000 and 5000 particles
# (4-8 threads win; 12 or more is slower).
DEFAULT_THREADS = 8

# The gun's 3D field map in `build_chain()`'s `field_maps_3d` directory,
# utils/field_maps_3d.py's conversion of AWA's
GUN_3D_FILE = "G4.npz"

# An element's misalignment (`build_chain()`'s `misalignments`): its
# offset [mm] and rotation [mrad] from its place
MISALIGNMENT_KEYS = ("dx_mm", "dy_mm", "dz_mm", "roll_mrad", "pitch_mrad", "yaw_mrad")

# Each screen's image field of view [mm, full width] -- NOT the mechanical
# screen size (its aperture): at nominal settings the
# beam is only ~0.1-1.5 mm in sigma there (measured), tens of times
# smaller than the mechanical screen, so an image histogrammed over the
# full mechanical size is almost entirely empty. These are ~10 sigma at
# nominal settings (some headroom for retuning before the beam image
# clips); a large enough retune can still outgrow them -- regenerate with
# new numbers (print each screen's sigma from a tracked chain)
# if that happens often for your settings.
SCREEN_FOV_MM = {
    "YAG1": 10.0,
    "YAG2": 6.0,
    "YAG3": 6.0,
    "YAG4": 6.0,
    "YAG5": 6.0,
    "YAG7": 10.0,
}

# The last line of each zone's script, which runs the simulation
_MAIN_CALL = "\nmain()\n"

# Each zone's script
_SOURCES_DIR = pathlib.Path(__file__).resolve().parent / "sources"

# The field-map files zone1's script names
_LIB_DIR = _SOURCES_DIR / "zone1_lib"

# The linacs' 2D map (OPAL's 2DDynamic: z 0-120 cm, r 0-4.5 cm; Ez, Er,
# |E| [MV/m], H [A/m]), lattices/opal's, as the hybrid has it
LINAC_2D_FILE = (
    _SOURCES_DIR.parents[2] / "opal" / "awa_fieldmaps_2D" / "driveLinac2D.T7"
)

# Where `LINAC_2D_FILE`'s field is centred [m from its start]; the 1D
# map's is its middle (lattices/opal/make_zone1.py's LINAC_FIELD_CENTER)
LINAC_2D_CENTER = 0.600

# The sources' linac map, which `_use_linac_2d()` replaces
_LINAC_1D_FILE = "CAVITY-fieldMapFile.linac.dat"


def build_chain(
    n_particles=None,
    threads=None,
    gun_tilt=(0.0, 0.0),
    misalignments=None,
    field_maps_3d=None,
):
    """`zone1_model(n_particles, gun_tilt, misalignments, field_maps_3d)`
    staged into `zone2_model(misalignments)`: zone1's tracked bunch
    becomes zone2's initial bunch on every `set()` and `reset()`.

    `threads` is RF-Track's thread count for every track (default
    `DEFAULT_THREADS`, capped at `rft.max_number_of_threads`).
    `misalignments` is {element name: {`MISALIGNMENT_KEYS`: value}}, any
    key left out 0: each element's offset [mm] and rotation [mrad] from
    its place (`_misalign()`), in either zone. `field_maps_3d`, a
    directory of the 3D field maps (`GUN_3D_FILE`), builds the gun from
    its 3D map; None, from the sources' 1D map.

    Raises:
        KeyError: a misaligned element neither zone has, or a key not in
            `MISALIGNMENT_KEYS`
        ValueError: the gun misaligned (its tilt is `gun_tilt`; its
            offset, the laser's on the cathode)
    """
    m = misalignments or {}
    u = set(m) - {s.name for z in (ZONE1_MODULE, ZONE2_MODULE) for s in z.ELEMENTS}
    if u:
        raise KeyError(f"misalignments: not an element of the twin: {sorted(u)}")
    for n, v in m.items():
        u = set(v) - set(MISALIGNMENT_KEYS)
        if u:
            raise KeyError(
                f"misalignments: {n}: not one of {MISALIGNMENT_KEYS}: {sorted(u)}"
            )
    if "Gun" in m:
        raise ValueError(
            "misalignments: the gun's tilt is its own (gun_tilt), its offset the laser's"
        )
    rft.cvar.number_of_threads = min(
        DEFAULT_THREADS if threads is None else threads, rft.max_number_of_threads
    )
    return _Chain(
        [zone1_model(n_particles, gun_tilt, m, field_maps_3d), zone2_model(m)]
    )


def screen_names(beamline):
    """The names of `beamline`'s screens, in order (as
    `get_bunch_at_screens()` returns their bunches)."""
    return [
        beamline[i].get_name()
        for i in range(beamline.size())
        if isinstance(beamline[i], rft.Screen)
    ]


def zone1_model(
    n_particles=None, gun_tilt=(0.0, 0.0), misalignments=None, field_maps_3d=None
):
    """AWA zone 1, the chain's first stage: it generates its own cathode
    bunch, autophased and with space charge, as its script does.

    `n_particles`, if given, overrides the sim's own `BUNCH.np` (10,000)
    -- lower it for a faster interactive response at the cost of
    statistics. `gun_tilt` (pitch, yaw [mrad]) tilts the gun about its
    entrance, the cathode: a Volume places an element once, so a tilt is
    a build's, not a variable's. So are `misalignments` (`build_chain()`'s;
    a Volume's element is rotated about its entrance) and `field_maps_3d`
    (`build_chain()`'s: the gun's 3D map).
    """
    m = _load_generated_module("zone1_source")
    _misalign(m, misalignments)
    if field_maps_3d is not None:
        _use_gun_3d(m, field_maps_3d)
    _use_linac_2d(m)
    for s in m.ELEMENTS:
        if s.name == "Gun":
            # POSIT: the script's build_beamline() passes (rz, rx, ry) to
            # Volume.add() as RF-Track's (roll, pitch, yaw), about the
            # element's entrance
            s.rx = gun_tilt[0] * 1e-3
            s.ry = gun_tilt[1] * 1e-3
    rft.rng_set_seed(m.BUNCH.random_seed)
    if n_particles is not None:
        m.BUNCH.np = n_particles
    scales = _unscale_solenoids(m)
    b = m.build_bunch()
    v = m.build_beamline()
    _restore_solenoid_scaling(v, scales)
    m.autophase(v, b)
    lume_rftrack.utils.apply_space_charge(v, m.SETTINGS.space_charge)
    return _add_variables(
        lume_rftrack.model.build_model(v, b),
        "zone1_",
        actions.energy_diagnostic_variables,
        actions.solenoid_current_variables,
    )


def zone2_model(misalignments=None):
    """AWA zone 2, the chain's second stage: it tracks nothing until zone1
    hands it a bunch. Its script's own `BUNCH` distribution (a saved
    snapshot of zone1's output) is unused; its design momentum is the
    rigidity each `<quad>_K1` converts with, as the script builds them.
    Its elements misaligned by `misalignments` (`build_chain()`'s; each
    moved and rotated about its center as it is appended,
    `Lattice.append()`).
    """
    m = _load_generated_module("zone2_source") if misalignments else ZONE2_MODULE
    _misalign(m, misalignments)
    return _add_variables(
        lume_rftrack.model.build_model(m.build_beamline(), None),
        "zone2_",
        actions.beam_diagnostic_variables,
        lambda s: actions.quadrupole_k1_variables(s, m.BUNCH.pc_mev / m.BUNCH.charge),
    )


class _Chain(StagedModel):
    """`StagedModel`, whose `reset()` resets each stage on its own, which
    would leave zone2 tracking the beam zone1 had before; this then hands
    zone1's reset beam on to zone2."""

    def coerce_evaluated_once(self):
        """Local change (awa-twin-apps, lattices/README.md): taken as evaluated. lume-base's
        `StagedModel` runs the chain start to end at its defaults before the first `set()`,
        then the set's values: two tracks of zone1 for the first run, the first thrown away
        (awa_twin_apps.twin sets every knob on each run)."""
        self._is_init = True

    def reset(self):
        super().reset()
        self._set({})


def _add_variables(model, prefix, diagnostic_variables, element_variables):
    """Register the zone's own variables on `model`: `element_variables(model.simulator)`,
    then the diagnostics `diagnostic_variables(prefix)` and the screen images.

    Local change (awa-twin-apps, lattices/README.md): not tracked at its defaults here
    (lume-rftrack's does, `model.reset()`, so the diagnostics have values from the start):
    awa_twin_apps.twin sets every knob and tracks on each run, and the build's track was
    most of a minute thrown away. Call `model.reset()` for the diagnostics' values.
    """
    for v in (
        *element_variables(model.simulator),
        *diagnostic_variables(prefix).values(),
        *actions.screen_image_variables(
            screen_names(model.simulator.beamline), SCREEN_FOV_MM
        ).values(),
    ):
        model.register_action_variable(v)
    return model


def _gun_3d(spec, directory):
    """The gun of `spec` (the source's `Gun`) as its 3D field map in
    `directory` (`GUN_3D_FILE`), an `RF_FieldMap` (`RF_FieldMap_CINT` if
    `spec.cubic`) from the cathode: scaled as the 1D map's "peak"
    `rescale_mode`, the on-axis Ez's largest at `spec.target_field`, and
    turned so the on-axis Ez is real, as the 1D map's (a standing wave's
    B is then imaginary), so its autophase and `phid` are the 1D gun's.

    Raises:
        ValueError: `spec`'s `rescale_mode` not "peak"
    """
    if spec.rescale_mode != "peak":
        raise ValueError(f"gun 3D: rescale_mode={spec.rescale_mode!r}, not 'peak'")
    f = numpy.load(pathlib.Path(directory) / GUN_3D_FILE)
    a = f["E"][f["E"].shape[0] // 2, f["E"].shape[1] // 2, :, 2]
    s = spec.target_field / numpy.abs(a).max() * numpy.exp(-1j * numpy.angle(a[0]))
    h = float(f["h_m"])
    e = (rft.RF_FieldMap_CINT if spec.cubic else rft.RF_FieldMap)(
        *(
            numpy.ascontiguousarray(f[k][..., i] * s)
            for k in ("E", "B")
            for i in range(3)
        ),
        float(f["x0_m"]),
        float(f["y0_m"]),
        h,
        h,
        h,
        (f["E"].shape[2] - 1) * h,
        spec.frequency_hz,
        +1,
    )
    e.set_phid(spec.phase_deg)
    return e


def _linac_2d(spec):
    """The linac of `spec` (a source's `cavity_fieldmap` of
    `_LINAC_1D_FILE`) as `LINAC_2D_FILE`, an `RF_FieldMap_2d`
    (`RF_FieldMap_2d_CINT` if `spec.cubic`): scaled as the 1D map's
    "peak" `rescale_mode`, the on-axis Ez's largest at `spec.target_field`,
    and its B a standing wave's, Bt = -i mu0 H (in phase with the 1D map's
    fields), so its autophase and `phid` are the 1D linac's.

    Raises:
        ValueError: `spec`'s `rescale_mode` not "peak"
    """
    if spec.rescale_mode != "peak":
        raise ValueError(f"linac 2D: rescale_mode={spec.rescale_mode!r}, not 'peak'")
    d, hr, hz = _linac_2d_map()
    n = d.shape[:2]
    # the map's E [MV/m] to [V/m] at the target, and its H [A/m] by as much
    s = spec.target_field / numpy.abs(d[0, :, 0]).max()
    e = (rft.RF_FieldMap_2d_CINT if spec.cubic else rft.RF_FieldMap_2d)(
        numpy.ascontiguousarray(d[:, :, 1].T * s).astype(complex),
        numpy.ascontiguousarray(d[:, :, 0].T * s).astype(complex),
        numpy.ascontiguousarray(-1j * d[:, :, 3].T * s * 1e-6 * 4e-7 * numpy.pi),
        numpy.zeros((n[1], n[0]), dtype=complex),
        hr,
        hz,
        -1,
        spec.frequency_hz,
        +1,
    )
    e.set_phid(spec.phase_deg)
    return e


@functools.cache
def _linac_2d_map():
    """(`LINAC_2D_FILE`'s values [r, z, column], its r and z steps [m]),
    read once: each build has six linacs."""
    l = LINAC_2D_FILE.read_text().splitlines()
    z = l[1].split()
    r = l[3].split()
    n = (int(r[2]) + 1, int(z[2]) + 1)
    return (
        numpy.array(
            [float(v) for x in l[4 : 4 + n[0] * n[1]] for v in x.split()]
        ).reshape(*n, 4),
        (float(r[1]) - float(r[0])) / 100 / (n[0] - 1),
        (float(z[1]) - float(z[0])) / 100 / (n[1] - 1),
    )


def _load_generated_module(name):
    """Exec `sources/<name>.py`, without its trailing `main()` call, into a
    fresh namespace, returning that namespace as a `PKDict` of its
    top-level names (`BUNCH`, `SETTINGS`, `build_beamline`, `build_bunch`,
    `autophase` if the sim uses it, ...). A fresh namespace per call, so
    one zone model's edit of `BUNCH` (`n_particles`) isn't another's.
    """
    path = _SOURCES_DIR / f"{name}.py"
    text = path.read_text()
    if not text.endswith(_MAIN_CALL):
        raise AssertionError(f"{path} does not end with {_MAIN_CALL!r}")
    ns = PKDict(__file__=str(path), __name__=f"lume_rftrack_awa_zone_twin.{name}")
    exec(compile(text[: -len(_MAIN_CALL)], str(path), "exec"), ns)
    # the field maps are named relative to the sim's own run directory
    for s in ns.ELEMENTS:
        if "file" in s:
            s.file = str(_LIB_DIR / s.file)
    return ns


def _misalign(module, misalignments):
    """`module.ELEMENTS`' named in `misalignments` (`build_chain()`'s)
    moved and rotated: dx, dy, dz [m] by `dx_mm`, `dy_mm`, `dz_mm`, and
    rx, ry, rz [rad] (the scripts' pitch, yaw and roll) by `pitch_mrad`,
    `yaw_mrad`, `roll_mrad`. The names not in `module` are the other
    zone's (`build_chain()` checks them).
    """
    for s in module.ELEMENTS:
        v = (misalignments or {}).get(s.name)
        if not v:
            continue
        for k, a in zip(MISALIGNMENT_KEYS, ("dx", "dy", "dz", "rz", "rx", "ry")):
            s[a] += float(v.get(k, 0.0)) * 1e-3


def _restore_solenoid_scaling(beamline, scales):
    """Set each field-map solenoid in `scales` (`_unscale_solenoids()`'s)
    to its scale factor, as RF-Track's own live `scaling_factor`."""
    for n, f in scales.items():
        beamline.get_elements_by_name(n).set_scaling_factor(f)


def _unscale_solenoids(module):
    """Zero out `module.ELEMENTS`' field-map solenoids' `scale_factor`
    (the generated script multiplies the map by it), returning
    `{name: scale_factor}`. The map is then built as read, and
    `_restore_solenoid_scaling()` applies the factor live instead, which
    is what makes `<name>_current` settable, from the sim's own nominal
    (e.g. 550 A).
    """
    res = PKDict()
    for s in module.ELEMENTS:
        if s.kind == "solenoid_fieldmap":
            res[s.name] = s.scale_factor
            s.scale_factor = 1.0
    return res


def _use_gun_3d(module, directory):
    """`module`'s gun built from its 3D map in `directory` (`_gun_3d()`)
    when `module.build_beamline()` builds it; its other elements as the
    source builds them.

    POSIT: the source's `build_beamline()` calls its `_build_element()`
    for each spec, then that names the element and sets its aperture.
    """
    b = module._build_element

    def _build(spec):
        if spec.name != "Gun":
            return b(spec)
        e = _gun_3d(spec, directory)
        e.set_name(spec.name)
        if spec.aperture_shape != "none":
            e.set_aperture(spec.aperture_x, spec.aperture_y, spec.aperture_shape)
        return e

    module._build_element = _build


def _use_linac_2d(module):
    """`module`'s linacs (its `_LINAC_1D_FILE` specs) built from their 2D
    map (`_linac_2d()`) when `module.build_beamline()` builds them, each
    moved so its field's centre stays where the 1D map's is (the 2D map's
    3.6 mm nearer its start); its other elements as the source builds them.

    POSIT: the source's `build_beamline()` calls its `_build_element()`
    for each spec, then that names the element and sets its aperture.
    """
    b = module._build_element
    for s in module.ELEMENTS:
        if s.kind == "cavity_fieldmap" and s.file.endswith(_LINAC_1D_FILE):
            s.elemedge += lume_rftrack.utils.load_field_map(s)[2] / 2 - LINAC_2D_CENTER

    def _build(spec):
        if not (spec.kind == "cavity_fieldmap" and spec.file.endswith(_LINAC_1D_FILE)):
            return b(spec)
        e = _linac_2d(spec)
        e.set_name(spec.name)
        if spec.aperture_shape != "none":
            e.set_aperture(spec.aperture_x, spec.aperture_y, spec.aperture_shape)
        return e

    module._build_element = _build


# Read-only views of each source (its beamline, settings) for consumers that
# only inspect it. `zone1_model()` execs its own copy, because it edits BUNCH.
# Assigned here, after `_load_generated_module()`, which they call at import.
ZONE1_MODULE = _load_generated_module("zone1_source")
ZONE2_MODULE = _load_generated_module("zone2_source")
