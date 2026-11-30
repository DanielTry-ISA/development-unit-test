"""Perfiles de modelos y plan con costo estimado para los experimentos (experimento_metodos.py y experimento_skills.py).

Perfil `groq-pago`: `groq:openai/gpt-oss-120b` en todos los roles y sin modelo de respaldo (los experimentos ya lo
apagan). Con la cascada, el modelo barato es el de config/metodos.json (`groq:openai/gpt-oss-20b`), también en Groq.

Antes de arrancar, el experimento imprime el plan: cuántas corridas son, los tokens estimados y el costo en US$, y
solo arranca con --confirmar. Los tokens salen de app/estimar.py (las corridas terminadas de runs/ con el mismo modelo
en el developer y el mismo método o modo de skills); si no hay ninguna, de la referencia de la academia (≈46.000 tokens
por corrida: 3,7 millones para 80 corridas, resources/mejoras-segun-la-academia.md). Con 2 o 3 versiones en paralelo se
suma una llamada del developer por versión extra; con la cascada, la primera llamada del developer se cobra al precio
del modelo barato. El costo usa `precios_usd_por_mtok` de config/unit.json (precios de referencia: revisarlos).
"""
from __future__ import annotations

from app import config, estimar, metodos
from app.unit import metrics

PERFILES = {
    "groq-pago": {
        "modelo": "groq:openai/gpt-oss-120b",
        "descripcion": "groq:openai/gpt-oss-120b en todos los roles, sin modelo de respaldo (plan pago de Groq)",
    },
}
REFERENCIA = {"entrada": 37_000, "salida": 9_000}  # ≈46.000 tokens por corrida (academia: 3,7 M para 80 corridas)


def models_for(perfil: str, roles: tuple[str, ...]) -> dict[str, str]:
    return {r: PERFILES[perfil]["modelo"] for r in roles}


def _price(model: str, prices: dict) -> dict:
    return prices.get(model) or ({"input": 0.0, "output": 0.0} if model.startswith("demo:") else {})


def estimate_run(items: list[dict], *, tipo: str, models: dict, metodo: dict | None = None,
                 skills_modo: str | None = None) -> dict:
    """Tokens (entrada y salida) y US$ estimados de una corrida de «Crea un clásico»."""
    cfg = config.load_json("unit.json")
    prices = cfg.get("precios_usd_por_mtok") or {}
    est = estimar.estimate(items, mode="clasico", clasico=tipo, agents=None, use_skills=None, models=models,
                           metodo=metodo, skills_modo=skills_modo)
    method = metodos.resolve(metodo, "clasico")
    notes = []
    if not est.get("corridas"):
        rows = {"developer": {"entrada": REFERENCIA["entrada"], "salida": REFERENCIA["salida"], "llamadas": 2}}
        notes.append("sin corridas de referencia: ≈46.000 tokens por corrida (academia)")
    else:
        rows = {p["nombre"]: dict(p) for p in est["partes"]}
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
                p = _price(cheap, prices)
                if not p:
                    missing.add(cheap)
                # La primera llamada de cada versión, con el modelo barato; el resto, con el elegido.
                cost += (versions * per_in * p.get("input", 0) + versions * per_out * p.get("output", 0)) / 1e6
                n_in -= versions * per_in
                n_out -= versions * per_out
        p = _price(model, prices)
        if not p:
            missing.add(model)
        cost += (n_in * p.get("input", 0) + n_out * p.get("output", 0)) / 1e6
    entrada = sum(float(r["entrada"]) for r in rows.values())
    salida = sum(float(r["salida"]) for r in rows.values())
    if missing:
        notes.append(f"sin precio para {', '.join(sorted(missing))} (config/unit.json → precios_usd_por_mtok): cuenta 0")
    return {"entrada": round(entrada), "salida": round(salida), "tokens": round(entrada + salida), "usd": cost,
            "notas": notes}


def print_plan(combos: list[dict], models: dict, *, perfil: str | None, key: str, title: str) -> dict:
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
    prices = config.load_json("unit.json").get("precios_usd_por_mtok") or {}
    cheap = {metodos.resolve(c.get("metodo"), "clasico").get("modelo_barato") for c in combos}
    used = sorted({m for m in models.values()} | {m for m in cheap if m})
    shown = [f"{m} US${prices[m]['input']}/{prices[m]['output']} por millón (entrada/salida)" for m in used if m in prices]
    if shown:
        print("  precios de referencia (config/unit.json, revísalos en groq.com/pricing): " + "; ".join(shown), flush=True)
    print("  estimado con app/estimar.py (corridas terminadas de runs/ con el mismo modelo en el developer)", flush=True)
    for n in notes:
        print(f"  · {n}", flush=True)
    return {**total, "grupos": groups}
