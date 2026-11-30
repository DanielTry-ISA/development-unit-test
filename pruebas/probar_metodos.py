"""Prueba de los métodos de desarrollo (config/metodos.json, app/metodos.py), sin API.

    python -m pruebas.probar_metodos            # piezas sueltas y corridas demo de cada método (≈8 min)
    python -m pruebas.probar_metodos --rapido   # solo las piezas sueltas, sin corridas ni navegador

1. Piezas: los métodos y sus interruptores, los parches (buscar y reemplazar), la retroalimentación precisa
   (qué falló y la parte del código implicada) y el costo estimado por método.
2. Corridas demo de cada método en «Libertad creativa» (con el playtester) y en «Crea un clásico» (laberinto), y
   una con un parche que no aplica. Revisa con metrics.json y con lo que recibió cada rol quién trabajó, qué se le
   mandó al developer y qué vio el juez. Las corridas quedan en runs/ y no cuentan en las métricas (son demo).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from app import estimar, metodos
from app.models import demo
from app.models.base import content_images, content_text
from app.unit import metrics, parches, retro

FAILS: list[str] = []
CHECKS = 0


def check(ok: bool, what: str) -> None:
    global CHECKS
    CHECKS += 1
    print(("  ✓ " if ok else "  ✗ ") + what, flush=True)
    if not ok:
        FAILS.append(what)


def pieces() -> None:
    print("1. métodos", flush=True)
    data, warnings = metodos.load()
    check(not warnings, f"config/metodos.json sin avisos {warnings or ''}")
    check([m["id"] for m in data["metodos"]] == ["completo", "un_developer", "juez_final", "eficiente", "investigacion",
                                                 "personalizado"], "los 6 métodos, en orden")
    check(data["por_defecto"] == "completo", "el por defecto es «Completo»")
    full = metodos.resolve(None, "clasico")
    check({k: full[k] for k in metodos.SWITCHES} == {k: metodos.COMPLETO[k] for k in metodos.SWITCHES},
          "sin método, los interruptores de hoy")
    check(metodos.resolve("no-existe", "libre")["id"] == "completo", "un método que no existe vale «Completo»")
    one = metodos.resolve("un_developer", "libre")
    check((one["planner"], one["jueces"], one["retroalimentacion"], one["ediciones"]) == ("no", "ninguno", "precisa", "parches"),
          "«Un solo developer»: planner no, sin jueces, precisa, parches")
    judge = metodos.resolve("juez_final", "clasico")
    check(judge["jueces"] == "al_final" and judge["solo_reviewer"], "«Developer + juez final»: al final, solo el reviewer")
    check(metodos.resolve("eficiente", "clasico")["planner"] == "no" and metodos.resolve("eficiente", "libre")["planner"] == "si",
          "«Eficiente»: sin planner en Crea un clásico, con planner en Libertad creativa")
    custom = metodos.resolve({"id": "personalizado", "planner": "no", "jueces": "al_final", "solo_reviewer": True,
                              "retroalimentacion": "x", "ediciones": "parches"}, "libre")
    check((custom["planner"], custom["jueces"], custom["solo_reviewer"], custom["retroalimentacion"], custom["ediciones"])
          == ("no", "al_final", True, "completa", "parches"), "«Personalizado» toma los interruptores; uno inválido queda como hoy")
    check(not metodos.resolve({"id": "juez_final", "jueces": "cada_vuelta"}, "libre")["jueces"] == "cada_vuelta",
          "un método fijo no acepta interruptores de afuera")
    gate = {"id": "playtester", "kind": "gate", "after": "tester"}
    check(metodos.judges(full, [gate]) == ["tester", "reviewer", "playtester"], "jueces de «Completo»: tester, reviewer y playtester")
    check(metodos.judges(judge, [gate]) == ["reviewer"], "jueces de «Developer + juez final»: solo el reviewer")
    check(metodos.judges(metodos.resolve("eficiente", "clasico"), [gate]) == ["reviewer", "playtester"],
          "jueces de «Eficiente»: reviewer y playtester, al final")
    check(not metodos.participates(one, "planner") and not metodos.participates(one, "reviewer")
          and not metodos.participates(one, "playtester", gate) and metodos.participates(one, "tester"),
          "«Un solo developer»: trabajan el developer y el verificador de código")
    check(metodos.accepts_images("gemini:gemini-3.8-flash") and not metodos.accepts_images("groq:openai/gpt-oss-120b"),
          "acepta imágenes: Gemini sí, gpt-oss no")
    check(metodos.key(custom) != metodos.key(metodos.resolve("personalizado", "libre")),
          "el personalizado se agrupa por sus interruptores")

    print("2. parches", flush=True)
    code = "function a() {\n  return 1;   \n}\nfunction b() {\n  return 1;\n}\n"
    text = ("```\n<<<<<<< BUSCAR\nfunction a() {\n  return 1;\n=======\nfunction a() {\n  return 2;\n>>>>>>> REEMPLAZAR\n```\n"
            "<<<<<<< BUSCAR\n  5: function b() {\n=======\n  5: function b(x) {\n>>>>>>> REEMPLAZAR")
    blocks = parches.parse(text)
    check(len(blocks) == 2, "lee 2 bloques, también dentro de ``` y con números de línea")
    new, failures, how = parches.apply(code, blocks)
    check(not failures and "return 2;" in new and "function b(x) {" in new,
          f"aplica sin espacios al final y sin números de línea ({', '.join(how)})")
    new, failures, _ = parches.apply(code, [{"buscar": "  return 1;", "reemplazar": "  return 3;"}])
    check(failures and "2 veces" in failures[0]["motivo"] and new == code, "un BUSCAR que aparece 2 veces no se aplica")
    new, failures, _ = parches.apply(code, [{"buscar": "function a() {", "reemplazar": "function z() {"},
                                            {"buscar": "no está", "reemplazar": "x"}])
    check(len(failures) == 1 and new == code, "si un bloque falla, no se aplica ninguno")
    check("CÓDIGO ACTUAL COMPLETO" in parches.failed_message(failures, 2, code, 1)
          and "CÓDIGO ACTUAL" not in parches.failed_message(failures, 2, None, 1), "el pedido del archivo completo")

    print("3. retroalimentación precisa", flush=True)
    game = (demo.DATA / "game.html").read_text(encoding="utf-8").replace(demo.BUG_FROM, demo.BUG_TO, 1)
    failure = {"fuente": "tester", "problemas": [
        "error en consola: ReferenceError: dibujarNave is not defined (×4)",
        "criterio de la plantilla [vidas-iniciales] falla en la prueba automática: vidas = 2 a los 0 ms"],
        "auto": {"vidas-iniciales": {"auto": "falla", "detalle": "vidas = 2 a los 0 ms (se esperaba = 3)"}}}
    criteria = [{"id": "vidas-iniciales", "texto": "El juego empieza con 3 vidas.",
                 "como_verificar": [{"campo": "vidas", "ms": 0, "espera": "= 3"}]}]
    items, hints, _ = retro.failed_items(failure, criteria)
    check(len(items) == 2 and items[0].startswith("[vidas-iniciales] El juego empieza con 3 vidas."),
          "el criterio que falló va una vez, con su texto y lo que midió")
    hints = list(dict.fromkeys(hints + [h for t in items for h in retro.code_hints(t, game)]))
    check("vidas" in hints and "dibujarNave" in hints and "render_game_to_text" in hints,
          f"busca por los campos del criterio y el error ({', '.join(hints)})")
    fragment, shown = retro.excerpt(game, hints)
    check(0 < shown <= retro.MAX_LINES and "dibujarNave();" in fragment and "render_game_to_text" in fragment,
          f"la parte implicada: {shown} de {game.count(chr(10)) + 1} líneas, con la llamada que falla")
    check(retro.excerpt(game, ["noExiste"]) == ("", 0), "sin nada que mostrar, vacío (va el código completo)")
    msg = retro.message(1, failure, items, game, fragment, False)
    check("QUÉ FALLÓ" in msg and "PARTES DEL CÓDIGO IMPLICADAS" in msg and "SPEC" not in msg and len(msg) < len(game),
          f"el pedido preciso mide {len(msg)} caracteres; el código entero, {len(game)}")

    print("4. costo estimado por método", flush=True)
    items_all = metrics.load_all({})
    base = estimar.estimate(items_all, mode="clasico", clasico="laberinto", agents=None, use_skills=None, metodo="completo")
    if base.get("corridas"):
        check(not base["metodo_sin_datos"], "«Completo» sale de corridas reales (las anteriores a los métodos cuentan como Completo)")
        one = estimar.estimate(items_all, mode="clasico", clasico="laberinto", agents=None, use_skills=None, metodo="un_developer")
        names = {p["nombre"] for p in one["partes"]}
        check(one["metodo_sin_datos"] or one["corridas"], "«Un solo developer»: dice si no hay corridas con el método")
        check(names == {"developer"}, f"«Un solo developer» cuenta solo al developer ({', '.join(sorted(names))})")
        check(one["tokens"] < base["tokens"], f"y sale más barato: ≈{one['tokens']:,} contra ≈{base['tokens']:,} tokens")
        check(any("sin corridas con el método" in n for n in one["notas"]) == one["metodo_sin_datos"], "la nota lo dice")
    else:
        print("  · sin corridas reales: no se puede probar el estimado", flush=True)


EXPECT = {  # método → (llama al planner en libre, en clásico; reviewer como máximo; playtester llamado)
    "completo": (True, True, None, True),
    "un_developer": (False, False, 0, False),
    "juez_final": (False, False, 1, False),
    "eficiente": (True, False, 1, True),
}


async def demo_runs() -> None:
    from app import clasicos
    from app import main as server
    from app.main import RunRequest
    seen: list[dict] = []
    original = demo.DemoClient.chat

    async def spy(self, model, system, messages, **kw):
        seen.append({"role": kw.get("role"), "system": system, "messages": messages})
        return await original(self, model, system, messages, **kw)

    demo.DemoClient.chat = spy
    models = {r: "demo:simulado" for r in ("planner", "developer", "tester", "reviewer", "playtester")}
    tipo = clasicos.get("laberinto")
    opts = clasicos.normalize_choice(tipo, None)
    classic_prompt = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts),
                                      clasicos.load_sections()[0])
    idea = ("Una nave esquiva meteoritos que caen del cielo; 3 vidas y 10 puntos por segundo. Pantalla de inicio y de "
            "fin con reintento.")
    runs = [(m, mode) for m in EXPECT for mode in ("libre", "clasico")] + [("malparche", "libre")]
    for method, mode in runs:
        seen.clear()
        demo.DemoClient.bad_patch = method == "malparche"
        mid = "un_developer" if method == "malparche" else method
        if mode == "libre":
            req = RunRequest(prompt=idea, models=models, mode="libre", agents=["playtester"], metodo={"id": mid})
        else:
            req = RunRequest(prompt=classic_prompt, models=models, mode="clasico", clasico="laberinto", opciones=opts,
                             metodo={"id": mid})
        created = await server.create_run(req)
        run = server.manager.get(created["run_id"])
        await run.task
        m = json.loads((run.folder / "metrics.json").read_text(encoding="utf-8"))
        request = json.loads((run.folder / "request.json").read_text(encoding="utf-8"))
        calls = {r: t["calls"] for r, t in m["tokens"].items()}
        print(f"{method} · {mode} · {run.id}: {m['status']}, {m['rounds']} vuelta(s), {m['tokens_total']:,} tokens, "
              f"llamadas {calls}", flush=True)
        check(request.get("metodo", {}).get("id") == mid and m["metodo"]["id"] == mid
              and all(k in m["metodo"] for k in metodos.SWITCHES), "request.json y metrics.json guardan el método y sus interruptores")
        dev = [s for s in seen if s["role"] == "developer"]
        rev = [s for s in seen if s["role"] == "reviewer"]
        if method == "malparche":
            p = m["parches"]
            check(p["no_aplicaron"] >= 1 and p["detalle"][0]["archivo_completo_pedido"], "el parche no aplica y se pide el archivo completo, una vez")
            last = content_text(dev[2]["messages"][-1]["content"]) if len(dev) > 2 else ""
            check("Devuelve ahora el archivo HTML COMPLETO" in last and "CÓDIGO ACTUAL COMPLETO" in last,
                  "el pedido trae el código completo, porque el preciso solo traía fragmentos")
            check(m["approved"] and m["rounds"] == 2, "con el archivo completo, la vuelta 2 se aprueba")
            check(any(i["kind"] == "parche_no_aplica" for i in m["issues"]), "queda la traba parche_no_aplica")
            continue
        plan_libre, plan_clasico, max_review, playtester = EXPECT[method]
        planner = plan_libre if mode == "libre" else plan_clasico
        check((calls.get("planner", 0) > 0) == planner, f"planner {'llamado' if planner else 'sin llamar'}")
        check(m["spec_origen"] == ("planner" if planner else "plantilla" if mode == "clasico" else "plan del developer"),
              f"el spec sale de: {m['spec_origen']}")
        if mode == "libre":
            check(m["approved"], "en Libertad creativa el demo se aprueba (la vuelta 2 arregla el error)")
            if playtester:
                check(calls.get("playtester", 0) >= 1, "el playtester juzga")
            else:
                check(calls.get("playtester", 0) == 0, "el playtester no participa")
        if max_review is not None:
            check(calls.get("reviewer", 0) <= max_review, f"el reviewer se llama {calls.get('reviewer', 0)} vez/veces (máx. {max_review})")
        if method != "completo":
            check(calls.get("tester", 0) == 0, "el tester no llama a su modelo: es el verificador de código")
            if len(dev) >= 2:
                second = content_text(dev[1]["messages"][0]["content"])
                check("QUÉ FALLÓ" in second and "SPEC DEL JUEGO" not in second, "vuelta 2: retroalimentación precisa, sin el spec")
                check("<<<<<<< BUSCAR" in second and m["parches"]["aplicados"] >= 1,
                      "vuelta 2: pide parches y el parche aplica")
                check("PARTES DEL CÓDIGO IMPLICADAS" in second and "dibujarNave" in second and "<!DOCTYPE" not in second,
                      "vuelta 2: solo la parte del código implicada, no el archivo")
                check(parches.SYSTEM_NOTE.strip() in dev[1]["system"], "el developer sabe que puede recibir un pedido de parches")
            if mode == "libre" and not planner:
                first = content_text(dev[0]["messages"][0]["content"])
                check("PLAN CORTO" in first and "IDEA DEL USUARIO" in first, "sin planner: el developer escribe el plan en la vuelta 1")
                check((run.folder / "spec.md").read_text(encoding="utf-8").startswith("# Lluvia de meteoritos"),
                      "el plan del developer queda como spec.md")
        else:
            if len(dev) >= 2:
                second = content_text(dev[1]["messages"][0]["content"])
                check("SPEC DEL JUEGO" in second and "CÓDIGO ACTUAL" in second and second.endswith(
                    "Corrige todos los puntos y devuelve el archivo HTML completo."), "«Completo»: el pedido de la vuelta 2 es el de siempre")
        if method == "juez_final" and mode == "libre":
            shots = content_images(rev[0]["messages"][0]["content"]) if rev else 0
            check(shots == 2 and m["jueces_al_final"]["capturas"] == 2, f"el juez final ve {shots} capturas")
            check(m["jueces_al_final"]["jueces"] == ["reviewer"] and m["jueces_al_final"]["aprobado"], "un solo juez, el reviewer, y aprueba")
        if method == "eficiente" and mode == "libre":
            check(m["jueces_al_final"]["jueces"] == ["reviewer", "playtester"], "al final juzgan el reviewer y el playtester")
        off = [e["agent"] for e in run.events if e["type"] == "agent" and e.get("status") == "off"]
        expected_off = [r for r in ("planner", "reviewer", "playtester") if r in m["tokens"]
                        and not metodos.participates(m["metodo"], r, {"kind": "gate"} if r == "playtester" else None)]
        check(sorted(set(off)) == sorted(expected_off), f"en el panel, atenuados: {', '.join(sorted(set(off))) or 'ninguno'}")
    demo.DemoClient.bad_patch = False
    demo.DemoClient.chat = original


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rapido", action="store_true", help="solo las piezas, sin corridas demo")
    args = parser.parse_args()
    pieces()
    if not args.rapido:
        print("5. corridas demo", flush=True)
        asyncio.run(demo_runs())
    print(f"\n{CHECKS - len(FAILS)} de {CHECKS} comprobaciones" + (": todo bien" if not FAILS else ""), flush=True)
    for f in FAILS:
        print(f"  ✗ {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
