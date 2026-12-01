"""Experimento de skills: corre plantillas de «Crea un clásico» en varios skills_modo y resume cada corrida.

    python -m pruebas.experimento_skills --modos mixto,fijas,ninguna --plantillas laberinto,invasores \\
        --planner gemini:gemini-3.8-flash --developer gemini:gemini-3.7-flash --tester gemini:gemini-3.5-flash-lite \\
        --reviewer gemini:gemini-3.8-flash --playtester gemini:gemini-3.5-flash-lite
    python -m pruebas.experimento_skills --demo --confirmar         # lo mismo con el modelo demo, sin API
    python -m pruebas.experimento_skills --perfil groq-pago --modos mixto,fijas,ninguna --plantillas laberinto
        # gpt-oss-120b de Groq (plan pago) en todos los roles: imprime el plan y, con --confirmar, arranca
    python -m pruebas.experimento_skills --perfil anthropic --plantillas laberinto,invasores,bloques-que-caen \
        --repeticiones 3 --tope 25
        # Opus, Sonnet y Haiku 5.5 (de pago): imprime el plan; con --confirmar arranca si el estimado no pasa el tope

Antes de empezar imprime el plan: cuántas corridas son, los tokens estimados y el costo en US$ (pruebas/perfiles.py), y
solo arranca con --confirmar. Perfiles (pruebas/perfiles.py; un --rol explícito cambia ese rol): groq-pago,
anthropic y openai. --sin-reintentos-503 no reintenta los errores del proveedor (503 y 529). --repeticiones N repite
cada combinación (por defecto 1).

Tope de gasto (--tope, US$, por defecto 25): si el costo estimado pasa el tope, no arranca. Durante el experimento suma
el costo real de cada corrida y se detiene al llegar al tope; la corrida en curso se corta ahí.

Crea cada corrida como la interfaz en la vista «Rápido»: Normal + Clásico, los primeros controles y el tema
por defecto, los agentes de la plantilla (el playtester) y use_skills como en config/unit.json. Los modelos se
eligen aquí; config/unit.json no cambia. Dentro de este proceso se apaga el modelo de respaldo, para que
ninguna solicitud cambie de modelo a mitad del experimento.

El orden es modo por modo y, dentro, plantilla por plantilla. Si una corrida termina por el límite de un
modelo (429 o límite diario) o porque el proveedor no responde (503 tras los reintentos), el experimento se
detiene y lo dice: no cambia de modelo ni de proveedor. --saltar N lo retoma desde la combinación N+1.
El resumen de cada corrida queda en la salida y en runs/<id>/metrics.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from app import clasicos, config
from pruebas import perfiles

ROLES = ("planner", "developer", "tester", "reviewer", "playtester")


def patch_config() -> None:
    """Sin modelo de respaldo dentro de este proceso (config/unit.json no se toca)."""
    original = config.load_json

    def load_json(name: str):
        data = original(name)
        if name == "unit.json":
            data = {**data, "fallback_model": ""}
        return data

    config.load_json = load_json


def request_for(tipo_id: str, models: dict, mode: str):
    from app.main import RunRequest
    tipo = clasicos.get(tipo_id)
    if not tipo:
        raise SystemExit(f"no hay una plantilla «{tipo_id}»")
    opts = clasicos.normalize_choice(tipo, None)
    prompt = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts),
                              clasicos.load_sections()[0]) if tipo.get("plantilla") else tipo["prompt"]
    return RunRequest(prompt=prompt, models=models, mode="clasico", clasico=tipo_id, opciones=opts,
                      skills_modo=mode)


def summary(m: dict) -> dict:
    crit = m.get("criterios") or {}
    detail = (crit.get("detalle") or {}).values()
    measured = [d for d in detail if d.get("auto")]
    reads = {r: [f"{x['nombre']} (v{x['vuelta']}, ≈{x['tokens']})" for x in (s.get("leidas") or [])]
             for r, s in (m.get("skills") or {}).items() if s.get("leidas")}
    catalog = {r: len(s.get("catalogo") or []) for r, s in (m.get("skills") or {}).items() if s.get("catalogo")}
    return {
        "corrida": m.get("run_id"), "plantilla": m.get("clasico"), "modo": m.get("skills_modo"),
        "estado": m.get("status"), "aprobada": m.get("approved"), "vueltas": m.get("rounds"),
        # Criterios que mide el código en la versión final: cuántos pasan de los que se midieron.
        "criterios_auto": f"{sum(1 for d in measured if d['auto'] == 'pasa')}/{len(measured)}",
        "pct_auto": crit.get("pct_auto"), "pct": crit.get("pct"),
        "tokens": m.get("tokens_total"), "segundos": m.get("duration_s"),
        "catalogo": catalog, "leidas": reads,
        "pedidos_de_skills": {r: s.get("pedidos_de_skills") for r, s in (m.get("skills") or {}).items()
                              if s.get("pedidos_de_skills")},
        "huellas": {k: f"{'sí' if v['presente'] else 'no'} ({v['developer']})" for k, v in (m.get("huellas") or {}).items()},
        "costo_usd": m.get("costo_real_usd"),
        "error": m.get("error"),
    }


def stop_reason(m: dict) -> str:
    """Si la corrida terminó por el cupo de un modelo (429, límite diario) o porque el proveedor no responde
    (503 de alta demanda tras los reintentos), el motivo: seguir solo gastaría pedidos."""
    error = str(m.get("error") or "")
    if m.get("status") != "error":
        return ""
    if "límite" in error or "429" in error or "quota" in error.lower():
        return f"un modelo se quedó sin cupo · {error}"
    limits = [i for i in m.get("issues") or [] if i.get("kind") == "rate_limit"]
    if limits:
        return f"un modelo se quedó sin cupo · {limits[-1]['role']}: {limits[-1]['detail']}"
    if "(503)" in error or "(500)" in error or "(529)" in error or "tiempo de espera" in error:
        return f"el proveedor no responde (se puede retomar con --saltar) · {error}"
    if "saldo" in error or "clave inválida" in error:  # proveedores de pago: sin saldo o sin permiso
        return f"problema con la cuenta del proveedor · {error}"
    return ""


async def main_async(args) -> int:
    if args.demo:
        models = {r: "demo:simulado" for r in ROLES}
    else:
        base, _, problem = await perfiles.resolve(args.perfil, ROLES) if args.perfil else ({}, "", "")
        if problem:
            print(f"✗ no corre: {problem}", flush=True)
            return 1
        models = {r: getattr(args, r) or base.get(r, "") for r in ROLES}
    tipos = [t for t in args.plantillas.split(",") if t]
    bad = [t for t in tipos if not clasicos.get(t)]
    if bad:
        raise SystemExit(f"plantillas que no existen: {', '.join(bad)}")
    reps = max(1, args.repeticiones)
    combos = [(mode, tipo) for _ in range(reps) for mode in args.modos.split(",") for tipo in tipos]
    todo = combos[args.saltar:]
    plan = perfiles.print_plan([{"plantilla": t, "skills_modo": m} for m, t in todo], models,
                               perfil=None if args.demo else args.perfil, key="skills_modo",
                               title=f"{len(todo)} corridas ({len(args.modos.split(','))} modos × {len(tipos)} plantillas"
                                     + (f" × {reps} repeticiones" if reps > 1 else "") + ")", tope=args.tope)
    blocked = perfiles.over_budget(plan, args.tope)
    if blocked:
        print(f"✗ {blocked}", flush=True)
        return 1
    if not args.confirmar:
        print("No arrancó: para correrlo, agrega --confirmar.", flush=True)
        return 0
    if not args.demo:
        missing = perfiles.missing_keys(models)
        if missing:
            print("✗ no corre: " + "; ".join(missing), flush=True)
            return 1
    patch_config()
    if args.sin_reintentos_503:
        from app.unit import orchestrator
        orchestrator.NO_RETRY_KINDS = {"server"}
    from app import main as server
    from app.unit import orchestrator
    results = []
    spent = 0.0
    for i, (mode, tipo) in enumerate(todo, args.saltar + 1):
        if spent >= args.tope:
            print(f"✗ se detiene antes de la combinación {i}: se llegó al tope de gasto (US${spent:.2f} de "
                  f"US${args.tope:.2f}) · para retomar: --saltar {i - 1} (y otro --tope)", flush=True)
            return 3
        orchestrator.COST_LIMIT_USD = args.tope - spent  # la corrida se corta si llega al tope
        req = request_for(tipo, models, mode)
        created = await server.create_run(req)
        run = server.manager.get(created["run_id"])
        print(f"→ {tipo} · {mode} · {created['run_id']}", flush=True)
        await run.task
        m = json.loads((run.folder / "metrics.json").read_text(encoding="utf-8"))
        row = summary(m)
        results.append(row)
        spent += row["costo_usd"] or 0.0
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if row["costo_usd"] is not None:
            print(f"  gastado: US${spent:.4f} de US${args.tope:.2f}", flush=True)
        problem = stop_reason(m)
        if problem:
            print(f"✗ se detiene: {problem} · para retomar: --saltar {i - 1}", flush=True)
            orchestrator.COST_LIMIT_USD = None
            return 2
        if spent >= args.tope or "tope de gasto" in str(m.get("error") or ""):
            print(f"✗ se detiene en la combinación {i}: se llegó al tope de gasto (US${spent:.2f} de US${args.tope:.2f})"
                  f" · para retomar: --saltar {i - 1} (y otro --tope)", flush=True)
            orchestrator.COST_LIMIT_USD = None
            return 3
    orchestrator.COST_LIMIT_USD = None
    print("✓ terminado", flush=True)
    return 0


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--modos", default="mixto,fijas,ninguna")
    parser.add_argument("--plantillas", default="laberinto,invasores")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--saltar", type=int, default=0, help="empieza desde la combinación N+1 (para retomar)")
    parser.add_argument("--repeticiones", type=int, default=1, help="cuántas veces se repite cada combinación")
    parser.add_argument("--perfil", choices=sorted(perfiles.PERFILES), default=None,
                        help="modelos de un perfil (groq-pago: gpt-oss-120b en Groq; anthropic: Opus, Sonnet y Haiku "
                             "5.5; openai: los modelos de la cuenta con precio)")
    parser.add_argument("--tope", type=float, default=perfiles.TOPE_USD,
                        help="tope de gasto en US$ (por defecto 25): no arranca si el estimado lo pasa y se detiene al "
                             "llegar")
    parser.add_argument("--confirmar", action="store_true", help="arranca después de imprimir el plan")
    parser.add_argument("--sin-reintentos-503", action="store_true",
                        help="no reintenta los errores del proveedor (503): la corrida se corta")
    for role in ROLES:
        parser.add_argument(f"--{role}", default="")
    args = parser.parse_args()
    if not args.demo and not args.perfil and not all(getattr(args, r) for r in ROLES):
        parser.error("faltan modelos: --perfil (anthropic, openai o groq-pago), --demo o --planner, --developer, "
                     "--tester, --reviewer y --playtester")
    sys.exit(asyncio.run(main_async(args)))


if __name__ == "__main__":
    main()
