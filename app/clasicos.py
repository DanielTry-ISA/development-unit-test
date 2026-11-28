"""Secciones del prompt (config/secciones.json) y catálogo de «Crea un clásico» (config/clasicos.json).

El editor de la interfaz muestra el prompt dividido en secciones (idea, tema, objetivo, controles,
reglas…), cada una con su ayuda. Cada tipo del catálogo es una familia de arcades clásicos y
livianos con el valor de cada sección; el texto completo se arma con `to_text`, igual que en el
navegador (web/app.js → serializeSections). La clasificación sigue catver.ini, la lista de
categorías que usan los frontends de MAME.
"""
from __future__ import annotations

import math
import re
import unicodedata

from . import config, marcas
from .unit import agents as extra_agents

MAX_PROMPT = 3000  # el mismo tope que la idea en POST /api/runs


def generic_category(catver: str) -> str:
    """Solo la familia de catver («Ball & Paddle / Breakout» → «Ball & Paddle»): el subtipo puede ser una marca."""
    families = [part.split("/")[0].strip() for part in catver.split("·")]
    return " · ".join(dict.fromkeys(f for f in families if f))


def _text_list(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [str(x) for x in value] if isinstance(value, list) else []


def load_sections() -> tuple[list[dict], list[str]]:
    """Devuelve (secciones normalizadas, avisos)."""
    try:
        data = config.load_json("secciones.json")
    except (OSError, ValueError) as exc:
        return [], [f"no se pudo leer config/secciones.json: {exc}"]
    sections: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for i, raw in enumerate(data.get("secciones") or []):
        sid = str((raw or {}).get("id") or "").strip() if isinstance(raw, dict) else ""
        if not sid or sid in seen:
            warnings.append(f"secciones[{i}]: id vacío o repetido, se omite")
            continue
        seen.add(sid)
        help_ = raw.get("ayuda") if isinstance(raw.get("ayuda"), dict) else {}
        sections.append({
            "id": sid,
            "etiqueta": str(raw.get("etiqueta") or sid),
            "prefijo": str(raw.get("prefijo") or "").strip(),
            "alias": _text_list(raw.get("alias")),
            "lista": bool(raw.get("lista")),
            "ejemplo": str(raw.get("ejemplo") or ""),
            "ayuda": {k: str(help_.get(k) or "") for k in ("que", "impacto", "ojo")},
        })
    if sum(1 for s in sections if not s["prefijo"]) > 1:
        warnings.append("secciones: solo la primera puede ir sin prefijo")
    return sections, warnings


def to_text(values: dict, sections: list[dict]) -> str:
    """Arma el prompt con las secciones en orden. Las vacías no se escriben."""
    lines: list[str] = []
    for s in sections:
        value = values.get(s["id"])
        if s["lista"]:
            items = [x.strip() for x in _text_list(value) if x.strip()]
            if items:
                lines.append(f"{s['prefijo']}:")
                lines += [f"- {x}" for x in items]
            continue
        text = str(value or "").strip()
        if text:
            lines.append(f"{s['prefijo']}: {text}" if s["prefijo"] else text)
    return "\n".join(lines)


PREFIX_RE = re.compile(r"^\s*([^:\n]{2,30}):\s*(.*)$")
BULLET_RE = re.compile(r"^\s*[-•*]\s+")


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn").strip().lower()


def from_text(text: str, sections: list[dict]) -> dict:
    """Lo inverso de `to_text`, igual que web/app.js → parsePrompt: «Prefijo: valor» abre una sección
    y las líneas siguientes sin prefijo conocido se suman a ella; lo de antes del primer prefijo es la idea."""
    values: dict = {s["id"]: [] if s["lista"] else "" for s in sections}
    prefixes = {_plain(p): s for s in sections for p in [s["prefijo"], *s["alias"]] if p}
    current = next((s for s in sections if not s["prefijo"]), sections[0] if sections else None)
    for line in str(text or "").splitlines():
        match = PREFIX_RE.match(line)
        section = prefixes.get(_plain(match.group(1))) if match else None
        chunk = match.group(2) if section else line
        current = section or current
        if not current:
            continue
        if current["lista"]:
            item = BULLET_RE.sub("", chunk).strip()
            if item:
                values[current["id"]].append(item)
        elif chunk.strip():
            sid = current["id"]
            values[sid] = f"{values[sid]}\n{chunk.strip()}" if values[sid] else chunk.strip()
    return values


def load() -> tuple[dict, list[str]]:
    """Devuelve (catálogo normalizado con las secciones, avisos). Un tipo inválido se omite con aviso."""
    sections, warnings = load_sections()
    known = {s["id"] for s in sections}
    try:
        data = config.load_json("clasicos.json")
    except (OSError, ValueError) as exc:
        return ({"tipos": [], "secciones": sections, "marcas": marcas.load()},
                warnings + [f"no se pudo leer config/clasicos.json: {exc}"])
    defined = {a["id"] for a in extra_agents.load(config.load_json("unit.json"))[0]}
    default_agents = _text_list(data.get("agentes_por_defecto"))
    brands = marcas.load()
    tipos: list[dict] = []
    seen: set[str] = set()
    for i, raw in enumerate(data.get("tipos") or []):
        if not isinstance(raw, dict):
            warnings.append(f"tipos[{i}]: no es un objeto, se omite")
            continue
        tipo_id = str(raw.get("id") or "").strip()
        where = f"tipos[{i}]" + (f" ({tipo_id})" if tipo_id else "")
        if not extra_agents.ID_RE.match(tipo_id) or tipo_id in seen:
            warnings.append(f"{where}: id inválido o repetido, se omite")
            continue
        values = raw.get("plantilla")
        options = {"parametros": [], "controles": [], "temas": []}
        if isinstance(values, dict):
            unknown = [k for k in values if k not in known]
            if unknown:
                warnings.append(f"{where}: secciones que no están en config/secciones.json: {', '.join(unknown)}; se omiten")
            values = {k: v for k, v in values.items() if k in known}
            options = _options(raw.get("opciones"), values, where, warnings)
            prompt = to_text(render_sections(values, options, default_options(options)), sections)
        else:  # formato viejo: el prompt como lista de líneas
            values = None
            prompt = "\n".join(_text_list(raw.get("prompt"))).strip()
        if len(prompt) < 3:
            warnings.append(f"{where}: la plantilla está vacía, se omite")
            continue
        if len(prompt) > MAX_PROMPT:
            warnings.append(f"{where}: la plantilla tiene {len(prompt)} caracteres (máximo {MAX_PROMPT}), se omite")
            continue
        agents = _text_list(raw["agentes"]) if "agentes" in raw else default_agents
        unknown = [a for a in agents if a not in defined]
        if unknown:
            warnings.append(f"{where}: agentes que no están en config/unit.json: {', '.join(unknown)}; se omiten")
        # Lo que ve el usuario o recibe la unidad no debe nombrar marcas (ejemplos y catver no salen).
        shown = "\n".join([str(raw.get("nombre") or ""), str(raw.get("resumen") or ""), prompt,
                           *_text_list(raw.get("caracteristicas"))])
        found = marcas.find(shown, brands)
        if found:
            warnings.append(f"{where}: nombra marcas ({', '.join(found)}); cámbialas por algo propio")
        try:
            complexity = min(3, max(1, int(raw.get("complejidad") or 2)))
        except (TypeError, ValueError):
            complexity = 2
        seen.add(tipo_id)
        # `ejemplos` y el subtipo de `catver` nombran juegos reales: quedan solo en config/clasicos.json
        # como documentación interna y no salen en la API ni en la interfaz.
        tipos.append({
            "id": tipo_id,
            "nombre": str(raw.get("nombre") or tipo_id),
            "familia": str(raw.get("familia") or ""),
            "categoria": generic_category(str(raw.get("catver") or "")),
            "complejidad": complexity,
            "resumen": str(raw.get("resumen") or ""),
            "caracteristicas": _text_list(raw.get("caracteristicas")),
            "agentes": [a for a in agents if a in defined],
            "prompt": prompt,
            # La plantilla con sus espacios {parametro} y las opciones que los llenan (vista «Rápido»).
            "plantilla": values,
            "opciones": options,
            "estado": _state(raw.get("estado"), where, warnings),
            "pruebas": _state(raw.get("pruebas"), where, warnings),
            "criterios": _criteria(raw.get("criterios"), where, warnings,
                                   option_values(options, default_options(options))),
            "skills": _skills(raw.get("skills"), where, warnings),
        })
    return {"tipos": tipos, "secciones": sections, "marcas": brands}, warnings


# ── criterios de aceptación y skills por plantilla ────────────────────
# Cada criterio tiene id, texto y como_verificar: una lista de chequeos sobre el JSON que devuelve
# window.render_game_to_text(). ms = 0 (al empezar la partida), N (tras N ms de advanceTime),
# "siempre" (en todas las fotos de la simulación) o "codigo" (lo juzgan el tester y el playtester
# leyendo el código). espera: "= 3", "<= 600", "entre 0 y 3", "< inicio", "existe"… (ver app/unit/criterios.py).
CRITERION_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
FIELD_RE = re.compile(r"^#?[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*$")


def _state(raw, where: str, warnings: list[str]) -> dict:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        warnings.append(f"{where}: estado debe ser un objeto campo → descripción")
        return {}
    return {str(k): str(v) for k, v in raw.items() if FIELD_RE.match(str(k))}


def _criteria(raw, where: str, warnings: list[str], defaults: dict | None = None) -> list[dict]:
    """Valida los criterios con los valores por defecto puestos; se guardan con sus espacios {…}."""
    from .unit import criterios  # import tardío: criterios no depende de clasicos
    defaults = defaults or {}
    out, seen = [], set()
    for i, item in enumerate(raw or [] if isinstance(raw, list) else []):
        cid = str((item or {}).get("id") or "") if isinstance(item, dict) else ""
        text = str(item.get("texto") or "").strip() if isinstance(item, dict) else ""
        if not CRITERION_ID_RE.match(cid) or cid in seen or not text:
            warnings.append(f"{where}: criterios[{i}] sin id válido, repetido o sin texto; se omite")
            continue
        checks = item.get("como_verificar")
        checks = [checks] if isinstance(checks, dict) else checks if isinstance(checks, list) else []
        good = []
        for c in checks:
            filled = {**c, "espera": fill(str(c["espera"]), defaults)} if isinstance(c, dict) and "espera" in c else c
            problem = criterios.check_problem(filled)
            if not problem and isinstance(c, dict) and PLACEHOLDER_RE.search(fill(str(c.get("espera") or ""), defaults)):
                problem = f"espera «{c['espera']}» tiene espacios sin llenar"
            if problem:
                warnings.append(f"{where}: criterio {cid}: {problem}")
            else:
                good.append(c)
        if not good:
            warnings.append(f"{where}: criterio {cid} sin como_verificar válido; se omite")
            continue
        seen.add(cid)
        out.append({"id": cid, "texto": text, "como_verificar": good})
    if out and not 6 <= len(out) <= 10:
        warnings.append(f"{where}: tiene {len(out)} criterios (se esperan de 6 a 10)")
    return out


def _skills(raw, where: str, warnings: list[str]) -> dict[str, list[str]]:
    """Skills de skills/plataforma por rol. Solo las que existen."""
    from .unit import skills as skill_files
    if not isinstance(raw, dict):
        return {}
    out = {}
    for role, names in raw.items():
        if role not in config.ROLES or not isinstance(names, list):
            warnings.append(f"{where}: skills.{role} no es un rol base con una lista; se omite")
            continue
        good = []
        for name in names:
            if skill_files.find(str(name)) is None:
                warnings.append(f"{where}: la skill «{name}» de {role} no existe; se omite")
            else:
                good.append(str(name))
        out[role] = good
    return out


def get(tipo_id: str | None) -> dict | None:
    if not tipo_id:
        return None
    catalog, _ = load()
    return next((t for t in catalog["tipos"] if t["id"] == tipo_id), None)


# ── opciones en vez de texto (vista «Rápido») ─────────────────────────
# La plantilla trae espacios {parametro}. Las opciones los llenan:
# - parametros: números con un valor por dificultad (facil, normal, dificil) y, si dependen del ritmo,
#   un multiplicador por ritmo (tranquilo, clasico = 1, frenetico);
# - controles: el texto completo de la sección Controles, según cómo se juega;
# - temas (laberinto, bloques e invasores): el texto de Tema y Estilo y las palabras del tema
#   ({jugador}, {perseguidores}…). Todos los temas de una plantilla usan las mismas palabras con el
#   mismo género y número, para que las reglas sigan bien escritas.
# Normal + Clásico + los primeros controles y tema dan exactamente el prompt de siempre.
# web/opciones.js hace lo mismo en el navegador: fmt_number y fill tienen que dar el mismo texto.
PLACEHOLDER_RE = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
LEVELS = ("facil", "normal", "dificil")
PACES = ("tranquilo", "clasico", "frenetico")
SECTION_SLOTS = ("tema", "estilo", "controles")  # espacios que llenan una sección entera
OWN_THEME = "propio"


def fmt_number(value: float, decimals: int) -> str:
    """Redondeo hacia arriba en el medio, sin ceros de más y con coma decimal: 4.5 → «4,5», 300.0 → «300»."""
    p = 10 ** decimals
    rounded = math.floor(value * p + 0.5 + 1e-9) / p
    text = f"{rounded:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def fill(text: str, values: dict[str, str]) -> str:
    """Llena los espacios {…} (también los que traen los textos de controles y temas)."""
    for _ in range(3):
        new = PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), text)
        if new == text:
            break
        text = new
    return text


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _options(raw, plantilla: dict, where: str, warnings: list[str]) -> dict:
    out = {"parametros": [], "controles": [], "temas": []}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        warnings.append(f"{where}: opciones debe ser un objeto")
        return out
    for i, p in enumerate(raw.get("parametros") or []):
        pid = str((p or {}).get("id") or "") if isinstance(p, dict) else ""
        dif = p.get("dificultad") if isinstance(p, dict) else None
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", pid) or not isinstance(dif, dict) \
                or any(_number(dif.get(k)) is None for k in LEVELS):
            warnings.append(f"{where}: opciones.parametros[{i}] necesita id y dificultad con facil, normal y dificil")
            continue
        pace = p.get("ritmo")
        if pace is not None and (not isinstance(pace, dict) or any(_number(pace.get(k)) is None for k in PACES)
                                 or pace.get("clasico") != 1):
            warnings.append(f"{where}: el ritmo de {pid} necesita tranquilo, clasico (= 1) y frenetico; se ignora")
            pace = None
        out["parametros"].append({
            "id": pid, "nombre": str(p.get("nombre") or pid), "unidad": str(p.get("unidad") or ""),
            "decimales": max(0, min(3, int(p.get("decimales") or 0))),
            "dificultad": {k: float(dif[k]) for k in LEVELS},
            **({"ritmo": {k: float(pace[k]) for k in PACES}} if pace else {}),
        })
    if not 3 <= len(out["parametros"]) <= 5:
        warnings.append(f"{where}: tiene {len(out['parametros'])} parámetros (se esperan de 3 a 5)")
    for c in raw.get("controles") or []:
        if isinstance(c, dict) and c.get("id") and str(c.get("texto") or "").strip():
            out["controles"].append({"id": str(c["id"]), "nombre": str(c.get("nombre") or c["id"]),
                                     "texto": str(c["texto"]).strip()})
    for t in raw.get("temas") or []:
        if isinstance(t, dict) and t.get("id") and t.get("id") != OWN_THEME and isinstance(t.get("valores"), dict):
            out["temas"].append({"id": str(t["id"]), "nombre": str(t.get("nombre") or t["id"]),
                                 "resumen": str(t.get("resumen") or ""),
                                 "valores": {str(k): str(v) for k, v in t["valores"].items()},
                                 # Figuras para la vista previa del diseño (papel de la escena → forma de
                                 # web/diseno.js). Sin figuras, la escena dibuja las del primer tema.
                                 "figuras": {str(k): str(v) for k, v in (t.get("figuras") or {}).items()}
                                 if isinstance(t.get("figuras"), dict) else {}})
    if out["temas"]:
        slots = set(out["temas"][0]["valores"])
        for t in out["temas"][1:]:
            if set(t["valores"]) != slots:
                warnings.append(f"{where}: el tema {t['id']} no llena las mismas palabras que {out['temas'][0]['id']}")
    # Todo espacio de la plantilla tiene que poder llenarse con cada control y cada tema.
    combos = [default_options(out)]
    combos += [{**combos[0], "controles": c["id"]} for c in out["controles"][1:]]
    combos += [{**combos[0], "tema": t["id"]} for t in out["temas"][1:]]
    for opts in combos:
        rendered = render_sections(plantilla, out, opts)
        left = sorted({m for v in rendered.values() for x in (v if isinstance(v, list) else [v])
                       for m in PLACEHOLDER_RE.findall(x)})
        if left:
            warnings.append(f"{where}: espacios sin llenar con {opts}: {', '.join(left)}")
            break
    return out


