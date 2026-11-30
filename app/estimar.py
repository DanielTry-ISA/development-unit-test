"""Costo estimado de una corrida antes de crearla, con los tokens y los tiempos reales de runs/.

Cómo se calcula (POST /api/estimar):
- **Por modelo:** solo cuentan las corridas terminadas (aprobadas o no; sin errores, sin cancelar y sin el
  demo) con el mismo proveedor y modelo en el developer, el rol que más gasta: cada modelo usa otra cantidad
  de tokens, razona o no y tarda distinto. Si no hay ninguna, usa todas y lo dice («calculado con corridas
  de otro modelo»).
- **Grupo de referencia:** dentro de esas, las más parecidas con al menos MIN_GROUP corridas: de la misma
  plantilla; si no alcanzan, del mismo modo; si tampoco, todas las del modelo. Si al final son 1 o 2,
  lo advierte (`pocas`).
- **Roles base** (planner, developer, tester, reviewer): promedio de tokens de entrada, de salida y de
  llamadas en ese grupo. A la entrada se le restan las skills que tuvo cada corrida y se le suman las de
  esta (tokens por llamada de las skills × llamadas promedio): así cuenta prender o apagar `use_skills`.
- **Agentes extra:** el promedio de cada agente en las corridas del modelo en que corrió (si nunca corrió
  con ese modelo, en todas), con sus skills. Si nunca corrió, va en `sin_datos` y no suma.
- **Lore:** los tokens del lorista con la estimación de app/lore.py (o los que ya gastó, si la biblia
  está hecha) y la biblia en el pedido del planner. El tiempo sale de las corridas con lorista.
- **Tiempo:** también por modelo: el promedio de la duración del grupo sin el tiempo de sus agentes extra,
  más el promedio de los agentes extra elegidos.
- **Costo con Claude:** los mismos tokens con los precios de referencia de config/unit.json, según el
  `claude_reference` de cada rol, como en las métricas.
- **Método de desarrollo** (config/metodos.json): dentro del modelo, solo las corridas con el mismo método (las
  anteriores a los métodos cuentan como «Completo»; el personalizado, con los mismos interruptores). Si no hay
  ninguna, sale de las corridas de otros métodos sin los roles que no trabajan con este (planner, reviewer,
  modelo del tester, filtros) y lo dice (`metodo_sin_datos`): ahorros como los parches no están en esa cuenta.
"""
from __future__ import annotations

from . import clasicos, config, lore, metodos
from .unit import agents as extra_agents
from .unit import metrics, skills

FINISHED = metrics.FINISHED
MIN_GROUP = 3  # corridas para que la plantilla o el modo alcancen como grupo propio


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _done(items: list[dict]) -> list[dict]:
    return [m for m in items if m.get("status") in FINISHED and not metrics.is_demo(m) and m.get("tokens")]


def developer_model(m: dict) -> str:
    return str((m.get("models") or {}).get("developer") or "")


def model_pool(done: list[dict], model: str) -> tuple[list[dict], bool]:
    """Las corridas con ese proveedor y modelo en el developer; si no hay, todas (y True: son de otro modelo)."""
    same = [m for m in done if model and developer_model(m) == model]
    return (same, False) if same else (done, bool(model))


