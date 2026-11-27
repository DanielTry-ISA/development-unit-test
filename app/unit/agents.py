"""Agentes extra: roles nuevos que se declaran en config/unit.json, sin tocar el código.

Cada agente corre en un punto del flujo (`after`) y es de uno de dos tipos (`kind`):
- "notes": escribe notas que reciben los roles siguientes de la vuelta y, si la vuelta
  vuelve al developer, también el developer;
- "gate": aprueba o no, con puntaje; si no aprueba, el juego vuelve al developer con sus
  instrucciones, igual que con el reviewer.

Su prompt está en app/prompts/<id>.md. Si el archivo no existe se usa uno genérico armado
con `label` y `goal`. El formato de respuesta lo agrega el orquestador según el tipo.

`enabled` dice si el agente viene marcado en «Libertad creativa»; cada corrida guarda cuáles
eligió el usuario (o los que recomienda la plantilla en «Crea un clásico»).
"""
from __future__ import annotations

import re

from .. import config

# «inicio» es antes del planner: ahí va el lorista, que solo corre si el usuario sube textos de lore.
POINTS = ("inicio", "planner", "developer", "tester", "reviewer")
KINDS = ("notes", "gate")
INPUTS = ("idea", "lore", "spec", "codigo", "reporte", "estado", "criterios", "revision")
# Qué hay disponible en cada punto del flujo, y qué lee por defecto un agente ahí.
AVAILABLE = {
    "inicio": ("idea", "lore"),
    "planner": ("idea", "spec"),
    "developer": ("idea", "spec", "codigo"),
    "tester": ("idea", "spec", "codigo", "reporte", "estado", "criterios"),
    "reviewer": ("idea", "spec", "codigo", "reporte", "estado", "criterios", "revision"),
}
DEFAULT_INPUTS = {
    "inicio": ("lore",),
    "planner": ("idea", "spec"),
    "developer": ("spec", "codigo"),
    "tester": ("spec", "reporte", "estado", "codigo"),
    "reviewer": ("spec", "reporte", "estado", "revision"),
}
RESERVED = set(config.AGENTS) | {"game", "run", "juego"}
ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,30}$")

NOTES_FORMAT = (
    "\n\n---\n\n# Formato de respuesta\n"
    "Responde con notas breves en viñetas (máximo 8), concretas y accionables para los demás roles "
    "de la unidad. Sin JSON, sin saludo y sin repetir el spec."
)
GATE_FORMAT = (
    "\n\n---\n\n# Formato de respuesta\n"
    "Responde SOLO con un objeto JSON, sin texto antes ni después:\n"
    '{"aprobado": true|false, "puntaje": 0-10, "problemas": ["…"], "instrucciones": "qué debe cambiar el developer"}\n'
    "Aprueba solo si el juego cumple lo que te toca revisar. Cada problema debe ser concreto y verificable."
)


def generic_prompt(agent: dict) -> str:
    goal = agent.get("goal") or "aporta tu especialidad para que el juego salga mejor"
    return (
        f"Eres el agente «{agent['label']}» de una unidad de agentes que crea juegos arcade 2D en un solo "
        f"archivo HTML con Canvas. Trabajas después del {agent['after']}.\n\n"
        f"Tu tarea: {goal}.\n\n"
        "Sé concreto: cita reglas del spec, valores y líneas del código cuando ayuden."
    )


def load(cfg: dict) -> tuple[list[dict], list[str]]:
    """Normaliza `agents` de la configuración. Devuelve (agentes, avisos); también los apagados,
    con `enabled` en False, para que la interfaz los ofrezca."""
    agents: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for i, raw in enumerate(cfg.get("agents") or []):
        if not isinstance(raw, dict):
            warnings.append(f"agents[{i}]: no es un objeto, se ignora")
            continue
        agent_id = str(raw.get("id") or "").strip()
        where = f"agents[{i}]" + (f" ({agent_id})" if agent_id else "")
        if not ID_RE.match(agent_id):
            warnings.append(f"{where}: id inválido (minúsculas, números, - o _; 2 a 31 caracteres), se ignora")
            continue
        if agent_id in RESERVED:
            warnings.append(f"{where}: el id «{agent_id}» está reservado, se ignora")
            continue
        if agent_id in seen:
            warnings.append(f"{where}: id repetido, se ignora")
            continue
        after = str(raw.get("after") or "").strip()
        if after not in POINTS:
            warnings.append(f"{where}: after debe ser {', '.join(POINTS)}; se ignora")
            continue
        kind = str(raw.get("kind") or "notes").strip()
        if kind not in KINDS:
            warnings.append(f"{where}: kind debe ser notes o gate; se usa notes")
            kind = "notes"
        if kind == "gate" and after in ("inicio", "planner"):
            warnings.append(f"{where}: después del planner todavía no hay juego que aprobar; se usa notes")
            kind = "notes"
        inputs = raw.get("inputs")
        if inputs is None:
            inputs = list(DEFAULT_INPUTS[after])
        else:
            inputs = [str(x) for x in inputs] if isinstance(inputs, list) else []
            unknown = [x for x in inputs if x not in INPUTS]
            missing = [x for x in inputs if x in INPUTS and x not in AVAILABLE[after]]
            if unknown:
                warnings.append(f"{where}: inputs desconocidos {unknown}; valen {', '.join(INPUTS)}")
            if missing:
                warnings.append(f"{where}: después del {after} todavía no hay {', '.join(missing)}; se omite")
            inputs = [x for x in inputs if x in AVAILABLE[after]]
            if not inputs:
                inputs = list(DEFAULT_INPUTS[after])
        prompt_file = config.PROMPTS_DIR / f"{agent_id}.md"
        agent = {
            "id": agent_id,
            "label": str(raw.get("label") or agent_id),
            "description": str(raw.get("description") or ""),
            "enabled": raw.get("enabled", True) is not False,
            "goal": str(raw.get("goal") or ""),
            "after": after,
            "kind": kind,
            "inputs": inputs,
            "default_model": str(raw.get("default_model") or ""),
            "skills": [str(s) for s in (raw.get("skills") or [])],
            "max_tokens": int(raw.get("max_tokens") or 4096),
            "temperature": raw.get("temperature", 0.3),
            "reasoning_effort": raw.get("reasoning_effort", "low"),
            "approval_score": raw.get("approval_score"),
            "claude_reference": str(raw.get("claude_reference") or "claude-haiku-5-5"),
            "prompt_file": prompt_file.name if prompt_file.exists() else None,
        }
        seen.add(agent_id)
        agents.append(agent)
    return agents, warnings


def system_prompt(agent: dict) -> str:
    base = config.load_prompt(agent["id"]) if agent.get("prompt_file") else generic_prompt(agent)
    if agent["after"] == "inicio" and agent.get("prompt_file"):
        return base  # el lorista trae su propio formato (la biblia de lore)
    return base + (GATE_FORMAT if agent["kind"] == "gate" else NOTES_FORMAT)


def flow_order(agents: list[dict]) -> list[str]:
    """Todos los roles en el orden en que corren: los base y, tras cada uno, sus agentes extra."""
    order: list[str] = []
    for point in POINTS:
        if point != "inicio":
            order.append(point)
        order += [a["id"] for a in agents if a["after"] == point]
    return order
