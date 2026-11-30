"""Retroalimentación precisa (`retroalimentacion: precisa`): al fallar una vuelta, el developer recibe solo lo
que falló y la parte del código implicada, en vez del spec, el código entero y todo el reporte.

- **Qué falló:** los criterios automáticos que fallaron (con su texto y lo que midió el navegador) y los demás
  problemas que bloquearon la vuelta: errores de consola, ganchos que faltan, bugs del modelo del tester o lo
  que dijo el juez que no aprobó.
- **La parte del código implicada** se busca por nombres: los campos y las funciones de prueba de cada criterio
  que falló (`vidas`, `completar_nivel`…), los identificadores de los errores («dibujarNave is not defined») y
  los nombres de código que citan los problemas. De cada nombre se toman hasta 4 apariciones, primero donde se
  define, con 3 líneas de contexto (o la función entera, hasta 30 líneas), sin pasar de 150 líneas en total.
  Si no se encuentra nada, va el código completo.
"""
from __future__ import annotations

import re

CONTEXT = 3
PER_HINT = 4
BLOCK_MAX = 30
MAX_LINES = 150
IDENT_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{2,}")
ERROR_PATTERNS = (
    re.compile(r"([A-Za-z_$][\w$]*) is not defined"),
    re.compile(r"([A-Za-z_$][\w$.]*) is not a function"),
    re.compile(r"reading '([A-Za-z_$][\w$]*)'"),
    re.compile(r"setting '([A-Za-z_$][\w$]*)'"),
    re.compile(r"Identifier '([A-Za-z_$][\w$]*)' has already been declared"),
    re.compile(r"`([A-Za-z_$][\w$.]*)`"),
    re.compile(r"window\.([A-Za-z_$][\w$]*)"),
)
LINE_RE = re.compile(r"l[ií]nea (\d+) del HTML")
# Palabras que aparecen en los reportes y no apuntan a una parte del código.
COMMON = {"canvas", "html", "script", "error", "console", "true", "false", "null", "undefined", "function", "window",
          "document", "length", "the", "and", "not", "this", "que", "del", "los", "las", "una", "con", "por", "para"}


def code_hints(text: str, code: str) -> list[str]:
    """Nombres de código que menciona un texto y que de verdad están en el código."""
    found: list[str] = []
    for rx in ERROR_PATTERNS:
        for name in rx.findall(text or ""):
            found += [p for p in name.split(".") if p]
    for word in IDENT_RE.findall(text or ""):
        if "_" in word or re.search(r"[a-z][A-Z]", word):  # camelCase o snake_case: casi siempre es código
            found.append(word)
    out = []
    for name in dict.fromkeys(found):
        if name.lower() in COMMON or len(name) < 3:
            continue
        if re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", code):
            out.append(name)
    return out


def criterion_hints(criterion: dict) -> list[str]:
    """Los campos del estado y las funciones de prueba de un criterio: ahí está lo que mide."""
    out = []
    for check in criterion.get("como_verificar") or []:
        field = str(check.get("campo") or "").lstrip("#")
        out += [p for p in field.split(".") if p]
        out += [a.split(":")[0] for a in (check.get("accion") if isinstance(check.get("accion"), list)
                                           else [check.get("accion")] if check.get("accion") else [])]
    return [h for h in out if h and h not in ("mantener", "pulsar")]


def _def_re(name: str) -> re.Pattern:
    n = re.escape(name)
    return re.compile(rf"(?:function\s+{n}\b|(?:let|const|var)\s+{n}\b|\b{n}\s*[:=]\s*(?:function|\(|[\w$]+\s*=>|\{{|\[)|"
                      rf"\b{n}\s*\([^)]*\)\s*\{{|window\.{n}\s*=)")


def _block_end(lines: list[str], start: int) -> int:
    """Última línea del bloque que abre `start` (llaves balanceadas), hasta BLOCK_MAX líneas."""
    depth, opened = 0, False
    for i in range(start, min(len(lines), start + BLOCK_MAX)):
        clean = re.sub(r"(['\"`])(?:\\.|(?!\1).)*\1", "", lines[i])
        depth += clean.count("{") - clean.count("}")
        opened = opened or "{" in clean
        if opened and depth <= 0:
            return i
    return min(len(lines) - 1, start + BLOCK_MAX - 1)


