"""Prueba automática de un juego HTML en un navegador sin interfaz (Playwright).

Uso: python -m app.unit.browser_check <juego.html> <reporte.json> [captura.png]
                                      [--realtime 4] [--simulate 60]

Corre en un proceso aparte para aislar el navegador del servidor. Abre el
juego, mira si el canvas dibuja y se anima, pulsa Enter/Espacio/clic para
empezar, juega unos segundos en tiempo real con teclas al azar y junta los
errores de consola. Con captura, guarda también <captura>_juego.png tras esos segundos de juego (la ve
el juez al final de los métodos de desarrollo); la captura principal se toma al terminar la prueba.

Si el juego expone `window.advanceTime(ms)`, además simula `--simulate` segundos
de juego en pasos fijos, sin esperarlos en tiempo real, con teclas al azar. Si
expone `window.render_game_to_text()`, guarda el estado en texto antes y después
de la simulación (lo lee el reviewer).

Con `--snapshots 0,5000,…` (plantillas con criterios de aceptación), después de la prueba en tiempo
real recarga el juego, lo empieza de cero y lee el estado en esos momentos de la simulación (ms de
juego desde que empieza la partida). app/unit/criterios.py los evalúa.

Con `--acciones '[{"acciones": ["completar_nivel"], "ms": [1500]}]'`, por cada lista de acciones
empieza otra partida, lee el estado («antes»), llama a las funciones de prueba que el juego expone en
window.__pruebas (o sostiene o pulsa teclas: «mantener:ArrowUp», «pulsar:Space»), avanza esos ms con
advanceTime, sin teclas al azar, y vuelve a leer el estado.

Usa el Edge o Chrome instalado; si no hay, el Chromium de Playwright.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

REALTIME_SECONDS = 4.0
SIMULATE_SECONDS = 60.0
SIM_CHUNK_MS = 250          # cada tramo simulado: una tecla sostenida durante 250 ms de juego
SIM_REAL_BUDGET_S = 25.0    # tope de tiempo real para la simulación (advanceTime demasiado lento)
STATE_TEXT_MAX = 2000
KEYS = ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Space", "KeyW", "KeyA", "KeyS", "KeyD", "Enter"]

# Reduce el canvas más grande a 48×48 y devuelve cuántos colores tiene y una firma
# para saber si cambió entre dos momentos.
SNAPSHOT_JS = """() => {
  const cs = Array.from(document.querySelectorAll('canvas'));
  if (!cs.length) return null;
  const c = cs.reduce((a, b) => (b.width * b.height > a.width * a.height ? b : a));
  const off = document.createElement('canvas');
  off.width = 48; off.height = 48;
  const o = off.getContext('2d');
  try { o.drawImage(c, 0, 0, 48, 48); } catch (e) { return { w: c.width, h: c.height, colors: -1, sig: 'err' }; }
  const d = o.getImageData(0, 0, 48, 48).data;
  const colors = new Set();
  let sig = 0;
  for (let i = 0; i < d.length; i += 4) {
    colors.add(((d[i] >> 4) << 8) | ((d[i + 1] >> 4) << 4) | (d[i + 2] >> 4));
    sig = (sig * 31 + d[i] * 3 + d[i + 1] * 5 + d[i + 2] * 7 + d[i + 3]) % 1000000007;
  }
  return { w: c.width, h: c.height, colors: colors.size, sig: String(sig) };
}"""

# Los ganchos van en window; también se aceptan dentro de window.__juego.
HOOKS_JS = """() => {
  const j = (typeof window.__juego === 'object' && window.__juego) || {};
  return {
    juego: typeof window.__juego === 'object' && window.__juego !== null,
    advanceTime: typeof window.advanceTime === 'function' || typeof j.advanceTime === 'function',
    render_game_to_text: typeof window.render_game_to_text === 'function' || typeof j.render_game_to_text === 'function',
  };
}"""
ADVANCE_JS = """async (ms) => {
  if (typeof window.advanceTime === 'function') await window.advanceTime(ms);
  else await window.__juego.advanceTime(ms);
}"""
TEXT_JS = """() => {
  const t = typeof window.render_game_to_text === 'function'
    ? window.render_game_to_text() : window.__juego.render_game_to_text();
  return typeof t === 'string' ? t : JSON.stringify(t);
}"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("html")
    parser.add_argument("report")
    parser.add_argument("shot", nargs="?")
    parser.add_argument("--realtime", type=float, default=REALTIME_SECONDS)
    parser.add_argument("--simulate", type=float, default=SIMULATE_SECONDS)
    parser.add_argument("--snapshots", default="", help="ms de juego simulado en que se lee el estado, separados por comas")
    parser.add_argument("--acciones", default="", help="partidas de prueba con acciones, en JSON")
    args = parser.parse_args()
    times = sorted({int(x) for x in args.snapshots.split(",") if x.strip().isdigit()})
    try:
        groups = json.loads(args.acciones) if args.acciones else []
    except ValueError:
        groups = []
    report = run(Path(args.html).resolve(), Path(args.shot) if args.shot else None, args.realtime, args.simulate, times, groups)
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def first_line(exc: Exception) -> str:
    text = str(exc).strip()
    for prefix in ("Page.evaluate: ", "Error: "):
        text = text.removeprefix(prefix)
    return (text.splitlines() or ["error"])[0][:300]


