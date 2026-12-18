"""Phoebus displays of the virtual accelerator (`ioc.py`): `phoebus/virtual_accelerator.bob`, a to-scale, clickable
synoptic of zones 1 and 2 with the camera's frame, the twin's status and the machine's other controls, and the small
editors it embeds, one per kind of device (`magnet_controls.bob`, `trim_controls.bob`, `klystron_controls.bob`,
`screen_controls.bob`), as lume-rftrack's `examples/awa-zone-twin/phoebus` does for its own twin.

The PVs are the virtual accelerator's, AWA's own names (awa_tools' YAML, `ioc.YAML_DIR`), so the editors would work
against the machine too, but not the camera's frame or the twin's status (`ioc.DISPLAY_IMAGE_PV`, `ioc.DIAGNOSTIC_PVS`:
the IOC's own); the elements are drawn where the twin has them (`layout.elements()`), each a button that shows its
device's editor beside the camera: a solenoid's or quad's magnet, a trim's two magnets (x, y), a linac's klystron, a
screen's actuator and the frame grabber's source. Without a scheme the PV names are Phoebus's default protocol's,
`settings.ini`'s Channel Access, as AWA's beamline serves.

Usage: python -m awa_twin_apps.va.phoebus [DIR] (default `phoebus/` in this checkout); do not edit the .bob files by hand.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import pathlib
import sys
from xml.sax.saxutils import escape

import yaml

from awa_twin_apps import layout, pv_map
from awa_twin_apps.codes import state as code_state
from awa_twin_apps.va import ioc

# a button while what it sets is in effect (`_write()`'s `active`), e.g. the camera off
ACTIVE_COLOR = (255, 150, 0)
# the synoptic's beam axis [px]
AXIS_Y = 160
# the camera's frame, the editor panel and the machine panel: (x, y, width, height) [px]
CAMERA = (30, 230, 640, 480)
# where the displays are (`main()`'s default)
DIR = pathlib.Path(__file__).resolve().parents[2] / "phoebus"
EDITOR = (700, 230, 380, 200)
# the main display's size [px]
HEIGHT = 740
# a screen's button while its actuator is commanded in
INSERTED_COLOR = (255, 200, 0)
# each kind's button: (its height [px], its color)
KINDS = {
    "cavity": (70, (220, 60, 60)),
    "solenoid": (50, (60, 120, 220)),
    "quadrupole": (40, (230, 150, 30)),
    "corrector": (30, (40, 160, 80)),
    "screen": (70, (140, 60, 180)),
}
MACHINE = (1110, 230, 270, 480)
# the narrowest button [px]: Phoebus draws one of a few pixels as its border only
MIN_BUTTON_PX = 10
# the synoptic's scale [px per m]
PX_PER_M = 74.0
# the local PV a button writes its device to, and the editors' rules read
SELECTED = 'loc://selected_device("")'
SETTINGS = """# Phoebus settings for the AWA virtual accelerator's displays (awa_twin_apps.va.phoebus).
#
#   <phoebus>/phoebus-product/phoebus.sh -settings phoebus/settings.ini -resource phoebus/virtual_accelerator.bob
#
# The displays' PV names have no scheme: Channel Access, Phoebus's default, as AWA's beamline (awa_tools) and the
# virtual accelerator serve (Phoebus's max_array_bytes, 100 MB, has room for a frame). For a virtual accelerator or IOC
# on another machine set its address (addr_list, auto_addr_list false); for one on another port, server_port (the
# notebooks' va_demo serves on 5084). For pvAccess, make pva the default (and set its epics_pva_addr_list).
org.phoebus.pv/default=ca
org.phoebus.pv.ca/addr_list=
org.phoebus.pv.ca/auto_addr_list=true
org.phoebus.pv.ca/server_port=5064
# Phoebus's own watchdog dumps every thread's stack when the UI thread misses 500 ms, as a remote display without GLX
# acceleration often does at startup; 0 disables it
org.phoebus.ui/ui_monitor_period=0
"""
WIDTH = 1420
# the synoptic's left edge [px]
X0 = 30


def devices(yaml_dir=None) -> dict:
    """awa_tools' devices the virtual accelerator serves: {section (magnets, screens, cavities, mirrors, lasers,
    charges): {name: its YAML entry}} of both areas."""
    d = pathlib.Path(yaml_dir or ioc.YAML_DIR)
    r = {}
    for a in ioc.AREAS:
        for s, v in yaml.safe_load((d / f"{a}.yaml").read_text()).items():
            r.setdefault(s, {}).update(v or {})
    return r


def displays(yaml_dir=None) -> dict:
    """The displays' files: {name: text}."""
    d = devices(yaml_dir)
    return {
        "klystron_controls.bob": _klystron_editor(),
        "magnet_controls.bob": _magnet_editor(),
        "screen_controls.bob": _screen_editor(),
        "settings.ini": SETTINGS,
        "trim_controls.bob": _trim_editor(),
        "virtual_accelerator.bob": _main(d),
    }


