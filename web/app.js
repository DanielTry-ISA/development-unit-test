"use strict";

const BASE_ROLES = ["planner", "developer", "tester", "reviewer"];
// Roles con panel, en el orden del flujo: los base y los agentes extra del equipo que se ve.
// Cambian con el modo, la plantilla, los agentes marcados o la corrida que se abre.
let ROLES = BASE_ROLES.slice();
const KIND_TEXT = { notes: "notas", gate: "filtro" };
const COMPLEXITY = ["", "baja", "media", "alta"];
const MAX_PROMPT = 3000;

function panelDefs() {
  const defs = [{ id: "orchestrator", name: "orquestador", role: "flujo", empty: "esperando una idea…" }];
  for (const id of ROLES) {
    const r = state.config.roles[id] || {};
    const extra = !!r.extra || !BASE_ROLES.includes(id);
    const role = r.extra ? `${r.label} · ${KIND_TEXT[r.kind] || r.kind} ${r.after === "inicio" ? "antes del planner" : `tras ${r.after}`}` : undefined;
    defs.push({ id, name: id, role, extra, empty: "sin actividad" });
  }
  defs.push({ id: "game", name: "juego", role: "vista previa", empty: "El juego aparece aquí cuando el developer escribe la primera versión." });
  return defs;
}
const SPIN = ["·", "✢", "✳", "✶", "✻", "✽", "✻", "✶", "✳", "✢"];
const STORE_KEY = "unidades.models";
const THEME_KEY = "unidades.theme";
const MODE_KEY = "unidades.mode";
const AGENTS_KEY = "unidades.agents";
const DRAFTS_KEY = "unidades.drafts";
const VIEW_KEY = "unidades.view";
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
function readJSON(key, fallback) {
  try {
    const value = JSON.parse(localStorage.getItem(key));
    return value ?? fallback;
  } catch {
    return fallback;
  }
}
function writeJSON(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* sin almacenamiento: no se recuerda */ }
}
const squash = (text) => (text || "").split(/\s+/).join(" ").trim();
const stripBullet = (line) => line.replace(/^\s*[-•*]\s+/, "").trim();
// Para reconocer prefijos sin importar mayúsculas ni tildes («ademas:» = «Además:»).
const plain = (text) => text.normalize("NFD").replace(/[̀-ͯ]/g, "").trim().toLowerCase();

const state = {
  config: null,
  catalog: { tipos: [], secciones: [], marcas: [] },
  providers: [],
  panels: {},
  agents: {},
  steps: new Map(),
  game: null,
  es: null,
  runId: null,
  running: false,
  tick: 0,
  mode: "libre",              // "libre" (Libertad creativa) o "clasico" (Crea un clásico)
  selected: new Set(),        // agentes extra marcados en Libertad creativa
  tipoId: null,               // plantilla elegida en Crea un clásico
  drafts: { libre: "", clasico: {}, tipo: null },
  schema: [],                 // secciones del prompt (config/secciones.json)
  view: { libre: "secciones", clasico: "rapido" },  // cómo se edita en cada modo
  runsById: new Map(),
  viewMethod: null,           // método cuyos roles muestran los paneles (el elegido o el de la corrida abierta)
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

// ── tema: día y noche ──────────────────────────────────────────────
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  for (const b of document.querySelectorAll("[data-theme-set]")) {
    b.setAttribute("aria-pressed", String(b.dataset.themeSet === theme));
  }
}

function initTheme() {
  applyTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark");
  for (const b of document.querySelectorAll("[data-theme-set]")) {
    b.addEventListener("click", () => {
      applyTheme(b.dataset.themeSet);
      try { localStorage.setItem(THEME_KEY, b.dataset.themeSet); } catch { /* solo esta sesión */ }
    });
  }
  // Mientras el usuario no elija, sigue el tema del sistema.
  const media = window.matchMedia?.("(prefers-color-scheme: light)");
  media?.addEventListener?.("change", (e) => {
    let saved = null;
    try { saved = localStorage.getItem(THEME_KEY); } catch { /* nada */ }
    if (saved !== "light" && saved !== "dark") applyTheme(e.matches ? "light" : "dark");
  });
}

