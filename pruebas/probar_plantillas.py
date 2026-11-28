"""Prueba las 14 plantillas de «Crea un clásico» con todas sus opciones.

Uso:  python -m pruebas.probar_plantillas [--navegador]

Para cada plantilla, y cada combinación de dificultad, ritmo, controles y tema, verifica:
- que no queden espacios {…} sin llenar, ni en el prompt ni en los criterios;
- que el prompt no pase de 3.000 caracteres (con la sección Estilo de la plantilla y, con
  --navegador, también con la que escribe el editor de diseño);
- que no nombre marcas de config/marcas.json ni dispare parecidos con el diseño de fábrica;
- que los criterios se puedan evaluar (espera bien escrita) y que los números tengan sentido
  (tope mayor que el valor inicial, mínimos mayores que cero);
- que Normal + Clásico + los primeros controles y tema den el prompt guardado en
  pruebas/prompts_de_referencia.json (el de antes de las opciones), letra por letra.

Con --navegador levanta el servidor en un puerto libre, abre la interfaz con Playwright y compara el
prompt que arma web/opciones.js con el de Python en todas las combinaciones.
"""
from __future__ import annotations

import itertools
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import clasicos, diseno, marcas  # noqa: E402
from app.unit import criterios  # noqa: E402

REFERENCE = ROOT / "pruebas" / "prompts_de_referencia.json"


def combos(tipo: dict):
    o = tipo["opciones"]
    themes = [t["id"] for t in o.get("temas") or []] or [""]
    controls = [c["id"] for c in o.get("controles") or []] or [""]
    for level, pace, ctrl, theme in itertools.product(clasicos.LEVELS, clasicos.PACES, controls, themes):
        yield {"dificultad": level, "ritmo": pace, "controles": ctrl, "tema": theme}


def factory_design(tipo_id: str, data: dict) -> dict:
    prof = data["tipos"][tipo_id]
    pal = next(p for p in data["paletas"] if p["id"] == prof["paleta"])
    return {"epoca": prof["epoca"], "colores": pal["colores"]}


def number_sanity(tipo: dict, values: dict) -> list[str]:
    """Reglas de sentido común entre parámetros (por nombre)."""
    num = {k: float(v.replace(",", ".")) for k, v in values.items() if v.replace(",", "").replace(".", "").isdigit()}
    out = []
    pairs = [("vel_chispa", "vel_tope"), ("vel_perseguidores", "tope_perseguidores"), ("vel_inicial", "vel_tope"),
             ("vel_min_autos", "vel_max_autos")]
    for low, high in pairs:
        if low in num and high in num and num[low] >= num[high]:
            out.append(f"{low} ({values[low]}) no es menor que {high} ({values[high]})")
    for k, v in num.items():
        if v <= 0:
            out.append(f"{k} = {values[k]}")
    if "caida_s" in num and num["caida_s"] < 0.12:
        out.append("caida_s menor que el mínimo de 0,12 s")
    return out


