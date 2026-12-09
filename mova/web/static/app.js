// MOVA dashboard client. Vanilla JS, no external dependencies.
"use strict";

const state = {
  sessionId: localStorage.getItem("mova.session") || null,
  city: null,
  nodes: {},
  routes: null,
  selectedRouteId: null,
  view: null,
  baseView: null,
  k: 1,
  turn: 0,
  sim: null,
  traffic: null,
  trafficRevision: null,
};

const $ = (sel) => document.querySelector(sel);
const SVG_NS = "http://www.w3.org/2000/svg";

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Minimal, safe markdown: escape first, then bold and bullet lists.
function renderText(text) {
  const lines = esc(text).split(/\r?\n/);
  let html = "";
  let inList = false;
  for (const raw of lines) {
    const line = raw.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    const m = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
    if (m) {
      if (!inList) { html += "<ul>"; inList = true; }
      html += `<li>${m[1]}</li>`;
    } else {
      if (inList) { html += "</ul>"; inList = false; }
      html += line.trim() === "" ? "<br>" : `${line}<br>`;
    }
  }
  if (inList) html += "</ul>";
  return html.replace(/(<br>)+$/, "");
}

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
  return body;
}

// ---------------------------------------------------------------- header / health
async function loadHeader() {
  await refreshSim().catch(() => { $("#sim-time").textContent = "--:--"; $("#sim-period").textContent = "simulation unavailable"; });
  try {
    const h = await api("/api/health");
    const el = $("#health");
    el.classList.toggle("ok", !!h.ready);
    el.classList.toggle("bad", !h.ready);
    $("#health-text").textContent = h.ready
      ? `${h.model} · Ollama ${h.ollama_version} · MCP ${h.mcp.tools.length} agent tools + ${(h.mcp.dashboard_tools || []).length} dashboard`
      : (h.error || "Not ready");
    el.title = h.ready ? `Thinking output hidden (mode: ${h.think_mode}). MCP server: ${h.mcp.server}` : (h.error || "");
  } catch (e) {
    $("#health").classList.add("bad");
    $("#health-text").textContent = "Backend unreachable";
  }
}


// ---------------------------------------------------------------- simulation clock (Phase 3)
// The MCP server owns the clock and scenario; the dashboard only displays and controls it.
function applySimStatus(st) {
  state.sim = st;
  $("#sim-day").textContent = `${st.day} (${st.day_type})`;
  $("#sim-time").textContent = st.time;
  $("#sim-period").textContent = st.period;
  $("#sim-scenario").textContent = `${st.scenario_id} · ${st.mode}`;
  $("#sim-seed").textContent = st.seed;
  $("#sim-revision").textContent = st.revision;
  $("#sim-play").textContent = st.running ? "❚❚ Pause" : "▶ Play";
  $("#sim-speed").value = String(st.speed);
  if (document.activeElement !== $("#sim-mode")) $("#sim-mode").value = st.mode;
  if (st.revision !== state.trafficRevision) refreshTraffic();
  const alerts = st.disruptions || [];
  $("#sim-alerts").hidden = !alerts.length;
  $("#sim-alerts").innerHTML = alerts.map((d) => `<span class="alert">⚠ ${esc(d.description)}</span>`).join("");
  paintDisruptions();
  updateStale();
  scheduleSimPoll();
}

async function refreshSim() {
  applySimStatus(await api("/api/context"));
}

let simTimer = null;
function scheduleSimPoll() {
  clearTimeout(simTimer);
  simTimer = setTimeout(() => refreshSim().catch(() => {}), state.sim?.running ? 1000 : 5000);
}

async function refreshTraffic() {
  try {
    const t = await api("/api/traffic");
    state.trafficRevision = t.scenario.revision;
    state.traffic = t.factors;
    paintTraffic();
  } catch (e) { /* keep the previous colours */ }
}

function paintTraffic() {
  if (!state.traffic) return;
  document.querySelectorAll("#map line.road").forEach((ln) => {
    const f = state.traffic[ln.dataset.id];
    if (f == null) return;
    ln.setAttribute("stroke", trafficColor(f));
    ln.dataset.traffic = f;
    const t = ln.querySelector("title");
    if (t) t.textContent = t.textContent.replace(/traffic ×[\d.]+|traffic ×\?/, `traffic ×${f}`);
  });
}

async function simAction(body) {
  try {
    applySimStatus(await api("/api/sim", { method: "POST", body: JSON.stringify(body) }));
  } catch (e) {
    addMessage("error", esc(`Simulation control: ${e.message}`));
  }
}

