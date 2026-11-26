"use strict";

const ROLES = ["planner", "developer", "tester", "reviewer"];
const PANELS = [
  { id: "orchestrator", name: "orquestador", role: "flujo", empty: "esperando una idea…" },
  { id: "planner", name: "planner", empty: "sin actividad" },
  { id: "developer", name: "developer", empty: "sin actividad" },
  { id: "tester", name: "tester", empty: "sin actividad" },
  { id: "reviewer", name: "reviewer", empty: "sin actividad" },
  { id: "game", name: "juego", role: "vista previa", empty: "El juego aparece aquí cuando el developer escribe la primera versión." },
];
const SPIN = ["·", "✢", "✳", "✶", "✻", "✽", "✻", "✶", "✳", "✢"];
const STORE_KEY = "unidades.models";
const STATUS_TEXT = {
  approved: ["✓ aprobado", "st-ok"],
  not_approved: ["✗ no aprobado", "st-bad"],
  error: ["✗ error", "st-bad"],
  budget: ["✗ presupuesto agotado", "st-bad"],
  cancelled: ["■ cancelada", "st-warn"],
  running: ["● en curso", "st-run"],
  incomplete: ["? incompleta", "st-warn"],
};

const $ = (sel, el = document) => el.querySelector(sel);
function h(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text != null) el.textContent = text;
  return el;
}

const state = {
  config: null,
  providers: [],
  panels: {},
  agents: {},
  steps: new Map(),
  game: null,
  es: null,
  runId: null,
  running: false,
  tick: 0,
};

// ── formato ────────────────────────────────────────────────────────
function fmtTok(n) {
  n = Number(n) || 0;
  return n < 1000 ? String(n) : `${(n / 1000).toFixed(1)}k`;
}
function fmtDur(s) {
  s = Math.max(0, Math.floor(Number(s) || 0));
  return s >= 60 ? `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`;
}
function fmtRunDate(id) {
  const m = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})/.exec(id || "");
  return m ? `${m[3]}/${m[2]} ${m[4]}:${m[5]}` : id;
}

// ── paneles ────────────────────────────────────────────────────────
function buildPanels() {
  const grid = $("#grid");
  for (const def of PANELS) {
    const el = h("section", `panel ${def.id === "game" ? "game" : ""}`);
    el.dataset.id = def.id;
    el.dataset.status = "idle";
    const star = h("span", "star", "✻");
    const role = def.role || state.config.roles[def.id]?.label || "";
    const head = h("div", "head");
    head.append(star, h("span", "name", def.name), h("span", "rule"), h("span", "role", role));
    const body = h("div", "body");
    const foot = h("div", "foot");
    const fstar = h("span", "fstar", "");
    const stats = h("span", "stats", "—");
    foot.append(fstar, stats, h("span", "spacer"));
    const panel = { def, el, star, body, foot, fstar, stats };

    if (ROLES.includes(def.id)) {
      const sel = h("select", "model");
      sel.dataset.role = def.id;
      sel.title = `Modelo del ${def.name}`;
      sel.addEventListener("change", () => { saveModels(); syncAllSelect(); });
      foot.append(sel);
      panel.select = sel;
    } else if (def.id === "orchestrator") {
      foot.append(h("span", "model-static", "código · sin LLM"));
    } else {
      stats.textContent = "";
      const label = h("span", "glabel", "");
      const links = h("span", "links");
      const open = h("a", null, "abrir ↗");
      open.target = "_blank";
      open.rel = "noopener";
      const download = h("a", null, "descargar ↓");
      links.append(open, download);
      links.hidden = true;
      foot.append(links);
      stats.replaceWith(label);
      const frame = h("iframe");
      frame.setAttribute("sandbox", "allow-scripts allow-pointer-lock");
      frame.title = "Vista previa del juego";
      frame.hidden = true;
      const placeholder = h("div", "placeholder", def.empty);
      body.append(placeholder, frame);
      state.game = { frame, placeholder, label, links, open, download };
    }
    el.append(head, body, foot);
    grid.append(el);
    state.panels[def.id] = panel;
  }
  resetView();
}

