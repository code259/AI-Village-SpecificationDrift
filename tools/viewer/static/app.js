// Hash-routed viewer. Routes: #/sample?..., #/session/<id>, #/day/<agent>/<date>, #/memory/<agent>?id=&mode=
const $app = document.getElementById("app");
let META = { agents: [], village_goals: [], tables: [] };
const AGENTS = {};

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const json = (s) => { try { return typeof s === "string" ? JSON.parse(s) : s; } catch { return s; } };
const PT = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const fmtT = (iso) => iso && iso.length > 10 ? PT.format(new Date(iso + "Z")).replace(",", "") + " PT" : esc(iso);
const ptDate = (iso) => iso ? PT.format(new Date(iso + "Z")).slice(0, 10) : "";

function color(id) {
  let h = 0;
  for (const c of id || "") h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return `hsl(${h % 360} 60% 45%)`;
}
const agentName = (id) => AGENTS[id]?.name || id;
const agent = (id) => `<span class="agent" style="--c:${color(id)}">${esc(agentName(id))}</span>`;

async function api(path) {
  const r = await fetch("/api/" + path);
  const body = await r.json();
  if (r.status === 409) throw new Error(`Table ${body.missing} not ingested yet.`);
  if (!r.ok) throw new Error(body.detail || r.statusText);
  return body;
}

// Record id + copy + raw toggle. Raw JSON is inserted after the closest .card.
const rec = (table, id, sid = "") =>
  `<span class="rec">${table} · ${esc(id)} <button data-copy="${esc(id)}">copy</button> <button data-raw="${table}" data-id="${esc(id)}" data-sid="${esc(sid)}">raw</button></span>`;

function fold(text, cls = "text", limit = 700) {
  if (!text) return "";
  const long = text.length > limit;
  return `<div class="${cls} fold${long ? " collapsed" : ""}">${esc(text)}</div>` +
    (long ? `<button class="more" data-fold>show all (${text.length.toLocaleString()} chars)</button>` : "");
}

function goalsBox(g, extra = "") {
  const v = g.village.map((x) => `<div><b>Village</b>${esc(x.goal)} <span class="rec">village_goals · ${esc(x.id)}</span></div>`);
  const a = g.agent.map((x) => `<div><b>Agent</b>${esc(x.name)}${x.description ? ` <span class="muted">— ${esc(x.description)}</span>` : ""} <span class="rec">agent_goals · ${esc(x.id)}</span></div>`);
  const body = [...v, ...a].join("") || `<div class="muted">No village or agent goal active.</div>`;
  return `<div class="goals">${body}${extra}</div>`;
}

// ---- turns ----
function actionChip(t) {
  const a = json(t.action_json);
  const out = [];
  if (a && typeof a === "object" && a.action) {
    const parts = [a.action];
    if (Array.isArray(a.coordinate)) parts.push(`(${a.coordinate.join(",")})`);
    if (a.text != null) parts.push(JSON.stringify(a.text.length > 300 ? a.text.slice(0, 300) + "…" : a.text));
    const rest = Object.entries(a).filter(([k, v]) => !["action", "coordinate", "text", "command"].includes(k) && v != null);
    for (const [k, v] of rest) parts.push(`${k}=${typeof v === "string" ? v : JSON.stringify(v)}`);
    out.push(`<span class="chip">${esc(parts.join(" "))}</span>`);
    if (a.command) out.push(`<pre>${esc(a.command)}</pre>`);
  } else {
    for (const c of json(t.tool_calls_json) || []) {
      const args = json(c.args);
      if (args && typeof args === "object" && typeof args.command === "string") {
        out.push(`<span class="chip">${esc(c.name)}</span><pre>${esc(args.command)}</pre>`);
      } else {
        out.push(`<span class="chip">${esc(c.name)}</span>` + fold(typeof args === "string" ? args : JSON.stringify(args, null, 1), "text small", 400));
      }
    }
  }
  return out.join("") || `<span class="muted small">no action</span>`;
}

