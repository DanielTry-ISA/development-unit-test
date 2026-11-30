"""Criterios de aceptación por plantilla (config/clasicos.json → criterios).

Cada criterio tiene `id`, `texto` y `como_verificar`: una lista de chequeos sobre el objeto JSON que
devuelve window.render_game_to_text() (o window.__juego.render_game_to_text()):

    {"campo": "vidas", "ms": 0, "espera": "= 3"}
    {"campo": "vel_chispa", "ms": "siempre", "espera": "<= 600"}
    {"campo": "cajas", "ms": "siempre", "espera": "= 1", "si_escena": "juego"}
    {"campo": "nivel", "accion": "completar_nivel", "ms": 1500, "espera": "= antes + 1"}
    {"campo": "jugador.fila", "accion": ["inmortal", "mantener:ArrowUp"], "ms": 600, "espera": "= antes - 1"}
    {"campo": "rastro", "ms": "codigo"}

- campo: ruta con puntos («jugador.x»). Con # adelante, el largo de una lista («#perseguidores»); si el
  juego expone un número en vez de la lista, se usa el número.
- ms: 0 es la partida recién empezada; N, tras N ms de advanceTime con teclas al azar; «siempre», en
  todas las fotos de la simulación; «codigo», lo juzgan el tester y el playtester leyendo el código.
- accion: funciones de prueba que el juego expone en window.__pruebas (o window.__juego.pruebas), o
  teclas: «mantener:ArrowUp» (sostenida durante los ms) y «pulsar:Space». Se hacen en una partida
  nueva, sin teclas al azar; «antes» es el valor justo antes de las acciones y ms cuenta desde ellas.
- espera: «= N», «!= N», «< N», «<= N», «> N», «>= N» (N puede ser «inicio» o «antes», con «+ M» o
  «- M»), «entre A y B», «existe», «en a|b|c» o «forma L» (3 celdas [col, fila] que forman una L).
  Los números aceptan coma decimal.
- si_escena: solo cuentan las fotos con esa escena (por ejemplo «juego»).
- ms «texto»: miran el texto que ve el jugador (app/marcas.py → visible_text), no el estado. Los usan los
  criterios del lore (app/lore.py → criteria): «contiene A|B» (aparecen todos, como palabras completas) y
  «cuenta N de a|b|c» (aparecen al menos N).
- ms «navegador»: miran el reporte de la prueba en el navegador, no el estado: campo «errores_consola» (los errores de
  consola de toda la prueba) o «segundos_simulados» (los segundos de juego que avanzó advanceTime).
- espera «cambia» (solo con accion): el campo es distinto de «antes» (se compara el valor entero, también si es un
  objeto como {x, y}).

Criterios generales (`general_criteria`): con el interruptor «criterios_generales» del método, en «Libertad creativa»
(donde no hay plantilla) se agregan 7 criterios automáticos que sirven para cualquier arcade, con su contrato de estado
(GENERAL_STATE) y sus funciones de prueba (GENERAL_TESTS). Van al spec con su id, los mide el código y cuentan en el %
y en la falla bloqueante, como los de las plantillas.

Lo automático lo decide el código (pasa, falla o sin dato). Lo demás, el tester y el playtester.
El orquestador mete los criterios en el spec y repara el spec si el planner quitó o cambió alguno.
"""
from __future__ import annotations

import json
import re

from .. import marcas

NUM = r"-?\d+(?:[.,]\d+)?"
BETWEEN_RE = re.compile(rf"^entre\s+({NUM})\s+y\s+({NUM})$")
CMP_RE = re.compile(rf"^(<=|>=|!=|=|<|>)\s*({NUM}|inicio|antes)(?:\s*([+-])\s*({NUM}))?$")
IN_RE = re.compile(r"^en\s+(.+)$")
ACTION_RE = re.compile(r"^(?:[a-z_][a-z0-9_]*|(?:mantener|pulsar):[A-Za-z0-9]+)$")
SNAPSHOT_EVERY_MS = 5000


def _num(text: str) -> float:
    return float(text.replace(",", "."))


def actions_of(check: dict) -> list[str]:
    raw = check.get("accion")
    return [raw] if isinstance(raw, str) else [str(x) for x in raw] if isinstance(raw, list) else []


