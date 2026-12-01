"""Perfiles de modelos, plan con costo estimado y tope de gasto para los experimentos (experimento_metodos.py y
experimento_skills.py).

Perfiles (`--perfil`):
- `groq-pago`: `groq:openai/gpt-oss-120b` en todos los roles. Con la cascada, el modelo barato es el de
  config/metodos.json (`groq:openai/gpt-oss-20b`), también en Groq.
- `anthropic`: el `claude_reference` de cada rol en config/unit.json: planner `claude-opus-5-5`, developer
  `claude-sonnet-5-5`, y tester, reviewer y playtester `claude-haiku-5-5`. Con la cascada, el barato es Haiku.
- `openai`: los modelos de la cuenta (se leen de la API: hace falta OPENAI_API_KEY) que tienen precio en
  config/providers.json: el más caro para planner y developer, y el más barato para el resto y para la cascada. Sin
  clave, o sin ningún modelo con precio en la cuenta, lo dice y no corre.
Los experimentos apagan el modelo de respaldo, así que ninguna solicitud cambia de proveedor.

Antes de arrancar, el experimento imprime el plan: cuántas corridas son, los tokens estimados y el costo en US$, y
solo arranca con --confirmar. Los tokens salen de app/estimar.py (las corridas terminadas de runs/ con el mismo modelo
en el developer y el mismo método o modo de skills; si no hay con ese modelo, las de otros modelos, y lo dice); si no hay
ninguna, de la referencia de la academia (≈46.000 tokens por corrida). Con 2 o 3 versiones en paralelo se suma una
llamada del developer por versión extra; con la cascada, la primera llamada del developer se cobra al precio del modelo
barato. El costo usa los precios de config/providers.json (Anthropic, OpenAI) o, si no hay, `precios_usd_por_mtok` de
config/unit.json (Groq pago), y no descuenta la caché: es un estimado por lo alto.

**Tope de gasto** (`--tope`, por defecto US$25): si el estimado pasa el tope, el experimento no arranca (ni con
--confirmar). Durante el experimento suma el costo real de cada corrida (metrics.json → costo_real_usd) y le pasa al
orquestador lo que queda (orchestrator.COST_LIMIT_USD): una corrida que llega al tope se corta ahí (estado «budget») y
el experimento se detiene.
"""
from __future__ import annotations

from app import config, estimar, metodos, precios
from app.unit import metrics

PERFILES = {
    "groq-pago": {
        "modelo": "groq:openai/gpt-oss-120b",
        "descripcion": "groq:openai/gpt-oss-120b en todos los roles, sin modelo de respaldo (plan pago de Groq)",
    },
    "anthropic": {
        "descripcion": "Anthropic: planner claude-opus-5-5, developer claude-sonnet-5-5; tester, reviewer y playtester "
                       "claude-haiku-5-5 (claude_reference de config/unit.json); cascada con claude-haiku-5-5",
    },
    "openai": {
        "descripcion": "OpenAI: los modelos de la cuenta con precio en config/providers.json (POR VERIFICAR): el más caro "
                       "para planner y developer, el más barato para el resto y la cascada",
    },
}
REFERENCIA = {"entrada": 37_000, "salida": 9_000}  # ≈46.000 tokens por corrida (academia: 3,7 M para 80 corridas)
TOPE_USD = 25.0


def claude_reference(role: str) -> str:
    cfg = config.load_json("unit.json")
    own = (cfg.get("roles") or {}).get(role) or next((a for a in cfg.get("agents") or [] if a.get("id") == role), {})
    return str(own.get("claude_reference") or "claude-haiku-5-5")


def models_for(perfil: str, roles: tuple[str, ...]) -> dict[str, str]:
    """Los modelos de un perfil fijo (groq-pago, anthropic). El de openai se lee de la API: resolve()."""
    if perfil == "groq-pago":
        return {r: PERFILES[perfil]["modelo"] for r in roles}
    if perfil == "anthropic":
        return {r: f"anthropic:{claude_reference(r)}" for r in roles}
    raise ValueError(f"el perfil {perfil} lee los modelos de la API: usa resolve()")