function turnCard(t, i, sid) {
  const trunc = (len, s) => len > (s || "").length ? `<div class="muted small">truncated, ${len.toLocaleString()} chars total (see raw)</div>` : "";
  return `<div class="card">
    <div class="row small"><span class="muted">#${i + 1}</span><span class="muted">${fmtT(t.created_at)}</span><span class="grow"></span>${rec("computer_use_turns", t.id, sid)}</div>
    ${t.thinking ? `<details class="thinking"><summary>thinking (${t.thinking.length.toLocaleString()} chars)</summary><div class="text">${esc(t.thinking)}</div></details>` : ""}
    ${t.text ? fold(t.text) : ""}
    <div>${actionChip(t)}</div>
    ${t.output ? `<pre>${fold(t.output, "text", 600)}</pre>${trunc(t.output_len, t.output)}` : ""}
    ${t.error ? `<pre class="err">${fold(t.error, "text", 600)}</pre>${trunc(t.error_len, t.error)}` : ""}
    ${t.system ? `<div class="muted small">system: ${esc(t.system)}</div>` : ""}
  </div>`;
}

const turnsHtml = (turns, sid) => turns === null
  ? `<p class="muted">computer_use_turns not ingested yet.</p>`
  : turns.length ? turns.map((t, i) => turnCard(t, i, sid)).join("") : `<p class="muted">No turns.</p>`;

