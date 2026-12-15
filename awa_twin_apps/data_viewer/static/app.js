"use strict";
const $ = (id) => document.getElementById(id);
// The image viewer's page (awa_twin_apps.image_viewer) is this one's dataset, step and frame panel alone: no table of every
// step, the step's flags and trust from its own fit (`trust` of its /api/step answer), and the step shown again when the
// server reloads its analysis.
const IMAGES = document.body.dataset.app === "images";
const SYNOPTIC = { width: 1200, pad: 30, beamY: 110, minBox: 8, gap: 3, labelPitch: 13 };
const BACKGROUNDS = ["auto", "away", "block", "dataset", "file", "none"];
// The image viewer starts with the background last chosen on it (kept in the browser), else `away`, the light that stays
// while the beam moves taken off; the data viewer with `auto`. An address's `bg` wins (`readUrl()`).
const BG_KEY = "awa-image-viewer-bg";
function storedBackground() {
  try { const v = localStorage.getItem(BG_KEY); return BACKGROUNDS.includes(v) ? v : null; } catch (e) { return null; }
}
// `coords`: the frame the improved image is drawn in (`setFrame()`); `frame` is the step on view (its /api/step answer)
const state = { coords: "camera", profile: "cut", bg: IMAGES ? storedBackground() || "away" : "auto", view: "clean", shot: -1, beamline: [], datasets: [], scan: null, table: null, step: 0, picked: new Set(), timer: null, seq: 0 };