def is_auto(check: dict) -> bool:
    return check.get("ms") != "codigo" and check.get("espera") is not None


BROWSER_FIELDS = ("errores_consola", "segundos_simulados")


def browser_value(report: dict | None, field: str):
    """Un dato del reporte del navegador para los chequeos con ms «navegador» (None: no se pudo probar)."""
    if not report or not report.get("available") or report.get("timeout"):
        return None
    if field == "errores_consola":
        return sum(int(e.get("count") or 1) for e in report.get("errors") or [])
    if field == "segundos_simulados":
        sim = report.get("sim") or {}
        return 0.0 if sim.get("error") else float(sim.get("seconds") or 0)
    return None


# ── criterios generales (Libertad creativa, interruptor «criterios_generales») ──
GENERAL_STATE = {
    "escena": "«inicio», «juego», «pausa» o «fin» (exactamente esas palabras)",
    "puntos": "número: el puntaje actual",
    "jugador": "lo que controla el jugador, con su posición en px del canvas: {x, y} (la nave, la paleta, la pieza…)",
}
GENERAL_TESTS = {
    "anotar": "hace al instante, una vez, lo que da puntos (atrapar, destruir, comer…), como si el jugador lo lograra",
    "perder": "termina la partida al instante: la escena pasa a «fin», como si el jugador perdiera",
}


def general_criteria(simulate_s: float = 60) -> list[dict]:
    """7 criterios automáticos que sirven para cualquier arcade (Libertad creativa, sin plantilla)."""
    secs = int(simulate_s)
    return [
        {"id": "gen-estado", "texto": "window.render_game_to_text() devuelve un JSON con la escena (inicio, juego, pausa "
                                      "o fin) y los puntos.",
         "como_verificar": [{"campo": "escena", "ms": 0, "espera": "existe"}, {"campo": "puntos", "ms": 0, "espera": "existe"},
                            {"campo": "escena", "ms": "siempre", "espera": "en inicio|juego|pausa|fin"}]},
        {"id": "gen-empieza", "texto": "La partida empieza al pulsar Enter o Espacio, o al tocar la pantalla: la escena "
                                       "pasa a «juego».",
         "como_verificar": [{"campo": "escena", "ms": 0, "espera": "en juego"}]},
        {"id": "gen-control", "texto": "Al mantener las flechas ← y ↑, cambia lo que controla el jugador (el campo jugador "
                                       "del estado).",
         "como_verificar": [{"campo": "jugador", "accion": ["mantener:ArrowLeft", "mantener:ArrowUp"], "ms": 500,
                             "espera": "cambia"}]},
        {"id": "gen-puntos", "texto": "El puntaje sube al forzar una acción que da puntos con window.__pruebas.anotar().",
         "como_verificar": [{"campo": "puntos", "accion": "anotar", "ms": 100, "espera": "> antes"}]},
        {"id": "gen-puntos-validos", "texto": "El puntaje nunca es negativo.",
         "como_verificar": [{"campo": "puntos", "ms": "siempre", "espera": ">= 0"}]},
        {"id": "gen-fin", "texto": "window.__pruebas.perder() lleva al fin de la partida y, desde ahí, Enter la reinicia "
                                   "(vuelve a «juego» o a «inicio»).",
         "como_verificar": [{"campo": "escena", "accion": "perder", "ms": 300, "espera": "en fin"},
                            {"campo": "escena", "accion": ["perder", "mantener:Enter"], "ms": 600,
                             "espera": "en juego|inicio"}]},
        {"id": "gen-sin-errores", "texto": f"No hay errores de consola en la prueba en el navegador, con {secs} s de "
                                           "advanceTime y teclas al azar.",
         "como_verificar": [{"campo": "errores_consola", "ms": "navegador", "espera": "= 0"},
                            {"campo": "segundos_simulados", "ms": "navegador", "espera": f">= {secs}"}]},
    ]


TEXT_ALL_RE = re.compile(r"^contiene\s+(.+)$")
TEXT_SOME_RE = re.compile(r"^cuenta\s+(\d+)\s+de\s+(.+)$")