def run(html: Path, shot: Path | None, realtime_s: float = REALTIME_SECONDS, simulate_s: float = SIMULATE_SECONDS,
        state_times: list[int] | None = None, action_groups: list[dict] | None = None) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"available": False, "reason": "playwright no está instalado"}

    errors: dict[str, int] = {}
    external: list[str] = []
    t0 = time.time()

    def add_error(msg: str) -> None:
        msg = msg.replace("Uncaught ", "").strip()[:300]
        if msg and "favicon" not in msg.lower():
            errors[msg] = errors.get(msg, 0) + 1

    def on_page_error(exc) -> None:
        name = getattr(exc, "name", "") or "Error"
        message = getattr(exc, "message", "") or str(exc)
        add_error(message if message.startswith(name) else f"{name}: {message}")

    with sync_playwright() as p:
        browser, used, last_error = None, None, None
        for channel in ("msedge", "chrome", None):
            try:
                browser = p.chromium.launch(channel=channel, headless=True) if channel else p.chromium.launch(headless=True)
                used = channel or "chromium"
                break
            except Exception as exc:  # noqa: BLE001 - se prueba el siguiente navegador
                last_error = exc
        if browser is None:
            return {"available": False, "reason": f"no se pudo abrir un navegador: {str(last_error)[:200]}"}

        report: dict = {"available": True, "browser": used, "realtime_s": realtime_s}
        try:
            page = browser.new_page(viewport={"width": 960, "height": 720})
            page.on("pageerror", on_page_error)
            page.on("console", lambda msg: add_error(msg.text) if msg.type == "error" else None)
            page.on("request", lambda req: external.append(req.url) if req.url.startswith(("http://", "https://")) else None)

            page.goto(html.as_uri(), wait_until="load", timeout=15000)
            page.wait_for_timeout(1200)
            s1 = page.evaluate(SNAPSHOT_JS)
            page.wait_for_timeout(600)
            s2 = page.evaluate(SNAPSHOT_JS)

            # Empezar la partida: clic en el canvas, Enter y Espacio.
            box = None
            if s2:
                handle = page.query_selector("canvas")
                box = handle.bounding_box() if handle else None
            start_game(page, box)
            s3 = page.evaluate(SNAPSHOT_JS)

            # Jugar en tiempo real con teclas y clics al azar (semilla fija: corridas comparables).
            rng = random.Random(7)
            inputs = 0
            end = time.time() + realtime_s
            while time.time() < end:
                key = rng.choice(KEYS)
                page.keyboard.down(key)
                page.wait_for_timeout(rng.randint(60, 220))
                page.keyboard.up(key)
                inputs += 1
                if box and rng.random() < 0.15:
                    page.mouse.click(box["x"] + rng.random() * box["width"], box["y"] + rng.random() * box["height"])
                    inputs += 1
            s4 = page.evaluate(SNAPSHOT_JS)
            if shot:
                # Una captura a mitad de partida, para el juez al final (métodos de desarrollo); la otra va al final.
                page.screenshot(path=str(shot.with_name(shot.stem + "_juego" + shot.suffix)))

            snaps = [s for s in (s1, s2, s3, s4) if s]
            report["canvas"] = {"w": s4["w"], "h": s4["h"], "colors": max(s["colors"] for s in snaps)} if s4 else None
            report["animates"] = bool(s1 and s2 and s1["sig"] != s2["sig"]) or bool(s3 and s4 and s3["sig"] != s4["sig"])
            report["reacts"] = bool(s2 and s4 and s2["sig"] != s4["sig"])
            report["inputs"] = inputs

            # Ganchos de prueba: simulación larga y estado en texto.
            hooks = page.evaluate(HOOKS_JS)
            report["hooks"] = hooks
            state: dict = {}
            fresh = bool(state_times) and hooks["advanceTime"] and hooks["render_game_to_text"] and simulate_s > 0
            if fresh:
                # Partida nueva para que los ms de los criterios se cuenten desde el inicio.
                page.reload(wait_until="load", timeout=15000)
                page.wait_for_timeout(800)
                start_quickly(page, box)
            if hooks["render_game_to_text"]:
                state["start"], state["error"] = read_state(page)
            if hooks["advanceTime"] and simulate_s > 0:
                before = sum(errors.values())
                report["sim"] = simulate(page, rng, box, simulate_s, state_times if fresh else None)
                report["sim"]["errors"] = sum(errors.values()) - before
                if fresh:
                    state["snapshots"] = [{"ms": 0, "text": state.get("start")}] + report["sim"].pop("snapshots", [])
                page.wait_for_timeout(100)
            if hooks["render_game_to_text"] and not state.get("error"):
                state["end"], state["error"] = read_state(page)
                state["changed"] = state["start"] != state["end"]
            report["state_text"] = state or None
            if shot:
                page.screenshot(path=str(shot))
            if action_groups and hooks["advanceTime"] and hooks["render_game_to_text"]:
                report["acciones"] = [run_actions(page, box, g) for g in action_groups]
        except Exception as exc:  # noqa: BLE001 - cualquier fallo se reporta como error del juego
            add_error(f"la página no se pudo probar: {first_line(exc)[:200]}")
            report.setdefault("canvas", None)
        finally:
            browser.close()

    report["errors"] = [{"msg": m, "count": c} for m, c in errors.items()][:12]
    report["external"] = sorted(set(external))[:10]
    report["duration_s"] = round(time.time() - t0, 1)
    return report