function paintDisruptions() {
  const ds = state.sim?.disruptions || [];
  const closed = new Set(ds.filter((d) => d.kind === "road_closure").map((d) => d.target));
  const suspended = new Set(ds.filter((d) => d.kind === "line_suspension").map((d) => d.target));
  document.querySelectorAll("#map line.road").forEach((ln) => ln.classList.toggle("closed", closed.has(ln.dataset.name)));
  document.querySelectorAll("#map [data-line]").forEach((pl) => pl.classList.toggle("suspended", suspended.has(pl.dataset.line)));
}

function fillDisruptionTargets() {
  if (!state.city) return;
  const kind = $("#dis-kind").value;
  const items = kind === "line_suspension"
    ? state.city.transit_lines.map((l) => [l.id, `${l.id} · ${l.name}`])
    : [...new Set(state.city.roads.map((r) => r.name))].sort().map((n) => [n, n]);
  $("#dis-target").innerHTML = items.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("");
}

function updateStale() {
  const r = state.routes, el = $("#routes-stale");
  if (!el) return;
  const sc = r?.scenario, sim = state.sim;
  if (!sc || !sim || sc.what_if) { el.hidden = true; return; }
  // Stale when the scenario changed or the clock moved into another 15-minute traffic slot.
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const slot = (day, t) => Math.floor((DAYS.indexOf(day) * 1440 + Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))) / 15);
  el.hidden = sc.scenario_id === sim.scenario_id && slot(sc.day, sc.time) === slot(sim.day, sim.time);
}

function setSimControlsDisabled(disabled) {
  document.querySelectorAll("#simbar button, #simbar select, #simbar input").forEach((el) => { el.disabled = disabled; });
}

function enableSimControls() {
  $("#sim-play").addEventListener("click", () => simAction({ action: state.sim?.running ? "pause" : "play", speed: Number($("#sim-speed").value) }));
  $("#sim-speed").addEventListener("change", () => simAction({ action: "set_speed", speed: Number($("#sim-speed").value) }));
  document.querySelectorAll("[data-advance]").forEach((b) => b.addEventListener("click", () => simAction({ action: "advance", minutes: Number(b.dataset.advance) })));
  $("#sim-set").addEventListener("click", () => simAction({ action: "set_time", day: $("#sim-day-select").value, time: $("#sim-time-input").value }));
  $("#sim-new").addEventListener("click", () => simAction({ action: "new_scenario", mode: $("#sim-mode").value }));
  $("#dis-kind").addEventListener("change", fillDisruptionTargets);
  $("#dis-add").addEventListener("click", () => simAction({ action: "add_disruption", kind: $("#dis-kind").value, target: $("#dis-target").value, factor: $("#dis-kind").value === "incident" ? 1.8 : undefined }));
  $("#dis-clear").addEventListener("click", () => simAction({ action: "clear_disruptions" }));
}

// ---------------------------------------------------------------- map
// Coordinates are metres (SVG user units). Strokes use non-scaling widths (screen pixels);
// markers and labels live in groups re-scaled on every zoom so they keep a constant screen size.
function svgEl(tag, attrs = {}, parent = null) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

function trafficColor(f) {
  if (f < 1.15) return "var(--light)";
  if (f < 1.45) return "var(--moderate)";
  return "var(--heavy)";
}

const ROAD_PX = { avenue: 7, street: 4.5, side: 3, connector: 2.4 };
const LINE_COLORS = { B1: "#e07b00", B2: "#c2185b", B3: "#00897b", B4: "#6d4c41", B5: "#5c6bc0", M1: "#d81b60", M2: "#1e88e5" };
const POI_STYLE = {
  home: ["#1f4fd1", "⌂"], university: ["#5e35b1", "U"], hospital: ["#d32f2f", "H"], clinic: ["#e57373", "+"],
  city_centre: ["#37474f", "C"], shopping_centre: ["#f57c00", "S"], shopping: ["#fb8c00", "S"], park: ["#2e7d32", "P"],
  workplace: ["#455a64", "W"], bus_terminal: ["#e07b00", "B"], metro_station: ["#d81b60", "M"], landmark: ["#6d4c41", "★"],
  library: ["#00838f", "L"], civic: ["#37474f", "G"], museum: ["#8e24aa", "♦"], stadium: ["#558b2f", "◎"],
  pier: ["#0277bd", "⚓"], school: ["#00897b", "S"], residential: ["#1565c0", "R"],
};
const MAJOR_KINDS = new Set(["home", "university", "hospital", "city_centre", "shopping_centre", "bus_terminal", "workplace", "stadium", "pier"]);