def _stem(word: str) -> str:
    """Singular aproximado, para que «patitos» y «patito» cuenten igual."""
    if len(word) > 6 and word.endswith("es"):
        return word[:-2]
    if len(word) > 5 and word.endswith("s"):
        return word[:-1]
    return word


def _eval_text(check: dict, visible: str | None) -> tuple[bool | None, str]:
    """Un chequeo sobre el texto visible del juego (ms «texto»)."""
    if visible is None:
        return None, "sin el texto del juego"
    haystack = f" {marcas.normalize(visible)} "
    expect = str(check.get("espera") or "").strip()
    m = TEXT_ALL_RE.match(expect)
    if m:
        names = [x.strip() for x in m.group(1).split("|") if x.strip()]
        found = [n for n in names if f" {marcas.normalize(n)} " in haystack]
        missing = [n for n in names if n not in found]
        note = f"aparecen {len(found)} de {len(names)}" + (f"; faltan {', '.join(missing)}" if missing else "")
        return not missing, f"{check['campo']}: {note} en el texto visible del juego"
    m = TEXT_SOME_RE.match(expect)
    if m:
        need, words = int(m.group(1)), [marcas.normalize(x) for x in m.group(2).split("|") if marcas.normalize(x)]
        stems = {_stem(w) for w in haystack.split()}
        found = [w for w in words if _stem(w) in stems]
        shown = ", ".join(found[:6]) or "ninguna"
        return len(found) >= need, (f"{check['campo']}: el texto visible usa {len(found)} de las palabras de la biblia "
                                    f"(hacen falta {need}): {shown}")
    return None, f"{check['campo']}: espera «{expect}» no se entiende"


def check_problem(check) -> str | None:
    """Por qué un chequeo de como_verificar no sirve (None si está bien)."""
    if not isinstance(check, dict):
        return "cada chequeo de como_verificar es un objeto"
    field, ms, expect = str(check.get("campo") or ""), check.get("ms"), check.get("espera")
    if not re.fullmatch(r"#?[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*", field):
        return f"campo «{field}» inválido"
    if ms == "codigo":
        return None
    if ms == "navegador":
        if field not in BROWSER_FIELDS:
            return f"con ms «navegador», campo es {' o '.join(BROWSER_FIELDS)} (en {field})"
        return None if expect is None or parse_expect(str(expect)) else f"espera «{expect}» no se entiende (en {field})"
    actions = actions_of(check)
    if "accion" in check and (not actions or not all(ACTION_RE.match(a) for a in actions)):
        return f"accion inválida en {field}: nombres de window.__pruebas, «mantener:Tecla» o «pulsar:Tecla»"
    if actions and ms == "siempre":
        return f"con accion, ms es un número (en {field})"
    if not (ms == "siempre" or (isinstance(ms, int) and 0 <= ms <= 120000)):
        return f"ms debe ser un número de 0 a 120000, «siempre» o «codigo» (en {field})"
    if expect is None:
        return None
    parsed = parse_expect(str(expect))
    if parsed is None:
        return f"espera «{expect}» no se entiende (en {field})"
    if parsed[0] in OPS and parsed[1] == "antes" and not actions:
        return f"«antes» solo vale con accion (en {field})"
    if parsed[0] == "cambia" and not actions:
        return f"«cambia» solo vale con accion (en {field})"
    return None


OPS = ("<=", ">=", "!=", "=", "<", ">")


def parse_expect(text: str) -> tuple | None:
    text = text.strip()
    if text == "existe":
        return ("existe",)
    if text == "cambia":
        return ("cambia",)
    if text == "forma L":
        return ("forma_l",)
    m = BETWEEN_RE.match(text)
    if m:
        return ("entre", _num(m.group(1)), _num(m.group(2)))
    m = CMP_RE.match(text)
    if m:
        target = m.group(2) if m.group(2) in ("inicio", "antes") else _num(m.group(2))
        offset = (_num(m.group(4)) * (-1 if m.group(3) == "-" else 1)) if m.group(3) else 0.0
        return (m.group(1), target, offset)
    m = IN_RE.match(text)
    if m:
        return ("en", [x.strip() for x in m.group(1).split("|") if x.strip()])
    return None


