"use strict";

// Selector «Método de desarrollo» (config/metodos.json, app/metodos.py): cómo trabaja la unidad en cada juego.
// Cada método es una combinación de 6 interruptores (planner, jueces, retroalimentación, ediciones, base y
// biblioteca de arreglos) y 4 mejoras opcionales (cascada, versiones en paralelo, notas en paralelo y veredicto de los
// jueces), apagadas salvo en «Investigación completa». «base: esqueleto» solo vale en Crea un clásico; en Libertad creativa siempre es desde cero. Se elige con
// una tarjeta por método, con su línea de explicación; los interruptores están en «avanzado» y, si se mueve
// alguno, el método pasa a «Personalizado». La elección se guarda en el navegador.
// Usa h() y readJSON()/writeJSON() de app.js.
window.Metodo = (() => {
  const KEY = "unidades.metodo";
  const SWITCHES = ["planner", "jueces", "retroalimentacion", "ediciones", "base", "biblioteca",
    "cascada", "versiones_paralelas", "notas_en_paralelo", "veredicto_jueces", "criterios_generales"];
  // Las mejoras opcionales: en la firma solo se nombran cuando están encendidas.
  const OPTIONAL = ["cascada", "versiones_paralelas", "notas_en_paralelo", "veredicto_jueces", "criterios_generales"];
  const COMPLETO = { planner: "si", jueces: "cada_vuelta", retroalimentacion: "completa", ediciones: "archivo_completo",
    base: "desde_cero", biblioteca: "no", cascada: "no", versiones_paralelas: "1", notas_en_paralelo: "no",
    veredicto_jueces: "unico", criterios_generales: "no", solo_reviewer: false };
  let cfg = { por_defecto: "completo", metodos: [], interruptores: {} };
  let hooks = { mode: () => "libre", onChange: () => {} };
  let choice = { id: "completo" };  // {id} o, en el personalizado, {id, planner, jueces, …, solo_reviewer}

  const defs = () => cfg.metodos || [];
  const def = (id) => defs().find((m) => m.id === id) || null;
  const custom = () => defs().find((m) => m.personalizado) || null;
  const pick = (value, mode) => (value && typeof value === "object" ? value[mode === "clasico" ? "clasico" : "libre"] : value);

  // El método con sus interruptores ya decididos para el modo, como app/metodos.py → resolve.
  function resolve(raw, mode) {
    raw = typeof raw === "string" ? { id: raw } : raw || {};
    const base = def(raw.id) || def(cfg.por_defecto) || { id: "completo", nombre: "Completo", ...COMPLETO };
    const out = { id: base.id, nombre: base.nombre };
    for (const key of SWITCHES) {
      const allowed = Object.keys(cfg.interruptores?.[key]?.valores || {});
      const value = base.personalizado && raw[key] != null ? String(raw[key]) : undefined;
      const own = pick(base[key], mode);
      out[key] = allowed.includes(value) ? value : (own != null ? String(own) : COMPLETO[key]);
    }
    if (mode !== "clasico") out.base = "desde_cero";  // sin plantilla no hay esqueleto
    else out.criterios_generales = "no";  // en Crea un clásico ya están los criterios de la plantilla
    const solo = base.personalizado && "solo_reviewer" in raw ? raw.solo_reviewer : base.solo_reviewer;
    out.solo_reviewer = !!solo && out.jueces === "al_final";
    if (out.jueces !== "al_final") out.veredicto_jueces = "unico";  // solo vale con jueces al final
    return out;
  }

  // Lo de una corrida guardada (metrics.json); las anteriores a los métodos, «Completo».
  function ofRun(m) {
    return m?.metodo?.id ? m.metodo : { id: "completo", nombre: "Completo", ...COMPLETO };
  }

  const testerModel = (method) => (method?.jueces || "cada_vuelta") === "cada_vuelta";
  const gatesJudge = (method) => {
    const j = method?.jueces || "cada_vuelta";
    return j === "cada_vuelta" || (j === "al_final" && !method.solo_reviewer);
  };

  // ¿El rol trabaja con este método? Como app/metodos.py → participates. `role`: lo de /api/config.
  function participates(method, id, role) {
    if (!method) return true;
    if (id === "planner") return method.planner === "si";
    if (id === "reviewer") return method.jueces !== "ninguno";
    if (role?.extra) {
      if (role.kind === "gate") return gatesJudge(method);
      return !(role.after === "reviewer" && method.jueces === "ninguno");
    }
    return true;
  }

  const SHORT = {
    planner: { si: "planner", no: "sin planner" },
    jueces: { cada_vuelta: "jueces en cada vuelta", al_final: "jueces al final", ninguno: "sin jueces" },
    retroalimentacion: { completa: "retro completa", precisa: "retro precisa" },
    ediciones: { archivo_completo: "archivo completo", parches: "parches" },
    base: { desde_cero: "desde cero", esqueleto: "esqueleto" },
    biblioteca: { no: "sin biblioteca", si: "biblioteca de arreglos" },
    cascada: { no: "sin cascada", si: "cascada" },
    versiones_paralelas: { 1: "1 versión", 2: "2 versiones en paralelo", 3: "3 versiones en paralelo" },
    notas_en_paralelo: { no: "notas antes", si: "notas en paralelo" },
    veredicto_jueces: { unico: "veredicto único", una_vuelta_mas: "una vuelta más tras el juez" },
    criterios_generales: { no: "sin criterios generales", si: "criterios generales" },
  };
  function signature(method) {
    return SWITCHES.filter((k) => !OPTIONAL.includes(k) || String(method[k] ?? COMPLETO[k]) !== COMPLETO[k])
      .map((k) => (SHORT[k][method[k] ?? COMPLETO[k]] || method[k])
        + (k === "jueces" && method.solo_reviewer ? " (solo reviewer)" : "")).join(" · ");
  }
  function label(method) {
    return method.id === custom()?.id ? `Personalizado (${signature(method)})` : method.nombre || method.id;
  }

  function current() { return resolve(choice, hooks.mode()); }

  // Lo que va en POST /api/runs y /api/estimar.
  function payload() {
    const base = def(choice.id);
    if (!base?.personalizado) return { id: choice.id };
    const m = current();
    // base va como se eligió (en Libertad creativa el servidor la deja en desde cero).
    const raw = choice.base && Object.keys(cfg.interruptores?.base?.valores || {}).includes(choice.base) ? choice.base : m.base;
    // Criterios generales solo valen en Libertad creativa: se mandan como se eligieron (el servidor decide por modo).
    const generales = choice.criterios_generales === "si" ? "si" : m.criterios_generales;
    return { id: m.id, planner: m.planner, jueces: m.jueces, retroalimentacion: m.retroalimentacion,
      ediciones: m.ediciones, base: raw, biblioteca: m.biblioteca, cascada: m.cascada,
      versiones_paralelas: m.versiones_paralelas, notas_en_paralelo: m.notas_en_paralelo,
      veredicto_jueces: m.veredicto_jueces, criterios_generales: generales, solo_reviewer: m.solo_reviewer };
  }

  function save() { writeJSON(KEY, choice); }

  function render() {
    const box = document.getElementById("metodo-cards");
    const sw = document.getElementById("metodo-switches");
    if (!box || !sw) return;
    box.textContent = "";
    const now = current();
    for (const m of defs()) {
      const card = h("label", "metodo-card");
      const input = h("input");
      input.type = "radio";
      input.name = "metodo";
      input.value = m.id;
      input.checked = m.id === choice.id;
      input.addEventListener("change", () => select(m.id));
      card.append(input, h("span", "mname", m.nombre), h("span", "mdesc", m.descripcion || ""));
      card.title = m.personalizado ? "Mueve los interruptores en «avanzado»." : signature(resolve(m.id, hooks.mode()));
      box.append(card);
    }
    sw.textContent = "";
    for (const key of SWITCHES) {
      const info = cfg.interruptores?.[key] || { etiqueta: key, valores: {} };
      const field = h("label", "field");
      field.append(document.createTextNode(info.etiqueta));
      const sel = h("select");
      sel.dataset.switch = key;
      for (const [value, text] of Object.entries(info.valores || {})) {
        sel.append(new Option(text, value));
        // Con jueces al final, también «solo el reviewer» (como el método «Developer + juez final»).
        if (key === "jueces" && value === "al_final") sel.append(new Option(`${text} · solo el reviewer`, "al_final+solo"));
      }
      sel.value = key === "jueces" && now.solo_reviewer ? "al_final+solo" : now[key];
      sel.title = info.ayuda || "";
      if (key === "base" && hooks.mode() !== "clasico") {
        // En Libertad creativa no hay plantilla ni esqueleto: se ve, pero no se mueve.
        sel.disabled = true;
        sel.title = "Solo en Crea un clásico: en Libertad creativa el developer siempre escribe desde cero.";
      }
      if (key === "criterios_generales" && hooks.mode() === "clasico") {
        sel.disabled = true;
        sel.title = "Solo en Libertad creativa: en Crea un clásico ya están los criterios de la plantilla.";
      }
      if (key === "veredicto_jueces" && now.jueces !== "al_final") {
        sel.disabled = true;
        sel.title = "Solo con jueces al final.";
      }
      if (key === "cascada" && cfg.cascada?.modelo_barato) {
        sel.title += ` Modelo barato: ${cfg.cascada.modelo_barato} (config/metodos.json → cascada).`;
      }
      if (OPTIONAL.includes(key)) field.classList.add("optional");
      sel.addEventListener("change", onSwitch);
      field.title = info.ayuda || "";
      field.append(sel);
      sw.append(field);
    }
    const firma = document.getElementById("metodo-firma");
    if (firma) firma.textContent = `${now.nombre}: ${signature(now)}`;
  }

  function select(id) {
    const base = def(id);
    if (!base) return;
    // Al pasar al personalizado se parte de los interruptores que se veían.
    choice = base.personalizado ? { ...current(), id } : { id };
    save();
    render();
    hooks.onChange();
  }

  function onSwitch() {
    const values = {};
    // La base no se mueve en Libertad creativa: se conserva la que tenía el método para Crea un clásico.
    const prevBase = choice.base ?? pick(def(choice.id)?.base, "clasico") ?? "desde_cero";
    const prevGen = choice.criterios_generales ?? pick(def(choice.id)?.criterios_generales, "libre") ?? "no";
    for (const sel of document.querySelectorAll("#metodo-switches select")) {
      const k = sel.dataset.switch;
      values[k] = sel.disabled && k === "base" ? prevBase : sel.disabled && k === "criterios_generales" ? prevGen : sel.value;
    }
    if (values.jueces !== "al_final" && values.jueces !== "al_final+solo") values.veredicto_jueces = "unico";
    const solo = values.jueces === "al_final+solo";
    if (solo) values.jueces = "al_final";
    choice = { id: custom()?.id || "personalizado", ...values, solo_reviewer: solo };
    save();
    render();
    hooks.onChange();
  }

  function init(data, options) {
    cfg = data && Array.isArray(data.metodos) && data.metodos.length ? data : cfg;
    hooks = { ...hooks, ...options };
    const saved = readJSON(KEY, null);
    choice = saved && def(saved.id) ? saved : { id: cfg.por_defecto || "completo" };
    render();
  }

  // Al cambiar de modo, «Eficiente» cambia de planner: se vuelve a pintar.
  function refresh() { render(); }

  // Jueces débiles (config/metodos.json → jueces_debiles): el aviso si el modelo está en la lista; si no, "".
  function weakJudge(modelId) {
    const weak = cfg.jueces_debiles || {};
    const hit = (weak.modelos || []).some((p) => new RegExp(
      "^" + p.split("*").map((x) => x.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*") + "$").test(modelId || ""));
    return hit ? weak.aviso || "" : "";
  }

  return { init, refresh, current, payload, resolve, ofRun, participates, testerModel, signature, label, weakJudge };
})();
