"use strict";

const POLL_MS = 3000;
const HISTORY = 40;            // points kept per host for sparklines
const hist = {};              // host_id -> [{cpu,mem}]
let failures = 0;

const $ = (id) => document.getElementById(id);
const pct = (n) => (n == null ? "—" : `${Number(n).toFixed(0)}%`);

function fmtUptime(s) {
  if (!s) return "—";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600);
  if (d > 0) return `up ${d}d ${h}h`;
  const m = Math.floor((s % 3600) / 60);
  return `up ${h}h ${m}m`;
}
function ago(ts) {
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  return `${Math.floor(s / 3600)}h`;
}

function metricRow(label, value, state) {
  const cls = state === "ok" ? "" : ` ${state}`;
  return `<div class="metric${cls}">
    <span class="k">${label}</span>
    <span class="track"><span class="bar" style="width:${Math.min(100, value)}%"></span></span>
    <span class="v">${pct(value)}</span></div>`;
}

function stateOf(kind, v, th) {
  const t = th[kind] || {};
  if (v >= (t.critical ?? 101)) return "critical";
  if (v >= (t.warn ?? 101)) return "warn";
  return "ok";
}

// Default thresholds mirror the server; used only for per-bar colouring.
const TH = { cpu: { warn: 80, critical: 95 }, mem: { warn: 85, critical: 95 }, disk: { warn: 85, critical: 95 } };

function actionFor(host) {
  if (!host.reachable) return "reconnect";
  if (host.services.some((s) => !s.running)) return "restart-services";
  if (host.disk_pct >= 85) return "clear-disk";
  return null;
}

function hostCard(h) {
  const spark = `<canvas class="spark" data-host="${h.id}" width="260" height="34"></canvas>`;
  const services = h.services.map((s) =>
    `<span class="svc${s.running ? "" : " down"}"><i></i>${s.name}</span>`).join("");
  const reasons = h.reasons && h.reasons.length
    ? `<div class="reasons">▲ ${h.reasons.join(" · ")}</div>` : "";
  const action = actionFor(h);
  const fix = action
    ? `<button class="fix" data-host="${h.id}" data-action="${action}">Remediate · ${action}</button>` : "";
  const body = h.reachable ? `
    <div class="metrics">
      ${metricRow("cpu", h.cpu_pct, stateOf("cpu", h.cpu_pct, TH))}
      ${metricRow("mem", h.mem_pct, stateOf("mem", h.mem_pct, TH))}
      ${metricRow("dsk", h.disk_pct, stateOf("disk", h.disk_pct, TH))}
    </div>
    ${spark}
    <div class="host-foot">
      <div class="services">${services}</div>
      <span class="uptime">${fmtUptime(h.uptime_seconds)}</span>
    </div>` : `<div class="reasons">no signal — host unreachable</div>`;

  return `<article class="host ${h.state}">
    <div class="host-head">
      <div><div class="host-name">${h.name}</div><div class="host-role">${h.role || h.os}</div></div>
      <div class="badges">
        <span class="badge">${h.os}</span>
        <span class="state-pill ${h.state}">${h.state}</span>
      </div>
    </div>
    ${body}${reasons}${fix}
  </article>`;
}

function drawSpark(canvas) {
  const data = (hist[canvas.dataset.host] || []);
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (data.length < 2) return;
  const series = [["cpu", "#5BA9FF"], ["mem", "#2DD4BF"]];
  for (const [key, color] of series) {
    ctx.beginPath();
    data.forEach((d, i) => {
      const x = (i / (HISTORY - 1)) * w;
      const y = h - (Math.min(100, d[key]) / 100) * (h - 4) - 2;
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }
}

function renderChips(counts) {
  const order = [["ok", "var(--ok)"], ["warn", "var(--warn)"], ["critical", "var(--crit)"], ["down", "var(--down)"]];
  $("chips").innerHTML = order.map(([k, c]) =>
    `<span class="chip"><span class="swatch" style="background:${c}"></span>${k} <b>${counts[k] || 0}</b></span>`
  ).join("");
}

function renderAlerts(alerts) {
  const el = $("alerts");
  if (!alerts.length) { el.innerHTML = `<p class="empty">No active alerts. Fleet nominal.</p>`; return; }
  alerts.sort((a, b) => b.opened_at - a.opened_at);
  el.innerHTML = alerts.map((a) => `<div class="alert ${a.severity}">
    <div class="ah"><span class="sev">${a.severity}</span><span class="age">${ago(a.opened_at)}</span></div>
    <div class="host-name" style="font-size:12px">${a.host_name}</div>
    <div class="msg">${a.message}</div></div>`).join("");
}

async function remediate(host, action, btn) {
  btn.disabled = true; btn.textContent = "working…";
  try {
    const r = await fetch("/api/remediate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ host, action }),
    });
    const j = await r.json();
    btn.textContent = j.result || "done";
  } catch { btn.textContent = "failed"; btn.disabled = false; }
}

function setLive(on) {
  const d = $("liveDot").parentElement;
  d.classList.toggle("on", on);
  $("liveText").textContent = on ? "live" : "reconnecting";
}

async function tick() {
  try {
    const [statusR, alertsR] = await Promise.all([fetch("/api/status"), fetch("/api/alerts")]);
    const status = await statusR.json();
    const alerts = await alertsR.json();
    failures = 0; setLive(true);

    for (const h of status.hosts) {
      if (!hist[h.id]) hist[h.id] = [];
      hist[h.id].push({ cpu: h.cpu_pct || 0, mem: h.mem_pct || 0 });
      if (hist[h.id].length > HISTORY) hist[h.id].shift();
    }

    $("availNum").textContent = `${status.summary.availability_pct ?? 0}%`;
    $("availFill").style.width = `${status.summary.availability_pct ?? 0}%`;
    renderChips(status.summary.counts || {});
    $("updated").textContent = status.generated_at
      ? new Date(status.generated_at * 1000).toLocaleTimeString() : "—";

    $("grid").innerHTML = status.hosts
      .sort((a, b) => a.name.localeCompare(b.name)).map(hostCard).join("");
    document.querySelectorAll("canvas.spark").forEach(drawSpark);
    document.querySelectorAll(".fix").forEach((b) =>
      b.addEventListener("click", () => remediate(b.dataset.host, b.dataset.action, b)));
    renderAlerts(alerts);
  } catch {
    if (++failures > 1) setLive(false);
  }
}

tick();
setInterval(tick, POLL_MS);
