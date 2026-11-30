"""Prueba de las mejoras opcionales de la investigación (README → «Mejoras opcionales»), sin API.

    python -m pruebas.probar_mejoras            # piezas sueltas y corridas demo (≈6 min)
    python -m pruebas.probar_mejoras --rapido   # solo las piezas, sin corridas ni navegador

El principio: todas las mejoras son opcionales y el método por defecto, «Completo», se comporta exactamente igual que
antes de ellas. Cada mejora se enciende con un interruptor del método (config/metodos.json) o con uno global
(config/unit.json).

1. El principio: con «Completo» no se enciende ninguna mejora, y una corrida demo de Completo pide lo de siempre.
   Guardar arreglos en la biblioteca no cambia el juego; el interruptor global «guardar_arreglos» lo apaga.
2. Interruptores nuevos (apagados salvo en «Investigación completa»): cascada, versiones paralelas, notas en paralelo
   y una vuelta más tras el juez, con corridas demo de cada uno y de «Investigación completa» en los dos modos.
   2e. Esqueletos que crecen: el diff contra game_v0 fuera de las zonas ADAPTA y la propuesta tras 3 modelos.
   2f. Descarga sin funciones de prueba: el <script> que apaga los ganchos, el navegador y el endpoint.
3. Un error, no una mejora (vale para todos los métodos): la continuación de una respuesta cortada que vuelve a
   empezar el archivo. Las piezas de textutil.join_continuation y 3 corridas demo que fuerzan el caso.
4. La medición: el perfil groq-pago, el plan con tokens y US$ antes de arrancar, --confirmar y --sin-reintentos-503.
5. Libertad creativa: los criterios generales (interruptor del método, apagado) y los parecidos de todas las
   plantillas (parecidos_en_libre, encendido: es protección de propiedad intelectual).
6. Jueces débiles: la lista de config/metodos.json, el aviso y la traba juez_debil (los modelos por defecto no cambian).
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
MODELS = {r: "demo:simulado" for r in ("planner", "developer", "tester", "reviewer", "playtester", "artista", "sonido")}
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


# ── 2. interruptores nuevos: cascada, versiones y notas en paralelo, una vuelta más tras el juez ──
OPCIONALES = {"cascada": "no", "versiones_paralelas": "1", "notas_en_paralelo": "no", "veredicto_jueces": "unico"}
LEAN_FREE = {"id": "personalizado", "planner": "no", "jueces": "ninguno", "retroalimentacion": "precisa",
             "ediciones": "parches", "base": "desde_cero", "biblioteca": "no"}


def switches_pieces() -> None:
    print("2. interruptores nuevos", flush=True)
    data, _ = metodos.load()
    ids = [m["id"] for m in data["metodos"]]
    check("investigacion" in ids and ids[-1] == "personalizado", f"métodos: {', '.join(ids)}")
    for mid in ids:
        if mid == "investigacion":
            continue
        for mode in ("libre", "clasico"):
            r = metodos.resolve(mid, mode)
            if {k: r[k] for k in OPCIONALES} != OPCIONALES:
                check(False, f"«{mid}» ({mode}) enciende una mejora opcional")
    check(True, "ningún método, salvo «Investigación completa», enciende cascada, versiones, notas en paralelo ni "
                "una vuelta más (apagadas por defecto)")
    check(metodos.signature(metodos.resolve("completo", "libre")) ==
          "planner · jueces en cada vuelta · retro completa · archivo completo · desde cero · sin biblioteca",
          "la firma de «Completo» no cambia")
    inv = metodos.resolve("investigacion", "clasico")
    check((inv["planner"], inv["base"], inv["ediciones"], inv["retroalimentacion"], inv["jueces"], inv["veredicto_jueces"],
           inv["biblioteca"], inv["cascada"], inv["versiones_paralelas"], inv["notas_en_paralelo"])
          == ("no", "esqueleto", "parches", "precisa", "al_final", "una_vuelta_mas", "si", "si", "2", "si"),
          "«Investigación completa» en Crea un clásico: sin planner, esqueleto, parches, precisa, jueces al final con una "
          "vuelta más, biblioteca, cascada, 2 versiones y notas en paralelo")
    free = metodos.resolve("investigacion", "libre")
    check(free["planner"] == "si" and free["base"] == "desde_cero", "y en Libertad creativa, con planner y desde cero")
    check(inv["modelo_barato"] == data["cascada"]["modelo_barato"] and inv["vueltas_baratas"] == 1,
          f"cascada: modelo barato {inv['modelo_barato']}, 1 vuelta")
    check(metodos.resolve({"id": "investigacion", "modelo_barato": "demo:barato"}, "libre")["modelo_barato"] == "demo:barato",
          "el pedido puede traer otro modelo barato")
    odd = metodos.resolve({**LEAN_FREE, "jueces": "cada_vuelta", "veredicto_jueces": "una_vuelta_mas",
                           "versiones_paralelas": 3}, "libre")
    check(odd["veredicto_jueces"] == "unico" and odd["versiones_paralelas"] == "3",
          "una vuelta más solo vale con jueces al final; versiones_paralelas acepta un número")
    check(metodos.temperatures(odd, 0.4) == [0.4, 0.8, 1.1] and metodos.temperatures(free, 0.4) == [0.4, 0.8],
          "temperaturas: la del developer y después 0,8 y 1,1")


async def switches_runs() -> None:
    print("2. interruptores nuevos · corridas demo", flush=True)
    import time as _time
    # a) cascada: la vuelta 1 con el modelo barato falla, la 2 escala al elegido.
    with Spy() as spy:
        run, m = await run_demo(free_request({**LEAN_FREE, "cascada": "si", "modelo_barato": "demo:barato"}))
    c = m["cascada"]
    dev_models = [s["model"] for s in spy.seen if s["role"] == "developer"]
    check(dev_models[:1] == ["barato"] and dev_models[-1] == "simulado", f"cascada: el developer usó {dev_models}")
    check(c and c["escalo"] and c["escalo_en_vuelta"] == 2 and c["modelo_por_version"] == {"1": "demo:barato", "2": "demo:simulado"},
          "cascada: la v1 (barato) falló el código y la v2 la hizo el modelo elegido")
    check(m["approved"] and c["modelo_aprobada"] == "demo:simulado" and set(c["tokens_por_modelo"]) == {"demo:barato", "demo:simulado"},
          "metrics.json: qué modelo hizo la versión aprobada y los tokens de cada uno")

    # b) 2 versiones en paralelo: la de más temperatura sale sin el error y gana.
    with Spy() as spy:
        run, m = await run_demo(free_request({**LEAN_FREE, "versiones_paralelas": "2"}))
    p = m["versiones_paralelas"] or {}
    temps = sorted(s["temperature"] for s in spy.seen if s["role"] == "developer")
    cands = p.get("candidatas") or []
    check(temps == [0.4, 0.8] and len(cands) == 2, f"2 versiones a la vez, con temperaturas {temps}")
    check(p.get("elegida") == "b" and cands[0]["problemas"] > cands[1]["problemas"] and cands[1]["errores_consola"] == 0,
          "se verifican las dos y se queda la que tiene menos problemas (la b, sin el error)")
    check(m["approved"] and m["rounds"] == 1 and all(c.get("tokens") for c in cands)
          and (run.folder / "game_v1_a.html").exists() and (run.folder / "game_v1_b.html").exists(),
          "aprobada en la vuelta 1; las dos quedan en runs/ y en metrics.json, con sus tokens")

    # c) notas en paralelo: el artista corre a la vez que el developer de la vuelta 1.
    timing: dict = {}
    original = demo.DemoClient.chat

    async def timed(client, model, system, messages, **kw):
        t0 = _time.monotonic()
        out = await original(client, model, system, messages, **kw)
        timing.setdefault(kw.get("role"), []).append((t0, _time.monotonic()))
        return out

    demo.DemoClient.chat = timed
    try:
        with Spy() as spy:
            run, m = await run_demo(free_request({"id": "personalizado", **SIEMPRE, "notas_en_paralelo": "si"},
                                                 agents=["artista"]))
    finally:
        demo.DemoClient.chat = original
    dev = spy.first("developer")
    art, dev1 = timing.get("artista", [(0, 0)])[0], timing.get("developer", [(0, 0)])[0]
    check(art[0] < dev1[1] and dev1[0] < art[1], "el artista y el developer de la vuelta 1 corren a la vez")
    check(dev and "NOTAS DE OTROS AGENTES" not in dev[0] and len(dev) > 1 and "NOTAS DE OTROS AGENTES" in dev[1],
          "el developer de la vuelta 1 no recibe las notas; el de la vuelta 2, sí")
    check(m["approved"] and (m["notas_en_paralelo"] or {}).get("agentes") == ["artista"], "metrics.json lo registra")

    # d) una vuelta más tras el juez: el reviewer no aprueba; con «unico» termina, con «una_vuelta_mas» no.
    judge = {**LEAN_FREE, "jueces": "al_final", "solo_reviewer": True}
    demo.DemoClient.reviewer_rechaza = True
    try:
        run, m = await run_demo(free_request(judge))
        check(not m["approved"] and m["rounds"] == 2 and m["jueces_al_final"]["rechazo"] == "reviewer",
              "veredicto único: el reviewer no aprueba y la corrida termina sin aprobar, como hoy")
        with Spy() as spy:
            run, m = await run_demo(free_request({**judge, "veredicto_jueces": "una_vuelta_mas"}))
        dev = spy.first("developer")
        calls = {r: t["calls"] for r, t in m["tokens"].items()}
        check(m["approved"] and m["rounds"] == 3 and calls.get("reviewer") == 1
              and (m["jueces_al_final"].get("vuelta_extra") or {}).get("pasa") is True,
              "una vuelta más: la v3 pasa el código y se acepta sin volver a juzgar (el reviewer, 1 vez)")
        check(len(dev) >= 3 and "revisión del reviewer" in dev[2] and "HUD no muestra las vidas" in dev[2]
              and "Dibuja las vidas" in dev[2],
              "el developer recibe lo que dijo el juez")
    finally:
        demo.DemoClient.reviewer_rechaza = False

    # e) «Investigación completa» en los dos modos.
    with Spy() as spy:
        run, m = await run_demo(free_request({"id": "investigacion"}, agents=["artista", "playtester"]))
    calls = {r: t["calls"] for r, t in m["tokens"].items()}
    check(m["approved"] and m["metodo"]["id"] == "investigacion" and calls.get("planner") == 1 and calls.get("tester", 0) == 0,
          "Investigación completa · libre: aprobada, con planner y el tester como verificador de código")
    check(m["cascada"]["modelo_barato"] == "demo:simulado" and m["versiones_paralelas"]["n"] == 2
          and m["notas_en_paralelo"]["agentes"] == ["artista"] and m["jueces_al_final"]["jueces"] == ["reviewer", "playtester"],
          "cascada (con el demo, el barato también es el demo), 2 versiones, notas en paralelo y jueces al final")
    with Spy() as spy:
        run, m = await run_demo(classic_request("laberinto", {"id": "investigacion"}))
    check(m["approved"] and m["spec_origen"] == "plantilla" and m["base"]["tipo"] == "esqueleto"
          and m["versiones_paralelas"]["n"] == 2 and m["biblioteca"]["activa"],
          "Investigación completa · laberinto: sin planner, desde el esqueleto, 2 versiones y biblioteca")


# ── 2e. esqueletos que crecen ────────────────────────────────────────
def growth_pieces() -> None:
    import hashlib
    from app import clasicos, esqueletos
    from app import mejoras_esqueletos as growth
    print("2e. esqueletos que crecen", flush=True)
    check(config.load_json("unit.json").get("proponer_mejoras_esqueletos") is False, "proponer_mejoras_esqueletos viene apagado")
    tipo = clasicos.get("laberinto")
    v0 = esqueletos.render(tipo, clasicos.normalize_choice(tipo, None), None)
    lines = v0.splitlines()
    zones = growth.zones(v0)
    title_at = next(i for i, x in enumerate(lines) if x.strip().startswith("titulo:"))
    mech_at = next(i for i, x in enumerate(zones) if x.startswith("ESTADO Y MECÁNICA") and lines[i].strip().startswith("function"))
    check(zones[title_at].startswith("ADAPTA"), f"el título está en una zona ADAPTA («{zones[title_at]}»)")
    final = list(lines)
    final[title_at] = "  titulo: 'Mi laberinto',"                                  # zona ADAPTA: no cuenta
    final.insert(mech_at, "function limitar(v, a, b) { return Math.max(a, Math.min(b, v)); }")  # fuera: cuenta
    final = [x.replace("<title>Juego</title>", "<title>Mi laberinto</title>") for x in final]  # solo texto: no cuenta
    found = growth.cambios(v0, "\n".join(final))
    check(len(found) == 1 and found[0]["zona"].startswith("ESTADO Y MECÁNICA") and "limitar" in found[0]["agrega"][0],
          f"solo cuenta el cambio fuera de las zonas ADAPTA que no es solo texto ({len(found)} cambio)")
    base = Path(tempfile.mkdtemp())
    runs, props = base / "runs", base / "propuestas"
    skeleton_hash = hashlib.sha1(esqueletos.raw("laberinto").encode("utf-8")).hexdigest()
    for i, model in enumerate(("groq:a", "gemini:b", "groq:a"), 1):
        (runs / f"r{i}").mkdir(parents=True)
        growth.registrar(runs / f"r{i}", plantilla="laberinto", modelo=model, corrida=f"r{i}", v0=v0, final="\n".join(final))
    check(growth.proponer("laberinto", runs=runs, carpeta=props) == [],
          "3 corridas con solo 2 modelos distintos: no se propone")
    (runs / "r4").mkdir()
    growth.registrar(runs / "r4", plantilla="laberinto", modelo="openrouter:c", corrida="r4", v0=v0, final="\n".join(final))
    made = growth.proponer("laberinto", runs=runs, carpeta=props)
    text = made[0].read_text(encoding="utf-8") if made else ""
    check(len(made) == 1 and made[0].name.startswith("laberinto-") and found[0]["huella"] in text and "No se aplicó" in text
          and "probar_esqueletos --plantillas laberinto" in text,
          f"con 3 modelos distintos se escribe la propuesta {made[0].name if made else ''}, para que la revise una persona")
    check(growth.proponer("laberinto", runs=runs, carpeta=props) == [], "la misma huella no se propone dos veces")
    check(hashlib.sha1(esqueletos.raw("laberinto").encode("utf-8")).hexdigest() == skeleton_hash,
          "el esqueleto no cambia")
    shutil.rmtree(base, ignore_errors=True)


async def growth_runs() -> None:
    print("2e. esqueletos que crecen · corridas demo", flush=True)
    run, m = await run_demo(classic_request("laberinto", {"id": "un_developer"}))
    check(m["mejoras_esqueleto"] is None and not (run.folder / "mejoras_esqueleto.json").exists(),
          "apagado (por defecto): no se registra nada")
    with unit_cfg(proponer_mejoras_esqueletos=True):
        run, m = await run_demo(classic_request("laberinto", {"id": "un_developer"}))
    g = m["mejoras_esqueleto"] or {}
    check(m["approved"] and (run.folder / "mejoras_esqueleto.json").exists() and g.get("cambios") == 0 and not g.get("propuestas"),
          "encendido: la corrida aprobada registra sus cambios fuera de las zonas ADAPTA (el demo solo cambió el título: 0)")


# ── 2f. descarga sin funciones de prueba ────────────────────────────
FROZEN_GAME = """<!DOCTYPE html><html><body><canvas id="c" width="200" height="100"></canvas><script>
const ctx = document.getElementById('c').getContext('2d'); let x = 0;
window.advanceTime = (ms) => { x = (x + ms / 10) % 200; ctx.fillStyle = '#123'; ctx.fillRect(0, 0, 200, 100);
  ctx.fillStyle = '#fc0'; ctx.fillRect(x, 40, 20, 20); };
