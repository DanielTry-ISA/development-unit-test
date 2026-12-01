"""Experimento de métodos de desarrollo: corre plantillas de «Crea un clásico» con varios métodos y los compara
en tokens por juego aprobado.

    python -m pruebas.experimento_metodos --metodos completo,un_developer,juez_final,eficiente,investigacion \\
        --plantillas laberinto --repeticiones 3 \\
        --planner gemini:gemini-3.8-flash --developer gemini:gemini-3.7-flash --tester gemini:gemini-3.5-flash-lite \\
        --reviewer gemini:gemini-3.8-flash --playtester gemini:gemini-3.5-flash-lite
    python -m pruebas.experimento_metodos --demo --confirmar        # lo mismo con el modelo demo, sin API
    python -m pruebas.experimento_metodos --perfil groq-pago --plantillas laberinto,serpiente --repeticiones 3
        # gpt-oss-120b de Groq (plan pago) en todos los roles: imprime el plan y, con --confirmar, arranca
    python -m pruebas.experimento_metodos --perfil anthropic --plantillas laberinto,invasores,bloques-que-caen \
        --repeticiones 3 --tope 25
        # Opus, Sonnet y Haiku 5.5 (de pago): imprime el plan; con --confirmar arranca si el estimado no pasa el tope

Antes de empezar imprime el plan: cuántas corridas son, los tokens estimados y el costo en US$ (pruebas/perfiles.py), y
solo arranca con --confirmar. Perfiles (pruebas/perfiles.py; un --rol explícito cambia ese rol): groq-pago
(gpt-oss-120b en todos los roles), anthropic (planner Opus 5.5, developer Sonnet 5.5, el resto Haiku 5.5) y openai (los
modelos de la cuenta con precio: hace falta OPENAI_API_KEY). Con la cascada, el modelo barato es el del perfil, el de
config/metodos.json o --modelo-barato. --sin-reintentos-503 no reintenta los errores del proveedor (503 y 529): la
corrida se corta y el experimento se detiene.

Tope de gasto (--tope, US$, por defecto 25): si el costo estimado pasa el tope, no arranca. Durante el experimento suma
el costo real de cada corrida (con los precios de config/providers.json) y se detiene al llegar al tope; la corrida en
curso se corta ahí. Antes de arrancar comprueba que estén las claves de los proveedores.

Crea cada corrida como la interfaz en la vista «Rápido»: Normal + Clásico, los primeros controles y el tema por
defecto, los agentes de la plantilla (el playtester) y las skills como en config/unit.json. Los modelos se eligen
aquí, iguales para todos los métodos; config/unit.json no cambia. Dentro de este proceso se apaga el modelo de
respaldo, para que ninguna solicitud cambie de modelo a mitad del experimento.

El orden alterna los métodos: repetición por repetición, plantilla por plantilla y, dentro, método por método.
Así, si se corta, cada método tiene casi las mismas corridas. Si una corrida termina por el límite de un modelo
(429 o límite diario) o porque el proveedor no responde (503 o tiempo agotado tras los reintentos), el
experimento se detiene y lo dice: no cambia de modelo ni de proveedor. --saltar N lo retoma desde la combinación
N+1. --reintentos N cambia cuántas veces reintenta el orquestador un 429 o un 503 dentro de este proceso (por
defecto, los de siempre: 4); con el plan gratis de Gemini, cada reintento gasta cupo.

Al final imprime una tabla por método con las corridas de esta ejecución: corridas, aprobadas, vueltas,
% de criterios automáticos cumplidos, tokens promedio, tokens por juego aprobado y tiempo. La misma tabla, con
todas las corridas, está en la pestaña de métricas.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from app import clasicos, config, metodos
from pruebas import perfiles

ROLES = ("planner", "developer", "tester", "reviewer", "playtester")


def patch_config(retries: int | None) -> None:
    """Sin modelo de respaldo dentro de este proceso (config/unit.json no se toca) y, si se pide, menos reintentos."""
    original = config.load_json

    def load_json(name: str):
        data = original(name)
        if name == "unit.json":
            data = {**data, "fallback_model": ""}
        return data

    config.load_json = load_json
    if retries is not None:
        from app.unit import orchestrator
        orchestrator.RETRY_DELAYS = orchestrator.RETRY_DELAYS[:max(0, retries)]


def request_for(tipo_id: str, models: dict, method: str, cheap: str = ""):
    from app.main import RunRequest
    tipo = clasicos.get(tipo_id)
    if not tipo:
        raise SystemExit(f"no hay una plantilla «{tipo_id}»")
    opts = clasicos.normalize_choice(tipo, None)
    prompt = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts),
                              clasicos.load_sections()[0]) if tipo.get("plantilla") else tipo["prompt"]
    return RunRequest(prompt=prompt, models=models, mode="clasico", clasico=tipo_id, opciones=opts,
                      metodo=method_request(method, cheap))


def method_request(method: str, cheap: str = "") -> dict:
    return {"id": method, **({"modelo_barato": cheap} if cheap else {})}


def summary(m: dict) -> dict:
    crit = m.get("criterios") or {}
    measured = [d for d in (crit.get("detalle") or {}).values() if d.get("auto")]
    method = metodos.of_run(m)
    patches = m.get("parches") or {}
    verdict = m.get("jueces_al_final") or {}
    calls = {r: t.get("calls", 0) for r, t in (m.get("tokens") or {}).items() if t.get("calls")}
    return {
        "corrida": m.get("run_id"), "plantilla": m.get("clasico"), "metodo": method.get("id"),
        "interruptores": metodos.signature(method),
        "estado": m.get("status"), "aprobada": m.get("approved"), "vueltas": m.get("rounds"),
        # Criterios que mide el código en la versión final: cuántos pasan de los que se midieron.
        "criterios_auto": f"{sum(1 for d in measured if d['auto'] == 'pasa')}/{len(measured)}",
        "pct_auto": crit.get("pct_auto"),
        "tokens": m.get("tokens_total"), "segundos": m.get("duration_s"),
        "llamadas": calls,
        "spec": m.get("spec_origen"),
        "parches": ({k: patches.get(k) for k in ("vueltas", "aplicados", "no_aplicaron", "archivo_completo_en_vez")}
                    if patches else None),
        "jueces_al_final": ({k: verdict.get(k) for k in ("jueces", "aprobado", "rechazo", "capturas", "vuelta_extra")}
                            if verdict else None),
        # Mejoras opcionales: qué modelo hizo la versión final con la cascada y qué versión paralela se eligió.
        "cascada": ({k: (m.get("cascada") or {}).get(k) for k in ("escalo", "escalo_en_vuelta", "modelo_version_final")}
                    if m.get("cascada") else None),
        "versiones": ({"elegida": m["versiones_paralelas"].get("elegida"),
                       "criterios": [f"{c.get('letra')}: {c.get('pasan')}/{c.get('medidos')}"
                                     for c in m["versiones_paralelas"].get("candidatas") or []]}
                      if m.get("versiones_paralelas") else None),
        "costo_usd": m.get("costo_real_usd"),
        "error": m.get("error"),
    }


def stop_reason(m: dict) -> str:
    """Si la corrida terminó por el cupo de un modelo (429, límite diario) o porque el proveedor no responde
    (503 de alta demanda o tiempo agotado tras los reintentos), el motivo: seguir solo gastaría pedidos."""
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


def table(rows: list[dict]) -> str:
    """Una fila por método con las corridas de esta ejecución (las terminadas, aprobadas o no)."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["metodo"], []).append(r)
    paid = any(r.get("costo_usd") is not None for r in rows)
    head = (f"{'método':<16} {'corridas':>8} {'aprob.':>7} {'vueltas':>8} {'crit.auto':>9} {'tokens':>9} {'tok/aprob.':>11} "
            f"{'tiempo':>8}" + (f" {'US$':>8} {'US$/aprob.':>10}" if paid else ""))
    lines = [head, "-" * len(head)]
    for mid, group in by.items():
        done = [r for r in group if r["estado"] in ("approved", "not_approved")]
        if not done:
            lines.append(f"{mid:<16} {len(group):>8}   sin corridas terminadas")
            continue
        n, ok = len(done), sum(1 for r in done if r["aprobada"])
        pct = [r["pct_auto"] for r in done if r["pct_auto"] is not None]
        tokens = sum(r["tokens"] or 0 for r in done)
        per_ok = f"{tokens / ok:,.0f}" if ok else "—"
        spent = sum(r.get("costo_usd") or 0 for r in done)
        money = (f" {spent / n:>8.4f} {(f'{spent / ok:.4f}' if ok else '—'):>10}" if paid else "")
        lines.append(f"{mid:<16} {n:>8} {100 * ok / n:>6.0f}% {sum(r['vueltas'] or 0 for r in done) / n:>8.1f} "
                     f"{(f'{sum(pct) / len(pct):.0f}%' if pct else '—'):>9} {tokens / n:>9,.0f} {per_ok:>11} "
                     f"{sum(r['segundos'] or 0 for r in done) / n:>7.0f}s" + money)
    return "\n".join(lines)


