"""Criterios de aceptación por plantilla (config/clasicos.json → criterios).

Cada criterio tiene `id`, `texto` y `como_verificar`: una lista de chequeos sobre el objeto JSON que
devuelve window.render_game_to_text() (o window.__juego.render_game_to_text()):

    {"campo": "vidas", "ms": 0, "espera": "= 3"}
    {"campo": "vel_chispa", "ms": "siempre", "espera": "<= 600"}
    {"campo": "cajas", "ms": "siempre", "espera": "= 1", "si_escena": "juego"}
    {"campo": "nivel", "ms": "codigo"}

- campo: ruta con puntos («jugador.x»); con # adelante, el largo de una lista («#perseguidores»).
- ms: 0 es la partida recién empezada; N, tras N ms de advanceTime con teclas al azar; «siempre»,
  en todas las fotos de la simulación; «codigo», lo juzgan el tester y el playtester leyendo el código.
- espera: «= N», «!= N», «< N», «<= N», «> N», «>= N», «entre A y B», «< inicio» (comparado con el
  valor al empezar), «existe» o «en a|b|c». Los números aceptan coma decimal.
- si_escena: solo cuentan las fotos con esa escena (por ejemplo «juego»).

Lo automático lo decide el código (pasa, falla o sin dato). Lo demás, el tester y el playtester.
El orquestador mete los criterios en el spec y repara el spec si el planner quitó o cambió alguno.
"""
from __future__ import annotations

import json
import re

OPS = ("<=", ">=", "!=", "=", "<", ">")
NUM = r"-?\d+(?:[.,]\d+)?"
BETWEEN_RE = re.compile(rf"^entre\s+({NUM})\s+y\s+({NUM})$")
CMP_RE = re.compile(rf"^(<=|>=|!=|=|<|>)\s*({NUM}|inicio)$")
IN_RE = re.compile(r"^en\s+(.+)$")
SNAPSHOT_EVERY_MS = 5000


def _num(text: str) -> float:
    return float(text.replace(",", "."))


def check_problem(check) -> str | None:
    """Por qué un chequeo de como_verificar no sirve (None si está bien)."""
    if not isinstance(check, dict):
        return "cada chequeo de como_verificar es un objeto"
    field, ms, expect = str(check.get("campo") or ""), check.get("ms"), check.get("espera")
    if not re.fullmatch(r"#?[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*", field):
        return f"campo «{field}» inválido"
    if ms == "codigo":
        return None
    if not (ms == "siempre" or (isinstance(ms, int) and 0 <= ms <= 120000)):
        return f"ms debe ser un número de 0 a 120000, «siempre» o «codigo» (en {field})"
    if expect is None:
        return None
    if parse_expect(str(expect)) is None:
        return f"espera «{expect}» no se entiende (en {field})"
    return None


def parse_expect(text: str) -> tuple | None:
    text = text.strip()
    if text == "existe":
        return ("existe",)
    m = BETWEEN_RE.match(text)
    if m:
        return ("entre", _num(m.group(1)), _num(m.group(2)))
    m = CMP_RE.match(text)
    if m:
        return (m.group(1), "inicio" if m.group(2) == "inicio" else _num(m.group(2)))
    m = IN_RE.match(text)
    if m:
        return ("en", [x.strip() for x in m.group(1).split("|") if x.strip()])
    return None


def snapshot_times(criteria: list[dict], simulate_s: float) -> list[int]:
    """Momentos (ms de juego simulado) en que el navegador lee el estado: 0, cada 5 s y los que piden
    los criterios."""
    top = int(simulate_s * 1000)
    times = {0, *range(SNAPSHOT_EVERY_MS, top + 1, SNAPSHOT_EVERY_MS)}
    for c in criteria:
        for check in c["como_verificar"]:
            if isinstance(check.get("ms"), int) and check["ms"] <= top:
                times.add(check["ms"])
    return sorted(times)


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


def read_field(state: dict, field: str):
    length = field.startswith("#")
    value = state
    for key in field.lstrip("#").split("."):
        if not isinstance(value, dict) or key not in value:
            return _MISSING
        value = value[key]
    if length:
        return len(value) if isinstance(value, (list, dict, str)) else _MISSING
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


