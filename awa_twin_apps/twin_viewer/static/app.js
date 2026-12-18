"use strict";

// The AWA twin viewer: a dataset (a recorded YAG1 solenoid scan), a step slider, the zone 1
// synoptic with the twin's solenoid currents, the twin's beam beside the camera's image, and the
// values below.

// edits: edit key -> value, sent with every step (see server.py's docstring); mode: the twin that runs it (server.py's
// `MODES`), quick at the start: the standard and slow twins are minutes a step, run only for the step on view
const MODES = ["quick", "standard", "slow"];
const state = { datasets: [], dataset: null, screen: null, beamline: [], settings: [], edits: {}, mode: "quick", request: 0 };

const $ = (id) => document.getElementById(id);
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const plotConfig = { displayModeBar: false, responsive: true };

// The synoptic: the room around the beamline's ends, and what keeps neighbors apart [px].
const SYNOPTIC = { pad: 14, width: 1060, beamY: 92, minBox: 10, gap: 2, labelPitch: 16 };
// The twin's screen the camera looks at: the step's shown (a centering run's steps are on several), else the dataset's.
const cameraScreen = () => state.screen || (state.dataset && state.dataset.screen) || "YAG1";

// What every twin request carries besides the dataset and step: the edits, and the twin's mode.
function runQuery() {
  return (Object.keys(state.edits).length ? `&edits=${encodeURIComponent(JSON.stringify(state.edits))}` : "")
    + `&mode=${state.mode}`;
}

// The page's selections are kept in the address (as the data and image viewers do), so a view can be bookmarked or
// shared and a reload comes back to it: the dataset, the step (numbered from 1), the edits, and the twin's mode if it is
// not quick.
function writeUrl() {
  if (!state.dataset) return;
  const q = new URLSearchParams();
  q.set("scan", state.dataset.scan);
  q.set("step", Number($("step").value) + 1);
  if (Object.keys(state.edits).length) q.set("edits", JSON.stringify(state.edits));
  if (state.mode !== "quick") q.set("mode", state.mode);
  try { history.replaceState(null, "", `?${q}`); } catch (e) { /* a page that is not allowed to */ }
}

// The selections in the address, checked (anything else is left at its default): {scan, step, edits, mode} (an older
// address's `quick=0` is standard).
function readUrl() {
  const q = new URLSearchParams(location.search), res = { scan: q.get("scan"), step: parseInt(q.get("step"), 10) - 1 };
  try {
    const e = JSON.parse(q.get("edits") || "{}");
    res.edits = Object.fromEntries(Object.entries(e).filter(([, v]) => typeof v === "number" && Number.isFinite(v)));
  } catch (err) { res.edits = {}; }
  const m = q.get("mode");
  res.mode = MODES.includes(m) ? m : q.get("quick") === "0" ? "standard" : "quick";
  return res;
}

async function api(path) {
  const r = await fetch(path);
  const v = await r.json();
  if (!r.ok) throw new Error(v.error || r.statusText);
  return v;
}

function baseLayout(title, x, y) {
  const ink = css("--text-secondary");
  const grid = css("--grid");
  return {
    title: { text: title, font: { size: 13, color: css("--text-primary") }, x: 0, xanchor: "left" },
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: ink, size: 11 },
    margin: { l: 52, r: 12, t: 34, b: 40 },
    xaxis: { title: { text: x }, gridcolor: grid, zeroline: false },
    yaxis: { title: { text: y }, gridcolor: grid, zeroline: false },
    legend: { orientation: "h", y: 0.98, yanchor: "top", x: 0.98, xanchor: "right" },
  };
}