async function api(path) {
  const r = await fetch(path);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

function status(text) { $("status").textContent = text || ""; }

function fmt(v) {
  if (v === null || v === undefined) return "";
  const a = Math.abs(v);
  return a !== 0 && (a < 1e-3 || a >= 1e6) ? v.toExponential(3) : String(Math.round(v * 1e4) / 1e4);
}

function dataset() { return state.datasets.find((d) => d.scan === state.scan); }

// A value varies if it moves by more than 0.5 % of its size and 0.005, so readback jitter does not count.
function varying(values) {
  const v = values.filter((x) => x !== null);
  if (v.length < 2) return false;
  const lo = Math.min(...v), hi = Math.max(...v);
  return hi - lo > Math.max(0.005 * Math.max(Math.abs(lo), Math.abs(hi)), 0.005);
}

function xValues() {
  const t = state.table, x = $("xaxis").value;
  if (x === "index") return t.value.map((_, i) => i);
  if (x === "time") return t.time.map((s) => new Date(s * 1000));
  return t.value;
}

function xLabel() {
  const d = dataset(), x = $("xaxis") ? $("xaxis").value : "value";
  return x === "index" ? "step" : x === "time" ? "time" : (d.setting || "value");
}

// The elements' x [px] and width: each at its true position unless that would overlap the one
// before it or crowd its rotated name, when it is pushed right.
function place(elements, pxPerM, x0) {
  const order = [...elements].sort((a, b) => (a.z_m - a.width_m / 2) - (b.z_m - b.width_m / 2));
  const out = [];
  let prev = null;
  for (const e of order) {
    const w = Math.max(Math.round(e.width_m * pxPerM), SYNOPTIC.minBox);
    let x = x0 + Math.round(e.z_m * pxPerM) - Math.floor(w / 2);
    if (prev) x = Math.max(x, prev.x + prev.w + SYNOPTIC.gap, prev.x + SYNOPTIC.labelPitch);
    prev = { e, x, w };
    out.push(prev);
  }
  return out;
}

function esc(t) { return String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }

function drawSynoptic() {
  const els = state.beamline, svg = $("synoptic");
  if (!svg) return;
  $("synoptic-section").hidden = !els.length;
  if (!els.length) return;
  const d = dataset(), t = state.table, i = state.step;
  const lo = Math.min(...els.map((e) => e.z_m - e.width_m / 2)), hi = Math.max(...els.map((e) => e.z_m + e.width_m / 2));
  const pxPerM = (SYNOPTIC.width - 2 * SYNOPTIC.pad) / (hi - lo);
  const placed = place(els, pxPerM, SYNOPTIC.pad - lo * pxPerM);
  const last = placed[placed.length - 1];
  const w = Math.max(SYNOPTIC.width, last.x + last.w + SYNOPTIC.pad), y = SYNOPTIC.beamY;
  let s = `<line class="beam" x1="${SYNOPTIC.pad}" y1="${y}" x2="${w - SYNOPTIC.pad}" y2="${y}"/>`;
  for (const { e, x, w: bw } of placed) {
    const keys = e.pvs.filter((k) => t && k in t.pvs);
    const varied = keys.filter((k) => varying(t.pvs[k]));
    const camera = e.camera && d.screen === e.camera;
    const cls = ["el", e.kind, varied.length ? "scanned" : "", camera ? "camera" : "", e.pvs.length || e.camera ? "" : "nodata"].join(" ");
    const tip = [`${e.name} (${e.kind}, zone ${e.zone}), z = ${e.z_m.toFixed(3)} m`];
    for (const k of keys) tip.push(`${k}: ${fmt(t.pvs[k][i])}` + (varying(t.pvs[k]) ? " (varied)" : ""));
    if (e.camera) tip.push(`camera screen ${e.camera}` + (camera ? ": this dataset's" : ""));
    if (!e.pvs.length && !e.camera) tip.push("no device in the data");
    const cx = x + bw / 2;
    s += `<g class="${varied.length ? "clickable" : ""}" data-keys="${esc(varied.join("|"))}"><title>${esc(tip.join("\n"))}</title>`;
    s += `<rect class="${cls}" x="${x}" y="${y - 12}" width="${bw}" height="24" rx="3"/>`;
    s += `<text x="${cx}" y="${y - 20}" transform="rotate(-90 ${cx} ${y - 20})">${esc(e.name)}</text></g>`;
  }
  svg.setAttribute("viewBox", `0 0 ${w} 150`);
  svg.style.minWidth = `${w}px`;
  svg.innerHTML = s;
  svg.querySelectorAll("g.clickable").forEach((g) => {
    g.onclick = () => { g.dataset.keys.split("|").forEach((k) => state.picked.add(k)); drawPicker(); drawValues(); };
  });
}

// What the frame shows: a view of the step (the mean of its shots, or the stack of its good shots) or, in
// `shots`, one shot's clean frame with that shot's numbers.
const VIEWS = {
  raw: "the camera's frames as saved: the mean of the shots, or one shot with its numbers below",
  processed: "the image as processed by awa_tools (AWAImageProcessor, as the measurement saw it), saved in the file: already clipped at 0",
  background: "the file's own background",
  clean: "the mean of the shots, background removed and smoothed; the beam is found here",
  fit: "the image the fits and the twin viewer use, kept by awa-preprocess: the good shots stacked as in improved, with the dataset's beam-away background and the hot and dead pixels fixed, in the camera's pixels at full resolution, masked outside the screen as the fit is; the page's frame, background and other options do not change it. The cross, the beam's position and the trust are the calibration's, found with only the frame's level taken off (beam-away can hold a beam that sat still, and widens beams near the screen's edge); the sizes and the dashed ellipse are this image's",
  improved: "the good shots, cleaned, shifted to one position and averaged; the white line is where it is half its peak, the orange line the saturated area, the dashed ellipse the Gaussian fit (2 sigma; none if the beam is wider than the screen); saturated pixels are left out of the fit and shown as the camera read them",
};

// Whether the beam's stats could be had for the frame `r` (an /api/step answer): the reticle and the outline are drawn only
// then. A shot is a beam if it has a position; the improved view needs its Gaussian fit too; the other views of a step need the
// table (once it is loaded), or the step's own trust, not to say `no beam` or `no fit` for it.
function beamDetected(r) {
  if (!r.position) return false;
  if (STACKED.includes(state.view)) return !!r.fit;
  const f = tableFlags(r);
  return !(f && (f.includes("no beam") || f.includes("no fit")));
}

// The views that show the clean frame, where the beam is found, and so depend on its background.
const FOUND_IN = ["clean", "improved"];

// The views of the improved stack: `fit` the one the fits use, its options fixed.
const STACKED = ["improved", "fit"];

// How long [ms] Play shows each step once it is drawn.
const PLAY_MS = 800;

// A shot of the step is on view: in the raw view, with one picked (`state.shot` -1 is the mean of the shots).
function oneShot() { return state.view === "raw" && state.shot >= 0; }

// The frame's plot keeps its place whatever the color scale's labels: the plot ends at `FRAME_DOMAIN` of the width and the
// color bar sits in the space after it (left to itself, the plot narrows when the labels get longer, 500 to 1000).
const FRAME_DOMAIN = 0.86;
const COLORBAR = { thickness: 10, x: FRAME_DOMAIN + 0.02, xanchor: "left" };

// Where the frame on view, `r` (an /api/step answer), puts things: its pixels' coordinates (`xs`, `ys`), the screen's circle
// (`cx`, `cy`, `R`), the beam's position (`pos`, {x, y}), the indices of the image at a coordinate (`ix`, `iy`), the axes' titles and
// whether y runs down. The camera's frame is its pixels (rows down); the beam's (`r.frame` "beam", the improved view with the
// beam-frame toggle on) is mm, x across and y up, the camera's turn taken back (`r.axes`: the server resampled it for the eye).
function geom(r) {
  const k = r.downsample, ny = r.image.length, nx = r.image[0].length, clamp = (v, n) => Math.min(Math.max(v, 0), n - 1);
  if (r.frame === "beam") {
    const a = r.axes, b = r.beam_position;
    return {
      beam: true, xs: [...Array(nx).keys()].map((i) => a.x0 + i * a.dx), ys: [...Array(ny).keys()].map((i) => a.y0 + i * a.dy),
      cx: 0, cy: 0, R: r.radius ? r.radius * r.pixel_mm : null, pos: b ? { x: b.x, y: b.y } : null,
      ix: (x) => clamp(Math.round((x - a.x0) / a.dx), nx), iy: (y) => clamp(Math.round((y - a.y0) / a.dy), ny),
      xTitle: "x [mm] (the beam's frame)", yTitle: "y [mm]", unit: "mm",
    };
  }
  const p = r.position;
  return {
    beam: false, xs: [...Array(nx).keys()].map((i) => (i + 0.5) * k), ys: [...Array(ny).keys()].map((i) => (i + 0.5) * k),
    cx: r.center ? r.center[1] : null, cy: r.center ? r.center[0] : null, R: r.radius || null, pos: p ? { x: p.column, y: p.row } : null,
    ix: (x) => clamp(Math.floor(x / k), nx), iy: (y) => clamp(Math.floor(y / k), ny),
    xTitle: "column [px]", yTitle: "row [px]", unit: "px",
  };
}

// The fit's 2-sigma ellipse in the frame on view: the camera's from its sigmas and angle, the beam's from its size matrix
// (`sizes.fit`) about its center there (`fit_center`).
function fitEllipse(r, g) {
  const pts = [];
  if (g.beam) {
    if (!(r.sizes && r.fit_center)) return null;
    const m = r.sizes.fit, tr = m.xx + m.yy, det = m.xx * m.yy - m.xy * m.xy, d = Math.sqrt(Math.max(tr * tr / 4 - det, 0));
    const l1 = tr / 2 + d, l2 = Math.max(tr / 2 - d, 0), ph = 0.5 * Math.atan2(2 * m.xy, m.xx - m.yy);
    for (let i = 0; i <= 64; i++) {
      const t = (2 * Math.PI * i) / 64, u = 2 * Math.sqrt(l1) * Math.cos(t), w = 2 * Math.sqrt(l2) * Math.sin(t);
      pts.push([r.fit_center.x + u * Math.cos(ph) - w * Math.sin(ph), r.fit_center.y + u * Math.sin(ph) + w * Math.cos(ph)]);
    }
    return pts;
  }
  const f = r.fit, a1 = f.sigma_major, a2 = f.sigma_minor, ph = f.angle;
  for (let i = 0; i <= 64; i++) { const t = (2 * Math.PI * i) / 64, u = 2 * a1 * Math.cos(t), w = 2 * a2 * Math.sin(t); pts.push([f.column + u * Math.cos(ph) - w * Math.sin(ph), f.row + u * Math.sin(ph) + w * Math.cos(ph)]); }
  return pts;
}

// The image as drawn: below 0 shown as 0 with "clip at 0" checked (for the eye: the noise about a background taken off is
// half below it, and the analysis keeps it so: clipping would add to every size and count).
function shown(image) {
  return $("clip").checked && FOUND_IN.includes(state.view) ? image.map((row) => row.map((x) => (x === null ? null : Math.max(x, 0)))) : image;
}

// `r` is the /api/step answer, or null (with `why`) if the step has no such image.
function drawFrame(r, why) {
  const div = $("plot-frame");
  if (!r) {
    Plotly.purge(div);
    div.innerHTML = `<div class="nodata">${esc(why)}</div>`;
    return;
  }
  div.querySelector(".nodata")?.remove();
  const g = geom(r), xs = g.xs, ys = g.ys;
  const shapes = [], traces = [{ type: "heatmap", x: xs, y: ys, z: shown(r.image), colorscale: "Viridis", colorbar: COLORBAR }];
  if (g.R) shapes.push({ type: "circle", xref: "x", yref: "y", x0: g.cx - g.R, x1: g.cx + g.R, y0: g.cy - g.R, y1: g.cy + g.R, line: { color: "#d64545", width: 1 } });
  if (STACKED.includes(state.view) && beamDetected(r)) {
    // the beam's outline: where the image is half its peak, inside the screen (with the mask off the holder's ring and
    // strip are in the frame, and would be outlined too)
    const inside = (iy, ix) => !g.R || Math.hypot(ys[iy] - g.cy, xs[ix] - g.cx) < 0.95 * g.R;
    // 0, not null, off the screen: below the half peak, so no line there, and Plotly's contour fails ("findEmpties iterated
    // with no new neighbors") on a full-resolution frame with large empty areas
    const z = r.image.map((row, iy) => row.map((x, ix) => (inside(iy, ix) && x !== null ? x : 0)));
    // a loop, not Math.max(...): a full-resolution frame has more pixels than a call takes arguments
    let peak = -Infinity;
    for (const row of z) for (const x of row) if (x !== null && x > peak) peak = x;
    if (peak > 0) traces.push({ type: "contour", x: xs, y: ys, z, showscale: false, hoverinfo: "skip", ncontours: 1, contours: { coloring: "none", start: 0.5 * peak, end: 0.5 * peak, size: peak }, line: { color: "#ffffff", width: 2 } });
  }
  if (STACKED.includes(state.view) && r.saturated && r.saturated.some((row) => row.some((x) => x >= 0.5))) {
    // the saturated area: the pixels the camera clipped in half of the shots or more, left out of the fit
    traces.push({ type: "contour", x: xs, y: ys, z: r.saturated, showscale: false, hoverinfo: "skip", ncontours: 1, contours: { coloring: "none", start: 0.5, end: 0.5, size: 1 }, line: { color: "#e8590c", width: 2 } });
  }
  const e = r.fit ? fitEllipse(r, g) : null;
  if (e) traces.push({ type: "scatter", mode: "lines", x: e.map((q) => q[0]), y: e.map((q) => q[1]), line: { color: "#ffffff", width: 2, dash: "dash" }, hoverinfo: "skip" });
  // the beam is found on the clean frame: the views of the camera's own images (raw, the file's processed and background) do not
  // get its cross, which would move with a background they do not use
  if (g.pos && beamDetected(r) && (FOUND_IN.includes(state.view) || state.view === "fit")) {
    traces.push({ type: "scatter", mode: "markers", x: [g.pos.x], y: [g.pos.y], marker: { symbol: "cross-thin-open", size: 16, color: "#ffffff", line: { color: "#ffffff", width: 2 } }, hoverinfo: "skip" });
  }
  const xr = g.beam ? [xs[0], xs[xs.length - 1]] : [0, r.shape[1]];
  const yr = g.beam ? [ys[ys.length - 1], ys[0]] : [r.shape[0], 0];
  Plotly.react(div, traces, {
    margin: { l: 45, r: 10, t: 6, b: 38 }, showlegend: false, shapes,
    xaxis: { title: g.xTitle, range: xr, constrain: "domain", domain: [0, FRAME_DOMAIN] },
    yaxis: { title: g.yTitle, range: yr, scaleanchor: "x" },
    paper_bgcolor: "rgba(0,0,0,0)", font: { color: getComputedStyle(document.body).color },
    uirevision: state.scan + state.view + r.frame,
  }, { responsive: true });
}

// The step's flags with the ones that need the neighboring steps (`no fit`, `jump`): its own trust's (the image viewer's), else
// the table's once it is loaded; null if neither is known.
function tableFlags(r) {
  if (r && r.trust) return r.trust.flags;
  return (state.table && state.table.flags[state.step]) || null;
}

// The x profile (across the columns) and y profile (across the rows) of the frame on view, `r` (an /api/step answer): `cut` is the
// row and the column through the beam's position (the screen's center without one), `sum` the frame summed over its rows and over
// its columns; only the pixels inside the screen's circle, masked or not. The frame is the one sent, block-averaged by `r.downsample`.
function drawProfile(r) {
  const div = $("plot-profile");
  if (!r) { Plotly.purge(div); $("profile-note").textContent = ""; return; }
  // only the screen: the pixels inside the circle the beam is measured in (`MASK_FRACTION` of its radius), whether the frame
  // is masked or not
  const g = geom(r), k = r.downsample, nx = g.xs.length, p = g.pos;
  const inside = (i, j) => !g.R || Math.hypot(g.ys[i] - g.cy, g.xs[j] - g.cx) < MASK_FRACTION * g.R;
  const z = shown(r.image).map((row, i) => row.map((x, j) => (inside(i, j) && x !== null ? x : null)));
  const at = p || (g.R ? { x: g.cx, y: g.cy } : null);
  let xs, ys, note;
  if (state.profile === "sum") {
    const add = (a) => { const v = a.filter((x) => x !== null); return v.length ? v.reduce((s, x) => s + x, 0) : null; };
    xs = [...Array(nx).keys()].map((j) => add(z.map((row) => row[j])));
    ys = z.map(add);
    note = "summed over the frame";
  } else if (at) {
    const i = g.iy(at.y), j = g.ix(at.x), f = (v) => v.toFixed(g.beam ? 2 : 0);
    xs = z[i]; ys = z.map((row) => row[j]);
    note = (g.beam ? `y ${f(at.y)} and x ${f(at.x)} mm` : `row ${Math.round(at.y)} and column ${Math.round(at.x)}`)
      + (p ? ", through the beam" : ", through the screen's center (no beam)") + (k > 1 ? ` (${k} px wide)` : "");
  } else { Plotly.purge(div); $("profile-note").textContent = "no position to cut through"; return; }
  $("profile-note").textContent = note;
  const mark = (axis, v) => ({ type: "line", xref: axis, yref: "paper", x0: v, x1: v, y0: 0, y1: 1, line: { color: "#c2570c", width: 1, dash: "dot" } });
  const span = (a) => [Math.min(a[0], a[a.length - 1]), Math.max(a[0], a[a.length - 1])];
  Plotly.react(div, [
    { type: "scatter", mode: "lines", x: g.xs, y: xs, line: { color: "#3b6fb6", width: 1.5 }, hovertemplate: `${g.beam ? "x" : "column"} %{x:.${g.beam ? 2 : 0}f}: %{y:.1f}<extra></extra>` },
    { type: "scatter", mode: "lines", x: g.ys, y: ys, xaxis: "x2", yaxis: "y2", line: { color: "#3b6fb6", width: 1.5 }, hovertemplate: `${g.beam ? "y" : "row"} %{x:.${g.beam ? 2 : 0}f}: %{y:.1f}<extra></extra>` },
  ], {
    grid: { rows: 1, columns: 2, pattern: "independent" }, showlegend: false, margin: { l: 50, r: 10, t: 22, b: 38 },
    xaxis: { title: g.xTitle, range: g.beam ? span(g.xs) : [0, r.shape[1]] }, xaxis2: { title: g.yTitle, range: g.beam ? span(g.ys) : [0, r.shape[0]] },
    annotations: [
      { text: "x profile", xref: "x domain", yref: "y domain", x: 0, y: 1.08, showarrow: false, xanchor: "left" },
      { text: "y profile", xref: "x2 domain", yref: "y2 domain", x: 0, y: 1.08, showarrow: false, xanchor: "left" },
    ],
    shapes: p ? [mark("x", p.x), mark("x2", p.y)] : [],
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", font: { color: getComputedStyle(document.body).color },
  }, { responsive: true });
}

// The fraction of the screen's radius inside which the beam is measured (`MASK_FRACTION` of the server).
const MASK_FRACTION = 0.95;

// How the profiles are made: `cut` or `sum`, its button marked.
function setProfile(v) {
  state.profile = v;
  document.querySelectorAll("#profile button").forEach((b) => { b.classList.toggle("active", b.dataset.v === v); b.setAttribute("aria-pressed", b.dataset.v === v); });
}

// The flags to show: a shot's own in the shots view, else the step's (`tableFlags()`), else the frame's.
function stepFlags(p, v, r) {
  return tableFlags(r) || p.flags;
}

// Whether the step is one to calibrate on (its own trust, from its own fit), with the flags that say why not.
function trusted(r) {
  if (!(r && r.trust)) return NONE;
  return r.trust.trusted ? "yes" : `no: ${r.trust.flags.filter((x) => !["saturated", "outliers"].includes(x)).join(", ")}`;
}

// What is said about the frame, as rows of a table (name, value). A view always has the same rows, so the table does not
// change height from step to step; one that does not apply reads "-". The shot on view is in the shot controls, not here.
const NONE = "\u2013";
function frameRows(r, shots) {
  // a step the table says has no beam shows none, whatever the frame's own peak found (a poor choice of background)
  const tf = tableFlags(r);
  const v = state.view, p = r && r.position && !(tf && tf.includes("no beam")) ? r.position : null, f = r && r.fit, mm = (x, n = 2) => (x === undefined || x === null ? NONE : x.toFixed(n));
  const pair = (a, b, n, unit = " mm") => (a === undefined ? NONE : `${a.toFixed(n)}, ${b.toFixed(n)}${unit}`);
  const rows = [
    ["Screen", (r && r.screen) || NONE],
    ["Comment", (r && r.comment) || NONE],
    ["Screen circle", !r ? NONE : r.center ? `${r.center[0].toFixed(0)}, ${r.center[1].toFixed(0)} px, radius ${r.radius.toFixed(0)}, ${r.pixel_mm.toFixed(4)} mm/px` + (r.calibration_note ? ` (corrected: ${r.calibration_note})` : " (the file's)") : "not known"],
    ["Beam (row, column)", p ? pair(p.row, p.column, 0, " px") : r ? "no beam found" : NONE],
    ["Beam x, y", p ? pair(p.x, p.y, 2) + " (as the camera shows it)" : NONE],
    ["Beam x, y in the beam's frame", r && r.beam_position && p ? pair(r.beam_position.x, r.beam_position.y, 2) + " (the camera's turn taken back)" : NONE],
    ["Beam core rms size", p && p.width_mm !== undefined ? `${p.width_mm.toFixed(2)} mm (the part above 60% of the peak)` : NONE],
    ["Beam spread over the shots x, y", p && p.std_mm ? pair(p.std_mm[0], p.std_mm[1], 2) : NONE],
    ["Shots used", p && p.good !== undefined ? `${p.good} of ${p.shots}` : NONE],
    ["Flags", p ? stepFlags(p, v, r).join(", ") || "none" : NONE],
    ["Trusted for calibration", trusted(r)],
    ["Interlaced", !r ? NONE : r.interlace ? `yes: the beam in every other line, ${(100 * r.interlace.share).toFixed(0)}% of the light in the others` + (FOUND_IN.includes(v) ? ", which are filled from their neighbors" : "") : "no"],
  ];
  if (v === "processed" || v === "background") rows.push(["Shots in the mean", r ? String(r.shots) : NONE]);
  if (v === "clean") rows.push(["Shots in the mean", r ? String(r.shots) : NONE], ["Background", r ? r.background_note : NONE]);
  if (v === "fit") rows.push(["Background", r ? r.background_note : NONE]);
  if (STACKED.includes(v)) {
    const z = r && r.sizes;
    rows.push(
      ["Core sigma x, y", f ? pair(f.sigma_x_mm, f.sigma_y_mm, 2) : r ? "no Gaussian fit" : NONE],
      ["Halo", f ? (f.halo_sigma_mm !== undefined ? `sigma ${f.halo_sigma_mm.toFixed(1)} mm, ${(100 * f.halo_fraction).toFixed(0)}% of the intensity` : "none fitted (the size depends on the fit window)") : NONE],
      ["rms of the part above 10%", f ? pair(f.rms10_x_mm, f.rms10_y_mm, 2) : NONE],
      ["Size matrix, the fit", z ? sizeMatrix(z.fit) : NONE],
      ["Size matrix, the part above 10%", z ? sizeMatrix(z.rms10) : NONE],
      ["Radii holding 50%, 80%", z && z.r50 !== null ? `${z.r50.toFixed(2)}, ${z.r80.toFixed(2)} mm (r80/r50 ${(z.r80 / z.r50).toFixed(2)}; a Gaussian's 1.52), saturated core filled from the fit` : NONE],
      ["Saturated, left out of the fit", f ? `${(100 * f.saturated).toFixed(0)}% of the screen in the window` : NONE],
      ["Saturated top", f ? (f.clipped_peak === null || f.clipped_peak === undefined ? "none" : `clipped at ${f.clipped_peak.toFixed(0)}, the fit has ${f.filled_peak.toFixed(0)} (over the frame's level, smoothed)`) : NONE],
    );
  }
  if (v === "raw") {
    // the rows of a shot are there for the mean too ("-"), so the table does not change height
    const sh = oneShot() && shots && shots.shots[state.shot], q = sh && sh.position, m = shots && shots.median;
    rows.push(
      ["On view", r ? (oneShot() ? `shot ${state.shot + 1} of ${r.shots}` : `the mean of ${r.shots} shot${r.shots > 1 ? "s" : ""}`) : NONE],
      ["Status", sh ? shotStanding(sh).text : NONE],
      ["Peak over noise", q && q.peak_sigmas ? q.peak_sigmas.toFixed(1) : NONE],
      ["Saturated", sh ? `${r.saturated_pixels} px at ${SATURATED} counts or more, inside the circle` : NONE],
      ["ICT charge", sh && sh.ict !== null ? fmt(sh.ict) : NONE],
      ["Median of the good shots", m ? `${m.good} of ${m.shots} used: row ${m.row.toFixed(1)}, column ${m.column.toFixed(1)}` + (m.x !== undefined ? ` (x ${m.x.toFixed(2)}, y ${m.y.toFixed(2)} mm)` : "") : NONE],
      ["Spread of the good shots", m ? `${m.std_px[0].toFixed(1)}, ${m.std_px[1].toFixed(1)} px` : NONE],
    );
  }
  return rows;
}

// The count at and above which a pixel is saturated (`SATURATED_COUNTS` of the server; the camera is 10 bits).
const SATURATED = 1000;

// A size matrix (`sizes` of the step: in the beam's frame, the smoothing box's spread taken off) as sigma x, y and the tilt.
function sizeMatrix(m) {
  return `sigma ${m.sigma_x.toFixed(2)}, ${m.sigma_y.toFixed(2)} mm, tilt ${m.tilt_deg.toFixed(0)} deg (beam's frame)`;
}

function drawInfo(rows) {
  const body = document.querySelector("#frame-info tbody");
  body.textContent = "";
  for (const [k, t] of rows) {
    const tr = body.insertRow(), a = tr.insertCell(), b = tr.insertCell();
    a.textContent = k; b.textContent = t; b.title = t;
    // a step not to calibrate on stands out
    if (k === "Trusted for calibration" && t.startsWith("no")) tr.className = "untrusted";
  }
}


// A shot's standing: `unused` (an outlier or without a beam: not in the step's median), `flagged` (used, but
// diffuse or at the screen's edge) or `ok`; with the words for it. A saturated core alone does not make a shot
// not clean: most of the beams here have one.
function shotStanding(s) {
  const p = s.position, bad = p ? p.flags.filter((f) => f !== "saturated") : [];
  if (s.outlier) return { kind: "unused", text: p ? "not used: an outlier, far from the other shots" : "not used: no beam found" };
  if (bad.length) return { kind: "flagged", text: `used, but not clean: ${bad.join(", ")}` };
  return { kind: "ok", text: "used" + (p && p.flags.includes("saturated") ? " (saturated core)" : "") };
}

// A button for the mean of the shots, then one per shot, marked by its standing; the one on view outlined.
const SHOT_KEY = "\u2715 = not used (an outlier, or no beam); ! = used but not clean (diffuse, or at the screen's edge); plain = used";
function drawChips(r) {
  const box = $("shot-chips");
  box.textContent = ""; box.title = SHOT_KEY;
  const all = document.createElement("button");
  all.type = "button"; all.className = "shot-chip" + (state.shot < 0 ? " current" : ""); all.textContent = "mean";
  all.title = "the mean of the step's shots"; all.onclick = () => { state.shot = -1; showStep(); };
  box.append(all);
  r.shots.forEach((s, i) => {
    const st = shotStanding(s), b = document.createElement("button");
    b.type = "button"; b.className = `shot-chip ${st.kind}` + (i === state.shot ? " current" : "");
    b.textContent = `${i + 1}` + (st.kind === "unused" ? " \u2715" : st.kind === "flagged" ? " !" : "");
    b.title = st.text;
    b.onclick = () => { state.shot = i; showStep(); };
    box.append(b);
  });
}

// The step's recorded readings (the file's devices); the beam's values, which the viewer measures, are in the frame's facts.
function drawSettings() {
  const t = state.table, i = state.step, body = document.querySelector("#settings tbody");
  body.textContent = "";
  for (const [name, v] of Object.entries(t.pvs)) {
    if (name.startsWith("beam ")) continue;
    const now = v[i], prev = i > 0 ? v[i - 1] : null;
    const ch = prev !== null && now !== null && Math.abs(now - prev) > 1e-9 * (1 + Math.abs(now));
    const f = v.filter((x) => x !== null);
    const tr = body.insertRow();
    if (ch) tr.className = "changed";
    [name, fmt(now), fmt(prev), f.length ? `${fmt(Math.min(...f))} to ${fmt(Math.max(...f))}` : ""].forEach((c, j) => {
      const td = tr.insertCell(); td.textContent = c; td.title = c; if (j) td.className = "num";
    });
  }
}

// The spread column that is the error bar of a beam position column.
const SPREAD = { "beam x [mm]": "beam spread x [mm]", "beam y [mm]": "beam spread y [mm]" };

function drawValues() {
  const t = state.table, x = xValues();
  const names = [...state.picked].filter((n) => n in t.pvs);
  const traces = names.map((n) => {
    const tr = { type: "scatter", mode: "lines+markers", name: n, x, y: t.pvs[n] };
    if (SPREAD[n] in t.pvs) tr.error_y = { type: "data", array: t.pvs[SPREAD[n]], visible: true, thickness: 1 };
    return tr;
  });
  Plotly.react("plot-values", traces, {
    margin: { l: 60, r: 10, t: 10, b: 50 }, xaxis: { title: xLabel() },
    legend: { orientation: "h", y: -0.25 },
    shapes: [{ type: "line", xref: "x", yref: "paper", x0: x[state.step], x1: x[state.step], y0: 0, y1: 1, line: { color: "#c2570c", width: 1, dash: "dot" } }],
    paper_bgcolor: "rgba(0,0,0,0)", font: { color: getComputedStyle(document.body).color },
  }, { responsive: true });
}

function drawPicker() {
  const f = $("pv-filter").value.toLowerCase(), only = $("pv-varying").checked, list = $("pv-list");
  list.textContent = "";
  for (const [name, v] of Object.entries(state.table.pvs)) {
    if (!name.toLowerCase().includes(f) || (only && !varying(v))) continue;
    const l = document.createElement("label"), c = document.createElement("input");
    c.type = "checkbox"; c.checked = state.picked.has(name);
    c.onchange = () => { c.checked ? state.picked.add(name) : state.picked.delete(name); drawValues(); writeUrl(); };
    l.append(c, name);
    list.append(l);
  }
}

// The dataset and step panel is highlighted while the page waits for the server (a step, the table of every step). A load
// that takes under `BUSY_DELAY_MS` does not flash it.
const BUSY_DELAY_MS = 120;
let pending = 0, busyTimer = null;
function busy(delta) {
  pending += delta;
  const panel = document.querySelector("main > .controls");
  if (pending > 0 && !busyTimer) busyTimer = setTimeout(() => { if (pending > 0) panel.classList.add("busy"); }, BUSY_DELAY_MS);
  if (pending <= 0) { pending = 0; clearTimeout(busyTimer); busyTimer = null; panel.classList.remove("busy"); }
}

async function showStep() {
  const seq = ++state.seq, d = dataset(), v = state.view;
  busy(1);
  $("step-label").textContent = `${state.step + 1} / ${d.steps}` + (state.table || IMAGES ? ` · ${xLabel().split('/').slice(-2).join('/')} ${fmt(d.values[state.step])}` : "");
  // hidden in place, so the panel keeps its layout from view to view
  $("shot-controls").style.visibility = v === "raw" ? "" : "hidden";
  $("view-help").textContent = VIEWS[v];
  try {
    const base = `scan=${encodeURIComponent(state.scan)}&step=${state.step}&mask=${$("mask").checked ? 1 : 0}&${cleanOptions()}`;
    const [frame, shots] = await Promise.all([
      api(`/api/step?${base}&mode=${v}&frame=${state.coords}` + (oneShot() ? `&shot=${state.shot}` : "") + (v === "raw" && $("full").checked ? "&full=1" : "") + "&trust=1").catch((e) => ({ error: e.message })),
      v === "raw" ? api(`/api/shots?scan=${encodeURIComponent(state.scan)}&step=${state.step}&${cleanOptions()}`) : null,
    ]);
    if (seq !== state.seq) return;
    if (shots) {
      const n = shots.shots.length;
      state.shot = Math.min(state.shot, n - 1);
      // -1 on the slider is the mean
      $("shot").min = -1; $("shot").max = n - 1; $("shot").value = state.shot;
      $("shot-label").textContent = state.shot < 0 ? `mean of ${n}` : `${state.shot + 1} / ${n}`;
      // a lone shot has nothing to choose
      $("shot").style.visibility = n < 2 ? "hidden" : "";
      drawChips(shots);
    }
    // the backgrounds that act on this step: all with a file background free of the beam, else `away` and `none`
    state.bgOptions = frame.error ? [] : frame.backgrounds || (frame.background_choice ? BACKGROUNDS : []);
    showBackground();
    if (frame.error) drawFrame(null, frame.error); else drawFrame(frame);
    state.frame = frame.error ? null : frame;
    drawProfile(state.frame);
    drawInfo(frameRows(frame.error ? null : frame, shots));
    if (state.table) { drawSettings(); drawValues(); }
    drawSynoptic();
    status("");
  } catch (e) { status(e instanceof Error ? e.message : String(e)); } finally { busy(-1); }
  writeUrl();
}

// What the frame shows: the one of `VIEWS` named, its button marked.
function setView(v) {
  state.view = v;
  showBackground();
  // the frame toggle is the improved view's (the others are the camera's images, or found on them)
  $("frame-field").style.visibility = v === "improved" ? "" : "hidden";
  document.querySelectorAll("#view button").forEach((b) => { b.classList.toggle("active", b.dataset.v === v); b.setAttribute("aria-pressed", b.dataset.v === v); });
}

// The background of the clean frame and the pixel fix are hidden (their space kept, so the panel does not move) where they change
// nothing: on the views of the camera's own images (both), and on a step where only one background acts; the ones that do not act on
// the step are disabled (with no file background free of the beam, only `away` and `none`: the others would be the frame's level).
function showBackground() {
  const o = state.bgOptions || [];
  $("bg").parentElement.style.visibility = FOUND_IN.includes(state.view) && o.length > 1 ? "" : "hidden";
  document.querySelectorAll("#bg button").forEach((b) => { b.disabled = !o.includes(b.dataset.v); });
  $("bg-note").textContent = o.length > 1 && o.length < BACKGROUNDS.length
    ? "only beam-away and none act on this step: its file has no background free of the beam" : "";
  // the pixel fix too is of the clean frame only, and so is clipping: the camera's frames are counts, 0 or more, and the
  // processed image is clipped at 0 already
  $("pixels").parentElement.style.visibility = FOUND_IN.includes(state.view) ? "" : "hidden";
  $("clip").parentElement.style.visibility = FOUND_IN.includes(state.view) ? "" : "hidden";
  // the camera's resolution, interlacing and all, is the raw frame's
  $("full").parentElement.style.visibility = state.view === "raw" ? "" : "hidden";
  // the fit view is the fits' image as it is, its mask theirs
  $("mask").parentElement.style.visibility = state.view === "fit" ? "hidden" : "";
}

// The frame the improved image is drawn in: `camera` (its pixels) or `beam` (mm, the camera's turn taken back), its button marked.
function setFrame(v) {
  state.coords = v;
  document.querySelectorAll("#frame button").forEach((b) => { b.classList.toggle("active", b.dataset.v === v); b.setAttribute("aria-pressed", b.dataset.v === v); });
}

// The background of the clean image: the one of `BACKGROUNDS` named, its button marked.
function setBackground(v) {
  state.bg = v;
  if (IMAGES) { try { localStorage.setItem(BG_KEY, v); } catch (e) { /* no storage: the default next time */ } }
  document.querySelectorAll("#bg button").forEach((b) => { b.classList.toggle("active", b.dataset.v === v); b.setAttribute("aria-pressed", b.dataset.v === v); });
}

// The page's settings are kept in the address (`?scan=...&step=...`), so a view can be bookmarked or shared and a
// reload comes back to it: the dataset, step and shot (numbered from 1, as the page shows them), the view, background, pixel fix and mask, the x axis
// and the charted values (kept as they were until the table that says which exist is loaded).
function writeUrl() {
  const q = new URLSearchParams();
  q.set("scan", state.scan); q.set("step", state.step + 1); q.set("view", state.view); q.set("shot", state.shot < 0 ? "mean" : state.shot + 1);
  q.set("bg", state.bg); q.set("frame", state.coords); q.set("profile", state.profile); q.set("pixels", $("pixels").checked ? 1 : 0); q.set("mask", $("mask").checked ? 1 : 0); q.set("clip", $("clip").checked ? 1 : 0); q.set("full", $("full").checked ? 1 : 0);
  if ($("xaxis")) q.set("x", $("xaxis").value);
  const pv = state.table ? [...state.picked] : new URLSearchParams(location.search).getAll("pv");
  pv.forEach((n) => q.append("pv", n));
  try { history.replaceState(null, "", `?${q}`); } catch (e) { /* a page that is not allowed to */ }
}

// The settings in the address, checked against what this page has (anything else is left at its default).
function readUrl() {
  const q = new URLSearchParams(location.search), has = (id, v) => [...$(id).options].some((o) => o.value === v);
  const s = { scan: q.get("scan"), step: parseInt(q.get("step"), 10) - 1, shot: parseInt(q.get("shot"), 10) - 1, x: q.get("x"), pv: q.getAll("pv") };
  // the shots view of old addresses is the raw view's shot
  if (q.get("view") === "shots") setView("raw");
  else if (q.get("view") in VIEWS) setView(q.get("view"));
  if (BACKGROUNDS.includes(q.get("bg"))) setBackground(q.get("bg"));
  if (["camera", "beam"].includes(q.get("frame"))) setFrame(q.get("frame"));
  if (["cut", "sum"].includes(q.get("profile"))) setProfile(q.get("profile"));
  if (q.has("pixels")) $("pixels").checked = q.get("pixels") === "1";
  if (q.has("mask")) $("mask").checked = q.get("mask") === "1";
  if (q.has("clip")) $("clip").checked = q.get("clip") === "1";
  if (q.has("full")) $("full").checked = q.get("full") === "1";
  return s;
}

async function loadDataset(name, init = {}) {
  state.scan = name; state.table = null; state.picked = new Set();
  const d = dataset();
  // a dataset whose file has no background frame has no background view (its button hidden, its space kept)
  document.querySelector('#view button[data-v="background"]').style.visibility = d.background ? "" : "hidden";
  if (!d.background && state.view === "background") setView("raw");
  state.step = Number.isInteger(init.step) ? Math.min(Math.max(init.step, 0), d.steps - 1) : 0;
  state.shot = Number.isInteger(init.shot) && init.shot >= 0 ? init.shot : -1;
  state.pv = init.pv;
  $("step").max = Math.max(d.steps - 1, 0); $("step").value = state.step;
  $("info").textContent = `${d.kind === "run" ? "run file" : "scan"} · ${d.steps} steps` + (d.screen ? ` · ${d.screen}` : "");
  const xa = $("xaxis");
  if (xa) {
    xa.textContent = "";
    for (const [v, l] of [["value", d.setting || "value"], ["index", "step"], ["time", "time"]]) xa.add(new Option(l, v));
    if (init.x && [...xa.options].some((o) => o.value === init.x)) xa.value = init.x;
  }
  await showStep();
  if (!IMAGES) await loadTable(true);
}

// The clean image's options as a query: its background and whether hot and dead pixels are fixed.
function cleanOptions() { return `bg=${state.bg}&pixels=${$("pixels").checked ? 1 : 0}`; }

// The table of every step, without the Gaussian fits (about a second a few steps; longer for the dataset's median or the pixel
// map, which read them all): the step's trust comes with the step, from its own fit.
async function loadTable(first) {
  const name = state.scan, key = cleanOptions();
  status("reading every step...");
  busy(1);
  let t;
  try { t = await api(`/api/table?scan=${encodeURIComponent(name)}&${key}`); } finally { busy(-1); }
  if (state.scan !== name || key !== cleanOptions()) return;
  state.table = t;
  if (first && state.pv && state.pv.length) state.pv.filter((n) => n in t.pvs).forEach((n) => state.picked.add(n));
  else if (first) for (const n of ["beam x [mm]", "beam y [mm]", "beam rms [mm]"]) if (n in t.pvs) state.picked.add(n);
  drawPicker(); status("");
  await showStep();
}

// Shows step `i`; resolves once it is drawn.
function go(i) {
  const d = dataset();
  state.step = Math.min(Math.max(i, 0), d.steps - 1);
  $("step").value = state.step;
  return showStep();
}

// Play: each step is shown for `PLAY_MS` once it is drawn, then the next is asked for. A fixed beat would ask for the
// next before a slow step (one the server measures the first time) answers, and a step superseded is not drawn, so the
// frame would never change.
// It stops at the last step; started there, it plays from the first.
function play() {
  const stop = () => { clearTimeout(state.timer); state.timer = null; $("play").textContent = "Play"; };
  if (state.timer) { stop(); return; }
  $("play").textContent = "Pause";
  const next = async () => {
    await go(state.step + 1);
    if (!state.timer) return;
    if (state.step + 1 >= dataset().steps) stop(); else state.timer = setTimeout(next, PLAY_MS);
  };
  if (state.step + 1 >= dataset().steps) {
    state.timer = -1;
    go(0).then(() => { if (state.timer) state.timer = setTimeout(next, PLAY_MS); });
  } else state.timer = setTimeout(next, PLAY_MS);
}

function csv() {
  const t = state.table, names = [...state.picked].filter((n) => n in t.pvs);
  const rows = [["step", "value", "time", ...names].join(",")];
  t.value.forEach((v, i) => rows.push([i, v, t.time[i], ...names.map((n) => t.pvs[n][i] ?? "")].join(",")));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.join("\n")], { type: "text/csv" }));
  a.download = `${state.scan}.csv`; a.click();
}