def excerpt(code: str, hints: list[str], line_numbers: list[int] | None = None) -> tuple[str, int]:
    """Las partes del código donde aparecen los nombres, con número de línea. Devuelve (texto, líneas mostradas);
    ("", 0) si no se encontró nada."""
    lines = code.split("\n")
    picked: set[int] = set()

    def add(a: int, b: int) -> None:
        picked.update(range(max(0, a), min(len(lines), b + 1)))

    for n in line_numbers or []:
        add(n - 1 - CONTEXT, n - 1 + CONTEXT)
    for name in hints:
        rx = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
        hits = [i for i, line in enumerate(lines) if rx.search(line)]
        if not hits:
            continue
        definition = _def_re(name)
        defs = [i for i in hits if definition.search(lines[i])]
        for i in (defs + [i for i in hits if i not in defs])[:PER_HINT]:
            if i in defs and "{" in lines[i]:
                add(i - 1, _block_end(lines, i))
            else:
                add(i - CONTEXT, i + CONTEXT)
        if len(picked) >= MAX_LINES:
            break
    if not picked:
        return "", 0
    chosen = sorted(picked)[:MAX_LINES]
    width = len(str(chosen[-1] + 1))
    out, prev = [], None
    for i in chosen:
        if prev is not None and i != prev + 1:
            out.append(" " * width + "  …")
        out.append(f"{i + 1:>{width}}: {lines[i]}")
        prev = i
    if chosen[-1] < len(lines) - 1:
        out.append(" " * width + "  …")
    return "\n".join(out), len(chosen)


def failed_items(failure: dict, criteria: list[dict]) -> tuple[list[str], list[str], list[int]]:
    """(qué falló, nombres para buscar en el código, líneas citadas). `failure` es lo que dejó la vuelta:
    {"fuente": "tester", "problemas": [...], "auto": {id: resultado}} o {"fuente": <juez>, "problemas", "instrucciones"}."""
    by_id = {c["id"]: c for c in criteria}
    items, hints, line_numbers = [], [], []
    auto = failure.get("auto") or {}
    failed = [cid for cid, r in auto.items() if r.get("auto") == "falla"]
    for cid in failed:
        c = by_id.get(cid) or {"texto": "", "como_verificar": []}
        items.append(f"[{cid}] {c['texto']} · lo que midió el navegador: {auto[cid].get('detalle') or 'falla'}")
        hints += criterion_hints(c)
    for problem in failure.get("problemas") or []:
        if re.match(r"^criterio (?:de la plantilla|del lore) \[([^\]]+)\] falla", problem):
            continue  # ya está arriba, con su texto
        items.append(problem)
        line_numbers += [int(n) for n in LINE_RE.findall(problem)]
    if failure.get("instrucciones"):
        items.append(f"Instrucciones del {failure.get('fuente', 'juez')}: {failure['instrucciones']}")
    if failed:
        hints += ["render_game_to_text"]
        if any((by_id.get(cid) or {}).get("como_verificar") and any(x.get("accion") for x in by_id[cid]["como_verificar"])
               for cid in failed):
            hints.append("__pruebas")
    return items, list(dict.fromkeys(hints)), line_numbers


def message(version: int, failure: dict, items: list[str], code: str, fragment: str, full_code: bool) -> str:
    """El pedido al developer con retroalimentación precisa."""
    source = failure.get("fuente", "")
    score = failure.get("puntaje")
    if source == "sin_html":
        intro = f"Tu respuesta anterior no se pudo usar; el juego sigue en game_v{version}.html"
    else:
        intro = (f"Tu juego (game_v{version}.html) no pasó "
                 + ("la prueba automática" if source == "tester" else f"la revisión del {source or 'juez'}")
                 + (f" (puntaje {score}/10)" if score is not None and source != "tester" else ""))
    head = (intro + ". Corrige SOLO lo que falla y no cambies lo demás.\n\nQUÉ FALLÓ:\n"
            + "\n".join(f"- {item}" for item in items) + "\n\n")
    if full_code:
        return head + f"CÓDIGO ACTUAL (game_v{version}.html):\n```html\n{code}\n```\n\n"
    return (head + f"PARTES DEL CÓDIGO IMPLICADAS (game_v{version}.html; el número de cada línea no es parte del código; "
                   f"«…» marca lo que no se muestra, que sigue igual):\n```html\n{fragment}\n```\n\n")