def python_checks(catalog: dict, extra_estilo: dict[str, str] | None = None) -> tuple[int, list[str]]:
    sections = catalog["secciones"]
    data, _ = diseno.load()
    brands = marcas.load()
    reference = json.loads(REFERENCE.read_text(encoding="utf-8")) if REFERENCE.exists() else {}
    problems, total = [], 0
    for tipo in catalog["tipos"]:
        tid = tipo["id"]
        if reference.get(tid) and reference[tid] != tipo["prompt"]:
            problems.append(f"{tid}: Normal + Clásico ya no da el prompt de referencia")
        design = factory_design(tid, data)
        for opts in combos(tipo):
            total += 1
            label = f"{tid} {opts['dificultad']}/{opts['ritmo']}/{opts['controles']}" + (f"/{opts['tema']}" if opts["tema"] else "")
            values = clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts)
            prompt = clasicos.to_text(values, sections)
            left = clasicos.PLACEHOLDER_RE.findall(prompt)
            if left:
                problems.append(f"{label}: espacios sin llenar {left}")
            if len(prompt) > clasicos.MAX_PROMPT:
                problems.append(f"{label}: {len(prompt)} caracteres")
            if extra_estilo and tid in extra_estilo:
                with_design = clasicos.to_text({**values, "estilo": extra_estilo[tid]}, sections)
                if len(with_design) > clasicos.MAX_PROMPT:
                    problems.append(f"{label}: {len(with_design)} caracteres con el Estilo del editor de diseño")
            found = marcas.find(prompt, brands)
            if found:
                problems.append(f"{label}: nombra {found}")
            for p in diseno.parecidos(tid, design, prompt) + diseno.parecidos(tid, None, prompt):
                problems.append(f"{label}: parecido «{p['nota'][:60]}…»")
            crit, omitted = clasicos.criteria_for(tipo, opts, [])
            for c in crit:
                text = c["texto"] + " ".join(str(x.get("espera", "")) for x in c["como_verificar"])
                if clasicos.PLACEHOLDER_RE.search(text):
                    problems.append(f"{label}: criterio {c['id']} con espacios sin llenar")
                for x in c["como_verificar"]:
                    bad = criterios.check_problem(x)
                    if bad:
                        problems.append(f"{label}: criterio {c['id']}: {bad}")
            if omitted:
                problems.append(f"{label}: se omitieron criterios sin edición manual: {omitted}")
            # El estado lleva {x, y} y {x} propios: solo cuentan los espacios de las opciones.
            slots = set(clasicos.option_values(tipo["opciones"], opts))
            left_state = sorted({n for v in clasicos.estado_for(tipo, opts).values()
                                 for n in clasicos.PLACEHOLDER_RE.findall(v) if n in slots})
            if left_state:
                problems.append(f"{label}: estado con espacios sin llenar {left_state}")
            problems += [f"{label}: {p}" for p in number_sanity(tipo, clasicos.option_values(tipo["opciones"], opts))]
    return total, problems


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def browser_checks(catalog: dict) -> tuple[dict[str, str], list[str]]:
    """Compara el prompt de web/opciones.js con el de Python y lee el Estilo del editor de diseño."""
    from playwright.sync_api import sync_playwright

    port = free_port()
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                              cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    problems, estilos = [], {}
    try:
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/")
            page.wait_for_function("() => window.Opciones && window.Diseno && document.querySelector('.card')", timeout=15000)
            sections = catalog["secciones"]
            for tipo in catalog["tipos"]:
                estilos[tipo["id"]] = page.evaluate("(id) => window.Diseno.texto(id)", tipo["id"]) or ""
                for opts in combos(tipo):
                    js = page.evaluate("([id, o]) => window.Opciones.prompt(id, o)", [tipo["id"], opts])
                    py = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts), sections)
                    if js != py:
                        problems.append(f"{tipo['id']} {opts}: el navegador arma otro prompt que Python")
                        break
            problems += [f"error en la página: {e}" for e in errors]
            browser.close()
    finally:
        server.terminate()
    return estilos, problems


def main() -> int:
    catalog, warnings = clasicos.load()
    if warnings:
        print("avisos de config/clasicos.json:", *warnings, sep="\n- ")
    estilos, problems = {}, []
    if "--navegador" in sys.argv:
        estilos, problems = browser_checks(catalog)
        print(f"navegador: {len(catalog['tipos'])} plantillas, Estilo del editor de diseño leído de {len(estilos)}")
    total, more = python_checks(catalog, estilos)
    problems += more
    sizes = []
    for t in catalog["tipos"]:
        for o in combos(t):
            values = clasicos.render_sections(t["plantilla"], t["opciones"], o)
            if t["id"] in estilos:
                values["estilo"] = estilos[t["id"]]
            sizes.append((len(clasicos.to_text(values, catalog["secciones"])), t["id"], o))
    longest = max(sizes, key=lambda x: x[0])
    print(f"{total} combinaciones de {len(catalog['tipos'])} plantillas · prompt más largo: {longest[0]} caracteres "
          f"({longest[1]} {longest[2]})")
    for p in problems[:60]:
        print("✗", p)
    print("✓ todo en orden" if not problems and not warnings else f"{len(problems)} problema(s)")
    return 1 if problems or warnings else 0


if __name__ == "__main__":
    sys.exit(main())