async function checkGeometry() {
  $("geo-run").disabled = true; $("geo-note").textContent = "reading the frames and fitting the circles...";
  try {
    const r = await api("/api/geometry");
    state.geo = r.groups;
    const body = document.querySelector("#geo tbody");
    body.textContent = "";
    r.groups.forEach((g, i) => {
      const tr = body.insertRow(), c = g.calibration, f = g.fit, d = g.delta_px;
      tr.onclick = () => showGeometry(i);
      tr.title = `datasets: ${g.datasets.join(", ")}`;
      tr.className = g.verdict === "differs" ? "outlier" : "";
      [g.screen, `${c.center[0].toFixed(1)}, ${c.center[1].toFixed(1)}`, c.radius.toFixed(1), c.resolution.toFixed(4), g.steps,
       `${f.row.toFixed(0)}, ${f.column.toFixed(0)}`, `${d[0].toFixed(0)}, ${d[1].toFixed(0)}`, `${g.delta_mm[0].toFixed(1)}, ${g.delta_mm[1].toFixed(1)}`,
       `${g.verdict} (edge strength ${f.strength.toFixed(1)}, file's circle ${g.file_strength.toFixed(1)})`].forEach((t, j) => { const td = tr.insertCell(); td.textContent = t; if (j) td.className = "num"; });
    });
    $("geo").hidden = false;
    $("geo-note").textContent = "click a row to see the frame with the file's circle (red) and the one found (white, dashed)";
  } catch (e) { $("geo-note").textContent = e.message; }
  $("geo-run").disabled = false;
}