function resetView() {
  state.steps.clear();
  state.agents = {};
  for (const [id, p] of Object.entries(state.panels)) {
    p.el.dataset.status = "idle";
    p.star.textContent = "✻";
    p.fstar.textContent = "";
    if (id === "game") continue;
    p.body.textContent = "";
    p.body.append(h("div", "empty", p.def.empty));
    p.stats.textContent = "—";
  }
  const g = state.game;
  g.frame.hidden = true;
  g.frame.removeAttribute("src");
  g.placeholder.hidden = false;
  g.label.textContent = "";
  g.links.hidden = true;
}

function append(panel, ...nodes) {
  const body = panel.body;
  const stick = body.scrollHeight - body.scrollTop - body.clientHeight < 48;
  $(".empty", body)?.remove();
  body.append(...nodes);
  if (stick) body.scrollTop = body.scrollHeight;
}

function keepScrolled(panel) {
  const body = panel.body;
  if (body.scrollHeight - body.scrollTop - body.clientHeight < 80) body.scrollTop = body.scrollHeight;
}

// ── eventos ────────────────────────────────────────────────────────
function onEvent(ev) {
  switch (ev.type) {
    case "agent": return updateAgent(ev);
    case "step": return addStep(ev);
    case "out": return addOut(ev);
    case "text": return addText(ev);
    case "diff": return addDiff(ev);
    case "image": return addImage(ev);
    case "artifact": return showGame(ev);
    case "run": return updateRun(ev);
    case "metrics": return loadRuns();
  }
}

function updateAgent(ev) {
  const p = state.panels[ev.agent];
  if (!p) return;
  state.agents[ev.agent] = ev;
  p.el.dataset.status = ev.status;
  if (!["working", "waiting"].includes(ev.status)) {
    for (const s of state.steps.values()) {
      if (s.panel === p && s.dot.classList.contains("pending")) s.dot.className = "dot done";
    }
  }
  renderFoot(ev.agent);
}

function addStep(ev) {
  const p = state.panels[ev.agent];
  if (!p) return;
  const row = h("div", "row step");
  const dot = h("span", "dot pending", "●");
  const label = h("span", "label");
  label.append(h("span", "tool", ev.tool));
  if (ev.arg) label.append(h("span", "arg", `(${ev.arg})`));
  row.append(dot, label);
  row.title = ev.arg ? `${ev.tool}(${ev.arg})` : ev.tool;
  const outs = h("div", "outs");
  append(p, row, outs);
  state.steps.set(ev.id, { panel: p, dot, outs, live: null });
}

function addOut(ev) {
  const s = state.steps.get(ev.step);
  if (!s) return;
  let line = s.live;
  if (!line) {
    line = h("div", "row out");
    line.append(h("span", "elbow", "⎿"), h("span", "otext"));
    s.outs.append(line);
  }
  const mark = ev.ok === true ? "✓ " : ev.ok === false ? "✗ " : "";
  line.lastChild.textContent = mark + ev.text;
  line.title = ev.text;
  line.className = "row out" + (ev.live ? " live" : ev.ok === true ? " ok" : ev.ok === false ? " bad" : "");
  s.live = ev.live ? line : null;
  if (!ev.live) s.dot.className = "dot " + (ev.ok === false ? "bad" : "done");
  keepScrolled(s.panel);
}

function addText(ev) {
  const p = state.panels[ev.agent];
  if (!p) return;
  const row = h("div", `row text ${ev.tone || ""}`, ev.text);
  row.title = ev.text;
  append(p, row);
}

function addDiff(ev) {
  const p = state.panels[ev.agent];
  if (!p) return;
  const rows = (ev.rows || []).map((r) => {
    const row = h("div", `row diff ${r.sign === "+" ? "add" : "del"}`);
    if (r.n != null) row.append(h("span", "ln", String(r.n)));
    row.append(h("span", "sg", r.sign), document.createTextNode(r.text));
    row.title = r.text;
    return row;
  });
  if (ev.more) rows.push(h("div", "row more", `… ${ev.more} líneas más`));
  append(p, ...rows);
}

