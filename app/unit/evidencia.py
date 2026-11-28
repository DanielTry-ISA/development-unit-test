"""Revisión con evidencia: el reviewer y el playtester citan, por cada punto de su rúbrica, una línea del
código o del estado del juego que lo respalde.

Con modelos chicos, los dos ponían 9 o 10 con respuestas de una línea, y el reviewer daba por bien usada
una biblia de la que el juego mostraba 1 de 4 nombres. Ahora cada punto lleva su `evidencia`, copiada tal
cual de lo que el agente recibió (el código o el estado del juego para el reviewer; el estado o el reporte
para el playtester, que no lee el código). El código comprueba que la cita esté ahí: una cita inventada
o una descripción («el código maneja bien las vidas») no cuenta.

Si falta la evidencia de algún punto, o la respuesta no es JSON, el orquestador lo trata como
«revisión incompleta» y se la pide otra vez, una sola vez. Si la segunda tampoco la trae, se usa igual y
queda la traba `revision_incompleta`: el developer no puede arreglar una revisión floja.
"""
from __future__ import annotations

import re

# Los puntos de cada rúbrica (id, qué se juzga). El del reviewer sigue la skill rubrica-de-revision-de-juegos.
RUBRICS: dict[str, list[tuple[str, str]]] = {
    "reviewer": [
        ("fidelidad", "fidelidad al spec y a sus criterios, de 0 a 3"),
        ("jugabilidad", "jugabilidad: bucle central, controles y dificultad, de 0 a 3"),
        ("claridad", "claridad y feedback: jugador, peligros, premios y HUD, de 0 a 2"),
        ("codigo", "código: números en CONFIG, lógica separada del dibujo, estado reiniciable, de 0 a 2"),
    ],
    "playtester": [
        ("avance", "se puede perder y ganar puntos: el estado avanzó tras la simulación"),
        ("dificultad", "la dificultad es justa y sube"),
        ("coherencia", "el estado es coherente: nada fuera del canvas, sin negativos ni NaN"),
        ("ciclo", "el ciclo se cierra: inicio, fin y reintento"),
    ],
}
LORE_POINT = ("lore", "la biblia de lore: título, nombres propios y pantalla de historia (sin puntos propios: "
                      "si falla, baja la fidelidad)")
MIN_CHARS = 8  # una cita más corta (sin espacios) no prueba nada: «}», «vidas»
PREFIX_RE = re.compile(r"^\s*(?:l[ií]nea|line|l)\s*\d+\s*[:.\-–—]\s*", re.I)
QUOTES_RE = re.compile(r"[\"'`´“”‘’«»]")
ELLIPSIS_RE = re.compile(r"\.\.\.|…")


def points(role: str, bible: bool = False) -> list[tuple[str, str]]:
    """Los puntos que el rol tiene que respaldar ([] si el rol no revisa con evidencia)."""
    base = RUBRICS.get(role) or []
    return base + [LORE_POINT] if base and bible and role == "reviewer" else list(base)


def where(role: str) -> str:
    return "del código o del estado del juego" if role == "reviewer" else "del estado del juego o del reporte"


def block(role: str, pts: list[tuple[str, str]]) -> str:
    """Lo que se agrega al pedido: el formato de `rubrica` y los puntos."""
    if not pts:
        return ""
    scored = role == "reviewer"
    entry = ('{"punto": "<id>", ' + ('"puntos": n, ' if scored else '"cumple": true o false, ')
             + '"evidencia": "línea copiada tal cual", "juicio": "qué muestra esa línea"}')
    lines = "\n".join(f"- {pid}: {text}" for pid, text in pts)
    return (
        f"\n\nEVIDENCIA OBLIGATORIA. Agrega a tu JSON \"rubrica\": una entrada por cada punto de abajo, con una línea "
        f"{where(role)} que lo respalde, copiada TAL CUAL (no la describas ni la resumas: cópiala). Si el punto falla "
        "por algo que falta, cita la línea donde debería estar (el título, la pantalla de inicio, el estado). "
        "El código comprueba que cada cita esté en lo que recibiste: una revisión sin evidencia se pide de nuevo.\n"
        f"\"rubrica\": [{entry}, …]\nPuntos:\n{lines}\n"
    )


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", QUOTES_RE.sub('"', str(text).lower()))


def _quote_found(quote: str, haystack: str) -> bool:
    text = PREFIX_RE.sub("", str(quote or "").strip()).strip().strip("`").strip()
    parts = sorted((_squash(p) for p in ELLIPSIS_RE.split(text)), key=len, reverse=True)
    return bool(parts) and len(parts[0]) >= MIN_CHARS and parts[0] in haystack


def _entries(data: dict | None) -> dict[str, list]:
    """{"punto": [citas]} de la respuesta. Acepta una lista de objetos o un objeto por punto."""
    raw = (data or {}).get("rubrica")
    if isinstance(raw, dict):
        raw = [{"punto": k, **(v if isinstance(v, dict) else {"evidencia": v})} for k, v in raw.items()]
    out: dict[str, list] = {}
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        pid = re.sub(r"[^a-z]", "", str(item.get("punto") or item.get("id") or "").lower()
                     .replace("ó", "o").replace("í", "i"))
        ev = item.get("evidencia")
        out.setdefault(pid, []).extend(ev if isinstance(ev, list) else [ev])
    return out


def missing(data: dict | None, pts: list[tuple[str, str]], sources: list[str]) -> list[str]:
    """Los puntos sin una cita que de verdad esté en `sources` (todos, si la respuesta no es JSON)."""
    if not pts:
        return []
    haystack = "\n".join(_squash(s) for s in sources if s)
    entries = _entries(data)
    out = []
    for pid, _ in pts:
        quotes = next((v for k, v in entries.items() if k == pid or k.startswith(pid[:5])), [])
        if not any(_quote_found(q, haystack) for q in quotes if isinstance(q, str)):
            out.append(pid)
    return out


def retry_message(role: str, absent: list[str], pts: list[tuple[str, str]], bad_json: bool) -> str:
    names = {pid: text for pid, text in pts}
    lines = "\n".join(f"- {pid}: {names.get(pid, '')}" for pid in absent)
    why = ("Tu respuesta no era un objeto JSON válido." if bad_json else
           "Tu revisión está incompleta: estos puntos no traen una cita que esté de verdad en lo que recibiste.")
    return (f"{why}\n{lines}\n\nVuelve a revisar el juego y responde SOLO con el objeto JSON completo, con \"rubrica\": "
            f"por cada punto, una línea {where(role)} copiada tal cual como evidencia. Si al revisar encuentras "
            "problemas, cambia el puntaje y los problemas.")