async def models_of(args) -> tuple[dict, str, str]:
    """(modelos por rol, modelo barato del perfil para la cascada, problema que impide correr)."""
    if args.demo:
        return {r: "demo:simulado" for r in ROLES}, "", ""
    base, cheap, problem = await perfiles.resolve(args.perfil, ROLES) if args.perfil else ({}, "", "")
    return {r: getattr(args, r) or base.get(r, "") for r in ROLES}, cheap, problem


async def main_async(args) -> int:
    models, profile_cheap, problem = await models_of(args)
    if problem:
        print(f"✗ no corre: {problem}", flush=True)
        return 1
    known = {m["id"] for m in metodos.load()[0]["metodos"]}
    wanted = [m for m in args.metodos.split(",") if m]
    unknown = [m for m in wanted if m not in known]
    if unknown:
        raise SystemExit(f"métodos que no están en config/metodos.json: {', '.join(unknown)}")
    tipos = [t for t in args.plantillas.split(",") if t]
    bad = [t for t in tipos if not clasicos.get(t)]
    if bad:
        raise SystemExit(f"plantillas que no existen: {', '.join(bad)} (son: {', '.join(t['id'] for t in clasicos.load()[0]['tipos'])})")
    combos = [(rep, tipo, method) for rep in range(1, args.repeticiones + 1) for tipo in tipos for method in wanted]
    cheap = "demo:simulado" if args.demo else (args.modelo_barato or profile_cheap)
    todo = combos[args.saltar:]
    plan = perfiles.print_plan([{"plantilla": t, "metodo": method_request(m, cheap), "metodo_id": m} for _, t, m in todo],
                               models, perfil=None if args.demo else args.perfil, key="metodo_id",
                               title=f"{len(todo)} corridas ({len(wanted)} métodos × {len(tipos)} plantillas × "
                                     f"{args.repeticiones} repeticiones" + (f", desde la {args.saltar + 1}" if args.saltar else "")
                                     + ")", tope=args.tope)
    blocked = perfiles.over_budget(plan, args.tope)
    if blocked:
        print(f"✗ {blocked}", flush=True)
        return 1
    if not args.confirmar:
        print("No arrancó: para correrlo, agrega --confirmar.", flush=True)
        return 0
    if not args.demo:
        cheaps = {metodos.resolve(method_request(m, cheap), "clasico").get("modelo_barato") for m in wanted
                  if metodos.resolve(method_request(m, cheap), "clasico").get("cascada") == "si"}
        missing = perfiles.missing_keys({**models, **{f"cascada{i}": c for i, c in enumerate(sorted(cheaps)) if c}})
        if missing:
            print("✗ no corre: " + "; ".join(missing), flush=True)
            return 1
    patch_config(args.reintentos)
    if args.sin_reintentos_503:
        from app.unit import orchestrator
        orchestrator.NO_RETRY_KINDS = {"server"}
    from app import main as server
    from app.unit import orchestrator
    results = []
    code = 0
    spent = 0.0
    for i, (rep, tipo, method) in enumerate(todo, args.saltar + 1):
        if spent >= args.tope:
            print(f"✗ se detiene antes de la combinación {i}: se llegó al tope de gasto (US${spent:.2f} de "
                  f"US${args.tope:.2f})", flush=True)
            print(f"  para retomar: --saltar {i - 1} (y otro --tope)", flush=True)
            code = 3
            break
        orchestrator.COST_LIMIT_USD = args.tope - spent  # la corrida se corta si llega al tope
        req = request_for(tipo, models, method, cheap)
        created = await server.create_run(req)
        run = server.manager.get(created["run_id"])
        print(f"→ {i}/{len(combos)} · {tipo} · {method} · repetición {rep} · {created['run_id']}", flush=True)
        await run.task
        m = json.loads((run.folder / "metrics.json").read_text(encoding="utf-8"))
        row = summary(m)
        results.append(row)
        spent += row["costo_usd"] or 0.0
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if row["costo_usd"] is not None:
            print(f"  gastado: US${spent:.4f} de US${args.tope:.2f}", flush=True)
        problem = stop_reason(m)
        if not problem and (spent >= args.tope or "tope de gasto" in str(m.get("error") or "")):
            problem, code = f"se llegó al tope de gasto (US${spent:.2f} de US${args.tope:.2f})", 3
        if problem:
            print(f"✗ se detiene en la combinación {i}: {problem}", flush=True)
            print(f"  para retomar: --saltar {i - 1}" + (" (y otro --tope)" if code == 3 else ""), flush=True)
            code = code or 2
            break
    orchestrator.COST_LIMIT_USD = None
    if results:
        print("\n" + table(results), flush=True)
    if not code:
        print("✓ terminado", flush=True)
    return code


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--metodos", default="completo,un_developer,juez_final,eficiente,investigacion")
    parser.add_argument("--plantillas", default="laberinto")
    parser.add_argument("--repeticiones", type=int, default=1)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--saltar", type=int, default=0, help="empieza desde la combinación N+1 (para retomar)")
    parser.add_argument("--reintentos", type=int, default=None,
                        help="reintentos del orquestador ante un 429 o un 503 (por defecto, los de siempre)")
    parser.add_argument("--perfil", choices=sorted(perfiles.PERFILES), default=None,
                        help="modelos de un perfil (groq-pago: gpt-oss-120b en Groq; anthropic: Opus, Sonnet y Haiku "
                             "5.5; openai: los modelos de la cuenta con precio)")
    parser.add_argument("--tope", type=float, default=perfiles.TOPE_USD,
                        help="tope de gasto en US$ (por defecto 25): no arranca si el estimado lo pasa y se detiene al "
                             "llegar")
    parser.add_argument("--modelo-barato", default="", help="con la cascada: el modelo barato (proveedor:modelo)")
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
