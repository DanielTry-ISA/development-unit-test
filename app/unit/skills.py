"""Skills de la unidad (Fase 0): cada rol carga una lista fija de skills, definida en
config/unit.json, y las recibe al final de su prompt de sistema.

Las skills viven en skills/<capa>/<nombre>/SKILL.md. Si dos capas tienen una skill con
el mismo nombre, gana la de mayor prioridad (usuario > plataforma > comunidad).
Solo se cargan las que están en estado `activa`: un borrador no llega a los agentes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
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


@dataclass
class Skill:
    name: str
    layer: str
    status: str
    version: str
    description: str
    body: str

    def block(self) -> str:
        return f'<skill nombre="{self.name}">\n{self.body}\n</skill>'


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
    )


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