def snapshot_times(criteria: list[dict], simulate_s: float) -> list[int]:
    """Momentos (ms de juego simulado) en que el navegador lee el estado: 0, cada 5 s y los que piden
    los criterios sin acciones."""
    top = int(simulate_s * 1000)
    times = {0, *range(SNAPSHOT_EVERY_MS, top + 1, SNAPSHOT_EVERY_MS)}
    for c in criteria:
        for check in c["como_verificar"]:
            if isinstance(check.get("ms"), int) and check["ms"] <= top and not actions_of(check):
                times.add(check["ms"])
    return sorted(times)


def action_groups(criteria: list[dict]) -> list[dict]:
    """Partidas de prueba para el navegador: una por cada lista de acciones distinta, con los ms en
    que hay que leer el estado. [{"acciones": [...], "ms": [...]}]"""
    groups: dict[tuple, set] = {}
    for c in criteria:
        for check in c["como_verificar"]:
            actions = actions_of(check)
            if actions and is_auto(check) and isinstance(check.get("ms"), int):
                groups.setdefault(tuple(actions), set()).add(check["ms"])
    return [{"acciones": list(k), "ms": sorted(v)} for k, v in groups.items()]


def parse_state(text: str | None) -> dict | None:
    """El estado como objeto. render_game_to_text puede devolver texto con el JSON adentro."""
    if not text:
        return None
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            value = json.loads(text[start:end + 1])
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


_MISSING = object()


def read_field(state: dict | None, field: str):
    if state is None:
        return _MISSING
    length = field.startswith("#")
    value = state
    for key in field.lstrip("#").split("."):
        if not isinstance(value, dict) or key not in value:
            return _MISSING
        value = value[key]
    if length:
        if isinstance(value, (list, dict, str)):
            return len(value)
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else _MISSING
    return value


def _as_number(value):
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return _num(value.strip())
        except ValueError:
            return None
    return None


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.051, 0.02 * abs(b))


def _is_l(cells) -> bool:
    """3 celdas distintas [col, fila], todas dentro de un cuadrado de 2×2: una L."""
    try:
        pts = {(int(c[0]), int(c[1])) for c in cells}
    except (TypeError, ValueError, IndexError, KeyError):
        return False
    if len(pts) != 3 or len(cells) != 3:
        return False
    xs, ys = {p[0] for p in pts}, {p[1] for p in pts}
    return max(xs) - min(xs) == 1 and max(ys) - min(ys) == 1


def _compare(value, expect: tuple, refs: dict) -> bool | None:
    """True/False, o None si el valor no sirve para comparar. refs: valores de «inicio» y «antes»."""
    kind = expect[0]
    if kind == "existe":
        return value is not _MISSING and value is not None
    if value is _MISSING or value is None:
        return None
    if kind == "cambia":
        ref = refs.get("antes", _MISSING)
        if ref is _MISSING or ref is None:
            return None
        return json.dumps(value, sort_keys=True) != json.dumps(ref, sort_keys=True)
    if kind == "forma_l":
        return _is_l(value) if isinstance(value, list) else None
    if kind == "en":
        text = str(value).strip().lower() if not isinstance(value, bool) else ("true" if value else "false")
        return text in [x.lower() for x in expect[1]]
    # Si el juego expone una lista donde el criterio espera una cantidad, se cuentan sus elementos.
    number = len(value) if isinstance(value, (list, dict)) else _as_number(value)
    if number is None:
        return None
    if kind == "entre":
        return expect[1] - 1e-9 <= number <= expect[2] + 1e-9
    target = expect[1]
    if target in ("inicio", "antes"):
        ref = refs.get(target, _MISSING)
        target = (len(ref) if isinstance(ref, (list, dict)) else _as_number(ref)) if ref is not _MISSING and ref is not None else None
        if target is None:
            return None
    target += expect[2]
    if kind == "=":
        return _close(number, target)
    if kind == "!=":
        return not _close(number, target)
    return {"<": number < target, "<=": number <= target + 1e-9, ">": number > target, ">=": number >= target - 1e-9}[kind]


def _fmt(value) -> str:
    if value is _MISSING:
        return "no está"
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= 40 else text[:39] + "…"


def _actions_text(actions: list[str]) -> str:
    return " y ".join(f"__pruebas.{a}()" if ":" not in a else a.replace(":", " ") for a in actions)


