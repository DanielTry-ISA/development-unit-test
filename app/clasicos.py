"""Secciones del prompt (config/secciones.json) y catálogo de «Crea un clásico» (config/clasicos.json).

El editor de la interfaz muestra el prompt dividido en secciones (idea, tema, objetivo, controles,
reglas…), cada una con su ayuda. Cada tipo del catálogo es una familia de arcades clásicos y
livianos con el valor de cada sección; el texto completo se arma con `to_text`, igual que en el
navegador (web/app.js → serializeSections). La clasificación sigue catver.ini, la lista de
categorías que usan los frontends de MAME.
"""
from __future__ import annotations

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
        if isinstance(values, dict):
            unknown = [k for k in values if k not in known]
            if unknown:
                warnings.append(f"{where}: secciones que no están en config/secciones.json: {', '.join(unknown)}; se omiten")
            prompt = to_text(values, sections)
        else:  # formato viejo: el prompt como lista de líneas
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
            "estado": _state(raw.get("estado"), where, warnings),
            "criterios": _criteria(raw.get("criterios"), where, warnings),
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


def _criteria(raw, where: str, warnings: list[str]) -> list[dict]:
    from .unit import criterios  # import tardío: criterios no depende de clasicos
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
            problem = criterios.check_problem(c)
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