def main():
    o = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DIR
    o.mkdir(parents=True, exist_ok=True)
    for n, t in displays().items():
        (o / n).write_text(t)
        print(o / n)


def pvs(text: str) -> set:
    """The PV names a display's text uses, but the local ones."""
    import re

    return {
        p
        for p in re.findall(r"<pv_name>([^<]+)</pv_name>", text)
        if not p.startswith("loc://") and "$(" not in p
    }


def _button(name: str, x: int, w: int, h: int, color, tip: str, inserted=None) -> str:
    """A synoptic's button that selects `name`'s editor; a screen's (`inserted`, its actuator's PV) `INSERTED_COLOR`
    while its actuator is commanded in (nothing reads back where it is)."""
    r = (
        ""
        if inserted is None
        else f"""
    <rules>
      <rule name="Inserted" prop_id="background_color" out_exp="false">
        <exp bool_exp="pv0 == 1">
          <value>{_color(INSERTED_COLOR)}</value>
        </exp>
        <pv_name>{escape(inserted)}</pv_name>
      </rule>
    </rules>"""
    )
    return f"""  <widget type="action_button" version="3.0.0">
    <name>btn_{escape(name)}</name>
    <actions>
      <action type="write_pv">
        <pv_name>{SELECTED}</pv_name>
        <value>{escape(name)}</value>
        <description>{escape(tip)}</description>
      </action>
    </actions>
    <text></text>
    <x>{x}</x><y>{AXIS_Y - h // 2}</y><width>{w}</width><height>{h}</height>
    <background_color>{_color(color)}</background_color>
    <tooltip>{escape(tip)}</tooltip>{r}
  </widget>
"""


def _camera(d: dict) -> str:
    x, y, w, h = CAMERA
    s = d["screens"]["DYG1"]
    # the blocking screen's name by its video number (`ioc.DIAGNOSTIC_PVS` blocked)
    b = "".join(
        f"""
        <exp bool_exp="pv0 == {v["metadata"]["video_number"]}">
          <value>No beam: {escape(n)} is in, before this screen</value>
        </exp>"""
        for n, v in d["screens"].items()
        if v.get("metadata", {}).get("video_number") is not None
    )
    # its screen's name by the frame grabber's source (a screen's video number; none at the virtual accelerator's start)
    r = "".join(
        f"""
        <exp bool_exp="pv0 == {v["metadata"]["video_number"]}">
          <value>Camera: {escape(n)} (a beam while it is in and the shutter open)</value>
        </exp>"""
        for n, v in d["screens"].items()
        if v.get("metadata", {}).get("video_number") is not None
    )
    return (
        f"""  <widget type="label" version="2.0.0">
    <name>camera_screen</name>
    <text>Camera: no screen (click a screen, then "Show on the camera")</text>
    <x>{x}</x><y>{y - 25}</y><width>{w - 110}</width><height>25</height>
    <font><font family="Liberation Sans" style="BOLD" size="14.0"/></font>
    <rules>
      <rule name="Screen" prop_id="text" out_exp="false">{r}
        <pv_name>{ioc.FRAME_GRABBER_PVS["source"]}</pv_name>
      </rule>
    </rules>
  </widget>
"""
        # no screen: the virtual accelerator's frame grabber at its start (AWA's camera switch may not take it)
        + _write(
            "Camera off",
            ioc.FRAME_GRABBER_PVS["source"],
            -1,
            x + w - 100,
            y - 27,
            100,
            active="pv0 < 0",
        )
        # the frame as AWA's tools draw it (`ioc.DISPLAY_IMAGE_PV`)
        + f"""  <widget type="image" version="2.0.0">
    <name>camera</name>
    <pv_name>{ioc.DISPLAY_IMAGE_PV}</pv_name>
    <x>{x}</x><y>{y}</y><width>{w}</width><height>{h}</height>
    <data_width>{s["metadata"]["n_col"]}</data_width>
    <data_height>{s["metadata"]["n_row"]}</data_height>
    <autoscale>true</autoscale>
    <x_axis>
      <title>x [mm]</title>
      <visible>true</visible>
    </x_axis>
    <y_axis>
      <title>y [mm]</title>
      <visible>true</visible>
    </y_axis>
    <rules>
      <rule name="No screen" prop_id="visible" out_exp="false">
        <exp bool_exp="pv0 &lt; 0">
          <value>false</value>
        </exp>
        <pv_name>{ioc.FRAME_GRABBER_PVS["source"]}</pv_name>
      </rule>{_camera_axes(d["screens"])}
    </rules>
  </widget>
"""
        # over the image (after it, so drawn on top), while a screen before the selected one is in and stops its beam
        + f"""  <widget type="label" version="2.0.0">
    <name>camera_blocked</name>
    <text>No beam: a screen before this one is in</text>
    <x>{x + 60}</x><y>{y + 10}</y><width>{w - 120}</width><height>28</height>
    <font><font family="Liberation Sans" style="BOLD" size="16.0"/></font>
    <foreground_color>{_color((200, 0, 0))}</foreground_color>
    <background_color>{_color((255, 255, 255))}</background_color>
    <transparent>false</transparent>
    <horizontal_alignment>1</horizontal_alignment>
    <visible>false</visible>
    <rules>
      <rule name="Blocked" prop_id="visible" out_exp="false">
        <exp bool_exp="pv0 &gt;= 0">
          <value>true</value>
        </exp>
        <pv_name>{ioc.DIAGNOSTIC_PVS["blocked"]}</pv_name>
      </rule>
      <rule name="By" prop_id="text" out_exp="false">{b}
        <pv_name>{ioc.DIAGNOSTIC_PVS["blocked"]}</pv_name>
      </rule>
    </rules>
  </widget>
"""
    )


