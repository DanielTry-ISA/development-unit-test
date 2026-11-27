"""Prueba las skills de skills/plataforma: formato, largo, sección «Cómo se verifica», marcas y código.

Uso:  python -m pruebas.probar_skills [nombre ...]

Para cada skill:
- frontmatter con name igual a la carpeta, description y metadata.estado;
- 150 líneas como máximo y una sección «## Cómo se verifica»;
- ningún nombre de config/marcas.json;
- cada bloque ```js pasa `node --check`;
- si existe pruebas/skills/<nombre>.js, arma una página con un canvas, esa preparación (lo que va antes
  de «// @pruebas»), los bloques de la skill (cada uno en su <script>) y las comprobaciones (lo que va
  después), la abre en el navegador sin interfaz y junta los resultados de prueba(nombre, condición).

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
BLOCK_RE = re.compile(r"```(js|javascript)([^\n]*)\n(.*?)```", re.S)
HARNESS = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<canvas id="c" width="480" height="360"></canvas>
<script>
window.__resultados = []; window.__errores = [];
window.addEventListener('error', (e) => window.__errores.push((e.message || 'error') + ' (línea ' + e.lineno + ')'));
function prueba(nombre, condicion) { window.__resultados.push({ nombre, ok: !!condicion }); }
</script>
{scripts}
</body></html>"""


def blocks(text: str) -> list[tuple[str, bool]]:
    return [(m.group(3), "sin-probar" in m.group(2)) for m in BLOCK_RE.finditer(text)]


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
            out = page.evaluate("() => ({ resultados: window.__resultados, errores: window.__errores })")
            browser.close()
    out["errores"] = sorted(set(out["errores"] + errors))
    return out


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
    code_blocks = blocks(text)
    untested = sum(1 for _, skip in code_blocks if skip)
    if untested:
        problems.append(f"{untested} bloque(s) marcados sin-probar")
    for i, (code, skip) in enumerate(code_blocks, 1):
        if skip:
            continue
        err = node_check(code)
        if err:
            problems.append(f"bloque {i}: node --check: {err}")
    test_file = TESTS / f"{name}.js"
    results = None
    if test_file.exists():
        prep, _, checks = test_file.read_text(encoding="utf-8").partition("// @pruebas")
        scripts = [f"<script>\n{prep}\n</script>"]
        scripts += [f"<script>\n{code}\n</script>" for code, skip in code_blocks if not skip]
        scripts.append(f"<script>\n{checks}\n</script>")
        results = run_page(HARNESS.replace("{scripts}", "\n".join(scripts)))
        failed = [r["nombre"] for r in results["resultados"] if not r["ok"]]
        if results["errores"]:
            problems.append("errores al ejecutar: " + "; ".join(results["errores"][:3]))
        if failed:
            problems.append("comprobaciones que fallan: " + ", ".join(failed))
        if not results["resultados"]:
            problems.append("las comprobaciones no corrieron")
    else:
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
