"""Banco de pruebas de los esqueletos de código (config/esqueletos/<tipo>.html, app/esqueletos.py), sin API.

    python -m pruebas.probar_esqueletos                    # los 14, en el navegador (≈3 min)
    python -m pruebas.probar_esqueletos --rapido           # sin navegador: espacios, sintaxis, marcas y parecidos
    python -m pruebas.probar_esqueletos --plantillas laberinto,serpiente
    python -m pruebas.probar_esqueletos --todas-las-opciones   # también cada dificultad, ritmo, controles y tema

Cada esqueleto, lleno con Normal + Clásico, el tema por defecto, los primeros controles y el diseño de fábrica, debe:
- tener las zonas «ADAPTA», los ganchos de prueba y las funciones de prueba que piden sus criterios;
- quedar sin espacios `{…}` sin llenar y pasar `node --check` y los chequeos estáticos del tester;
- pasar los filtros de propiedad intelectual de los juegos: marcas en el texto visible y parecidos con un clásico en
  todo el código (textos, nombres y comentarios);
- en el navegador, como en la prueba del tester: sin errores de consola y con al menos el 80 % de los criterios
  automáticos de su plantilla cumplidos (los que mide el código; los de «codigo» los juzga un modelo).
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import clasicos, diseno, esqueletos, marcas
from app.unit import checks, criterios

MINIMO = 80.0
FAILS: list[str] = []
CHECKS = 0


def check(ok: bool, what: str) -> bool:
    global CHECKS
    CHECKS += 1
    print(("  ✓ " if ok else "  ✗ ") + what, flush=True)
    if not ok:
        FAILS.append(what)
    return ok


def prompt_of(tipo: dict, opts: dict) -> str:
    return clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts), clasicos.load_sections()[0])


def static(tipo: dict, opts: dict, design: dict, label: str, workdir: Path) -> tuple[str | None, bool]:
    """Lo que se revisa sin navegador. Devuelve (código lleno, si pasó todo)."""
    code = esqueletos.render(tipo, opts, design)
    if code is None:
        check(False, f"{label}: no tiene esqueleto")
        return None, False
    known = esqueletos.expected_placeholders(tipo)
    left = [p for p in esqueletos.placeholders(code) if p in known]
    st = checks.static_checks(code, workdir, 0)
    syntax = st["syntax"]
    ok = not left and not st["problems"]
    brands = marcas.find(marcas.visible_text(code))
    looks = diseno.parecidos_agregados(tipo["id"], design, prompt_of(tipo, opts), code, codigo=True)
    if not (ok and not brands and not looks):
        check(not left, f"{label}: sin espacios sin llenar {left or ''}")
        check(not st["problems"], f"{label}: chequeos estáticos y node --check {st['problems'] or ''}")
        check(not brands, f"{label}: sin marcas en el texto visible {brands or ''}")
        check(not looks, f"{label}: sin parecidos con un clásico {diseno.palabras(looks) if looks else ''}")
        return code, False
    if syntax["available"] is False:
        check(False, f"{label}: node no está instalado: no se pudo correr node --check")
        return code, False
    return code, True


def browser(tipo: dict, code: str, workdir: Path) -> dict:
    """La prueba del tester: navegador sin interfaz, 4 s en tiempo real, 60 s simulados, fotos y partidas de prueba."""
    opts = clasicos.normalize_choice(tipo, None)
    crit, _ = clasicos.criteria_for(tipo, opts, [])
    html = workdir / f"{tipo['id']}.html"
    html.write_text(code, encoding="utf-8")
    groups = criterios.action_groups(crit)
    report = checks.run_browser(html, workdir / f"{tipo['id']}.json", workdir / f"{tipo['id']}.png",
                                snapshots=criterios.snapshot_times(crit, 60), actions=groups,
                                timeout=120 + 10 * len(groups))
    auto = criterios.evaluate(crit, (report.get("state_text") or {}).get("snapshots") or [], report.get("acciones"),
                              visible=marcas.visible_text(code))
    automatic = [c for c in crit if all(criterios.is_auto(x) for x in c["como_verificar"])]
    passed = [c["id"] for c in automatic if (auto.get(c["id"]) or {}).get("auto") == "pasa"]
    return {"report": report, "auto": auto, "automaticos": [c["id"] for c in automatic], "pasan": passed,
            "pct": round(100 * len(passed) / len(automatic), 1) if automatic else None,
            "problemas": checks.browser_problems(report, True)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rapido", action="store_true", help="sin navegador")
    parser.add_argument("--plantillas", default="", help="ids separados por comas (por defecto, las 14)")
    parser.add_argument("--todas-las-opciones", action="store_true", help="también cada combinación de opciones, sin navegador")
    parser.add_argument("--hilos", type=int, default=3, help="navegadores a la vez")
    args = parser.parse_args()
    catalog, warnings = clasicos.load()
    tipos = [clasicos.get(t["id"]) for t in catalog.get("tipos") or catalog.get("clasicos") or []] if isinstance(catalog, dict) else []
    if not tipos:
        tipos = [clasicos.get(t) for t in esqueletos.available()]
    wanted = [x for x in args.plantillas.split(",") if x.strip()]
    tipos = [t for t in tipos if t and (not wanted or t["id"] in wanted)]
    print(f"1. esqueletos: {len(esqueletos.available())} en config/esqueletos/", flush=True)
    check(not wanted and len(tipos) == 14 or bool(wanted), f"una plantilla por tipo: {len(tipos)}")
    check(all(esqueletos.exists(t["id"]) for t in tipos), "cada plantilla tiene su esqueleto")
    work = Path(tempfile.mkdtemp(prefix="esqueletos_"))
    codes = {}
    for tipo in tipos:
        bad = esqueletos.problems(tipo)
        check(not bad, f"{tipo['id']}: zonas ADAPTA, ganchos y funciones de prueba {bad or ''}")
        opts = clasicos.normalize_choice(tipo, None)
        design = esqueletos.factory_design(tipo["id"])
        code, ok = static(tipo, opts, design, f"{tipo['id']} (Normal + Clásico, tema por defecto, diseño de fábrica)", work)
        if code:
            codes[tipo["id"]] = code
        if ok:
            check(True, f"{tipo['id']}: lleno, sin espacios, node --check, sin marcas ni parecidos · "
                        f"{code.count(chr(10)) + 1} líneas · ≈{esqueletos.summary(code)['tokens']:,} tokens")
    if args.todas_las_opciones:
        print("2. todas las opciones (sin navegador)", flush=True)
        for tipo in tipos:
            o = tipo["opciones"]
            combos = [{"dificultad": d, "ritmo": r, "controles": c["id"], "tema": t}
                      for d in clasicos.LEVELS for r in clasicos.PACES for c in o["controles"]
                      for t in [x["id"] for x in o["temas"]] + [clasicos.OWN_THEME]]
            before = len(FAILS)
            for opts in combos:
                static(tipo, opts, esqueletos.factory_design(tipo["id"]), f"{tipo['id']} {opts}", work)
            check(len(FAILS) == before, f"{tipo['id']}: {len(combos)} combinaciones sin espacios, sintaxis, marcas ni parecidos")
    if not args.rapido:
        print("3. en el navegador, como la prueba del tester", flush=True)
        with ThreadPoolExecutor(max_workers=max(1, args.hilos)) as pool:
            results = dict(zip(codes, pool.map(lambda tid: browser(clasicos.get(tid), codes[tid], work), codes)))
        rows = []
        for tid, r in results.items():
            report = r["report"]
            if not report.get("available"):
                check(False, f"{tid}: navegador no disponible ({report.get('reason', '')})")
                continue
            errors = [e["msg"] for e in report.get("errors") or []]
            check(not errors, f"{tid}: sin errores de consola {errors[:2] or ''}")
            check(not r["problemas"], f"{tid}: el tester no encuentra problemas {r['problemas'][:2] or ''}")
            fails = {cid: r["auto"][cid]["detalle"] for cid in r["automaticos"] if cid not in r["pasan"]}
            check(r["pct"] is not None and r["pct"] >= MINIMO,
                  f"{tid}: {len(r['pasan'])} de {len(r['automaticos'])} criterios automáticos ({r['pct']} %)"
                  + (f" · fallan o sin dato: {fails}" if fails else ""))
            rows.append((tid, len(r["pasan"]), len(r["automaticos"]), r["pct"]))
        if rows:
            print("\n| esqueleto | criterios automáticos cumplidos | % |\n|---|---:|---:|")
            for tid, ok, total, pct in rows:
                print(f"| {tid} | {ok} de {total} | {pct:g} |")
            print(f"\npromedio: {sum(r[3] for r in rows) / len(rows):.1f} %")
    print(f"\n{CHECKS - len(FAILS)} de {CHECKS} comprobaciones" + (": todo bien" if not FAILS else ""), flush=True)
    for f in FAILS:
        print(f"  ✗ {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