def _camera_axes(screens: dict) -> str:
    """The camera image's rules for its axes in mm from the screen's center, by the frame grabber's source: x across
    (the frame's n_col axis), y up (its n_row axis), each pixel's edges (a pixel's center at its index,
    `synthetic_camera.to_pixels()`); the camera's own small angle (`synthetic_camera.CAMERAS`, at most 6 degrees) is not
    taken off."""
    res = ""
    for p, i, n in (("x_axis", 0, "n_col"), ("y_axis", 1, "n_row")):
        for j, e in enumerate(("minimum", "maximum")):
            res += (
                f"""
      <rule name="{p} {e}" prop_id="{p}.{e}" out_exp="false">"""
                + "".join(
                    f"""
        <exp bool_exp="pv0 == {m["video_number"]}">
          <value>{((-0.5, m[n] - 0.5)[j] - m["center"][i]) * m["resolution"]:.3f}</value>
        </exp>"""
                    for m in (v.get("metadata", {}) for v in screens.values())
                    if m.get("video_number") is not None
                )
                + f"""
        <pv_name>{ioc.FRAME_GRABBER_PVS["source"]}</pv_name>
      </rule>"""
            )
    return res


def _color(c) -> str:
    return f'<color red="{c[0]}" green="{c[1]}" blue="{c[2]}"/>'