def default_options(options: dict) -> dict:
    return {"tema": options["temas"][0]["id"] if options.get("temas") else "",
            "dificultad": "normal", "ritmo": "clasico",
            "controles": options["controles"][0]["id"] if options.get("controles") else ""}


def option_values(options: dict, opts: dict) -> dict[str, str]:
    """Valor de cada espacio {…} con las opciones elegidas. Con el tema propio, las palabras son las
    del primer tema (la sección Tema la escribe el usuario)."""
    values: dict[str, str] = {}
    level = opts.get("dificultad") if opts.get("dificultad") in LEVELS else "normal"
    pace = opts.get("ritmo") if opts.get("ritmo") in PACES else "clasico"
    for p in options.get("parametros") or []:
        value = p["dificultad"][level] * (p.get("ritmo") or {}).get(pace, 1)
        values[p["id"]] = fmt_number(value, p["decimales"])
    controls = options.get("controles") or []
    if controls:
        values["controles"] = next((c for c in controls if c["id"] == opts.get("controles")), controls[0])["texto"]
    themes = options.get("temas") or []
    if themes:
        values.update(themes[0]["valores"])
        values.update(next((t for t in themes if t["id"] == opts.get("tema")), themes[0])["valores"])
    return values


def render_sections(plantilla: dict, options: dict, opts: dict) -> dict:
    """Las secciones de la plantilla con los espacios llenos."""
    values = option_values(options, opts)
    return {sid: [fill(str(x), values) for x in v] if isinstance(v, list) else fill(str(v), values)
            for sid, v in plantilla.items()}