// ── paneles ────────────────────────────────────────────────────────
function buildPanels() {
  const grid = $("#grid");
  grid.textContent = "";
  state.panels = {};
  for (const def of panelDefs()) {
    const el = h("section", `panel ${def.id === "game" ? "game" : ""} ${def.extra ? "extra" : ""}`);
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
      sel.addEventListener("change", () => { saveModels(); syncAllSelect(); scheduleEstimate(); markWeakJudges(def.id); });
      // Jueces débiles: el reviewer o un filtro (el playtester) con un modelo que suele aprobar casi todo.
      const weak = h("span", "weak-judge", "⚠ juez débil");
      weak.hidden = true;
      foot.append(sel, weak);
      panel.select = sel;
      panel.weak = weak;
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
      // Un juego no publicable se descarga igual, pero con el aviso y el motivo (markDownload).
      const why = h("span", "private-why", "");
      why.hidden = true;
      download.addEventListener("click", () => {
        if (download.dataset.privado) notice(download.dataset.privado);
      });
      // Descarga sin funciones de prueba (app/limpiar.py): advanceTime, render_game_to_text y __pruebas apagados,
      // comprobado en el navegador. La descarga normal no cambia.
      const clean = h("a", "clean-download", "sin funciones de prueba ↓");
      clean.href = "#";
      clean.title = "Descarga el juego sin advanceTime, render_game_to_text ni window.__pruebas (las funciones de las "
        + "pruebas automáticas), apagadas con funciones que no hacen nada. Antes se comprueba en el navegador que el "
        + "juego sigue funcionando.";
      clean.addEventListener("click", (e) => { e.preventDefault(); downloadClean(); });
      links.append(open, download, clean, why);
      links.hidden = true;
      foot.append(links);
      stats.replaceWith(label);
      const frame = h("iframe");
      frame.setAttribute("sandbox", "allow-scripts allow-pointer-lock");
      frame.title = "Vista previa del juego";
      frame.hidden = true;
      const placeholder = h("div", "placeholder", def.empty);
      body.append(placeholder, frame);
      state.game = { frame, placeholder, label, links, open, download, clean, why };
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
  markDownload(null, true);
  applyParticipation(state.viewMethod || currentMethod());
}

// ── método de desarrollo (web/metodo.js) ───────────────────────────
function currentMethod() {
  return window.Metodo ? window.Metodo.current() : null;
}

// Los paneles de los roles que no trabajan con el método se atenúan, con «no participa con este método».
// El tester sin su modelo sigue: es el verificador de código.
function applyParticipation(method) {
  state.viewMethod = method;
  if (!method || !window.Metodo) return;
  for (const id of ROLES) {
    const p = state.panels[id];
    if (!p) continue;
    const off = !window.Metodo.participates(method, id, state.config.roles[id]);
    p.el.classList.toggle("off", off);
    p.el.classList.toggle("codeonly", id === "tester" && !off && !window.Metodo.testerModel(method));
    const empty = $(".empty", p.body);
    if (empty) empty.textContent = off ? "no participa con este método" : p.def.empty;
  }
}

// Al cambiar de método: los chips del equipo, el costo estimado y, si no hay un juego en curso, los paneles.
// Una corrida abierta se suelta, como al cambiar el equipo, porque sus paneles son los de otro método.
function onMethodChange() {
  renderAgents();
  scheduleEstimate();
  if (state.running) return;
  if (state.runId) {
    detachRun();
    state.viewMethod = null;
    resetView();
    return;
  }
  applyParticipation(currentMethod());
}

// Descarga sin funciones de prueba: el servidor apaga los ganchos de las pruebas, comprueba el juego en el navegador
// (unos segundos) y lo entrega; si el juego no funciona sin ellos, lo dice y la descarga normal sigue igual.
async function downloadClean() {
  const g = state.game;
  if (!g?.version || !state.runId || g.clean.dataset.busy) return;
  if (g.download.dataset.privado) notice(g.download.dataset.privado);
  const label = g.clean.textContent;
  g.clean.dataset.busy = "1";
  g.clean.textContent = "comprobando el juego…";
  try {
    const res = await fetch(`/api/runs/${state.runId}/sin-pruebas/${g.version}`);
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      notice(`No se pudo descargar sin funciones de prueba: ${body.detail || res.status}. La descarga normal sigue disponible.`, "warn");
      return;
    }
    const url = URL.createObjectURL(await res.blob());
    const a = h("a");
    a.href = url;
    a.download = `juego-${state.runId}-v${g.version}-sin-pruebas.html`;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (err) {
    notice(`No se pudo descargar sin funciones de prueba: ${err}`, "warn");
  } finally {
    delete g.clean.dataset.busy;
    g.clean.textContent = label;
  }
}

// Descarga de un juego que no se puede publicar (metrics.json → propiedad_intelectual): no se bloquea,
// pero el botón lo dice, con el motivo, y al pulsarlo sale el aviso. Manda metrics.json (también si se
// volvió a evaluar con pruebas/reevaluar.py); si todavía no está en la lista, el evento de la corrida.
const PRIVATE_WARNING = "Este juego es solo para jugar en privado; no lo compartas.";
function markDownload(fromEvent, reset = false) {
  const g = state.game;
  if (!g) return;
  const m = reset ? null : [state.runsById?.get(state.runId), fromEvent].find((x) => x?.propiedad_intelectual);
  const ip = m?.propiedad_intelectual;
  const priv = !!ip && ip.publicable === false;
  const reasons = (ip?.motivos_no_publicable || []).join("; ") || "sin motivo anotado";
  g.download.classList.toggle("private", priv);
  g.download.title = priv ? `${PRIVATE_WARNING}\nMotivo: ${reasons}` : "";
  g.download.dataset.privado = priv ? `${PRIVATE_WARNING} Motivo: ${reasons}.` : "";
  g.why.textContent = priv ? `solo en privado: ${reasons}` : "";
  g.why.title = g.download.title;
  g.why.hidden = !priv;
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

// ── equipo de agentes ──────────────────────────────────────────────
function extraIds() {
  return (state.config.order || []).filter((r) => state.config.roles[r]?.extra);
}

// Los que se pueden marcar: el lorista (after «inicio») no, porque corre solo si hay textos de lore.
function selectableIds() {
  return extraIds().filter((r) => state.config.roles[r]?.after !== "inicio");
}

function currentTipo() {
  return state.catalog.tipos.find((t) => t.id === state.tipoId) || null;
}

// Agentes extra del próximo juego, en el orden de config: los marcados en Libertad creativa
// o los que trae la plantilla en Crea un clásico.
function teamExtras() {
  const wanted = state.mode === "clasico" ? (currentTipo()?.agentes || []) : [...state.selected];
  if (window.Lore?.active()) wanted.push("lorista");
  return extraIds().filter((id) => wanted.includes(id));
}

function teamOrder(extras) {
  const set = new Set(extras);
  return (state.config.order || BASE_ROLES).filter((r) => BASE_ROLES.includes(r) || set.has(r));
}

function sameRoles(order) {
  return order.length === ROLES.length && order.every((r, i) => r === ROLES[i]);
}

// Paneles para `order`. Solo se rehacen si cambian los roles.
function setRoles(order) {
  if (sameRoles(order) && Object.keys(state.panels).length) return;
  ROLES = order.slice();
  buildPanels();
  if (state.providers.length) fillSelects();
  updateSkillsTitle();
}

// Al cambiar el equipo (modo, plantilla o agentes) los paneles pasan al equipo nuevo, para elegir
// sus modelos. Mientras corre un juego no se tocan: el cambio vale para la próxima corrida.
function syncPanels() {
  scheduleEstimate();
  if (state.running) return;
  const order = teamOrder(teamExtras());
  if (sameRoles(order)) return;
  detachRun();
  setRoles(order);
}

function detachRun() {
  if (state.es) {
    state.es.close();
    state.es = null;
  }
  state.runId = null;
  state.viewMethod = null;  // los paneles vuelven al método elegido
  if (location.hash) history.replaceState(null, "", location.pathname + location.search);
  $("#status").textContent = "";
  markCurrentRow();
}

function runOrder(m) {
  if (Array.isArray(m.order) && m.order.length) return m.order;
  if (Array.isArray(m.agents)) return teamOrder(m.agents);
  return BASE_ROLES.slice();
}

const SKILLS_MODO_HELP = {
  fijas: "fijas: las skills van pegadas al final del prompt de cada rol. Con «todas», las del rol o de la plantilla; sin «todas», solo las de siempre.",
  mixto: "mixto: las de siempre van pegadas; el resto llega como un catálogo corto (nombre y descripción) y cada agente lee las que quiera con leer_skill, hasta 3 por respuesta.",
  bajo_demanda: "bajo demanda: nada pegado; cada agente recibe el catálogo y lee las que quiera con leer_skill, hasta 3 por respuesta.",
  ninguna: "ninguna: sin skills, tampoco las de siempre.",
};

function updateSkillsMode() {
  const mode = $("#skills-modo").value;
  $("#use-skills").disabled = mode !== "fijas";
  $("#skills-field").classList.toggle("dim", mode !== "fijas");
  $("#skills-modo-field").title = SKILLS_MODO_HELP[mode] + "\nEl valor por defecto está en config/unit.json (skills_modo).";
}

function updateSkillsTitle() {
  $("#skills-field").title = "Solo en el modo «fijas». Skills fijas por rol (config/unit.json):\n"
    + ROLES.map((r) => `${r}: ${(state.config.roles[r]?.skills || []).join(", ") || "—"}`).join("\n")
    + "\nEn «Crea un clásico» mandan las de la plantilla."
    + Object.entries(state.config.skills_siempre || {}).map(([modo, roles]) =>
      `\nSiempre en ${modo === "clasico" ? "«Crea un clásico»" : "«Libertad creativa»"}, aunque esta casilla esté apagada: `
      + Object.entries(roles).map(([r, names]) => `${names.join(", ")} (${r})`).join(" · ")).join("");
}

function renderAgents() {
  const box = $("#agents");
  box.textContent = "";
  box.append(h("span", "alabel", "equipo:"));
  const method = currentMethod();
  const works = (id) => !window.Metodo || window.Metodo.participates(method, id, state.config.roles[id]);
  for (const r of BASE_ROLES) {
    const chip = h("span", "agent-chip base" + (works(r) ? "" : " off"), r);
    chip.title = `${state.config.roles[r]?.label || r} · ` + (works(r) ? "siempre está" : "no participa con este método")
      + (r === "tester" && method && !window.Metodo.testerModel(method) ? " · con este método es solo el verificador de código" : "");
    box.append(chip);
  }
  const ids = selectableIds();
  for (const id of ids) {
    const r = state.config.roles[id];
    const label = h("label", "agent-chip");
    const input = h("input");
    input.type = "checkbox";
    input.checked = state.selected.has(id);
    input.dataset.agent = id;
    input.addEventListener("change", () => {
      if (input.checked) state.selected.add(id);
      else state.selected.delete(id);
      writeJSON(AGENTS_KEY, [...state.selected]);
      syncPanels();
    });
    label.append(input, h("span", "aname", id), h("span", "akind", `${KIND_TEXT[r.kind] || r.kind} tras ${r.after}`));
    label.title = `${r.label}${r.description ? `: ${r.description}` : ""}` + (works(id) ? "" : " · no participa con este método");
    label.classList.toggle("off", !works(id));
    box.append(label);
  }
  box.append(h("span", "ahint", ids.length
    ? "Marca los agentes extra que quieras sumar: cada uno agrega una solicitud por vuelta. Se crean más en config/unit.json → agents."
    : "No hay agentes extra: se crean en config/unit.json → agents."));
}

// ── modos: Libertad creativa y Crea un clásico ─────────────────────
function setMode(mode) {
  if (mode === state.mode) return;
  saveDraft();
  state.mode = mode;
  try { localStorage.setItem(MODE_KEY, mode); } catch { /* solo esta sesión */ }
  renderMode();
  syncPanels();
  window.Metodo?.refresh();  // «Eficiente» lleva planner en un modo y en el otro no
  renderAgents();
  if (!state.running && !state.runId) applyParticipation(currentMethod());
}

function renderMode() {
  const clasico = state.mode === "clasico";
  const composer = $("#composer");
  composer.dataset.mode = state.mode;
  composer.setAttribute("aria-labelledby", `tab-${state.mode}`);
  for (const tab of document.querySelectorAll(".mode")) {
    const on = tab.dataset.mode === state.mode;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
  }
  $("#classics").hidden = !clasico;
  $("#detail").hidden = !clasico;
  $("#agents").hidden = clasico;
  const t = currentTipo();
  const prompt = $("#prompt");
  prompt.rows = clasico ? 16 : 6;
  prompt.placeholder = clasico
    ? "Elige un tipo de arcade arriba: su plantilla aparece aquí para que la edites."
    : "Describe tu juego con tus palabras… p. ej. un arcade donde un gato esquiva pepinos que caen del cielo";
  markCards();
  renderDetail();
  loadEditor(clasico ? (t ? state.drafts.clasico[t.id] ?? t.prompt : "") : state.drafts.libre || "");
}

function renderCards() {
  const box = $("#cards");
  box.textContent = "";
  if (!state.catalog.tipos.length) {
    box.append(h("div", "empty-cards", "No hay plantillas: revisa config/clasicos.json."));
    return;
  }
  for (const t of state.catalog.tipos) {
    const card = h("button", "card");
    card.type = "button";
    card.dataset.tipo = t.id;
    const meta = h("span", "cmeta");
    meta.append(h("span", "cdots", "●".repeat(t.complejidad) + "○".repeat(3 - t.complejidad)),
      document.createTextNode(t.familia));
    card.append(h("span", "cname", t.nombre), meta);
    card.title = `${t.resumen}\nComplejidad ${COMPLEXITY[t.complejidad]} para la unidad.`;
    card.addEventListener("click", () => selectTipo(t.id));
    box.append(card);
  }
  markCards();
}

function markCards() {
  for (const card of document.querySelectorAll(".card")) {
    card.setAttribute("aria-pressed", String(card.dataset.tipo === state.tipoId));
  }
}

function renderDetail() {
  const box = $("#detail");
  box.textContent = "";
  const t = currentTipo();
  if (!t) return;
  box.append(h("h3", null, t.nombre), h("div", "dsum", t.resumen));
  // Sin juegos de ejemplo ni subtipos de catver: nombran marcas (revisión de propiedad intelectual, H9).
  box.append(h("div", "dmeta", `${t.familia} · complejidad ${COMPLEXITY[t.complejidad]}`
    + (t.categoria ? ` · categoría: ${t.categoria}` : "")));
  box.append(h("div", "dlabel", "características del género"));
  const list = h("ul");
  for (const c of t.caracteristicas) list.append(h("li", null, c));
  box.append(list);
  box.append(h("div", "dlabel", "equipo"));
  const team = h("div", "dteam");
  const extras = teamExtras();
  teamOrder(extras).forEach((r, i) => {
    if (i) team.append(document.createTextNode(" → "));
    team.append(BASE_ROLES.includes(r) ? document.createTextNode(r) : h("b", null, r));
  });
  box.append(team);
  for (const id of extras) {
    const r = state.config.roles[id];
    if (r?.description) box.append(h("div", "dnote", `${id}: ${r.description}`));
  }
  box.append(h("div", "dnote", "La unidad le pide al juego sus ganchos de prueba para jugarlo 60 s simulados."));
  // Criterios de aceptación de la plantilla: van al spec tal cual y se verifican en cada versión.
  if (t.criterios?.length) {
    box.append(h("div", "dlabel", `qué se verifica (${t.criterios.length} criterios)`));
    const crit = h("ul", "dcrit");
    for (const c of window.Opciones?.criterios(t.id) || t.criterios) crit.append(h("li", null, c.texto));
    box.append(crit);
  }
}

function selectTipo(id) {
  if (id === state.tipoId) return;
  saveDraft();
  state.tipoId = id;
  state.drafts.tipo = id;
  writeJSON(DRAFTS_KEY, state.drafts);
  const t = currentTipo();
  markCards();
  renderDetail();
  loadEditor(state.drafts.clasico[id] ?? t.prompt);
  syncPanels();
}

// Lo escrito se guarda por modo y por plantilla, para no perderlo al cambiar.
function saveDraft() {
  const text = $("#prompt").value;
  if (state.mode === "libre") {
    state.drafts.libre = text;
  } else {
    const t = currentTipo();
    if (t && squash(text) === squash(t.prompt)) delete state.drafts.clasico[t.id];
    else if (t) state.drafts.clasico[t.id] = text;
  }
  state.drafts.tipo = state.tipoId;
  writeJSON(DRAFTS_KEY, state.drafts);
}

function updateEditor() {
  const text = $("#prompt").value;
  const count = $("#count");
  count.textContent = `${text.length}/${MAX_PROMPT}`;
  count.className = text.length > MAX_PROMPT * 0.9 ? "edited" : "";
  const t = state.mode === "clasico" ? currentTipo() : null;
  const edited = !!t && squash(text) !== squash(t.prompt);
  $("#reset-template").hidden = !edited;
  const hint = $("#tbar-hint");
  hint.className = edited ? "edited" : "";
  if (t) hint.textContent = edited ? "plantilla editada" : "plantilla original · cambia el tema, las reglas o los números";
  else hint.textContent = state.mode === "libre" ? "Ctrl+Enter crea el juego" : "";
  renderIpHint(text);
}

// Aviso amable si el prompt nombra un juego, una marca o un personaje de config/marcas.json (H11).
// No bloquea: el planner toma solo la mecánica y el reviewer revisa el juego. Misma normalización
// que app/marcas.py: sin mayúsculas, tildes ni signos, por palabras completas.
const brandKey = (text) => ` ${(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
  .replace(/[^a-z0-9]+/g, " ").trim()} `;

function findBrands(text) {
  const haystack = brandKey(text);
  return (state.catalog.marcas || [])
    .filter((b) => b.claves.some((key) => haystack.includes(` ${key} `)))
    .map((b) => b.nombre);
}

function renderIpHint(text) {
  const box = $("#ip-hint");
  if (!box) return;
  const found = findBrands(text);
  const lines = [];
  if (found.length) {
    lines.push(`Mencionas ${found.map((n) => `«${n}»`).join(", ")}. La unidad toma solo la mecánica: el nombre, los personajes, `
      + "el arte y los textos serán propios. Tampoco uses nombres de personas reales.");
  }
  // Parecidos que salen de lo escrito en una plantilla (config/diseno.json → parecidos con «texto»).
  const alike = state.mode === "clasico" ? window.Diseno?.avisos(state.tipoId, parsePrompt(text)) || [] : [];
  for (const a of alike) {
    lines.push(a.bloquea ? `${a.nota} Si lo dejas así, el juego se puede jugar en privado, pero no publicar en la galería.` : a.nota);
  }
  box.hidden = !lines.length;
  box.textContent = "";
  for (const line of lines) box.append(h("p", null, line));
}

function resetTemplate() {
  const t = currentTipo();
  if (!t) return;
  window.Diseno?.reset(t.id);
  window.Opciones?.reset(t.id);
  loadEditor(t.prompt);
  saveDraft();
  const view = currentView();
  if (view !== "rapido") (view === "secciones" ? $("#sections .sfield") : $("#prompt"))?.focus();
}

// ── editor del prompt: por secciones o texto completo ─────────────
// El texto completo (#prompt) es siempre lo que se guarda y se envía. La vista por secciones lo
// reparte en campos y, con cada cambio, lo vuelve a armar en el mismo orden que el servidor
// (app/clasicos.py → to_text): una plantilla sin cambios da exactamente el mismo texto.
// En «Crea un clásico» la vista por defecto es «Rápido»: opciones (web/opciones.js) que escriben las
// secciones —tema, dificultad, ritmo y controles— y el diseño visual (web/diseno.js), que escribe la
// sección Estilo. «Ver o editar el prompt completo» lleva a las secciones.
function designAvailable() {
  return state.mode === "clasico" && !!currentTipo() && !!window.Diseno?.available();
}

function quickAvailable() {
  return state.mode === "clasico" && !!currentTipo() && (!!window.Opciones?.available(currentTipo()) || designAvailable());
}

function currentView() {
  const view = state.view[state.mode];
  if ((view === "rapido" || view === "diseno") && quickAvailable()) return "rapido";
  return state.schema.length && view !== "texto" ? "secciones" : "texto";
}

// «Prefijo: valor» abre una sección y las líneas siguientes sin prefijo conocido se suman a ella.
// Lo que va antes del primer prefijo es la idea. Nada se pierde al pasar del texto a las secciones.
function parsePrompt(text) {
  const values = {};
  const prefixes = new Map();
  for (const s of state.schema) {
    values[s.id] = s.lista ? [] : "";
    for (const p of [s.prefijo, ...(s.alias || [])]) if (p) prefixes.set(plain(p), s);
  }
  let current = state.schema.find((s) => !s.prefijo) || state.schema[0];
  const add = (s, chunk) => {
    if (s.lista) {
      const item = stripBullet(chunk);
      if (item) values[s.id].push(item);
      return;
    }
    const piece = chunk.trim();
    if (piece) values[s.id] = values[s.id] ? `${values[s.id]}\n${piece}` : piece;
  };
  for (const line of String(text || "").split(/\r?\n/)) {
    const m = /^\s*([^:\n]{2,30}):\s*(.*)$/.exec(line);
    const section = m && prefixes.get(plain(m[1]));
    if (section) {
      current = section;
      add(section, m[2]);
    } else if (current) {
      add(current, line);
    }
  }
  return values;
}

function serializeSections(values) {
  const lines = [];
  for (const s of state.schema) {
    const value = values[s.id];
    if (s.lista) {
      const items = (Array.isArray(value) ? value : String(value || "").split("\n")).map(stripBullet).filter(Boolean);
      if (items.length) lines.push(`${s.prefijo}:`, ...items.map((x) => `- ${x}`));
      continue;
    }
    const text = String(value || "").trim();
    if (text) lines.push(s.prefijo ? `${s.prefijo}: ${text}` : text);
  }
  return lines.join("\n");
}

function readSections() {
  const values = {};
  for (const f of document.querySelectorAll("#sections .sfield")) values[f.dataset.sec] = f.value;
  return values;
}

function autoGrow(el) {
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight + 2}px`;
}

const HELP_PARTS = [["que", "Qué va aquí"], ["impacto", "Impacto en el juego"], ["ojo", "Ojo"]];

function renderSections(values) {
  const box = $("#sections");
  box.textContent = "";
  for (const s of state.schema) {
    const row = h("div", "srow");
    row.dataset.sec = s.id;
    const head = h("div", "slabel");
    const label = h("label", null, s.etiqueta);
    label.htmlFor = `sec-${s.id}`;
    const btn = h("button", "help-btn", "?");
    btn.type = "button";
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-controls", `help-${s.id}`);
    btn.setAttribute("aria-label", `¿Qué impacto tiene «${s.etiqueta}» en el juego?`);
    btn.title = `¿Qué impacto tiene «${s.etiqueta}» en el juego?`;
    head.append(label, btn);
    const field = h("textarea", "sfield");
    field.id = `sec-${s.id}`;
    field.dataset.sec = s.id;
    field.rows = 1;
    field.placeholder = s.ejemplo ? (s.lista ? s.ejemplo : `p. ej. ${s.ejemplo}`) : "";
    // En las listas cada elemento empieza con «- », para ver dónde termina uno y empieza el otro.
    field.value = s.lista ? (values[s.id] || []).map((x) => `- ${x}`).join("\n") : values[s.id] || "";
    const help = h("div", "help-box");
    help.id = `help-${s.id}`;
    help.hidden = true;
    for (const [key, title] of HELP_PARTS) {
      if (!s.ayuda?.[key]) continue;
      const p = h("p");
      p.append(h("b", null, `${title}: `), document.createTextNode(s.ayuda[key]));
      help.append(p);
    }
    row.append(head, field, help);
    if (s.id === "estilo" && designAvailable()) {
      const go = h("button", "linkish sec-link", "◑ diseñar el estilo con épocas y paletas arcade");
      go.type = "button";
      go.addEventListener("click", () => { setView("rapido"); $("#studio")?.scrollIntoView({ block: "start" }); });
      row.append(go);
    }
    box.append(row);
  }
  for (const f of box.querySelectorAll(".sfield")) autoGrow(f);
  markChanged();
}

// En una plantilla, marca las secciones que el usuario cambió.
function markChanged() {
  const t = state.mode === "clasico" ? currentTipo() : null;
  const base = t ? parsePrompt(t.prompt) : null;
  for (const row of document.querySelectorAll("#sections .srow")) {
    const s = state.schema.find((x) => x.id === row.dataset.sec);
    const value = row.querySelector(".sfield").value;
    let changed = false;
    if (base && s) {
      changed = s.lista
        ? squash(value.split("\n").map(stripBullet).filter(Boolean).join("\n")) !== squash(base[s.id].join("\n"))
        : squash(value) !== squash(base[s.id]);
    }
    row.classList.toggle("changed", changed);
    row.title = changed ? "cambiaste esta sección" : "";
  }
}

// Pone un texto en el editor (plantilla, borrador o el del otro modo) y lo muestra en la vista del modo.
function loadEditor(text) {
  $("#prompt").value = text;
  applyView();
  updateEditor();
}

function applyView() {
  const view = currentView();
  const sections = view === "secciones";
  $("#sections").hidden = !sections;
  $("#prompt").hidden = view !== "texto";
  $("#composer").dataset.editorView = view;
  const quickBtn = $('.view-toggle [data-view="rapido"]');
  if (quickBtn) quickBtn.hidden = !quickAvailable();
  for (const b of document.querySelectorAll("[data-view]")) {
    b.setAttribute("aria-pressed", String(b.dataset.view === view));
  }
  if (sections) renderSections(parsePrompt($("#prompt").value));
  if (view === "rapido" && window.Opciones?.available(currentTipo())) window.Opciones.show(currentTipo());
  else window.Opciones?.hide();
  if (view === "rapido" && designAvailable()) window.Diseno.show(currentTipo());
  else window.Diseno?.hide();
  $("#editor-lead").textContent = view === "rapido"
    ? "Elige el tema, la dificultad, el ritmo y los controles, y abajo el estilo visual: todo se escribe en las secciones del prompt."
    : view === "texto"
    ? "Es el texto completo que recibe la unidad. Edítalo libremente: al volver a «por secciones» se reparte en sus partes."
    : state.mode === "clasico"
      ? "Pulsa ? para ver qué cambia en el juego con cada sección. Lo que cambies se marca con •."
      : "Escribe al menos la idea: lo que dejes vacío lo decide el planner. Pulsa ? para ver el impacto de cada sección.";
}

function setView(view) {
  if (view === currentView()) return;
  state.view[state.mode] = view;
  writeJSON(VIEW_KEY, state.view);
  applyView();
  updateEditor();
}

function restorePrefs() {
  const ids = new Set(extraIds());
  const saved = readJSON(AGENTS_KEY, null);
  state.selected = new Set(Array.isArray(saved)
    ? saved.filter((id) => ids.has(id))
    : [...ids].filter((id) => state.config.roles[id].enabled));
  const drafts = readJSON(DRAFTS_KEY, {}) || {};
  state.drafts = {
    libre: typeof drafts.libre === "string" ? drafts.libre : "",
    clasico: drafts.clasico && typeof drafts.clasico === "object" ? drafts.clasico : {},
    tipo: drafts.tipo || null,
  };
  const tipos = state.catalog.tipos;
  state.tipoId = tipos.some((t) => t.id === state.drafts.tipo) ? state.drafts.tipo : tipos[0]?.id || null;
  let mode = null;
  try { mode = localStorage.getItem(MODE_KEY); } catch { /* nada */ }
  state.mode = mode === "clasico" && tipos.length ? "clasico" : "libre";
  const view = readJSON(VIEW_KEY, {}) || {};
  for (const key of ["libre", "clasico"]) {
    // En «Crea un clásico» la vista por defecto es «Rápido» (la vieja «diseño visual» quedó dentro de ella).
    const v = view[key] === "diseno" ? "rapido" : view[key];
    state.view[key] = v === "texto" || v === "secciones" || (key === "clasico" && v === "rapido") ? v
      : key === "clasico" ? "rapido" : "secciones";
  }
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
    case "metrics":
      markDownload(ev.metrics);
      return loadRuns();
  }
}

function updateAgent(ev) {
  const p = state.panels[ev.agent];
  if (!p) return;
  state.agents[ev.agent] = ev;
  p.el.dataset.status = ev.status;
  if (ev.status === "off") p.el.classList.add("off");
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
  g.version = ev.version;
  g.links.hidden = false;
  markDownload(null, !ev.final);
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
function attach(runId, method = null) {
  // Una corrida vieja puede tener otro equipo y otro método: los paneles toman los suyos.
  const known = state.runsById.get(runId);
  state.viewMethod = method || (known && window.Metodo ? window.Metodo.ofRun(known) : null);
  if (known) setRoles(runOrder(known));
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
    // Una corrida terminada manda su estado final antes del fin del flujo. Si sigue «en curso»,
    // quedó incompleta (por ejemplo, el servidor se cerró a mitad): se libera el botón.
    if (state.runId === runId && state.running) {
      setRunning(false);
      const status = $("#status");
      status.textContent = "";
      status.append(h("span", "st-warn", "? incompleta"), document.createTextNode(" · la corrida no terminó"));
    }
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
  if (state.mode === "clasico" && !currentTipo()) {
    notice("Elige un tipo de arcade clásico.", "error");
    return;
  }
  if (prompt.length > MAX_PROMPT) {
    notice(`El prompt tiene ${prompt.length} caracteres y el máximo es ${MAX_PROMPT}: acorta alguna sección.`, "error");
    return;
  }
  saveDraft();
  const extras = teamExtras();
  const order = teamOrder(extras);
  if (!sameRoles(order)) {
    detachRun();
    setRoles(order);
  }
  const models = {};
  for (const r of order) {
    models[r] = state.panels[r]?.select?.value || "";
    if (!models[r]) {
      notice(`Elige un modelo para el ${r}.`, "error");
      return;
    }
  }
  const body = {
    prompt, models, max_rounds: Number($("#rounds").value) || null, use_skills: $("#use-skills").checked,
    skills_modo: $("#skills-modo").value, agents: extras, mode: state.mode,
  };
  if (window.Metodo) body.metodo = window.Metodo.payload();
  if (state.mode === "clasico") {
    body.clasico = state.tipoId;
    // Si la sección Estilo es la que armó el diseño visual, el diseño queda en request.json.
    const design = window.Diseno?.choice(state.tipoId, parsePrompt(prompt).estilo);
    if (design) body.diseno = design;
    const options = window.Opciones?.choice(state.tipoId);
    if (options) body.opciones = options;
  }
  // Lore (en los dos modos): textos, biblia revisada y si se confirmaron los derechos.
  const lore = window.Lore?.payload();
  if (lore?.error) {
    notice(lore.error, "error");
    return;
  }
  if (lore) body.lore = lore;
  $("#start").disabled = true;
  try {
    const res = await fetch("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "datos inválidos: revisa la idea y las vueltas");
    attach(data.run_id, currentMethod());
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
  state.runsById = new Map(data.runs.map((m) => [m.run_id, m]));
  if (state.runId && !state.game?.links.hidden) markDownload();
  renderSummary(data.summary);
  renderTable(data.runs);
  scheduleEstimate();  // una corrida nueva cambia el promedio
}

// Costo estimado de la próxima corrida, con los tokens y tiempos reales de runs/ (app/estimar.py).
// Depende del modo, la plantilla, los agentes extra, las skills, el lore y el modelo del developer.
let estimateTimer = 0;
function scheduleEstimate() {
  clearTimeout(estimateTimer);
  estimateTimer = setTimeout(updateEstimate, 250);
}

async function updateEstimate() {
  const el = $("#estimate");
  if (!el || !state.config) return;
  const lore = window.Lore?.costInfo?.() || null;
  const models = {};
  for (const r of BASE_ROLES) {
    const value = state.panels[r]?.select?.value;
    if (value) models[r] = value;
  }
  const body = {
    mode: state.mode, agents: teamExtras().filter((a) => a !== "lorista"), use_skills: $("#use-skills").checked,
    skills_modo: $("#skills-modo").value, lore_caracteres: lore?.caracteres || [], lore_tokens_previos: lore?.tokens_previos || null, models,
  };
  if (window.Metodo) body.metodo = window.Metodo.payload();
  if (state.mode === "clasico") body.clasico = state.tipoId;
  try {
    const res = await fetch("/api/estimar", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error();
    renderEstimate(await res.json());
  } catch {
    el.hidden = true;
  }
}

const fmtMiles = (n) => Math.round(n).toLocaleString("es-CO");
function fmtEstTokens(n) { return fmtMiles(n >= 10000 ? Math.round(n / 1000) * 1000 : Math.round(n / 100) * 100); }
function fmtEstTime(s) { return s < 90 ? `${Math.max(1, Math.round(s))} s` : `${Math.round(s / 60)} min`; }
function fmtUsd(v) { return `US$${v.toLocaleString("es-CO", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`; }

function renderEstimate(e) {
  const el = $("#estimate");
  el.textContent = "";
  el.hidden = false;
  el.append(h("span", "est-label", "costo estimado"));
  if (!e.corridas) {
    el.append(document.createTextNode(" sin datos: todavía no hay corridas terminadas con un modelo real (el demo no cuenta)"
      + (e.metodo ? `, tampoco con el método ${e.metodo}` : "")));
    el.title = "";
    return;
  }
  el.append(document.createTextNode(` ≈ ${fmtEstTokens(e.tokens)} tokens · ≈ ${fmtUsd(e.usd)} con Claude · ≈ ${fmtEstTime(e.segundos)}`));
  const model = (e.modelo || "").split(":").slice(1).join(":") || e.modelo;
  el.append(h("span", "dim", ` · de ${e.corridas} corrida${e.corridas === 1 ? "" : "s"} ${e.grupo}`
    + (model && !e.otro_modelo ? ` con ${model}` : "") + (e.metodo && !e.metodo_sin_datos ? ` · método ${e.metodo}` : "")));
  if (e.metodo_sin_datos) {
    el.append(h("span", "est-warn", ` · sin corridas con el método ${e.metodo}: sale de otros métodos, sin los roles que no participan`));
  }
  if (e.otro_modelo) el.append(h("span", "est-warn", ` · calculado con corridas de otro modelo (no hay con ${model})`));
  if (e.pocas) el.append(h("span", "est-warn", ` · sale de ${e.corridas} corrida${e.corridas === 1 ? "" : "s"}: puede variar mucho`));
  if (e.sin_datos?.length) el.append(h("span", "est-warn", ` · sin datos de ${e.sin_datos.join(", ")}: no suma`));
  el.title = "Promedio de corridas reales terminadas (sin el demo) con el mismo modelo en el developer y el mismo método, "
    + "con las skills y los agentes elegidos.\n"
    + "El costo usa los precios de referencia de Claude de config/unit.json; otro modelo gastaría otros tokens.\n\n"
    + (e.partes || []).map((p) => `${p.nombre}: ≈${fmtMiles(p.tokens)} tokens · ${fmtUsd(p.usd)}`
      + (p.ya_gastados ? " (ya gastados)" : "")).join("\n")
    + (e.notas?.length ? `\n\n${e.notas.join("\n")}` : "");
}

function tile(k, v, s) {
  const el = h("div", "tile");
  el.append(h("div", "k", k), h("div", "v", v), h("div", "s", s || ""));
  return el;
}

// Celda de costo de una corrida: el equivalente con Claude y, si la corrida usó proveedores de pago, el costo real.
function costCell(m) {
  const td = h("td", "num", m.claude_cost_usd_est != null ? `US$${m.claude_cost_usd_est.toFixed(3)}` : "—");
  if (m.costo_real_usd != null) {
    td.textContent += ` · real ${fmtCost(m.costo_real_usd)}`;
    const d = m.tokens_detalle || {};
    td.title = `costo real con los precios de config/providers.json · entrada sin caché ${fmtTok(d.entrada_sin_cache || 0)}`
      + ` · escritura en caché ${fmtTok(d.escritura_cache || 0)} · lectura de caché ${fmtTok(d.lectura_cache || 0)}`
      + ` · salida ${fmtTok(d.salida || 0)}`;
  }
  return td;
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
  // Costo real: solo las corridas con proveedores de pago (precios de config/providers.json), caché incluida.
  if (s.real_cost_runs) {
    box.append(tile("costo real por corrida", fmtCost(s.avg_real_cost_usd),
      `${s.real_cost_runs} corrida(s) con proveedores de pago · caché incluida`));
  }
  const roles = $("#roles");
  roles.textContent = "";
  if (!s.finished) {
    renderCompare({});
    return;
  }
  const parts = [h("span", null, "tokens promedio por rol:")];
  for (const [r, t] of Object.entries(s.tokens_by_role || {})) {
    const el = h("span");
    const skills = t.skills_per_call ? ` · skills ≈${fmtTok(t.skills_per_call)}/llam.` : "";
    el.append(h("b", null, r), document.createTextNode(` ↑ ${fmtTok(t.input)} ↓ ${fmtTok(t.output)} · ${t.calls ?? 0} llam.${skills}`));
    parts.push(el);
  }
  if (s.top_issues?.length) {
    parts.push(h("span", null, "trabas: " + s.top_issues.map(([k, n]) => `${k} ×${n}`).join(", ")));
  }
  roles.append(...parts);
  renderCompare(s);
}

// Tabla de grupos lado a lado: columns = [[título, grupo]], rows = [[etiqueta, fn(grupo)]].
function groupTable(title, columns, rows, note) {
  const wrap = h("div");
  const table = h("table");
  const head = h("tr");
  head.append(h("th", null, title), ...columns.map(([label]) => h("th", null, label)));
  const thead = h("thead");
  thead.append(head);
  const tbody = h("tbody");
  for (const [label, fn, cls] of rows) {
    const tr = h("tr", cls || null);
    tr.append(h("td", null, label), ...columns.map(([, g]) => h("td", null, fn(g))));
    tbody.append(tr);
  }
  table.append(thead, tbody);
  wrap.append(table);
  if (note) wrap.append(h("div", "note", note));
  return wrap;
}

const pctOf = (x) => (x == null ? "—" : `${x}%`);
const fmtCost = (x) => (x == null ? "—" : `US$${x < 0.1 ? x.toFixed(4) : x.toFixed(2)}`);
const GROUP_ROWS = [
  ["corridas", (g) => String(g.runs)],
  ["aprobadas", (g) => pctOf(g.approved_pct)],
  ["sin errores", (g) => pctOf(g.clean_pct)],
  ["vueltas", (g) => String(g.avg_rounds ?? "—")],
  ["problemas del tester", (g) => String(g.avg_tester_problems ?? "—")],
  ["tokens", (g) => fmtTok(g.avg_tokens)],
  ["con advanceTime", (g) => pctOf(g.hooks_pct)],
];

// Comparaciones: con y sin skills, por modo y por plantilla clásica.
function renderCompare(s) {
  const box = $("#compare");
  box.textContent = "";
  const parts = [];
  // Métodos de desarrollo (config/metodos.json): la métrica principal es tokens por juego aprobado.
  const byM = s.by_metodo || {};
  const mKeys = Object.keys(byM);
  if (mKeys.length) {
    // Costo real (proveedores de pago, precios de config/providers.json): solo si alguna corrida del método lo tiene.
    const paid = mKeys.some((k) => byM[k].costo_corridas);
    const costRows = paid ? [
      ["costo real promedio", (g) => (g.costo_corridas ? `${fmtCost(g.costo_promedio)} (${g.costo_corridas})` : "—")],
      ["costo por juego aprobado", (g) => (!g.costo_corridas ? "—" : g.costo_por_aprobado == null ? "— (ninguna)"
        : fmtCost(g.costo_por_aprobado)), "main"],
    ] : [];
    const table = groupTable("por método", mKeys.map((k) => [byM[k].nombre, byM[k]]), [
      ["corridas", (g) => String(g.runs)],
      ["aprobadas", (g) => pctOf(g.approved_pct)],
      ["vueltas", (g) => String(g.avg_rounds ?? "—")],
      ["criterios automáticos cumplidos", (g) => pctOf(g.criterios_auto_pct)],
      ["tokens promedio", (g) => fmtTok(g.avg_tokens)],
      ["tokens por juego aprobado", (g) => (g.tokens_por_aprobado == null ? "— (ninguna)" : fmtTok(g.tokens_por_aprobado)), "main"],
      ...costRows,
      ["tiempo", (g) => (g.avg_duration_s == null ? "—" : fmtDur(g.avg_duration_s))],
    ], "tokens por juego aprobado: todos los tokens de las corridas terminadas del método, aprobadas o no, divididos por "
      + "las aprobadas; solo las corridas que registran el método; sin demo. Compara con el mismo modelo y las mismas plantillas."
      + (paid ? " Costo real: con los precios de config/providers.json, caché incluida; solo las corridas con proveedores "
        + "de pago (entre paréntesis, cuántas); costo por juego aprobado = todo lo gastado ÷ las aprobadas." : ""));
    const heads = table.querySelectorAll("thead th");
    mKeys.forEach((k, i) => { if (heads[i + 1]) heads[i + 1].title = byM[k].firma; });
    parts.push(table);
  }
  // Base (interruptor del método): el developer escribe el juego desde cero o adapta el esqueleto de la plantilla.
  const byB = s.by_base || {};
  const bKeys = ["desde_cero", "esqueleto"].filter((k) => byB[k]);
  if (bKeys.length) {
    parts.push(groupTable("crea un clásico · base", bKeys.map((k) => [k === "esqueleto" ? "desde el esqueleto" : "desde cero", byB[k]]), [
      ["corridas", (g) => String(g.runs)],
      ["aprobadas", (g) => pctOf(g.approved_pct)],
      ["vueltas", (g) => String(g.avg_rounds ?? "—")],
      ["criterios cumplidos en la v1", (g) => pctOf(g.criterios_v1_pct)],
      ["criterios automáticos al final", (g) => pctOf(g.criterios_auto_pct)],
      ["tokens por juego aprobado", (g) => (g.tokens_por_aprobado == null ? "— (ninguna)" : fmtTok(g.tokens_por_aprobado)), "main"],
      ["tiempo", (g) => (g.avg_duration_s == null ? "—" : fmtDur(g.avg_duration_s))],
    ], "esqueleto: la vuelta 1 adapta un juego mínimo de la plantilla que ya funciona (config/esqueletos); solo las corridas que registran la base; sin demo"));
  }
  // Biblioteca de arreglos verificados (config/arreglos.jsonl): ¿lo que falla pasa en la versión siguiente?
  const lib = s.by_biblioteca || {};
  const lg = lib.grupos || {};
  const lKeys = ["con", "sin_coincidencias", "sin"].filter((k) => lg[k]);
  if (lKeys.length) {
    const LIB_LABEL = { con: "con biblioteca, con arreglos", sin_coincidencias: "con biblioteca, sin coincidencias", sin: "sin biblioteca" };
    parts.push(groupTable("biblioteca de arreglos", lKeys.map((k) => [LIB_LABEL[k], lg[k]]), [
      ["corridas", (g) => String(g.runs)],
      ["fallas seguidas", (g) => String(g.fallas)],
      ["arregladas en la versión siguiente", (g) => String(g.arregladas)],
      ["tasa de arreglo", (g) => pctOf(g.tasa), "main"],
    ], `cada criterio automático o error de consola que falló en una versión, y si pasó en la siguiente; `
      + `${lib.tamano ?? 0} arreglos en config/arreglos.jsonl; solo las corridas que registran la biblioteca; sin demo`));
  }
  const skills = s.by_skills || {};
  const sk = ["con", "sin"].filter((k) => skills[k]);
  if (sk.length) {
    const rows = GROUP_ROWS.slice(0, 5).concat([
      ["errores de consola", (g) => String(g.avg_console_errors)],
      ["tokens", (g) => fmtTok(g.avg_tokens)],
      ["de ellos, skills", (g) => (g.avg_skills_tokens ? `≈${fmtTok(g.avg_skills_tokens)}` : "—")],
      ["con advanceTime", (g) => pctOf(g.hooks_pct)],
    ]);
    parts.push(groupTable("promedio por corrida", sk.map((k) => [`${k} skills`, skills[k]]), rows,
      "solo prompts libres sin ganchos pedidos por la unidad; sin demo ni corridas anteriores a las skills (usaban el tester de 4 s)"));
  }
  const sc = s.by_skills_clasico || {};
  const skc = ["con", "siempre", "sin"].filter((k) => sc[k]);
  const SKC_LABEL = { con: "con skills", siempre: "solo las de siempre", sin: "sin skills" };
  if (skc.length) {
    parts.push(groupTable("crea un clásico", skc.map((k) => [SKC_LABEL[k], sc[k]]), [
      ["corridas", (g) => String(g.runs)],
      ["aprobadas", (g) => pctOf(g.approved_pct)],
      ["vueltas", (g) => String(g.avg_rounds ?? "—")],
      ["criterios automáticos cumplidos", (g) => pctOf(g.criterios_auto_pct)],
      ["criterios cumplidos", (g) => pctOf(g.criterios_pct)],
      ["tokens", (g) => fmtTok(g.avg_tokens)],
      ["de ellos, skills", (g) => (g.avg_skills_tokens ? `≈${fmtTok(g.avg_skills_tokens)}` : "—")],
      ["tiempo", (g) => (g.avg_duration_s == null ? "—" : fmtDur(g.avg_duration_s))],
    ], "plantillas con sus skills por rol contra las mismas plantillas sin skills; «solo las de siempre»: skills apagadas salvo skills_siempre (config/unit.json); sin demo"));
  }
  const bySm = s.by_skills_modo || {};
  const smKeys = ["fijas", "mixto", "bajo_demanda", "ninguna"].filter((k) => bySm[k]);
  if (smKeys.length) {
    parts.push(groupTable("por modo de skills", smKeys.map((k) => [k.replace("_", " "), bySm[k]]), [
      ["corridas", (g) => String(g.runs)],
      ["aprobadas", (g) => pctOf(g.approved_pct)],
      ["vueltas", (g) => String(g.avg_rounds ?? "—")],
      ["criterios automáticos cumplidos", (g) => pctOf(g.criterios_auto_pct)],
      ["tokens", (g) => fmtTok(g.avg_tokens)],
      ["de ellos, skills", (g) => (g.avg_skills_tokens ? `≈${fmtTok(g.avg_skills_tokens)}` : "—")],
      ["skills leídas", (g) => String(g.avg_reads ?? "—")],
      ["tiempo", (g) => (g.avg_duration_s == null ? "—" : fmtDur(g.avg_duration_s))],
    ], "solo las corridas que registran skills_modo; sin demo"));
  }
  const asked = s.skills_pedidas || {};
  if (asked.runs) parts.push(skillRequestsTable(asked));
  const modes = s.by_mode || {};
  if (modes.clasico) {
    const cols = [["libertad creativa", modes.libre], ["crea un clásico", modes.clasico]].filter(([, g]) => g);
    parts.push(groupTable("por modo", cols, GROUP_ROWS, "en las plantillas la unidad pide los ganchos de prueba"));
  }
  const per = Object.entries(s.by_clasico || {});
  if (per.length) {
    const name = (id) => state.catalog.tipos.find((t) => t.id === id)?.nombre || id;
    const table = h("table");
    const head = h("tr");
    for (const label of ["por plantilla", "corridas", "aprobadas", "criterios cumplidos", "vueltas", "tokens", "editadas"]) head.append(h("th", null, label));
    const thead = h("thead");
    thead.append(head);
    const tbody = h("tbody");
    for (const [id, g] of per.sort((a, b) => b[1].runs - a[1].runs)) {
      const tr = h("tr");
      const crit = h("td", null, pctOf(g.criterios_pct));
      crit.title = "promedio del % de criterios de la plantilla que cumple la versión final (automático, tester y playtester)";
      tr.append(h("td", null, name(id)), h("td", null, String(g.runs)), h("td", null, pctOf(g.approved_pct)), crit,
        h("td", null, String(g.avg_rounds ?? "—")), h("td", null, fmtTok(g.avg_tokens)), h("td", null, String(g.edited ?? 0)));
      tbody.append(tr);
    }
    table.append(thead, tbody);
    const wrap = h("div");
    wrap.append(table);
    parts.push(wrap);
  }
  // Opciones de la vista «Rápido»: dificultad, ritmo y tema.
  const byOpt = s.by_opciones || {};
  const OPT_ROWS = [
    ["corridas", (g) => String(g.runs)],
    ["aprobadas", (g) => pctOf(g.approved_pct)],
    ["criterios cumplidos", (g) => pctOf(g.criterios_pct)],
    ["vueltas", (g) => String(g.avg_rounds ?? "—")],
    ["tokens", (g) => fmtTok(g.avg_tokens)],
  ];
  const ORDER = { facil: 0, normal: 1, dificil: 2, tranquilo: 0, clasico: 1, frenetico: 2 };
  for (const [key, title] of [["dificultad", "por dificultad"], ["ritmo", "por ritmo"], ["tema", "por tema"]]) {
    const groups = Object.entries(byOpt[key] || {}).sort((a, b) => (ORDER[a[0]] ?? 9) - (ORDER[b[0]] ?? 9) || a[0].localeCompare(b[0]));
    if (groups.length) parts.push(groupTable(title, groups, OPT_ROWS));
  }
  box.hidden = !parts.length;
  box.append(...parts);
}

// ¿Los agentes piden las skills? Las más leídas, por rol y por plantilla, y las que nunca se piden.
function skillRequestsTable(asked) {
  const name = (id) => (id === "libre" ? "libertad creativa" : state.catalog.tipos.find((t) => t.id === id)?.nombre || id);
  const list = (obj, label = (k) => k) => Object.entries(obj).map(([k, n]) => `${label(k)} ${n}`).join(" · ");
  const table = h("table");
  const head = h("tr");
  for (const label of ["skills pedidas", "leída", "en catálogos", "por rol", "por plantilla"]) head.append(h("th", null, label));
  const thead = h("thead");
  thead.append(head);
  const tbody = h("tbody");
  for (const row of asked.skills || []) {
    const tr = h("tr");
    tr.append(h("td", null, row.nombre), h("td", null, `${row.leida}×`), h("td", null, String(row.en_catalogo)),
      h("td", null, list(row.roles)), h("td", null, list(row.plantillas, name)));
    tbody.append(tr);
  }
  if (!(asked.skills || []).length) {
    const tr = h("tr");
    const td = h("td", "dim", "Ningún agente pidió una skill todavía.");
    td.colSpan = 5;
    tr.append(td);
    tbody.append(tr);
  }
  table.append(thead, tbody);
  const wrap = h("div");
  wrap.append(table);
  const never = asked.nunca || [];
  wrap.append(h("div", "note", `de ${asked.runs} corrida(s) con catálogo (bajo demanda o mixto)`
    + (never.length ? ` · nunca pedidas: ${never.join(", ")}` : "")));
  return wrap;
}

function renderTable(runs) {
  const tbody = $("#runs-table tbody");
  tbody.textContent = "";
  if (!runs.length) {
    const tr = h("tr");
    const td = h("td", "dim", "Todavía no hay corridas.");
    td.colSpan = 11;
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
    let classic = "";
    if (m.mode === "clasico") {
      const name = state.catalog.tipos.find((t) => t.id === m.clasico)?.nombre || m.clasico_nombre || m.clasico || "plantilla";
      idea.append(h("span", "tag classic", `clásico · ${name}`));
      classic = `[clásico: ${name}${m.clasico_editado ? ", editada" : m.clasico_editado === false ? ", sin editar" : ""}] `;
    }
    let method = "";
    if (m.metodo?.id && m.metodo.id !== "completo" && window.Metodo) {
      const tag = h("span", "tag metodo", m.metodo.nombre || m.metodo.id);
      tag.title = window.Metodo.signature(m.metodo);
      idea.append(tag);
      method = `[método: ${window.Metodo.label(m.metodo)}] `;
    }
    idea.append(document.createTextNode(m.prompt || ""));
    idea.title = (m.demo ? "[demo: no cuenta en las métricas] " : "") + classic + method + (m.prompt || "");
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
      costCell(m),
      h("td", "num", m.duration_s != null ? fmtDur(m.duration_s) : "—"),
      issuesTd,
      actions,
    );
    tbody.append(tr);
  }
  markCurrentRow();
}

function skillsCell(m) {
  if (m.skills_modo && m.skills_modo !== "fijas") {
    const reads = Object.entries(m.skills || {}).flatMap(([r, s]) => (s.leidas || []).map((x) => `${r}: leyó ${x.nombre} (vuelta ${x.vuelta})`));
    const td = h("td", "num" + (m.skills_modo === "ninguna" ? " dim" : ""),
      m.skills_modo === "ninguna" ? "ninguna" : `${m.skills_modo.replace("_", " ")} · ${reads.length} leída(s)`);
    td.title = reads.join(" · ") || "ningún agente leyó una skill";
    return td;
  }
  if (m.use_skills == null) return h("td", "num dim", "—");
  if (!m.use_skills && !m.skills_tokens_total) return h("td", "num dim", "no");
  const td = h("td", m.use_skills ? "num" : "num dim", m.skills_tokens_total ? `≈${fmtTok(m.skills_tokens_total)}` : "sí");
  if (!m.use_skills) td.textContent += " (siempre)";
  td.title = Object.entries(m.skills || {}).map(([r, s]) => `${r}: ${(s.names || []).join(", ") || "—"}`).join("\n");
  return td;
}

function markCurrentRow() {
  for (const tr of document.querySelectorAll("#runs-table tbody tr")) {
    tr.classList.toggle("current", tr.dataset.id === state.runId);
  }
}

// ── modelos ────────────────────────────────────────────────────────
function roleSelects() {
  return ROLES.map((r) => state.panels[r]?.select).filter(Boolean);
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

// Los modelos elegidos se guardan por rol junto con el default_model que había en config/unit.json.
// Si el default de un rol cambia, manda el nuevo una vez y luego vuelve a valer lo que elija el usuario.
// Los roles sin panel en este momento conservan lo guardado.
function loadSaved() {
  const saved = readJSON(STORE_KEY, {}) || {};
  const defs = saved._defaults;
  const out = {};
  for (const [r, c] of Object.entries(state.config.roles)) {
    const now = c.default_model || "";
    let then;
    if (defs && typeof defs === "object") then = defs[r];
    else if (typeof defs === "string" && BASE_ROLES.includes(r)) then = defs.split("|")[BASE_ROLES.indexOf(r)];  // formato anterior
    if (saved[r] && then === now) out[r] = saved[r];
  }
  return out;
}

function saveModels() {
  const data = loadSaved();
  for (const r of ROLES) {
    const value = state.panels[r]?.select?.value;
    if (value) data[r] = value;
  }
  data._defaults = Object.fromEntries(Object.entries(state.config.roles).map(([r, c]) => [r, c.default_model || ""]));
  writeJSON(STORE_KEY, data);
}

function fillSelects() {
  const saved = loadSaved();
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
    if (want && state.panels[r]?.select) state.panels[r].select.value = want;
  }
  syncAllSelect();
  markWeakJudges();
}

// Jueces débiles (config/metodos.json → jueces_debiles): el reviewer y los filtros (como el playtester) con un modelo
// de la lista llevan «⚠ juez débil» al lado del modelo y, al elegirlo, sale el aviso. No cambia los modelos.
function markWeakJudges(changed) {
  const weak = [];
  for (const r of ROLES) {
    const p = state.panels[r];
    if (!p?.weak) continue;
    const judge = r === "reviewer" || state.config.roles[r]?.kind === "gate";
    const text = judge && window.Metodo ? window.Metodo.weakJudge(p.select.value) : "";
    p.weak.hidden = !text;
    p.weak.title = text;
    if (text) weak.push({ role: r, text, model: p.select.value });
  }
  const shown = weak.filter((w) => changed === "*" || w.role === changed);
  if (shown.length) {
    notice(`${shown.map((w) => w.role).join(" y ")} (${shown[0].model}): ${shown[0].text}`, "warn");
  }
  return weak;
}

function syncAllSelect() {
  const values = new Set(roleSelects().map((s) => s.value));
  $("#model-all").value = values.size === 1 ? [...values][0] : "";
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
    h("code", null, "GROQ_API_KEY"),
    document.createTextNode(" (o "),
    h("code", null, "GEMINI_API_KEY"),
    document.createTextNode(") en "),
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
  initTheme();
  const [cfg, catalog, design] = await Promise.all([
    fetch("/api/config").then((r) => r.json()),
    fetch("/api/clasicos").then((r) => (r.ok ? r.json() : null)).catch(() => null),
    fetch("/api/diseno").then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);
  state.config = cfg;
  if (catalog) state.catalog = catalog;
  state.schema = catalog?.secciones || [];
  const warnings = [];
  if (cfg.agent_warnings?.length) warnings.push(`config/unit.json · agents: ${cfg.agent_warnings.join(" · ")}`);
  if (!catalog) warnings.push("No se pudo leer config/clasicos.json: «Crea un clásico» queda sin plantillas.");
  else if (catalog.warnings?.length) warnings.push(`config/clasicos.json: ${catalog.warnings.join(" · ")}`);
  if (design?.warnings?.length) warnings.push(`config/diseno.json: ${design.warnings.join(" · ")}`);
  if (cfg.metodos?.warnings?.length) warnings.push(`config/metodos.json: ${cfg.metodos.warnings.join(" · ")}`);
  if (warnings.length) notice(warnings.join(" — "), "error");
  // Diseño visual: lee y escribe la sección Estilo del prompt a través de estas funciones.
  window.Lore?.init({
    model: () => state.panels.lorista?.select?.value || state.panels.planner?.select?.value || "",
    // Para revisar si la biblia trae una figura parecida a un clásico de la plantilla elegida.
    context: () => {
      if (state.mode !== "clasico" || !state.tipoId) return { mode: state.mode };
      const prompt = $("#prompt").value;
      const design = window.Diseno?.choice(state.tipoId, parsePrompt(prompt).estilo);
      return { mode: "clasico", clasico: state.tipoId, prompt: prompt.slice(0, MAX_PROMPT), ...(design ? { diseno: design } : {}) };
    },
    onChange: () => syncPanels(),
    notice: (msg) => notice(msg, "error"),
  });
  window.Opciones?.init({
    tipo: (id) => state.catalog.tipos.find((t) => t.id === id) || null,
    values: () => parsePrompt($("#prompt").value),
    serialize: (values) => serializeSections(values),
    label: (sid) => state.schema.find((s) => s.id === sid)?.etiqueta || sid,
    setValues: (values) => {
      $("#prompt").value = serializeSections(values);
      updateEditor();
      saveDraft();
      window.Diseno?.refresh?.();
    },
    showFull: () => setView("secciones"),
  });
  window.Diseno?.init(design, {
    ok: () => state.schema.some((s) => s.id === "estilo" && !s.lista),
    figuras: () => (state.mode === "clasico" ? window.Opciones?.figuras(state.tipoId) || {} : {}),
    estilo: () => parsePrompt($("#prompt").value).estilo || "",
    plantilla: () => (currentTipo() ? window.Opciones?.estilo(currentTipo()) ?? parsePrompt(currentTipo().prompt).estilo ?? "" : ""),
    reglas: () => parsePrompt($("#prompt").value).reglas || [],
    textos: () => parsePrompt($("#prompt").value),
    promptLength: (text) => serializeSections({ ...parsePrompt($("#prompt").value), estilo: text }).length,
    setEstilo: (text) => {
      $("#prompt").value = serializeSections({ ...parsePrompt($("#prompt").value), estilo: text });
      updateEditor();
      saveDraft();
    },
  });

  restorePrefs();
  window.Metodo?.init(cfg.metodos, { mode: () => state.mode, onChange: onMethodChange });
  $("#rounds").value = cfg.max_rounds;
  $("#use-skills").checked = cfg.use_skills !== false;
  $("#skills-modo").value = cfg.skills_modo || "fijas";
  updateSkillsMode();
  renderAgents();
  renderCards();
  renderMode();
  setRoles(teamOrder(teamExtras()));

  for (const tab of document.querySelectorAll(".mode")) tab.addEventListener("click", () => setMode(tab.dataset.mode));
  $(".menu").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const next = state.mode === "libre" ? "clasico" : "libre";
    setMode(next);
    $(`#tab-${next}`).focus();
  });
  let draftTimer = 0;
  const textChanged = () => {
    updateEditor();
    clearTimeout(draftTimer);
    draftTimer = setTimeout(saveDraft, 300);
  };
  $("#prompt").addEventListener("input", textChanged);
  for (const b of document.querySelectorAll("[data-view]")) b.addEventListener("click", () => setView(b.dataset.view));
  const sections = $("#sections");
  sections.addEventListener("input", (e) => {
    if (!e.target.classList.contains("sfield")) return;
    autoGrow(e.target);
    $("#prompt").value = serializeSections(readSections());
    markChanged();
    textChanged();
  });
  sections.addEventListener("click", (e) => {
    const btn = e.target.closest(".help-btn");
    if (!btn) return;
    const open = btn.getAttribute("aria-expanded") !== "true";
    btn.setAttribute("aria-expanded", String(open));
    document.getElementById(btn.getAttribute("aria-controls")).hidden = !open;
  });
  sections.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) startRun();
  });
  $("#reset-template").addEventListener("click", resetTemplate);
  $("#start").addEventListener("click", startRun);
  $("#use-skills").addEventListener("change", scheduleEstimate);
  $("#skills-modo").addEventListener("change", () => { updateSkillsMode(); scheduleEstimate(); });
  $("#cancel").addEventListener("click", cancelRun);
  $("#refresh").addEventListener("click", loadModels);
  $("#prompt").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) startRun();
  });
  $("#model-all").addEventListener("change", (e) => {
    if (!e.target.value) return;
    for (const sel of roleSelects()) sel.value = e.target.value;
    saveModels();
    scheduleEstimate();
    markWeakJudges("*");
  });
  setInterval(tick, 110);
  await loadModels();
  await loadRuns();
  const match = /run=([\w-]+)/.exec(location.hash);
  if (match) attach(match[1]);
}

init();
