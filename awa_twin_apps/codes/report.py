"""Runs the lattice codes at one state and writes an HTML report comparing them: the beamline, each code's beam at each
screen, the rms size and the energy along z, and a table of the screens' numbers against RF-Track's.

Each code's run is kept in OUT (`beam.save()`) and read back on the next report; `--rerun CODE` runs it again.

Usage: awa-lattice-report OUT [--state STATE.yaml] [--rerun CODE...] [--codes CODE...]

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib

import numpy

from awa_twin_apps.codes import beam, state as code_state

# The codes in the report's order (its series order: their colors follow): name -> label.
CODES = {
    "rftrack": "RF-Track (twin)",
    "opal": "OPAL",
    "impactt": "Impact-T",
    "after_solenoids": "OPAL→Cheetah after solenoids",
    "after_fieldmaps": "OPAL→Cheetah after field maps",
}
# The series colors, light and dark (the dataviz reference palette's first five slots, in order).
COLORS = (
    ("#2a78d6", "#3987e5"),
    ("#eb6834", "#d95926"),
    ("#1baf7a", "#199e70"),
    ("#eda100", "#c98500"),
    ("#e87ba4", "#d55181"),
)
# The beam images' bins a side, and their half-width in rms sizes of the largest beam at the screen.
IMAGE_BINS = 64
IMAGE_RMS = 3.0
# The beamline drawing's element colors by kind (recessive: the text tokens' greys and one accent).
KINDS = {
    "cavity": "cavity",
    "solenoid": "solenoid",
    "screen": "screen",
    "quadrupole": "quad",
    "corrector": "corrector",
}

# The page, a str.format template (its braces doubled).
_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>
:root {{ color-scheme: light; --surface: #fcfcfb; --ink: #0b0b0b; --ink-2: #52514e; --ink-3: #8a8983; --grid: #e7e6e1;
  --el: #b9b8b1; --accent: #6250d6; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ color-scheme: dark; --surface: #1a1a19;
  --ink: #f0efec; --ink-2: #c3c2b7; --ink-3: #8f8e86; --grid: #33332f; --el: #5d5c57; --accent: #9085e9; }} }}
:root[data-theme="dark"] {{ color-scheme: dark; --surface: #1a1a19; --ink: #f0efec; --ink-2: #c3c2b7; --ink-3: #8f8e86;
  --grid: #33332f; --el: #5d5c57; --accent: #9085e9; }}
body {{ margin: 0; background: var(--surface); color: var(--ink); font: 15px/1.45 system-ui, sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; padding: 16px; }}
h1 {{ font-size: 22px; margin: 8px 0 4px; }} h2 {{ font-size: 17px; margin: 28px 0 8px; }}
.muted, .notes {{ color: var(--ink-2); }} .notes li {{ margin: 2px 0; }}
svg {{ width: 100%; height: auto; }} .axis {{ stroke: var(--ink-3); stroke-width: 1; }}
.el {{ fill: var(--el); }} .el.screen {{ fill: var(--ink-2); }} .el.cavity {{ fill: var(--el); }}
.handover {{ stroke: var(--accent); stroke-width: 2; stroke-dasharray: 4 3; }}
.lbl {{ fill: var(--ink-2); font-size: 11px; }}
.plot {{ width: 100%; height: 340px; }} .plot.short {{ height: 280px; }} .images {{ width: 100%; }}
.tablewrap {{ overflow-x: auto; }} table {{ border-collapse: collapse; font-size: 14px; }}
th, td {{ padding: 3px 10px; border-bottom: 1px solid var(--grid); text-align: left; }} .num {{ text-align: right;
  font-variant-numeric: tabular-nums; }}
@media print {{ @page {{ size: 14in 11in; margin: 0.4in; }} h2, h3 {{ break-after: avoid; }}
  figure, table, tr, .plot, .js-plotly-plot {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<main>
<h1>{title}</h1>
<p class="muted">The same AWA lattice in each code at one machine state ({state}), every code from the same cathode
bunch ({particles} macroparticles, {charge:g} pC, the twin's laser). RF-Track's element positions are the reference;
OPAL's and Impact-T's lattices end at YAG4.</p>
<ul class="notes">{notes}</ul>

<h2>The cathode bunch</h2>
<p class="muted">Every code starts from this bunch, one file in the openPMD-beamphysics <code>ParticleGroup</code> form:
an array per coordinate of the macroparticles, x, y, z [m], px, py, pz [eV/c], t [s], weight (charge [C]) and status.
It is the twin's own laser (its RF-Track generator: a uniform round spot, a 6 ps plateau with short edges, Fermi-Dirac
momenta), drawn once from a fixed seed.</p>
<ul class="notes">{cathode}</ul>
<div class="plot short" id="cathode"></div>

<h2>Beamline</h2>
<p class="muted">Cavities (tall), solenoids, quads, correctors and screens to scale; the dashed lines are where OPAL hands
its beam to Cheetah.</p>
{beamline}

<h2>Beam size along z</h2>
<div class="plot" id="rms"></div>
<h2>Energy along z</h2>
<div class="plot" id="energy"></div>

<h2>Beam at each screen</h2>
<p class="muted">Each code's macroparticles at the screen, binned on one grid per screen (±3 rms of its largest beam),
each scaled to its own peak; x across, y up.</p>
<div class="images" id="images"></div>

<h2>The screens' numbers</h2>
<p class="muted">"size / RF-Track" is the mean of the x and y rms ratios.</p>
<div class="tablewrap">{table}</div>
</main>
<script>
const D = {data};
const dark = () => matchMedia("(prefers-color-scheme: dark)").matches && document.documentElement.dataset.theme !== "light"
  || document.documentElement.dataset.theme === "dark";
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function layout(y) {{
  const ink = css("--ink-2"), grid = css("--grid");
  return {{ paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: {{ color: ink, size: 12 }},
    margin: {{ l: 56, r: 12, t: 8, b: 40 }}, hovermode: "x unified", legend: {{ orientation: "h", y: 1.12 }},
    xaxis: {{ title: "z [m]", gridcolor: grid, zeroline: false }}, yaxis: {{ title: y, gridcolor: grid, zeroline: false }} }};
}}
function color(c) {{ return dark() ? c.dark : c.light; }}
function lines(id, keys, y) {{
  const t = [];
  for (const c of D.codes) {{
    const e = D.envelope[c.key];
    for (const [k, dash, suffix] of keys)
      t.push({{ x: e.z_m, y: e[k], name: c.label + suffix, legendgroup: c.key, showlegend: suffix === keys[0][2],
        mode: "lines", line: {{ color: color(c), width: 2, dash }},
        hovertemplate: `${{c.label}}${{suffix}}: %{{y:.3f}}<extra></extra>` }});
  }}
  Plotly.react(id, t, layout(y), {{ responsive: true, displayModeBar: false }});
}}
function images() {{
  const screens = Object.keys(D.images), codes = D.codes.filter((c) => screens.some((s) => D.images[s][c.key]));
  const t = [], ann = [], n = screens.length, m = codes.length, gap = 0.02;
  const lay = {{ paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: {{ color: css("--ink-2"), size: 11 }},
    margin: {{ l: 60, r: 8, t: 40, b: 8 }}, height: 150 * n + 50, showlegend: false }};
  const hue = dark() ? ["#1a1a19", "#9085e9"] : ["#fcfcfb", "#3d2fa8"];
  screens.forEach((s, i) => codes.forEach((c, j) => {{
    const k = i * m + j + 1, im = D.images[s][c.key], ax = k === 1 ? "" : k;
    lay[`xaxis${{ax}}`] = {{ domain: [j / m + gap, (j + 1) / m - gap], showticklabels: false, showgrid: false,
      zeroline: false, anchor: `y${{ax}}` }};
    lay[`yaxis${{ax}}`] = {{ domain: [1 - (i + 1) / n + gap, 1 - i / n - gap], showticklabels: false, showgrid: false,
      zeroline: false, anchor: `x${{ax}}`, scaleanchor: `x${{ax}}` }};
    if (i === 0) ann.push({{ text: c.label, xref: "paper", yref: "paper", x: (j + 0.5) / m, y: 1, yanchor: "bottom",
      showarrow: false, font: {{ size: 11 }} }});
    if (j === 0) ann.push({{ text: s, xref: "paper", yref: "paper", x: 0, xanchor: "right", y: 1 - (i + 0.5) / n,
      showarrow: false, font: {{ size: 12 }} }});
    if (!im) return;
    t.push({{ type: "heatmap", z: im.z, x0: im.x0, dx: im.dx, y0: im.x0, dy: im.dx, xaxis: `x${{ax}}`, yaxis: `y${{ax}}`,
      colorscale: [[0, hue[0]], [1, hue[1]]], showscale: false,
      hovertemplate: `${{s}} ${{c.label}}<br>x %{{x:.2f}} mm, y %{{y:.2f}} mm: %{{z:.2f}}<extra></extra>` }});
  }}));
  lay.annotations = ann;
  Plotly.react("images", t, lay, {{ responsive: true, displayModeBar: false }});
}}
function cathode() {{
  const c = D.cathode, ink = css("--ink-2"), grid = css("--grid"), blue = dark() ? "#3987e5" : "#2a78d6";
  const hue = dark() ? ["#1a1a19", "#9085e9"] : ["#fcfcfb", "#3d2fa8"];
  const ax = (title, d, extra = {{}}) => ({{ title, domain: d, gridcolor: grid, zeroline: false, ...extra }});
  const bar = (h, xa, ya, what, unit) => ({{ type: "bar", x: h.x, y: h.y, xaxis: xa, yaxis: ya, marker: {{ color: blue }},
    hovertemplate: `${{what}} %{{x:.3f}} ${{unit}}: %{{y:.2f}} of the peak<extra></extra>` }});
  Plotly.react("cathode", [
    {{ type: "heatmap", z: c.xy.z, x0: c.xy.x0, dx: c.xy.dx, y0: c.xy.x0, dy: c.xy.dx, colorscale: [[0, hue[0]], [1, hue[1]]],
      showscale: false, hovertemplate: "x %{{x:.2f}} mm, y %{{y:.2f}} mm: %{{z:.2f}}<extra></extra>" }},
    bar(c.t, "x2", "y2", "t", "ps"), bar(c.k, "x3", "y3", "kinetic energy", "eV"),
  ], {{ paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: {{ color: ink, size: 12 }}, showlegend: false,
    margin: {{ l: 56, r: 12, t: 28, b: 44 }}, bargap: 0.08,
    xaxis: ax("x [mm]", [0, 0.26]), yaxis: ax("y [mm]", [0, 1], {{ scaleanchor: "x" }}),
    xaxis2: ax("emission time [ps]", [0.36, 0.66]), yaxis2: ax("of the peak", [0, 1], {{ anchor: "x2" }}),
    xaxis3: ax("kinetic energy [eV]", [0.74, 1]), yaxis3: ax("", [0, 1], {{ anchor: "x3" }}),
    annotations: [["spot", 0.13], ["emission", 0.51], ["momenta", 0.87]].map(([t, x]) => ({{ text: t, x, y: 1.06,
      xref: "paper", yref: "paper", showarrow: false, font: {{ size: 12 }} }})) }},
    {{ responsive: true, displayModeBar: false }});
}}
function draw() {{
  cathode();
  lines("rms", [["rms_x_mm", "solid", " x"], ["rms_y_mm", "dot", " y"]], "rms [mm]");
  lines("energy", [["energy_mev", "solid", ""]], "kinetic energy [MeV]");
  images();
}}
draw();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
</script>
</body>
</html>
"""


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "out", type=pathlib.Path, help="the directory the runs and report.html go in"
    )
    p.add_argument(
        "--state",
        type=pathlib.Path,
        help=f"the machine state (default {code_state.DEFAULT.name})",
    )
    p.add_argument("--codes", nargs="+", choices=list(CODES), default=list(CODES))
    p.add_argument("--rerun", nargs="+", choices=list(CODES), default=[])
    a = p.parse_args()
    s = code_state.load(a.state)
    r = runs(s, a.out, a.codes, a.rerun)
    f = a.out / "report.html"
    f.write_text(page(s, r, code_state.cathode(s, a.out)))
    print(f"wrote {f}")