def evaluate(criteria: list[dict], snapshots: list[dict], action_runs: list[dict] | None = None,
             visible: str | None = None, browser: dict | None = None) -> dict[str, dict]:
    """Resultado automático de cada criterio: {id: {"auto": "pasa"|"falla"|None, "detalle": str}}.
    snapshots: [{"ms", "text"}] de la simulación; action_runs: [{"acciones", "antes", "fotos": [{"ms", "text"}],
    "error"}] de las partidas de prueba (app/unit/browser_check.py); visible: el texto que ve el jugador,
    para los chequeos con ms «texto»."""
    states = [(s["ms"], parse_state(s.get("text"))) for s in snapshots or []]
    parsed = [(ms, st) for ms, st in states if st is not None]
    by_ms = dict(parsed)
    start = by_ms.get(0)
    runs = {tuple(r.get("acciones") or []): r for r in action_runs or []}
    out: dict[str, dict] = {}
    for c in criteria:
        verdicts, notes = [], []
        for check in c["como_verificar"]:
            ms, field = check.get("ms"), check["campo"]
            if not is_auto(check):
                verdicts.append(None)
                continue
            if ms == "texto":
                ok, note = _eval_text(check, visible)
                verdicts.append(ok)
                notes.append(note)
                continue
            expect = parse_expect(str(check["espera"]))
            if ms == "navegador":
                value = browser_value(browser, field)
                ok = None if value is None else _compare(value, expect, {})
                verdicts.append(ok)
                notes.append(f"{field}: sin la prueba en el navegador" if value is None else
                             f"{field} = {_fmt(value)} en la prueba del navegador (se esperaba {check['espera']})")
                continue
            actions = actions_of(check)
            if actions:
                ok, note = _eval_action(check, field, expect, actions, runs.get(tuple(actions)))
                verdicts.append(ok)
                notes.append(note)
                continue
            refs = {"inicio": read_field(start, field)}
            if not states:
                verdicts.append(None)
                notes.append("sin estado: el juego no expone render_game_to_text")
                continue
            if not parsed:
                verdicts.append(None)
                notes.append("el estado no es JSON")
                continue
            if ms == "siempre":
                scene = check.get("si_escena")
                pool = [(t, st) for t, st in parsed if not scene or str(st.get("escena", "")).lower() == scene]
                results = [(t, _compare(read_field(st, field), expect, refs), read_field(st, field)) for t, st in pool]
                known = [r for r in results if r[1] is not None]
                if not known:
                    verdicts.append(None)
                    notes.append(f"{field}: no está en el estado")
                elif all(r[1] for r in known):
                    verdicts.append(True)
                    notes.append(f"{field} {check['espera']} en {len(known)} fotos")
                else:
                    t, _, value = next(r for r in known if not r[1])
                    verdicts.append(False)
                    notes.append(f"{field} = {_fmt(value)} a los {t} ms (se esperaba {check['espera']})")
                continue
            state = by_ms.get(ms)
            if state is None:
                verdicts.append(None)
                notes.append(f"sin foto a los {ms} ms")
                continue
            value = read_field(state, field)
            ok = _compare(value, expect, refs)
            verdicts.append(ok)
            if ok is None:
                notes.append(f"{field}: {'no está en el estado' if value is _MISSING else 'no se puede comparar: ' + _fmt(value)}")
            else:
                notes.append(f"{field} = {_fmt(value)} a los {ms} ms (se esperaba {check['espera']})")
        auto = None
        if any(v is False for v in verdicts):
            auto = "falla"
        elif verdicts and all(v is True for v in verdicts):
            auto = "pasa"
        out[c["id"]] = {"auto": auto, "detalle": "; ".join(n for n in notes if n)}
    return out


