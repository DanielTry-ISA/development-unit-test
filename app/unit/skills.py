"""Skills de la unidad (Fase 0).

Las skills viven en skills/<capa>/<nombre>/SKILL.md. Si dos capas tienen una skill con
el mismo nombre, gana la de mayor prioridad (usuario > plataforma > comunidad).
Solo se cargan las que están en estado `activa`: un borrador no llega a los agentes.

Cómo llegan a cada rol (config/unit.json → skills_modo, o la corrida):
- fijas: la lista del rol o de la plantilla (si use_skills está encendido) y las de skills_siempre,
  pegadas al final del prompt de sistema. Es el comportamiento de siempre.
- bajo_demanda: nada pegado. El rol recibe un catálogo corto (nombre y descripción) y lee las que
  quiera con la herramienta leer_skill(nombre), hasta 3 por llamada.
- mixto: las de skills_siempre pegadas, más el catálogo con leer_skill para el resto.
- ninguna: ni fijas ni catálogo, tampoco las de skills_siempre.

Si el modelo no acepta herramientas, o escribe el pedido en el texto, el rol pide con una línea
«LEER_SKILL: nombre» y el orquestador se las devuelve en una sola ronda (protocolo de texto).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..models.base import estimate_tokens

SKILLS_DIR = config.ROOT / "skills"
LAYERS = ("usuario", "plataforma", "comunidad")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)
BLOCK_INTRO = (
    "# Skills de la plataforma\n"
    "Conocimiento de referencia para tu rol. Aplícalo cuando corresponda. Si algo de una skill "
    "contradice las reglas o el formato de respuesta de arriba, mandan las reglas de arriba."
)
MODES = ("fijas", "bajo_demanda", "mixto", "ninguna")
PROTOCOLS = ("funciones", "texto")
TOOL_NAME = "leer_skill"
CATALOG_MAX = 15        # entradas del catálogo de cada rol
READS_MAX = 3           # skills que un rol puede leer en una llamada
DESCRIPTION_MAX = 400   # caracteres de la descripción en el catálogo (≈100 tokens)
READ_LINE_RE = re.compile(r"^\s*[-*•]?\s*`?LEER_SKILL\s*:\s*`?\s*([A-Za-z0-9][A-Za-z0-9-]*)`?\s*$", re.M)


@dataclass
class Skill:
    name: str
    layer: str
    status: str
    version: str
    description: str
    body: str
    roles: list[str] = field(default_factory=list)
    huella: str = ""  # regex: si aparece en el código del juego, se aplicó lo que enseña la skill

    def block(self) -> str:
        return f'<skill nombre="{self.name}">\n{self.body}\n</skill>'

    def entry(self) -> str:
        """La línea del catálogo: nombre y descripción del frontmatter, recortada a ≈100 tokens."""
        text = " ".join(self.description.split())
        if len(text) > DESCRIPTION_MAX:
            text = text[:DESCRIPTION_MAX].rsplit(" ", 1)[0] + "…"
        return f"- {self.name}: {text}"


def parse(path: Path, layer: str) -> Skill:
    text = path.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(text)
    meta: dict[str, str] = {}
    if match:
        for line in match.group(1).splitlines():
            found = re.match(r"^\s*(\w+):\s*(.*?)\s*$", line)
            if found:
                meta[found.group(1)] = found.group(2).strip("\"'")
    body = text[match.end():] if match else text
    return Skill(
        name=meta.get("name") or path.parent.name,
        layer=layer,
        status=meta.get("estado", "borrador"),
        version=meta.get("version", ""),
        description=meta.get("description", ""),
        body=body.strip(),
        roles=[r.strip() for r in meta.get("roles", "").split(",") if r.strip()],
        huella=meta.get("huella", ""),
    )


def all_active() -> list[Skill]:
    """Todas las skills activas, una por nombre, con la de mayor prioridad de capa."""
    seen: dict[str, Skill] = {}
    for layer in LAYERS:
        folder = SKILLS_DIR / layer
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*/SKILL.md")):
            if path.parent.name in seen:
                continue
            skill = parse(path, layer)
            if skill.status == "activa" and skill.name == path.parent.name:
                seen[skill.name] = skill
    return list(seen.values())


def find(name: str) -> Skill | None:
    """Busca la skill por nombre en las capas, de mayor a menor prioridad."""
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name or ""):
        return None
    for layer in LAYERS:
        path = SKILLS_DIR / layer / name / "SKILL.md"
        if path.is_file():
            return parse(path, layer)
    return None


def for_role(names: list[str]) -> tuple[list[Skill], list[dict]]:
    """Devuelve (skills cargadas, omitidas con su motivo)."""
    loaded: list[Skill] = []
    omitted: list[dict] = []
    for name in names:
        skill = find(name)
        if skill is None:
            omitted.append({"name": name, "reason": "no existe"})
        elif skill.status != "activa":
            omitted.append({"name": name, "reason": f"estado {skill.status}"})
        elif all(s.name != skill.name for s in loaded):
            loaded.append(skill)
    return loaded, omitted


def always(cfg: dict, mode: str, roles: list[str]) -> dict[str, list[str]]:
    """Skills que se cargan aunque use_skills esté apagado: config/unit.json → skills_siempre.<modo>.<rol>.
    Lo mal escrito se ignora."""
    by_mode = cfg.get("skills_siempre")
    by_role = by_mode.get(mode) if isinstance(by_mode, dict) else None
    if not isinstance(by_role, dict):
        return {}
    out: dict[str, list[str]] = {}
    for role, names in by_role.items():
        if role in roles and isinstance(names, list):
            clean = [n for n in names if isinstance(n, str) and n]
            if clean:
                out[role] = list(dict.fromkeys(clean))
    return out


def role_names(own: list[str] | None, template: list[str] | None, use_skills: bool,
               always_names: list[str] | None) -> list[str]:
    """Las skills que pide un rol en una corrida: las de la plantilla (o las del rol) si use_skills está
    encendido, más las de skills_siempre, sin repetir."""
    names = list(template or own or []) if use_skills else []
    return names + [n for n in always_names or [] if n not in names]


def system_block(loaded: list[Skill]) -> str:
    """Texto que se agrega al final del prompt de sistema del rol (vacío si no hay skills)."""
    if not loaded:
        return ""
    return "\n\n---\n\n" + BLOCK_INTRO + "\n\n" + "\n\n".join(s.block() for s in loaded)


def block_tokens(loaded: list[Skill]) -> int:
    """Tokens aproximados que las skills suman a cada llamada del rol."""
    return estimate_tokens(system_block(loaded))


# ── skills bajo demanda: modo, catálogo y lectura ───────────────────
def mode_of(cfg: dict, requested: str | None = None) -> str:
    """El modo de la corrida: el que pide la solicitud o el de config/unit.json (skills_modo); lo mal
    escrito vale «fijas», el comportamiento de siempre."""
    for value in (requested, cfg.get("skills_modo")):
        if isinstance(value, str) and value.strip().lower() in MODES:
            return value.strip().lower()
    return "fijas"


def protocol_of(cfg: dict) -> str:
    """Cómo pide el rol una skill: «funciones» (herramienta leer_skill) o «texto» (línea LEER_SKILL)."""
    value = str(cfg.get("skills_protocolo") or "funciones").strip().lower()
    return value if value in PROTOCOLS else "funciones"


def mode_names(mode: str, fixed: list[str], always_names: list[str] | None) -> list[str]:
    """Las skills que se pegan fijas en el prompt según el modo."""
    if mode == "fijas":
        return fixed
    if mode == "mixto":
        return list(always_names or [])
    return []


def catalog(aliases: list[str], own: list[str], exclude: set[str], limit: int = CATALOG_MAX) -> list[Skill]:
    """El catálogo de un rol: primero las suyas (las del rol o de la plantilla), después las activas de la
    capa del usuario que le sirven y después las de las otras capas que le sirven, hasta `limit`.
    «Le sirve» = su metadata.roles nombra al rol (o a uno de sus alias). Las ya pegadas fijas no van."""
    active = all_active()
    by_name = {s.name: s for s in active}
    out: list[Skill] = []
    for name in own:
        skill = by_name.get(name)
        if skill and skill.name not in exclude and skill not in out:
            out.append(skill)

    def rank(s: Skill) -> tuple:
        pos = min((s.roles.index(a) for a in aliases if a in s.roles), default=99)
        return (LAYERS.index(s.layer), pos, s.name)

    serving = sorted((s for s in active if any(a in s.roles for a in aliases)), key=rank)
    for skill in serving:
        if skill.name not in exclude and skill not in out:
            out.append(skill)
    return out[:limit]


def catalog_block(entries: list[Skill], protocol: str) -> str:
    """El catálogo que va al final del prompt de sistema, con cómo pedir una skill."""
    if not entries:
        return ""
    if protocol == "funciones":
        how = (f"Si alguna te sirve para esta tarea, léela con la herramienta {TOOL_NAME}(nombre) antes de responder. "
               f"Puedes leer hasta {READS_MAX} por respuesta; no estás obligado a leer ninguna.")
    else:
        how = (f"Si alguna te sirve para esta tarea, antes de responder escribe SOLO líneas «LEER_SKILL: nombre» "
               f"(hasta {READS_MAX}) y nada más: te devuelvo esas skills y entonces respondes lo pedido. Puedes "
               "pedirlas una sola vez. Si no necesitas ninguna, responde directamente.")
    return ("\n\n---\n\n# Skills que puedes leer\nConocimiento de referencia de la plataforma, por nombre y para qué "
            f"sirve. {how} Si algo de una skill contradice las reglas o el formato de respuesta de arriba, mandan las "
            "reglas de arriba.\n\n" + "\n".join(s.entry() for s in entries))


def tool_spec(entries: list[Skill]) -> dict:
    """La herramienta leer_skill (llamadas a funciones de la API compatible con OpenAI)."""
    return {"type": "function", "function": {
        "name": TOOL_NAME,
        "description": "Devuelve el contenido completo de una skill del catálogo de skills.",
        "parameters": {"type": "object", "properties": {
            "nombre": {"type": "string", "description": "nombre exacto de la skill", "enum": [s.name for s in entries]},
        }, "required": ["nombre"]},
    }}


def tool_arg(call: dict) -> str:
    """El nombre que pide una llamada a leer_skill (vacío si no se entiende)."""
    raw = (call.get("function") or {}).get("arguments") or ""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        found = re.search(r"[a-z0-9]+(?:-[a-z0-9]+)+", str(raw))
        return found.group(0) if found else ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("nombre") or data.get("name") or "").strip()


def text_requests(text: str) -> list[str]:
    """Pedidos por texto: líneas «LEER_SKILL: nombre». Solo cuentan si la respuesta es casi solo eso (un
    rol que ya respondió y además pide una skill no se vuelve a llamar)."""
    names = list(dict.fromkeys(m.group(1).lower() for m in READ_LINE_RE.finditer(text or "")))
    rest = READ_LINE_RE.sub("", text or "").strip()
    return names if names and len(rest) < 300 else []


def footprints(code: str, entries: list[Skill]) -> dict[str, bool]:
    """Huellas: por cada skill con metadata.huella, si el patrón aparece en el código del juego."""
    out = {}
    for skill in entries:
        if not skill.huella:
            continue
        try:
            out[skill.name] = re.search(skill.huella, code or "", re.I) is not None
        except re.error:
            continue
    return out