def page(state: dict, results: dict, cathode) -> str:
    """The report of `results` {code: beam.Result} at `state`, from the cathode file `cathode`, as one HTML page."""
    c, facts = _cathode(cathode)
    data = {
        "cathode": c,
        "codes": [
            {"key": k, "label": CODES[k], "light": COLORS[i][0], "dark": COLORS[i][1]}
            for i, k in enumerate(CODES)
            if k in results
        ],
        "envelope": {
            k: {n: numpy.round(v, 4).tolist() for n, v in r.envelope.items()}
            for k, r in results.items()
        },
        "images": _images(state, results),
    }
    return _TEMPLATE.format(
        title="AWA lattice codes compared",
        state=html.escape(state["name"]),
        notes="".join(
            f"<li><b>{html.escape(CODES[k])}</b>: {html.escape(r.note)}; {r.seconds:.0f} s</li>"
            for k, r in results.items()
        ),
        beamline=_beamline(state),
        cathode=facts,
        table=_table(state, results),
        data=json.dumps(data, separators=(",", ":")),
        charge=state["charge_pc"],
        particles=state["particles"],
    )


def runs(state: dict, out: pathlib.Path, codes: list, rerun: list) -> dict:
    """{code: beam.Result} of `codes` at `state`, each read from `out` if it was run, else run and kept."""
    from awa_twin_apps.codes import hybrid, impactt, opal, rftrack

    out = pathlib.Path(out)
    c = code_state.cathode(state, out)
    res = {}
    for k in codes:
        p = out / k / "result"
        r = None if k in rerun else beam.load(p)
        if r is None:
            print(f"running {CODES[k]}...", flush=True)
            p.parent.mkdir(parents=True, exist_ok=True)
            if k == "rftrack":
                r = rftrack.run(state, c)
            elif k == "opal":
                r = opal.run(state, c, out / "opal")
            elif k == "impactt":
                r = impactt.run(state, c, out / "impactt")
            else:
                r = hybrid.run(state, c, out, k)
            beam.save(r, p)
        res[k] = r
    return res


