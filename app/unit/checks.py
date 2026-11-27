"""Pruebas automáticas del tester: chequeos estáticos y ejecución en navegador.

El tester es "código + modelo": este módulo es la parte de código. Si algo
falla aquí, el veredicto es "falla" sin gastar una llamada al modelo.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

from .. import config, marcas
from .browser_check import SIM_CHUNK_MS

EXTERNAL_PATTERNS = [
    re.compile(r"""\b(?:src|href)\s*=\s*["']\s*(?:https?:)?//[^"'\s]*""", re.I),
    re.compile(r"""@import\s+(?:url\()?\s*["']?(?:https?:)?//[^"')\s]*""", re.I),
    re.compile(r"""\bimport\s*(?:[\w{}*\s,]+from\s*)?["'](?:https?:)?//[^"']*""", re.I),
    re.compile(r"""\bfetch\s*\(\s*["'`](?:https?:)?//[^"'`]*""", re.I),
    re.compile(r"""url\(\s*["']?https?://[^"')\s]*""", re.I),
]
STORAGE_RE = re.compile(r"\b(localStorage|sessionStorage|indexedDB|document\.cookie)\b")
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
JS_TYPES = ("", "text/javascript", "application/javascript", "module")


def static_checks(code: str, workdir: Path, version: int) -> dict:
    low = code.lower()
    problems: list[str] = []

    has_canvas = "<canvas" in low or re.search(r"createElement\(\s*['\"]canvas", code) is not None
    if not has_canvas:
        problems.append("no hay <canvas>: el juego debe dibujarse en un canvas 2D")
    complete = "</html>" in low
    if not complete:
        problems.append("el archivo está incompleto (falta </html>): la respuesta probablemente se cortó")
    external = sorted({m.group(0)[:90] for pat in EXTERNAL_PATTERNS for m in pat.finditer(code)})
    if external:
        problems.append("usa recursos externos (prohibido): " + ", ".join(external[:3]))
    storage = sorted(set(STORAGE_RE.findall(code)))
    if storage:
        problems.append(f"usa {', '.join(storage)}: falla en el iframe aislado donde se publica el juego")

    syntax = check_syntax(code, workdir, version)
    problems.extend(syntax["errors"])
    # Marcas, juegos o personajes conocidos en lo que ve el jugador: es una advertencia, no una falla.
    # La decide el reviewer, que la lee en el reporte (la lista es simple y puede equivocarse).
    brands = marcas.find(marcas.visible_text(code))
    return {
        "brands": brands,
        "canvas": has_canvas,
        "complete": complete,
        "external": external,
        "storage": storage,
        "syntax": syntax,
        "problems": problems,
    }


