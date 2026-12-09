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
  turn: 0,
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
  try {
    const ctx = await api("/api/context");
    $("#sim-time").textContent = `${ctx.day} ${ctx.time} (${ctx.day_type})`;
    $("#sim-scenario").textContent = ctx.scenario_id;
    $("#sim-seed").textContent = ctx.seed;
  } catch (e) { $("#sim-time").textContent = "unavailable"; }
  try {
    const h = await api("/api/health");
    const el = $("#health");
    el.classList.toggle("ok", !!h.ready);
    el.classList.toggle("bad", !h.ready);
    $("#health-text").textContent = h.ready
      ? `${h.model} · Ollama ${h.ollama_version} · MCP ${h.mcp.tools.length} tools`
      : (h.error || "Not ready");
    el.title = h.ready ? `Thinking output hidden (mode: ${h.think_mode}). MCP server: ${h.mcp.server}` : (h.error || "");
  } catch (e) {
    $("#health").classList.add("bad");
    $("#health-text").textContent = "Backend unreachable";
  }
}

// ---------------------------------------------------------------- map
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

const ROAD_WIDTH = { avenue: 14, street: 10, side: 7, connector: 6 };

function setView(v) {
  state.view = v;
  $("#map").setAttribute("viewBox", `${v.x} ${v.y} ${v.w} ${v.h}`);
}

async function loadCity() {
  const city = await api("/api/city");
  state.city = city;
  state.nodes = Object.fromEntries(city.nodes.map((n) => [n.id, n]));
  const xs = city.nodes.map((n) => n.x), ys = city.nodes.map((n) => n.y);
  const pad = 260;
  state.baseView = { x: Math.min(...xs) - pad, y: Math.min(...ys) - pad, w: Math.max(...xs) - Math.min(...xs) + 2 * pad, h: Math.max(...ys) - Math.min(...ys) + 2 * pad };
  setView({ ...state.baseView });
  drawMap();
}

function drawMap() {
  const svg = $("#map");
  svg.innerHTML = "";
  const N = state.nodes;
  const gRoads = svgEl("g", {}, svg);
  const labelled = new Set();
  for (const r of state.city.roads) {
    const a = N[r.from], b = N[r.to];
    const line = svgEl("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: "road", stroke: trafficColor(r.traffic_factor), "stroke-width": ROAD_WIDTH[r.class] || 8 }, gRoads);
    const t = svgEl("title", {}, line);
    t.textContent = `${r.name} — traffic x${r.traffic_factor} (${r.length_m} m)`;
    if (!labelled.has(r.name)) {
      labelled.add(r.name);
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      let ang = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI;
      if (ang > 90) ang -= 180; if (ang < -90) ang += 180;
      const lab = svgEl("text", { x: mx, y: my - 18, class: "road-label", "text-anchor": "middle", transform: `rotate(${ang} ${mx} ${my})` }, gRoads);
      lab.textContent = r.name;
    }
  }
  const gTransit = svgEl("g", {}, svg);
  for (const ln of state.city.transit_lines.filter((l) => l.mode === "metro")) {
    const pts = ln.stops.map((s) => `${N[s].x + 18},${N[s].y + 18}`).join(" ");
    svgEl("polyline", { points: pts, class: "metro-line" }, gTransit);
  }
  svgEl("g", { id: "route-layer" }, svg);
  const gNodes = svgEl("g", {}, svg);
  const kinds = {};
  for (const loc of state.city.locations) (kinds[loc.node] ||= []).push(loc.kind);
  const metroStops = new Set(state.city.transit_lines.filter((l) => l.mode === "metro").flatMap((l) => l.stops));
  const busStops = new Set(state.city.transit_lines.filter((l) => l.mode === "bus").flatMap((l) => l.stops));
  for (const n of state.city.nodes) {
    const isHome = (kinds[n.id] || []).includes("home");
    if (isHome) {
      svgEl("path", { d: `M ${n.x - 30} ${n.y + 22} L ${n.x - 30} ${n.y - 6} L ${n.x} ${n.y - 34} L ${n.x + 30} ${n.y - 6} L ${n.x + 30} ${n.y + 22} Z`, fill: "#1f4fd1", stroke: "#fff", "stroke-width": 5 }, gNodes);
    } else {
      svgEl("circle", { cx: n.x, cy: n.y, r: 17, fill: "#fff", stroke: "#1d2433", "stroke-width": 5 }, gNodes);
    }
    if (metroStops.has(n.id)) svgEl("rect", { x: n.x + 8, y: n.y + 8, width: 22, height: 22, rx: 4, fill: "var(--metro)" }, gNodes);
    if (busStops.has(n.id)) svgEl("rect", { x: n.x - 30, y: n.y + 8, width: 18, height: 18, rx: 3, fill: "#e5a224" }, gNodes);
    const label = svgEl("text", { x: n.x, y: n.y - 46, class: "node-label", "text-anchor": "middle" }, gNodes);
    label.textContent = isHome ? "Home" : n.name;
    const title = svgEl("title", {}, label);
    title.textContent = `${n.name} (${n.district})`;
  }
  drawRoutes();
}

function legPoints(leg) {
  return (leg.path || []).map((id) => state.nodes[id]).filter(Boolean).map((n) => `${n.x},${n.y}`).join(" ");
}

function drawRoutes() {
  const layer = $("#route-layer");
  if (!layer) return;
  layer.innerHTML = "";
  if (!state.routes) return;
  for (const opt of state.routes.options) {
    if (opt.route_id === state.selectedRouteId) continue;
    for (const leg of opt.legs) svgEl("polyline", { points: legPoints(leg), class: "route-alt" }, layer);
  }
  const sel = state.routes.options.find((o) => o.route_id === state.selectedRouteId);
  if (sel) {
    for (const leg of sel.legs) {
      const pl = svgEl("polyline", { points: legPoints(leg), class: "route-main" }, layer);
      if (leg.mode === "walk") pl.setAttribute("stroke-dasharray", "2 26");
      if (leg.mode === "metro") pl.setAttribute("stroke", "var(--metro)");
    }
  }
}

function enableMapNavigation() {
  const svg = $("#map");
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    const rect = svg.getBoundingClientRect();
    const v = state.view;
    const scale = e.deltaY > 0 ? 1.12 : 1 / 1.12;
    const px = v.x + ((e.clientX - rect.left) / rect.width) * v.w;
    const py = v.y + ((e.clientY - rect.top) / rect.height) * v.h;
    setView({ x: px - (px - v.x) * scale, y: py - (py - v.y) * scale, w: v.w * scale, h: v.h * scale });
  }, { passive: false });
  let drag = null;
  svg.addEventListener("mousedown", (e) => { drag = { x: e.clientX, y: e.clientY, v: { ...state.view } }; svg.classList.add("dragging"); });
  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    const rect = svg.getBoundingClientRect();
    const k = Math.max(drag.v.w / rect.width, drag.v.h / rect.height);
    setView({ ...drag.v, x: drag.v.x - (e.clientX - drag.x) * k, y: drag.v.y - (e.clientY - drag.y) * k });
  });
  window.addEventListener("mouseup", () => { drag = null; svg.classList.remove("dragging"); });
  svg.addEventListener("dblclick", () => setView({ ...state.baseView }));
}