def _beamline(state: dict) -> str:
    """The beamline as an SVG: the elements to scale along z, the screens named, the handovers marked."""
    from awa_twin_apps import layout

    e = layout.elements(code_state.TWIN_DIR)
    end = max(x["z_m"] + x.get("width_m", 0) for x in e)
    w, h, pad = 1000.0, 90.0, 10.0

    def _x(z):
        return pad + (w - 2 * pad) * z / end

    s = [f'<line class="axis" x1="{_x(0)}" y1="45" x2="{_x(end)}" y2="45"/>']
    for x in e:
        k = KINDS.get(x["kind"])
        if not k:
            continue
        a, b = _x(x["z_m"]), _x(x["z_m"] + x.get("width_m", 0.05))
        hh = {"cavity": 16, "solenoid": 11, "quad": 9, "corrector": 5, "screen": 20}[k]
        s.append(
            f'<rect class="el {k}" x="{a:.1f}" y="{45 - hh}" width="{max(b - a, 1.5):.1f}" height="{2 * hh}">'
            f'<title>{html.escape(x["name"])} {x["z_m"]:.3f} m</title></rect>'
        )
        if k == "screen":
            s.append(
                f'<text class="lbl" x="{a:.1f}" y="82" text-anchor="middle">{html.escape(x["name"])}</text>'
            )
    for n, z in state["handover_m"].items():
        s.append(
            f'<line class="handover" x1="{_x(z):.1f}" y1="6" x2="{_x(z):.1f}" y2="66"/>'
            f'<text class="lbl" x="{_x(z) + 3:.1f}" y="12">{html.escape(CODES[n].split(" ", 2)[-1])}</text>'
        )
    return f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="The beamline from the cathode to YAG7">{"".join(s)}</svg>'