function unitsPerPx() {
  const rect = $("#map").getBoundingClientRect();
  const v = state.view;
  if (!rect.width || !rect.height) return 1;
  return Math.max(v.w / rect.width, v.h / rect.height);
}

function setView(v) {
  const b = state.baseView;
  if (b) {  // clamp zoom between ~700 m wide and 1.6x the whole city
    const minW = 700, maxW = b.w * 1.6;
    const s = v.w < minW ? minW / v.w : v.w > maxW ? maxW / v.w : 1;
    if (s !== 1) { const cx = v.x + v.w / 2, cy = v.y + v.h / 2; v = { x: cx - v.w * s / 2, y: cy - v.h * s / 2, w: v.w * s, h: v.h * s }; }
  }
  state.view = v;
  $("#map").setAttribute("viewBox", `${v.x} ${v.y} ${v.w} ${v.h}`);
  scheduleRescale();
}

let rescalePending = false;
function scheduleRescale() {
  if (rescalePending) return;
  rescalePending = true;
  requestAnimationFrame(() => { rescalePending = false; rescale(); });
}

// Keep markers/labels at constant screen size and hide labels that would overlap.
function rescale() {
  const k = unitsPerPx();
  state.k = k;
  const svg = $("#map");
  svg.classList.toggle("zoom-near", k < 4.2);
  svg.querySelectorAll("[data-sx]").forEach((g) => {
    const rot = g.dataset.rot ? ` rotate(${g.dataset.rot})` : "";
    g.setAttribute("transform", `translate(${g.dataset.sx} ${g.dataset.sy})${rot} scale(${k})`);
  });
  declutter(k);
}

function declutter(k) {
  const placed = [];
  const labels = [...$("#map").querySelectorAll("g.lbl")].sort((a, b) => a.dataset.rank - b.dataset.rank);
  const near = k < 4.2;
  for (const g of labels) {
    if (g.dataset.lod === "near" && !near) { g.style.display = "none"; continue; }
    const w = Number(g.dataset.w) * k, h = 16 * k;
    const x = Number(g.dataset.sx) - w / 2, y = Number(g.dataset.sy) + Number(g.dataset.dy || 0) * k - h / 2;
    const box = [x, y, x + w, y + h];
    const hit = placed.some((p) => !(box[2] < p[0] || box[0] > p[2] || box[3] < p[1] || box[1] > p[3]));
    g.style.display = hit ? "none" : "";
    if (!hit) placed.push(box);
  }
}

function fitView() {
  const c = state.city;
  const rect = $("#map").getBoundingClientRect();
  const bb = c.bbox || { min_x: 0, min_y: 0, max_x: 1000, max_y: 1000 };
  const pad = 60;
  let x = bb.min_x - pad, y = bb.min_y - pad, w = bb.max_x - bb.min_x + 2 * pad, h = bb.max_y - bb.min_y + 2 * pad;
  if (rect.width && rect.height) {  // match the panel's aspect ratio so the city fills it
    const ar = rect.width / rect.height;
    if (w / h < ar) { const nw = h * ar; x -= (nw - w) / 2; w = nw; } else { const nh = w / ar; y -= (nh - h) / 2; h = nh; }
  }
  state.baseView = { x, y, w, h };
  setView({ ...state.baseView });
}

async function loadCity() {
  const city = await api("/api/city");
  state.city = city;
  state.nodes = Object.fromEntries(city.nodes.map((n) => [n.id, n]));
  drawMap();
  paintTraffic();
  paintDisruptions();
  fillDisruptionTargets();
  fitView();
  if (state.routes) drawRoutes();
  new ResizeObserver(() => { if (state.baseView) fitView(); }).observe($("#map"));
}

function pts(ids) {
  return ids.map((id) => state.nodes[id]).filter(Boolean).map((n) => `${n.x},${n.y}`).join(" ");
}

function addLabel(parent, { x, y, text, cls, rank, lod, dy = 0, rot = null, title = null }) {
  const g = svgEl("g", { class: `lbl ${cls}`, "data-sx": x, "data-sy": y, "data-rank": rank, "data-dy": dy, "data-w": text.length * 6.6 + 8 }, parent);
  if (lod) g.dataset.lod = lod;
  if (rot !== null) g.dataset.rot = rot;
  const t = svgEl("text", { x: 0, y: dy, "text-anchor": "middle", "dominant-baseline": "middle" }, g);
  t.textContent = text;
  if (title) svgEl("title", {}, g).textContent = title;
  return g;
}