function addImage(ev) {
  const p = state.panels[ev.agent];
  if (!p) return;
  const wrap = h("div", "shot");
  const link = h("a");
  link.href = ev.src;
  link.target = "_blank";
  link.rel = "noopener";
  const img = h("img");
  img.src = ev.src;
  img.alt = ev.alt || "captura";
  img.addEventListener("load", () => keepScrolled(p));
  link.append(img);
  wrap.append(link);
  append(p, wrap);
}

function showGame(ev) {
  const g = state.game;
  g.placeholder.hidden = true;
  g.frame.hidden = false;
  if (g.frame.getAttribute("src") !== ev.file) g.frame.src = ev.file;
  g.label.textContent = ev.label || `v${ev.version}`;
  g.open.href = ev.file;
  g.download.href = ev.file;
  g.download.download = `juego-${state.runId}-v${ev.version}.html`;
  g.links.hidden = false;
  const p = state.panels.game;
  p.el.dataset.status = ev.final ? "done" : "working";
}

function updateRun(ev) {
  const status = $("#status");
  status.textContent = "";
  if (ev.status === "running") {
    setRunning(true);
    const text = ev.round ? `vuelta ${ev.round}/${ev.max_rounds}` : "planificando";
    status.append(h("span", "st-run", "● en curso"), document.createTextNode(` · ${text}`));
    return;
  }
  setRunning(false);
  const [label, cls] = STATUS_TEXT[ev.status] || [ev.status, ""];
  status.append(h("span", cls, label));
  if (ev.round) status.append(document.createTextNode(` · ${ev.round} vuelta(s)`));
  if (ev.error && ev.status !== "cancelled") notice(ev.error, "error");
  const game = state.panels.game;
  if (game.el.dataset.status === "working") game.el.dataset.status = "done";
}

function renderFoot(id) {
  const p = state.panels[id];
  const a = state.agents[id];
  if (!p || id === "game") return;
  if (!a) {
    p.stats.textContent = "—";
    return;
  }
  let secs = a.elapsed || 0;
  if (a.active_since) secs += Math.max(0, Date.now() / 1000 - a.active_since);
  let out = a.tokens_out;
  let inp = a.tokens_in;
  if (id === "orchestrator") {
    out = 0;
    inp = 0;
    for (const r of ROLES) {
      out += state.agents[r]?.tokens_out || 0;
      inp += state.agents[r]?.tokens_in || 0;
    }
  }
  p.stats.textContent = `${fmtDur(secs)} · ↓ ${fmtTok(out)} · ↑ ${fmtTok(inp)}`;
  p.stats.title = `${a.calls || 0} llamada(s) · ↓ tokens de salida · ↑ tokens de entrada`;
}

function tick() {
  state.tick += 1;
  const glyph = SPIN[state.tick % SPIN.length];
  for (const [id, p] of Object.entries(state.panels)) {
    const active = ["working", "waiting"].includes(p.el.dataset.status);
    p.star.textContent = active ? glyph : "✻";
    p.fstar.textContent = active && id !== "game" ? glyph : "";
    if (active && state.tick % 4 === 0) renderFoot(id);
  }
}

