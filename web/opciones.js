"use strict";
// Opciones en vez de texto en «Crea un clásico» (vista «Rápido»).
// Cada plantilla de config/clasicos.json trae espacios {parametro} y opciones que los llenan:
// dificultad y ritmo (números), controles (el texto de la sección Controles) y, en algunas, temas
// (Tema, Estilo y las palabras del tema). Igual que web/diseno.js con la sección Estilo, las opciones
// ESCRIBEN las secciones del prompt. Si el usuario escribe una sección a mano, las opciones que
// dependen de ella pasan a «personalizado» y ya no la pisan; nunca se lee el texto de vuelta para
// reconstruir las opciones. fmtNumber y fill dan el mismo texto que app/clasicos.py
// (pruebas/probar_plantillas.py --navegador lo compara en todas las combinaciones).
window.Opciones = (() => {
  const KEY = "unidades.opciones";
  const LEVELS = [["facil", "fácil"], ["normal", "normal"], ["dificil", "difícil"]];
  const PACES = [["tranquilo", "tranquilo"], ["clasico", "clásico"], ["frenetico", "frenético"]];
  const SLOTS = new Set(["tema", "estilo", "controles"]);
  const OWN = "propio";
  const RE = /\{([a-z_][a-z0-9_]*)\}/g;
  let host = null;      // funciones de app.js
  let root = null;      // contenedor #quick
  let tipo = null;      // plantilla que se está editando
  let saved = {};       // opciones elegidas por plantilla
  const ui = {};

  const squash = (v) => (Array.isArray(v) ? v.join(" ") : String(v ?? "")).split(/\s+/).join(" ").trim();

  function h(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  function fmtNumber(value, decimals) {
    const p = 10 ** decimals;
    const rounded = Math.floor(value * p + 0.5 + 1e-9) / p;
    let text = rounded.toFixed(decimals);
    if (text.includes(".")) text = text.replace(/0+$/, "").replace(/\.$/, "");
    return text.replace(".", ",");
  }

  function fill(text, values) {
    for (let i = 0; i < 3; i++) {
      const next = text.replace(RE, (m, name) => (name in values ? values[name] : m));
      if (next === text) break;
      text = next;
    }
    return text;
  }

  const has = (t) => !!t?.plantilla && !!t?.opciones;
  const tipoOf = (id) => (typeof id === "string" ? host?.tipo(id) : id);

  function defaults(t) {
    const o = t.opciones;
    return { tema: o.temas?.[0]?.id || "", dificultad: "normal", ritmo: "clasico", controles: o.controles?.[0]?.id || "" };
  }

  function normalize(t, x) {
    const o = t.opciones, d = defaults(t), out = { ...d };
    if (LEVELS.some(([id]) => id === x?.dificultad)) out.dificultad = x.dificultad;
    if (PACES.some(([id]) => id === x?.ritmo)) out.ritmo = x.ritmo;
    if ((o.controles || []).some((c) => c.id === x?.controles)) out.controles = x.controles;
    if (o.temas?.length && (x?.tema === OWN || o.temas.some((th) => th.id === x?.tema))) out.tema = x.tema;
    return out;
  }

  function values(t, opts) {
    const o = t.opciones, out = {};
    for (const p of o.parametros || []) {
      out[p.id] = fmtNumber(p.dificultad[opts.dificultad] * (p.ritmo?.[opts.ritmo] ?? 1), p.decimales);
    }
    const controls = o.controles || [];
    if (controls.length) out.controles = (controls.find((c) => c.id === opts.controles) || controls[0]).texto;
    const themes = o.temas || [];
    if (themes.length) {
      Object.assign(out, themes[0].valores, (themes.find((th) => th.id === opts.tema) || themes[0]).valores);
    }
    return out;
  }

  function render(t, opts) {
    const v = values(t, opts), out = {};
    for (const [sid, val] of Object.entries(t.plantilla)) {
      out[sid] = Array.isArray(val) ? val.map((x) => fill(String(x), v)) : fill(String(val), v);
    }
    return out;
  }

  // Qué secciones toca cada opción.
  function dependencies(t, opts) {
    const o = t.opciones, slot = {};
    const v = values(t, opts);
    for (const k of SLOTS) if (k in v) slot[k] = v[k];
    const params = new Set((o.parametros || []).map((p) => p.id));
    const words = new Set(Object.keys(o.temas?.[0]?.valores || {}).filter((k) => !SLOTS.has(k)));
    const dep = { numeros: new Set(), controles: new Set(), tema: new Set() };
    for (const [sid, val] of Object.entries(t.plantilla)) {
      const raw = Array.isArray(val) ? val.join(" ") : String(val);
      if (raw.includes("{controles}")) dep.controles.add(sid);
      if (raw.includes("{tema}")) dep.tema.add(sid);
      const text = raw.replace(RE, (m, name) => (name in slot ? slot[name] : m));
      for (const [, name] of text.matchAll(RE)) {
        if (params.has(name)) dep.numeros.add(sid);
        if (words.has(name) && sid !== "estilo") dep.tema.add(sid);
      }
    }
    return dep;
  }

  // Secciones escritas a mano: no son las que arman las opciones elegidas. Estilo no cuenta (también
  // la escribe el editor de diseño) ni Tema con el tema propio (la escribe el usuario).
  function manual(t, opts, current) {
    const expected = render(t, opts), out = new Set();
    for (const sid of Object.keys(t.plantilla)) {
      if (sid === "estilo" || (sid === "tema" && opts.tema === OWN)) continue;
      if (squash(current[sid]) !== squash(expected[sid])) out.add(sid);
    }
    return out;
  }

  function readSaved() {
    try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { saved = {}; }
    if (typeof saved !== "object" || Array.isArray(saved)) saved = {};
  }
  function writeSaved() {
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* solo esta sesión */ }
  }
  const current = (t) => normalize(t, saved[t.id]);

  // Cambia las opciones y reescribe las secciones que dependen de ellas, salvo las escritas a mano.
  function choose(change) {
    const t = tipo, old = current(t), next = normalize(t, { ...old, ...change });
    const now = host.values();
    const skip = manual(t, old, now);
    const before = render(t, old), after = render(t, next);
    const out = { ...now };
    for (const sid of Object.keys(t.plantilla)) {
      if (skip.has(sid)) continue;
      if (sid === "estilo" && squash(now.estilo) !== squash(before.estilo)) continue;  // diseño o a mano
      if (sid === "tema" && next.tema === OWN) continue;  // el usuario edita su tema desde el que había
      out[sid] = after[sid];
    }
    saved[t.id] = next;
    writeSaved();
    host.setValues(out);
    paint();
    if (next.tema === OWN && old.tema !== OWN) ui.own?.focus();
  }

  // «Volver a las opciones»: todas las secciones como las arman las opciones (menos Estilo y el tema propio).
  function restore() {
    const t = tipo, opts = current(t), after = render(t, opts), now = host.values(), out = { ...now };
    for (const sid of Object.keys(t.plantilla)) {
      if (sid === "estilo" || (sid === "tema" && opts.tema === OWN)) continue;
      out[sid] = after[sid];
    }
    host.setValues(out);
    paint();
  }

  // ── interfaz ──────────────────────────────────────────────────────
  function segment(label, list, key, title) {
    const row = h("div", "q-row");
    const name = h("div", "q-label");
    name.append(h("span", "q-name", label));
    const badge = h("span", "q-badge", "personalizado");
    badge.hidden = true;
    badge.title = title;
    name.append(badge);
    const seg = h("div", "seg");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", label);
    for (const [id, text] of list) {
      const b = h("button", null, text);
      b.type = "button";
      b.dataset.val = id;
      b.addEventListener("click", () => choose({ [key]: id }));
      seg.append(b);
    }
    row.append(name, seg);
    return { row, seg, badge };
  }

  function build() {
    const t = tipo, o = t.opciones;
    root.textContent = "";
    const head = h("div", "q-head");
    head.append(h("span", "q-lead", "Elige y crea: las opciones escriben las secciones del prompt."), h("span", "grow"));
    const full = h("button", "linkish", "Ver o editar el prompt completo");
    full.type = "button";
    full.addEventListener("click", () => host.showFull());
    head.append(full);
    root.append(head);

    ui.themes = null;
    if (o.temas?.length) {
      const block = h("section", "q-block");
      const label = h("div", "q-label");
      label.append(h("span", "q-name", "Tema"));
      ui.themeBadge = h("span", "q-badge", "personalizado");
      ui.themeBadge.title = "Escribiste a mano una sección que usa las palabras del tema: el tema ya no la cambia.";
      ui.themeBadge.hidden = true;
      label.append(ui.themeBadge);
      const cards = h("div", "q-themes");
      for (const th of [...o.temas, { id: OWN, nombre: "Propio", resumen: "escribe tu tema con tus palabras" }]) {
        const b = h("button", "q-theme");
        b.type = "button";
        b.dataset.tema = th.id;
        b.append(h("span", "tn", th.nombre), h("span", "td", th.resumen || ""));
        b.addEventListener("click", () => choose({ tema: th.id }));
        cards.append(b);
      }
      ui.ownBox = h("div", "q-own");
      ui.own = h("textarea", "sfield");
      ui.own.rows = 2;
      ui.own.placeholder = "p. ej. un pez linterna recorre una cueva submarina y recoge burbujas mientras lo persiguen 3 cangrejos";
      ui.own.setAttribute("aria-label", "Tu tema");
      ui.own.addEventListener("input", () => host.setValues({ ...host.values(), tema: ui.own.value }));
      ui.ownBox.append(h("div", "q-note", "Tu tema va tal cual a la sección Tema. Las reglas siguen usando las palabras del primer tema; el planner las adapta. Sin nombres de juegos, personajes ni marcas."), ui.own);
      block.append(label, cards, ui.ownBox);
      root.append(block);
      ui.themes = cards;
    }

    const opts = h("section", "q-block q-opts");
    const numTitle = "Escribiste a mano una sección con estos números: la opción ya no la cambia.";
    ui.level = segment("Dificultad", LEVELS, "dificultad", numTitle);
    ui.pace = segment("Ritmo", PACES, "ritmo", numTitle);
    ui.controls = segment("Controles", (o.controles || []).map((c) => [c.id, c.nombre]), "controles",
      "Escribiste a mano la sección Controles: la opción ya no la cambia.");
    opts.append(ui.level.row, ui.pace.row, ui.controls.row);
    ui.numbers = h("div", "q-numbers");
    ui.manual = h("div", "q-manual");
    opts.append(ui.numbers, ui.manual);
    root.append(opts);
  }

  function paint() {
    const t = tipo;
    if (!t || !root || root.hidden) return;
    const o = t.opciones, opts = current(t), now = host.values();
    const man = manual(t, opts, now), dep = dependencies(t, opts);
    const touched = (set) => [...set].some((sid) => man.has(sid));
    const mark = (seg, val) => { for (const b of seg.children) b.setAttribute("aria-pressed", String(b.dataset.val === val)); };
    mark(ui.level.seg, opts.dificultad);
    mark(ui.pace.seg, opts.ritmo);
    mark(ui.controls.seg, opts.controles);
    ui.level.badge.hidden = ui.pace.badge.hidden = !touched(dep.numeros);
    ui.controls.badge.hidden = !touched(dep.controles);
    ui.controls.row.hidden = (o.controles || []).length < 2;
    if (ui.themes) {
      for (const b of ui.themes.children) b.setAttribute("aria-pressed", String(b.dataset.tema === opts.tema));
      ui.ownBox.hidden = opts.tema !== OWN;
      if (opts.tema === OWN && document.activeElement !== ui.own) ui.own.value = now.tema || "";
      ui.themeBadge.hidden = !touched(dep.tema);
    }
    const v = values(t, opts);
    ui.numbers.textContent = "";
    ui.numbers.append(h("span", "q-nlabel", "con estas opciones: "));
    (o.parametros || []).forEach((p, i) => {
      if (i) ui.numbers.append(document.createTextNode(" · "));
      const unit = p.unidad ? (p.unidad === "%" ? " %" : ` ${p.unidad}`) : "";
      ui.numbers.append(document.createTextNode(`${p.nombre} `), h("b", null, `${v[p.id]}${unit}`));
    });
    ui.manual.textContent = "";
    if (man.size) {
      const names = [...man].map((sid) => host.label(sid)).join(", ");
      ui.manual.append(h("span", null, `Escribiste a mano: ${names}. Las opciones ya no cambian esas secciones. `));
      const back = h("button", "linkish", "↺ volver a las opciones");
      back.type = "button";
      back.title = "Reescribe esas secciones con las opciones elegidas (Estilo no cambia)";
      back.addEventListener("click", restore);
      ui.manual.append(back);
    }
    ui.manual.hidden = !man.size;
  }

  return {
    init(hooks) {
      host = hooks;
      root = document.getElementById("quick");
      readSaved();
    },
    available: (t) => has(tipoOf(t)),
    show(t) {
      if (!root || !has(t)) return;
      const rebuild = tipo?.id !== t.id || !root.childElementCount;
      tipo = t;
      root.hidden = false;
      if (rebuild) build();
      paint();
    },
    hide() { if (root) root.hidden = true; },
    refresh: () => paint(),
    reset(id) { delete saved[id]; writeSaved(); },
    // Lo que va con la corrida. El servidor vuelve a calcular qué secciones están escritas a mano.
    choice(id) {
      const t = tipoOf(id);
      if (!has(t)) return null;
      const opts = current(t);
      return { ...opts, personalizado: [...manual(t, opts, host.values())] };
    },
    // Las figuras del tema elegido, para la vista previa del diseño ({} con el primer tema o el propio).
    figuras(id) {
      const t = tipoOf(id);
      if (!has(t)) return {};
      const tema = current(t).tema;
      return (t.opciones.temas || []).find((th) => th.id === tema)?.figuras || {};
    },
    // El texto de Estilo que traen las opciones (el del tema), para el editor de diseño.
    estilo(id) {
      const t = tipoOf(id);
      return has(t) ? render(t, current(t)).estilo ?? null : null;
    },
    // Los criterios de la plantilla con los números de las opciones elegidas (para la ficha).
    criterios(id) {
      const t = tipoOf(id);
      if (!t?.criterios) return [];
      const v = has(t) ? values(t, current(t)) : {};
      return t.criterios.map((c) => ({ ...c, texto: fill(c.texto, v) }));
    },
    // Para las pruebas: el prompt completo de una plantilla con unas opciones.
    prompt(id, opts) {
      const t = tipoOf(id);
      return has(t) ? host.serialize(render(t, normalize(t, opts))) : "";
    },
  };
})();