function drawMap() {
  const svg = $("#map");
  svg.innerHTML = "";
  const N = state.nodes, c = state.city, m = c.map || {};
  const gBase = svgEl("g", { class: "layer-base" }, svg);
  for (const a of m.areas || []) {
    const poly = svgEl("polygon", { points: a.points.map((p) => p.join(",")).join(" "), class: `area area-${a.kind}` }, gBase);
    svgEl("title", {}, poly).textContent = a.name;
  }
  if (m.river) {
    svgEl("polyline", { points: m.river.points.map((p) => p.join(",")).join(" "), class: "river", "stroke-width": m.river.width_m }, gBase);
  }
  // roads: casing then fill, both screen-constant widths
  const gRoads = svgEl("g", { class: "layer-roads" }, svg);
  const order = ["connector", "side", "street", "avenue"];
  const roads = [...c.roads].sort((a, b) => order.indexOf(a.class) - order.indexOf(b.class));
  for (const r of roads) {
    const a = N[r.from], b = N[r.to], w = ROAD_PX[r.class] || 3;
    svgEl("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: `road-case${r.bridge ? " bridge" : ""}`, "stroke-width": w + 2.5, "vector-effect": "non-scaling-stroke" }, gRoads);
  }
  for (const r of roads) {
    const a = N[r.from], b = N[r.to], w = ROAD_PX[r.class] || 3;
    const f = state.traffic?.[r.id];
    const ln = svgEl("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: "road", "data-id": r.id, "data-name": r.name, stroke: f ? trafficColor(f) : "#ffffff", "stroke-width": w, "vector-effect": "non-scaling-stroke" }, gRoads);
    svgEl("title", {}, ln).textContent = `${r.name}${r.bridge ? " (bridge)" : ""} — ${r.class}, traffic ×${f ?? "?"}, ${r.length_m} m`;
  }
  // transit lines
  const gBus = svgEl("g", { class: "layer-bus" }, svg);
  const gMetro = svgEl("g", { class: "layer-metro" }, svg);
  for (const ln of c.transit_lines) {
    const col = LINE_COLORS[ln.id] || "#888";
    if (ln.mode === "bus") {
      const pl = svgEl("polyline", { points: pts(ln.path), class: "bus-line", "data-line": ln.id, stroke: col, "vector-effect": "non-scaling-stroke" }, gBus);
      svgEl("title", {}, pl).textContent = ln.name;
    } else {
      svgEl("polyline", { points: pts(ln.path), class: "metro-case", "vector-effect": "non-scaling-stroke" }, gMetro);
      const pl = svgEl("polyline", { points: pts(ln.path), class: "metro-line", "data-line": ln.id, stroke: col, "vector-effect": "non-scaling-stroke" }, gMetro);
      svgEl("title", {}, pl).textContent = `${ln.name} (underground, not affected by road traffic)`;
    }
  }
  svgEl("g", { id: "route-layer" }, svg);
  // labels and markers
  const gLabels = svgEl("g", { class: "layer-labels" }, svg);
  for (const d of m.districts || []) addLabel(gLabels, { x: d.x, y: d.y, text: d.name.toUpperCase(), cls: "district", rank: 50 });
  const byName = {};
  for (const r of c.roads) (byName[r.name] ||= []).push(r);
  for (const [name, rs] of Object.entries(byName)) {
    const len = (r) => Math.hypot(N[r.to].x - N[r.from].x, N[r.to].y - N[r.from].y);
    const sorted = [...rs].sort((a, b) => len(b) - len(a));
    const total = rs.reduce((s, r) => s + len(r), 0);
    const picks = [sorted[0]];
    if (total > 3000) {  // long roads get a second label far from the first
      const f = sorted[0], fx = (N[f.from].x + N[f.to].x) / 2, fy = (N[f.from].y + N[f.to].y) / 2;
      const far = sorted.slice(1, 6).sort((a, b) => Math.hypot((N[b.from].x + N[b.to].x) / 2 - fx, (N[b.from].y + N[b.to].y) / 2 - fy) - Math.hypot((N[a.from].x + N[a.to].x) / 2 - fx, (N[a.from].y + N[a.to].y) / 2 - fy))[0];
      if (far) picks.push(far);
    }
    for (const r of picks) {
      const a = N[r.from], b = N[r.to];
      let ang = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI;
      if (ang > 90) ang -= 180; if (ang < -90) ang += 180;
      const major = r.class === "avenue";
      addLabel(gLabels, { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, text: name, cls: `road-name ${r.class}`, rank: major ? 30 : 60, lod: major ? null : "near", rot: ang, dy: -9 });
    }
  }
  const gMarkers = svgEl("g", { class: "layer-markers" }, svg);
  const busStops = new Set(c.transit_lines.filter((l) => l.mode === "bus").flatMap((l) => l.stops));
  const locsByNode = {};
  for (const loc of c.locations) (locsByNode[loc.node] ||= []).push(loc);
  for (const n of c.nodes) {
    if (busStops.has(n.id) && !locsByNode[n.id]) {
      const g = svgEl("g", { "data-sx": n.x, "data-sy": n.y }, gMarkers);
      svgEl("rect", { x: -4, y: -4, width: 8, height: 8, rx: 2, class: "bus-stop" }, g);
    }
  }
  for (const [nodeId, locs] of Object.entries(locsByNode)) {
    const n = N[nodeId];
    const home = locs.find((l) => l.kind === "home");
    const main = home || locs.find((l) => l.kind !== "metro_station") || locs[0];
    const [color, glyph] = POI_STYLE[main.kind] || ["#455a64", "•"];
    const g = svgEl("g", { "data-sx": n.x, "data-sy": n.y, class: "poi" }, gMarkers);
    if (home) {
      svgEl("path", { d: "M -11 9 L -11 -2 L 0 -12 L 11 -2 L 11 9 Z", class: "home-marker" }, g);
    } else {
      svgEl("circle", { r: 9, fill: color, class: "poi-dot" }, g);
      svgEl("text", { y: 0.5, class: "poi-glyph", "text-anchor": "middle", "dominant-baseline": "middle" }, g).textContent = glyph;
    }
    if (locs.some((l) => l.kind === "metro_station") && main.kind !== "metro_station") {
      svgEl("rect", { x: 6, y: 4, width: 11, height: 11, rx: 2, fill: "#d81b60", stroke: "#fff", "stroke-width": 1.5 }, g);
      svgEl("text", { x: 11.5, y: 10, class: "poi-glyph small", "text-anchor": "middle", "dominant-baseline": "middle" }, g).textContent = "M";
    }
    if (busStops.has(nodeId)) svgEl("rect", { x: -17, y: 4, width: 9, height: 9, rx: 2, class: "bus-stop" }, g);
    svgEl("title", {}, g).textContent = locs.map((l) => l.name).join(" · ") + ` (${n.district})`;
    const label = home ? "Home" : main.name.replace(/ \(.*\)$/, "");
    const rank = home ? 0 : MAJOR_KINDS.has(main.kind) ? 10 : main.kind === "metro_station" ? 15 : 20;
    addLabel(gLabels, { x: n.x, y: n.y, text: label, cls: `poi-label${home ? " home" : ""}`, rank, lod: rank >= 20 ? "near" : null, dy: -20 });
  }
  drawRoutes();
  applyLayerToggles();
}

function legPoints(leg) { return pts(leg.path || []); }

function drawRoutes() {
  const layer = $("#route-layer");
  if (!layer) return;
  layer.innerHTML = "";
  if (!state.routes) return;
  const sel = state.routes.options.find((o) => o.route_id === state.selectedRouteId);
  for (const opt of state.routes.options) {
    if (opt === sel) continue;
    for (const leg of opt.legs) svgEl("polyline", { points: legPoints(leg), class: "route-alt", "vector-effect": "non-scaling-stroke" }, layer);
  }
  if (!sel) return;
  for (const leg of sel.legs) {
    svgEl("polyline", { points: legPoints(leg), class: "route-case", "vector-effect": "non-scaling-stroke" }, layer);
    const pl = svgEl("polyline", { points: legPoints(leg), class: `route-main mode-${leg.mode}`, "vector-effect": "non-scaling-stroke" }, layer);
    if (leg.line && LINE_COLORS[leg.line]) pl.style.stroke = LINE_COLORS[leg.line];  // CSS would override the attribute
    svgEl("title", {}, pl).textContent = `${leg.line_name || leg.mode}: ${leg.from_name} → ${leg.to_name}, ${leg.time_min} min`;
  }
  const first = state.nodes[sel.legs[0]?.from], last = state.nodes[sel.legs[sel.legs.length - 1]?.to];
  for (const [n, txt, cls] of [[first, "A", "pin-a"], [last, "B", "pin-b"]]) {
    if (!n) continue;
    const g = svgEl("g", { "data-sx": n.x, "data-sy": n.y }, layer);
    svgEl("circle", { r: 11, class: `pin ${cls}` }, g);
    svgEl("text", { y: 0.5, class: "poi-glyph", "text-anchor": "middle", "dominant-baseline": "middle" }, g).textContent = txt;
  }
  scheduleRescale();
}

function applyLayerToggles() {
  const svg = $("#map");
  document.querySelectorAll(".layer-toggle input").forEach((cb) => svg.classList.toggle(`hide-${cb.value}`, !cb.checked));
}

function zoomBy(scale, px = null, py = null) {
  const v = state.view;
  px ??= v.x + v.w / 2; py ??= v.y + v.h / 2;
  setView({ x: px - (px - v.x) * scale, y: py - (py - v.y) * scale, w: v.w * scale, h: v.h * scale });
}

function enableMapNavigation() {
  const svg = $("#map");
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    const rect = svg.getBoundingClientRect();
    const v = state.view, k = unitsPerPx();
    // map the cursor through the letterboxed viewBox (preserveAspectRatio xMidYMid meet)
    const px = v.x + v.w / 2 + (e.clientX - rect.left - rect.width / 2) * k;
    const py = v.y + v.h / 2 + (e.clientY - rect.top - rect.height / 2) * k;
    zoomBy(e.deltaY > 0 ? 1.15 : 1 / 1.15, px, py);
  }, { passive: false });
  let drag = null;
  svg.addEventListener("mousedown", (e) => { drag = { x: e.clientX, y: e.clientY, v: { ...state.view }, k: unitsPerPx() }; svg.classList.add("dragging"); });
  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    setView({ ...drag.v, x: drag.v.x - (e.clientX - drag.x) * drag.k, y: drag.v.y - (e.clientY - drag.y) * drag.k });
  });
  window.addEventListener("mouseup", () => { drag = null; svg.classList.remove("dragging"); });
  svg.addEventListener("dblclick", () => setView({ ...state.baseView }));
  $("#zoom-in").addEventListener("click", () => zoomBy(1 / 1.4));
  $("#zoom-out").addEventListener("click", () => zoomBy(1.4));
  $("#zoom-reset").addEventListener("click", () => setView({ ...state.baseView }));
  document.querySelectorAll(".layer-toggle input").forEach((cb) => cb.addEventListener("change", applyLayerToggles));
}