def check_syntax(code: str, workdir: Path, version: int) -> dict:
    """Revisa la sintaxis de cada <script> en línea con `node --check`, si Node está instalado."""
    node = shutil.which("node")
    if not node:
        return {"available": False, "scripts": 0, "errors": []}
    errors: list[str] = []
    count = 0
    for i, match in enumerate(SCRIPT_RE.finditer(code)):
        attrs, body = match.group(1), match.group(2)
        if re.search(r"\bsrc\s*=", attrs, re.I) or not body.strip():
            continue
        type_match = re.search(r"""type\s*=\s*["']?([\w/+-]+)""", attrs, re.I)
        script_type = type_match.group(1).lower() if type_match else ""
        if script_type not in JS_TYPES:
            continue
        count += 1
        path = workdir / f"_check_v{version}_{i}{'.mjs' if script_type == 'module' else '.js'}"
        path.write_text(body, encoding="utf-8")
        try:
            result = subprocess.run(
                [node, "--check", str(path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        finally:
            path.unlink(missing_ok=True)
        if result.returncode != 0:
            base_line = code[: match.start(2)].count("\n")
            errors.append(_node_error(result.stderr, base_line))
    return {"available": True, "scripts": count, "errors": errors}


def _node_error(stderr: str, base_line: int) -> str:
    lines = [l for l in stderr.splitlines() if l.strip()]
    message = next((l.strip() for l in lines if re.match(r"^\w*Error\b", l.strip())), lines[-1] if lines else "error de sintaxis")
    line_match = re.search(r":(\d+)\s*$", lines[0]) if lines else None
    where = f" (línea {base_line + int(line_match.group(1))} del HTML)" if line_match else ""
    return f"{message}{where}"


def run_browser(html_path: Path, report_path: Path, screenshot: Path | None, *,
                realtime_s: float = 4, simulate_s: float = 60, timeout: int = 90,
                snapshots: list[int] | None = None, actions: list[dict] | None = None) -> dict:
    """Corre browser_check.py en otro proceso y devuelve su reporte. snapshots: ms de juego simulado en
    que se lee el estado para los criterios de la plantilla (app/unit/criterios.py)."""
    try:
        import playwright  # noqa: F401
    except ImportError:
        return {"available": False, "reason": "playwright no está instalado (pip install playwright)"}
    cmd = [sys.executable, "-m", "app.unit.browser_check", str(html_path), str(report_path)]
    if screenshot:
        cmd.append(str(screenshot))
    cmd += ["--realtime", str(realtime_s), "--simulate", str(simulate_s)]
    if snapshots:
        cmd += ["--snapshots", ",".join(str(t) for t in snapshots)]
    if actions:
        cmd += ["--acciones", json.dumps(actions)]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd, cwd=config.ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", creationflags=flags,
        start_new_session=os.name != "nt",
    )
    try:
        _, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        return {
            "available": True,
            "timeout": True,
            "errors": [{"msg": "la prueba en navegador superó el tiempo límite (¿bucle infinito al cargar?)", "count": 1}],
            "canvas": None,
        }
    if report_path.exists():
        return json.loads(report_path.read_text(encoding="utf-8"))
    return {"available": False, "reason": (stderr or "el proceso de prueba no dejó reporte").strip()[-300:]}


def _kill_tree(proc: subprocess.Popen) -> None:
    """Cierra el proceso de prueba y el navegador que haya abierto."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        proc.kill()
    proc.communicate()


def browser_problems(report: dict, require_hooks: bool = False) -> list[str]:
    """Convierte el reporte del navegador en problemas que bloquean (veredicto por código).

    require_hooks: el spec pide advanceTime y render_game_to_text, así que faltar es un bug.
    """
    if not report.get("available"):
        return []
    problems = [
        f"error en consola: {e['msg']}" + (f" (×{e['count']})" if e.get("count", 1) > 1 else "")
        for e in report.get("errors", [])
    ]
    canvas = report.get("canvas")
    if report.get("timeout"):
        return problems
    if not canvas:
        problems.append("no se encontró un <canvas> en la página")
    elif canvas.get("colors", 0) <= 1:
        problems.append("el canvas está en blanco: no se dibuja nada")
    elif not report.get("animates") and not report.get("reacts"):
        seconds = 2 + float(report.get("realtime_s", 4))
        problems.append(f"el canvas no cambia en {seconds:g} s ni con teclas o clics: el bucle no corre o el juego no arranca")
    if report.get("external"):
        problems.append("pidió recursos externos: " + ", ".join(report["external"][:3]))

    hooks = report.get("hooks") or {}
    sim = report.get("sim") or {}
    console = [e["msg"] for e in report.get("errors", [])]
    if sim.get("error") and any(sim["error"] in msg or msg in sim["error"] for msg in console):
        pass  # el mismo error ya está reportado como error de consola
    elif sim.get("error"):
        problems.append(f"advanceTime({SIM_CHUNK_MS}) lanzó un error a los {sim.get('seconds', 0):g} s simulados: {sim['error']}")
    elif sim.get("slow"):
        problems.append(
            f"advanceTime es demasiado lento: simuló {sim.get('seconds', 0):g} de {sim.get('target_s', 0):g} s "
            f"en {sim.get('real_s', 0):g} s reales (¿dibuja en cada paso o espera en tiempo real?)"
        )
    state = report.get("state_text") or {}
    if state.get("error"):
        problems.append(state["error"])
    if require_hooks and canvas:
        missing = [name for name in ("advanceTime", "render_game_to_text") if not hooks.get(name)]
        if missing:
            problems.append(
                "el spec pide los ganchos de prueba y el juego no expone "
                + " ni ".join(f"window.{m}" for m in missing)
                + ": el tester no puede simular 60 s ni leer el estado"
            )
    return problems


def report_text(static: dict, browser: dict) -> str:
    """Resumen del reporte automático para el modelo del tester y del reviewer."""
    lines = [
        f"- canvas en el HTML: {'sí' if static['canvas'] else 'no'}; archivo completo: {'sí' if static['complete'] else 'no'}",
        f"- recursos externos: {', '.join(static['external']) or 'ninguno'}",
    ]
    brands = static.get("brands") or []
    if brands:
        lines.append(
            f"- ADVERTENCIA DE MARCAS: los textos del juego nombran {', '.join(f'«{b}»' for b in brands)}. "
            "Si es una marca, un juego, un personaje o una persona real, hay que cambiarlo por un nombre propio."
        )
    else:
        lines.append("- marcas conocidas en los textos del juego: ninguna (la lista es simple, no completa)")
    syntax = static["syntax"]
    if syntax["available"]:
        lines.append(f"- sintaxis (node --check): {'; '.join(syntax['errors']) or 'OK'}")
    if browser.get("available"):
        canvas = browser.get("canvas") or {}
        lines += [
            f"- navegador: {browser.get('browser')}, {browser.get('duration_s', '?')} s de prueba",
            f"- errores de consola: {'; '.join(e['msg'] for e in browser.get('errors', [])) or 'ninguno'}",
            f"- canvas {canvas.get('w', '?')}×{canvas.get('h', '?')}, {canvas.get('colors', 0)} colores distintos",
            f"- en {browser.get('realtime_s', 4):g} s de juego real: se anima solo: {'sí' if browser.get('animates') else 'no'}; "
            f"cambia tras {browser.get('inputs', 0)} teclas/clics: {'sí' if browser.get('reacts') else 'no'}",
        ]
        hooks = browser.get("hooks") or {}
        sim = browser.get("sim")
        if sim:
            lines.append(
                f"- simulación con advanceTime: {sim.get('seconds', 0):g} de {sim.get('target_s', 0):g} s de juego "
                f"en {sim.get('real_s', 0):g} s reales, {sim.get('inputs', 0)} teclas/clics al azar, "
                f"{sim.get('errors', 0)} error(es) nuevos" + (f"; falló: {sim['error']}" if sim.get("error") else "")
            )
        elif hooks:
            lines.append("- el juego no expone window.advanceTime: no se simularon 60 s (solo el juego real de arriba)")
        state = browser.get("state_text") or {}
        if state.get("end"):
            lines.append(f"- render_game_to_text: disponible; el estado {'cambió' if state.get('changed') else 'NO cambió'} durante la simulación")
        elif hooks and not hooks.get("render_game_to_text"):
            lines.append("- el juego no expone window.render_game_to_text")
    else:
        lines.append(f"- navegador no disponible ({browser.get('reason', '')}): solo chequeos estáticos")
    return "\n".join(lines)


def state_text(browser: dict) -> str:
    """Estado del juego en texto (render_game_to_text) al empezar y tras la simulación, para el reviewer."""
    state = browser.get("state_text") or {}
    if not state.get("end"):
        return ""
    sim = browser.get("sim") or {}
    after = f"tras {sim['seconds']:g} s simulados con teclas al azar" if sim.get("seconds") else "al final de la prueba"
    parts = []
    if state.get("start") and state.get("changed"):
        parts.append(f"Al empezar la partida:\n{_clip(state['start'], 800)}")
    parts.append(f"{after[0].upper() + after[1:]}:\n{_clip(state['end'], 1500)}")
    return "\n\n".join(parts)


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"
