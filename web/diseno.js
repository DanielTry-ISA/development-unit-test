"use strict";
// Diseño visual de «Crea un clásico» (config/diseno.json → /api/diseno).
// Ajustes de alto nivel (época arcade, paleta de 7 colores con papeles fijos, dibujo, fondo,
// pantalla, efectos, HUD y letras) que se escriben en la sección Estilo del prompt. La vista
// previa dibuja una escena aproximada del tipo con las mismas reglas que se le piden al juego, y
// los chequeos revisan la paleta con reglas de diseño arcade (contraste, color propio del jugador,
// daltonismo, fondo apagado) y avisan si la combinación se parece a un clásico concreto.
// app.js le pasa funciones para leer y escribir el prompt (init → host).
window.Diseno = (() => {
  const KEY = "unidades.diseno";
  const ROLES = ["fondo", "escenario", "jugador", "enemigo", "premio", "acento", "hud"];
  const TAU = Math.PI * 2;
  let D = null;        // datos de /api/diseno
  let host = null;     // funciones de app.js
  let root = null;     // contenedor #studio
  let tipo = null;     // tipo del catálogo que se está diseñando
  let prof = null;     // su perfil en config/diseno.json (o el genérico)
  let d = null;        // diseño en edición
  let saved = {};      // diseños guardados por tipo
  let raf = 0;
  let last = 0;
  let t0 = 0;
  const ui = {};
  const cache = new Map();
  const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  // ── color ─────────────────────────────────────────────────────────
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const hexRgb = (hex) => {
    const n = parseInt(String(hex).slice(1, 7), 16) || 0;
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  };
  const rgbHex = (r, g, b) => "#" + [r, g, b].map((v) => clamp(Math.round(v), 0, 255).toString(16).padStart(2, "0")).join("");
  function rgbHsl([r, g, b]) {
    r /= 255; g /= 255; b /= 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
    if (max === min) return [0, 0, l];
    const dd = max - min;
    const s = l > 0.5 ? dd / (2 - max - min) : dd / (max + min);
    let h = max === r ? (g - b) / dd + (g < b ? 6 : 0) : max === g ? (b - r) / dd + 2 : (r - g) / dd + 4;
    return [h * 60, s, l];
  }
  function hslHex(h, s, l) {
    h = ((h % 360) + 360) % 360 / 360;
    if (!s) return rgbHex(l * 255, l * 255, l * 255);
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    const f = (t) => {
      t = (t + 1) % 1;
      return t < 1 / 6 ? p + (q - p) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p;
    };
    return rgbHex(f(h + 1 / 3) * 255, f(h) * 255, f(h - 1 / 3) * 255);
  }
  const hsl = (hex) => rgbHsl(hexRgb(hex));
  const shade = (hex, dl) => { const [h, s, l] = hsl(hex); return hslHex(h, s, clamp(l + dl, 0, 1)); };
  const rotate = (hex, deg) => { const [h, s, l] = hsl(hex); return hslHex(h + deg, s, l); };
  const mix = (a, b, t) => { const x = hexRgb(a), y = hexRgb(b); return rgbHex(...x.map((v, i) => v + (y[i] - v) * t)); };
  const lin = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  const lum = (hex) => { const [r, g, b] = hexRgb(hex).map(lin); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const dist = (a, b) => { const x = hexRgb(a), y = hexRgb(b); return Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]); };
  // Daltonismo rojo-verde (Machado y otros, 2009, severidad 1), en RGB lineal.
  const CVD = [
    [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],  // deuteranopía
    [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],  // protanopía
  ];
  const unlin = (v) => 255 * (v <= 0.0031308 ? v * 12.92 : 1.055 * clamp(v, 0, 1) ** (1 / 2.4) - 0.055);
  function simulate(hex, m) {
    const c = hexRgb(hex).map(lin);
    return rgbHex(...m.map((row) => unlin(clamp(row[0] * c[0] + row[1] * c[1] + row[2] * c[2], 0, 1))));
  }
  const cvdDist = (a, b) => Math.min(dist(a, b), ...CVD.map((m) => dist(simulate(a, m), simulate(b, m))));
  function colorClass(hex) {
    const [h, s, l] = hsl(hex);
    if (l < 0.1) return "negro";
    if (l > 0.92) return "blanco";
    if (s < 0.18) return "gris";
    if (h < 15 || h >= 345) return "rojo";
    if (h < 40) return "naranja";
    if (h < 70) return "amarillo";
    if (h < 165) return "verde";
    if (h < 195) return "cian";
    if (h < 255) return "azul";
    if (h < 290) return "violeta";
    return "rosa";
  }
  const fmt = (n) => n.toFixed(1).replace(".", ",");
  const squash = (text) => (text || "").split(/\s+/).join(" ").trim();
  const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

  // ── datos ─────────────────────────────────────────────────────────
  const epoch = (id) => D.epocas.find((e) => e.id === id) || D.epocas.find((e) => e.id === "8bit");
  const palette = (id) => D.paletas.find((p) => p.id === id) || null;
  const option = (id) => D.opciones.find((o) => o.id === id);
  const value = (opt, id) => option(opt)?.valores.find((v) => v.id === String(id)) || option(opt)?.valores[0];
  const roleLabel = (r, p = prof) => p?.roles?.[r] || D.roles.find((x) => x.id === r)?.etiqueta || r;
  const profileOf = (id) => D.tipos[id] || { ...D.generico, id };
  // Paletas que una época trae por defecto: al salir de esa época se vuelve a la del tipo.
  const eraPalettes = () => new Set(D.epocas.map((e) => e.por_defecto.paleta).filter(Boolean));

  function h(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  function defaults(p) {
    const e = epoch(p.epoca);
    const pal = palette(p.paleta) || palette("gabinete");
    return normalize({
      epoca: e.id, paleta: pal.id, colores: { ...pal.colores }, dibujo: e.por_defecto.dibujo,
      pixel: e.por_defecto.pixel, fondo: p.fondo, pantalla: e.por_defecto.pantalla, efectos: p.efectos,
      hud: p.hud, letras: e.por_defecto.letras,
    }, p);
  }

  // Deja el diseño en valores válidos para su época (lo guardado puede venir de otra versión).
  function normalize(x, p) {
    const e = epoch(x?.epoca);
    const out = { ...(x || {}) };
    out.epoca = e.id;
    const pal = palette(out.paleta);
    const colors = {};
    for (const r of ROLES) {
      const c = out.colores?.[r];
      colors[r] = /^#[0-9a-f]{6}$/i.test(c || "") ? c.toLowerCase() : (pal || palette(p?.paleta) || palette("gabinete")).colores[r];
    }
    out.colores = colors;
    if (!pal) out.paleta = "propia";
    if (!e.dibujos.includes(out.dibujo)) out.dibujo = e.por_defecto.dibujo;
    if (!["2", "3", "4"].includes(String(out.pixel))) out.pixel = e.por_defecto.pixel;
    out.pixel = Number(out.pixel);
    if (!e.fondos.includes(out.fondo)) out.fondo = e.fondos.includes(p?.fondo) ? p.fondo : e.fondos[0];
    for (const k of ["pantalla", "efectos", "hud", "letras"]) {
      if (!option(k).valores.some((v) => v.id === out[k])) out[k] = k === "pantalla" ? e.por_defecto.pantalla
        : k === "letras" ? e.por_defecto.letras : p?.[k] || option(k).valores[0].id;
    }
    return out;
  }

  function designFor(id) {
    const p = profileOf(id);
    return saved[id] ? normalize(saved[id], p) : defaults(p);
  }

  function readSaved() {
    try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { saved = {}; }
    if (typeof saved !== "object" || Array.isArray(saved)) saved = {};
  }
  function writeSaved() {
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* solo esta sesión */ }
  }

  // ── texto para la sección Estilo ──────────────────────────────────
  // Franjas en % de la altura, de arriba hacia abajo: «0–14 % #ffe14d».
  function bandsText(x, p) {
    return (p.celofan || []).map(([a, b, r]) => `${Math.round(a * 100)}–${Math.round(b * 100)} % ${x.colores[r]}`).join(", ");
  }

  function paletteText(x, p) {
    return ROLES.map((r) => {
      const v = p.variantes?.[r];
      const extra = v && v.n > 1 ? ` (+${v.n - 1} tonos, ${v.nota || "girando el matiz"})` : "";
      return `${roleLabel(r, p)} ${x.colores[r]}${extra}`;
    }).join(", ");
  }

  function textFor(x, p = prof) {
    const e = epoch(x.epoca);
    const txt = (opt) => (value(opt, x[opt])?.texto || "").replaceAll("{pixel}", String(x.pixel));
    const lines = [`${e.texto.replace("{franjas}", bandsText(x, p))}; ${txt("dibujo")}.`];
    lines.push(x.epoca === "mono"
      ? "- Colores: fondo #000000, figuras y textos #ffffff; el color lo ponen las franjas."
      : `- Paleta (hex; los tonos extra salen de estos): ${paletteText(x, p)}.`);
    const pant = txt("pantalla");
    lines.push(`- Fondo ${txt("fondo")}${pant ? `; pantalla con ${pant}` : ""}.`);
    lines.push(`- Efectos ${txt("efectos")}.`);
    lines.push(`- HUD ${txt("hud")}; ${txt("letras")}.`);
    if (p.reglas?.length) lines.push(`- Del tipo: ${p.reglas.join(" ")}`);
    if (D.texto_reglas_generales) lines.push(`- Reglas arcade: ${D.texto_reglas_generales}.`);
    return lines.join("\n");
  }

  // ── parecidos con un clásico concreto ─────────────────────────────
  // Se cumplen si se cumplen todas sus condiciones: época, familias de color y palabras de lo que
  // escribió el usuario. La sección Estilo no cuenta si la armó este editor: sus reglas nombran justo
  // lo que hay que evitar («nada de fantasmas»). Misma lógica que app/diseno.py → parecidos, que los
  // recalcula al crear la corrida.
  const wordKey = (text) => ` ${(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, " ").trim()} `;
  const isDesignRule = (rule) => !!(rule.epoca || rule.colores);
  function userText(values, skipEstilo) {
    return Object.entries(values || {}).filter(([k]) => !(skipEstilo && k === "estilo"))
      .map(([, v]) => (Array.isArray(v) ? v.join("\n") : String(v || ""))).join("\n");
  }
  function matches(rule, x, values, skipEstilo = true) {
    if (rule.epoca && rule.epoca !== x?.epoca) return false;
    if (rule.colores && (!x || x.epoca === "mono"
      || !Object.entries(rule.colores).every(([r, cls]) => colorClass(x.colores[r]) === cls))) return false;
    if (rule.texto) {
      const hay = wordKey(userText(values, skipEstilo));
      if (!rule.texto.every((group) => group.some((w) => hay.includes(` ${w} `)))) return false;
    }
    return true;
  }
  const PUBLISH_NOTE = "Si lo dejas, el juego se puede jugar en privado, pero no publicar en la galería.";

  // Arreglo de un parecido de diseño: otra época que no dispare ninguno, o cambiar hasta 2 de los
  // colores señalados (el fondo, al final: tiene que seguir apagado).
  function lookalikeFix(rule, values) {
    if (rule.epoca) {
      const ids = D.epocas.map((e) => e.id), at = ids.indexOf(d.epoca);
      for (let i = 1; i < ids.length; i++) {
        const next = withEpoca(d, ids[(at + i) % ids.length]);
        if (!(prof.parecidos || []).some((r) => r.bloquea && isDesignRule(r) && matches(r, next, values))) {
          return { label: `cambia a la época «${epoch(next.epoca).nombre}»`, run: () => { d = next; }, keepPalette: true };
        }
      }
      return null;
    }
    const order = ["jugador", "escenario", "enemigo", "premio", "acento", "hud", "fondo"];
    const roles = Object.keys(rule.colores).sort((a, b) => order.indexOf(a) - order.indexOf(b)).slice(0, 2);
    return {
      label: `cambia ${roles.map((r) => roleLabel(r)).join(" y ")}`,
      run: () => { for (const r of roles) d.colores[r] = recolor(r, rule.colores[r]); },
    };
  }

  // Un color de otra familia que siga cumpliendo las reglas arcade de su papel.
  function recolor(role, avoid) {
    const c = d.colores, q = D.chequeos, base = c[role];
    const ok = (hex) => {
      if (colorClass(hex) === avoid) return false;
      if (role === "fondo") return hsl(hex)[2] <= 0.3;
      if (contrast(hex, c.fondo) < (role === "hud" ? q.contraste_texto : q.contraste_figura)) return false;
      if (role === "jugador") return Math.min(dist(hex, c.enemigo), dist(hex, c.premio)) >= q.distancia_jugador;
      return true;
    };
    const [hh, s, l] = hsl(base);
    const tries = [];
    for (const deg of [40, -40, 80, -80, 120, -120, 160, -160]) tries.push(rotate(base, deg));
    // Los grises, el negro y el blanco no cambian de familia al girar el matiz: se les da color.
    const ls = role === "fondo" ? [0.12, 0.18] : [0.55, 0.65, 0.45];
    for (const deg of [0, 60, 120, 180, 240, 300]) for (const ll of ls) tries.push(hslHex(hh + deg, Math.max(s, 0.55), ll));
    for (const ll of [l + 0.15, l - 0.15]) tries.push(hslHex(hh, s, clamp(ll, 0, 1)));
    return tries.find(ok) || tries.find((hex) => colorClass(hex) !== avoid) || base;
  }

  function fixContrast(role, target) {
    const c = d.colores;
    const [hh, s, l] = hsl(c[role]);
    const up = lum(c.fondo) < 0.4;
    for (let i = 1; i <= 50; i++) {
      const next = hslHex(hh, s, clamp(l + (up ? 0.02 : -0.02) * i, 0, 1));
      if (contrast(next, c.fondo) >= target || i === 50) { c[role] = next; return; }
    }
  }

  function fixPlayer(q) {
    const c = d.colores;
    const ok = (hex) => Math.min(dist(hex, c.enemigo), dist(hex, c.premio)) >= q.distancia_jugador
      && contrast(hex, c.fondo) >= q.contraste_figura;
    for (const deg of [40, -40, 80, -80, 120, -120, 180]) {
      const next = rotate(c.jugador, deg);
      if (ok(next)) { c.jugador = next; return; }
    }
    c.jugador = lum(c.fondo) < 0.4 ? "#ffffff" : "#000000";
  }

  function fixConfusion(q) {
    const c = d.colores;
    const [hh, s, l] = hsl(c.premio);
    const up = lum(c.premio) >= lum(c.enemigo);
    for (let i = 1; i <= 30; i++) {
      const next = hslHex(hh, s, clamp(l + (up ? 0.025 : -0.025) * i, 0.12, 0.95));
      if (cvdDist(next, c.enemigo) >= q.distancia_daltonismo && contrast(next, c.fondo) >= q.contraste_figura) {
        c.premio = next;
        return;
      }
    }
    c.premio = rotate(c.premio, 120);
  }

  function checks(x) {
    const c = x.colores, q = D.chequeos, out = [];
    const add = (ok, title, detail, fix, kind) => out.push({ ok, title, detail, fix, kind });
    if (x.epoca === "mono") {
      add(true, "Contraste asegurado", "Todo es blanco sobre negro y el color lo ponen las franjas.");
    } else {
      const items = [
        ["jugador", q.contraste_figura, "El jugador resalta sobre el fondo"],
        ["enemigo", q.contraste_figura, `Se ven ${roleLabel("enemigo")}`],
        ["premio", q.contraste_figura, `Se ven ${roleLabel("premio")}`],
        ["acento", q.contraste_figura, `Se ven ${roleLabel("acento")}`],
        ["hud", q.contraste_texto, "Los textos se leen"],
      ];
      for (const [role, min, title] of items) {
        const r = contrast(c[role], c.fondo);
        add(r >= min, title, `${fmt(r)}:1 contra el fondo (mínimo ${fmt(min)}:1)`,
          r >= min ? null : () => fixContrast(role, min + 0.4));
      }
      const [fh, fs, fl] = hsl(c.fondo);
      const calm = fl <= 0.3 || (fs <= 0.35 && fl <= 0.55);
      add(calm, "El fondo no compite", calm ? "es oscuro o apagado" : "es claro y vivo: le roba la atención al jugador",
        calm ? null : () => { d.colores.fondo = hslHex(fh, Math.min(fs, 0.5), Math.min(fl, 0.16)); });
      const dj = Math.min(dist(c.jugador, c.enemigo), dist(c.jugador, c.premio));
      add(dj >= q.distancia_jugador, "El jugador tiene un color propio",
        dj >= q.distancia_jugador ? "no se confunde con peligros ni premios" : "se parece a los peligros o a los premios",
        dj >= q.distancia_jugador ? null : () => fixPlayer(q));
      const dp = cvdDist(c.enemigo, c.premio);
      add(dp >= q.distancia_daltonismo, "Peligros y premios no se confunden",
        dp >= q.distancia_daltonismo ? "tampoco con daltonismo rojo-verde"
          : "con daltonismo rojo-verde se ven casi iguales: cambia el brillo de uno y que la forma también los distinga",
        dp >= q.distancia_daltonismo ? null : () => fixConfusion(q));
      if (x.epoca === "vector" || x.epoca === "neo") {
        const dark = hsl(c.fondo)[2] <= (x.epoca === "vector" ? 0.06 : 0.12);
        add(dark, x.epoca === "vector" ? "Fondo negro" : "Fondo casi negro",
          dark ? "el brillo se luce sobre negro" : "el brillo solo se luce sobre negro",
          dark ? null : () => { d.colores.fondo = x.epoca === "vector" ? "#000000" : shade(c.fondo, -hsl(c.fondo)[2] + 0.06); });
      }
    }
    const values = host.textos?.() || {};
    for (const rule of (prof.parecidos || []).filter(isDesignRule)) {
      if (!matches(rule, x, values)) continue;
      const fix = lookalikeFix(rule, values);
      out.push({ ok: false, title: "Se parece a un clásico concreto", kind: rule.bloquea ? "ip" : "warn",
        detail: rule.bloquea ? `${rule.nota} ${PUBLISH_NOTE}` : rule.nota,
        fix: fix?.run || null, fixLabel: fix?.label, keepPalette: fix?.keepPalette });
    }
    return out;
  }

  // ── medidas del juego, leídas de las reglas del prompt ───────────
  function canvasSize() {
    const rules = (host.reglas() || []).join("\n");
    let m = /canvas\s+de\s+(\d{3,4})\s*[×x]\s*(\d{3,4})/i.exec(rules);
    if (m) return [clamp(+m[1], 160, 1600), clamp(+m[2], 160, 1600)];
    m = /(\d{1,2})\s*[×x]\s*(\d{1,2})\s+casillas\s+de\s+(\d{1,3})\s*px/i.exec(rules);
    if (m) return [clamp(+m[1] * +m[3], 160, 1600), clamp((+m[2] + 2) * +m[3], 160, 1600)];
    return prof.lienzo || [640, 480];
  }

  function gridSpec() {
    const rules = (host.reglas() || []).join("\n");
    let m = /(\d{1,2})\s*[×x]\s*(\d{1,2})\s+casillas\s+de\s+(\d{1,3})\s*px/i.exec(rules);
    if (m) return { cols: +m[1], rows: +m[2], cell: +m[3] };
    m = /(\d{1,2})\s+columnas\s*[×x]\s*(\d{1,2})\s+filas(?:\s+con\s+casillas\s+de\s+(\d{1,3})\s*px)?/i.exec(rules);
    if (m) return { cols: +m[1], rows: +m[2], cell: +m[3] || 0 };
    return null;
  }

  // ── lápiz: dibuja una figura con la técnica y la época elegidas ───
  function rng(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function makePen(g, x, glow) {
    const mono = x.epoca === "mono", vec = x.dibujo === "vector", forms = x.dibujo === "formas";
    const b16 = x.epoca === "16bit", neo = x.epoca === "neo";
    const glowOn = glow > 0 && (vec || neo);
    const used = new Set();
    const texts = [];
    const paint = (c) => {
      if (mono) c = lum(c) < 0.18 ? "#000000" : "#ffffff";
      used.add(c);
      return c;
    };
    const fillWith = (c) => {
      g.fillStyle = paint(c);
      g.shadowBlur = glowOn ? glow : 0;
      if (glowOn) g.shadowColor = c;
    };
    const strokeWith = (c, w) => {
      g.strokeStyle = paint(c);
      g.lineWidth = w;
      g.lineJoin = "round";
      g.lineCap = "round";
      g.shadowBlur = glowOn ? glow : 0;
      if (glowOn) g.shadowColor = c;
    };
    const outline = (c) => {
      if (!forms || neo) return;
      g.shadowBlur = 0;
      g.lineWidth = 2;
      g.strokeStyle = paint(shade(c, -0.32));
      g.stroke();
    };
    const P = {
      mono, vec, used, texts,
      // Color de un papel (o un hex), con una variante de tono si el tipo la define.
      c(role, i = 0) {
        let hex = x.colores[role] || role;
        if (i) {
          const v = prof.variantes?.[role];
          hex = rotate(hex, (v ? v.paso : 47) * (v ? i % v.n : i));
        }
        return hex;
      },
      mix: (a, b, t) => mix(P.c(a), P.c(b), t),
      sh: (a, dl) => shade(P.c(a), dl),
      raw(x0, y0, w, hh, c) {
        g.shadowBlur = 0;
        g.fillStyle = paint(P.c(c));
        g.fillRect(x0, y0, w, hh);
      },
      rect(x0, y0, w, hh, c, o = {}) {
        c = P.c(c);
        if (vec && !o.solid) {
          g.beginPath();
          g.rect(x0 + 1, y0 + 1, w - 2, hh - 2);
          strokeWith(c, 2);
          g.stroke();
          return;
        }
        fillWith(c);
        g.fillRect(x0, y0, w, hh);
        if (o.flat) return;
        if (b16 && w >= 8 && hh >= 6) {
          const e = Math.max(2, Math.round(Math.min(w, hh) * 0.16));
          g.shadowBlur = 0;
          g.fillStyle = paint(shade(c, 0.16));
          g.fillRect(x0, y0, w, e);
          g.fillRect(x0, y0, e, hh);
          g.fillStyle = paint(shade(c, -0.2));
          g.fillRect(x0, y0 + hh - e, w, e);
          g.fillRect(x0 + w - e, y0 + e, e, hh - e);
        }
        g.beginPath();
        g.rect(x0, y0, w, hh);
        outline(c);
      },
      circle(cx, cy, r, c, o = {}) {
        c = P.c(c);
        g.beginPath();
        g.arc(cx, cy, Math.max(0.5, r), 0, TAU);
        if (vec && !o.solid && r > 3) {
          strokeWith(c, 2);
          g.stroke();
          return;
        }
        fillWith(c);
        g.fill();
        if (o.flat) return;
        if (b16 && r >= 5) {
          g.shadowBlur = 0;
          g.fillStyle = paint(shade(c, 0.2));
          g.beginPath();
          g.arc(cx - r * 0.35, cy - r * 0.35, r * 0.32, 0, TAU);
          g.fill();
        }
        g.beginPath();
        g.arc(cx, cy, r, 0, TAU);
        outline(c);
      },
      poly(pts, c, o = {}) {
        c = P.c(c);
        g.beginPath();
        g.moveTo(pts[0], pts[1]);
        for (let i = 2; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]);
        g.closePath();
        if (vec && !o.solid) {
          strokeWith(c, 2);
          g.stroke();
          return;
        }
        fillWith(c);
        g.fill();
        if (!o.flat) outline(c);
      },
      line(x1, y1, x2, y2, c, w = 2) {
        strokeWith(P.c(c), w);
        g.beginPath();
        g.moveTo(x1, y1);
        g.lineTo(x2, y2);
        g.stroke();
      },
      ring(cx, cy, r, c, w = 2) {
        strokeWith(P.c(c), w);
        g.beginPath();
        g.arc(cx, cy, Math.max(0.5, r), 0, TAU);
        g.stroke();
      },
      dot(cx, cy, s, c) {
        fillWith(P.c(c));
        g.fillRect(cx - s / 2, cy - s / 2, s, s);
      },
      text(str, tx, ty, c, size, align = "left") {
        let col = P.c(c);
        if (mono) col = lum(col) < 0.18 ? "#000000" : "#ffffff";
        texts.push({ str: String(str), x: tx, y: ty, c: col, size, align });
      },
    };
    return P;
  }

  // ── piezas de la escena ───────────────────────────────────────────
  const S = {
    ship(p, x, y, s, c, ang = 0) {
      const pt = (dx, dy) => [x + dx * Math.cos(ang) - dy * Math.sin(ang), y + dx * Math.sin(ang) + dy * Math.cos(ang)];
      p.poly([...pt(0, -s), ...pt(s * 0.75, s * 0.8), ...pt(0, s * 0.4), ...pt(-s * 0.75, s * 0.8)], c);
    },
    // Medusa que late: la campana se ensancha y se encoge, y los tentáculos ondulan (ph continuo).
    jelly(p, x, y, s, c, ph = 0) {
      const k = 1 + Math.sin(ph) * 0.1, w = s * k, hh = s * (2 - k);
      p.poly([x - w, y, x - w * 0.7, y - hh * 0.7, x, y - hh, x + w * 0.7, y - hh * 0.7, x + w, y], c);
      for (let i = -1; i <= 1; i++) {
        const x0 = x + i * w * 0.6, sway = Math.sin(ph * 0.8 + i * 1.3) * s * 0.22;
        p.line(x0, y, x0 + sway, y + s * 0.45, c, Math.max(2, s * 0.16));
        p.line(x0 + sway, y + s * 0.45, x0 - sway * 0.6, y + s * 0.85, c, Math.max(2, s * 0.13));
      }
      p.dot(x - s * 0.35, y - hh * 0.4, Math.max(2, s * 0.2), p.c("fondo"));
      p.dot(x + s * 0.35, y - hh * 0.4, Math.max(2, s * 0.2), p.c("fondo"));
    },
    lighthouse(p, x, y, s, c) {
      p.poly([x - s * 0.7, y, x + s * 0.7, y, x + s * 0.42, y - s * 2, x - s * 0.42, y - s * 2], c);
      p.rect(x - s * 0.5, y - s * 1.25, s, s * 0.32, p.sh(c, -0.35), { flat: true });
      p.rect(x - s * 0.42, y - s * 2.5, s * 0.84, s * 0.5, "acento");
      p.poly([x - s * 0.58, y - s * 2.5, x + s * 0.58, y - s * 2.5, x, y - s * 3], c);
    },
    // Roca irregular con trozos que faltan (los impactos se la van comiendo).
    boulder(p, x, y, rx, ry, c, seed, chips = 0) {
      const R = rng(seed), pts = [], n = 11;
      for (let i = 0; i < n; i++) {
        const a = Math.PI + (i / (n - 1)) * Math.PI, rr = 0.78 + R() * 0.3;
        pts.push(x + Math.cos(a) * rx * rr, y + Math.sin(a) * ry * rr * 1.6);
      }
      pts.push(x + rx * 0.9, y + ry * 0.45, x - rx * 0.9, y + ry * 0.45);
      p.poly(pts, c);
      for (let i = 0; i < chips; i++) {
        p.circle(x + (R() - 0.5) * rx * 1.3, y - ry * (0.3 + R() * 0.9), ry * (0.2 + R() * 0.12), "fondo", { flat: true, solid: true });
      }
    },
    drop(p, x, y, r, c) {
      p.poly([x - r * 0.85, y - r * 0.2, x, y - r * 2.3, x + r * 0.85, y - r * 0.2], c, { flat: true });
      p.circle(x, y, r, c, { flat: true });
    },
    duck(p, x, y, s, c) {
      p.poly([x - s * 0.7, y - s * 0.05, x - s * 1.3, y - s * 0.45, x - s * 0.75, y + s * 0.35], c, { flat: true });
      p.circle(x, y + s * 0.15, s * 0.8, c);
      p.circle(x + s * 0.5, y - s * 0.65, s * 0.45, c);
      p.poly([x + s * 0.85, y - s * 0.78, x + s * 1.35, y - s * 0.6, x + s * 0.85, y - s * 0.45], p.sh("premio", -0.08), { flat: true });
      p.dot(x + s * 0.6, y - s * 0.75, Math.max(2, s * 0.18), p.c("fondo"));
    },
    paperBoat(p, x, y, w, c) {
      p.poly([x - w * 0.5, y - w * 0.12, x + w * 0.5, y - w * 0.12, x + w * 0.32, y + w * 0.14, x - w * 0.32, y + w * 0.14], c);
      p.poly([x - w * 0.2, y - w * 0.14, x + w * 0.05, y - w * 0.5, x + w * 0.22, y - w * 0.14], p.sh(c, -0.12), { flat: true });
    },
    swirl(p, x, y, r, c) {
      p.line(x - r, y, x - r * 0.3, y - r * 0.45, c, 2);
      p.line(x - r * 0.3, y - r * 0.45, x + r * 0.3, y - r * 0.15, c, 2);
      p.line(x + r * 0.3, y - r * 0.15, x + r, y + r * 0.1, c, 2);
    },
    acorn(p, x, y, s, c) {
      p.circle(x, y + s * 0.2, s * 0.75, c);
      p.rect(x - s * 0.8, y - s * 0.6, s * 1.6, s * 0.55, p.sh(c, -0.38), { flat: true });
      p.line(x, y - s * 0.6, x + s * 0.2, y - s * 1, p.sh(c, -0.38), 2);
    },
    rock(p, x, y, r, c, seed, rot = 0) {
      const R = rng(seed), pts = [];
      const n = 9;
      for (let i = 0; i < n; i++) {
        const a = rot + (i / n) * TAU, rr = r * (0.7 + R() * 0.35);
        pts.push(x + Math.cos(a) * rr, y + Math.sin(a) * rr);
      }
      p.poly(pts, c);
    },
    car(p, x, y, w, hh, c, vertical) {
      p.rect(x - w / 2, y - hh / 2, w, hh, c);
      const win = p.mix("fondo", "hud", 0.25);
      if (vertical) {
        p.rect(x - w * 0.32, y - hh * 0.28, w * 0.64, hh * 0.2, win, { flat: true });
        p.rect(x - w * 0.32, y + hh * 0.12, w * 0.64, hh * 0.14, win, { flat: true });
      } else {
        p.rect(x - w * 0.3, y - hh * 0.32, w * 0.24, hh * 0.64, win, { flat: true });
        p.rect(x + w * 0.08, y - hh * 0.32, w * 0.24, hh * 0.64, win, { flat: true });
      }
    },
    critter(p, x, y, s, c, tail) {
      if (tail) p.circle(x - s * 0.9, y - s * 0.6, s * 0.75, p.sh(c, -0.08));
      p.circle(x, y, s, c);
      p.circle(x - s * 0.62, y - s * 0.85, s * 0.38, c);
      p.circle(x + s * 0.62, y - s * 0.85, s * 0.38, c);
      p.dot(x + s * 0.35, y - s * 0.15, Math.max(2, s * 0.25), p.c("fondo"));
    },
    flyer(p, x, y, s, c, f, kind) {
      const w = f ? s * 1.1 : s * 0.7;
      if (kind === 1) {
        p.circle(x - w * 0.75, y - s * 0.1, s * 0.55, p.sh(c, 0.1));
        p.circle(x + w * 0.75, y - s * 0.1, s * 0.55, p.sh(c, 0.1));
      } else if (kind === 2) {
        p.poly([x, y - s * 0.2, x - w * 1.3, y - s * 0.9, x - w * 0.9, y + s * 0.1], p.sh(c, 0.1));
        p.poly([x, y - s * 0.2, x + w * 1.3, y - s * 0.9, x + w * 0.9, y + s * 0.1], p.sh(c, 0.1));
      } else {
        p.poly([x, y, x - w * 1.2, y - s * 0.6, x - w, y + s * 0.6], p.sh(c, 0.1));
        p.poly([x, y, x + w * 1.2, y - s * 0.6, x + w, y + s * 0.6], p.sh(c, 0.1));
      }
      p.circle(x, y, s * 0.55, c);
      p.dot(x - s * 0.2, y - s * 0.1, Math.max(2, s * 0.2), p.c("fondo"));
      p.dot(x + s * 0.2, y - s * 0.1, Math.max(2, s * 0.2), p.c("fondo"));
    },
    bug(p, x, y, s, c, f) {
      const wing = p.mix("hud", "fondo", 0.35);
      p.circle(x - s * 0.7, y - s * (f ? 0.5 : 0.2), s * 0.5, wing, { flat: true });
      p.circle(x + s * 0.7, y - s * (f ? 0.5 : 0.2), s * 0.5, wing, { flat: true });
      p.circle(x, y, s * 0.7, c);
      p.rect(x - s * 0.6, y - s * 0.12, s * 1.2, s * 0.24, p.sh("fondo", -0.05), { flat: true });
    },
    jar(p, x, y, s, c, mark) {
      p.rect(x + s * 0.12, y + s * 0.2, s * 0.76, s * 0.74, c);
      p.rect(x + s * 0.32, y + s * 0.04, s * 0.36, s * 0.2, p.sh(c, -0.15), { flat: true });
      const mc = p.sh(c, 0.32), cx = x + s / 2, cy = y + s * 0.58, r = s * 0.13;
      if (mark === 0) p.dot(cx, cy, r * 1.8, mc);
      else if (mark === 1) p.rect(cx - r * 1.4, cy - r * 0.45, r * 2.8, r * 0.9, mc, { flat: true });
      else if (mark === 2) p.poly([cx, cy - r * 1.5, cx + r * 1.4, cy + r, cx - r * 1.4, cy + r], mc, { flat: true });
      else if (mark === 3) { p.line(cx - r, cy - r, cx + r, cy + r, mc, 2); p.line(cx + r, cy - r, cx - r, cy + r, mc, 2); }
      else p.poly([cx, cy - r * 1.4, cx + r * 1.2, cy, cx, cy + r * 1.4, cx - r * 1.2, cy], mc, { flat: true });
    },
    gift(p, x, y, s, c) {
      p.rect(x - s / 2, y - s / 2, s, s, c);
      const rib = p.c("hud");
      p.rect(x - s * 0.1, y - s / 2, s * 0.2, s, rib, { flat: true });
      p.rect(x - s / 2, y - s * 0.1, s, s * 0.2, rib, { flat: true });
    },
    cross(p, x, y, r, c) {
      p.ring(x, y, r, c, 3);
      p.line(x - r * 1.5, y, x - r * 0.4, y, c, 2);
      p.line(x + r * 0.4, y, x + r * 1.5, y, c, 2);
      p.line(x, y - r * 1.5, x, y - r * 0.4, c, 2);
      p.line(x, y + r * 0.4, x, y + r * 1.5, c, 2);
    },
    star(p, x, y, r, c, rot = 0) {
      const pts = [];
      for (let i = 0; i < 10; i++) {
        const a = rot - Math.PI / 2 + (i / 10) * TAU, rr = i % 2 ? r * 0.45 : r;
        pts.push(x + Math.cos(a) * rr, y + Math.sin(a) * rr);
      }
      p.poly(pts, c);
    },
    urchin(p, x, y, r, c) {
      for (let i = 0; i < 8; i++) {
        const a = (i / 8) * TAU;
        p.line(x, y, x + Math.cos(a) * r * 1.6, y + Math.sin(a) * r * 1.6, c, 2);
      }
      p.circle(x, y, r, c);
    },
  };

  // ── figuras de los temas ──────────────────────────────────────────
  // config/clasicos.json → temas[].figuras: papel de la escena → forma. Todas con la misma firma: centro
  // (x, y), tamaño s (≈ radio), color c, tiempo t y, para las que llenan una casilla, ancho y alto.
  // Sin figuras (el primer tema o el propio), la escena dibuja las suyas de siempre.
  const ell = (p, x, y, rx, ry, c, o) => {
    const pts = [];
    for (let i = 0; i < 12; i++) pts.push(x + Math.cos((i / 12) * TAU) * rx, y + Math.sin((i / 12) * TAU) * ry);
    p.poly(pts, c, o);
  };
  const FIG = {
    semilla: (p, x, y, s, c) => p.poly([x, y - s * 1.3, x + s * 0.8, y, x, y + s * 1.1, x - s * 0.8, y], c),
    gota: (p, x, y, s, c) => S.drop(p, x, y + s * 0.4, s * 0.85, c),
    hielo: (p, x, y, s, c, t, w = s * 1.8, hh = s * 1.8) => {
      p.rect(x - w / 2, y - hh / 2, w, hh, c);
      p.line(x - w * 0.3, y + hh * 0.2, x - w * 0.05, y - hh * 0.25, p.sh(c, 0.35), 2);
    },
    bombon: (p, x, y, s, c, t, w = s * 2, hh = s * 2) => {
      ell(p, x, y, w * 0.45, hh * 0.55, c);
      p.dot(x - w * 0.15, y - hh * 0.15, Math.max(2, hh * 0.2), p.sh(c, 0.35));
    },
    colibri: (p, x, y, s, c, t) => {
      const f = Math.sin(t * 30) * s * 0.5;
      p.poly([x, y, x - s * 0.9, y - s * 0.6 - f, x - s * 0.3, y + s * 0.1], p.sh(c, 0.15));
      p.poly([x, y, x + s * 0.9, y - s * 0.6 - f, x + s * 0.3, y + s * 0.1], p.sh(c, 0.15));
      ell(p, x, y + s * 0.1, s * 0.35, s * 0.6, c);
      p.line(x, y - s * 0.5, x, y - s * 1.2, p.sh(c, -0.3), 2);
    },
    remolcador: (p, x, y, s, c) => {
      p.poly([x - s, y, x + s, y, x + s * 0.7, y + s * 0.6, x - s * 0.7, y + s * 0.6], c);
      p.rect(x - s * 0.4, y - s * 0.6, s * 0.8, s * 0.6, p.sh(c, -0.2));
      p.rect(x - s * 0.1, y - s * 1, s * 0.2, s * 0.4, p.sh(c, -0.4), { flat: true });
    },
    fruta: (p, x, y, s, c) => {
      p.circle(x, y, s, c);
      p.poly([x, y - s * 0.9, x + s * 0.5, y - s * 1.4, x + s * 0.2, y - s * 0.85], p.mix("premio", "fondo", 0.2), { flat: true });
    },
    caja: (p, x, y, s, c, t) => {
      const a = t * 0.4, pts = [];
      for (let i = 0; i < 4; i++) pts.push(x + Math.cos(a + (i * TAU) / 4) * s, y + Math.sin(a + (i * TAU) / 4) * s);
      p.poly(pts, c);
      p.line(pts[0], pts[1], pts[4], pts[5], p.sh(c, -0.3), 2);
    },
    raya: (p, x, y, s, c, t) => {
      const f = Math.sin(t * 6) * s * 0.2;
      p.poly([x, y - s * 0.7, x + s * 1.2, y + f, x, y + s * 0.5, x - s * 1.2, y + f], c);
      p.line(x, y + s * 0.5, x, y + s * 1.5, c, 2);
    },
    cometa: (p, x, y, s, c, t) => {
      p.poly([x, y - s * 1.1, x + s * 0.7, y - s * 0.1, x, y + s * 0.9, x - s * 0.7, y - s * 0.1], c);
      p.line(x - s * 0.7, y - s * 0.1, x + s * 0.7, y - s * 0.1, p.sh(c, -0.3), 2);
      const sw = Math.sin(t * 5) * s * 0.3;
      p.line(x, y + s * 0.9, x + sw, y + s * 1.6, "acento", 2);
      p.line(x + sw, y + s * 1.6, x - sw, y + s * 2.2, "acento", 2);
    },
    pez: (p, x, y, s, c, t) => {
      const f = Math.sin(t * 8) * s * 0.25;
      p.poly([x - s * 0.7, y, x - s * 1.4, y - s * 0.5 + f, x - s * 1.4, y + s * 0.5 + f], p.sh(c, -0.12));
      ell(p, x, y, s, s * 0.55, c);
      p.dot(x + s * 0.5, y - s * 0.1, Math.max(2, s * 0.2), p.c("fondo"));
    },
    pajaro: (p, x, y, s, c, t) => {
      const f = Math.sin(t * 9) * s * 0.6;
      p.line(x, y, x - s * 1.1, y - f, c, Math.max(2, s * 0.25));
      p.line(x, y, x + s * 1.1, y - f, c, Math.max(2, s * 0.25));
      p.circle(x, y + s * 0.1, s * 0.45, c);
      p.poly([x + s * 0.35, y + s * 0.05, x + s * 0.75, y + s * 0.2, x + s * 0.35, y + s * 0.3], "premio", { flat: true });
    },
    granizo: (p, x, y, s, c) => {
      p.circle(x, y, s, c);
      p.dot(x - s * 0.3, y - s * 0.3, Math.max(2, s * 0.35), p.sh(c, 0.4));
    },
    meteorito: (p, x, y, s, c, t) => S.rock(p, x, y, s * 1.1, c, 7, t),
    granero: (p, x, y, s, c) => {
      p.rect(x - s, y - s * 0.4, s * 2, s * 1.2, c);
      p.poly([x - s * 1.15, y - s * 0.4, x, y - s * 1.3, x + s * 1.15, y - s * 0.4], "hud", { flat: true });
      p.rect(x - s * 0.3, y + s * 0.2, s * 0.6, s * 0.6, p.sh(c, -0.35), { flat: true });
    },
    castillo: (p, x, y, s, c) => {
      p.rect(x - s, y - s * 0.3, s * 2, s * 1.1, c);
      for (const dx of [-0.8, 0, 0.8]) p.rect(x + dx * s - s * 0.25, y - s * (dx ? 0.8 : 1.1), s * 0.5, s * 0.6, c);
    },
    platillo: (p, x, y, s, c) => {
      p.circle(x, y - s * 0.2, s * 0.45, p.mix(c, "hud", 0.4));
      ell(p, x, y, s * 1.1, s * 0.35, c);
    },
    burbuja: (p, x, y, s, c) => {
      p.ring(x, y, s, c, 3);
      p.dot(x - s * 0.35, y - s * 0.35, Math.max(2, s * 0.25), "hud");
    },
    cohete: (p, x, y, s, c) => {
      p.rect(x - s * 0.35, y - s * 0.6, s * 0.7, s * 1.3, c);
      p.poly([x - s * 0.35, y - s * 0.6, x, y - s * 1.3, x + s * 0.35, y - s * 0.6], p.sh(c, -0.25), { flat: true });
      p.poly([x - s * 0.35, y + s * 0.3, x - s * 0.75, y + s * 0.8, x - s * 0.35, y + s * 0.7], p.sh(c, -0.25), { flat: true });
      p.poly([x + s * 0.35, y + s * 0.3, x + s * 0.75, y + s * 0.8, x + s * 0.35, y + s * 0.7], p.sh(c, -0.25), { flat: true });
    },
    concha: (p, x, y, s, c) => {
      const pts = [x, y + s * 0.6];
      for (let i = 0; i <= 8; i++) { const a = Math.PI + (i / 8) * Math.PI; pts.push(x + Math.cos(a) * s, y + Math.sin(a) * s * 0.9); }
      p.poly(pts, c);
      for (let i = 1; i < 4; i++) { const a = Math.PI + (i / 4) * Math.PI; p.line(x, y + s * 0.6, x + Math.cos(a) * s * 0.85, y + Math.sin(a) * s * 0.75, p.sh(c, -0.3), 2); }
    },
    cometa_astro: (p, x, y, s, c, t) => {
      p.line(x - s * 2, y - s * 0.4, x - s * 0.5, y, p.mix(c, "fondo", 0.4), 3);
      S.star(p, x, y, s, c, t);
    },
    carreta: (p, x, y, s, c) => {
      p.rect(x - s, y - s * 0.3, s * 2, s * 0.6, c);
      p.poly([x - s * 0.1, y - s * 0.3, x - s * 0.1, y - s * 1.6, x + s * 0.8, y - s * 0.5], "hud", { flat: true });
      p.circle(x - s * 0.6, y + s * 0.4, s * 0.3, p.sh(c, -0.35));
      p.circle(x + s * 0.6, y + s * 0.4, s * 0.3, p.sh(c, -0.35));
    },
    moto: (p, x, y, s, c) => {
      p.rect(x - s, y - s * 0.3, s * 1.7, s * 0.55, c);
      p.poly([x + s * 0.3, y - s * 0.3, x + s * 0.7, y - s * 0.8, x + s * 0.8, y - s * 0.3], p.mix(c, "hud", 0.5), { flat: true });
      p.line(x - s * 1.1, y + s * 0.45, x + s * 0.9, y + s * 0.45, p.sh(c, -0.35), 3);
      p.line(x + s * 0.9, y + s * 0.45, x + s * 1.1, y + s * 0.2, p.sh(c, -0.35), 3);
    },
    cactus: (p, x, y, s, c) => {
      p.rect(x - s * 0.25, y - s * 1.1, s * 0.5, s * 2.1, c);
      p.rect(x - s * 0.75, y - s * 0.5, s * 0.5, s * 0.25, c, { flat: true });
      p.rect(x - s * 0.75, y - s * 0.9, s * 0.22, s * 0.6, c, { flat: true });
      p.rect(x + s * 0.25, y - s * 0.2, s * 0.45, s * 0.25, c, { flat: true });
      p.rect(x + s * 0.5, y - s * 0.6, s * 0.22, s * 0.6, c, { flat: true });
    },
    tempano: (p, x, y, s, c) => p.poly([x - s, y + s * 0.6, x - s * 0.6, y - s * 0.5, x, y - s * 0.9, x + s * 0.7, y - s * 0.4, x + s, y + s * 0.6], p.mix(c, "hud", 0.45)),
    tortuga: (p, x, y, s, c) => {
      for (const [dx, dy] of [[-0.7, 0.5], [0.7, 0.5], [-0.7, -0.4], [0.7, -0.4]]) p.circle(x + dx * s, y + dy * s, s * 0.25, p.sh(c, -0.2));
      p.circle(x, y - s * 1, s * 0.35, p.sh(c, -0.2));
      ell(p, x, y, s * 0.8, s * 0.9, c);
      p.ring(x, y, s * 0.4, p.sh(c, -0.35), 2);
    },
    oveja: (p, x, y, s, c) => {
      for (const [dx, dy] of [[-0.5, 0.2], [0.5, 0.2], [0, -0.3], [0, 0.5]]) p.circle(x + dx * s, y + dy * s, s * 0.55, p.mix(c, "hud", 0.6));
      p.circle(x, y - s * 0.9, s * 0.35, p.sh(c, -0.4));
    },
    tronco: (p, x, y, s, c, t, w = s * 2, hh = s * 0.7) => {
      p.rect(x - w / 2, y - hh / 2, w, hh, p.mix("escenario", "enemigo", 0.5));
      p.circle(x + w / 2, y, hh / 2, p.sh(p.mix("escenario", "enemigo", 0.5), 0.2));
    },
    fardo: (p, x, y, s, c, t, w = s * 2, hh = s * 0.8) => {
      p.rect(x - w / 2, y - hh / 2, w, hh, p.mix("premio", "escenario", 0.3));
      for (const u of [-0.25, 0.25]) p.line(x + u * w, y - hh / 2, x + u * w, y + hh / 2, p.sh(p.mix("premio", "escenario", 0.3), -0.35), 2);
    },
    tractor: (p, x, y, s, c, t, w = s * 2, hh = s * 1.2) => {
      p.rect(x - w * 0.45, y - hh * 0.35, w * 0.9, hh * 0.5, c);
      p.rect(x - w * 0.1, y - hh * 0.7, w * 0.35, hh * 0.4, p.sh(c, -0.2));
      p.circle(x - w * 0.3, y + hh * 0.2, hh * 0.32, p.sh("fondo", -0.1));
      p.circle(x + w * 0.32, y + hh * 0.25, hh * 0.2, p.sh("fondo", -0.1));
    },
    ciempies: (p, x, y, s, c) => {
      p.line(x - s * 1.1, y, x + s * 1.1, y, p.sh(c, -0.35), 2);
      p.circle(x, y, s * 0.85, c);
    },
    farolillo: (p, x, y, s, c) => {
      ell(p, x, y, s * 0.75, s * 0.95, c);
      p.rect(x - s * 0.45, y - s * 1.05, s * 0.9, s * 0.25, p.sh(c, -0.4), { flat: true });
      p.rect(x - s * 0.45, y + s * 0.8, s * 0.9, s * 0.25, p.sh(c, -0.4), { flat: true });
    },
    hoja: (p, x, y, s, c, t) => {
      const a = Math.sin(t * 2) * 0.3;
      const pt = (dx, dy) => [x + dx * Math.cos(a) - dy * Math.sin(a), y + dx * Math.sin(a) + dy * Math.cos(a)];
      p.poly([...pt(0, -s * 1.1), ...pt(s * 0.6, 0), ...pt(0, s * 1.1), ...pt(-s * 0.6, 0)], c);
      p.line(...pt(0, -s * 0.9), ...pt(0, s * 0.9), p.sh(c, -0.3), 2);
    },
    vela: (p, x, y, s, c, t) => {
      p.rect(x - s * 0.3, y - s * 0.3, s * 0.6, s * 1.2, "hud");
      p.poly([x, y - s * (1.2 + Math.sin(t * 12) * 0.15), x + s * 0.3, y - s * 0.5, x - s * 0.3, y - s * 0.5], c);
    },
    hongo: (p, x, y, s, c) => {
      p.rect(x - s * 0.25, y, s * 0.5, s * 0.8, "hud", { flat: true });
      const pts = [x - s, y + s * 0.1];
      for (let i = 0; i <= 6; i++) { const a = Math.PI + (i / 6) * Math.PI; pts.push(x + Math.cos(a) * s, y + Math.sin(a) * s * 0.9); }
      p.poly(pts, c);
    },
    charco: (p, x, y, s, c) => {
      ell(p, x, y, s, s * 0.55, c);
      p.line(x - s * 0.4, y - s * 0.1, x + s * 0.1, y - s * 0.1, p.sh(c, 0.35), 2);
    },
    lagartija: (p, x, y, s, c, t) => {
      const w = Math.sin(t * 8) * s * 0.3;
      p.line(x - s * 0.9, y, x - s * 2, y + w, c, Math.max(2, s * 0.3));
      for (const dx of [-0.5, 0.5]) { p.line(x + dx * s, y, x + dx * s - s * 0.3, y + s * 0.6, c, 2); p.line(x + dx * s, y, x + dx * s + s * 0.3, y - s * 0.6, c, 2); }
      ell(p, x, y, s * 1.1, s * 0.4, c);
      p.circle(x + s * 1.2, y - s * 0.1, s * 0.4, c);
    },
    nutria: (p, x, y, s, c) => {
      p.line(x - s * 0.8, y + s * 0.4, x - s * 1.8, y + s * 0.7, p.sh(c, -0.1), Math.max(3, s * 0.45));
      ell(p, x, y, s * 1.05, s * 0.75, c);
      p.circle(x + s * 0.8, y - s * 0.6, s * 0.5, c);
      p.dot(x + s * 0.95, y - s * 0.7, Math.max(2, s * 0.18), p.c("fondo"));
    },
    luciernaga: (p, x, y, s, c, t) => {
      p.ring(x, y, s * (1.2 + Math.sin(t * 6) * 0.2), p.mix(c, "fondo", 0.5), 2);
      p.circle(x, y, s * 0.55, c);
      p.circle(x - s * 0.5, y - s * 0.5, s * 0.35, p.mix("hud", "fondo", 0.4), { flat: true });
      p.circle(x + s * 0.5, y - s * 0.5, s * 0.35, p.mix("hud", "fondo", 0.4), { flat: true });
    },
    espora: (p, x, y, s, c, t) => {
      for (let i = 0; i < 6; i++) { const a = t * 2 + (i / 6) * TAU; p.dot(x + Math.cos(a) * s, y + Math.sin(a) * s, Math.max(2, s * 0.3), c); }
      p.circle(x, y, s * 0.5, c);
    },
    red: (p, x, y, s, c, t) => {
      const a = t * 1.5;
      const pt = (dx, dy) => [x + dx * Math.cos(a) - dy * Math.sin(a), y + dx * Math.sin(a) + dy * Math.cos(a)];
      for (const u of [-0.5, 0, 0.5]) { p.line(...pt(u * s, -s), ...pt(u * s, s), c, 2); p.line(...pt(-s, u * s), ...pt(s, u * s), c, 2); }
    },
    bici: (p, x, y, s, c, t, w = s, hh = s * 2) => {
      p.ring(x, y - hh * 0.32, w * 0.3, p.sh(c, -0.4), 3);
      p.ring(x, y + hh * 0.32, w * 0.3, p.sh(c, -0.4), 3);
      p.line(x, y - hh * 0.32, x, y + hh * 0.32, c, 3);
      p.line(x - w * 0.4, y - hh * 0.2, x + w * 0.4, y - hh * 0.2, c, 3);
      p.circle(x, y, w * 0.28, "hud");
    },
    furgoneta: (p, x, y, s, c, t, w = s, hh = s * 2) => {
      S.car(p, x, y, w, hh, c, true);
      p.poly([x - w * 0.2, y - hh * 0.05, x + w * 0.2, y - hh * 0.05, x, y + hh * 0.3], "premio", { flat: true });
      p.circle(x, y - hh * 0.1, w * 0.22, "hud");
    },
    botella: (p, x, y, s, c) => {
      p.rect(x - s * 0.45, y - s * 0.5, s * 0.9, s * 1.4, c);
      p.rect(x - s * 0.2, y - s * 1, s * 0.4, s * 0.5, p.sh(c, -0.2), { flat: true });
    },
    capsula: (p, x, y, s, c) => {
      p.line(x - s * 0.7, y + s * 0.4, x - s * 1.2, y + s * 1.2, c, 2);
      p.line(x + s * 0.7, y + s * 0.4, x + s * 1.2, y + s * 1.2, c, 2);
      p.circle(x, y, s, c);
      p.circle(x, y, s * 0.45, p.mix("fondo", "hud", 0.5), { flat: true });
    },
    abeja: (p, x, y, s, c, t) => {
      const f = Math.sin(t * 25) * s * 0.2;
      p.circle(x - s * 0.5, y - s * 0.8 - f, s * 0.5, p.mix("hud", "fondo", 0.3), { flat: true });
      p.circle(x + s * 0.5, y - s * 0.8 - f, s * 0.5, p.mix("hud", "fondo", 0.3), { flat: true });
      ell(p, x, y, s * 1.1, s * 0.7, c);
      for (const u of [-0.3, 0.2]) p.rect(x + u * s, y - s * 0.65, s * 0.22, s * 1.3, p.sh(c, -0.6), { flat: true });
      p.line(x - s * 0.5, y + s * 0.6, x - s * 0.8, y + s * 1.2, c, 2);
      p.line(x + s * 0.5, y + s * 0.6, x + s * 0.8, y + s * 1.2, c, 2);
    },
    conejo: (p, x, y, s, c) => {
      p.rect(x - s * 0.55, y - s * 1.9, s * 0.35, s * 1.2, c);
      p.rect(x + s * 0.2, y - s * 1.9, s * 0.35, s * 1.2, c);
      p.circle(x, y, s, c);
      p.dot(x + s * 0.35, y - s * 0.15, Math.max(2, s * 0.25), p.c("fondo"));
    },
    cangrejo: (p, x, y, s, c) => {
      for (const dx of [-1, 1]) {
        p.line(x + dx * s * 0.6, y + s * 0.3, x + dx * s * 1.3, y + s * 0.8, c, 2);
        p.circle(x + dx * s * 1.15, y - s * 0.55, s * 0.35, c);
      }
      ell(p, x, y, s, s * 0.7, c);
      p.dot(x - s * 0.3, y - s * 0.5, Math.max(2, s * 0.22), p.c("fondo"));
      p.dot(x + s * 0.3, y - s * 0.5, Math.max(2, s * 0.22), p.c("fondo"));
    },
    comadreja: (p, x, y, s, c) => {
      p.line(x - s * 0.8, y + s * 0.2, x - s * 1.7, y - s * 0.3, c, Math.max(2, s * 0.3));
      ell(p, x, y, s * 1.1, s * 0.6, c);
      p.circle(x + s * 0.9, y - s * 0.4, s * 0.45, c);
      p.dot(x + s * 1.05, y - s * 0.5, Math.max(2, s * 0.2), p.c("fondo"));
    },
    zanahoria: (p, x, y, s, c) => {
      p.poly([x - s * 0.45, y - s * 0.5, x + s * 0.45, y - s * 0.5, x, y + s], c);
      p.line(x, y - s * 0.5, x - s * 0.3, y - s * 1.1, "escenario", 2);
      p.line(x, y - s * 0.5, x + s * 0.3, y - s * 1.1, "escenario", 2);
    },
    perla: (p, x, y, s, c) => {
      p.circle(x, y, s * 0.8, p.mix(c, "hud", 0.5));
      p.dot(x - s * 0.25, y - s * 0.25, Math.max(2, s * 0.3), "hud");
    },
    langosta: (p, x, y, s, c, ph) => {
      const f = Math.sin(ph * 2) * s * 0.3;
      p.poly([x, y, x - s * 1.4, y - s * 0.5 - f, x - s * 0.6, y + s * 0.3], p.sh(c, 0.12));
      p.poly([x, y, x + s * 1.4, y - s * 0.5 - f, x + s * 0.6, y + s * 0.3], p.sh(c, 0.12));
      ell(p, x, y, s * 0.5, s * 1, c);
      p.line(x - s * 0.3, y + s * 0.6, x - s * 0.9, y + s * 1.2, c, 2);
      p.line(x + s * 0.3, y + s * 0.6, x + s * 0.9, y + s * 1.2, c, 2);
    },
    espantapajaros: (p, x, y, s, c) => {
      p.line(x, y - s * 0.6, x, y + s * 1.6, p.sh(c, -0.3), 3);
      p.line(x - s * 1.2, y + s * 0.2, x + s * 1.2, y + s * 0.2, c, 4);
      p.circle(x, y - s * 0.7, s * 0.5, "premio");
      p.poly([x - s * 0.8, y - s * 1.05, x + s * 0.8, y - s * 1.05, x, y - s * 1.8], c);
    },
    trineo: (p, x, y, s, c) => {
      p.rect(x - s, y - s * 0.4, s * 2, s * 0.6, c);
      p.line(x - s * 1.1, y + s * 0.5, x + s * 1.1, y + s * 0.5, p.sh(c, -0.35), 3);
      p.line(x + s * 1.1, y + s * 0.5, x + s * 1.3, y + s * 0.1, p.sh(c, -0.35), 3);
    },
    nube: (p, x, y, s, c, ph) => {
      const k = 1 + Math.sin(ph) * 0.06;
      for (const [dx, dy, r] of [[-0.6, 0.15, 0.55], [0.6, 0.15, 0.55], [0, -0.2, 0.75]]) p.circle(x + dx * s * k, y + dy * s, r * s, c);
    },
    macaron: (p, x, y, s, c) => {
      ell(p, x, y - s * 0.35, s * 0.85, s * 0.42, c);
      ell(p, x, y + s * 0.35, s * 0.85, s * 0.42, c);
      p.rect(x - s * 0.75, y - s * 0.12, s * 1.5, s * 0.24, "hud", { flat: true });
    },
    boton: (p, x, y, s, c) => {
      p.circle(x, y, s * 0.85, c);
      for (const [dx, dy] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) p.dot(x + dx * s * 0.22, y + dy * s * 0.22, Math.max(2, s * 0.18), p.c("fondo"));
    },
  };
  let themeFig = {};  // las figuras del tema elegido, leídas una vez por cuadro
  const fig = (slot) => FIG[themeFig[slot]] || null;

  // Partículas, «+puntos» y anillo, según la opción de efectos.
  function burst(p, x, y, t, c, pts = "+10") {
    if (d.efectos === "sobrio") return;
    const ph = (t % 1.4) / 1.4;
    if (ph > 0.85) return;
    const big = d.efectos === "explosivo";
    const n = big ? 18 : 8;
    for (let i = 0; i < n; i++) {
      const a = i * 2.39996 + 0.4, r = 6 + ph * (big ? 70 : 38) * (0.6 + ((i * 7) % 5) / 10);
      const col = i % 3 === 0 ? p.c("acento") : c;
      p.dot(x + Math.cos(a) * r, y + Math.sin(a) * r, big ? 3 + (i % 3) : 3, col);
    }
    if (big && ph < 0.5) p.ring(x, y, 8 + ph * 90, p.mix("acento", "fondo", 0.3 + ph), 3);
    p.text(pts, x, y - 18 - ph * 26, "hud", 15, "center");
  }

  function background(p, W, H, t, o = {}) {
    const f = d.fondo, dir = o.dir || "down";
    p.raw(0, 0, W, H, "fondo");
    if (f === "estrellas") {
      const R = rng(7 + W);
      for (let layer = 0; layer < 2; layer++) {
        const col = p.mix("fondo", "hud", layer ? 0.85 : 0.4), speed = layer ? 26 : 9, size = layer ? 3 : 2;
        for (let i = 0; i < (layer ? 26 : 60); i++) {
          let sx = R() * W, sy = R() * H;
          if (dir === "down") sy = (sy + t * speed) % H;
          else if (dir === "left") sx = ((sx - t * speed) % W + W) % W;
          p.dot(sx, sy, size, col);
        }
      }
    } else if (f === "bandas") {
      const n = 6, top = p.sh("fondo", 0.13);
      for (let i = 0; i < n; i++) p.raw(0, (i * H) / n, W, H / n + 1, mix(top, p.c("fondo"), i / (n - 1)));
    } else if (f === "mosaico") {
      const s = o.cell || 32, alt = p.sh("fondo", 0.035);
      for (let y = 0, j = 0; y < H; y += s, j++) for (let x = 0, i = 0; x < W; x += s, i++) if ((i + j) % 2) p.raw(x, y, s, s, alt);
    } else if (f === "grilla") {
      const c = p.mix("fondo", "acento", 0.18), off = (t * 20) % 40;
      for (let x = 0; x < W; x += 40) p.raw(x, 0, 1.5, H, c);
      for (let y = off - 40; y < H; y += 40) p.raw(0, y, W, 1.5, c);
    } else if (f === "escenario") {
      if (dir === "down") {
        for (let layer = 0; layer < 2; layer++) {
          const R = rng(31 + layer), col = p.mix("fondo", "escenario", layer ? 0.75 : 0.4), speed = layer ? 40 : 15;
          for (let i = 0; i < 14; i++) {
            const bx = R() * W, by = ((R() * (H + 200) + t * speed) % (H + 200)) - 100, r = 30 + R() * 40 - layer * 8;
            p.circle(bx, by, r, col, { flat: true, solid: true });
          }
        }
      } else {
        for (let layer = 0; layer < 2; layer++) {
          const col = p.mix("fondo", "escenario", layer ? 0.6 : 0.3), base = H * (layer ? 0.78 : 0.66);
          const amp = H * (layer ? 0.12 : 0.2), off = t * (dir === "left" ? (layer ? 50 : 18) : 4);
          const pts = [0, H];
          for (let x = 0; x <= W; x += 16) {
            const u = ((x + off) / W) * TAU;
            pts.push(x, base - amp * (0.55 + 0.3 * Math.sin(u * 2 + layer) + 0.15 * Math.sin(u * 5 + layer * 2)));
          }
          pts.push(W, H);
          p.poly(pts, col, { flat: true, solid: true });
        }
      }
    }
  }

  function drawHud(p, W, H, info) {
    const m = Math.round(W * 0.03), lab = Math.max(11, Math.round(W * 0.022)), val = Math.max(15, Math.round(W * 0.034));
    const dim = p.mix("hud", "fondo", 0.35);
    const icon = info.life || ((pp, x, y, s) => pp.circle(x, y, s * 0.8, "jugador"));
    const lives = (x0, y0, s, dir = 1) => {
      for (let i = 0; i < (info.lives ?? 3); i++) icon(p, x0 + dir * i * s * 2.8, y0, s);
    };
    const score = info.score || "004250", hi = info.hi || "020000";
    if (d.hud === "esquinas") {
      p.text(score, m, m * 0.7, "hud", Math.round(val * 1.15));
      if (info.level) p.text(info.level, m, m * 0.7 + val * 1.35, dim, lab);
      lives(W - m - val * 0.5, m + val * 0.6, val * 0.45, -1);
    } else if (d.hud === "panel") {
      const pw = Math.round(W * 0.3), x0 = W - pw, cx = x0 + pw / 2;
      p.raw(x0, 0, pw, H, p.mix("fondo", "escenario", 0.3));
      p.raw(x0, 0, 3, H, "escenario");
      let y = m;
      const rows = [["Puntaje", score], ["Récord", hi]];
      if (info.level) rows.push(info.level.split(" "));
      for (const [k, v] of rows) {
        p.text(k, cx, y, dim, lab, "center");
        p.text(v, cx, y + lab + 3, "hud", val, "center");
        y += lab + val + m;
      }
      if (info.next) {
        p.text("Próxima", cx, y, dim, lab, "center");
        info.next(p, cx, y + lab + 8, Math.min(pw * 0.3, 40));
      }
      lives(cx - val * 1.3, H - m - val * 0.5, val * 0.45);
    } else {
      const y0 = Math.round(m * 0.5);
      p.text("Puntaje", m, y0, dim, lab);
      p.text(score, m, y0 + lab + 2, "hud", val);
      p.text("Récord", W / 2, y0, dim, lab, "center");
      p.text(hi, W / 2, y0 + lab + 2, "hud", val, "center");
      if (info.level) p.text(info.level, W - m, y0 + lab + 2, "hud", lab, "right");
      lives(m + val * 0.5, H - m - val * 0.4, val * 0.45);
    }
  }

  // ── escenas: una por tipo, en coordenadas del juego (W×H) ─────────
  function maze(cols, rows) {
    const key = `maze-${cols}x${rows}`;
    if (cache.has(key)) return cache.get(key);
    const C = cols % 2 ? cols : cols - 1, R = rows % 2 ? rows : rows - 1;
    const g = Array.from({ length: R }, () => Array(C).fill(1));
    const rand = rng(11);
    const stack = [[1, 1]];
    g[1][1] = 0;
    while (stack.length) {
      const [x, y] = stack[stack.length - 1];
      const next = [[2, 0], [-2, 0], [0, 2], [0, -2]].map(([dx, dy]) => [x + dx, y + dy, dx, dy])
        .filter(([nx, ny]) => nx > 0 && ny > 0 && nx < C - 1 && ny < R - 1 && g[ny][nx]);
      if (!next.length) { stack.pop(); continue; }
      const [nx, ny, dx, dy] = next[Math.floor(rand() * next.length)];
      g[y + dy / 2][x + dx / 2] = 0;
      g[ny][nx] = 0;
      stack.push([nx, ny]);
    }
    for (let y = 1; y < R - 1; y++) for (let x = 1; x < C - 1; x++) {
      if (g[y][x] && rand() < 0.22 && ((g[y - 1][x] === 0 && g[y + 1][x] === 0) || (g[y][x - 1] === 0 && g[y][x + 1] === 0))) g[y][x] = 0;
    }
    const out = { g, C, R };
    cache.set(key, out);
    return out;
  }

  const SCENES = {
    "rompe-ladrillos"(p, W, H, t) {
      background(p, W, H, t);
      const top = H * 0.07, wall = 8;
      p.rect(0, top, W, wall, "escenario");
      p.rect(0, top, wall, H, "escenario");
      p.rect(W - wall, top, wall, H, "escenario");
      const cols = 10, rows = 6, bw = (W - wall * 2) / cols, bh = H * 0.032, y0 = H * 0.13;
      const fl = fig("ladrillo"), fb = fig("bola");
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
        if (r > 2 && (r * 7 + c * 3) % 11 === 0) continue;
        if (fl) {
          fl(p, wall + (c + 0.5) * bw, y0 + r * (bh + 4) + bh / 2, bh / 2, p.c("enemigo", r), t, bw - 4, bh);
          continue;
        }
        p.rect(wall + c * bw + 2, y0 + r * (bh + 4), bw - 4, bh, p.c("enemigo", r), r < 2 ? {} : { flat: false });
        if (r < 2) p.rect(wall + c * bw + 5, y0 + r * (bh + 4) + 3, bw - 10, bh - 6, p.sh(p.c("enemigo", r), -0.12), { flat: true });
      }
      const px = W / 2 + Math.sin(t * 1.3) * W * 0.3, py = H * 0.92;
      p.rect(px - W * 0.085, py, W * 0.17, H * 0.02, "jugador");
      const bx = W / 2 + Math.sin(t * 2.1) * W * 0.36, by = H * 0.58 + Math.cos(t * 1.7) * H * 0.22;
      for (let i = 3; i > 0; i--) {
        p.circle(bx - Math.cos(t * 2.1) * i * 7, by + Math.sin(t * 1.7) * i * 6, 6 - i, p.mix("acento", "fondo", 0.2 + i * 0.2), { flat: true });
      }
      if (fb) fb(p, bx, by, 7, "acento", t);
      else p.circle(bx, by, 6, "acento");
      const cy = H * 0.4 + ((t * 90) % (H * 0.45));
      p.rect(W * 0.27, cy, W * 0.07, H * 0.022, "premio");
      burst(p, wall + 4.5 * bw, y0 + 3 * (bh + 4) + bh / 2, t, p.c("enemigo", 3));
      return { level: "Nivel 2", life: (pp, x, y, s) => pp.rect(x - s, y - s * 0.3, s * 2, s * 0.6, "jugador") };
    },
    // Como la plantilla: formación de filas × columnas leída de las reglas (4 × 9), que se desliza
    // sin marcha a saltos; 2 rocas, una medusa que baja en picada en curva, gotas y el rayo del faro.
    invasores(p, W, H, t) {
      background(p, W, H, t);
      const m = /(\d{1,2})\s*filas\s*[×x]\s*(\d{1,2})/i.exec((host.reglas() || []).join("\n"));
      const rows = clamp(m ? +m[1] : 4, 2, 7), cols = clamp(m ? +m[2] : 9, 4, 12);
      const dx = Math.min(W * 0.085, (W * 0.66) / (cols - 1)), dy = H * 0.075, s = Math.min(W * 0.022, dx * 0.32);
      const ox = (W - dx * (cols - 1)) / 2 + Math.sin(t * 0.6) * W * 0.07, oy = H * 0.16;
      const diver = [0, cols - 3], u = (t * 0.32) % 1;
      const enemy = fig("enemigo") || S.jelly, fj = fig("jugador");
      const player = (pp, x, y, sz) => (fj ? fj(pp, x, y - sz * 1.2, sz * 1.2, "jugador", t) : S.lighthouse(pp, x, y, sz, "jugador"));
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
        if (r === diver[0] && c === diver[1]) continue;
        if (r === 1 && c === 2) continue;
        enemy(p, ox + c * dx, oy + r * dy, s, p.c("enemigo", Math.min(2, Math.floor((r * 3) / rows))), t * 3 + r * 0.7 + c * 0.45);
      }
      const px = W / 2 + Math.sin(t * 1.1) * W * 0.3, py = H * 0.93;
      if (u < 0.92) {
        const x0 = ox + diver[1] * dx, y0 = oy, cx = x0 + W * 0.3, cy = H * 0.45, x1 = px, y1 = py - s * 3;
        const k = 1 - u;
        enemy(p, k * k * x0 + 2 * k * u * cx + u * u * x1, k * k * y0 + 2 * k * u * cy + u * u * y1, s * 1.1, "premio", t * 5);
      }
      [[0.3, 2, 5], [0.7, 4, 3]].forEach(([x, seed, chips]) => S.boulder(p, W * x, H * 0.8, W * 0.075, H * 0.04, "escenario", seed, chips));
      player(p, px, py, s);
      for (let i = 0; i < 2; i++) {
        const sy = py - s * 3 - ((t * 420 + i * H * 0.3) % (H * 0.6));
        p.rect(px - 1.5, sy, 3, 16, "acento", { solid: true, flat: true });
      }
      const gx = ox + 5 * dx, gy = oy + (rows - 1) * dy + H * 0.06 + ((t * 110) % (H * 0.4));
      S.drop(p, gx, gy, Math.max(3, s * 0.3), p.mix("enemigo", "hud", 0.35));
      burst(p, ox + 2 * dx, oy + dy, t, p.c("enemigo"), "+15");
      return { level: "Oleada 3", life: (pp, x, y, sz) => player(pp, x, y + sz * 0.9, sz * 0.45) };
    },
    asteroides(p, W, H, t) {
      background(p, W, H, t, { dir: "left" });
      const R = rng(5);
      const sizes = [48, 44, 30, 28, 26, 16, 14, 14];
      const fe = fig("enemigo"), fj = fig("jugador");
      const ship = (pp, x, y, sz, ang) => (fj ? fj(pp, x, y, sz, "jugador", t) : S.ship(pp, x, y, sz, "jugador", ang));
      sizes.forEach((r, i) => {
        const x = ((R() * W + t * (R() * 40 - 20)) % W + W) % W, y = ((R() * H + t * (R() * 30 - 15)) % H + H) % H;
        const c = p.c("enemigo", r > 40 ? 0 : r > 20 ? 1 : 2);
        if (fe) fe(p, x, y, r * (W / 800) * 0.8, c, t * 0.3 * (i % 2 ? 1 : -1) + i);
        else S.rock(p, x, y, r * (W / 800), c, 100 + i, t * 0.3 * (i % 2 ? 1 : -1));
      });
      const ang = t * 0.8, cx = W / 2, cy = H / 2, s = W * 0.022;
      if (t % 1 < 0.6) {
        const bx = cx - Math.sin(ang) * s * 1.1, by = cy + Math.cos(ang) * s * 1.1;
        p.circle(bx, by, s * 0.4, p.mix("acento", "enemigo", 0.4), { flat: true });
      }
      ship(p, cx, cy, s, ang);
      for (let i = 0; i < 3; i++) {
        const r = ((t * 380) % 220) + 24 + i * 70;
        p.dot(cx + Math.sin(ang) * r, cy - Math.cos(ang) * r, 4, "acento");
      }
      p.poly([W * 0.78, H * 0.22 - 12, W * 0.78 + 10, H * 0.22, W * 0.78, H * 0.22 + 12, W * 0.78 - 10, H * 0.22], "premio");
      burst(p, W * 0.25, H * 0.7, t, p.c("enemigo"), "+25");
      return { level: "Oleada 4", life: (pp, x, y, sz) => ship(pp, x, y, sz, 0) };
    },
    "nave-con-scroll"(p, W, H, t) {
      background(p, W, H, t, { dir: "down" });
      const f = Math.floor(t * 6) % 2;
      const fe = fig("enemigo"), fj = fig("jugador");
      const ship = (pp, x, y, sz) => (fj ? fj(pp, x, y, sz * 0.8, "jugador", t) : S.ship(pp, x, y, sz, "jugador"));
      for (let i = 0; i < 5; i++) {
        const x = W / 2 + (i - 2) * W * 0.15, y = H * 0.25 + Math.abs(i - 2) * H * 0.05 + Math.sin(t * 2 + i) * 6;
        if (fe) fe(p, x, y, W * 0.03, p.c("enemigo"), t + i);
        else S.bug(p, x, y, W * 0.035, p.c("enemigo"), f);
      }
      const r0 = (t * 110) % (H * 0.45);
      for (let i = 0; i < 12; i++) {
        const a = (i / 12) * TAU + t * 0.4;
        p.circle(W / 2 + Math.cos(a) * r0, H * 0.25 + Math.sin(a) * r0, 5, "acento");
      }
      const px = W / 2 + Math.sin(t) * W * 0.25, py = H * 0.86;
      ship(p, px, py, W * 0.04);
      for (let i = 0; i < 3; i++) {
        const y = py - 30 - ((t * 500 + i * 90) % (H * 0.5));
        p.rect(px - 7, y, 3, 14, p.sh("jugador", 0.2), { flat: true });
        p.rect(px + 4, y, 3, 14, p.sh("jugador", 0.2), { flat: true });
      }
      p.circle(W * 0.2, ((t * 60) % (H * 0.8)) + H * 0.1, 10, "premio");
      p.raw(W * 0.1, H * 0.085, W * 0.8, 8, p.mix("fondo", "hud", 0.2));
      p.raw(W * 0.1, H * 0.085, W * 0.56, 8, "enemigo");
      burst(p, W / 2 + W * 0.3, H * 0.28, t, p.c("enemigo"), "+50");
      return { level: "Bombas 2", life: (pp, x, y, s) => ship(pp, x, y, s) };
    },
    "defensa-antimisiles"(p, W, H, t) {
      background(p, W, H, t);
      const ground = H * 0.9;
      p.rect(0, ground, W, H - ground, "escenario");
      const towers = [W * 0.2, W * 0.8];
      const fp = fig("protegido"), fe = fig("enemigo");
      [W * 0.33, W * 0.43, W * 0.57, W * 0.67].forEach((x, i) => {
        const c = p.c("premio", i);
        if (fp) {
          fp(p, x, ground - 12, 12, c, t);
          return;
        }
        p.circle(x, ground - 10, 12, c);
        p.circle(x - 10, ground - 4, 8, c);
        p.circle(x + 10, ground - 4, 8, c);
      });
      for (const x of towers) {
        p.rect(x - 14, ground - 36, 28, 36, "jugador");
        p.circle(x, ground - 36, 14, "jugador");
      }
      for (let i = 0; i < 5; i++) {
        const ph = (t * 0.22 + i * 0.21) % 1, x0 = W * (0.1 + i * 0.2), dx = (i % 2 ? -1 : 1) * W * 0.12;
        const x = x0 + dx * ph, y = H * 0.08 + ph * (ground - H * 0.12);
        p.line(x0, H * 0.08, x, y, p.mix("enemigo", "fondo", 0.35), 2);
        if (fe) fe(p, x, y, 7, "enemigo", t + i);
        else S.urchin(p, x, y, 6, "enemigo");
      }
      for (let i = 0; i < 2; i++) {
        const ph = (t * 0.7 + i * 0.5) % 1;
        p.circle(W * (0.35 + i * 0.3), H * (0.4 + i * 0.1), 10 + ph * 46, Math.floor(t * 8) % 2 ? p.c("acento") : p.sh("acento", -0.18));
      }
      S.cross(p, W / 2 + Math.sin(t) * W * 0.2, H * 0.45 + Math.cos(t * 1.3) * H * 0.12, 12, "jugador");
      burst(p, W * 0.62, H * 0.32, t, p.c("enemigo"), "+30");
      return { level: "Oleada 2", life: (pp, x, y, s) => pp.circle(x, y, s * 0.7, "premio") };
    },
    "tiro-al-blanco"(p, W, H, t) {
      background(p, W, H, t);
      const aw = H * 0.16;
      for (let x = 0, i = 0; x < W; x += W / 14, i++) p.rect(x, H * 0.06, W / 14, aw - H * 0.06, i % 2 ? "hud" : "enemigo", { flat: true });
      for (let x = W / 28, i = 0; x < W; x += W / 14, i++) p.circle(x, aw, W / 28, i % 2 ? "hud" : "enemigo", { flat: true });
      const rows = [H * 0.36, H * 0.56, H * 0.76];
      const targets = [fig("blanco_a"), fig("blanco_b"), fig("blanco_c")];
      rows.forEach((y, r) => {
        p.rect(0, y + H * 0.06, W, H * 0.035, "escenario");
        for (let i = 0; i < 5; i++) {
          const dir = r % 2 ? -1 : 1;
          const x = ((i * W * 0.24 + dir * t * (60 + r * 30)) % (W + 120) + W + 120) % (W + 120) - 60;
          const c = p.c("premio", r);
          if (r === 1 && i === 2) {
            p.rect(x - 18, y - 16, 36, 36, "enemigo");
            p.line(x - 10, y - 8, x + 10, y + 12, "hud", 3);
            p.line(x + 10, y - 8, x - 10, y + 12, "hud", 3);
          } else if (targets[r]) {
            targets[r](p, x, y, 16, c, t + i);
          } else if (r === 0) {
            p.circle(x, y + 4, 16, c);
            p.circle(x + 12 * dir, y - 12, 9, c);
            p.poly([x + 20 * dir, y - 14, x + 30 * dir, y - 10, x + 20 * dir, y - 7], p.c("acento"), { flat: true });
          } else if (r === 1) {
            p.circle(x, y, 18, c);
            p.circle(x, y, 11, p.c("hud"), { flat: true });
            p.circle(x, y, 5, c, { flat: true });
          } else {
            S.star(p, x, y, 18, c, t * 0.5);
          }
          if (i === 1) p.dot(x + 4, y + 2, 4, p.sh("fondo", -0.1));
        }
      });
      S.cross(p, W * 0.5 + Math.sin(t * 0.9) * W * 0.3, H * 0.56 + Math.sin(t * 1.4) * H * 0.18, 16, "jugador");
      burst(p, W * 0.7, rows[2], t, p.c("premio", 2), "+20");
      for (let i = 0; i < 6; i++) p.circle(W * 0.72 + i * 18, H * 0.95, 5, "acento");
      return { level: "Ronda 3 · 0:42", lives: 0 };
    },
    "corredor-que-salta"(p, W, H, t) {
      background(p, W, H, t, { dir: "left" });
      const gy = H * 0.8;
      p.rect(0, gy, W, H - gy, "escenario", { flat: true });
      p.raw(0, gy, W, 4, p.sh("escenario", 0.2));
      const cx = W - ((t * 220) % (W + 200));
      p.raw(cx, gy, W * 0.08, H - gy, p.sh("fondo", -0.08));
      const rx = W - ((t * 220 + W * 0.5) % (W + 200));
      const fo = fig("obstaculo"), fv = fig("volador"), fj = fig("jugador");
      if (fo) fo(p, rx, gy - 18, 18, "enemigo", t);
      else S.rock(p, rx, gy - 10, 16, "enemigo", 3);
      const mx = W - ((t * 160) % (W + 100)), my = H * 0.15 + ((t * 70) % (H * 0.5));
      p.line(mx + 16, my - 16, mx + 40, my - 40, p.mix("enemigo", "fondo", 0.5), 3);
      if (fv) fv(p, mx, my, 13, p.c("enemigo", 1), t);
      else S.rock(p, mx, my, 12, p.c("enemigo", 1), 9, t);
      const jump = Math.max(0, Math.sin(t * 2.4)) * H * 0.18, vx = W * 0.29, vy = gy - 18 - jump;
      if (fj) fj(p, vx, vy - 4, 28, "jugador", t);
      else {
        p.rect(vx - 30, vy - 14, 60, 18, "jugador");
        p.rect(vx - 10, vy - 26, 26, 12, "jugador");
        for (let i = 0; i < 3; i++) p.circle(vx - 22 + i * 22, vy + 8, 7, p.sh("jugador", -0.35));
      }
      p.rect(vx + 40 + ((t * 600) % (W * 0.5)), vy - 8, 16, 3, "acento", { flat: true });
      const fx = W - ((t * 220 + W * 0.2) % (W + 200));
      p.line(fx, gy, fx, gy - 50, "hud", 2);
      p.poly([fx, gy - 50, fx + 26, gy - 42, fx, gy - 34], "premio");
      burst(p, W * 0.62, gy - 30, t, p.c("enemigo"), "+30");
      return { level: "Distancia 340 m", life: (pp, x, y, s) => (fj ? fj(pp, x, y, s * 0.8, "jugador", t) : pp.rect(x - s, y - s * 0.5, s * 2, s, "jugador")) };
    },
    laberinto(p, W, H, t) {
      const spec = gridSpec();
      const cols = spec?.cols || 19, rows = spec?.rows || 15;
      const cell = Math.min(W / cols, (H * 0.88) / rows), ox = (W - cell * cols) / 2, oy = H - cell * rows - H * 0.02;
      background(p, W, H, t);
      const { g, C, R } = maze(cols, rows);
      const inner = p.sh("escenario", -0.22);
      for (let y = 0; y < R; y++) for (let x = 0; x < C; x++) {
        if (!g[y][x]) continue;
        p.raw(ox + x * cell, oy + y * cell, cell, cell, "escenario");
        p.raw(ox + x * cell + cell * 0.22, oy + y * cell + cell * 0.22, cell * 0.56, cell * 0.56, inner);
      }
      const open = [];
      for (let y = 0; y < R; y++) for (let x = 0; x < C; x++) if (!g[y][x]) open.push([x, y]);
      const at = ([x, y]) => [ox + (x + 0.5) * cell, oy + (y + 0.5) * cell];
      const fpr = fig("premio"), fj = fig("jugador"), fe = fig("enemigo");
      const critter = (pp, x, y, s) => (fj ? fj(pp, x, y, s * 0.85, "jugador", t) : S.critter(pp, x, y, s, "jugador"));
      open.forEach((c, i) => {
        if (i % 3 === 1) return;
        const [x, y] = at(c);
        if (fpr) fpr(p, x, y, Math.max(3, cell * 0.18), "premio", t);
        else p.dot(x, y, Math.max(3, cell * 0.14), "premio");
      });
      const pw = at(open[Math.floor(open.length * 0.63)]);
      p.circle(pw[0], pw[1], cell * (0.28 + Math.sin(t * 6) * 0.06), "acento");
      const step = Math.floor(t * 3);
      const pl = at(open[(step + 5) % open.length]);
      critter(p, pl[0], pl[1], cell * 0.32);
      const f = Math.floor(t * 5) % 2;
      [0.25, 0.5, 0.8].forEach((u, i) => {
        const [x, y] = at(open[(Math.floor(open.length * u) + step) % open.length]);
        if (fe) fe(p, x, y, cell * 0.3, p.c("enemigo", i), t + i);
        else S.flyer(p, x, y, cell * 0.32, p.c("enemigo", i), f, i);
      });
      return { level: "Nivel 1", life: (pp, x, y, s) => critter(pp, x, y, s * 0.7) };
    },
    // Como la plantilla: carriles y filas de canal en la cantidad del rango de las reglas (de 3 a 6
    // carriles y de 2 a 4 filas de canal), corriente con remolinos y botes de papel, 3 nidos al azar.
    "cruza-el-camino"(p, W, H, t) {
      background(p, W, H, t);
      const rules = (host.reglas() || []).join("\n");
      const mid = (re, a, b) => { const m = re.exec(rules); return m ? Math.floor((+m[1] + +m[2]) / 2) : Math.floor((a + b) / 2); };
      const lanes = clamp(mid(/entre\s+(\d)\s+y\s+(\d)\s+carriles/i, 3, 6), 1, 7);
      const canal = clamp(mid(/entre\s+(\d)\s+y\s+(\d)\s+filas\s+de\s+canal/i, 2, 4), 1, 5);
      const row = H / 16, top = 2;
      const fj = fig("jugador"), fb = fig("balsa"), fv = fig("vehiculo");
      const duck = (pp, x, y, s) => (fj ? fj(pp, x, y, s, "jugador", t) : S.duck(pp, x, y, s, "jugador"));
      p.raw(0, row * top, W, row, p.sh("fondo", -0.06));
      const nests = [0.16, 0.43, 0.83];
      nests.forEach((u, i) => {
        const x = W * u, y = row * (top + 0.5);
        p.circle(x, y + row * 0.1, row * 0.42, p.sh("premio", -0.32));
        p.circle(x, y + row * 0.05, row * 0.3, i === 1 ? p.sh("premio", -0.15) : "premio");
        if (i === 1) duck(p, x, y - row * 0.02, row * 0.22);
      });
      const c0 = top + 1;
      p.raw(0, row * c0, W, row * canal, "escenario");
      const drift = t * 70;
      for (let r = 0; r < canal; r++) {
        const y = row * (c0 + r + 0.5);
        for (let i = 0; i < 4; i++) {
          const x = ((i * W * 0.29 + r * 61 + drift) % (W + 60)) - 30;
          S.swirl(p, x, y + row * 0.18, row * 0.28, p.sh("escenario", 0.18));
        }
        const dir = r % 2 ? -1 : 1;
        for (let i = 0; i < 2; i++) {
          const x = ((i * W * 0.55 + r * 97 + dir * t * (45 + r * 18)) % (W + 120) + W + 120) % (W + 120) - 60;
          if (fb) fb(p, x, y, row * 0.65, "acento", t, row * 1.3, row * 0.55); else S.paperBoat(p, x, y, row * 1.3, "acento");
        }
      }
      const walk = c0 + canal;
      p.raw(0, row * walk, W, row, p.mix("fondo", "hud", 0.25));
      const lens = [1.3, 2, 1.1, 2.6, 1.5, 1.8, 1.2];
      for (let r = 0; r < lanes; r++) {
        const y = row * (walk + 1.5 + r), dir = r % 2 ? -1 : 1;
        if (r) for (let x = 0; x < W; x += 40) p.raw(x, y - row * 0.5, 20, 2, "hud");
        for (let i = 0; i < 2; i++) {
          const x = ((i * W * 0.55 + dir * t * (60 + r * 22)) % (W + 200) + W + 200) % (W + 200) - 100;
          if (fv) fv(p, x, y, row * 0.5, p.c("enemigo", r), t, row * lens[r % lens.length], row * 0.66); else S.car(p, x, y, row * lens[r % lens.length], row * 0.66, p.c("enemigo", r));
        }
      }
      const park = walk + 1 + lanes;
      p.raw(0, row * park, W, row * Math.max(1, 14 - park), p.mix("fondo", "acento", 0.14));
      const hop = Math.floor(t * 1.5) % (lanes + 2);
      duck(p, W * 0.5, row * (park + 0.55 - hop), row * 0.3);
      p.raw(W * 0.3, row * 14.6, W * 0.55, row * 0.3, p.mix("fondo", "hud", 0.2));
      p.raw(W * 0.3, row * 14.6, W * 0.55 * (1 - (t % 8) / 8), row * 0.3, "hud");
      return { level: "Nivel 2", life: (pp, x, y, s) => duck(pp, x, y, s * 0.6) };
    },
    serpiente(p, W, H, t) {
      const spec = gridSpec(), n = spec?.cols || 24, cell = W / n;
      background(p, W, H, t, { cell });
      p.rect(0, 0, W, cell, "escenario");
      p.rect(0, H - cell, W, cell, "escenario");
      p.rect(0, 0, cell, H, "escenario");
      p.rect(W - cell, 0, cell, H, "escenario");
      const fo = fig("obstaculo"), fc = fig("cuerpo"), fpr = fig("premio");
      [[5, 6], [17, 15], [8, 18]].forEach(([x, y]) => (fo ? fo(p, (x + 0.5) * cell, (y + 0.5) * cell, cell * 0.5, "enemigo", t)
        : p.rect(x * cell, y * cell, cell, cell, "enemigo")));
      const loop = [];
      const [x0, y0, w, hh] = [6, 9, 12, 7];
      for (let i = 0; i < w; i++) loop.push([x0 + i, y0]);
      for (let i = 0; i < hh; i++) loop.push([x0 + w, y0 + i]);
      for (let i = 0; i < w; i++) loop.push([x0 + w - i, y0 + hh]);
      for (let i = 0; i < hh; i++) loop.push([x0, y0 + hh - i]);
      const head = Math.floor(t * 6) % loop.length;
      for (let i = 9; i >= 0; i--) {
        const [x, y] = loop[(head - i + loop.length) % loop.length];
        if (i === 0) {
          if (fc) fc(p, (x + 0.5) * cell, (y + 0.5) * cell, cell * 0.5, "jugador", t);
          else p.rect(x * cell + 1, y * cell + 1, cell - 2, cell - 2, "jugador");
          p.rect(x * cell + cell * 0.6, y * cell - cell * 0.1, cell * 0.22, cell * 0.4, p.sh("jugador", -0.3), { flat: true });
        } else {
          if (fc) fc(p, (x + 0.5) * cell, (y + 0.5) * cell, cell * 0.42, i % 2 ? "acento" : p.sh("acento", -0.18), t);
          else p.rect(x * cell + 3, y * cell + 3, cell - 6, cell - 6, i % 2 ? "acento" : p.sh("acento", -0.18));
        }
      }
      const s = cell * (0.75 + Math.sin(t * 7) * 0.12);
      if (fpr) fpr(p, 14.5 * cell, 5.5 * cell, s * 0.6, "premio", t);
      else S.gift(p, 14.5 * cell, 5.5 * cell, s, "premio");
      burst(p, 14.5 * cell, 5.5 * cell, t, p.c("premio"), "+15");
      return { level: "Largo 10", life: (pp, x, y, sz) => pp.rect(x - sz * 0.7, y - sz * 0.7, sz * 1.4, sz * 1.4, "jugador") };
    },
    // Como la plantilla: suelo de musgo y 6 ramas sin escaleras ni lianas; una rama se mueve de lado
    // a lado y otra está agrietada (se quiebra al pisarla). 5 bellotas y una ardilla rival.
    plataformas(p, W, H, t) {
      background(p, W, H, t, { dir: "none" });
      const th = H * 0.035;
      const branch = (x, y, w, c) => {
        p.rect(x, y, w, th, c);
        p.raw(x, y, w, 3, p.sh(c, 0.22));
      };
      branch(0, H * 0.92, W, p.mix("escenario", "acento", 0.35));
      const slide = Math.sin(t * 0.8) * W * 0.1;
      const plats = [[0.04, 0.76, 0.3], [0.58, 0.74, 0.34], [0.3 + slide / W, 0.6, 0.26, "mueve"], [0.68, 0.46, 0.28],
        [0.06, 0.42, 0.3, "fragil"], [0.38, 0.27, 0.3]];
      for (const [x, y, w, kind] of plats) {
        branch(W * x, H * y, W * w, kind ? (kind === "mueve" ? "acento" : p.sh("acento", -0.18)) : "escenario");
        if (kind === "mueve") {
          for (const side of [-1, 1]) {
            const ax = side < 0 ? W * x - 6 : W * (x + w) + 6;
            p.poly([ax, H * y + th / 2 - 5, ax + side * 7, H * y + th / 2, ax, H * y + th / 2 + 5], "acento", { flat: true });
          }
        } else if (kind === "fragil") {
          const cx = W * (x + w * 0.55), dark = p.sh("acento", -0.5);
          p.line(cx, H * y, cx - 5, H * y + th * 0.5, dark, 2);
          p.line(cx - 5, H * y + th * 0.5, cx + 3, H * y + th, dark, 2);
          p.line(cx + W * w * 0.25, H * y, cx + W * w * 0.25 + 4, H * y + th * 0.6, dark, 2);
        }
      }
      const fj = fig("jugador"), fpr = fig("premio"), fpe = fig("peligro");
      [[0.15, 0.76], [0.7, 0.74], [0.8, 0.46], [0.2, 0.42], [0.5, 0.27]].forEach(([x, y]) => (fpr ? fpr(p, W * x, H * y - 10, 8, "premio", t)
        : S.acorn(p, W * x, H * y - 10, 7, "premio")));
      const rx = W * (0.62 + ((Math.sin(t * 0.7) + 1) / 2) * 0.22);
      if (fj) fj(p, rx, H * 0.74 - 12, 10, p.sh("enemigo", -0.12), t);
      else S.critter(p, rx, H * 0.74 - 12, 10, p.sh("enemigo", -0.12), true);
      for (let i = 0; i < 3; i++) {
        const x = ((t * (50 + i * 20) + i * W * 0.4) % (W + 60)) - 30, y = H * (0.36 + i * 0.16) + Math.sin(t * 2 + i) * 12, a = t * 4 + i;
        if (fpe) {
          fpe(p, x, y, 10, "enemigo", t + i);
          continue;
        }
        p.poly([x + Math.cos(a) * 12, y + Math.sin(a) * 12, x + Math.cos(a + 1.9) * 6, y + Math.sin(a + 1.9) * 6,
          x - Math.cos(a) * 12, y - Math.sin(a) * 12, x + Math.cos(a + 4.4) * 6, y + Math.sin(a + 4.4) * 6], "enemigo");
      }
      const px = W * (0.09 + ((Math.sin(t * 0.9) + 1) / 2) * 0.22);
      if (fj) fj(p, px, H * 0.76 - 14, 13, "jugador", t);
      else S.critter(p, px, H * 0.76 - 14, 13, "jugador", true);
      burst(p, W * 0.58, H * 0.27 - 12, t, p.c("premio"), "+25");
      return { level: "Nivel 3 · 1:20", life: (pp, x, y, s) => (fj ? fj(pp, x, y, s * 0.6, "jugador", t) : S.critter(pp, x, y, s * 0.6, "jugador")) };
    },
    "bloques-que-caen"(p, W, H, t) {
      background(p, W, H, t);
      const spec = gridSpec(), cols = spec?.cols || 7, rows = spec?.rows || 12;
      const fz = fig("pieza");
      const jar = (pp, x, y, s, c, k) => (fz ? fz(pp, x + s / 2, y + s / 2, s * 0.42, c, t, k) : S.jar(pp, x, y, s, c, k));
      const area = d.hud === "panel" ? W * 0.66 : W;
      const cell = Math.floor(Math.min((area - 40) / cols, (H - 40) / rows));
      const x0 = Math.round((area - cell * cols) / 2), y0 = H - cell * rows - 16;
      p.rect(x0 - 8, y0 - 8, cell * cols + 16, cell * rows + 16, "escenario");
      p.raw(x0, y0, cell * cols, cell * rows, p.sh("fondo", -0.05));
      const heights = [3, 5, 2, 4, 6, 3, 1, 4, 2, 5];
      const kind = (c, r) => (c * 3 + r * 2 + c * r) % 5;
      for (let c = 0; c < cols; c++) for (let r = 0; r < Math.min(rows - 3, heights[c % heights.length]); r++) {
        const k = kind(c, r);
        jar(p, x0 + c * cell, y0 + (rows - 1 - r) * cell, cell, p.c("enemigo", k), k);
      }
      if (Math.floor(t * 1.5) % 3 === 0) p.raw(x0, y0 + (rows - 1) * cell, cell * cols, cell, p.mix("acento", "fondo", 0.15));
      // La pieza de la plantilla: 3 frascos en L (dos de alto y uno al costado), con su borde.
      const fc = Math.floor(cols / 2) - 1, fy = y0 + (Math.floor(t * 2) % Math.max(1, rows - 7)) * cell;
      const piece = [[0, 0], [0, 1], [1, 1]];
      for (const [cx, cy] of piece) p.rect(x0 + (fc + cx) * cell - 3, fy + cy * cell - 3, cell + 6, cell + 6, "jugador", { flat: true });
      piece.forEach(([cx, cy], i) => jar(p, x0 + (fc + cx) * cell, fy + cy * cell, cell, p.c("enemigo", (i + 2) % 5), (i + 2) % 5));
      burst(p, x0 + cell * cols * 0.7, y0 + (rows - 1) * cell, t, p.c("premio"), "+3 cadena");
      return {
        level: "Nivel 4", lives: 0,
        next: (pp, cx, y, s) => {
          [[0, 0], [1, 0], [0, 1]].forEach(([a, b], i) => jar(pp, cx - s + a * s, y + b * s, s, pp.c("enemigo", (i + 3) % 5), (i + 3) % 5));
        },
      };
    },
    carretera(p, W, H, t) {
      background(p, W, H, t);
      const side = W * 0.15;
      p.raw(0, 0, side, H, "escenario");
      p.raw(W - side, 0, side, H, "escenario");
      const R = rng(3);
      for (let i = 0; i < 10; i++) {
        const left = i % 2, y = ((R() * H + t * 240) % (H + 60)) - 30;
        p.circle(left ? side * 0.5 : W - side * 0.5, y, side * 0.32, p.sh("escenario", 0.12));
      }
      for (let y = -40 + ((t * 300) % 40); y < H; y += 40) {
        p.raw(side - 6, y, 6, 20, "hud");
        p.raw(side - 6, y + 20, 6, 20, p.mix("hud", "fondo", 0.55));
        p.raw(W - side, y, 6, 20, "hud");
        p.raw(W - side, y + 20, 6, 20, p.mix("hud", "fondo", 0.55));
      }
      const lane = (W - side * 2) / 4;
      for (let l = 1; l < 4; l++) for (let y = -60 + ((t * 300) % 60); y < H; y += 60) p.raw(side + l * lane - 2, y, 4, 30, p.mix("hud", "fondo", 0.3));
      [[0, 0.2, 0], [2, 0.45, 1], [3, 0.12, 2], [1, 0.62, 1]].forEach(([l, y, k], i) => {
        const yy = ((H * y + t * (80 + i * 30)) % (H + 100)) - 50;
        S.car(p, side + (l + 0.5) * lane, yy, lane * 0.6, lane * 1.1, p.c("enemigo", k), true);
      });
      const px = side + 2.5 * lane + Math.sin(t * 1.2) * lane;
      const fj = fig("jugador"), fpr = fig("premio");
      if (fj) fj(p, px, H * 0.84, lane * 0.4, "jugador", t, lane * 0.42, lane * 0.95);
      else S.car(p, px, H * 0.84, lane * 0.42, lane * 0.95, "jugador", true);
      const fy = ((t * 300) % (H + 100)) - 50;
      if (fpr) fpr(p, side + 0.5 * lane, fy, lane * 0.22, "premio", t);
      else p.circle(side + 0.5 * lane, fy, lane * 0.22, "premio");
      p.raw(W - side * 0.6, H * 0.2, side * 0.25, H * 0.3, p.mix("fondo", "hud", 0.2));
      p.raw(W - side * 0.6, H * 0.2 + H * 0.3 * 0.35, side * 0.25, H * 0.3 * 0.65, "acento");
      burst(p, side + 2.5 * lane, H * 0.4, t, p.c("enemigo"), "+100");
      return { level: "3,4 km", life: (pp, x, y, s) => pp.rect(x - s * 0.5, y - s, s, s * 2, "jugador") };
    },
    aterrizaje(p, W, H, t) {
      background(p, W, H, t, { dir: "none" });
      const R = rng(21), pts = [0, H];
      // Como la plantilla: las plataformas más angostas valen más (50, 120 o 300 puntos).
      const pads = [[0.18, 0.08, "120"], [0.52, 0.12, "50"], [0.83, 0.05, "300"]];
      let x = 0;
      while (x <= W) {
        const u = x / W, pad = pads.find(([px, w]) => u >= px && u <= px + w);
        const y = pad ? H * 0.8 - pad[1] * 300 : H * (0.6 + R() * 0.3);
        pts.push(x, y);
        x += pad ? W * pad[1] : W * 0.03;
      }
      pts.push(W, H);
      p.poly(pts, p.vec ? "escenario" : p.sh("escenario", -0.25), { flat: true });
      if (!p.vec) for (let i = 2; i < pts.length - 4; i += 2) p.line(pts[i], pts[i + 1], pts[i + 2], pts[i + 3], "escenario", 2);
      for (const [px, w, mult] of pads) {
        const y = H * 0.8 - w * 300;
        p.rect(W * px, y - 4, W * w, 6, "premio", { flat: true, solid: true });
        p.text(mult, W * (px + w / 2), y - 26, "premio", 15, "center");
      }
      const lx = W * 0.5 + Math.sin(t * 0.5) * W * 0.12, ly = H * 0.3 + Math.sin(t * 0.9) * H * 0.05;
      if (Math.floor(t * 10) % 2) p.poly([lx - 6, ly + 14, lx + 6, ly + 14, lx, ly + 30], "acento");
      const fj = fig("jugador");
      if (fj) fj(p, lx, ly + 4, 13, "jugador", t);
      else {
        p.circle(lx, ly, 12, "jugador");
        p.rect(lx - 14, ly + 6, 28, 8, "jugador");
        p.line(lx - 12, ly + 14, lx - 20, ly + 26, "jugador", 2);
        p.line(lx + 12, ly + 14, lx + 20, ly + 26, "jugador", 2);
      }
      p.text("Vel. H 12", W - 20, H * 0.05, "premio", 13, "right");
      p.text("Vel. V 38", W - 20, H * 0.05 + 18, "enemigo", 13, "right");
      p.raw(W - 140, H * 0.05 + 42, 120, 8, p.mix("fondo", "hud", 0.2));
      p.raw(W - 140, H * 0.05 + 42, 70, 8, "acento");
      return { level: "Combustible 58 %", lives: 0 };
    },
  };
  SCENES.generico = (p, W, H, t) => {
    background(p, W, H, t);
    for (let i = 0; i < 6; i++) S.jelly(p, W * (0.2 + (i % 3) * 0.3), H * (0.25 + Math.floor(i / 3) * 0.14), W * 0.03, p.c("enemigo", i % 3), t * 3 + i);
    for (let i = 0; i < 3; i++) p.circle(W * (0.25 + i * 0.25), H * 0.6, 8, "premio");
    S.ship(p, W / 2 + Math.sin(t) * W * 0.3, H * 0.88, W * 0.035, "jugador");
    p.rect(W / 2 - 2, H * 0.5 - ((t * 300) % (H * 0.3)), 4, 14, "acento", { flat: true });
    burst(p, W * 0.5, H * 0.32, t, p.c("enemigo"));
    return {};
  };

  // ── vista previa ──────────────────────────────────────────────────
  const surfaces = {};
  function surface(name, w, hh) {
    let c = surfaces[name];
    if (!c) c = surfaces[name] = document.createElement("canvas");
    if (c.width !== w || c.height !== hh) { c.width = w; c.height = hh; }
    return c;
  }

  function drawTexts(g, texts, k) {
    for (const tx of texts) {
      const arcade = d.letras === "arcade";
      const size = Math.max(9, tx.size);
      g.font = arcade ? `bold ${size}px ui-monospace, "Cascadia Mono", Consolas, "Courier New", monospace`
        : `600 ${size}px system-ui, "Segoe UI", sans-serif`;
      g.textAlign = tx.align;
      g.textBaseline = "top";
      const str = arcade ? tx.str.toUpperCase() : tx.str;
      const dark = d.epoca === "mono" ? "#000000" : shade(d.colores.fondo, -0.5);
      if (arcade) {
        g.fillStyle = dark;
        g.fillText(str, tx.x + 2, tx.y + 2);
      } else {
        g.lineWidth = 3;
        g.strokeStyle = dark;
        g.strokeText(str, tx.x, tx.y);
      }
      g.fillStyle = tx.c;
      g.fillText(str, tx.x, tx.y);
    }
  }

  function quantize(g, w, hh, used) {
    const pal = [...used].map(hexRgb);
    if (!pal.length) return;
    const img = g.getImageData(0, 0, w, hh), a = img.data, memo = new Map();
    for (let i = 0; i < a.length; i += 4) {
      const key = (a[i] << 16) | (a[i + 1] << 8) | a[i + 2];
      let c = memo.get(key);
      if (!c) {
        let best = Infinity;
        for (const q of pal) {
          const dd = (q[0] - a[i]) ** 2 + (q[1] - a[i + 1]) ** 2 + (q[2] - a[i + 2]) ** 2;
          if (dd < best) { best = dd; c = q; }
        }
        memo.set(key, c);
      }
      a[i] = c[0]; a[i + 1] = c[1]; a[i + 2] = c[2]; a[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
  }

  function overlay(g, cw, ch, k) {
    if (d.pantalla === "limpia") return;
    const step = Math.max(2, Math.round(3 * k));
    const key = `scan-${cw}x${ch}-${step}-${d.pantalla}`;
    let layer = cache.get(key);
    if (!layer) {
      layer = document.createElement("canvas");
      layer.width = cw;
      layer.height = ch;
      const lg = layer.getContext("2d");
      lg.fillStyle = `rgba(0,0,0,${d.pantalla === "crt" ? 0.3 : 0.25})`;
      for (let y = 0; y < ch; y += step) lg.fillRect(0, y + step - Math.max(1, Math.round(step / 3)), cw, Math.max(1, Math.round(step / 3)));
      if (d.pantalla === "crt") {
        const grad = lg.createRadialGradient(cw / 2, ch / 2, Math.min(cw, ch) * 0.3, cw / 2, ch / 2, Math.max(cw, ch) * 0.72);
        grad.addColorStop(0, "rgba(0,0,0,0)");
        grad.addColorStop(1, "rgba(0,0,0,0.55)");
        lg.fillStyle = grad;
        lg.fillRect(0, 0, cw, ch);
      }
      for (const old of cache.keys()) if (old.startsWith("scan-")) cache.delete(old);
      cache.set(key, layer);
    }
    if (d.pantalla === "crt") {
      g.save();
      g.globalAlpha = 0.35;
      g.globalCompositeOperation = "screen";
      g.filter = `blur(${Math.max(1, Math.round(2 * k))}px)`;
      g.drawImage(g.canvas, 0, 0);
      g.restore();
    }
    g.drawImage(layer, 0, 0);
  }

  function render(now) {
    if (!ui.canvas || !d) return;
    const t = reduced() ? 1.1 : (now - t0) / 1000;
    const [W, H] = canvasSize();
    const box = ui.stage.clientWidth || 360;
    const maxH = Math.min(440, Math.max(260, window.innerHeight * 0.5));
    const k = Math.min(box / W, maxH / H);
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const cw = Math.round(W * k * dpr), ch = Math.round(H * k * dpr);
    const cv = ui.canvas;
    if (cv.width !== cw || cv.height !== ch) {
      cv.width = cw;
      cv.height = ch;
      cv.style.width = `${Math.round(W * k)}px`;
      cv.style.height = `${Math.round(H * k)}px`;
    }
    const vis = cv.getContext("2d");
    vis.setTransform(1, 0, 0, 1, 0, 0);
    vis.globalCompositeOperation = "source-over";
    vis.globalAlpha = 1;
    vis.shadowBlur = 0;
    vis.clearRect(0, 0, cw, ch);
    const pixel = d.dibujo === "pixel";
    let g, low = null, lw = 0, lh = 0;
    if (pixel) {
      lw = Math.ceil(W / d.pixel);
      lh = Math.ceil(H / d.pixel);
      low = surface("low", lw, lh);
      g = low.getContext("2d", { willReadFrequently: true });
      g.setTransform(1 / d.pixel, 0, 0, 1 / d.pixel, 0, 0);
    } else {
      g = vis;
      g.setTransform(k * dpr, 0, 0, k * dpr, 0, 0);
    }
    const pen = makePen(g, d, pixel ? 0 : 8 * dpr);
    const scene = SCENES[prof.id] || SCENES.generico;
    themeFig = host.figuras?.() || {};
    const shake = d.efectos === "explosivo" && !reduced() && t % 1.4 < 0.15 ? [Math.sin(t * 90) * 4, Math.cos(t * 70) * 3] : [0, 0];
    g.save();
    g.translate(shake[0], shake[1]);
    let info = {};
    try { info = scene(pen, W, H, t) || {}; } catch (err) { console.error(err); }
    g.restore();
    drawHud(pen, W, H, info);
    g.shadowBlur = 0;
    if (pixel) {
      quantize(g, lw, lh, pen.used);
      vis.imageSmoothingEnabled = false;
      vis.drawImage(low, 0, 0, lw * d.pixel * k * dpr, lh * d.pixel * k * dpr);
    }
    vis.setTransform(k * dpr, 0, 0, k * dpr, 0, 0);
    drawTexts(vis, pen.texts, k);
    vis.setTransform(1, 0, 0, 1, 0, 0);
    if (d.epoca === "mono") {
      vis.globalCompositeOperation = "multiply";
      for (const [a, b, r] of prof.celofan || []) {
        vis.fillStyle = d.colores[r];
        vis.fillRect(0, Math.floor(a * ch), cw, Math.ceil((b - a) * ch));
      }
      vis.globalCompositeOperation = "source-over";
    }
    overlay(vis, cw, ch, k * dpr);
  }

  function loop(now) {
    raf = 0;
    if (!root || root.hidden || document.hidden) return;
    if (now - last > 66) {
      last = now;
      render(now);
    }
    if (!reduced()) raf = requestAnimationFrame(loop);
  }
  function play() {
    if (!raf) raf = requestAnimationFrame(loop);
  }

  // ── interfaz ──────────────────────────────────────────────────────
  function helpParts(help) {
    const box = h("div", "help-box");
    box.hidden = true;
    for (const [key, title] of [["que", "Qué es"], ["impacto", "Impacto en el juego"], ["ojo", "Ojo"]]) {
      if (!help?.[key]) continue;
      const p = h("p");
      p.append(h("b", null, `${title}: `), document.createTextNode(help[key]));
      box.append(p);
    }
    return box;
  }

  function labelWithHelp(text, help) {
    const head = h("div", "st-label");
    const btn = h("button", "help-btn", "?");
    btn.type = "button";
    btn.setAttribute("aria-expanded", "false");
    btn.setAttribute("aria-label", `¿Qué impacto tiene «${text}» en el juego?`);
    btn.title = btn.getAttribute("aria-label");
    head.append(h("span", "st-name", text), btn);
    const box = helpParts(help);
    btn.addEventListener("click", () => {
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", String(open));
      box.hidden = !open;
    });
    return [head, box];
  }

  function swatches(colors, cls = "sw") {
    const strip = h("span", "swatches");
    for (const r of ROLES) {
      const s = h("span", cls);
      s.style.background = colors[r];
      strip.append(s);
    }
    return strip;
  }

  function build() {
    root.textContent = "";
    const head = h("div", "st-head");
    ui.status = h("span", "st-status");
    ui.apply = h("button", "linkish", "✓ aplicar al prompt");
    ui.apply.type = "button";
    ui.apply.addEventListener("click", () => { apply(); });
    ui.reset = h("button", "linkish", "↺ diseño de la plantilla");
    ui.reset.type = "button";
    ui.reset.title = "Vuelve a la época, la paleta y los ajustes que trae este tipo";
    ui.reset.addEventListener("click", () => {
      d = defaults(prof);
      changed();
    });
    head.append(ui.status, h("span", "grow"), ui.apply, ui.reset);

    const controls = h("div", "st-controls");
    const eraBlock = h("section", "st-block");
    eraBlock.append(...labelWithHelp("Época", D.ayudas.epoca));
    ui.eras = h("div", "st-eras");
    for (const e of D.epocas) {
      const b = h("button", "st-era");
      b.type = "button";
      b.dataset.epoca = e.id;
      b.append(h("span", "en", e.nombre), h("span", "ed", e.decada), h("span", "es", ""));
      b.title = e.resumen;
      b.addEventListener("click", () => setEpoca(e.id));
      ui.eras.append(b);
    }
    ui.eraNote = h("div", "st-note");
    eraBlock.append(ui.eras, ui.eraNote);

    const palBlock = h("section", "st-block");
    palBlock.append(...labelWithHelp("Paleta", D.ayudas.paleta));
    ui.pals = h("div", "st-pals");
    ui.roles = h("div", "st-roles");
    palBlock.append(ui.pals, ui.roles);

    const optBlock = h("section", "st-block st-opts");
    ui.opts = {};
    for (const o of D.opciones) {
      const row = h("div", "st-opt");
      const [lab, help] = labelWithHelp(o.etiqueta, o.ayuda);
      const seg = h("div", "seg");
      seg.setAttribute("role", "group");
      seg.setAttribute("aria-label", o.etiqueta);
      for (const v of o.valores) {
        const b = h("button", null, v.nombre);
        b.type = "button";
        b.dataset.val = v.id;
        b.addEventListener("click", () => {
          if (b.disabled) return;
          d[o.id] = o.id === "pixel" ? Number(v.id) : v.id;
          if (o.id === "dibujo" || o.id === "fondo") d = normalize(d, prof);
          changed();
        });
        seg.append(b);
      }
      row.append(lab, seg, help);
      optBlock.append(row);
      ui.opts[o.id] = seg;
    }
    controls.append(eraBlock, palBlock, optBlock);

    const side = h("div", "st-side");
    ui.stage = h("div", "st-stage");
    ui.canvas = h("canvas");
    ui.canvas.setAttribute("role", "img");
    ui.stage.append(ui.canvas);
    ui.caption = h("div", "st-caption");
    ui.checks = h("div", "st-checks");
    ui.rules = h("div", "st-rules");
    side.append(ui.stage, ui.caption, ui.checks, ui.rules);

    const grid = h("div", "st-grid");
    grid.append(controls, side);
    ui.text = h("details", "st-text");
    ui.textSum = h("summary");
    ui.textPre = h("pre");
    ui.text.append(ui.textSum, ui.textPre);
    root.append(head, grid, ui.text);
    new ResizeObserver(() => { if (!root.hidden) render(performance.now()); }).observe(ui.stage);
  }

  function setEpoca(id) {
    d = withEpoca(d, id);
    changed();
  }

  // El diseño `x` llevado a otra época, con los valores por defecto de esa época (no cambia `x`).
  function withEpoca(x, id) {
    const e = epoch(id), pd = e.por_defecto;
    const y = { ...x, colores: { ...x.colores }, epoca: e.id, dibujo: pd.dibujo, pixel: pd.pixel,
      pantalla: pd.pantalla, letras: pd.letras };
    if (pd.paleta) paletteOn(y, pd.paleta);
    else if (eraPalettes().has(y.paleta)) paletteOn(y, prof.paleta);
    y.fondo = pd.fondo || (e.fondos.includes(prof.fondo) ? prof.fondo : e.fondos.includes(y.fondo) ? y.fondo : e.fondos[0]);
    return normalize(y, prof);
  }

  function paletteOn(x, id) {
    const pal = palette(id) || palette(prof.paleta) || palette("gabinete");
    x.paleta = pal.id;
    x.colores = { ...pal.colores };
  }
  const usePalette = (id) => paletteOn(d, id);

  function paint() {
    const e = epoch(d.epoca);
    for (const b of ui.eras.children) {
      const on = b.dataset.epoca === d.epoca;
      b.setAttribute("aria-pressed", String(on));
      const hist = prof.epocas_historicas?.includes(b.dataset.epoca);
      b.querySelector(".es").textContent = hist ? "★ la de sus clásicos" : "";
    }
    ui.eraNote.textContent = "";
    ui.eraNote.append(h("span", null, e.resumen));
    const ul = h("ul");
    for (const r of e.reglas) ul.append(h("li", null, r));
    ui.eraNote.append(ul);

    ui.pals.textContent = "";
    const own = D.paletas.filter((p) => p.tipo === prof.id);
    const general = D.paletas.filter((p) => !p.tipo);
    for (const pal of [...own, ...general]) {
      const b = h("button", "st-pal");
      b.type = "button";
      b.setAttribute("aria-pressed", String(pal.id === d.paleta));
      b.append(swatches(pal.colores), h("span", "pn", pal.tipo ? `${pal.nombre} · de la plantilla` : pal.nombre));
      b.addEventListener("click", () => { usePalette(pal.id); changed(); });
      ui.pals.append(b);
    }
    ui.roles.textContent = "";
    for (const r of ROLES) {
      const lab = h("label", "st-role");
      const input = h("input");
      input.type = "color";
      input.value = d.colores[r];
      input.dataset.role = r;
      input.addEventListener("input", () => {
        d.colores[r] = input.value.toLowerCase();
        d.paleta = "propia";
        lab.querySelector("code").textContent = input.value.toLowerCase();
        changedSoon();
      });
      lab.append(input, h("span", "rn", roleLabel(r)), h("code", null, d.colores[r]));
      lab.title = r === "fondo" || r === "hud" ? roleLabel(r) : `${D.roles.find((x) => x.id === r)?.etiqueta}: ${roleLabel(r)}`;
      ui.roles.append(lab);
    }
    if (d.epoca === "mono") {
      ui.roles.append(h("div", "st-note", `En blanco y negro solo cuentan los colores de las franjas: ${(prof.celofan || []).map(([, , r]) => roleLabel(r)).join(", ")}.`));
    }

    for (const o of D.opciones) {
      for (const b of ui.opts[o.id].children) {
        let disabled = false, why = "";
        if (o.id === "dibujo" && !e.dibujos.includes(b.dataset.val)) { disabled = true; why = `no va con la época «${e.nombre}»`; }
        if (o.id === "fondo" && !e.fondos.includes(b.dataset.val)) { disabled = true; why = `no va con la época «${e.nombre}»`; }
        if (o.id === "pixel" && d.dibujo !== "pixel") { disabled = true; why = "solo aplica al pixel art"; }
        b.disabled = disabled;
        b.title = why;
        b.setAttribute("aria-pressed", String(String(d[o.id]) === b.dataset.val));
      }
    }

    const list = checks(d);
    ui.checks.textContent = "";
    const bad = list.filter((c) => !c.ok);
    ui.checks.append(h("div", "st-h", bad.length ? `Reglas arcade · ${bad.length} para revisar` : "Reglas arcade · todo en orden"));
    for (const c of list) {
      const row = h("div", `st-check ${c.ok ? "ok" : c.kind === "ip" ? "ip" : "warn"}`);
      row.append(h("span", "mk", c.ok ? "✓" : "⚠"), h("span", "ct", c.title), h("span", "cd", c.detail));
      if (c.fix) {
        const b = h("button", "linkish", "arreglar");
        b.type = "button";
        if (c.fixLabel) b.title = cap(c.fixLabel);
        b.addEventListener("click", () => {
          c.fix();
          if (!c.keepPalette) d.paleta = "propia";
          changed();
        });
        row.append(b);
      }
      ui.checks.append(row);
    }
    ui.rules.textContent = "";
    if (prof.reglas?.length) {
      ui.rules.append(h("div", "st-h", `Reglas de diseño de ${tipo?.nombre || "este tipo"}`));
      const ulr = h("ul");
      for (const r of prof.reglas) ulr.append(h("li", null, r));
      ui.rules.append(ulr);
    }
    ui.rules.append(h("div", "st-h", "Reglas arcade de siempre"));
    const ulg = h("ul");
    for (const r of D.reglas_generales) ulg.append(h("li", null, r));
    ui.rules.append(ulg);

    const [W, H] = canvasSize();
    ui.caption.textContent = `vista previa aproximada · ${W}×${H} · muestra el estilo, no es el juego`;
    ui.canvas.setAttribute("aria-label", `Vista previa del estilo: ${e.nombre}, paleta ${palette(d.paleta)?.nombre || "propia"}`);
    status();
  }

  function status() {
    const text = textFor(d);
    const current = squash(host.estilo());
    const applied = current === squash(text);
    const original = current === squash(host.plantilla());
    ui.status.textContent = "";
    ui.status.className = `st-status ${applied ? "ok" : "warn"}`;
    ui.status.textContent = applied ? "✓ la sección Estilo tiene este diseño"
      : original ? "La sección Estilo tiene el texto de la plantilla: cambia algo aquí o pulsa «aplicar»."
        : "Escribiste la sección Estilo a mano: al cambiar algo aquí se reemplaza.";
    ui.apply.hidden = applied;
    const total = host.promptLength(text);
    ui.textSum.textContent = `texto para la sección Estilo · ${text.length} caracteres · el prompt queda en ${total}/3000`;
    ui.textSum.classList.toggle("over", total > 3000);
    ui.textPre.textContent = `Estilo: ${text}`;
  }

  function apply() {
    host.setEstilo(textFor(d));
    status();
  }

  function changed() {
    d = normalize(d, prof);
    saved[prof.id] = d;
    writeSaved();
    apply();
    paint();
    last = 0;
    render(performance.now());
    play();
  }

  let soon = 0;
  function changedSoon() {
    clearTimeout(soon);
    render(performance.now());
    soon = setTimeout(() => {
      d = normalize(d, prof);
      saved[prof.id] = d;
      writeSaved();
      apply();
      const keep = document.activeElement;
      const role = keep?.dataset?.role;
      paint();
      if (role) ui.roles.querySelector(`[data-role="${role}"]`)?.focus();
    }, 160);
  }

  // ── API para app.js ───────────────────────────────────────────────
  return {
    init(data, hooks) {
      if (!data?.epocas?.length || !data.tipos) return;
      D = data;
      host = hooks;
      root = document.getElementById("studio");
      readSaved();
      if (root) build();
      document.addEventListener("visibilitychange", () => { if (!document.hidden && root && !root.hidden) play(); });
    },
    available: () => !!D && !!root && !!host?.ok(),
    show(t) {
      if (!D || !root || !t) return;
      tipo = t;
      prof = profileOf(t.id);
      d = designFor(t.id);
      root.hidden = false;
      t0 = performance.now();
      paint();
      render(performance.now());
      play();
    },
    hide() {
      if (root) root.hidden = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    },
    // Al volver a la plantilla se olvida el diseño guardado de ese tipo.
    reset(id) {
      delete saved[id];
      writeSaved();
    },
    // El diseño que va con la corrida, solo si la sección Estilo es exactamente la que arma.
    choice(id, estilo) {
      if (!D || !id) return null;
      const p = profileOf(id), x = designFor(id);
      if (squash(estilo) !== squash(textFor(x, p))) return null;
      return { epoca: x.epoca, paleta: x.paleta, dibujo: x.dibujo, pixel: String(x.pixel), fondo: x.fondo,
        pantalla: x.pantalla, efectos: x.efectos, hud: x.hud, letras: x.letras, colores: { ...x.colores } };
    },
    // Cuando otra parte (las opciones) cambia el prompt: el estado y el largo del texto.
    // También vuelve a dibujar: con «reducir movimiento» la vista previa no se anima y, si no, un cambio de
    // tema no se vería.
    refresh() { if (root && !root.hidden && d && prof) { status(); play(); } },
    // El texto de Estilo que arma el diseño guardado (o el de fábrica) de un tipo.
    texto(id) { return D && id ? textFor(designFor(id), profileOf(id)) : null; },
    // Parecidos que salen solo de lo escrito (tema, reglas…): los muestra el aviso bajo el editor.
    // Los de época y colores van en los chequeos del diseño, con su «arreglar».
    avisos(id, values) {
      if (!D || !id) return [];
      const p = profileOf(id);
      const mine = squash(values?.estilo) === squash(textFor(designFor(id), p));
      return (p.parecidos || []).filter((r) => !isDesignRule(r) && matches(r, null, values, mine))
        .map((r) => ({ nota: r.nota, bloquea: r.bloquea }));
    },
  };
})();