// ---------------------------------------------------------------- route table
const CONSTRAINT_SHORT = { max_fare_credits: "budget", arrive_by: "deadline", max_walking_m: "walking", max_transfers: "transfers" };
const COST_LABELS = {
  base_fuel_credits: "Base fuel", congestion_fuel_credits: "Congestion fuel", operating_cost_credits: "Operating cost",
  parking_credits: "Parking", fare_credits: "Fares", transfer_discount_credits: "Transfer discount",
};

function costText(o) {
  const parts = Object.entries(o.cost_breakdown || {}).map(([k, v]) => `${COST_LABELS[k] || k}: ${v} cr`);
  return parts.length ? parts.join(" + ") + ` = ${o.fare_credits} cr` : "free";
}

function legLine(lg) {
  const km = lg.distance_m >= 1000 ? `${(lg.distance_m / 1000).toFixed(1)} km` : `${lg.distance_m} m`;
  if (lg.mode === "walk") return `Walk ${km} to ${esc(lg.to_name)} · ${lg.time_min} min`;
  if (lg.mode === "car") {
    const via = lg.roads?.length ? ` via ${esc(lg.roads.slice(0, 3).join(", "))}` : "";
    return `Car ${km}${via} to ${esc(lg.to_name)} · driving ${lg.driving_min} min` +
      (lg.traffic_delay_min ? ` (incl. +${lg.traffic_delay_min} min traffic)` : "") +
      ` · access ${lg.origin_access_min} min + parking ${lg.parking_access_min} min · fuel ${lg.fuel_l} l · ${lg.fare_credits} cr`;
  }
  const ride = (lg.time_min - lg.wait_min).toFixed(1);
  return `${esc(lg.line_name)}: ${esc(lg.from_name)} → ${esc(lg.to_name)} · wait ${lg.wait_min} min (every ${lg.headway_min} min) · ride ${ride} min` +
    (lg.traffic_delay_min ? ` (incl. +${lg.traffic_delay_min} min traffic)` : "") + ` · ${lg.fare_credits} cr`;
}

