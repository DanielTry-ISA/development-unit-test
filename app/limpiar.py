"""Descarga sin funciones de prueba: el juego sin los ganchos de las pruebas automáticas.

Los juegos exponen `window.advanceTime(ms)`, `window.render_game_to_text()` y `window.__pruebas` (y a veces
`window.__juego`) para que el tester los simule y los criterios los midan. En el juego que se descarga para jugar no
hacen falta, y `__pruebas` trae trampas como `inmortal()`.

Cómo se quitan, de forma segura: no se borra código del juego (un recorte podría romperlo). Se agrega al final un
`<script>` que los reemplaza por funciones que no hacen nada: `advanceTime` no avanza, `render_game_to_text` devuelve
"{}" y `__pruebas` es un objeto cuyas funciones no hacen nada; en `window.__juego` solo se apagan esos mismos ganchos,
porque algunos juegos guardan ahí su estado. Si el juego los vuelve a asignar después, no cambian (se definen con un
setter que no hace nada).

Después se comprueba en el navegador, como el tester (app/unit/checks.py → run_browser, sin simulación), que el juego
sigue funcionando: sin errores de consola nuevos y con el canvas que se anima o responde a las teclas como el original.
Si el juego usaba alguno de esos ganchos para funcionar (por ejemplo, su bucle llamaba a advanceTime), se prueba de
nuevo apagando solo `__pruebas`; si tampoco funciona, no se entrega y la descarga normal sigue disponible.

La versión limpia queda en runs/<id>/game_vN_sin_pruebas.html, con el resultado de la comprobación en
game_vN_sin_pruebas.json, para no repetirla.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .unit import checks

MARK = "Descarga sin funciones de prueba"
STUB_ALL = ("advanceTime", "render_game_to_text", "__pruebas")
STUB_TESTS = ("__pruebas",)

STUB_JS = """<script>
/* {mark} (unidades de desarrollo): los ganchos de las pruebas automáticas quedan apagados con funciones que no
   hacen nada. El juego no los necesita para jugarse. */
(function () {{
  var nada = function () {{}};
  var pruebas = typeof Proxy === 'function'
    ? new Proxy({{}}, {{ get: function (t, k) {{ return typeof k === 'string' ? nada : undefined; }} }}) : {{}};
  var stubs = {{ advanceTime: nada, render_game_to_text: function () {{ return '{{}}'; }}, __pruebas: pruebas }};
  var names = {names};
  function apagar() {{
    names.forEach(function (k) {{
      try {{
        Object.defineProperty(window, k, {{ configurable: true, enumerable: false,
          get: function () {{ return stubs[k]; }}, set: function () {{}} }});
      }} catch (e) {{
        try {{ window[k] = stubs[k]; }} catch (e2) {{}}
      }}
    }});
    var j = window.__juego;
    if (j && typeof j === 'object') {{
      names.concat(names.indexOf('__pruebas') >= 0 ? ['pruebas'] : []).forEach(function (k) {{
        var key = k === '__pruebas' ? 'pruebas' : k;
        if (key in j) {{ try {{ j[key] = key === 'pruebas' ? pruebas : stubs[key]; }} catch (e) {{}} }}
      }});
    }}
  }}
  apagar();
  addEventListener('load', apagar);
}})();
</script>
"""


def strip_hooks(html: str, names: tuple[str, ...] = STUB_ALL) -> str:
    """El juego con los ganchos de prueba `names` apagados: un <script> al final, antes de </body> (o </html>)."""
    block = STUB_JS.format(mark=MARK, names=json.dumps(list(names)))
    for tag in (r"</body\s*>", r"</html\s*>"):
        matches = list(re.finditer(tag, html, re.I))
        if matches:
            at = matches[-1].start()
            return html[:at] + block + html[at:]
    return html + "\n" + block


def works(report: dict, original: dict) -> tuple[bool, str]:
    """¿El juego limpio funciona como el original? Sin errores de consola nuevos y, si el original dibujaba y se movía
    o respondía, el limpio también."""
    if not report.get("available"):
        return False, f"no se pudo probar en el navegador: {report.get('reason', '')}"
    if report.get("timeout"):
        return False, "la prueba en el navegador superó el tiempo límite"
    before = {e.get("msg") for e in original.get("errors") or []}
    new = [e.get("msg") for e in report.get("errors") or [] if e.get("msg") not in before]
    if new:
        return False, f"error de consola nuevo: {new[0]}"
    if original.get("canvas") and not report.get("canvas"):
        return False, "el canvas ya no se dibuja"
    moved = lambda r: bool(r.get("animates") or r.get("reacts"))  # noqa: E731
    if moved(original) and not moved(report):
        return False, "el juego ya no se anima ni responde a las teclas"
    return True, "sin errores de consola nuevos; el canvas se dibuja y se mueve como el original"


def _check(path: Path, report: Path) -> dict:
    return checks.run_browser(path, report, None, realtime_s=3, simulate_s=0, timeout=60)


def clean_version(folder: Path, version: int) -> dict:
    """Arma y comprueba game_vN_sin_pruebas.html (o lo reusa si ya está). Devuelve {"ok", "archivo", "apagados",
    "detalle"}; con ok False, el motivo en "detalle" y no hay archivo para descargar."""
    src = folder / f"game_v{version}.html"
    out = folder / f"game_v{version}_sin_pruebas.html"
    info_path = folder / f"game_v{version}_sin_pruebas.json"
    if not src.exists():
        return {"ok": False, "detalle": f"no existe game_v{version}.html"}
    if info_path.exists() and info_path.stat().st_mtime >= src.stat().st_mtime:
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
            if not info.get("ok") or out.exists():
                return info
        except ValueError:
            pass
    html = src.read_text(encoding="utf-8")
    original = _check(src, folder / f"game_v{version}_original_check.json")
    attempts = []
    info = {"ok": False, "archivo": None, "apagados": [], "detalle": ""}
    for names in (STUB_ALL, STUB_TESTS):
        clean = strip_hooks(html, names)
        tmp = folder / f"game_v{version}_sin_pruebas_prueba.html"
        tmp.write_text(clean, encoding="utf-8")
        report = _check(tmp, folder / f"game_v{version}_sin_pruebas_check.json")
        ok, why = works(report, original)
        attempts.append({"apagados": list(names), "ok": ok, "detalle": why})
        if ok:
            tmp.replace(out)
            info = {"ok": True, "archivo": out.name, "apagados": list(names), "detalle": why}
            break
        tmp.unlink(missing_ok=True)
    if not info["ok"]:
        out.unlink(missing_ok=True)
        info["detalle"] = "el juego no funciona sin sus ganchos de prueba: " + attempts[-1]["detalle"]
    info["intentos"] = attempts
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info