async def resolve(perfil: str, roles: tuple[str, ...]) -> tuple[dict[str, str], str, str]:
    """(modelos por rol, modelo barato para la cascada, problema). Si hay un problema (sin clave, sin modelos con precio),
    los modelos van vacíos y el experimento no corre."""
    if perfil == "groq-pago":
        return models_for(perfil, roles), "", ""
    if perfil == "anthropic":
        return models_for(perfil, roles), "anthropic:claude-haiku-5-5", ""
    if perfil == "openai":
        from app.models import Registry
        config.reload_env()
        client = Registry().clients.get("openai")
        if client is None or not client.available():
            return {}, "", ("falta OPENAI_API_KEY en .env: el perfil openai lee los modelos de la cuenta y, sin clave, no "
                            "corre (no se inventan nombres)")
        ids = [m.id for m in await client.list_models()]
        priced = [(p["entrada"] + p["salida"], m) for m in ids if (p := precios.find(m)) is not None]
        if not priced:
            return {}, "", ("la cuenta no tiene ningún modelo con precio en config/providers.json (GPT-6 Sol o Luna). "
                            f"Modelos de chat en la cuenta: {', '.join(ids[:30]) or 'ninguno'}. Elige con --planner, "
                            "--developer, --tester, --reviewer y --playtester, y agrega su precio para el tope")
        capable = sorted(priced, key=lambda x: (-x[0], x[1]))[0][1]
        cheap = sorted(priced, key=lambda x: (x[0], x[1]))[0][1]
        heavy = ("planner", "developer")
        return {r: capable if r in heavy else cheap for r in roles}, cheap, ""
    raise ValueError(f"perfil desconocido: {perfil}")


def missing_keys(models: dict) -> list[str]:
    """Los proveedores de los modelos elegidos que no tienen su clave en .env (con eso el experimento no corre)."""
    from app.models import Registry
    config.reload_env()
    registry, out = Registry(), []
    for model in sorted(set(models.values())):
        client = registry.clients.get(model.split(":", 1)[0])
        if client is None:
            out.append(f"{model}: proveedor desconocido")
        elif not client.available():
            out.append(f"{model}: {client.missing_reason()}")
    return out


def _price(model: str) -> dict:
    return precios.find(model, reference=True) or {}


def estimate_run(items: list[dict], *, tipo: str, models: dict, metodo: dict | None = None,
                 skills_modo: str | None = None) -> dict:
    """Tokens (entrada y salida) y US$ estimados de una corrida de «Crea un clásico»."""
    est = estimar.estimate(items, mode="clasico", clasico=tipo, agents=None, use_skills=None, models=models,
                           metodo=metodo, skills_modo=skills_modo)
    method = metodos.resolve(metodo, "clasico")
    notes = []
    if not est.get("corridas"):
        rows = {"developer": {"entrada": REFERENCIA["entrada"], "salida": REFERENCIA["salida"], "llamadas": 2}}
        notes.append("sin corridas de referencia: ≈46.000 tokens por corrida (academia)")
    else:
        rows = {p["nombre"]: dict(p) for p in est["partes"]}
        if est.get("otro_modelo"):
            notes.append(f"no hay corridas con {est.get('modelo')} en el developer: los tokens salen de corridas con otros "
                         "modelos (cada modelo gasta distinto)")
        if est.get("metodo_sin_datos"):
            notes.append(f"sin corridas con «{method['nombre']}»: sale de otros métodos")
    missing: set[str] = set()
    cost = 0.0
    for role, row in rows.items():
        model = models.get(role) or models.get("developer", "")
        n_in, n_out = float(row["entrada"]), float(row["salida"])
        if role == "developer":
            calls = max(1.0, float(row.get("llamadas") or 2))
            per_in, per_out = n_in / calls, n_out / calls
            versions = int(method.get("versiones_paralelas") or 1)
            n_in += (versions - 1) * per_in
            n_out += (versions - 1) * per_out
            row["entrada"], row["salida"] = n_in, n_out
            if method.get("cascada") == "si":
                cheap = method.get("modelo_barato") or ""
                p = _price(cheap)
                if not p:
                    missing.add(cheap)
                # La primera llamada de cada versión, con el modelo barato; el resto, con el elegido.
                cost += (versions * per_in * p.get("entrada", 0) + versions * per_out * p.get("salida", 0)) / 1e6
                n_in -= versions * per_in
                n_out -= versions * per_out
        p = _price(model)
        if not p:
            missing.add(model)
        cost += (n_in * p.get("entrada", 0) + n_out * p.get("salida", 0)) / 1e6
    entrada = sum(float(r["entrada"]) for r in rows.values())
    salida = sum(float(r["salida"]) for r in rows.values())
    if missing:
        notes.append(f"sin precio para {', '.join(sorted(missing))} (config/providers.json o precios_usd_por_mtok de "
                     "config/unit.json): cuenta 0")
    return {"entrada": round(entrada), "salida": round(salida), "tokens": round(entrada + salida), "usd": cost,
            "notas": notes}