def start_game(page, box: dict | None) -> None:
    if box:
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.keyboard.press("Enter")
    page.wait_for_timeout(150)
    page.keyboard.press("Space")
    page.wait_for_timeout(400)


PRUEBA_JS = """(name) => {
  const p = (typeof window.__pruebas === 'object' && window.__pruebas)
    || (window.__juego && typeof window.__juego.pruebas === 'object' && window.__juego.pruebas) || {};
  if (typeof p[name] !== 'function') return 'falta';
  p[name]();
  return 'ok';
}"""


def run_actions(page, box: dict | None, group: dict) -> dict:
    """Una partida nueva: estado antes, acciones, avance de ms sin teclas al azar y estado después."""
    out: dict = {"acciones": group.get("acciones") or [], "fotos": []}
    held: list[str] = []
    try:
        page.reload(wait_until="load", timeout=15000)
        page.wait_for_timeout(800)
        start_quickly(page, box)
        out["antes"], err = read_state(page)
        if err:
            out["error"] = err
            return out
        for action in out["acciones"]:
            if action.startswith("mantener:"):
                key = action.split(":", 1)[1]
                page.keyboard.down(key)
                held.append(key)
            elif action.startswith("pulsar:"):
                page.keyboard.press(action.split(":", 1)[1])
            elif page.evaluate(PRUEBA_JS, action) == "falta":
                out["error"] = f"el juego no expone window.__pruebas.{action}()"
                return out
        done = 0
        for ms in sorted(int(x) for x in group.get("ms") or []):
            while done < ms:
                step = min(SIM_CHUNK_MS, ms - done)
                page.evaluate(ADVANCE_JS, step)
                done += step
            text, _ = read_state(page)
            out["fotos"].append({"ms": ms, "text": text})
    except Exception as exc:  # noqa: BLE001 - una función de prueba rota es un hallazgo
        out["error"] = f"la partida de prueba falló: {first_line(exc)}"
    finally:
        for key in held:
            try:
                page.keyboard.up(key)
            except Exception:  # noqa: BLE001
                pass
    return out