def _display(name: str, w: int, h: int, body: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- generated by awa_twin_apps.va.phoebus: do not edit -->
<display version="2.0.0">
  <name>{escape(name)}</name>
  <width>{w}</width>
  <height>{h}</height>
{body}</display>
"""


def _editor(name: str, file: str, macros: dict, h: int) -> str:
    m = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in macros.items())
    q = escape(f'"{name}"', {'"': "&quot;"})
    return f"""  <widget type="embedded" version="2.0.0">
    <name>editor_{escape(name)}</name>
    <file>{file}</file>
    <macros>{m}</macros>
    <x>{EDITOR[0]}</x><y>{EDITOR[1]}</y><width>{EDITOR[2]}</width><height>{h}</height>
    <visible>false</visible>
    <rules>
      <rule name="Selected" prop_id="visible" out_exp="false">
        <exp bool_exp="pvStr0 == {q}">
          <value>true</value>
        </exp>
        <exp bool_exp="pvStr0 != {q}">
          <value>false</value>
        </exp>
        <pv_name>{SELECTED}</pv_name>
      </rule>
    </rules>
  </widget>
"""


def _entry(pv: str, x: int, y: int, w: int = 120, precision: int = 4) -> str:
    return f"""  <widget type="textentry" version="3.0.0">
    <name>entry_{escape(pv)}</name>
    <pv_name>{escape(pv)}</pv_name>
    <x>{x}</x><y>{y}</y><width>{w}</width><height>25</height>
    <format>1</format>
    <precision>{precision}</precision>
    <precision_from_pv>false</precision_from_pv>
    <show_units>true</show_units>
  </widget>
"""


def _klystron(name: str, d: dict) -> tuple:
    k = pv_map.KLYSTRONS[name]
    return (
        "klystron_controls.bob",
        {
            "NAME": name,
            "LINACS": ", ".join(k["linacs"]),
            "AMPLITUDE": k["amplitude_pv"],
            "PHASE": k["phase_pv"],
            "OFF_BELOW": k["off_below"],
        },
        160,
    )


def _klystron_editor() -> str:
    return _display(
        "Klystron $(NAME)",
        EDITOR[2],
        160,
        _label("Klystron: $(NAME) ($(LINACS))", 20, 10, 340, 28, bold=True)
        + _label("Amplitude", 20, 50, 130)
        + _entry("$(AMPLITUDE)", 155, 50)
        + _label("phase", 20, 80, 130)
        + _entry("$(PHASE)", 155, 80)
        + _label(
            "The twin turns $(LINACS) off while the amplitude is under $(OFF_BELOW).",
            20,
            112,
            340,
            40,
        ),
    )


def _label(
    text: str, x: int, y: int, w: int, h: int = 25, bold=False, vertical=False
) -> str:
    f = (
        '\n    <font><font family="Liberation Sans" style="BOLD" size="14.0"/></font>'
        if bold
        else ""
    )
    r = "\n    <rotation_step>1</rotation_step>" if vertical else ""
    return f"""  <widget type="label" version="2.0.0">
    <name>label</name>
    <text>{escape(text)}</text>
    <x>{x}</x><y>{y}</y><width>{w}</width><height>{h}</height>{f}{r}
  </widget>
"""


def _layout(d: dict) -> list:
    """The synoptic's elements: (button's name, kind, left [m], width [m], tooltip, its editor) in order of position,
    each the twin's element (`layout.elements()`), named by its device (or a trim's twin name, a linac's klystron's).
    """
    two = {v: k for k, v in pv_map.RUN_SOLENOIDS.items()}
    two.update({v[: -len("_K1")]: k for k, v in pv_map.RUN_QUADS.items()})
    two.update({v: k for k, v in pv_map.RUN_SCREENS.items()})
    k = {n: s for s, v in pv_map.KLYSTRONS.items() for n in v["linacs"]}
    trims = {}
    for m, n in pv_map.RUN_TRIMS.items():
        trims.setdefault(n.rsplit("_", 2)[0], {})[n[-1]] = m
    r = []
    for e in layout.elements(code_state.TWIN_DIR):
        n, w = e["name"], max(e["width_m"], 0.03)
        # a field map's z_m is its centre, any other element's its edge (`layout.elements()`)
        a = e["z_m"] - w / 2 if e["kind"] in ("cavity", "solenoid") else e["z_m"]
        if e["kind"] == "cavity" and n in k:
            r.append((n, "cavity", a, w, f"{n}: klystron {k[n]}", _klystron(k[n], d)))
        elif e["kind"] == "corrector" and n in trims:
            t = trims[n]
            r.append(
                (
                    n,
                    "corrector",
                    a,
                    w,
                    f"{n}: {t.get('x')} (x), {t.get('y')} (y)",
                    _trim(n, t, d),
                )
            )
        elif n in two and (
            two[n] in d.get("magnets", {}) or two[n] in d.get("screens", {})
        ):
            m = two[n]
            if e["kind"] == "screen":
                r.append(
                    (
                        m,
                        "screen",
                        a,
                        w,
                        f"{m} ({n}): yellow while commanded in",
                        _screen(m, d),
                    )
                )
            else:
                r.append((m, e["kind"], a, w, f"{m} ({n})", _magnet(m, n, d)))
    return r


def _machine(d: dict) -> str:
    x, y, w, _ = MACHINE
    b = _label("Machine", x, y - 25, w)
    s = d["lasers"]["drive_laser"]["controls_information"]["PVs"]["shutter"]
    b += _label("Laser shutter", x, y, 130)
    b += _update(s, x + 135, y, 50)
    b += _write("Open", s, 1, x + 135, y + 28, 60)
    b += _write("Close", s, 0, x + 200, y + 28, 60)
    c = pv_map.CHARGE_PV
    b += _label("ICT1 charge", x, y + 70, 130)
    b += _update(c, x + 135, y + 70, 120, precision=3, exponential=True)
    b += _label("Frame grabber source", x, y + 100, 130)
    b += _update(ioc.FRAME_GRABBER_PVS["source"], x + 135, y + 100, 50, precision=0)
    i = y + 140
    for n, m in d["mirrors"].items():
        p = m["controls_information"]["PVs"]
        b += _label(f"Mirror {n}", x, i, 130, bold=True)
        b += _label("setpoint", x, i + 28, 130)
        b += _entry(p["mctrl"], x + 135, i + 28)
        b += _label("readback", x, i + 56, 130)
        b += _update(p["mact"], x + 135, i + 56)
        b += _label("moving", x, i + 84, 130)
        b += _update(p["ctrl"], x + 135, i + 84, 50, precision=0)
        i += 120
    return b


def _magnet(name: str, twin: str, d: dict) -> tuple:
    p = d["magnets"][name]["controls_information"]["PVs"]
    return (
        "magnet_controls.bob",
        {
            "NAME": name,
            "TWIN": twin,
            "BCTRL": p["bctrl"],
            "BACT": p["bact"],
            "READY": p["ctrl"],
        },
        150,
    )


def _magnet_editor() -> str:
    return _display(
        "Magnet $(NAME)",
        EDITOR[2],
        150,
        _label("Magnet: $(NAME) (the twin's $(TWIN))", 20, 10, 340, 28, bold=True)
        + _label("Setpoint", 20, 50, 130)
        + _entry("$(BCTRL)", 155, 50)
        + _label("readback", 20, 80, 130)
        + _update("$(BACT)", 155, 80)
        + _label("ready", 20, 108, 130)
        + _update("$(READY)", 155, 108, label=True),
    )


def _main(d: dict) -> str:
    e = _layout(d)
    b = _label(
        "AWA virtual accelerator (click an element to edit it)",
        30,
        10,
        700,
        28,
        bold=True,
    )
    b += _status()
    b += f"""  <widget type="rectangle" version="2.0.0">
    <name>axis</name>
    <x>{X0}</x><y>{AXIS_Y - 1}</y><width>{int(18.2 * PX_PER_M)}</width><height>2</height>
    <background_color>{_color((0, 0, 0))}</background_color>
    <line_width>1</line_width>
  </widget>