// ---------------------------------------------------------------- route table
function renderRoutes() {
  const tbody = $("#routes-table tbody");
  const r = state.routes;
  if (!r) { tbody.innerHTML = `<tr class="empty"><td colspan="8">No routes yet.</td></tr>`; return; }
  $("#routes-sub").textContent = `${r.origin.name} → ${r.destination.name} · ${r.simulation_time} · values from the route engine via MCP`;
  const s = r.summary;
  tbody.innerHTML = "";
  for (const o of r.options) {
    const tr = document.createElement("tr");
    if (o.route_id === state.selectedRouteId) tr.classList.add("selected");
    const tags = (o.route_id === s.fastest_route_id ? '<span class="tag fast">FASTEST</span>' : "") +
      (o.route_id === s.cheapest_route_id ? '<span class="tag cheap">CHEAPEST</span>' : "");
    const checks = Object.entries(o.constraints || {});
    const cons = checks.length
      ? checks.map(([k, c]) => `<span class="${c.satisfied ? "ok-txt" : "bad-txt"}" title="${esc(k)}: ${esc(c.value)} / limit ${esc(c.limit)}">${c.satisfied ? "✓" : "✗"} ${esc(k.replace(/_/g, " "))}</span>`).join(" ")
      : '<span class="sub">none set</span>';
    tr.innerHTML = `<td>${esc(o.label)}${tags}</td><td>${o.total_time_min} min</td><td>${esc(o.arrival_time)}</td>
      <td>${o.fare_credits} cr</td><td>${o.walking_distance_m} m</td><td>${o.transfers}</td>
      <td class="lvl-${esc(o.traffic_exposure)}">${esc(o.traffic_exposure)}${o.traffic_delay_min ? ` (+${o.traffic_delay_min} min)` : ""}</td><td>${cons}</td>`;
    tr.addEventListener("click", () => { state.selectedRouteId = o.route_id; renderRoutes(); drawRoutes(); });
    tbody.appendChild(tr);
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
    const args = ev.kind === "discovery" ? "" : `<div class="t-args">${esc(JSON.stringify(ev.arguments))}</div>`;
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

async function send(text) {
  text = text.trim();
  if (!text) return;
  $("#send-btn").disabled = true;
  $("#input").value = "";
  addMessage("user", esc(text));
  const pending = addMessage("assistant pending", "MOVA is working (local model)… <span class='elapsed'>0s</span>");
  const t0 = Date.now();
  const timer = setInterval(() => { pending.querySelector(".elapsed").textContent = `${Math.round((Date.now() - t0) / 1000)}s`; }, 1000);
  try {
    const result = await api("/api/chat", { method: "POST", body: JSON.stringify({ message: text, session_id: state.sessionId }) });
    state.sessionId = result.session_id;
    localStorage.setItem("mova.session", state.sessionId);
    pending.remove();
    addMessage("assistant", renderText(result.reply) + `<span class="meta">${result.tool_calls} tool call(s) · ${Math.round((Date.now() - t0) / 1000)}s</span>`);
    renderTrace(result, text);
    if (result.routes) {
      state.routes = result.routes;
      state.selectedRouteId = result.routes.summary.fastest_route_id;
      renderRoutes();
      drawRoutes();
    }
  } catch (e) {
    pending.remove();
    addMessage("error", esc(`Error: ${e.message}`));
  } finally {
    clearInterval(timer);
    $("#send-btn").disabled = false;
    $("#input").focus();
  }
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
  });
  enableMapNavigation();
  loadHeader();
  loadCity().catch((e) => addMessage("error", esc(`Could not load the city map: ${e.message}`)));
}

init();
