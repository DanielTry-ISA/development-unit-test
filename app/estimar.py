"""Costo estimado de una corrida antes de crearla, con los tokens y los tiempos reales de runs/.

Cómo se calcula (POST /api/estimar):
- **Grupo de referencia:** las corridas terminadas (aprobadas o no; sin errores, sin cancelar y sin el demo)
  más parecidas: de la misma plantilla; si no hay, del mismo modo; si tampoco, todas.
- **Roles base** (planner, developer, tester, reviewer): promedio de tokens de entrada, de salida y de
  llamadas en ese grupo. A la entrada se le restan las skills que tuvo cada corrida y se le suman las de
  esta (tokens por llamada de las skills × llamadas promedio): así cuenta prender o apagar `use_skills`.
- **Agentes extra:** el promedio de cada agente en todas las corridas en que corrió, con sus skills. Si
  nunca corrió, va en `sin_datos` y no suma.
- **Lore:** los tokens del lorista con la estimación de app/lore.py (o los que ya gastó, si la biblia
  está hecha) y la biblia en el pedido del planner. El tiempo sale de las corridas con lorista.
- **Tiempo:** el promedio de la duración del grupo sin el tiempo de sus agentes extra, más el promedio de
  los agentes extra elegidos.
- **Costo con Claude:** los mismos tokens con los precios de referencia de config/unit.json, según el
  `claude_reference` de cada rol, como en las métricas.
"""
from __future__ import annotations

from . import clasicos, config, lore
from .unit import agents as extra_agents
from .unit import metrics, skills

FINISHED = metrics.FINISHED


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _done(items: list[dict]) -> list[dict]:
    return [m for m in items if m.get("status") in FINISHED and not metrics.is_demo(m) and m.get("tokens")]


def reference_group(done: list[dict], mode: str, tipo_id: str | None) -> tuple[list[dict], str]:
    """Las corridas que sirven de referencia y cómo se llaman en la interfaz."""
    if mode == "clasico" and tipo_id:
        same = [m for m in done if m.get("mode") == "clasico" and m.get("clasico") == tipo_id]
        if same:
            return same, "de esta plantilla"
    if mode == "clasico":
        same = [m for m in done if m.get("mode") == "clasico"]
        if same:
            return same, "de «Crea un clásico»"
    else:
        same = [m for m in done if (m.get("mode") or "libre") == "libre"]
        if same:
            return same, "de «Libertad creativa»"
    return done, "de los dos modos"


def _role_average(rows: list[dict], role: str) -> dict:
    """Promedio por corrida de un rol: entrada sin skills, salida, llamadas y segundos."""
    used = [m for m in rows if role in (m.get("tokens") or {})]
    tok = [m["tokens"][role] for m in used]
    skill_in = [((m.get("skills") or {}).get(role) or {}).get("tokens_total", 0) for m in used]
    return {
        "runs": len(used),
        "input": _avg([max(0, t.get("input", 0) - s) for t, s in zip(tok, skill_in)]),
        "output": _avg([t.get("output", 0) for t in tok]),
        "calls": _avg([t.get("calls", 0) for t in tok]),
        "seconds": _avg([t.get("seconds", 0) for t in tok if t.get("seconds") is not None]),
    }


def _cost(tokens_in: float, tokens_out: float, ref: str, prices: dict) -> float:
    price = prices.get(ref or "", {})
    return tokens_in / 1e6 * price.get("input", 0) + tokens_out / 1e6 * price.get("output", 0)


def estimate(items: list[dict], *, mode: str, clasico: str | None, agents: list[str] | None,
             use_skills: bool | None, lore_chars: list[int] | None = None, lore_spent: dict | None = None) -> dict:
    cfg = config.load_json("unit.json")
    prices = cfg.get("claude_prices_usd_per_mtok", {})
    use = bool(cfg.get("use_skills", True) if use_skills is None else use_skills)
    defined, _ = extra_agents.load(cfg)
    by_id = {a["id"]: a for a in defined}
    tipo = clasicos.get(clasico) if mode == "clasico" and clasico else None
    if agents is None:
        agents = (tipo or {}).get("agentes") or [a["id"] for a in defined if a["enabled"]]
    chosen = [a for a in agents if a in by_id and a != "lorista"]
    template_skills = (tipo or {}).get("skills") or {}
    always = skills.always(cfg, mode, list(config.ROLES) + list(by_id))

    def skill_tokens(role: str, own: list[str] | None) -> int:
        names = skills.role_names(own, template_skills.get(role), use, always.get(role))
        return skills.block_tokens(skills.for_role(names)[0])

    done = _done(items)
    group, label = reference_group(done, mode, (tipo or {}).get("id"))
    if not group:
        return {"corridas": 0, "grupo": "", "sin_datos": True}

    parts, missing, notes = [], [], []

    def add(name: str, tokens_in: float, tokens_out: float, ref: str, seconds: float = 0.0, **extra) -> None:
        parts.append({"nombre": name, "tokens": round(tokens_in + tokens_out), "entrada": round(tokens_in),
                      "salida": round(tokens_out), "usd": round(_cost(tokens_in, tokens_out, ref, prices), 4),
                      "segundos": round(seconds), **extra})

    bible_tokens = 0
    if lore_chars and sum(lore_chars) > 0:
        est = lore.estimate(lore_chars)
        bible_tokens = est["planner"]
        lorista = by_id.get("lorista") or {}
        if lore_spent:
            spent_in, spent_out = int(lore_spent.get("entrada") or 0), int(lore_spent.get("salida") or 0)
            add("lorista", spent_in, spent_out, lorista.get("claude_reference", ""), 0, ya_gastados=True)
            notes.append("los tokens del lorista ya se gastaron al crear la biblia")
        else:
            seconds = _role_average(done, "lorista")
            add("lorista", est["entrada"], est["salida"], lorista.get("claude_reference", ""),
                seconds["seconds"] if seconds["runs"] else 0)
            if not seconds["runs"]:
                notes.append("sin corridas con lorista: su tiempo no está en la cuenta")

    for role in config.ROLES:
        avg = _role_average(group, role)
        extra_in = skill_tokens(role, cfg["roles"][role].get("skills")) * avg["calls"]
        extra_in += bible_tokens if role == "planner" else 0
        add(role, avg["input"] + extra_in, avg["output"], cfg["roles"][role].get("claude_reference", ""))

    base_seconds = _avg([max(0.0, m.get("duration_s", 0) - sum(t.get("seconds", 0) or 0 for r, t in m["tokens"].items()
                                                              if r not in config.ROLES))
                         for m in group])
    extra_seconds = 0.0
    for agent_id in chosen:
        agent = by_id[agent_id]
        avg = _role_average(done, agent_id)
        if not avg["runs"]:
            missing.append(agent_id)
            continue
        extra_in = skill_tokens(agent_id, agent.get("skills")) * avg["calls"]
        add(agent_id, avg["input"] + extra_in, avg["output"], agent.get("claude_reference", ""), avg["seconds"],
            corridas=avg["runs"])
        extra_seconds += avg["seconds"]
    lore_seconds = sum(p["segundos"] for p in parts if p["nombre"] == "lorista")
    return {
        "corridas": len(group),
        "grupo": label,
        "tokens": sum(p["tokens"] for p in parts),
        "usd": round(sum(p["usd"] for p in parts), 4),
        "segundos": round(base_seconds + extra_seconds + lore_seconds),
        "skills": use,
        "partes": parts,
        "sin_datos": missing,
        "notas": notes,
    }