def normalize_choice(tipo: dict, raw) -> dict:
    """Las opciones que manda la interfaz, con ids conocidos (si no, los de por defecto)."""
    options = tipo.get("opciones") or {}
    out = default_options(options)
    raw = raw if isinstance(raw, dict) else {}
    if raw.get("dificultad") in LEVELS:
        out["dificultad"] = raw["dificultad"]
    if raw.get("ritmo") in PACES:
        out["ritmo"] = raw["ritmo"]
    if raw.get("controles") in {c["id"] for c in options.get("controles") or []}:
        out["controles"] = raw["controles"]
    themes = {t["id"] for t in options.get("temas") or []}
    if themes and raw.get("tema") in themes | {OWN_THEME}:
        out["tema"] = raw["tema"]
    return out


def _squash(value) -> str:
    return " ".join((" ".join(value) if isinstance(value, list) else str(value or "")).split())


def personalized_sections(tipo: dict, opts: dict, prompt: str) -> list[str]:
    """Secciones del prompt que no son las que arman las opciones: el usuario las escribió a mano.
    No cuenta Estilo, que también escribe el editor de diseño. Lo calcula el servidor; no se le cree
    a la interfaz."""
    if not tipo.get("plantilla"):
        return []
    sections, _ = load_sections()
    current = from_text(prompt, sections)
    expected = render_sections(tipo["plantilla"], tipo["opciones"], opts)
    return [s["id"] for s in sections
            if s["id"] != "estilo" and _squash(current.get(s["id"])) != _squash(expected.get(s["id"]))]