def _eval_action(check: dict, field: str, expect: tuple, actions: list[str], run: dict | None) -> tuple[bool | None, str]:
    """Un chequeo con acciones: falla si el juego no expone la función de prueba que el spec pide."""
    label = _actions_text(actions)
    if run is None:
        return None, f"{label}: no se hizo la partida de prueba"
    if run.get("error"):
        return False, f"{label}: {run['error']}"
    before = parse_state(run.get("antes"))
    shot = next((f for f in run.get("fotos") or [] if f.get("ms") == check["ms"]), None)
    after = parse_state(shot.get("text")) if shot else None
    if before is None or after is None:
        return None, f"{label}: el estado no es JSON"
    value = read_field(after, field)
    ok = _compare(value, expect, {"antes": read_field(before, field)})
    if ok is None:
        return None, f"{field}: {'no está en el estado' if value is _MISSING else 'no se puede comparar: ' + _fmt(value)}"
    return ok, (f"tras {label}, {field} = {_fmt(value)} a los {check['ms']} ms "
                f"(antes {_fmt(read_field(before, field))}; se esperaba {check['espera']})")


# ── textos para los agentes ───────────────────────────────────────────
def spec_line(c: dict) -> str:
    return f"- [{c['id']}] {c['texto']}"


def how_text(c: dict) -> str:
    parts = []
    for check in c["como_verificar"]:
        actions = actions_of(check)
        if check.get("ms") == "codigo":
            parts.append(f"en el código ({check['campo']})")
        elif check.get("ms") == "texto":
            parts.append(f"en el texto que ve el jugador ({check['campo']}), lo mide el código")
        elif check.get("ms") == "navegador":
            parts.append(f"en la prueba del navegador: {check['campo']} {check.get('espera', '')}".strip())
        elif actions:
            parts.append(f"tras {_actions_text(actions)} y {check['ms']} ms: {check['campo']} {check.get('espera', '')}".strip())
        elif check.get("ms") == "siempre":
            parts.append(f"{check['campo']} {check.get('espera', '')} en toda la simulación".replace("  ", " "))
        else:
            parts.append(f"{check['campo']} {check.get('espera', '')} a los {check['ms']} ms".replace("  ", " "))
    return "; ".join(parts)


def state_contract(estado: dict, pruebas: dict | None = None) -> str:
    lines = "\n".join(f"- {k}: {v}" for k, v in estado.items())
    text = ("window.render_game_to_text() devuelve JSON.stringify de un objeto con estos campos (sin cambiar el "
            f"estado del juego). Lo que es una lista, va como lista:\n{lines}")
    if pruebas:
        funcs = "\n".join(f"- {k}(): {v}" for k, v in pruebas.items())
        text += ("\n\nwindow.__pruebas expone estas funciones, solo para las pruebas automáticas: cambian el estado al "
                 "instante, durante la partida, y el juego normal no las usa. Después de llamarlas, advanceTime sigue "
                 f"funcionando como siempre:\n{funcs}")
    return text


def planner_block(criteria: list[dict], estado: dict, pruebas: dict | None = None,
                  titulo: str = "CRITERIOS DE LA PLANTILLA") -> str:
    """Lo que el orquestador le agrega al pedido del planner en «Crea un clásico» (o con los criterios generales)."""
    if not criteria:
        return ""
    lines = "\n".join(spec_line(c) for c in criteria)
    block = (
        f"\n\n{titulo} (obligatorios). Cópialos TAL CUAL, con su id entre corchetes, al principio de "
        "«## Criterios de aceptación». Puedes agregar otros debajo, pero no quites ni cambies ninguno, aunque pases "
        f"de 8:\n{lines}"
    )
    if estado:
        block += f"\n\nESTADO PARA LAS PRUEBAS (ponlo en «## Estructura técnica»): {state_contract(estado, pruebas)}"
    return block


def ensure_in_spec(spec: str, criteria: list[dict], estado: dict, pruebas: dict | None = None) -> tuple[str, list[str], list[str]]:
    """Garantiza que el spec tenga cada criterio tal cual y el contrato del estado.
    Devuelve (spec reparado, ids que faltaban, ids que estaban cambiados)."""
    if not criteria:
        return spec, [], []
    lines = spec.splitlines()
    squash = lambda s: " ".join(s.split())  # noqa: E731
    missing, changed = [], []
    for c in criteria:
        exact = squash(spec_line(c))
        tagged = [i for i, line in enumerate(lines) if f"[{c['id']}]" in line]
        if any(squash(lines[i]) == exact for i in tagged):
            continue
        (changed if tagged else missing).append(c["id"])
        for i in reversed(tagged):
            del lines[i]
    bad = set(missing) | set(changed)
    if bad:
        fixed = [spec_line(c) for c in criteria if c["id"] in bad]
        head = next((i for i, line in enumerate(lines)
                     if line.lstrip().startswith("#") and "criterio" in line.lower()), None)
        if head is None:
            lines += ["", "## Criterios de aceptación", *fixed]
        else:
            lines[head + 1:head + 1] = fixed
    text = "\n".join(lines)
    if estado and "## Estado para las pruebas" not in text:
        text += f"\n\n## Estado para las pruebas\n{state_contract(estado, pruebas)}\n"
    return text, missing, changed