function detailRow(o) {
  const tr = document.createElement("tr");
  tr.className = "detail";
  const costs = Object.entries(o.cost_breakdown || {}).map(([k, v]) =>
    `<span class="${v < 0 ? "disc" : ""}">${esc(COST_LABELS[k] || k)} ${v} cr</span>`).join("");
  tr.innerHTML = `<td colspan="9"><ol class="legs">${o.legs.map((lg) => `<li>${legLine(lg)}</li>`).join("")}</ol>
    <div class="costs">${costs || "<span>No cost (walking)</span>"}<b>Total ${o.fare_credits} cr</b></div>
    <div class="fine">Departs ${esc(o.departure_time)}, arrives ${esc(o.arrival_time)} · delay risk up to +${o.delay_risk_min} min (simulation estimate, not a guarantee) · route ${esc(o.route_id)}</div></td>`;
  return tr;
}

function renderRoutes() {
  const tbody = $("#routes-table tbody");
  const r = state.routes;
  if (!r) { tbody.innerHTML = `<tr class="empty"><td colspan="9">No routes yet.</td></tr>`; return; }
  const sc = r.scenario || {};
  $("#routes-sub").textContent = `${r.origin.name} → ${r.destination.name} · departs ${r.simulation_time}${sc.what_if ? " (what-if)" : ""} · revision ${sc.revision || "?"} · values from the route engine via MCP`;
  updateStale();
  const s = r.summary;
  const anyConstraints = r.options.some((o) => Object.keys(o.constraints || {}).length);
  $("#routes-table").classList.toggle("no-cons", !anyConstraints);
  tbody.innerHTML = "";
  for (const o of r.options) {
    const tr = document.createElement("tr");
    const selected = o.route_id === state.selectedRouteId;
    if (selected) tr.classList.add("selected");
    const tags = (o.route_id === s.fastest_route_id ? '<span class="tag fast">FASTEST</span>' : "") +
      (o.route_id === s.cheapest_route_id ? '<span class="tag cheap">CHEAPEST</span>' : "") +
      (o.route_id === s.most_reliable_route_id ? '<span class="tag rel">MOST RELIABLE</span>' : "") +
      (s.best_match_route_id && o.route_id === s.best_match_route_id ? `<span class="tag match" title="Best match for the stated preference: ${esc(s.preference)}">BEST MATCH</span>` : "");
    const checks = Object.entries(o.constraints || {});
    const cons = checks.length
      ? checks.map(([k, c]) => `<span class="${c.satisfied ? "ok-txt" : "bad-txt"}" title="${esc(k)}: ${esc(c.value)} / limit ${esc(c.limit)}">${c.satisfied ? "✓" : "✗"} ${esc(CONSTRAINT_SHORT[k] || k)}</span>`).join(" ")
      : '<span class="sub">none set</span>';
    tr.innerHTML = `<td class="opt">${esc(o.label)}${tags}</td><td>${o.total_time_min} min</td><td>${esc(o.arrival_time)}</td>
      <td title="${esc(costText(o))}">${o.fare_credits} cr</td><td>${o.walking_distance_m} m</td><td>${o.transfers}</td>
      <td class="lvl-${esc(o.traffic_exposure)}" title="traffic delay ${o.traffic_delay_min} min">${esc(o.traffic_exposure)}${o.traffic_delay_min ? ` +${o.traffic_delay_min}` : ""}</td>
      <td class="rel-${esc(o.reliability)}" title="delay risk up to +${o.delay_risk_min} min (estimate)">${esc(o.reliability)} +${o.delay_risk_min}</td><td class="col-cons">${cons}</td>`;
    tr.addEventListener("click", () => { state.selectedRouteId = o.route_id; renderRoutes(); drawRoutes(); });
    tbody.appendChild(tr);
    if (selected) tbody.appendChild(detailRow(o));
  }
}

