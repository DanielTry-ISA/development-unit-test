"use strict";
// Lore desde cuentos, historias o libros del usuario (en los dos modos). Ver app/lore.py.
// Los .txt y .md se leen en el navegador; los .pdf y .docx los lee el servidor y devuelve solo el texto.
// Los textos quedan solo en memoria: viajan al servidor para
// escribir la biblia o al crear el juego, y se guardan solo en la carpeta de esa corrida. El lorista
// escribe una biblia de hasta 1.500 caracteres que el usuario puede leer y editar antes de crear el juego.
window.Lore = (() => {
  const OK_EXT = [".txt", ".md"];
  const SERVER_EXT = [".pdf", ".docx"];
  const MAX_FILE = 10 * 1024 * 1024;
  const BIBLE_MAX = 1500;
  let host = null;
  let root = null;
  let texts = [];        // [{nombre, texto}]
  let bible = "";        // la biblia (editable)
  let bibleOf = "";      // firma de los textos con que se escribió
  let used = null;       // tokens que gastó el lorista al escribirla
  let limit = 60000;
  let busy = false;
  const ui = {};

  const signature = () => texts.map((t) => `${t.nombre}:${t.texto.length}:${t.texto.slice(0, 40)}`).join("|");
  const total = () => texts.reduce((n, t) => n + t.texto.length, 0);
  const fmt = (n) => Number(n).toLocaleString("es-CO");

  function h(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  function build() {
    root.textContent = "";
    const sum = h("summary", null, "📖 Lore desde tus cuentos o historias (opcional)");
    ui.count = h("span", "lore-count", "");
    sum.append(ui.count);
    const lead = h("p", "lore-lead", "Sube o pega un cuento, una historia o un fragmento de libro. El agente «lorista» lo resume en una "
      + "biblia de lore (hasta 1.500 caracteres) que cambia el tema, los nombres, los textos del juego y una pantalla corta de "
      + "historia. No cambia la mecánica ni los números. El texto se guarda solo en la carpeta de la corrida y a los demás "
      + "agentes les llega solo la biblia.");
    const notice = h("div", "lore-notice", "Si el texto no es tuyo, el juego se puede jugar en privado, pero no publicar.");
    const add = h("div", "lore-add");
    ui.file = h("input");
    ui.file.type = "file";
    ui.file.multiple = true;
    ui.file.accept = ".txt,.md,.pdf,.docx,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
    ui.file.setAttribute("aria-label", "Subir textos .txt, .md, .pdf o .docx");
    ui.file.addEventListener("change", () => readFiles([...ui.file.files]));
    ui.pasteBtn = h("button", "linkish", "✎ pegar un texto");
    ui.pasteBtn.type = "button";
    ui.pasteBtn.addEventListener("click", () => { ui.pasteBox.hidden = !ui.pasteBox.hidden; if (!ui.pasteBox.hidden) ui.paste.focus(); });
    add.append(ui.file, ui.pasteBtn, h("span", "lore-hint", ".txt, .md, .pdf o .docx (un PDF escaneado no tiene texto: copia y pega)"));
    ui.pasteBox = h("div", "lore-paste");
    ui.pasteBox.hidden = true;
    ui.paste = h("textarea", "sfield");
    ui.paste.rows = 5;
    ui.paste.placeholder = "Pega aquí el cuento o la historia…";
    const addPaste = h("button", "linkish", "agregar este texto");
    addPaste.type = "button";
    addPaste.addEventListener("click", () => {
      const text = ui.paste.value.trim();
      if (!text) return;
      texts.push({ nombre: `texto pegado ${texts.filter((t) => t.nombre.startsWith("texto pegado")).length + 1}`, texto: text });
      ui.paste.value = "";
      ui.pasteBox.hidden = true;
      changed();
    });
    ui.pasteBox.append(ui.paste, addPaste);
    ui.files = h("ul", "lore-files");
    ui.error = h("div", "lore-error");
    ui.cost = h("div", "lore-cost");
    const rights = h("label", "lore-rights");
    ui.rights = h("input");
    ui.rights.type = "checkbox";
    rights.append(ui.rights, document.createTextNode(" El texto es mío, es de dominio público o tengo permiso para usarlo (sin esto, el juego queda para jugar en privado)."));
    const make = h("div", "lore-make");
    ui.make = h("button", null, "✦ crear la biblia de lore");
    ui.make.type = "button";
    ui.make.addEventListener("click", makeBible);
    ui.status = h("span", "lore-status", "");
    make.append(ui.make, ui.status);
    ui.bibleBox = h("div", "lore-bible");
    ui.bible = h("textarea", "sfield");
    ui.bible.rows = 9;
    ui.bible.maxLength = BIBLE_MAX;
    ui.bible.setAttribute("aria-label", "Biblia de lore");
    ui.bible.addEventListener("input", () => { bible = ui.bible.value; paint(); });
    ui.bibleInfo = h("div", "lore-info");
    ui.bibleBox.append(h("div", "q-label", "Biblia de lore · la lee el planner, puedes editarla"), ui.bible, ui.bibleInfo);
    root.append(sum, lead, notice, add, ui.pasteBox, ui.files, ui.error, ui.cost, rights, make, ui.bibleBox);
  }

  function toBase64(buf) {
    const bytes = new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }

  // .pdf y .docx los lee el servidor (pypdf y python-docx) y devuelve solo el texto; el archivo no se guarda.
  async function readBinary(f) {
    const res = await fetch("/api/lore/leer", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nombre: f.name, base64: toBase64(await f.arrayBuffer()) }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `«${f.name}»: no se pudo leer.`);
    return data.texto;
  }

  async function readFiles(files) {
    const errors = [];
    for (const f of files) {
      const name = f.name.toLowerCase();
      const binary = SERVER_EXT.some((e) => name.endsWith(e));
      if (!binary && !OK_EXT.some((e) => name.endsWith(e))) { errors.push(`«${f.name}»: solo .txt, .md, .pdf y .docx.`); continue; }
      if (binary && f.size > MAX_FILE) { errors.push(`«${f.name}» pesa más de 10 MB.`); continue; }
      try {
        const text = binary ? await readBinary(f) : await f.text();
        texts.push({ nombre: f.name, texto: text.trim() });
      } catch (err) {
        errors.push(err.message?.startsWith("«") ? err.message : `«${f.name}»: no se pudo leer.`);
      }
    }
    ui.file.value = "";
    changed(errors.join(" "));
  }

  async function estimate() {
    try {
      const res = await fetch("/api/lore/estimar", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ caracteres: texts.map((t) => t.texto.length) }),
      });
      const e = await res.json();
      limit = e.limite || limit;
      return e;
    } catch { return null; }
  }

  async function changed(error = "") {
    ui.error.textContent = error;
    paint();
    host.onChange();
    const e = texts.length ? await estimate() : null;
    ui.cost.textContent = e ? `Antes de crear el juego: el lorista leerá ${fmt(e.caracteres)} caracteres en ${e.partes} parte(s) `
      + `(${e.llamadas} llamada(s)), unos ${fmt(e.total)} tokens extra (${fmt(e.entrada)} de entrada y ${fmt(e.salida)} de salida). `
      + `La biblia suma unos ${fmt(e.planner)} tokens al pedido del planner.` : "";
    paint();
  }

  function paint() {
    const n = total(), over = n > limit, stale = !!bible && bibleOf !== signature();
    ui.count.textContent = texts.length ? ` · ${texts.length} texto(s), ${fmt(n)} caracteres` + (bible && !stale ? " · biblia lista" : "") : "";
    ui.files.textContent = "";
    texts.forEach((t, i) => {
      const li = h("li", null, `${t.nombre} · ${fmt(t.texto.length)} caracteres `);
      const rm = h("button", "linkish", "quitar");
      rm.type = "button";
      rm.addEventListener("click", () => { texts.splice(i, 1); changed(); });
      li.append(rm);
      ui.files.append(li);
    });
    if (over) ui.error.textContent = `Los textos suman ${fmt(n)} caracteres y el límite es ${fmt(limit)} (unas 25 páginas). Quita alguno o deja solo la parte que quieres llevar al juego.`;
    ui.make.disabled = busy || !texts.length || over;
    ui.bibleBox.hidden = !bible;
    if (document.activeElement !== ui.bible) ui.bible.value = bible;
    const info = [`${bible.length}/${BIBLE_MAX} caracteres`];
    if (used) info.push(`el lorista gastó ${fmt(used.entrada + used.salida)} tokens`);
    if (stale) info.push("los textos cambiaron: vuelve a crearla o se escribe sola al crear el juego");
    if (ui.marcas?.length) info.push(`nombra ${ui.marcas.join(", ")}: cámbialo por un nombre propio`);
    // Parecidos con un clásico (app/diseno.py → parecidos_agregados): si el lorista no los cambió, el juego
    // queda para jugar en privado.
    if (ui.rewritten && !ui.parecidos?.length) info.push("traía una figura parecida a un clásico y el lorista la cambió");
    if (ui.parecidos?.length) {
      const words = [...new Set(ui.parecidos.flatMap((p) => p.palabras || []))].join(", ");
      info.push(`sigue con «${words}»: el juego quedará para jugar en privado. ${ui.parecidos[0].nota}`);
    }
    ui.bibleInfo.textContent = info.join(" · ");
  }

  async function makeBible() {
    busy = true;
    ui.status.textContent = "el lorista está leyendo…";
    paint();
    try {
      const res = await fetch("/api/lore", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ textos: texts, model: host.model(), ...(host.context?.() || {}) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "no se pudo crear la biblia");
      bible = data.biblia || "";
      bibleOf = signature();
      used = data.tokens || null;
      ui.marcas = data.marcas || [];
      ui.parecidos = data.parecidos || [];
      ui.rewritten = !!data.reescrita;
      ui.status.textContent = data.recortada ? "lista (se recortó a 1.500 caracteres)" : "lista";
    } catch (err) {
      ui.status.textContent = "";
      host.notice(err.message);
    } finally {
      busy = false;
      paint();
      host.onChange();  // el costo estimado pasa a usar lo que ya gastó el lorista
    }
  }

  return {
    init(hooks) {
      host = hooks;
      root = document.getElementById("lore");
      if (root) build();
    },
    active: () => texts.length > 0,
    // Para el costo estimado: los largos de los textos y, si la biblia está hecha, lo que ya gastó el lorista.
    costInfo() {
      if (!texts.length) return null;
      const fresh = !!bible.trim() && bibleOf === signature();
      return { caracteres: texts.map((t) => t.texto.length), tokens_previos: fresh ? used : null };
    },
    // Lo que va con la corrida, o {error} si no se puede crear el juego así.
    payload() {
      if (!texts.length) return null;
      if (total() > limit) return { error: ui.error.textContent || "los textos de lore pasan el límite" };
      const fresh = !!bible.trim() && bibleOf === signature();
      return {
        textos: texts, derechos: !!ui.rights.checked,
        ...(fresh ? { biblia: bible.trim(), tokens_previos: used } : {}),
      };
    },
  };
})();