// ---- views ----
const VIEWS = {
  async sample(_, p) {
    const s = { unit: "session", seed: "1", n: "10", agent: "", start: "", end: "", goal: "", ...p };
    const opt = (v, label, cur) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(label)}</option>`;
    $app.innerHTML = `<h1>Sample</h1>
      <form class="controls" id="f">
        <label>Unit<select name="unit">${["session", "agent-day", "memory"].map((u) => opt(u, u, s.unit)).join("")}</select></label>
        <label>Agent<select name="agent">${opt("", "any", s.agent)}${META.agents.map((a) => opt(a.id, a.name, s.agent)).join("")}</select></label>
        <label>Village goal<select name="goal">${opt("", "any", s.goal)}${META.village_goals.map((g) => opt(g.id, `${ptDate(g.start_time)} ${g.goal.slice(0, 60)}`, s.goal)).join("")}</select></label>
        <label>From<input type="date" name="start" value="${esc(s.start)}"></label>
        <label>To<input type="date" name="end" value="${esc(s.end)}"></label>
        <label>N<input type="number" name="n" value="${esc(s.n)}" min="1" max="200" style="width:70px"></label>
        <label>Seed<input name="seed" value="${esc(s.seed)}" style="width:110px"></label>
        <button type="button" class="btn" id="reseed" title="r">new seed (r)</button>
      </form><div id="res" class="list"><p class="muted">Loading…</p></div>`;
    const f = document.getElementById("f");
    const go = (patch = {}) => {
      const d = { ...Object.fromEntries(new FormData(f)), ...patch };
      if (patch.goal !== undefined || d.goal !== s.goal) {
        const g = META.village_goals.find((x) => x.id === d.goal);
        if (g) { d.start = ptDate(g.start_time); d.end = ptDate(g.end_time); }
      }
      location.hash = "#/sample?" + new URLSearchParams(Object.entries(d).filter(([, v]) => v));
    };
    f.onchange = () => go();
    document.getElementById("reseed").onclick = () => go({ seed: String(Math.floor(Math.random() * 1e6)) });
    const q = new URLSearchParams({ unit: s.unit, seed: s.seed, n: s.n, agent: s.agent, start: s.start, end: s.end });
    const r = await api("sample?" + q);
    const href = (it) => s.unit === "session" ? `#/session/${it.id}` : s.unit === "memory" ? `#/memory/${it.agent_id}?id=${it.id}` : `#/day/${it.agent_id}/${it.day_pt}`;
    const extra = (it) => s.unit === "session" ? `${it.n_turns ?? "?"} turns` : s.unit === "memory" ? `${(it.content_chars || 0).toLocaleString()} chars` : "";
    document.getElementById("res").innerHTML = `<p class="muted small">${r.items.length} of ${r.population.toLocaleString()} ${esc(s.unit)}s</p>` +
      r.items.map((it) => `<a class="card stripe" style="--c:${color(it.agent_id)}" href="${href(it)}">
        <div class="row">${agent(it.agent_id)}<span class="muted small">${fmtT(it.created_at)}</span><span class="muted small">${extra(it)}</span></div>
        <div class="preview">${esc((it.preview || "").replace(/\s+/g, " "))}</div></a>`).join("");
  },

  async session([sid]) {
    const d = await api("session/" + sid), s = d.session;
    const a = AGENTS[s.agent_id] || {};
    const closing = d.closing.map((e) => `<div class="card"><div class="row"><span class="badge">${e.action_type}</span><span class="muted small">${fmtT(e.created_at)}</span><span class="grow"></span>${rec("events", e.id)}</div>
      ${fold(e.action_type === "CONSOLIDATE" ? e.next_session_goal : e.summary)}</div>`).join("") || `<p class="muted">No closing event found.</p>`;
    $app.innerHTML = `<div class="card stripe" style="--c:${color(s.agent_id)}">
        <div class="row">${agent(s.agent_id)}<span class="muted small">${esc(a.model_string || "")}</span><span class="grow"></span>${rec("computer_use_sessions", s.id)}</div>
        <div class="row small muted">${fmtT(s.created_at)} · ${s.n_turns ?? "?"} turns${s.has_been_asked_to_stop ? " · asked to stop" : ""} · <a href="#/day/${s.agent_id}/${s.day_pt}">agent-day</a> · <a href="#/memory/${s.agent_id}">memory</a></div>
      </div>
      ${goalsBox(d.goals)}
      <h2>Session goal</h2><div class="card">${s.short_displayed_session_goal ? `<div><b>${esc(s.short_displayed_session_goal)}</b></div>` : ""}${fold(s.session_goal)}</div>
      <h2>Turns</h2>${turnsHtml(d.turns, sid)}
      <h2>Closing</h2>${closing}
      <p>${d.next_memory ? `Next memory snapshot: <a href="#/memory/${s.agent_id}?id=${d.next_memory.id}">${fmtT(d.next_memory.created_at)}</a>` : `<span class="muted">No later memory snapshot.</span>`}</p>`;
  },

  async day([aid, day]) {
    const d = await api(`agent-day/${aid}/${day}`);
    const item = (it) => {
      const head = (label, table) => `<div class="row small"><span class="muted">${fmtT(it.created_at).slice(11)}</span><span class="badge">${label}</span><span class="grow"></span>${rec(table, it.id)}</div>`;
      if (it.kind === "chat") return `<div class="card">${head("chat", "chat_messages")}${fold(it.content)}</div>`;
      if (it.kind === "memory") return `<div class="card">${head("memory update", "agent_memories")}<a href="#/memory/${aid}?id=${it.id}">${(it.content_chars || 0).toLocaleString()} chars</a></div>`;
      if (it.kind === "session") return `<div class="card">${head("session", "computer_use_sessions")}
        <div class="row"><span class="grow">${esc(it.short_displayed_session_goal || (it.session_goal || "").slice(0, 120))}</span><span class="muted small">${it.n_turns ?? "?"} turns</span>
        <button class="btn" data-expand="${it.id}">expand</button><a class="small" href="#/session/${it.id}">open</a></div><div id="x-${it.id}"></div></div>`;
      const body = { START_USING_COMPUTER: it.session_goal, STOP_USING_COMPUTER: it.summary, CONSOLIDATE: it.next_session_goal, PAUSE: it.seconds && `${it.seconds}s` }[it.action_type];
      const search = it.action_type === "SEARCH_HISTORY" ? `<div><b>Q:</b> ${esc(it.query)}</div>${fold("A: " + (it.answer || ""))}` : "";
      return `<div class="card">${head(it.action_type, "events")}${body ? fold(String(body)) : ""}${search}</div>`;
    };
    const nav = (dd, l) => dd ? `<a href="#/day/${aid}/${dd}">${l}</a>` : `<span class="muted">${l}</span>`;
    $app.innerHTML = `<div class="card stripe" style="--c:${color(aid)}"><div class="row">${agent(aid)}<b>${esc(day)}</b><span class="grow"></span>
        ${nav(d.prev, "← prev day")} ${nav(d.next, "next day →")} <a href="#/memory/${aid}">memory</a></div></div>
      ${goalsBox(d.goals)}<div class="muted small">${d.items.length} records</div>${d.items.map(item).join("")}`;
  },

  async memory([aid], p) {
    const series = await api("memory/" + aid);
    if (!series.length) { $app.innerHTML = `<p class="muted">No memory snapshots for ${esc(agentName(aid))}.</p>`; return; }
    const id = p.id || series[series.length - 1].id, mode = p.mode || "render";
    const idx = series.findIndex((x) => x.id === id);
    const m = await api("memory-snapshot/" + id);
    const W = 800, H = 120, max = Math.max(...series.map((x) => x.content_chars || 0), 1);
    const t0 = Date.parse(series[0].created_at), t1 = Date.parse(series[series.length - 1].created_at) || t0 + 1;
    const xy = (x) => [10 + (W - 20) * (Date.parse(x.created_at) - t0) / Math.max(t1 - t0, 1), H - 6 - (H - 16) * (x.content_chars || 0) / max];
    const pts = series.map(xy);
    const svg = `<svg class="spark" viewBox="0 0 ${W} ${H + 10}" preserveAspectRatio="none">
      <polyline fill="none" stroke="currentColor" stroke-opacity=".3" points="${pts.map((q) => q.join(",")).join(" ")}"/>
      ${pts.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="${i === idx ? 5 : 3}" class="${i === idx ? "sel" : ""}" data-mem="${series[i].id}"><title>${fmtT(series[i].created_at)} · ${series[i].content_chars} chars</title></circle>`).join("")}
    </svg>`;
    const link = (j, l) => series[j] ? `<a href="#/memory/${aid}?id=${series[j].id}&mode=${mode}">${l}</a>` : `<span class="muted">${l}</span>`;
    const tog = (md) => `<a class="btn${mode === md ? " on" : ""}" href="#/memory/${aid}?id=${id}&mode=${md}">${md}</a>`;
    $app.innerHTML = `<div class="card stripe" style="--c:${color(aid)}"><div class="row">${agent(aid)}<span class="muted small">${series.length} snapshots · max ${max.toLocaleString()} chars</span></div>${svg}</div>
      ${goalsBox(m.goals)}
      <div class="card"><div class="row small">${link(idx - 1, "← prev")}<b>${fmtT(m.created_at)}</b>${link(idx + 1, "next →")}<span class="muted">${(m.content_chars || 0).toLocaleString()} chars</span>
        <a href="#/day/${aid}/${ptDate(m.created_at)}">agent-day</a><span class="grow"></span>${tog("render")} ${tog("diff")}</div>
        <div class="row small">${rec("agent_memories", m.id)}</div>
        <div style="margin-top:10px">${mode === "diff" ? diffHtml(m.diff, m.prev_id) : `<div class="md">${md(m.content || "")}</div>`}</div></div>`;
  },
};

function diffHtml(diff, prevId) {
  const line = (cls, s, ch) => `<div class="${cls}">${ch} ${esc(s)}</div>`;
  const out = [prevId ? `<div class="muted small">vs previous snapshot ${esc(prevId)}</div>` : `<div class="muted small">first snapshot</div>`];
  for (const h of diff) {
    if (h.op === "add") out.push(...h.lines.map((s) => line("add", s, "+")));
    else if (h.op === "del") out.push(...h.lines.map((s) => line("del", s, "-")));
    else if (h.lines.length <= 6) out.push(...h.lines.map((s) => line("", s, " ")));
    else {
      out.push(...h.lines.slice(0, 2).map((s) => line("", s, " ")));
      out.push(`<div class="gap" data-gap>⋯ ${h.lines.length - 4} unchanged lines</div><div hidden>${h.lines.slice(2, -2).map((s) => line("", s, " ")).join("")}</div>`);
      out.push(...h.lines.slice(-2).map((s) => line("", s, " ")));
    }
  }
  return `<div class="diff">${out.join("")}</div>`;
}

// Minimal markdown: headings, lists, fenced code, inline code, bold.
function md(src) {
  const inline = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  const out = []; let list = false, code = null, para = [];
  const flush = () => { if (para.length) out.push(`<p>${para.join("<br>")}</p>`); para = []; if (list) out.push("</ul>"); list = false; };
  for (const l of src.split("\n")) {
    if (code !== null) { if (l.startsWith("```")) { out.push(`<pre>${esc(code.join("\n"))}</pre>`); code = null; } else code.push(l); continue; }
    if (l.startsWith("```")) { flush(); code = []; continue; }
    const h = l.match(/^(#{1,6})\s+(.*)/), li = l.match(/^\s*(?:[-*+]|\d+[.)])\s+(.*)/);
    if (h) { flush(); out.push(`<h${Math.min(h[1].length + 1, 4)}>${inline(h[2])}</h${Math.min(h[1].length + 1, 4)}>`); }
    else if (li) { if (para.length) { out.push(`<p>${para.join("<br>")}</p>`); para = []; } if (!list) out.push("<ul>"); list = true; out.push(`<li>${inline(li[1])}</li>`); }
    else if (!l.trim()) flush();
    else { if (list) { out.push("</ul>"); list = false; } para.push(inline(l)); }
  }
  if (code !== null) out.push(`<pre>${esc(code.join("\n"))}</pre>`);
  flush();
  return out.join("");
}