def print_plan(combos: list[dict], models: dict, *, perfil: str | None, key: str, title: str,
               tope: float | None = None) -> dict:
    """Imprime el plan del experimento (corridas, tokens y US$ estimados, por `key`) y lo devuelve."""
    items = metrics.load_all({})
    cache: dict[tuple, dict] = {}
    groups: dict[str, dict] = {}
    notes: list[str] = []
    for c in combos:
        k = (c["plantilla"], c.get("metodo_id"), c.get("skills_modo"))
        if k not in cache:
            cache[k] = estimate_run(items, tipo=c["plantilla"], models=models, metodo=c.get("metodo"),
                                    skills_modo=c.get("skills_modo"))
            notes += [n for n in cache[k]["notas"] if n not in notes]
        e = cache[k]
        g = groups.setdefault(str(c[key]), {"corridas": 0, "entrada": 0, "salida": 0, "usd": 0.0})
        g["corridas"] += 1
        g["entrada"] += e["entrada"]
        g["salida"] += e["salida"]
        g["usd"] += e["usd"]
    total = {k: sum(g[k] for g in groups.values()) for k in ("corridas", "entrada", "salida", "usd")}
    who = PERFILES[perfil]["descripcion"] if perfil else " · ".join(f"{r}: {m}" for r, m in models.items())
    fmt = lambda n: f"{n:,.0f}".replace(",", ".")  # noqa: E731
    print(f"PLAN · {title}", flush=True)
    print(f"  modelos: {who}", flush=True)
    if perfil == "openai":
        print("  " + " · ".join(f"{r}: {m}" for r, m in models.items()), flush=True)
    head = f"  {key:<16} {'corridas':>8} {'tokens/corrida':>15} {'tokens':>12} {'US$':>8}"
    print(head + "\n  " + "-" * (len(head) - 2), flush=True)
    for name, g in groups.items():
        tokens = g["entrada"] + g["salida"]
        print(f"  {name:<16} {g['corridas']:>8} {fmt(tokens / g['corridas']):>15} {fmt(tokens):>12} {g['usd']:>8.2f}",
              flush=True)
    print(f"  {'total':<16} {total['corridas']:>8} {'':>15} {fmt(total['entrada'] + total['salida']):>12} "
          f"{total['usd']:>8.2f}", flush=True)
    print(f"  ≈{fmt(total['entrada'] + total['salida'])} tokens (entrada {fmt(total['entrada'])} · salida "
          f"{fmt(total['salida'])}) · ≈US${total['usd']:.2f}", flush=True)
    cheap = {metodos.resolve(c.get("metodo"), "clasico").get("modelo_barato") for c in combos}
    used = sorted({m for m in models.values()} | {m for m in cheap if m})
    shown = []
    for m in used:
        p = precios.find(m, reference=True)
        if p and not m.startswith("demo:"):
            shown.append(f"{m} US${p['entrada']:g}/{p['salida']:g}" + (" (POR VERIFICAR)" if p.get("por_verificar") else ""))
    if shown:
        print("  precios por millón, entrada/salida (config/providers.json; Groq: config/unit.json): " + "; ".join(shown),
              flush=True)
    print("  estimado con app/estimar.py (corridas terminadas de runs/), sin descontar la caché: por lo alto", flush=True)
    for n in notes:
        print(f"  · {n}", flush=True)
    if tope is not None:
        print(f"  tope de gasto: US${tope:.2f} · el estimado es el {100 * total['usd'] / tope:.0f} % del tope"
              if tope > 0 else "  tope de gasto: US$0", flush=True)
    return {**total, "grupos": groups}


def over_budget(plan: dict, tope: float) -> str:
    """Por qué no arranca si el estimado pasa el tope (vacío si no lo pasa)."""
    if plan["usd"] > tope:
        return (f"el costo estimado (≈US${plan['usd']:.2f}) pasa el tope (US${tope:.2f}): no arranca. Baja las corridas "
                "(--repeticiones, --plantillas, --metodos o --modos) o sube --tope.")
    return ""