// ── corridas ───────────────────────────────────────────────────────
function attach(runId) {
  if (state.es) state.es.close();
  resetView();
  hideNotice();
  state.runId = runId;
  history.replaceState(null, "", `#run=${runId}`);
  $("#status").textContent = "conectando…";
  const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`);
  state.es = es;
  es.onmessage = (msg) => {
    try { onEvent(JSON.parse(msg.data)); } catch (err) { console.error(err); }
  };
  es.addEventListener("end", () => {
    es.close();
    if (state.es === es) state.es = null;
    markCurrentRow();
  });
  es.onerror = () => {
    if (es.readyState === EventSource.CLOSED && state.es === es) {
      state.es = null;
      $("#status").textContent = "no se pudo abrir la corrida";
    }
  };
  markCurrentRow();
}

function setRunning(running) {
  state.running = running;
  $("#start").disabled = running;
  $("#cancel").hidden = !running;
}

async function startRun() {
  const prompt = $("#prompt").value.trim();
  if (prompt.length < 3) {
    notice("Escribe una idea de al menos 3 caracteres.", "error");
    $("#prompt").focus();
    return;
  }
  const models = {};
  for (const r of ROLES) {
    models[r] = state.panels[r].select.value;
    if (!models[r]) {
      notice(`Elige un modelo para el ${r}.`, "error");
      return;
    }
  }
  $("#start").disabled = true;
  try {
    const res = await fetch("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt, models, max_rounds: Number($("#rounds").value) || null, use_skills: $("#use-skills").checked,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "datos inválidos: revisa la idea y las vueltas");
    attach(data.run_id);
    setRunning(true);
    loadRuns();
  } catch (err) {
    notice(err.message, "error");
    $("#start").disabled = false;
  }
}

async function cancelRun() {
  if (!state.runId) return;
  $("#cancel").disabled = true;
  try {
    await fetch(`/api/runs/${encodeURIComponent(state.runId)}/cancel`, { method: "POST" });
  } finally {
    $("#cancel").disabled = false;
  }
}

async function loadRuns() {
  let data;
  try {
    data = await (await fetch("/api/runs")).json();
  } catch {
    return;
  }
  renderSummary(data.summary);
  renderTable(data.runs);
}

function tile(k, v, s) {
  const el = h("div", "tile");
  el.append(h("div", "k", k), h("div", "v", v), h("div", "s", s || ""));
  return el;
}

function renderSummary(s) {
  const pct = (x) => (x == null ? "—" : `${x}%`);
  const box = $("#summary");
  box.textContent = "";
  box.append(
    tile("corridas", String(s.runs), `${s.finished} terminadas · ${s.errored} con error · sin contar demo`),
    tile("corren sin errores", pct(s.clean_pct), "la versión final pasa el tester"),
    tile("aprobadas", pct(s.approved_pct), "por el reviewer"),
    tile("vueltas hasta aprobar", s.avg_rounds_to_approve ?? "—", "promedio"),
    tile("tokens por corrida", s.avg_tokens == null ? "—" : fmtTok(s.avg_tokens), "entrada + salida"),
    tile("tiempo por corrida", s.avg_duration_s == null ? "—" : fmtDur(s.avg_duration_s), "promedio"),
    tile("≈ costo con Claude", s.avg_claude_cost_usd == null ? "—" : `US$${s.avg_claude_cost_usd.toFixed(3)}`,
      "mismos tokens · Opus/Sonnet/Haiku 5.5"),
  );
  const roles = $("#roles");
  roles.textContent = "";
  if (!s.finished) return;
  const parts = [h("span", null, "tokens promedio por rol:")];
  for (const r of ROLES) {
    const t = s.tokens_by_role[r] || {};
    const el = h("span");
    const skills = t.skills_per_call ? ` · skills ≈${fmtTok(t.skills_per_call)}/llam.` : "";
    el.append(h("b", null, r), document.createTextNode(` ↑ ${fmtTok(t.input)} ↓ ${fmtTok(t.output)} · ${t.calls ?? 0} llam.${skills}`));
    parts.push(el);
  }
  if (s.top_issues?.length) {
    parts.push(h("span", null, "trabas: " + s.top_issues.map(([k, n]) => `${k} ×${n}`).join(", ")));
  }
  roles.append(...parts);
  renderCompare(s.by_skills || {});
}

// Corridas con y sin skills lado a lado (solo las que registran si usaron skills).
function renderCompare(groups) {
  const box = $("#compare");
  box.textContent = "";
  const keys = ["con", "sin"].filter((k) => groups[k]);
  box.hidden = !keys.length;
  if (!keys.length) return;
  const rows = [
    ["corridas", (g) => String(g.runs)],
    ["aprobadas", (g) => `${g.approved_pct}%`],
    ["sin errores", (g) => `${g.clean_pct}%`],
    ["vueltas", (g) => String(g.avg_rounds)],
    ["problemas del tester", (g) => String(g.avg_tester_problems)],
    ["errores de consola", (g) => String(g.avg_console_errors)],
    ["tokens", (g) => fmtTok(g.avg_tokens)],
    ["de ellos, skills", (g) => (g.avg_skills_tokens ? `≈${fmtTok(g.avg_skills_tokens)}` : "—")],
    ["con advanceTime", (g) => `${g.hooks_pct}%`],
  ];
  const table = h("table");
  const head = h("tr");
  head.append(h("th", null, "promedio por corrida"), ...keys.map((k) => h("th", null, `${k} skills`)));
  const thead = h("thead");
  thead.append(head);
  const tbody = h("tbody");
  for (const [label, fn] of rows) {
    const tr = h("tr");
    tr.append(h("td", null, label), ...keys.map((k) => h("td", null, fn(groups[k]))));
    tbody.append(tr);
  }
  table.append(thead, tbody);
  box.append(table, h("div", "note", "sin contar demo ni corridas anteriores a las skills (usaban el tester de 4 s)"));
}

function renderTable(runs) {
  const tbody = $("#runs-table tbody");
  tbody.textContent = "";
  if (!runs.length) {
    const tr = h("tr");
    const td = h("td", null, "Todavía no hay corridas.");
    td.colSpan = 11;
    td.style.color = "var(--dim)";
    tr.append(td);
    tbody.append(tr);
    return;
  }
  for (const m of runs) {
    const tr = h("tr");
    tr.dataset.id = m.run_id;
    const [label, cls] = STATUS_TEXT[m.status] || [m.status, ""];
    const clean = m.runs_clean == null ? ["—", ""] : m.runs_clean ? ["✓ sí", "st-ok"] : ["✗ no", "st-bad"];
    const issues = m.issues || [];
    const idea = h("td", "idea");
    if (m.demo) idea.append(h("span", "tag", "demo"));
    idea.append(document.createTextNode(m.prompt || ""));
    idea.title = (m.demo ? "[demo: no cuenta en las métricas] " : "") + (m.prompt || "");
    const issuesTd = h("td", "issues", issues.length ? `${issues.length} · ${[...new Set(issues.map((i) => i.kind))].join(", ")}` : "—");
    issuesTd.title = issues.map((i) => `${i.role} · ${i.kind}: ${i.detail}`).join("\n");
    const btn = h("button", "ghost", "ver");
    btn.addEventListener("click", () => {
      attach(m.run_id);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    const actions = h("td");
    actions.append(btn);
    tr.append(
      h("td", null, fmtRunDate(m.run_id)),
      idea,
      h("td", cls, label),
      h("td", "num", m.rounds != null ? `${m.rounds}/${m.max_rounds}` : "—"),
      h("td", clean[1], clean[0]),
      h("td", "num", m.tokens_total != null ? fmtTok(m.tokens_total) : "—"),
      skillsCell(m),
      h("td", "num", m.claude_cost_usd_est != null ? `US$${m.claude_cost_usd_est.toFixed(3)}` : "—"),
      h("td", "num", m.duration_s != null ? fmtDur(m.duration_s) : "—"),
      issuesTd,
      actions,
    );
    tbody.append(tr);
  }
  markCurrentRow();
}

function skillsCell(m) {
  if (m.use_skills == null) return h("td", "num dim", "—");
  if (!m.use_skills) return h("td", "num dim", "no");
  const td = h("td", "num", m.skills_tokens_total ? `≈${fmtTok(m.skills_tokens_total)}` : "sí");
  td.title = ROLES.map((r) => `${r}: ${(m.skills?.[r]?.names || []).join(", ") || "—"}`).join("\n");
  return td;
}

function markCurrentRow() {
  for (const tr of document.querySelectorAll("#runs-table tbody tr")) {
    tr.classList.toggle("current", tr.dataset.id === state.runId);
  }
}

// ── modelos ────────────────────────────────────────────────────────
function roleSelects() {
  return ROLES.map((r) => state.panels[r].select);
}

async function loadModels() {
  const chips = $("#providers");
  chips.textContent = "cargando modelos…";
  try {
    const data = await (await fetch("/api/models")).json();
    state.providers = data.providers;
  } catch {
    chips.textContent = "no se pudo leer la lista de modelos";
    return;
  }
  renderProviders();
  fillSelects();
  updateKeyNotice();
}

function renderProviders() {
  const chips = $("#providers");
  chips.textContent = "";
  for (const p of state.providers) {
    const chip = h("span", "chip");
    chip.append(h("span", p.available ? "d-on" : "d-off", p.available ? "● " : "○ "));
    chip.append(document.createTextNode(p.available ? `${p.label} · ${p.models.length} modelo(s)` : `${p.label} — sin clave`));
    if (!p.available) chip.title = p.reason || "";
    chips.append(chip);
  }
}

// Los modelos elegidos en el navegador se guardan junto con los default_model de config/unit.json.
// Si esos defaults cambian, mandan los nuevos una vez y luego vuelve a valer lo que elija el usuario.
function defaultsKey() {
  return ROLES.map((r) => state.config.roles[r]?.default_model || "").join("|");
}

function fillSelects() {
  let saved = JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
  if (saved._defaults !== defaultsKey()) saved = {};
  const ids = new Set();
  const all = $("#model-all");
  for (const sel of [all, ...roleSelects()]) {
    sel.textContent = "";
    if (sel === all) sel.append(new Option("— elegir para todos —", ""));
    for (const p of state.providers) {
      if (!p.available || !p.models.length) continue;
      const group = document.createElement("optgroup");
      group.label = p.label;
      for (const m of p.models) {
        const opt = new Option(m.label, m.id);
        opt.title = m.id;
        group.append(opt);
        ids.add(m.id);
      }
      sel.append(group);
    }
  }
  const fallback = state.providers.find((p) => p.available && p.models.length && p.id !== "demo")?.models[0]?.id
    || (ids.has("demo:simulado") ? "demo:simulado" : [...ids][0]);
  for (const r of ROLES) {
    const want = [saved[r], state.config.roles[r]?.default_model, fallback].find((id) => id && ids.has(id));
    if (want) state.panels[r].select.value = want;
  }
  syncAllSelect();
}

function syncAllSelect() {
  const values = new Set(roleSelects().map((s) => s.value));
  $("#model-all").value = values.size === 1 ? [...values][0] : "";
}

function saveModels() {
  const data = { _defaults: defaultsKey() };
  for (const r of ROLES) data[r] = state.panels[r].select.value;
  localStorage.setItem(STORE_KEY, JSON.stringify(data));
}

function updateKeyNotice() {
  const real = state.providers.some((p) => p.available && p.id !== "demo");
  if (real) {
    if ($("#notice").dataset.kind === "key") hideNotice();
    return;
  }
  const box = $("#notice");
  box.textContent = "";
  box.className = "notice";
  box.dataset.kind = "key";
  box.append(
    document.createTextNode("No hay clave de API configurada. Pega tu "),
    h("code", null, "OPENROUTER_API_KEY"),
    document.createTextNode(" en "),
    h("code", null, ".env"),
    document.createTextNode(" y pulsa ↻. Mientras tanto puedes ver el flujo completo con el modelo Demo (simulado)."),
  );
  box.hidden = false;
}

function notice(text, kind) {
  const box = $("#notice");
  box.textContent = text;
  box.className = `notice ${kind || ""}`;
  box.dataset.kind = kind || "";
  box.hidden = false;
}

function hideNotice() {
  const box = $("#notice");
  if (box.dataset.kind === "key") return;
  box.hidden = true;
  box.dataset.kind = "";
}

// ── inicio ─────────────────────────────────────────────────────────
async function init() {
  state.config = await (await fetch("/api/config")).json();
  $("#rounds").value = state.config.max_rounds;
  $("#use-skills").checked = state.config.use_skills !== false;
  $("#skills-field").title = "Skills fijas por rol (config/unit.json):\n"
    + ROLES.map((r) => `${r}: ${(state.config.roles[r]?.skills || []).join(", ") || "—"}`).join("\n");
  buildPanels();
  $("#start").addEventListener("click", startRun);
  $("#cancel").addEventListener("click", cancelRun);
  $("#refresh").addEventListener("click", loadModels);
  $("#prompt").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) startRun();
  });
  $("#model-all").addEventListener("change", (e) => {
    if (!e.target.value) return;
    for (const sel of roleSelects()) sel.value = e.target.value;
    saveModels();
  });
  setInterval(tick, 110);
  await loadModels();
  await loadRuns();
  const match = /run=([\w-]+)/.exec(location.hash);
  if (match) attach(match[1]);
}

init();
