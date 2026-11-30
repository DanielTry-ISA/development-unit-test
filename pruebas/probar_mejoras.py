"""Prueba de las mejoras opcionales de la investigación (README → «Mejoras opcionales»), sin API.

    python -m pruebas.probar_mejoras            # piezas sueltas y corridas demo (≈6 min)
    python -m pruebas.probar_mejoras --rapido   # solo las piezas, sin corridas ni navegador

El principio: todas las mejoras son opcionales y el método por defecto, «Completo», se comporta exactamente igual que
antes de ellas. Cada mejora se enciende con un interruptor del método (config/metodos.json) o con uno global
(config/unit.json).

1. El principio: con «Completo» no se enciende ninguna mejora, y una corrida demo de Completo pide lo de siempre.
   Guardar arreglos en la biblioteca no cambia el juego; el interruptor global «guardar_arreglos» lo apaga.
3. Un error, no una mejora (vale para todos los métodos): la continuación de una respuesta cortada que vuelve a
   empezar el archivo. Las piezas de textutil.join_continuation y 3 corridas demo que fuerzan el caso.
Las corridas quedan en runs/ y no cuentan en las métricas (son demo). La biblioteca de arreglos se usa en un archivo
temporal.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

from app import config, metodos
from app.models import demo
from app.models.base import content_text
from app.unit import arreglos

FAILS: list[str] = []
CHECKS = 0
MODELS = {r: "demo:simulado" for r in ("planner", "developer", "tester", "reviewer", "playtester")}
IDEA = ("Una nave esquiva meteoritos que caen del cielo; 3 vidas y 10 puntos por segundo. Pantalla de inicio y de fin "
        "con reintento.")
# Lo que cada interruptor vale en «Completo»: el flujo de siempre, sin ninguna mejora.
SIEMPRE = {"planner": "si", "jueces": "cada_vuelta", "retroalimentacion": "completa", "ediciones": "archivo_completo",
           "base": "desde_cero", "biblioteca": "no"}


def check(ok: bool, what: str) -> None:
    global CHECKS
    CHECKS += 1
    print(("  ✓ " if ok else "  ✗ ") + what, flush=True)
    if not ok:
        FAILS.append(what)


class unit_cfg:
    """config/unit.json con algunos valores cambiados, solo dentro de este proceso (el archivo no se toca)."""

    def __init__(self, **changes):
        self.changes = changes
        self.original = None

    def __enter__(self):
        self.original = config.load_json
        original, changes = self.original, self.changes

        def load_json(name: str):
            data = original(name)
            return {**data, **changes} if name == "unit.json" else data

        config.load_json = load_json
        return self

    def __exit__(self, *exc):
        config.load_json = self.original


class temp_library:
    """La biblioteca de arreglos en un archivo temporal, aceptando arreglos del demo."""

    def __enter__(self):
        self.saved = (arreglos.RUTA, arreglos.ACEPTAR_DEMO)
        tmp = Path(tempfile.mkdtemp()) / "arreglos.jsonl"
        if arreglos.RUTA.exists():
            shutil.copyfile(arreglos.RUTA, tmp)
        arreglos.RUTA, arreglos.ACEPTAR_DEMO = tmp, True
        return self

    def __exit__(self, *exc):
        arreglos.RUTA, arreglos.ACEPTAR_DEMO = self.saved


def classic_request(tipo_id: str, metodo, **kw):
    from app import clasicos
    from app.main import RunRequest
    tipo = clasicos.get(tipo_id)
    opts = clasicos.normalize_choice(tipo, None)
    prompt = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts), clasicos.load_sections()[0])
    return RunRequest(prompt=prompt, models=MODELS, mode="clasico", clasico=tipo_id, opciones=opts, metodo=metodo, **kw)


def free_request(metodo, **kw):
    from app.main import RunRequest
    return RunRequest(prompt=kw.pop("prompt", IDEA), models=MODELS, mode="libre", metodo=metodo, **kw)


class Spy:
    """Lo que recibe cada rol del demo: rol, sistema, mensajes y temperatura."""

    def __init__(self):
        self.seen: list[dict] = []
        self.original = demo.DemoClient.chat

    def __enter__(self):
        original, seen = self.original, self.seen

        async def spy(client, model, system, messages, **kw):
            seen.append({"role": kw.get("role"), "model": model, "system": system, "messages": messages,
                         "temperature": kw.get("temperature")})
            return await original(client, model, system, messages, **kw)

        demo.DemoClient.chat = spy
        return self

    def __exit__(self, *exc):
        demo.DemoClient.chat = self.original

    def first(self, role: str) -> list[str]:
        return [content_text(s["messages"][0]["content"]) for s in self.seen if s["role"] == role]


async def run_demo(req) -> tuple:
    from app import main as server
    created = await server.create_run(req)
    run = server.manager.get(created["run_id"])
    await run.task
    m = json.loads((run.folder / "metrics.json").read_text(encoding="utf-8"))
    calls = {r: t["calls"] for r, t in m["tokens"].items() if t["calls"]}
    print(f"  · {m['metodo']['nombre']} · {m['mode']} · {run.id}: {m['status']}, {m['rounds']} vuelta(s), "
          f"{m['tokens_total']:,} tokens, llamadas {calls}", flush=True)
    return run, m


# ── 1. el principio ──────────────────────────────────────────────────
def principle_pieces() -> None:
    print("1. el principio: «Completo» no enciende ninguna mejora", flush=True)
    data, warnings = metodos.load()
    check(not warnings, f"config/metodos.json sin avisos {warnings or ''}")
    check(data["por_defecto"] == "completo", "el método por defecto sigue siendo «Completo»")
    for mode in ("libre", "clasico"):
        full = metodos.resolve("completo", mode)
        check({k: full[k] for k in SIEMPRE} == SIEMPRE and not full["solo_reviewer"],
              f"«Completo» en {mode}: planner, desde cero, archivo completo, retroalimentación completa, jueces en cada "
              "vuelta, sin biblioteca")
        check(metodos.resolve(None, mode) == full, f"sin método ({mode}) vale lo mismo que «Completo»")
    check(config.load_json("unit.json").get("guardar_arreglos") is True, "guardar_arreglos viene encendido")


async def principle_runs() -> None:
    print("1. el principio · corridas demo", flush=True)
    with Spy() as spy:
        run, m = await run_demo(free_request({"id": "completo"}, agents=["playtester"]))
        dev = spy.first("developer")
        calls = {r: t["calls"] for r, t in m["tokens"].items()}
        check(m["approved"] and m["rounds"] == 2, "Completo · libre: aprobado en 2 vueltas, como siempre")
        check(calls.get("planner") == 1 and calls.get("tester") == 1 and calls.get("reviewer") == 1
              and calls.get("playtester") == 1 and calls.get("developer") == 2,
              "llaman el planner, el developer 2 veces y, en la vuelta que pasa el código, el tester, el reviewer y el playtester")
        check(len(dev) == 2 and dev[0].startswith("SPEC DEL JUEGO") and dev[0].rstrip().endswith("Escribe el juego completo.")
              and "CÓDIGO ACTUAL" in dev[1] and dev[1].endswith("Corrige todos los puntos y devuelve el archivo HTML completo."),
              "el developer recibe los pedidos de siempre (spec y archivo completo)")
        temps = {s["temperature"] for s in spy.seen if s["role"] == "developer"}
        check(temps == {config.load_json("unit.json")["roles"]["developer"]["temperature"]},
              f"y la temperatura de siempre ({', '.join(map(str, temps))})")
        check(m["spec_origen"] == "planner" and m["base"]["tipo"] == "desde_cero" and m["parches"] is None
              and m["retroalimentacion_precisa"] is None and m["jueces_al_final"] is None
              and m["biblioteca"]["activa"] is False, "metrics.json: planner, desde cero, sin parches, sin retro precisa, "
              "sin jueces al final, sin biblioteca")

    with temp_library():
        lean = {"id": "personalizado", "planner": "no", "jueces": "ninguno", "retroalimentacion": "precisa",
                "ediciones": "parches", "base": "esqueleto", "biblioteca": "no"}
        demo.DemoClient.romper_esqueleto = True
        try:
            before = len(arreglos.cargar())
            with unit_cfg(guardar_arreglos=False):
                run, m = await run_demo(classic_request("laberinto", lean))
            lib = m["biblioteca"]
            check(m["approved"] and m["rounds"] == 2 and any(f["arreglado"] for f in lib["seguimiento"]),
                  "con guardar_arreglos apagado, la v1 rompe las vidas y la v2 las arregla igual")
            check(len(arreglos.cargar()) == before and not lib["guardados"]
                  and any("guardar_arreglos" in d["motivo"] for d in lib["descartados"]),
                  "pero no se guarda nada, y metrics.json dice por qué")
            run, m = await run_demo(classic_request("laberinto", lean))
            check(len(arreglos.cargar()) == before + 1 and len(m["biblioteca"]["guardados"]) == 1,
                  "con guardar_arreglos encendido (por defecto), se guarda el arreglo")
        finally:
            demo.DemoClient.romper_esqueleto = False


# ── 3. la continuación que vuelve a empezar el archivo (un error, para todos los métodos) ──
def continuation_pieces() -> None:
    from app.unit.textutil import extract_html, join_continuation, strip_leading_fence
    print("3. continuación que vuelve a empezar el archivo", flush=True)
    plan = "# Plan\n- reglas\n\n"
    game = "<!DOCTYPE html>\n<html><body><canvas></canvas>\n<script>\nlet a = 1;\nlet b = 2;\n</script>\n</body></html>"
    cut = len(game) // 2
    prev = plan + "```html\n" + game[:cut]
    naive = prev + strip_leading_fence("```html\n" + game + "\n```")
    check(naive.count("<!DOCTYPE") == 2, "sin el arreglo, la unión deja dos <!DOCTYPE (el error de las semillas)")
    j = join_continuation(prev, game[cut:] + "\n```", False)
    check(j["como"] == "normal" and extract_html(j["texto"]) == game, "una continuación normal se une como siempre")
    j = join_continuation(prev, "```html\n" + game + "\n```", False)
    check(j["como"] == "reinicio_completo" and extract_html(j["texto"]) == game and j["texto"].startswith(plan),
          "si vuelve a empezar y trae el archivo entero, se queda ese, con el plan de antes")
    j = join_continuation(prev, game[cut:] + "\n```\n" + game[:40], False)
    check(j["como"] == "recortada" and extract_html(j["texto"]) == game,
          "si el archivo ya estaba cerrado y después vuelve a empezar, se descarta lo repetido")
    j = join_continuation(prev, "```html\n" + game[:cut + 10], True)
    check(j["como"] == "reinicio_cortado" and j["texto"].count("<!DOCTYPE") == 1 and j["texto"].startswith(plan),
          "si vuelve a empezar y también se corta, se sigue desde el archivo nuevo")
    j = join_continuation(prev, "```html\n" + game[:30], False)
    check(j["como"] == "pedir_otra_vez" and j["texto"] == prev and j["sin_reinicio"] == prev,
          "si vuelve a empezar sin terminar ni cortarse, hay que pedir la continuación otra vez")
    j = join_continuation("<<<<<<< BUSCAR\nx\n=======\n", "<!DOCTYPE html>", False)
    check(j["como"] == "normal", "si lo anterior no era un archivo HTML (parches), no se toca")


async def continuation_runs() -> None:
    from app.unit import checks
    print("3. continuación · corridas demo (un solo developer, libre: plan + código)", flush=True)
    for mode, calls_v1 in (("completo", 2), ("cortado", 3), ("pedir", 3)):
        demo.DemoClient.reinicio_al_continuar = mode
        try:
            with Spy() as spy:
                run, m = await run_demo(free_request({"id": "un_developer"}))
        finally:
            demo.DemoClient.reinicio_al_continuar = ""
        v1 = (run.folder / "game_v1.html").read_text(encoding="utf-8")
        static = checks.static_checks(v1, run.folder, 1)
        dev_v1 = sum(1 for s in spy.first("developer") if s.startswith("IDEA DEL USUARIO"))
        fixes = [i for i in m["issues"] if i["kind"] == "continuacion_reinicia"]
        check(v1.count("<!DOCTYPE") == 1 and not static["syntax"]["errors"],
              f"«{mode}»: game_v1.html tiene un solo <!DOCTYPE y pasa node --check")
        check(m["approved"] and m["rounds"] == 2, f"«{mode}»: aprobado en 2 vueltas, como sin el corte (no se pierde una vuelta)")
        check(bool(fixes) and dev_v1 == calls_v1, f"«{mode}»: queda la traba continuacion_reinicia y la vuelta 1 usó "
                                                  f"{dev_v1} llamada(s) del developer")
        check((run.folder / "spec.md").read_text(encoding="utf-8").startswith("# Lluvia de meteoritos"),
              f"«{mode}»: el plan del developer sigue en spec.md")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rapido", action="store_true", help="solo las piezas, sin corridas demo")
    parser.add_argument("--solo", default="", help="partes a correr, separadas por comas (por ejemplo 1,3)")
    args = parser.parse_args()
    parts = {p.strip() for p in args.solo.split(",") if p.strip()}
    want = (lambda p: not parts or p in parts)  # noqa: E731
    pieces = [("1", principle_pieces), ("3", continuation_pieces)]
    runs = [("1", principle_runs), ("3", continuation_runs)]
    for part, fn in pieces:
        if want(part):
            fn()
    if not args.rapido:
        async def all_runs():
            for part, fn in runs:
                if want(part):
                    await fn()
        asyncio.run(all_runs())
    print(f"\n{CHECKS - len(FAILS)} de {CHECKS} comprobaciones" + (": todo bien" if not FAILS else ""), flush=True)
    for f in FAILS:
        print(f"  ✗ {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