def tester_block(criteria: list[dict], results: dict[str, dict]) -> str:
    """Criterios de la plantilla con el resultado automático, para el tester y el playtester."""
    if not criteria:
        return ""
    rows = []
    for c in criteria:
        r = results.get(c["id"]) or {}
        auto = {"pasa": "automático: PASA", "falla": "automático: FALLA"}.get(r.get("auto"), "automático: sin dato")
        detail = f" ({r['detalle']})" if r.get("detalle") else ""
        rows.append(f"- [{c['id']}] {c['texto']} · cómo verificar: {how_text(c)} · {auto}{detail}")
    return (
        "CRITERIOS DE LA PLANTILLA (reporta pasa o falla para cada uno en «criterios», con su id). Si el resultado "
        "automático dice PASA o FALLA, respétalo salvo que el código muestre que la medición está mal; si no hay dato, "
        "decide leyendo el código. «A los 0 ms» se mide un instante después de empezar la partida: en un temporizador, "
        "una diferencia de menos de 1 s con lo esperado no es una falla del juego.\n" + "\n".join(rows)
    )


CRITERIA_FORMAT = ', "criterios": {"<id>": "pasa" o "falla", …}'


def read_verdicts(data: dict | None, criteria: list[dict]) -> dict[str, str]:
    """Lee {"criterios": {id: "pasa"|"falla"}} de la respuesta JSON de un agente."""
    raw = (data or {}).get("criterios")
    if isinstance(raw, list):  # algunos modelos devuelven [{"id": …, "resultado": …}]
        raw = {str(x.get("id")): x.get("resultado") or x.get("estado") or x.get("veredicto")
               for x in raw if isinstance(x, dict)}
    if not isinstance(raw, dict):
        return {}
    ids = {c["id"] for c in criteria}
    out = {}
    for key, value in raw.items():
        key = str(key).strip().strip("[]")
        text = str(value).strip().lower()
        if key in ids and text:
            out[key] = "pasa" if text.startswith(("pas", "true", "sí", "si", "ok", "cumple")) else "falla"
    return out


def automatic_share(criteria: list[dict]) -> float | None:
    """% de criterios que decide solo el código (todos sus chequeos tienen espera y no son «codigo»)."""
    if not criteria:
        return None
    auto = sum(1 for c in criteria if all(is_auto(x) for x in c["como_verificar"]))
    return round(100 * auto / len(criteria), 1)


def summary(criteria: list[dict], auto: dict, tester: dict, playtester: dict) -> dict:
    """Resultado final por criterio: el automático manda; si no hay, el del tester; si no, el del
    playtester. % cumplidos sobre el total de criterios de la plantilla."""
    detail, met = {}, 0
    for c in criteria:
        a = (auto.get(c["id"]) or {}).get("auto")
        t, p = tester.get(c["id"]), playtester.get(c["id"])
        final = a or t or p or "sin_dato"
        met += final == "pasa"
        detail[c["id"]] = {"texto": c["texto"], "auto": a, "tester": t, "playtester": p, "final": final,
                           "detalle": (auto.get(c["id"]) or {}).get("detalle", "")}
    total = len(criteria)
    pct = lambda verdicts: round(100 * sum(1 for v in verdicts.values() if v == "pasa") / total, 1) if total else None  # noqa: E731
    return {
        "total": total,
        "cumplidos": met,
        "pct": round(100 * met / total, 1) if total else None,
        "pct_auto": pct({k: v.get("auto") for k, v in auto.items()}),
        "automaticos": automatic_share(criteria),
        "pct_tester": pct(tester) if tester else None,
        "pct_playtester": pct(playtester) if playtester else None,
        "detalle": detail,
    }