def _cathode(path) -> tuple:
    """(the cathode bunch's histograms for the page: its spot (x, y), emission times, kinetic energies; its facts as
    an HTML list)."""
    from awa_twin_apps import laser

    p = laser.load(path)
    w = p.weight
    x, y = p.x * 1e3, p.y * 1e3
    half = 1.05 * max(abs(x).max(), abs(y).max())
    e = numpy.linspace(-half, half, IMAGE_BINS + 1)
    h = numpy.histogram2d(y, x, bins=(e, e), weights=w)[0]
    t = (p.t - p.t.min()) * 1e12
    m = beam.M_E_MEV * 1e6
    k = numpy.sqrt(p.px**2 + p.py**2 + p.pz**2 + m**2) - m

    def _hist(v, weights, n=60):
        c, b = numpy.histogram(v, bins=n, weights=weights)
        return {
            "x": numpy.round((b[:-1] + b[1:]) / 2, 4).tolist(),
            "y": numpy.round(c / c.max(), 4).tolist(),
        }

    data = {
        "xy": {
            "x0": float(e[0] + (e[1] - e[0]) / 2),
            "dx": float(e[1] - e[0]),
            "z": numpy.round(h / h.max(), 3).tolist(),
        },
        "t": _hist(t, w),
        # the last 0.5% left out: the Fermi-Dirac tail would squeeze the rest into a few bins
        "k": _hist(k[k < numpy.percentile(k, 99.5)], w[k < numpy.percentile(k, 99.5)]),
    }
    f = [
        (
            "macroparticles",
            f"{len(p)}, {abs(w.sum()) * 1e12:.0f} pC ({abs(w[0]) * 1e15:.1f} fC each)",
        ),
        (
            "at",
            f"z = {p.z.mean() * 1e3:.0f} mm, the cathode, for all; each leaves it at its own time t",
        ),
        (
            "spot",
            f"rms x {x.std():.3f} mm, y {y.std():.3f} mm, radius {numpy.hypot(x, y).max():.2f} mm",
        ),
        ("emission", f"over {numpy.ptp(t):.2f} ps, rms {t.std():.2f} ps"),
        (
            "kinetic energy",
            f"mean {k.mean():.3f} eV, rms {k.std():.3f} eV (photon energy less the work function)",
        ),
    ]
    return data, "".join(
        f"<li><b>{html.escape(a)}</b>: {html.escape(b)}</li>" for a, b in f
    )