"""
    # the linacs first: a trim in a linac's field is drawn over it
    for n, k, a, w, t, (_, m, _) in sorted(e, key=lambda x: x[1] != "cavity"):
        h, c = KINDS[k]
        p = max(MIN_BUTTON_PX, int(round(w * PX_PER_M)))
        # centred on the element: a short one (a screen, a trim) at least `MIN_BUTTON_PX` wide
        x = X0 + int(round((a + w / 2) * PX_PER_M)) - p // 2
        b += _button(n, x, p, h, c, t, m.get("YAG") if k == "screen" else None)
    for i, (n, k, a, w, _, _) in enumerate(e):
        x = X0 + int(round((a + w / 2) * PX_PER_M)) - 8
        b += _label(n, x, 56 if i % 2 else 66, 16, 60 if i % 2 else 50, vertical=True)
    b += _label("Editor", EDITOR[0], EDITOR[1] - 25, 200)
    # until an element is selected
    b += f"""  <widget type="label" version="2.0.0">
    <name>editor_hint</name>
    <text>Click an element on the beamline above for its controls: a screen for In/Out and "Show on the camera"</text>
    <x>{EDITOR[0] + 20}</x><y>{EDITOR[1] + 10}</y><width>{EDITOR[2] - 40}</width><height>60</height>
    <rules>
      <rule name="Unselected" prop_id="visible" out_exp="false">
        <exp bool_exp="pvStr0 != &quot;&quot;">
          <value>false</value>
        </exp>
        <pv_name>{SELECTED}</pv_name>
      </rule>
    </rules>
  </widget>