def reference_group(done: list[dict], mode: str, tipo_id: str | None) -> tuple[list[dict], str]:
    """Las corridas que sirven de referencia y cómo se llaman en la interfaz: la plantilla o el modo
    cuando tienen al menos MIN_GROUP corridas; si no, todas las que llegan."""
    if mode == "clasico" and tipo_id:
        same = [m for m in done if m.get("mode") == "clasico" and m.get("clasico") == tipo_id]
        if len(same) >= MIN_GROUP:
            return same, "de esta plantilla"
    if mode == "clasico":
        same = [m for m in done if m.get("mode") == "clasico"]
        if len(same) >= MIN_GROUP:
            return same, "de «Crea un clásico»"
    else:
        same = [m for m in done if (m.get("mode") or "libre") == "libre"]
        if len(same) >= MIN_GROUP:
            return same, "de «Libertad creativa»"
    modes = {m.get("mode") or "libre" for m in done}
    return done, "de los dos modos" if len(modes) > 1 else {"clasico": "de «Crea un clásico»"}.get(
        next(iter(modes), ""), "de «Libertad creativa»")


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
             use_skills: bool | None, lore_chars: list[int] | None = None, lore_spent: dict | None = None,
             models: dict | None = None, skills_modo: str | None = None, metodo=None) -> dict:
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

    skill_mode = skills.mode_of(cfg, skills_modo)
    protocol = skills.protocol_of(cfg)

    def skill_tokens(role: str, own: list[str] | None, aliases: list[str] | None = None) -> int:
        """Lo que suman las skills a cada llamada del rol según el modo: las fijas y, con catálogo, el catálogo.
        Las que lea bajo demanda no se saben de antemano y no cuentan."""
        fixed = skills.role_names(own, template_skills.get(role), use, always.get(role))
        loaded = skills.for_role(skills.mode_names(skill_mode, fixed, always.get(role)))[0]
        tokens = skills.block_tokens(loaded)
        if skill_mode in ("bajo_demanda", "mixto"):
            mine = list(always.get(role) or []) + list(template_skills.get(role) or own or [])
            entries = skills.catalog(aliases or [role], mine, {s.name for s in loaded},
                                     int(cfg.get("skills_catalogo_max") or skills.CATALOG_MAX))
            tokens += skills.estimate_tokens(skills.catalog_block(entries, protocol))
        return tokens

    done_all = _done(items)
    model = str((models or {}).get("developer") or cfg["roles"]["developer"].get("default_model") or "")
    done, other_model = model_pool(done_all, model)
    # Método de desarrollo: solo las corridas con el mismo método; si no hay, las de otros métodos sin los roles
    # que no trabajan con este.
    method = metodos.resolve(metodo, mode)
    method_key = metodos.key(method)
    same_method = [m for m in done if metodos.key(metodos.of_run(m)) == method_key]
    method_missing = not same_method
    if same_method:
        done = same_method
    group, label = reference_group(done, mode, (tipo or {}).get("id"))
    if not group:
        return {"corridas": 0, "grupo": "", "sin_datos": True, "modelo": model, "metodo": metodos.label(method)}

    def works(role: str, agent: dict | None = None) -> bool:
        if role == "tester":
            return metodos.tester_model(method)  # sin su modelo, el tester es código: no gasta tokens
        return metodos.participates(method, role, agent)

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
            if not seconds["runs"]:
                seconds = _role_average(done_all, "lorista")
            add("lorista", est["entrada"], est["salida"], lorista.get("claude_reference", ""),
                seconds["seconds"] if seconds["runs"] else 0)
            if not seconds["runs"]:
                notes.append("sin corridas con lorista: su tiempo no está en la cuenta")

    for role in config.ROLES:
        if not works(role):
            continue
        avg = _role_average(group, role)
        extra_in = skill_tokens(role, cfg["roles"][role].get("skills")) * avg["calls"]
        extra_in += bible_tokens if role == "planner" else 0
        add(role, avg["input"] + extra_in, avg["output"], cfg["roles"][role].get("claude_reference", ""),
            llamadas=round(avg["calls"], 2))

    # Sin corridas del método, tampoco cuenta el tiempo del planner ni del reviewer si no trabajan con este.
    skip = {r for r in ("planner", "reviewer") if method_missing and not metodos.participates(method, r)}
    base_seconds = _avg([max(0.0, m.get("duration_s", 0) - sum(t.get("seconds", 0) or 0 for r, t in m["tokens"].items()
                                                              if r not in config.ROLES or r in skip))
                         for m in group])
    extra_seconds = 0.0
    for agent_id in chosen:
        agent = by_id[agent_id]
        if not works(agent_id, agent):
            continue
        avg = _role_average(done, agent_id)
        if not avg["runs"] and not other_model:
            avg = _role_average(done_all, agent_id)
            if avg["runs"]:
                notes.append(f"{agent_id}: de corridas de otro modelo")
        if not avg["runs"]:
            missing.append(agent_id)
            continue
        extra_in = skill_tokens(agent_id, agent.get("skills"),
                                [agent_id] + (["reviewer"] if agent.get("kind") == "gate" else [])) * avg["calls"]
        add(agent_id, avg["input"] + extra_in, avg["output"], agent.get("claude_reference", ""), avg["seconds"],
            corridas=avg["runs"])
        extra_seconds += avg["seconds"]
    lore_seconds = sum(p["segundos"] for p in parts if p["nombre"] == "lorista")
    if other_model:
        notes.insert(0, f"calculado con corridas de otro modelo: no hay ninguna terminada con {model} en el developer")
    if skill_mode in ("bajo_demanda", "mixto"):
        notes.append("cuenta el catálogo de skills, no las que lean los agentes")
    if len(group) <= 2:
        notes.insert(0, f"sale de {len(group)} corrida{'s' if len(group) > 1 else ''}: puede variar mucho")
    if method_missing:
        notes.insert(0, f"sin corridas con el método «{metodos.label(method)}»: sale de corridas de otros métodos, "
                        "sin los roles que no trabajan con este; los parches y la retroalimentación precisa no están "
                        "en la cuenta")
    return {
        "corridas": len(group),
        "grupo": label,
        "modelo": model,
        "otro_modelo": other_model,
        "pocas": len(group) <= 2,
        "tokens": sum(p["tokens"] for p in parts),
        "usd": round(sum(p["usd"] for p in parts), 4),
        "segundos": round(base_seconds + extra_seconds + lore_seconds),
        "skills": use,
        "skills_modo": skill_mode,
        "metodo": metodos.label(method),
        "metodo_id": method["id"],
        "metodo_sin_datos": method_missing,
        "partes": parts,
        "sin_datos": missing,
        "notas": notes,
    }