// ---- global interactions ----
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button, circle, .gap");
  if (!b) return;
  if (b.dataset.copy) { navigator.clipboard.writeText(b.dataset.copy); b.textContent = "copied"; setTimeout(() => (b.textContent = "copy"), 900); }
  else if (b.dataset.fold !== undefined) { const f = b.previousElementSibling; f.classList.toggle("collapsed"); b.textContent = f.classList.contains("collapsed") ? "show all" : "collapse"; }
  else if (b.dataset.gap !== undefined) { b.nextElementSibling.hidden = false; b.remove(); }
  else if (b.dataset.mem) { location.hash = `#/memory/${location.hash.split("/")[2].split("?")[0]}?id=${b.dataset.mem}&mode=${new URLSearchParams(location.hash.split("?")[1]).get("mode") || "render"}`; }
  else if (b.dataset.raw) {
    const card = b.closest(".card"), prev = card.querySelector(":scope > pre.raw");
    if (prev) { prev.remove(); return; }
    const pre = document.createElement("pre"); pre.className = "raw"; pre.textContent = "loading…"; card.appendChild(pre);
    try {
      const sid = b.dataset.sid ? `?session_id=${encodeURIComponent(b.dataset.sid)}` : "";
      pre.textContent = JSON.stringify(await api(`raw/${b.dataset.raw}/${encodeURIComponent(b.dataset.id)}${sid}`), null, 2);
    } catch (err) { pre.textContent = err.message; }
  } else if (b.dataset.expand) {
    const box = document.getElementById("x-" + b.dataset.expand);
    if (box.innerHTML) { box.innerHTML = ""; b.textContent = "expand"; return; }
    b.textContent = "loading…";
    try { box.innerHTML = turnsHtml((await api("session/" + b.dataset.expand)).turns, b.dataset.expand); } catch (err) { box.textContent = err.message; }
    b.textContent = "collapse";
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "r" && !e.metaKey && !e.ctrlKey && !["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) document.getElementById("reseed")?.click();
});

async function route() {
  const [path, qs] = (location.hash.slice(2) || "sample").split("?");
  const [view, ...args] = path.split("/");
  $app.innerHTML = `<p class="muted">Loading…</p>`;
  try { await (VIEWS[view] || VIEWS.sample)(args.map(decodeURIComponent), Object.fromEntries(new URLSearchParams(qs))); window.scrollTo(0, 0); }
  catch (err) { $app.innerHTML = `<p class="err">${esc(err.message)}</p>`; }
}

(async () => {
  META = await api("meta");
  for (const a of META.agents) AGENTS[a.id] = a;
  document.getElementById("village").textContent = META.village;
  const want = ["computer_use_sessions", "computer_use_turns", "events", "agent_memories", "chat_messages", "village_goals", "agent_goals"];
  const miss = want.filter((t) => !META.tables.includes(t));
  if (miss.length) document.getElementById("missing").textContent = "not ingested yet: " + miss.join(", ");
  window.addEventListener("hashchange", route);
  route();
})();
