"""Prueba las skills de skills/plataforma: formato, largo, sección «Cómo se verifica», marcas y código.

Uso:  python -m pruebas.probar_skills [nombre ...]

Para cada skill:
- frontmatter con name igual a la carpeta, description y metadata.estado;
- 150 líneas como máximo y una sección «## Cómo se verifica»;
- ningún nombre de config/marcas.json ni algo que parezca el nombre de una persona («Nombre Apellido» a
  mitad de frase, fuera del código; los términos técnicos que no son personas van en NO_PERSONAS);
- cada bloque ```js pasa `node --check`, y también cada <script> de un bloque ```html;
- con pruebas/skills/<nombre>.js arma una página con la preparación (lo que va antes de «// @pruebas»), los
  bloques de la skill (cada uno en su <script>) y las comprobaciones (lo que va después), la abre en el
  navegador sin interfaz y junta los resultados de prueba(nombre, condición). Si la skill trae un bloque
  ```html (una página completa), esa es la página: la preparación va al principio del <head>, y los demás
  bloques y las comprobaciones, antes de </body>. Si no, la página tiene un canvas #c de 480×360;
- una skill con código necesita su archivo de pruebas. Una skill sin bloques de código (las de diseño y
  revisión) no lo necesita, pero cumple las demás reglas.

Un bloque marcado ```js sin-probar no se ejecuta y se informa. La regla es que no quede ninguno.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import marcas  # noqa: E402
from app.unit import skills as skill_files  # noqa: E402

SKILLS = ROOT / "skills" / "plataforma"
TESTS = ROOT / "pruebas" / "skills"
MAX_LINES = 150
BLOCK_RE = re.compile(r"```(js|javascript|html)([^\n]*)\n(.*?)```", re.S)
SCRIPT_RE = re.compile(r"<script>(.*?)</script>", re.S)
HARNESS_JS = """window.__resultados = []; window.__errores = [];
window.addEventListener('error', (e) => window.__errores.push((e.message || 'error') + ' (línea ' + e.lineno + ')'));
function prueba(nombre, condicion) { window.__resultados.push({ nombre, ok: !!condicion }); }"""
HARNESS = ("""<!doctype html><html><head><meta charset="utf-8"></head><body>
<canvas id="c" width="480" height="360"></canvas>
<script>
""" + HARNESS_JS + """
</script>
{scripts}
</body></html>""")
# Palabras con mayúscula seguidas que no son personas.
NO_PERSONAS = {"Web Audio", "Input Map", "Project Settings", "Default Texture Filter"}
PERSONA_RE = re.compile(r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)+)\b")


def blocks(text: str) -> list[tuple[str, str, bool]]:
    """(lenguaje, código, sin-probar) de cada bloque; js y javascript cuentan igual."""
    return [("html" if m.group(1) == "html" else "js", m.group(3), "sin-probar" in m.group(2))
            for m in BLOCK_RE.finditer(text)]


def possible_people(text: str) -> list[str]:
    """«Nombre Apellido» a mitad de frase, fuera del frontmatter, los títulos y el código."""
    text = re.sub(r"\A---.*?\n---\n", "", text, flags=re.S)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`]*`", "", text)
    found = set()
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        for m in PERSONA_RE.finditer(line):
            before = line[:m.start()].rstrip()
            if before and before[-1] not in ".!?:|-*>(¿¡\"«" and m.group(1) not in NO_PERSONAS:
                found.add(m.group(1))
    return sorted(found)


def node_check(code: str) -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(code)
        path = f.name
    try:
        res = subprocess.run([node, "--check", path], capture_output=True, text=True, timeout=20)
        return None if res.returncode == 0 else (res.stderr.strip().splitlines() or ["error"])[-1]
    finally:
        Path(path).unlink(missing_ok=True)


def run_page(page_html: str) -> dict:
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "skill.html"
        path.write_text(page_html, encoding="utf-8")
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(path.as_uri())
            page.wait_for_timeout(300)
            out = page.evaluate("() => ({ resultados: window.__resultados || [], errores: window.__errores || [] })")
            browser.close()
    out["errores"] = sorted(set(out["errores"] + errors))
    return out


def build_page(code_blocks: list[tuple[str, str, bool]], prep: str, checks: str) -> tuple[str, list[str]]:
    """La página de prueba y los avisos (por ejemplo, más de un bloque html)."""
    pages = [code for lang, code, skip in code_blocks if lang == "html" and not skip]
    scripts = [f"<script>\n{code}\n</script>" for lang, code, skip in code_blocks if lang == "js" and not skip]
    scripts.append(f"<script>\n{checks}\n</script>")
    if not pages:
        return HARNESS.replace("{scripts}", "\n".join([f"<script>\n{prep}\n</script>"] + scripts)), []
    page = pages[0].replace("<head>", f"<head>\n<script>\n{HARNESS_JS}\n{prep}\n</script>", 1)
    page = page.replace("</body>", "\n".join(scripts) + "\n</body>", 1)
    return page, (["más de un bloque html: solo se prueba el primero"] if len(pages) > 1 else [])


def check_skill(folder: Path) -> dict:
    name = folder.name
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    skill = skill_files.find(name)
    problems = []
    if skill is None or skill.name != name:
        problems.append("frontmatter: name distinto del nombre de la carpeta")
    if skill is not None and not skill.description:
        problems.append("frontmatter: falta description")
    lines = text.count("\n") + 1
    if lines > MAX_LINES:
        problems.append(f"{lines} líneas (máximo {MAX_LINES})")
    if "## Cómo se verifica" not in text:
        problems.append("falta la sección «## Cómo se verifica»")
    found = marcas.find(text)
    if found:
        problems.append(f"nombra marcas: {', '.join(found)}")
    people = possible_people(text)
    if people:
        problems.append(f"¿nombres de personas?: {', '.join(people)}")
    code_blocks = blocks(text)
    untested = sum(1 for _, _, skip in code_blocks if skip)
    if untested:
        problems.append(f"{untested} bloque(s) marcados sin-probar")
    for i, (lang, code, skip) in enumerate(code_blocks, 1):
        if skip:
            continue
        for part in (SCRIPT_RE.findall(code) if lang == "html" else [code]):
            err = node_check(part)
            if err:
                problems.append(f"bloque {i}: node --check: {err}")
    test_file = TESTS / f"{name}.js"
    results = None
    if test_file.exists():
        prep, _, checks = test_file.read_text(encoding="utf-8").partition("// @pruebas")
        page, warnings = build_page(code_blocks, prep, checks)
        problems += warnings
        results = run_page(page)
        failed = [r["nombre"] for r in results["resultados"] if not r["ok"]]
        if results["errores"]:
            problems.append("errores al ejecutar: " + "; ".join(results["errores"][:3]))
        if failed:
            problems.append("comprobaciones que fallan: " + ", ".join(failed))
        if not results["resultados"]:
            problems.append("las comprobaciones no corrieron")
    elif code_blocks:
        problems.append(f"no hay pruebas en pruebas/skills/{name}.js")
    return {"skill": name, "estado": skill.status if skill else "?", "lineas": lines, "bloques": len(code_blocks),
            "comprobaciones": len(results["resultados"]) if results else 0,
            "tokens": skill_files.block_tokens([skill]) if skill else 0, "problemas": problems}


def main() -> int:
    names = sys.argv[1:] or sorted(p.name for p in SKILLS.iterdir() if (p / "SKILL.md").exists())
    bad = 0
    for name in names:
        r = check_skill(SKILLS / name)
        ok = not r["problemas"]
        bad += not ok
        print(f"{'✓' if ok else '✗'} {r['skill']:40} {r['estado']:9} {r['lineas']:4} líneas · {r['bloques']} bloques · "
              f"{r['comprobaciones']} comprobaciones · ≈{r['tokens']} tokens")
        for p in r["problemas"]:
            print(f"    - {html.unescape(p)}")
    print(json.dumps({"skills": len(names), "con_problemas": bad}))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