def start_quickly(page, box: dict | None) -> None:
    """Empieza la partida y deja el estado listo para la foto de los 0 ms lo antes posible: clic y
    Enter; Espacio solo si sigue en la pantalla de inicio. Así un temporizador de 25 s marca unos
    24,9 y no 24,4 (con start_game pasan unos 0,55 s de juego real)."""
    if box:
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.keyboard.press("Enter")
    page.wait_for_timeout(100)
    text, _ = read_state(page)
    try:
        scene = str(json.loads(text).get("escena", "")).lower() if text else ""
    except (ValueError, AttributeError):
        scene = ""
    if scene != "juego":
        page.keyboard.press("Space")
        page.wait_for_timeout(100)


def read_state(page) -> tuple[str | None, str | None]:
    """Devuelve (texto del estado, error)."""
    try:
        text = page.evaluate(TEXT_JS)
    except Exception as exc:  # noqa: BLE001 - un gancho roto es un hallazgo, no un fallo de la prueba
        return None, f"render_game_to_text() lanzó: {first_line(exc)}"
    if not isinstance(text, str) or not text.strip():
        return None, "render_game_to_text() devolvió un texto vacío"
    return text.strip()[:STATE_TEXT_MAX], None


def simulate(page, rng: random.Random, box: dict | None, seconds: float, snaps: list[int] | None = None) -> dict:
    """Avanza `seconds` de juego con advanceTime en tramos de SIM_CHUNK_MS, con una tecla al azar
    sostenida en cada tramo y algún clic. Enter está entre las teclas: reinicia tras el fin.
    snaps: ms en que se lee el estado (el primer tramo que llega o pasa cada uno)."""
    target_ms = int(seconds * 1000)
    done_ms, inputs, error = 0, 0, None
    pending = [t for t in (snaps or []) if t > 0]
    taken: list[dict] = []
    t0 = time.time()
    while done_ms < target_ms and time.time() - t0 < SIM_REAL_BUDGET_S:
        key = rng.choice(KEYS)
        page.keyboard.down(key)
        inputs += 1
        try:
            page.evaluate(ADVANCE_JS, SIM_CHUNK_MS)
        except Exception as exc:  # noqa: BLE001 - el juego lanzó un error dentro de advanceTime
            error = first_line(exc)
        page.keyboard.up(key)
        if error:
            break
        done_ms += SIM_CHUNK_MS
        while pending and pending[0] <= done_ms:
            text, err = read_state(page)
            taken.append({"ms": pending.pop(0), "text": text, **({"error": err} if err else {})})
        if box and rng.random() < 0.05:
            page.mouse.click(box["x"] + rng.random() * box["width"], box["y"] + rng.random() * box["height"])
            inputs += 1
    real_s = round(time.time() - t0, 1)
    return {
        "target_s": seconds,
        "seconds": round(done_ms / 1000, 1),
        "real_s": real_s,
        "inputs": inputs,
        "error": error,
        "slow": error is None and done_ms < target_ms,
        **({"snapshots": taken} if snaps else {}),
    }


if __name__ == "__main__":
    main()
