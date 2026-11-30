"""Prueba de la base «esqueleto» y de la biblioteca de arreglos verificados (app/esqueletos.py, app/unit/arreglos.py),
sin API.

    python -m pruebas.probar_arreglos            # piezas sueltas y corridas demo (≈4 min)
    python -m pruebas.probar_arreglos --rapido   # solo las piezas, sin corridas ni navegador

1. Piezas: los interruptores base y biblioteca de cada método y modo; la firma de los errores; lo que falló y lo que
   se arregló; el cambio que se guarda (parches o diff); el anonimizado; el filtro de marcas y de parecidos; la
   búsqueda por niveles con su tope; la siembra que quedó en config/arreglos.jsonl y las tablas de las métricas.
2. Corridas demo en «Crea un clásico» (laberinto), con la biblioteca en un archivo temporal:
   - «Un solo developer» parte del esqueleto y lo adapta con un parche: se aprueba en la vuelta 1;
   - «Completo» sigue desde cero: el developer no recibe el esqueleto;
   - un método sin biblioteca donde la adaptación rompe las vidas y la vuelta 2 las arregla: se guarda el arreglo;
   - el mismo caso con biblioteca: la vuelta 2 recibe ese arreglo y lo aplica; metrics.json lo registra.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

from app import metodos
from app.models import demo
from app.models.base import content_text
from app.unit import arreglos, metrics

FAILS: list[str] = []
CHECKS = 0


def check(ok: bool, what: str) -> None:
    global CHECKS
    CHECKS += 1
    print(("  ✓ " if ok else "  ✗ ") + what, flush=True)
    if not ok:
        FAILS.append(what)


CRIT = [
    {"id": "vidas-iniciales", "texto": "Al empezar la partida hay 3 vidas.", "como_verificar": [{"campo": "vidas", "ms": 0, "espera": "= 3"}]},
    {"id": "nivel-2", "texto": "Al recoger todo, el nivel pasa a 2.",
     "como_verificar": [{"campo": "nivel", "accion": ["completar_nivel"], "ms": 2000, "espera": "= antes + 1"}]},
    {"id": "vel-tope", "texto": "Nunca pasa de 600 px/s.", "como_verificar": [{"campo": "vel", "ms": "siempre", "espera": "<= 600"}]},
]


def record(rid: str, plantilla: str, tipo: str, key: str, clase: str, corrida: str = "otra", fecha: str = "2026-11-20") -> dict:
    return {"id": rid, "plantilla": plantilla, "tipo": tipo, "criterio": key if tipo == "criterio" else None,
            "firma": key if tipo == "error" else None, "clase": clase, "detalle": "",
            "parche": {"formato": "diff", "texto": f"@@ -1 +1 @@\n-  viejo_{rid} = 1;\n+  nuevo_{rid} = 2;"},
            "modelo": "groq:x", "fecha": fecha, "corrida": corrida, "versiones": [1, 2], "verificado": True, "origen": "corrida"}


def pieces() -> None:
    print("1. interruptores base y biblioteca", flush=True)
    data, warnings = metodos.load()
    check(not warnings, f"config/metodos.json sin avisos {warnings or ''}")
    want = {"completo": ("desde_cero", "no"), "un_developer": ("esqueleto", "no"), "juez_final": ("esqueleto", "no"),
            "eficiente": ("esqueleto", "si"), "personalizado": ("desde_cero", "no")}
    got = {mid: (metodos.resolve(mid, "clasico")["base"], metodos.resolve(mid, "clasico")["biblioteca"]) for mid in want}
    check(got == want, f"en Crea un clásico: {got}")
    check(all(metodos.resolve(mid, "libre")["base"] == "desde_cero" for mid in want),
          "en Libertad creativa todos van desde cero")
    check(metodos.resolve("eficiente", "libre")["biblioteca"] == "si", "Eficiente usa la biblioteca también en Libertad creativa")
    custom = metodos.resolve({"id": "personalizado", "base": "esqueleto", "biblioteca": "si"}, "clasico")
    check(custom["base"] == "esqueleto" and custom["biblioteca"] == "si", "el personalizado toma base y biblioteca")
    check(metodos.resolve({"id": "personalizado", "base": "esqueleto"}, "libre")["base"] == "desde_cero",
          "el personalizado tampoco tiene esqueleto en Libertad creativa")
    check("esqueleto · biblioteca de arreglos" in metodos.signature(metodos.resolve("eficiente", "clasico")),
          f"la firma: {metodos.signature(metodos.resolve('eficiente', 'clasico'))}")
    check(metodos.signature({"id": "completo"}).endswith("desde cero · sin biblioteca"),
          "las corridas anteriores cuentan como desde cero y sin biblioteca")

    print("2. firmas y fallas", flush=True)
    check(arreglos.firma("ReferenceError: dibujarNave is not defined")[0] == "ReferenceError: ‹x› is not defined", "firma de un nombre que no existe")
    f, c = arreglos.firma("error en consola: TypeError: Cannot read properties of undefined (reading 'x') (×4)")
    check(f == "TypeError: Cannot read properties of undefined (reading ‹x›)" and c == "TypeError", f"sin conteo ni nombres: {f}")
    check(arreglos.firma("SyntaxError: Unexpected token '<' (línea 86 del HTML)")[0] == "SyntaxError: Unexpected token ‹x›", "sin línea")
    auto = {"vidas-iniciales": {"auto": "falla", "detalle": "vidas = 2"}, "nivel-2": {"auto": "falla", "detalle": "falta"},
            "vel-tope": {"auto": "pasa"}}
    items = arreglos.fallas(auto, [{"msg": "ReferenceError: foo is not defined"}], CRIT)
    check(set(items) == {"criterio:vidas-iniciales", "criterio:nivel-2", "error:ReferenceError: ‹x› is not defined"},
          f"lo que falló: {sorted(items)}")
    check(items["criterio:nivel-2"]["clase"] == "accion" and items["criterio:vidas-iniciales"]["clase"] == "inicio",
          "tipo de criterio: accion e inicio")
    after = {"vidas-iniciales": {"auto": "pasa"}, "nivel-2": {"auto": None}}
    browser = {"available": True, "errors": []}
    check(arreglos.arreglado("criterio:vidas-iniciales", after, browser, {}) and not arreglos.arreglado("criterio:nivel-2", after, browser, {}),
          "un criterio se arregla si pasa; «sin dato» no cuenta")
    check(arreglos.arreglado("error:ReferenceError: ‹x› is not defined", after, browser, {})
          and not arreglos.arreglado("error:x", after, {"available": False}, {}), "un error se arregla si el navegador ya no lo ve")

    print("3. el cambio que se guarda", flush=True)
    old = "const P = {\n  vidas: 2,\n};\nfunction dibujar() {\n  ctx.fillText('Hola', 1, 1);\n}\n"
    new = old.replace("vidas: 2", "vidas: 3")
    blocks = [{"buscar": "  vidas: 2,", "reemplazar": "  vidas: 3,"}, {"buscar": "  ctx.fillText('Hola', 1, 1);", "reemplazar": "  ctx.fillText('Chau', 1, 1);"}]
    p = arreglos.parche(old, new, {"formato": "parches", "bloques": blocks}, ["vidas"], [])
    check(p and p["formato"] == "buscar_reemplazar" and "vidas: 3" in p["texto"] and "Chau" not in p["texto"],
          "de los parches, solo el bloque que toca lo que falló")
    p = arreglos.parche(old, new, {"formato": "archivo"}, ["vidas"], [])
    check(p and p["formato"] == "diff" and "-  vidas: 2," in p["texto"] and "+  vidas: 3," in p["texto"], "de un archivo completo, el diff")
    check(arreglos.parche(old, old.replace("Hola", "Chau"), {"formato": "archivo"}, ["vidas"], []) is None,
          "si el cambio no toca lo que falló, no se guarda")
    big_old = "\n".join(f"linea{i} = {i};" for i in range(300))
    big_new = big_old.replace("linea150 = 150;", "linea150 = 151;").replace("linea10 = 10;", "linea10 = 11;")
    p = arreglos.parche(big_old, big_new, {"formato": "archivo"}, [], [151])
    check(p and "linea150" in p["texto"] and "linea10 " not in p["texto"], "un error de sintaxis: el trozo cerca de su línea")

    print("4. privacidad y propiedad intelectual", flush=True)
    names = arreglos.sensibles_de_corrida("", {}, "Nombres: Mirna — la faroleta; Rafaguín — el viento", "# El faro de Mirna\n")
    check({"Mirna", "Rafaguín"} <= names, f"nombres de la biblia y del título: {sorted(names)}")
    text = ("<title>El faro de Mirna</title>\n<p>Hola mundo</p>\n  // Mirna sube\n  const dibujarMirna = () => texto('Mirna gana', 1, 2);\n"
            "  if (S.escena === 'juego') ctx.font = 'bold 16px monospace'; tecla('ArrowLeft'); c = '#ff8800'; m = 'UTF-8';")
    out = arreglos.anonimizar(text, names)
    check("Mirna" not in out and "Hola mundo" not in out and "«texto»" in out and "«nombre»" in out, "sin textos visibles ni nombres")
    check(all(k in out for k in ("'juego'", "'bold 16px monospace'", "'ArrowLeft'", "'#ff8800'", "'UTF-8'")),
          "las cadenas de código se quedan")
    item = {"tipo": "criterio", "criterio": "vidas-iniciales", "clase": "inicio", "detalle": "[vidas-iniciales] …"}
    rec, why = arreglos.crear(item, plantilla="laberinto", anterior=old, nuevo=new + "// como en Galaga\n" + "vidas = 3;\n",
                              edicion={"formato": "archivo"}, criterios=CRIT, modelo="groq:x", corrida="r1", versiones=[1, 2])
    check(rec is None and "marcas" in why, f"el filtro de marcas lo descarta ({why})")
    rec, why = arreglos.crear(item, plantilla="laberinto", anterior=old, nuevo=new.replace("};", "};\n// la polilla es un fantasma\nconst vidas = 3;"),
                              edicion={"formato": "archivo"}, criterios=CRIT, modelo="groq:x", corrida="r1", versiones=[1, 2])
    check(rec is None and "parecido" in why, f"un parecido con un clásico lo descarta ({why})")
    rec, why = arreglos.crear(item, plantilla="laberinto", anterior=old, nuevo=new, edicion={"formato": "archivo"}, criterios=CRIT,
                              modelo="groq:x", corrida="r1", versiones=[1, 2])
    check(rec is not None and rec["verificado"] and rec["plantilla"] == "laberinto" and rec["criterio"] == "vidas-iniciales",
          "un arreglo limpio se arma con plantilla, criterio, parche, modelo, fecha, corrida y verificado")
    tmp = Path(tempfile.mkdtemp()) / "arreglos.jsonl"
    check(arreglos.guardar(rec, tmp) and not arreglos.guardar(rec, tmp) and len(arreglos.cargar(tmp)) == 1, "no se repite")

    print("5. ofrecerlos", flush=True)
    regs = [record("a1", "laberinto", "criterio", "vidas-iniciales", "inicio"),
            record("a2", "serpiente", "criterio", "vidas-iniciales", "inicio", fecha="2026-11-25"),
            record("a3", "serpiente", "criterio", "largo-inicial", "inicio"),
            record("a4", "laberinto", "criterio", "nivel-2", "accion", corrida="esta"),
            record("a5", "invasores", "error", "ReferenceError: ‹x› is not defined", "ReferenceError"),
            record("a6", "invasores", "error", "TypeError: ‹x› is not a function", "TypeError")]
    out = arreglos.sugerir("laberinto", {k: items[k] for k in items}, excluir="esta", registros=regs)
    ids = [s["registro"]["id"] for s in out]
    check(len(out) == 3, f"hasta 3: {ids}")
    check(ids[0] == "a1", "primero el de la misma plantilla y el mismo criterio")
    check("a4" not in ids, "no ofrece arreglos de la misma corrida")
    check("a5" in ids, "la misma firma de error, en otra plantilla")
    one = arreglos.sugerir("laberinto", {"criterio:vidas-iniciales": items["criterio:vidas-iniciales"]}, registros=regs)
    check([s["registro"]["id"] for s in one] == ["a1", "a2", "a3"], "para una falla: misma plantilla, mismo criterio en otra y mismo tipo")
    check(sum(s["tokens"] for s in out) <= arreglos.TOPE_BLOQUE, "respeta el tope de tokens")
    long_regs = [dict(record(f"l{i}", "laberinto", "criterio", "vidas-iniciales", "inicio"),
                      parche={"formato": "diff", "texto": "\n".join(f"+ linea larga número {k} " * 3 for k in range(60))}) for i in range(3)]
    capped = arreglos.sugerir("laberinto", {"criterio:vidas-iniciales": items["criterio:vidas-iniciales"]}, registros=long_regs)
    check(all(s["tokens"] <= arreglos.TOPE_UNO + 40 for s in capped) and sum(s["tokens"] for s in capped) <= arreglos.TOPE_BLOQUE,
          f"cada uno recortado: {[s['tokens'] for s in capped]} tokens")
    block = arreglos.bloque(out)
    check(block.count("```diff") == 3 and "ARREGLOS QUE FUNCIONARON ANTES" in block and "<<<<<<< BUSCAR" not in block,
          "el bloque para el developer: diffs, no bloques de BUSCAR")

    print("6. la siembra y las métricas", flush=True)
    seeds = arreglos.cargar()
    check(len(seeds) >= 2 and all(r["verificado"] and r["origen"] in ("siembra", "corrida") for r in seeds),
          f"config/arreglos.jsonl: {len(seeds)} arreglos verificados")
    from app import marcas
    check(not any(marcas.find(json.dumps(r, ensure_ascii=False)) for r in seeds), "ninguno nombra una marca")
    items_m = [
        {"run_id": "x1", "status": "approved", "approved": True, "mode": "clasico", "tokens_total": 1000, "rounds": 2,
         "base": {"tipo": "esqueleto"}, "biblioteca": {"activa": True, "seguimiento": [
             {"ofrecidos": 2, "arreglado": True}, {"ofrecidos": 0, "arreglado": False}]}},
        {"run_id": "x2", "status": "not_approved", "approved": False, "mode": "clasico", "tokens_total": 3000, "rounds": 3,
         "base": {"tipo": "desde_cero"}, "biblioteca": {"activa": False, "seguimiento": [
             {"ofrecidos": 0, "arreglado": True}, {"ofrecidos": 0, "arreglado": False}]}},
    ]
    lib = metrics.compare_library(items_m)["grupos"]
    check(lib["con"]["tasa"] == 100.0 and lib["sin_coincidencias"]["tasa"] == 0.0 and lib["sin"]["tasa"] == 50.0,
          f"tasa de arreglo con y sin biblioteca: {lib}")
    base = metrics.compare_base(items_m)
    check(base["esqueleto"]["tokens_por_aprobado"] == 1000 and base["desde_cero"]["tokens_por_aprobado"] is None,
          "tabla por base con tokens por juego aprobado")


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
    saved_path, saved_flag = arreglos.RUTA, arreglos.ACEPTAR_DEMO
    tmp = Path(tempfile.mkdtemp()) / "arreglos.jsonl"
    if saved_path.exists():
        shutil.copyfile(saved_path, tmp)
    arreglos.RUTA, arreglos.ACEPTAR_DEMO = tmp, True
    seeded = len(arreglos.cargar())
    models = {r: "demo:simulado" for r in ("planner", "developer", "tester", "reviewer", "playtester")}
    tipo = clasicos.get("laberinto")
    opts = clasicos.normalize_choice(tipo, None)
    prompt = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts), clasicos.load_sections()[0])
    lean = {"id": "personalizado", "planner": "no", "jueces": "ninguno", "retroalimentacion": "precisa", "ediciones": "parches",
            "base": "esqueleto"}

    async def run(metodo, romper=False):
        seen.clear()
        demo.DemoClient.romper_esqueleto = romper
        req = RunRequest(prompt=prompt, models=models, mode="clasico", clasico="laberinto", opciones=opts, metodo=metodo)
        created = await server.create_run(req)
        r = server.manager.get(created["run_id"])
        await r.task
        m = json.loads((r.folder / "metrics.json").read_text(encoding="utf-8"))
        dev = [content_text(s["messages"][0]["content"]) for s in seen if s["role"] == "developer"]
        print(f"{metodo.get('id') if isinstance(metodo, dict) else metodo} · {r.id}: {m['status']}, {m['rounds']} vuelta(s), "
              f"{m['tokens_total']:,} tokens", flush=True)
        return r, m, dev

    try:
        r, m, dev = await run({"id": "un_developer"})
        check(m["base"]["tipo"] == "esqueleto" and (r.folder / "game_v0.html").exists(), "«Un solo developer»: parte del esqueleto (game_v0.html)")
        check(dev and "ESQUELETO (game_v0.html)" in dev[0] and "<<<<<<< BUSCAR" in dev[0] and "  titulo: '" in dev[0],
              "la vuelta 1 recibe el esqueleto con los números puestos y el formato de parches")
        check(m["base"]["esqueleto"]["adaptado"] == {"vuelta": 1, "como": "parches"}, "lo adapta con un parche")
        detail = (m["criterios"] or {}).get("detalle") or {}
        autos = [d["auto"] for d in detail.values() if d.get("auto")]
        check(m["approved"] and m["rounds"] == 1 and autos and all(a == "pasa" for a in autos),
              f"se aprueba en la vuelta 1 con todos los criterios automáticos ({autos.count('pasa')} de {len(autos)})")
        check("Demo · " in (r.folder / "game.html").read_text(encoding="utf-8"), "el juego final trae el título adaptado")
        check((m["huellas"].get("bucle-de-juego-paso-fijo") or {}).get("en_esqueleto") is True, "las huellas dicen si venían del esqueleto")

        r, m, dev = await run({"id": "completo"})
        check(m["base"]["tipo"] == "desde_cero" and not (r.folder / "game_v0.html").exists()
              and dev and "ESQUELETO" not in dev[0], "«Completo» sigue desde cero: el developer no recibe el esqueleto")
        check(m["biblioteca"]["activa"] is False and not any("ARREGLOS QUE FUNCIONARON" in d for d in dev), "y sin biblioteca")
        errs = [x for x in arreglos.cargar() if x["corrida"] == r.id]
        check(any(x["tipo"] == "error" and x["firma"] == "ReferenceError: ‹x› is not defined" and x["parche"]["formato"] == "diff"
                  and "dibujarNave" in x["parche"]["texto"] for x in errs),
              "con cualquier método se guarda lo arreglado: el error de consola de la v1, con el diff del archivo completo")

        r, m, dev = await run(dict(lean, biblioteca="no"), romper=True)
        follow = m["biblioteca"]["seguimiento"]
        check(m["approved"] and m["rounds"] == 2, "la vuelta 1 rompe las vidas y la 2 las arregla")
        check(any(f["para"] == "criterio:vidas-iniciales" and f["arreglado"] and f["ofrecidos"] == 0 for f in follow),
              "seguimiento: vidas-iniciales falló en la v1, pasó en la v2, sin arreglos ofrecidos")
        new = [x for x in arreglos.cargar() if x["corrida"] == r.id]
        check(len(new) == 1 and new[0]["criterio"] == "vidas-iniciales" and new[0]["plantilla"] == "laberinto"
              and new[0]["parche"]["formato"] == "buscar_reemplazar" and m["biblioteca"]["guardados"] == [new[0]["id"]],
              "se guardó el arreglo, con el parche de buscar y reemplazar")
        check(not any("ARREGLOS QUE FUNCIONARON" in d for d in dev), "sin biblioteca no se ofrece nada")
        first = new[0]["id"] if new else ""
        before = len(arreglos.cargar())

        r, m, dev = await run(dict(lean, biblioteca="si"), romper=True)
        offers = [o for o in m["biblioteca"]["ofrecidos"] if o["para"] == "criterio:vidas-iniciales"]
        check(len(dev) >= 2 and "ARREGLOS QUE FUNCIONARON ANTES" in dev[1] and "[vidas-iniciales]" in dev[1], "la vuelta 2 recibe el arreglo de antes")
        check(offers and first in offers[0]["arreglos"], "metrics.json registra qué arreglo se ofreció")
        check(any(f["para"] == "criterio:vidas-iniciales" and f["arreglado"] and f["ofrecidos"] >= 1 for f in m["biblioteca"]["seguimiento"]),
              "y que el criterio pasó en la vuelta siguiente")
        check(m["approved"] and len(arreglos.cargar()) == before and m["biblioteca"]["descartados"]
              and m["biblioteca"]["descartados"][0]["motivo"] == "ya estaba en la biblioteca", "el mismo arreglo no se guarda dos veces")
        check(len(arreglos.cargar()) > seeded, f"la biblioteca temporal pasó de {seeded} a {len(arreglos.cargar())} arreglos")
    finally:
        arreglos.RUTA, arreglos.ACEPTAR_DEMO = saved_path, saved_flag
        demo.DemoClient.romper_esqueleto = False
        demo.DemoClient.chat = original


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rapido", action="store_true", help="solo las piezas, sin corridas demo")
    args = parser.parse_args()
    pieces()
    if not args.rapido:
        print("7. corridas demo", flush=True)
        asyncio.run(demo_runs())
    print(f"\n{CHECKS - len(FAILS)} de {CHECKS} comprobaciones" + (": todo bien" if not FAILS else ""), flush=True)
    for f in FAILS:
        print(f"  ✗ {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