// ---------------------------------------------------------------- trace
function renderTrace(result, userText) {
  const ol = $("#trace");
  ol.querySelector(".empty")?.remove();
  state.turn += 1;
  const sep = document.createElement("li");
  sep.className = "turn-sep";
  sep.textContent = `Turn ${state.turn}: “${userText.length > 60 ? userText.slice(0, 57) + "…" : userText}”`;
  ol.appendChild(sep);
  for (const ev of result.trace) {
    const li = document.createElement("li");
    li.className = ev.kind === "discovery" ? "discovery" : ev.status;
    const args = ev.kind === "tool_call" ? `<div class="t-args">${esc(JSON.stringify(ev.arguments))}</div>` : "";
    if (ev.kind === "validation") li.classList.add("validation");
    const details = ev.result != null
      ? `<details><summary>structured result</summary><pre>${esc(JSON.stringify(ev.result, null, 2))}</pre></details>` : "";
    li.innerHTML = `<div class="t-head"><span class="t-step">#${ev.step}</span><span class="t-tool">${esc(ev.tool)}</span>
      <span class="t-status">${esc(ev.kind === "discovery" ? "discovery" : ev.status)}</span><span class="t-dur">${ev.duration_ms ? ev.duration_ms + " ms" : ""}</span></div>
      ${args}<div class="t-sum">${esc(ev.summary)}</div>${details}`;
    ol.appendChild(li);
  }
  if (result.tool_calls === 0) {
    const li = document.createElement("li");
    li.className = "ok";
    li.innerHTML = `<div class="t-sum">No MCP tool was needed for this message.</div>`;
    ol.appendChild(li);
  }
  ol.scrollTop = ol.scrollHeight;
  $("#trace-stats").textContent = `Last turn: ${result.llm_calls} LLM calls · ${result.tool_calls} MCP tool calls · ` +
    `${result.llm_seconds}s model time · status ${result.status}. Model reasoning is hidden and never stored.`;
}