window.render_game_to_text = () => JSON.stringify({x});
window.__pruebas = { saltar() { x = 0; } };
function bucle() { window.advanceTime(16); requestAnimationFrame(bucle); }
requestAnimationFrame(bucle);
</script></body></html>"""
# Un juego que usa __pruebas para moverse: sin sus funciones de prueba se congela.
BROKEN_GAME = FROZEN_GAME.replace("window.__pruebas = { saltar() { x = 0; } };",
                                  "window.__pruebas = { paso(v) { return (v + 2) % 200; } };").replace(
    "function bucle() { window.advanceTime(16);", "function bucle() { x = window.__pruebas.paso(x); window.advanceTime(0);")


def clean_pieces() -> None:
    from app import limpiar
    print("2f. descarga sin funciones de prueba", flush=True)
    game = (demo.DATA / "game.html").read_text(encoding="utf-8")
    clean = limpiar.strip_hooks(game)
    check(clean.count(limpiar.MARK) == 1 and clean.index(limpiar.MARK) < clean.lower().rindex("</body>")
          and clean.replace(clean[clean.index("<script>\n/* " + limpiar.MARK):clean.lower().rindex("</body>")], "") == game,
          "agrega un solo <script> al final, antes de </body>, sin tocar el código del juego")


async def clean_runs() -> None:
    from fastapi.testclient import TestClient
    from playwright.async_api import async_playwright
    from app import limpiar
    from app import main as server
    print("2f. descarga sin funciones de prueba · navegador", flush=True)
    run, m = await run_demo(free_request({"id": "un_developer"}))
    v = m["final_version"]
    info = await asyncio.to_thread(limpiar.clean_version, run.folder, v)
    path = run.folder / (info.get("archivo") or "x")
    check(info["ok"] and info["apagados"] == list(limpiar.STUB_ALL) and path.exists(),
          f"el juego demo se limpia y sigue funcionando ({info['detalle']})")
    async with async_playwright() as p:
        browser = None
        for channel in ("msedge", "chrome", None):
            try:
                browser = await (p.chromium.launch(channel=channel) if channel else p.chromium.launch())
                break
            except Exception:  # noqa: BLE001
                continue
        page = await browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(path.as_uri())
        await page.wait_for_timeout(600)
        out = await page.evaluate("""() => {
          const before = window.render_game_to_text();
          window.advanceTime(5000);
          let threw = false;
          try { window.__pruebas.inmortal(); window.__pruebas.completar_nivel(); } catch (e) { threw = true; }
          window.advanceTime = () => { throw new Error('volvió'); };
          return { before, after: window.render_game_to_text(), threw, again: typeof window.advanceTime };
        }""")
        await browser.close()
    check(out["before"] == "{}" and out["after"] == "{}" and not out["threw"] and not errors,
          "en el navegador: render_game_to_text da «{}», advanceTime y __pruebas no hacen nada y no lanzan errores")
    original = (run.folder / f"game_v{v}.html").read_text(encoding="utf-8")
    check(original.count(limpiar.MARK) == 0, "la descarga normal (game_vN.html) no cambia")
    (run.folder / "game_v8.html").write_text(FROZEN_GAME, encoding="utf-8")
    info = await asyncio.to_thread(limpiar.clean_version, run.folder, 8)
    check(info["ok"] and info["apagados"] == ["__pruebas"] and not info["intentos"][0]["ok"],
          "un juego cuyo bucle usa advanceTime: apagarlo lo congela, así que solo se apaga __pruebas")
    (run.folder / "game_v9.html").write_text(BROKEN_GAME, encoding="utf-8")
    info = await asyncio.to_thread(limpiar.clean_version, run.folder, 9)
    check(not info["ok"] and not (run.folder / "game_v9_sin_pruebas.html").exists(),
          f"si tampoco funciona así, no se entrega: {info['detalle']}")
    client = TestClient(server.app)
    res = await asyncio.to_thread(client.get, f"/api/runs/{run.id}/sin-pruebas/{v}")
    check(res.status_code == 200 and limpiar.MARK in res.text and "sin-pruebas" in res.headers.get("content-disposition", ""),
          "GET /api/runs/<id>/sin-pruebas/<versión> entrega el archivo limpio")
    res = await asyncio.to_thread(client.get, f"/api/runs/{run.id}/sin-pruebas/9")
    check(res.status_code == 409 and "no funciona" in res.json().get("detail", ""), "y 409 con el motivo si no se puede")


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


# ── 5. Libertad creativa: criterios generales y parecidos ───────────
def free_pieces() -> None:
    import json as _json
    from app import diseno
    from app.unit import criterios
    print("5a. criterios generales (Libertad creativa)", flush=True)
    gen = criterios.general_criteria(60)
    check(6 <= len(gen) <= 8 and not [x for c in gen for k in c["como_verificar"] if (x := criterios.check_problem(k))],
          f"{len(gen)} criterios generales, todos con chequeos válidos: {', '.join(c['id'] for c in gen)}")
    for mid in [m["id"] for m in metodos.load()[0]["metodos"]]:
        r = metodos.resolve(mid, "libre")
        if mid != "investigacion" and r["criterios_generales"] != "no":
            check(False, f"«{mid}» enciende los criterios generales")
    check(metodos.resolve("investigacion", "libre")["criterios_generales"] == "si"
          and metodos.resolve("investigacion", "clasico")["criterios_generales"] == "no"
          and metodos.resolve("completo", "libre")["criterios_generales"] == "no",
          "apagados por defecto; «Investigación completa» los enciende, solo en Libertad creativa")
    good = lambda escena="juego", **kw: _json.dumps({"escena": escena, "puntos": kw.get("puntos", 5),  # noqa: E731
                                                     "jugador": kw.get("jugador", {"x": 100, "y": 300})})
    snaps = [{"ms": 0, "text": good()}, {"ms": 5000, "text": good(puntos=50)}]
    runs = [{"acciones": ["mantener:ArrowLeft", "mantener:ArrowUp"], "antes": good(), "fotos": [{"ms": 500, "text": good(jugador={"x": 40, "y": 300})}]},
            {"acciones": ["anotar"], "antes": good(), "fotos": [{"ms": 100, "text": good(puntos=15)}]},
            {"acciones": ["perder"], "antes": good(), "fotos": [{"ms": 300, "text": good("fin")}]},
            {"acciones": ["perder", "mantener:Enter"], "antes": good(), "fotos": [{"ms": 600, "text": good("juego", puntos=0)}]}]
    browser = {"available": True, "errors": [], "sim": {"seconds": 60.0}}
    res = criterios.evaluate(gen, snaps, runs, browser=browser)
    check(all(r["auto"] == "pasa" for r in res.values()), "un juego que cumple el contrato pasa los 7")
    bad_runs = [dict(runs[0], fotos=[{"ms": 500, "text": good()}])] + runs[1:]
    res = criterios.evaluate(gen, [{"ms": 0, "text": good("jugando")}], bad_runs,
                             browser={"available": True, "errors": [{"msg": "ReferenceError: x", "count": 2}], "sim": {"seconds": 60.0}})
    check(res["gen-estado"]["auto"] == "falla" and res["gen-empieza"]["auto"] == "falla" and res["gen-control"]["auto"] == "falla"
          and res["gen-sin-errores"]["auto"] == "falla" and "errores_consola = 2" in res["gen-sin-errores"]["detalle"],
          "y uno que no: escena «jugando», el jugador no se mueve y 2 errores de consola fallan")
    check(criterios.evaluate(gen, snaps, runs, browser=None)["gen-sin-errores"]["auto"] is None,
          "sin la prueba del navegador, «sin dato»")

    print("5b. parecidos en Libertad creativa", flush=True)
    check(config.load_json("unit.json").get("parecidos_en_libre") is True, "parecidos_en_libre viene encendido")
    hits = diseno.parecidos_libre("Un laberinto con fantasmas que persiguen al jugador.")
    check(len(hits) == 1 and hits[0]["plantilla"] == "laberinto" and hits[0]["bloquea"], "«fantasmas» en el prompt: el del laberinto, que bloquea")
    check(not diseno.parecidos_libre("Un laberinto sin fantasmas ni ranas, con robots."), "negados («sin fantasmas», «ni ranas») no cuentan")
    check(not diseno.parecidos_libre("Una casa fantasmagórica con murciélagos."), "palabras completas: «fantasmagórica» no es «fantasma»")
    frog = diseno.parecidos_libre("Una rana cruza la carretera.")
    check(len(frog) == 1 and not frog[0]["bloquea"], "«rana» en el prompt: el de cruza el camino, solo un aviso")
    added = diseno.parecidos_agregados_libre("Una nave esquiva meteoritos.", "function dibujarFantasma() {}", codigo=True)
    check(len(added) == 1 and added[0]["bloquea"] and added[0]["palabras"] == ["fantasma"],
          "en el código del juego (también en camelCase), uno que el usuario no escribió bloquea")
    check(not diseno.parecidos_agregados_libre("Un laberinto con fantasmas.", "const fantasma = 1;", codigo=True),
          "si ya estaba en el prompt, no se repite")


async def free_runs() -> None:
    print("5a. criterios generales · corridas demo", flush=True)
    with Spy() as spy:
        run, m = await run_demo(free_request({**LEAN_FREE, "criterios_generales": "si"}))
    dev = spy.first("developer")
    spec = (run.folder / "spec.md").read_text(encoding="utf-8")
    crit = m["criterios"] or {}
    check(dev and "CRITERIOS GENERALES DE LA UNIDAD" in dev[0] and "[gen-estado]" in dev[0] and "window.__pruebas expone" in dev[0],
          "el developer (sin planner) recibe los 7 criterios con su id, el contrato del estado y las funciones de prueba")
    check(all(f"[{c}]" in spec for c in ("gen-estado", "gen-fin", "gen-sin-errores")), "van al spec.md con su id")
    v1 = (m["criterios_por_version"] or {}).get("1")
    test1 = json.loads((run.folder / "test_v1.json").read_text(encoding="utf-8"))
    check(any("[gen-sin-errores]" in p for p in test1["problems"]),
          f"en la v1 (con el error de consola) falla gen-sin-errores y bloquea, como un criterio de plantilla ({v1} %)")
    check(m["approved"] and m["rounds"] == 2 and crit.get("total") == 7 and crit.get("pct_auto") == 100.0
          and m["criterios_generales"] and len(m["criterios_generales"]) == 7,
          f"la v2 pasa los 7, medidos por el código; cuentan en el % ({crit.get('pct')} %)")
    run, m = await run_demo(free_request({"id": "completo"}))
    check(m["criterios"] is None and m["criterios_generales"] is None, "con «Completo», Libertad creativa sigue sin criterios")

    print("5b. parecidos en Libertad creativa · corridas demo", flush=True)
    ghost = IDEA.replace("Una nave esquiva meteoritos", "Un fantasma esquiva meteoritos")
    run, m = await run_demo(free_request({"id": "un_developer"}, prompt=ghost))
    ip = m["propiedad_intelectual"]
    check(ip["parecidos"] and not ip["publicable"] and "parecido activo con un clásico" in ip["motivos_no_publicable"],
          "un prompt con «fantasma» queda no publicable, con el motivo")
    warned = [e for e in run.events if e.get("type") == "text" and e.get("tone") == "warn" and "parecido activo" in e.get("text", "")]
    check(bool(warned), "y el orquestador lo avisa en su panel")
    run, m = await run_demo(free_request({"id": "un_developer"}, prompt=IDEA.replace("Una nave", "Una rana")))
    ip = m["propiedad_intelectual"]
    check(ip["parecidos"] and ip["publicable"], "con «rana», solo un aviso: sigue publicable")
    with unit_cfg(parecidos_en_libre=False):
        run, m = await run_demo(free_request({"id": "un_developer"}, prompt=ghost))
    check(not m["propiedad_intelectual"]["parecidos"] and m["propiedad_intelectual"]["publicable"],
          "con parecidos_en_libre apagado, como antes: sin parecidos en Libertad creativa")


# ── 6. modelo mínimo del revisor: jueces débiles ─────────────────────
def weak_pieces() -> None:
    print("6. jueces débiles", flush=True)
    data, _ = metodos.load()
    text = "Este modelo suele aprobar casi todo; para juzgar se recomienda gemini-3.8-flash o superior."
    check(data["jueces_debiles"]["modelos"] == ["*:gemini-3.5-flash-lite"] and data["jueces_debiles"]["aviso"] == text,
          "config/metodos.json: la lista empieza con gemini-3.5-flash-lite, con el aviso")
    check(metodos.weak_judge("gemini:gemini-3.5-flash-lite") == text and not metodos.weak_judge("gemini:gemini-3.8-flash")
          and not metodos.weak_judge("groq:openai/gpt-oss-20b"), "gemini-3.5-flash-lite es débil; 3.8-flash y gpt-oss no")
    roles = config.load_json("unit.json")["roles"]
    check(not any(metodos.weak_judge(r.get("default_model", "")) for r in roles.values()),
          "los modelos por defecto no cambian (ninguno está en la lista)")
    check(metodos.public()["jueces_debiles"]["aviso"] == text, "la interfaz recibe la lista y el aviso (/api/config)")


async def weak_runs() -> None:
    print("6. jueces débiles · corridas demo (el demo, marcado como débil solo en esta prueba)", flush=True)
    original = config.load_json

    def load_json(name: str):
        data = original(name)
        if name == "metodos.json":
            data = {**data, "jueces_debiles": {**data["jueces_debiles"], "modelos": ["demo:*"]}}
        return data

    config.load_json = load_json
    try:
        run, m = await run_demo(free_request({"id": "eficiente"}, agents=["playtester"]))
        weak = [i for i in m["issues"] if i["kind"] == "juez_debil"]
        check(sorted(i["role"] for i in weak) == ["playtester", "reviewer"] and "gemini-3.8-flash o superior" in weak[0]["detail"],
              "el reviewer y el playtester con un modelo débil: la traba juez_debil queda en metrics.json")
        panel = [e for e in run.events if e.get("type") == "text" and e.get("agent") == "reviewer" and "aprobar casi todo" in e.get("text", "")]
        check(bool(panel) and m["approved"], "el aviso sale en el panel del reviewer, y la corrida sigue igual")
        run, m = await run_demo(free_request({"id": "un_developer"}))
        check(not any(i["kind"] == "juez_debil" for i in m["issues"]), "sin jueces (Un solo developer), no hay aviso")
    finally:
        config.load_json = original


# ── 4. preparar la medición de tokens (perfil groq-pago) ────────────
def measure_pieces() -> None:
    import contextlib
    import io
    from app.unit import metrics
    from pruebas import perfiles
    print("4. medición: perfil groq-pago, plan con costo y --confirmar", flush=True)
    models = perfiles.models_for("groq-pago", ("planner", "developer", "tester", "reviewer", "playtester"))
    check(set(models.values()) == {"groq:openai/gpt-oss-120b"}, "groq-pago: gpt-oss-120b en todos los roles")
    prices = config.load_json("unit.json").get("precios_usd_por_mtok") or {}
    check({"groq:openai/gpt-oss-120b", "groq:openai/gpt-oss-20b"} <= set(prices), "precios de referencia en config/unit.json")
    items = metrics.load_all({})
    one = perfiles.estimate_run(items, tipo="serpiente", models=models, metodo={"id": "un_developer"})
    par = perfiles.estimate_run(items, tipo="serpiente", models=models,
                                metodo={"id": "personalizado", "planner": "no", "jueces": "ninguno", "retroalimentacion":
                                        "precisa", "ediciones": "parches", "base": "esqueleto", "versiones_paralelas": "2"})
    check(one["tokens"] > 0 and one["usd"] > 0, f"una corrida de Un solo developer: ≈{one['tokens']:,} tokens, ≈US${one['usd']:.4f}")
    check(par["tokens"] > one["tokens"], "con 2 versiones en paralelo se estiman más tokens")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        plan = perfiles.print_plan([{"plantilla": "serpiente", "metodo": {"id": m}, "metodo_id": m}
                                    for m in ("completo", "investigacion")], models, perfil="groq-pago", key="metodo_id",
                                   title="2 corridas")
    text = out.getvalue()
    check(plan["corridas"] == 2 and "US$" in text and "gpt-oss-120b" in text and "gpt-oss-20b" in text,
          f"el plan imprime corridas, tokens y US$ (≈{plan['entrada'] + plan['salida']:,} tokens, ≈US${plan['usd']:.2f}), "
          "con el modelo barato de la cascada")


async def measure_runs() -> None:
    import subprocess
    from app.models.base import ModelError
    from app.unit import orchestrator
    print("4. medición · demo", flush=True)
    py = sys.executable
    res = subprocess.run([py, "-m", "pruebas.experimento_metodos", "--demo", "--metodos", "un_developer,investigacion",
                          "--plantillas", "serpiente"], capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 0 and "PLAN · 2 corridas" in res.stdout and "No arrancó" in res.stdout and "→" not in res.stdout,
          "experimento_metodos sin --confirmar: imprime el plan y no arranca")
    res = subprocess.run([py, "-m", "pruebas.experimento_metodos", "--demo", "--metodos", "un_developer,investigacion",
                          "--plantillas", "serpiente", "--confirmar"], capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 0 and res.stdout.count("→ ") == 2 and "investigacion" in res.stdout and "✓ terminado" in res.stdout,
          "con --confirmar corre las 2 corridas demo e imprime la tabla")
    res = subprocess.run([py, "-m", "pruebas.experimento_skills", "--demo", "--modos", "fijas", "--plantillas", "serpiente"],
                         capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 0 and "PLAN · 1 corridas" in res.stdout and "No arrancó" in res.stdout,
          "experimento_skills: también imprime el plan y espera --confirmar")
    res = subprocess.run([py, "-m", "pruebas.experimento_metodos", "--perfil", "groq-pago", "--metodos", "completo",
                          "--plantillas", "laberinto"], capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 0 and "gpt-oss-120b en todos los roles" in res.stdout and "US$" in res.stdout,
          "--perfil groq-pago sin --confirmar: solo el plan (no gasta)")
    # --sin-reintentos-503: un 503 corta la corrida sin esperar reintentos.
    original = demo.DemoClient.chat

    async def busy(client, model, system, messages, **kw):
        raise ModelError("error del proveedor (503): high demand", status=503, retryable=True, kind="server")

    demo.DemoClient.chat = busy
    orchestrator.NO_RETRY_KINDS = {"server"}
    try:
        import time as _time
        t0 = _time.monotonic()
        run, m = await run_demo(free_request({"id": "un_developer"}))
        check(m["status"] == "error" and "503" in (m["error"] or "") and _time.monotonic() - t0 < 30
              and not any(i["kind"] == "server" and "reintento" in i["detail"] for i in m["issues"]),
              "con NO_RETRY_KINDS={'server'} (--sin-reintentos-503), un 503 corta la corrida sin reintentar")
    finally:
        demo.DemoClient.chat = original
        orchestrator.NO_RETRY_KINDS = set()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rapido", action="store_true", help="solo las piezas, sin corridas demo")
    parser.add_argument("--solo", default="", help="partes a correr, separadas por comas (por ejemplo 1,3)")
    args = parser.parse_args()
    parts = {p.strip() for p in args.solo.split(",") if p.strip()}
    want = (lambda p: not parts or p in parts)  # noqa: E731
    pieces = [("1", principle_pieces), ("2", switches_pieces), ("2e", growth_pieces), ("2f", clean_pieces),
              ("3", continuation_pieces), ("4", measure_pieces), ("5", free_pieces), ("6", weak_pieces)]
    runs = [("1", principle_runs), ("2", switches_runs), ("2e", growth_runs), ("2f", clean_runs),
            ("3", continuation_runs), ("4", measure_runs), ("5", free_runs), ("6", weak_runs)]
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