def param_sections(tipo: dict, opts: dict) -> dict[str, set[str]]:
    """En qué secciones aparece cada parámetro (también dentro del texto de controles)."""
    options, plantilla = tipo.get("opciones") or {}, tipo.get("plantilla") or {}
    slot_text = {k: v for k, v in option_values(options, opts).items() if k in SECTION_SLOTS}
    params = {p["id"] for p in options.get("parametros") or []}
    out: dict[str, set[str]] = {p: set() for p in params}
    for sid, v in plantilla.items():
        text = " ".join(v) if isinstance(v, list) else str(v)
        text = PLACEHOLDER_RE.sub(lambda m: slot_text.get(m.group(1), m.group(0)), text)
        for name in PLACEHOLDER_RE.findall(text):
            if name in params:
                out[name].add(sid)
    return out


def estado_for(tipo: dict, opts: dict) -> dict:
    """El contrato del estado con las palabras del tema elegido en las descripciones. Los nombres de los
    campos no cambian: son los que leen los criterios."""
    values = option_values(tipo.get("opciones") or {}, opts)
    return {k: fill(str(v), values) for k, v in (tipo.get("estado") or {}).items()}


def criteria_for(tipo: dict, opts: dict, personalized: list[str]) -> tuple[list[dict], list[str]]:
    """Los criterios de la plantilla con los números de las opciones. Se omiten los que usan un
    parámetro de una sección escrita a mano: ese número ya no es el de las opciones."""
    values = option_values(tipo.get("opciones") or {}, opts)
    where = param_sections(tipo, opts)
    manual = set(personalized)
    out, omitted = [], []
    for c in tipo.get("criterios") or []:
        raw = c["texto"] + " " + " ".join(str(x.get("espera") or "") for x in c["como_verificar"])
        if any(where.get(name, set()) & manual for name in PLACEHOLDER_RE.findall(raw)):
            omitted.append(c["id"])
            continue
        out.append({"id": c["id"], "texto": fill(c["texto"], values),
                    "como_verificar": [{**x, "espera": fill(str(x["espera"]), values)} if "espera" in x else dict(x)
                                       for x in c["como_verificar"]]})
    return out, omitted