def _compare(value, expect: tuple, start_value) -> bool | None:
    """True/False, o None si el valor no sirve para comparar."""
    kind = expect[0]
    if kind == "existe":
        return value is not _MISSING and value is not None
    if value is _MISSING or value is None:
        return None
    if kind == "en":
        return str(value).strip().lower() in [x.lower() for x in expect[1]]
    # Si el juego expone una lista donde el criterio espera una cantidad («nidos»), se cuentan.
    number = len(value) if isinstance(value, (list, dict)) else _as_number(value)
    if number is None:
        return None
    if kind == "entre":
        return expect[1] - 1e-9 <= number <= expect[2] + 1e-9
    target = expect[1]
    if target == "inicio":
        target = _as_number(start_value) if start_value is not _MISSING else None
        if target is None:
            return None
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


def evaluate(criteria: list[dict], snapshots: list[dict]) -> dict[str, dict]:
    """Resultado automático de cada criterio: {id: {"auto": "pasa"|"falla"|None, "detalle": str}}.
    snapshots: [{"ms": int, "text": str}] tal como los guarda el navegador."""
    states = [(s["ms"], parse_state(s.get("text"))) for s in snapshots or []]
    parsed = [(ms, st) for ms, st in states if st is not None]
    by_ms = dict(parsed)
    start = by_ms.get(0)
    out: dict[str, dict] = {}
    for c in criteria:
        verdicts, notes = [], []
        for check in c["como_verificar"]:
            ms, field = check.get("ms"), check["campo"]
            if ms == "codigo" or check.get("espera") is None:
                verdicts.append(None)
                continue
            expect = parse_expect(str(check["espera"]))
            start_value = read_field(start, field) if start else _MISSING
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
                results = [(t, _compare(read_field(st, field), expect, start_value), read_field(st, field)) for t, st in pool]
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
            ok = _compare(value, expect, start_value)
            verdicts.append(ok)
            if ok is None:
                notes.append(f"{field}: {'no está en el estado' if value is _MISSING else 'no es un número: ' + _fmt(value)}")
            else:
                notes.append(f"{field} = {_fmt(value)} a los {ms} ms (se esperaba {check['espera']})")
        auto = None
        if any(v is False for v in verdicts):
            auto = "falla"
        elif verdicts and all(v is True for v in verdicts):
            auto = "pasa"
        out[c["id"]] = {"auto": auto, "detalle": "; ".join(notes)}
    return out


# ── textos para los agentes ───────────────────────────────────────────
def spec_line(c: dict) -> str:
    return f"- [{c['id']}] {c['texto']}"


def how_text(c: dict) -> str:
    parts = []
    for check in c["como_verificar"]:
        if check.get("ms") == "codigo":
            parts.append(f"en el código ({check['campo']})")
        elif check.get("ms") == "siempre":
            parts.append(f"{check['campo']} {check.get('espera', '')} en toda la simulación".replace("  ", " "))
        else:
            parts.append(f"{check['campo']} {check.get('espera', '')} a los {check['ms']} ms".replace("  ", " "))
    return "; ".join(parts)


def state_contract(estado: dict) -> str:
    lines = "\n".join(f"- {k}: {v}" for k, v in estado.items())
    return ("window.render_game_to_text() devuelve JSON.stringify de un objeto con estos campos (sin cambiar el "
            f"estado del juego):\n{lines}")


def planner_block(criteria: list[dict], estado: dict) -> str:
    """Lo que el orquestador le agrega al pedido del planner en «Crea un clásico»."""
    if not criteria:
        return ""
    lines = "\n".join(spec_line(c) for c in criteria)
    block = (
        "\n\nCRITERIOS DE LA PLANTILLA (obligatorios). Cópialos TAL CUAL, con su id entre corchetes, al principio de "
        "«## Criterios de aceptación». Puedes agregar otros debajo, pero no quites ni cambies ninguno, aunque pases "
        f"de 8:\n{lines}"
    )
    if estado:
        block += f"\n\nESTADO PARA LAS PRUEBAS (ponlo en «## Estructura técnica»): {state_contract(estado)}"
    return block


def ensure_in_spec(spec: str, criteria: list[dict], estado: dict) -> tuple[str, list[str], list[str]]:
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
        text += f"\n\n## Estado para las pruebas\n{state_contract(estado)}\n"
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
        "pct_tester": pct(tester) if tester else None,
        "pct_playtester": pct(playtester) if playtester else None,
        "detalle": detail,
    }