"""
    for n, _, _, _, _, (f, m, h) in e:
        b += _editor(n, f, m, h)
    b += _camera(d)
    b += _machine(d)
    return _display("AWA virtual accelerator", WIDTH, HEIGHT, b)


def _screen(name: str, d: dict) -> tuple:
    s = d["screens"][name]
    return (
        "screen_controls.bob",
        {
            "NAME": name,
            "TWIN": pv_map.RUN_SCREENS[name],
            "YAG": s["controls_information"]["PVs"]["yag"],
            "SOURCE_PV": ioc.FRAME_GRABBER_PVS["source"],
            "SOURCE": s["metadata"]["video_number"],
        },
        170,
    )


def _screen_editor() -> str:
    return _display(
        "Screen $(NAME)",
        EDITOR[2],
        170,
        _label("Screen: $(NAME) (the twin's $(TWIN))", 20, 10, 340, 28, bold=True)
        + _label("Actuator (1 in)", 20, 50, 130)
        + _update("$(YAG)", 155, 50, 50, precision=0)
        + _write("In", "$(YAG)", 1, 215, 50, 60)
        + _write("Out", "$(YAG)", 0, 280, 50, 60)
        + _write("Show on the camera", "$(SOURCE_PV)", "$(SOURCE)", 20, 90, 200)
        + _label("the frame grabber's source $(SOURCE)", 20, 125, 340, 20),
    )


def _status() -> str:
    p = ioc.DIAGNOSTIC_PVS
    return f"""  <widget type="led" version="2.0.0">
    <name>current</name>
    <pv_name>{p["current"]}</pv_name>
    <x>760</x><y>14</y><width>20</width><height>20</height>
    <off_color>{_color((255, 150, 0))}</off_color>
    <on_color>{_color((0, 170, 0))}</on_color>
    <tooltip>green: the frame is of the magnets now; amber: the twin is running the new setting</tooltip>
  </widget>
""" + (
        _label("beam current", 785, 12, 90)
        + _label("frames", 880, 12, 50)
        + _update(p["frames"], 930, 12, 70, precision=0)
        + _label("x, y", 1010, 12, 70)
        + _update(p["x_mm"], 1080, 12, 70, precision=3)
        + _update(p["y_mm"], 1155, 12, 70, precision=3)
    )


def _trim(name: str, t: dict, d: dict) -> tuple:
    m = {"NAME": name}
    for a in ("x", "y"):
        p = d["magnets"][t[a]]["controls_information"]["PVs"]
        m.update(
            {
                f"{a.upper()}": t[a],
                f"{a.upper()}_BCTRL": p["bctrl"],
                f"{a.upper()}_BACT": p["bact"],
            }
        )
    return ("trim_controls.bob", m, 170)


def _trim_editor() -> str:
    b = _label("Trim: $(NAME)", 20, 10, 340, 28, bold=True)
    for i, a in enumerate(("X", "Y")):
        y = 50 + i * 60
        b += _label(f"$({a}) setpoint", 20, y, 130)
        b += _entry(f"$({a}_BCTRL)", 155, y)
        b += _label("readback", 20, y + 28, 130)
        b += _update(f"$({a}_BACT)", 155, y + 28)
    return _display("Trim $(NAME)", EDITOR[2], 170, b)


def _update(
    pv: str,
    x: int,
    y: int,
    w: int = 120,
    precision: int = 4,
    exponential=False,
    label=False,
) -> str:
    """A text update of `pv`: its value in decimal (exponential if `exponential`), or, if `label`, as the PV gives it
    (Phoebus's default format: an enum's state's label, as "Ready")."""
    return f"""  <widget type="textupdate" version="2.0.0">
    <name>update_{escape(pv)}</name>
    <pv_name>{escape(pv)}</pv_name>
    <x>{x}</x><y>{y}</y><width>{w}</width><height>22</height>
    <format>{0 if label else 2 if exponential else 1}</format>
    <precision>{precision}</precision>
    <precision_from_pv>false</precision_from_pv>
    <show_units>true</show_units>
  </widget>
"""


def _write(text: str, pv: str, value, x: int, y: int, w: int, active=None) -> str:
    """A button that writes `value` to `pv`; `active` (a rule's boolean expression of `pv`'s value, pv0) colors it
    `ACTIVE_COLOR` while true."""
    r = (
        ""
        if active is None
        else f"""
    <rules>
      <rule name="Active" prop_id="background_color" out_exp="false">
        <exp bool_exp="{escape(active)}">
          <value>{_color(ACTIVE_COLOR)}</value>
        </exp>
        <pv_name>{escape(pv)}</pv_name>
      </rule>
    </rules>"""
    )
    return f"""  <widget type="action_button" version="3.0.0">
    <name>write_{escape(text)}</name>
    <actions>
      <action type="write_pv">
        <pv_name>{escape(pv)}</pv_name>
        <value>{escape(str(value))}</value>
        <description>{escape(text)}</description>
      </action>
    </actions>
    <text>{escape(text)}</text>
    <x>{x}</x><y>{y}</y><width>{w}</width><height>25</height>{r}
  </widget>
"""


if __name__ == "__main__":
    main()