async function showGeometry(i) {
  const r = await api(`/api/geometry?group=${i}`), g = r.groups[i], k = r.downsample;
  const ny = r.image.length, nx = r.image[0].length, c = g.calibration, f = g.fit;
  const circle = (row, col, rad, line) => ({ type: "circle", xref: "x", yref: "y", x0: col - rad, x1: col + rad, y0: row - rad, y1: row + rad, line });
  $("plot-geo").hidden = false;
  Plotly.react("plot-geo", [{ type: "heatmap", x: [...Array(nx).keys()].map((j) => (j + 0.5) * k), y: [...Array(ny).keys()].map((j) => (j + 0.5) * k), z: r.image, colorscale: "Greys", zmin: -20, zmax: 20, showscale: false }], {
    title: { text: `${g.screen}: ${g.verdict}`, font: { size: 13 } }, margin: { l: 45, r: 10, t: 30, b: 38 },
    xaxis: { title: "column [px]", range: [0, r.shape[1]], constrain: "domain" }, yaxis: { title: "row [px]", range: [r.shape[0], 0], scaleanchor: "x" },
    shapes: [circle(c.center[0], c.center[1], c.radius, { color: "#d64545", width: 2 }), circle(f.row, f.column, f.radius, { color: "#ffffff", width: 2, dash: "dash" })],
    paper_bgcolor: "rgba(0,0,0,0)", font: { color: getComputedStyle(document.body).color },
  }, { responsive: true });
}

