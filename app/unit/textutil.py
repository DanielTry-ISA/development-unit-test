"""Utilidades para leer las respuestas de los modelos y formatear logs."""
from __future__ import annotations

import difflib
import json
import re

THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
HTML_HINT = re.compile(r"<(?:!doctype|html|canvas|script|body)\b", re.I)


def strip_think(text: str) -> str:
    """Quita bloques <think>…</think> que algunos modelos mezclan con la respuesta."""
    return THINK_RE.sub("", text).strip()


def strip_leading_fence(text: str) -> str:
    """En una continuación, el modelo a veces vuelve a abrir el bloque de código."""
    return re.sub(r"^\s*```[a-zA-Z]*[ \t]*\r?\n", "", text, count=1)


HTML_START_RE = re.compile(r"<!doctype\s+html|<html[\s>]", re.I)
HTML_END_RE = re.compile(r"</html\s*>", re.I)


def join_continuation(prev: str, cont: str, cut: bool) -> dict:
    """Une la continuación de una respuesta cortada con lo anterior. A veces el modelo, en vez de seguir donde se
    cortó, vuelve a empezar el archivo (`<!DOCTYPE html>` o `<html>` a mitad del script) y la versión llega rota.

    Devuelve {"texto", "como", "sin_reinicio"}. `como`:
    - «normal»: la continuación no vuelve a empezar nada (o lo anterior no traía un archivo HTML);
    - «recortada»: el archivo ya se había cerrado (`</html>`) antes de volver a empezar: se descarta lo repetido;
    - «reinicio_completo»: la continuación trae el archivo entero de nuevo, hasta `</html>`: se queda ese, con lo que
      iba antes del código (el plan o la apertura del bloque);
    - «reinicio_cortado»: trae el archivo de nuevo y también se cortó: se sigue desde ese, que es coherente;
    - «pedir_otra_vez»: volvió a empezar, no lo terminó y no se cortó: hay que pedir la continuación otra vez.
    `sin_reinicio`: lo anterior más lo que la continuación escribió antes de volver a empezar."""
    part = strip_leading_fence(cont)
    start = HTML_START_RE.search(prev)
    again = HTML_START_RE.search(part) if start else None
    if not again:
        return {"texto": prev + part, "como": "normal", "sin_reinicio": prev + part}
    head, tail = part[:again.start()], part[again.start():]
    kept = prev + head
    if HTML_END_RE.search(prev[start.start():] + head):
        return {"texto": kept, "como": "recortada", "sin_reinicio": kept}
    before = prev[:start.start()]
    if HTML_END_RE.search(tail):
        return {"texto": before + tail, "como": "reinicio_completo", "sin_reinicio": kept}
    if cut:
        return {"texto": before + tail, "como": "reinicio_cortado", "sin_reinicio": kept}
    return {"texto": prev, "como": "pedir_otra_vez", "sin_reinicio": kept}


def last_line(text: str, n: int = 200) -> str:
    """La última línea con algo escrito (para pedir que siga desde ahí)."""
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1][:n] if lines else ""


def extract_html(text: str) -> str:
    text = strip_think(text)
    blocks = re.findall(r"```[ \t]*(?:html|HTML|htm)?[ \t]*\r?\n(.*?)```", text, re.S)
    candidates = [b for b in blocks if HTML_HINT.search(b)]
    if candidates:
        return max(candidates, key=len).strip()
    # bloque sin cerrar (respuesta cortada)
    match = re.search(r"```[ \t]*(?:html|HTML)?[ \t]*\r?\n(.*)$", text, re.S)
    if match and HTML_HINT.search(match.group(1)):
        return match.group(1).strip()
    # HTML sin bloque de código
    match = re.search(r"(<!doctype html.*|<html.*)", text, re.S | re.I)
    if match:
        code = match.group(1)
        end = code.lower().rfind("</html>")
        return (code[: end + 7] if end != -1 else code).strip()
    return ""


def clean_markdown(text: str) -> str:
    text = strip_think(text)
    match = re.fullmatch(r"\s*```(?:markdown|md)?\s*\n(.*?)\n?```\s*", text, re.S)
    return (match.group(1) if match else text).strip()


def parse_json_obj(text: str) -> dict | None:
    """Saca el primer objeto JSON de la respuesta, tolerando bloques ``` y comas finales."""
    text = strip_think(text)
    candidates = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for cand in candidates:
        for attempt in (cand, re.sub(r",\s*([}\]])", r"\1", cand)):
            try:
                value = json.loads(attempt)
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def spec_title(spec: str) -> str:
    for line in spec.splitlines():
        if line.startswith("# "):
            return line[2:].strip().strip("*_ ").strip()  # quita negritas tipo "**Título**"
    return ""


def spec_criteria(spec: str) -> list[str]:
    criteria: list[str] = []
    inside = False
    for line in spec.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            inside = "criterio" in stripped.lower()
            continue
        if inside and re.match(r"^([-*•]|\d+[.)])\s+", stripped):
            # algunos modelos repiten la viñeta ("- - texto") o agregan casillas ("- [ ] texto")
            criteria.append(re.sub(r"^(?:(?:[-*•]|\d+[.)]|\[[ xX]?\])\s+)+", "", stripped))
    return criteria


def diff_rows(old: str, new: str, limit: int = 14) -> tuple[list[dict], int, int, int]:
    """Filas +/- con número de línea, como un diff compacto. Devuelve (filas, ocultas, +, -)."""
    a, b = old.splitlines(), new.splitlines()
    rows: list[dict] = []
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        for k in range(i1, i2):
            removed += 1
            rows.append({"n": k + 1, "sign": "-", "text": a[k][:200]})
        for k in range(j1, j2):
            added += 1
            rows.append({"n": k + 1, "sign": "+", "text": b[k][:200]})
    shown = rows[:limit]
    return shown, len(rows) - len(shown), added, removed


def to_bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "sí", "si", "yes", "1", "aprobado")
    return bool(value)


def to_int(value) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def clip(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def fmt_tokens(n: int) -> str:
    return str(n) if n < 1000 else f"{n / 1000:.1f}k"


def fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


def short_model(model_id: str) -> str:
    """'openrouter:qwen/qwen3-coder:free' → 'qwen3-coder:free'."""
    model = model_id.split(":", 1)[-1]
    return model.rsplit("/", 1)[-1]