def _images(state: dict, results: dict) -> dict:
    """{screen: {code: {x0, dx, z (bins x bins, as fractions of the peak)}}}, on one grid per screen."""
    res = {}
    for n in state["screens"]:
        have = {
            k: r.screens[n]
            for k, r in results.items()
            if n in r.screens and r.screens[n].stats()
        }
        if not have:
            continue
        half = IMAGE_RMS * max(
            max(p.stats()["rms_x_mm"], p.stats()["rms_y_mm"]) for p in have.values()
        )
        e = numpy.linspace(-half, half, IMAGE_BINS + 1)
        res[n] = {}
        for k, p in have.items():
            h = numpy.histogram2d(p.y * 1e3, p.x * 1e3, bins=(e, e))[0]
            res[n][k] = {
                "x0": float(e[0] + (e[1] - e[0]) / 2),
                "dx": float(e[1] - e[0]),
                "z": numpy.round(h / max(h.max(), 1), 3).tolist(),
            }
    return res


def _table(state: dict, results: dict) -> str:
    """The screens' rms x, y [mm] and energy [MeV] by code, each size's ratio to RF-Track's."""
    rows = []
    for n in state["screens"]:
        ref = results.get("rftrack") and results["rftrack"].screens.get(n)
        ref = ref.stats() if ref else None
        for k, r in results.items():
            p = r.screens.get(n)
            st = p.stats() if p else None
            if not st:
                continue
            ratio = (
                ""
                if not ref
                else f"{(st['rms_x_mm'] / ref['rms_x_mm'] + st['rms_y_mm'] / ref['rms_y_mm']) / 2:.3f}"
            )
            rows.append(
                f"<tr><td>{n}</td><td>{html.escape(CODES[k])}</td><td class=num>{st['rms_x_mm']:.3f}</td>"
                f"<td class=num>{st['rms_y_mm']:.3f}</td><td class=num>{ratio}</td><td class=num>{st['energy_mev']:.2f}</td>"
                f"<td class=num>{st['n']}</td></tr>"
            )
    return (
        "<table><thead><tr><th>Screen</th><th>Code</th><th class=num>rms x [mm]</th><th class=num>rms y [mm]</th>"
        "<th class=num>size / RF-Track</th><th class=num>energy [MeV]</th><th class=num>particles</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


if __name__ == "__main__":
    main()