function colorscale() {
  const ramp = css("--seq").split(",").map((c) => c.trim());
  return ramp.map((c, i) => [i / (ramp.length - 1), c]);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

function fmt(v) {
  if (v === null || v === undefined) return "—";
  const a = Math.abs(v);
  return a !== 0 && (a < 0.01 || a >= 1e4) ? v.toExponential(2) : v.toFixed(a < 1 ? 3 : 1);
}

// An input's value: four significant digits, empty for none.
function inputValue(v) {
  return v === null || v === undefined ? "" : String(Number(v.toPrecision(4)));
}

// --- the synoptic: zones 1 and 2 to scale, overlapping elements pushed apart (as the Phoebus display does)

// The elements' x [px] and width: each at its true position unless that would overlap the one
// before it, or crowd its rotated name, when it is pushed right; the elements clear of it stay put.
function place(elements, pxPerM, x0) {
  const order = elements.map((e, i) => [i, e])
    .sort((a, b) => (a[1].z_m - a[1].width_m / 2) - (b[1].z_m - b[1].width_m / 2) || a[0] - b[0]);
  const out = [];
  let prev = null;
  for (const [, e] of order) {
    const w = Math.max(Math.round(e.width_m * pxPerM), SYNOPTIC.minBox);
    let x = x0 + Math.round(e.z_m * pxPerM) - Math.floor(w / 2);
    if (prev) x = Math.max(x, prev.x + prev.w + SYNOPTIC.gap, prev.x + SYNOPTIC.labelPitch);
    prev = { e, x, w };
    out.push(prev);
  }
  return out;
}

// The bent leg from the EEX dipole's centre to EYG1, drawn up from the straight line (the twin bends it to -x), the
// camera's screen at its end. Not to scale: at the drawing's scale 1.15 m at 20 deg would run into the labels of the
// elements after the dipole, so the leg is drawn at `EEX_DRAWN_DEG` and at least `EEX_DRAWN_PX` long.
const EEX_DRAWN_DEG = 55, EEX_DRAWN_PX = 80;
function eexBranch(d, eex, pxPerM, y) {
  const cx = d.x + d.w / 2, a = EEX_DRAWN_DEG * Math.PI / 180, l = Math.max(eex.screen.along_m * pxPerM, EEX_DRAWN_PX);
  const sx = cx + l * Math.cos(a), sy = y - l * Math.sin(a);
  const tip = `${eex.screen.name} (screen), ${eex.screen.along_m.toFixed(2)} m along the bent leg; ${eex.dipole.name} bends `
    + `${eex.angle_deg.toFixed(0)} deg (the branch is drawn steeper and longer than it is)`;
  return `<line class="beam" x1="${cx}" y1="${y}" x2="${sx}" y2="${sy}"/>`
    + `<g><title>${escapeHtml(tip)}</title><rect class="el screen camera" x="${sx - 5}" y="${sy - 12}" width="10" height="24" rx="3" transform="rotate(${90 - EEX_DRAWN_DEG} ${sx} ${sy})"/>`
    + `<text x="${sx - 12}" y="${sy + 4}" text-anchor="end">${escapeHtml(eex.screen.name)}</text></g>`;
}

function drawSynoptic(scanned) {
  // the EEX branch's dipole is drawn only when EYG1's dataset is on view, the beam then bent off the straight line
  const eex = state.eex && cameraScreen() === state.eex.screen.name ? state.eex : null;
  const els = eex ? [...state.beamline, { ...eex.dipole, kind: "dipole" }] : state.beamline;
  $("legend-dipole").hidden = !eex;
  const svg = $("synoptic");
  if (!els.length) {
    svg.innerHTML = "";
    return;
  }
  const lo = Math.min(...els.map((e) => e.z_m - e.width_m / 2));
  const hi = Math.max(...els.map((e) => e.z_m + e.width_m / 2));
  const pxPerM = (SYNOPTIC.width - 2 * SYNOPTIC.pad) / (hi - lo);
  const placed = place(els, pxPerM, SYNOPTIC.pad - lo * pxPerM);
  const w = Math.max(SYNOPTIC.width, placed[placed.length - 1].x + placed[placed.length - 1].w + SYNOPTIC.pad);
  const y = SYNOPTIC.beamY;
  // each element's knobs: the settings rows whose key starts with its name
  const knobs = (name) => state.settings.filter((r) => r.key && r.key.startsWith(`${name}_`));
  let s = `<line class="beam" x1="${SYNOPTIC.pad}" y1="${y}" x2="${w - SYNOPTIC.pad}" y2="${y}"/>`;
  for (const { e, x, w: bw } of placed) {
    const cx = x + bw / 2;
    const rows = knobs(e.name);
    const cls = ["el", e.kind, e.name === scanned ? "scanned" : "", e.name === cameraScreen() ? "camera" : ""].join(" ");
    const tip = [`${e.name} (${e.kind}), z = ${e.z_m.toFixed(3)} m`];
    for (const r of rows) {
      tip.push(`${r.name}: ${fmt(r.twin)} ${r.unit}${r.logged === null ? "" : ` (logged ${fmt(r.logged)})`}${r.edited ? " edited" : ""}`);
    }
    if (e.name === cameraScreen()) tip.push("the camera's screen: the twin's beam here is compared with the image");
    s += `<g><title>${escapeHtml(tip.join("\n"))}</title>`;
    s += `<rect class="${cls}" x="${x}" y="${y - 12}" width="${bw}" height="24" rx="3"/>`;
    s += `<text x="${cx}" y="${y - 20}" text-anchor="start" transform="rotate(-90 ${cx} ${y - 20})">${escapeHtml(e.name)}</text>`;
    // below the element: a solenoid's current, and any other knob that has been edited
    const shown = rows.filter((r) => r.key.endsWith("_current") || r.edited);
    if (shown.length) {
      const edited = shown.some((r) => r.edited) ? " edited" : "";
      const text = shown.map((r) => `${r.name.replace(`${e.name} `, "")} ${fmt(r.twin)}`).join(", ");
      s += `<text class="value${edited}" x="${cx}" y="${y + 20}" transform="rotate(90 ${cx} ${y + 20})">${escapeHtml(text)}</text>`;
    }
    s += "</g>";
  }
  if (eex) s += eexBranch(placed.find((p) => p.e.kind === "dipole"), eex, pxPerM, y);
  svg.setAttribute("viewBox", `0 0 ${w} 190`);
  svg.style.minWidth = `${w}px`;
  svg.innerHTML = s;
}

// --- the plots

function centers(lo, hi, n) {
  const d = (hi - lo) / n;
  return Array.from({ length: n }, (_, i) => lo + (i + 0.5) * d);
}

// An image on mm axes from its extent [x0, x1, y0, y1], y0 that of row 0, which is at the top, as in the camera: y
// runs up when y0 is the larger (the whole screen's images), down otherwise (the ones centered on their beam).
// `title` a short headline, `details` the lines under it, smaller (a plot's title does not wrap: a long one is cut off).
function heatmap(div, title, details, image, extent) {
  const sub = details.map((d) => `<span style="font-size:11px;color:${css("--text-secondary")}">${escapeHtml(d)}</span>`);
  const layout = baseLayout([escapeHtml(title), ...sub].join("<br>"), "x [mm]", "y [mm]");
  layout.margin.t = 26 + 15 * details.length;
  layout.xaxis.showgrid = layout.yaxis.showgrid = false;
  if (extent[2] < extent[3]) layout.yaxis.autorange = "reversed";
  layout.yaxis.scaleanchor = "x";
  layout.yaxis.constrain = "domain";
  layout.xaxis.constrain = "domain";
  layout.uirevision = title;
  Plotly.react(div, [{
    type: "heatmap",
    z: image,
    x: centers(extent[0], extent[1], image[0].length),
    y: centers(extent[2], extent[3], image.length),
    zmin: 0,
    zmax: 1,
    colorscale: colorscale(),
    showscale: false,
    hovertemplate: "x %{x:.1f} mm<br>y %{y:.1f} mm<br>%{z:.2f}<extra></extra>",
  }], layout, plotConfig);
}

function profile(div, title, axisName, p) {
  const layout = baseLayout(title, `${axisName} [mm]`, "profile (peak = 1)");
  layout.uirevision = title;
  Plotly.react(div, [
    { type: "scatter", mode: "lines", name: "measured", x: p.measured.mm, y: p.measured.value,
      line: { color: css("--series-2"), width: 2 } },
    { type: "scatter", mode: "lines", name: "twin", x: p.twin.mm, y: p.twin.value,
      line: { color: css("--series-1"), width: 2 } },
  ], layout, plotConfig);
}

function drawPlots(r) {
  // the twin that made this result: its mode's macroparticles
  const k = state.twins[r.mode];
  const n = k && k.particles ? `${k.particles} macroparticles` : "the twin";
  const screen = r.frame === "screen";
  const where = screen ? "the whole screen" : "centered on its beam";
  heatmap($("plot-m"), "Measured",
    [r.measured.kind === "improved" ? "improved image: the good shots stacked, clipped" : "the processed image", where],
    r.measured.image, r.measured.extent_mm);
  const bins = r.twin.bin_mm ? `, ${r.twin.bin_mm.toFixed(2)} mm bins` : "";
  heatmap($("plot-t"), `Twin at ${cameraScreen()}`, [`${n}${bins}`,
    screen ? "the whole screen: its position plus the screen's offset" : "centered on its centroid"],
    r.twin.image, r.twin.extent_mm);
  profile($("plot-px"), "Horizontal profile", "x", r.profiles.x);
  profile($("plot-py"), "Vertical profile", "y", r.profiles.y);
}

// The beam's position against the dataset's setting, measured and the twin's (as far as it has
// been simulated); the current step is marked. Run files only: a scan file has no position.
function drawCurve(c, step) {
  const d = state.dataset;
  // a centering run moves two trims at once: the position against one of them is not a curve
  const has = c.single && c.steps.some((s) => s.measured);
  $("curve-section").hidden = !has;
  if (!has) return;
  const v = c.steps.map((s) => s.value);
  const trace = (name, f, color, dash, mode) => ({
    type: "scatter", mode, name, x: v, y: c.steps.map(f), line: { color, dash }, marker: { color, size: 6 },
    connectgaps: false,
  });
  const layout = baseLayout(`Beam position at ${d.screen}: ${c.done} of ${c.steps.length} steps simulated`, c.axis, "position [mm]");
  layout.uirevision = d.scan;
  layout.shapes = [{ type: "line", xref: "x", yref: "paper", x0: v[step], x1: v[step], y0: 0, y1: 1,
    line: { color: css("--text-secondary"), width: 1, dash: "dot" } }];
  Plotly.react($("plot-curve"), [
    trace("x measured", (s) => s.measured && s.measured.x, css("--series-1"), "solid", "markers"),
    trace("y measured", (s) => s.measured && s.measured.y, css("--series-3"), "solid", "markers"),
    trace("x twin", (s) => s.twin && s.twin.x, css("--series-1"), "dash", "lines+markers"),
    trace("y twin", (s) => s.twin && s.twin.y, css("--series-3"), "dash", "lines+markers"),
    // a measured position not trusted for calibration (the fits leave it out) gets a red x
    ...["x", "y"].map((a) => {
      const bad = c.steps.map((s, i) => (s.trusted === false && s.measured ? i : -1)).filter((i) => i >= 0);
      return { type: "scatter", mode: "markers", name: "not trusted", legendgroup: "untrusted", showlegend: a === "x",
        x: bad.map((i) => v[i]), y: bad.map((i) => c.steps[i].measured[a]), hovertemplate: "not trusted for calibration<extra></extra>",
        marker: { symbol: "x", size: 10, color: "#d64545", line: { width: 2 } } };
    }),
  ], layout, plotConfig);
}

// Loads the curve once a step is shown: its twin points are the steps simulated so far (nothing fills in the rest).
async function loadCurve() {
  const d = state.dataset;
  try {
    const c = await api(`/api/curve?scan=${encodeURIComponent(d.scan)}${runQuery()}`);
    if (d !== state.dataset) return;
    drawCurve(c, Number($("step").value));
  } catch (err) {
    $("curve-section").hidden = true;
  }
}

// --- the values

function drawTables(r) {
  // whether the step is one to calibrate on, as the data viewers judge it (a run file's; the trim fits leave the others out)
  const t = r.trust;
  const trust = !t ? "" : `<tr class="${t.trusted ? "" : "untrusted"}"><td>trusted for calibration</td><td colspan="2">`
    + (t.trusted ? "yes" : `no: ${escapeHtml(t.flags.filter((f) => !["saturated", "outliers"].includes(f)).join(", "))}`) + "</td></tr>";
  $("numbers").tBodies[0].innerHTML = trust + r.numbers
    .map((n) => `<tr><td>${escapeHtml(n.name)}${n.unit ? ` <span class="muted">[${escapeHtml(n.unit)}]</span>` : ""}</td>`
      + `<td class="num">${fmt(n.measured)}</td><td class="num">${fmt(n.twin)}</td></tr>`)
    .join("");
  // keep the focus on the input being worked on across the rebuild
  const focused = document.activeElement && document.activeElement.dataset
    ? document.activeElement.dataset.key : null;
  // the logged PVs the twin does not use come last, under a heading of their own
  const unused = r.settings.findIndex((e) => !e.editable);
  const field = (key, value, label, unit, placeholder, part) =>
    `<span class="knobs"><input type="number" step="any" data-key="${escapeHtml(key)}"`
    + ` value="${inputValue(value)}"${placeholder ? ` placeholder="${escapeHtml(placeholder)}"` : ""}`
    + `${key in state.edits ? ' class="edited"' : ""}`
    + ` aria-label="${escapeHtml(label)}"><span class="unit">${escapeHtml(unit)}</span>`
    + `${part ? `<span class="part muted">${escapeHtml(part)}</span>` : ""}</span>`;
  // when the step was taken, and whose launch (laser offset, gun tilt) the twin ran it with: a run's own, or a
  // group's of `hints.yaml` (steps appended to a file later, after the beam moved unlogged)
  $("step-time").textContent = `Step taken ${r.time}; the laser offset and gun tilt are `
    + (r.launch ? `the ${r.launch} launch group's (hints.yaml)` : "its run's (the calibration's)");
  $("settings").tBodies[0].innerHTML = r.settings.map((e, i) => {
    // a trim's kick is its parts, each edited on its own, and their sum
    const input = !e.editable ? '<span class="muted">not used by the twin</span>'
      : e.kick ? ["setpoint", "steering"]
        .map((p) => field(e.kick[p].key, e.kick[p].value, `${e.name} ${p}`, e.unit, "", p)).join("")
        + `<div class="sum">= ${Number(e.twin).toFixed(4)} ${escapeHtml(e.unit)}</div>`
      : field(e.key, e.twin, e.name, e.unit, e.placeholder, "");
    const note = e.note || "";
    const heading = i === unused ? '<tr class="group"><th colspan="4">Unused</th></tr>' : "";
    return `${heading}<tr class="${e.scanned ? "scanned" : ""}"><td>${escapeHtml(e.name)}`
      + `${e.device ? `<div class="muted">${escapeHtml(e.device)}</div>` : ""}</td>`
      + `<td class="num">${e.logged === null ? "—" : `${fmt(e.logged)} ${escapeHtml(e.logged_unit || e.unit)}`}`
      // a value this step did not log is the latest earlier step's, which the twin carries on with
      + `${e.logged_from ? `<div class="muted" title="not logged at this step: as last logged at an earlier step">${escapeHtml(e.logged_from)}</div>` : ""}`
      + `</td><td>${input}</td>`
      + `<td class="muted">${note}</td></tr>`;
  }).join("");
  if (focused) {
    const i = $("settings").querySelector(`input[data-key="${CSS.escape(focused)}"]`);
    if (i) i.focus();
  }
}

function drawEdits() {
  const n = Object.keys(state.edits).length;
  $("reset").disabled = n === 0;
  $("reset").textContent = n ? `Reset ${n} edit${n > 1 ? "s" : ""}` : "No edits";
}

// --- loading

function stepLabel(i, value) {
  const d = state.dataset;
  const v = value === undefined ? d.values[i] : value;
  // POSIT: titles._axis() is "entry" for a run file that varies nothing: its value is the step's index, already shown
  $("step-label").textContent = `${i + 1} of ${d.steps}`
    + (d.axis === "entry" ? "" : `: ${d.axis} = ${Number(Number(v).toPrecision(5))}`);
}

// How often the page asks how far the twin's run has got [ms] (`/api/progress`).
const PROGRESS_MS = 1000;

// The progress bar while request `id` (of `mode`) runs: the server's percent of its run, never going back (a step's
// zone 2 bar starts over); hidden until the twin says.
async function pollProgress(id, mode) {
  if (id !== state.request) return;
  try {
    const p = await api("/api/progress");
    if (id !== state.request || !p.running || p.mode !== mode || p.percent === null) return;
    const b = $("progress");
    b.value = Math.max(Number(b.value) || 0, p.percent);
    b.hidden = false;
    $("status").textContent = `running the ${mode} twin… ${Math.round(b.value)}%`;
  } catch (e) { /* the next poll tries again */ }
}

async function loadStep() {
  const d = state.dataset;
  const i = Number($("step").value);
  stepLabel(i);
  const id = ++state.request;
  $("status").textContent = `running the ${state.mode} twin…`;
  $("controls").classList.add("busy");
  $("status").classList.add("busy");
  $("progress").hidden = true;
  $("progress").value = 0;
  const mode = state.mode;
  const poll = setInterval(() => pollProgress(id, mode), PROGRESS_MS);
  writeUrl();
  try {
    const r = await api(`/api/step?scan=${encodeURIComponent(d.scan)}&step=${i}${runQuery()}`);
    if (id !== state.request) return; // a later step was asked for meanwhile
    showRunKind(r.mode);
    state.settings = r.settings;
    state.screen = r.screen;
    drawSynoptic(d.scanned);
    drawPlots(r);
    drawTables(r);
    loadCurve();
    // a step the twin lost the beam in is shown (the measured image, a blank twin's) with why
    $("status").textContent = r.error ? `error: ${r.error}` : "";
  } catch (e) {
    if (id === state.request) $("status").textContent = `error: ${e.message}`;
  } finally {
    clearInterval(poll);
    if (id === state.request) {
      $("controls").classList.remove("busy");
      $("status").classList.remove("busy");
      $("progress").hidden = true;
    }
  }
}

// Which twin made the result on view: its mode, macroparticles and space charge.
function showRunKind(mode) {
  const k = state.twins[mode];
  const g = k && k.space_charge && k.space_charge.grid;
  $("run-kind").textContent = !k ? "" : `${mode} twin: ${k.particles} macroparticles`
    + (g ? `, space charge ${g.join("x")} every ${k.space_charge.dt_mm} mm` : "");
}

function selectDataset(scan, step = 0) {
  state.dataset = state.datasets.find((d) => d.scan === scan);
  state.screen = null;
  const s = $("step");
  s.max = String(state.dataset.steps - 1);
  s.value = String(Number.isInteger(step) && step >= 0 && step < state.dataset.steps ? step : 0);
  s.disabled = state.dataset.steps < 2;
  loadStep();
}

let timer = null;

async function init() {
  $("status").textContent = "Loading datasets…";
  const v = await api("/api/datasets");
  if (!v.datasets || !v.datasets.length) {
    $("status").textContent = "Error loading datasets";
    return;
  }
  state.datasets = v.datasets;
  state.beamline = v.beamline;
  state.eex = v.eex;
  state.particles = v.particles;
  state.twins = v.twins;
  const u = readUrl();
  // the modes the server has a twin for: another runs the step on view again with it (the standard and slow twins take
  // minutes: the rest of the dataset is the quick twin's only)
  const have = MODES.filter((m) => v.twins[m]);
  $("mode").innerHTML = have.map((m) => {
    const k = v.twins[m], g = k.space_charge && k.space_charge.grid;
    const t = `${k.particles} macroparticles` + (g ? `, space charge on a ${g.join("x")} grid every ${k.space_charge.dt_mm} mm` : "");
    return `<option value="${m}" title="${escapeHtml(t)}">${m} (${k.particles})</option>`;
  }).join("");
  state.mode = have.includes(u.mode) ? u.mode : have.includes("quick") ? "quick" : "standard";
  $("mode").value = state.mode;
  $("mode").addEventListener("change", () => { state.mode = $("mode").value; loadStep(); });
  state.edits = u.edits;
  // a dataset whose camera has no twin screen is listed but not selectable (EYG1's is the EEX branch, `twin._eex()`)
  $("dataset").innerHTML = v.datasets
    .map((d) => `<option value="${escapeHtml(d.scan)}"${d.screen ? "" : " disabled"}>${escapeHtml(d.title)} (${d.steps})${d.screen ? "" : " (no twin screen)"}</option>`)
    .join("");
  $("dataset").addEventListener("change", (e) => selectDataset(e.target.value));
  // an input's change (Enter or leaving it) reruns the twin with it; an emptied one is unedited
  $("settings").addEventListener("change", (e) => {
    const k = e.target.dataset.key;
    if (!k) return;
    const x = e.target.value.trim() === "" ? NaN : Number(e.target.value);
    if (Number.isFinite(x)) state.edits[k] = x;
    else delete state.edits[k];
    drawEdits();
    loadStep();
  });
  $("reset").addEventListener("click", () => {
    state.edits = {};
    drawEdits();
    loadStep();
  });
  drawEdits();
  $("step").addEventListener("input", () => {
    stepLabel(Number($("step").value));
    clearTimeout(timer);
    timer = setTimeout(loadStep, 150);
  });
  // the one in the address if the twin runs it, else the first with a twin screen and the RF on
  const runs = v.datasets.filter((x) => x.screen);
  const d = runs.find((x) => x.scan === u.scan) || runs.find((x) => x.beam) || runs[0] || v.datasets[0];
  $("dataset").value = d.scan;
  selectDataset(d.scan, d.scan === u.scan ? u.step : 0);
}

init();