// ---------------------------------------------------------------- chat
function addMessage(cls, html) {
  const div = document.createElement("div");
  div.className = `msg ${cls}`;
  div.innerHTML = html;
  $("#messages").appendChild(div);
  $("#messages").scrollTop = $("#messages").scrollHeight;
  return div;
}

// Route re-validation results shown verbatim from the MCP tool result (not model text).
function routeCheckNote(result) {
  const checks = (result.trace || []).filter((e) => e.tool === "check_route" && e.result && e.result.ok && e.result.status !== "ok");
  return checks.map((e) => `<div class="route-check">⚠ Route check (MCP): <b>${esc(e.result.status)}</b> — ${esc((e.result.reasons || []).join("; "))}</div>`).join("");
}

async function send(text) {
  text = text.trim();
  if (!text) return;
  $("#send-btn").disabled = true;
  setSimControlsDisabled(true);
  $("#input").value = "";
  addMessage("user", esc(text));
  const pending = addMessage("assistant pending", `MOVA is working (local model)… <span class='elapsed'>0s</span>${state.sim?.running ? " · clock held for a consistent traffic state" : ""}`);
  const t0 = Date.now();
  const timer = setInterval(() => { pending.querySelector(".elapsed").textContent = `${Math.round((Date.now() - t0) / 1000)}s`; }, 1000);
  try {
    const result = await api("/api/chat", { method: "POST", body: JSON.stringify({ message: text, session_id: state.sessionId }) });
    state.sessionId = result.session_id;
    localStorage.setItem("mova.session", state.sessionId);
    pending.remove();
    addMessage("assistant", renderText(result.reply) + routeCheckNote(result) + `<span class="meta">${result.tool_calls} tool call(s) · ${Math.round((Date.now() - t0) / 1000)}s</span>`);
    renderTrace(result, text);
    if (result.routes) {
      state.routes = result.routes;
      state.selectedRouteId = result.routes.summary.best_match_route_id || result.routes.summary.fastest_valid_route_id || result.routes.summary.fastest_route_id;
      renderRoutes();
      drawRoutes();
    }
  } catch (e) {
    pending.remove();
    addMessage("error", esc(`Error: ${e.message}`));
  } finally {
    clearInterval(timer);
    $("#send-btn").disabled = false;
    setSimControlsDisabled(false);
    refreshSim().catch(() => {});
    $("#input").focus();
  }
}

// Restore the conversation after a page reload: the server keeps messages, last routes and task state.
async function restoreSession() {
  if (!state.sessionId) return;
  try {
    const s = await api(`/api/session?session_id=${encodeURIComponent(state.sessionId)}`);
    if (!s.messages?.length) return;
    $("#messages").innerHTML = '<div class="msg assistant intro">Conversation restored after reload.</div>';
    for (const m of s.messages) addMessage(`${m.role === "user" ? "user" : "assistant"} restored`, m.role === "user" ? esc(m.content) : renderText(m.content));
    if (s.routes) {
      state.routes = s.routes;
      state.selectedRouteId = s.routes.summary.best_match_route_id || s.routes.summary.fastest_valid_route_id || s.routes.summary.fastest_route_id;
      renderRoutes();
      if (state.nodes) drawRoutes();
    }
  } catch (e) { /* nothing to restore */ }
}

function init() {
  $("#composer").addEventListener("submit", (e) => { e.preventDefault(); send($("#input").value); });
  $("#input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send($("#input").value); }
  });
  document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => send(c.textContent)));
  $("#reset-btn").addEventListener("click", async () => {
    if (state.sessionId) await api("/api/reset", { method: "POST", body: JSON.stringify({ session_id: state.sessionId }) }).catch(() => {});
    state.sessionId = null; localStorage.removeItem("mova.session");
    $("#messages").innerHTML = '<div class="msg assistant intro">New conversation started.</div>';
    state.routes = null; state.selectedRouteId = null;   // no routes from an earlier conversation
    $("#routes-sub").textContent = "Ask MOVA for a route to compare options.";
    renderRoutes(); drawRoutes(); updateStale();
  });
  enableMapNavigation();
  enableSimControls();
  loadHeader();
  restoreSession();
  loadCity().catch((e) => addMessage("error", esc(`Could not load the city map: ${e.message}`)));
}

init();