// The image viewer's server reloads its analysis when the file changes: the step is shown again then, and a reload that
// failed says why.
const WATCH_MS = 2000;
function watch() {
  let seen = null;
  setInterval(async () => {
    let r;
    try { r = await api("/api/version"); } catch (e) { return; }
    if (r.error) status(`analysis not reloaded: ${r.error}`);
    if (r.version === seen) return;
    // set first: showing the step again can outlast the next poll
    const again = seen !== null && !r.error;
    seen = r.version;
    if (again) await showStep();
  }, WATCH_MS);
}

// How long the step slider must rest before the step is read.
const DRAG_REST_MS = 250;

async function main() {
  // the sections the image viewer's page does not have are left out
  const on = (id, ev, f) => { if ($(id)) $(id)[ev] = f; };
  on("geo-run", "onclick", checkGeometry);
  // while the slider is dragged only its label follows; the step is read once the drag has rested for `DRAG_REST_MS` (or is
  // let go)
  let drag = null;
  $("step").oninput = (e) => {
    const d = dataset(), i = +e.target.value;
    $("step-label").textContent = `${i + 1} / ${d.steps}` + (state.table || IMAGES ? ` · ${xLabel().split('/').slice(-2).join('/')} ${fmt(d.values[i])}` : "");
    clearTimeout(drag);
    drag = setTimeout(() => go(i), DRAG_REST_MS);
  };
  $("step").onchange = (e) => { clearTimeout(drag); if (+e.target.value !== state.step) go(+e.target.value); };
  $("prev").onclick = () => go(state.step - 1);
  $("next").onclick = () => go(state.step + 1);
  $("play").onclick = play;
  $("mask").onchange = showStep;
  $("full").onchange = showStep;
  // the step is drawn again, not read again
  $("clip").onchange = () => { if (state.frame) { drawFrame(state.frame); drawProfile(state.frame); } writeUrl(); };
  const restep = async () => { await showStep(); if (state.table) await loadTable(false); };
  $("pixels").onchange = restep;
  document.querySelectorAll("#bg button").forEach((b) => { b.onclick = () => { if (state.bg !== b.dataset.v) { setBackground(b.dataset.v); restep(); } }; });
  setBackground(state.bg);
  document.querySelectorAll("#view button").forEach((b) => { b.onclick = () => { if (state.view !== b.dataset.v) { setView(b.dataset.v); showStep(); } }; });
  document.querySelectorAll("#frame button").forEach((b) => { b.onclick = () => { if (state.coords !== b.dataset.v) { setFrame(b.dataset.v); showStep(); } }; });
  setFrame(state.coords);
  setView(state.view);
  document.querySelectorAll("#profile button").forEach((b) => { b.onclick = () => { if (state.profile !== b.dataset.v) { setProfile(b.dataset.v); drawProfile(state.frame); writeUrl(); } }; });
  setProfile(state.profile);
  $("shot").oninput = (e) => { state.shot = +e.target.value; showStep(); };
  on("xaxis", "onchange", () => { showStep(); });
  on("pv-filter", "oninput", () => state.table && drawPicker());
  on("pv-varying", "onchange", () => state.table && drawPicker());
  on("csv", "onclick", () => state.table && csv());
  if (IMAGES) watch();
  $("dataset").onchange = (e) => loadDataset(e.target.value);
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" && e.target.type === "search") return;
    // the shot slider keeps its own arrow keys: they change the shot, not the step
    if (e.target.id === "shot" && e.key.startsWith("Arrow")) return;
    // preventDefault: a focused slider also steps itself, which would make two steps
    if (e.key === "ArrowRight") { e.preventDefault(); go(state.step + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); go(state.step - 1); }
    else if (e.key === " " && e.target.tagName !== "BUTTON") { e.preventDefault(); play(); }
  });
  const r = await api("/api/datasets");
  state.datasets = r.datasets;
  state.beamline = r.beamline;
  for (const d of state.datasets) $("dataset").add(new Option(`${d.title} (${d.steps})`, d.scan));
  if (state.datasets.length) {
    // the one in the address, else the dataset with the most steps (the first of equals)
    const init = readUrl();
    const first = state.datasets.find((d) => d.scan === init.scan) || state.datasets.reduce((a, d) => (d.steps > a.steps ? d : a));
    $("dataset").value = first.scan;
    await loadDataset(first.scan, first.scan === init.scan ? init : {});
  }
  else $("info").textContent = "no datasets found";
}

main().catch((e) => status(e.message));
