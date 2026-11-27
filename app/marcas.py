"""Marcas, juegos y personajes conocidos (config/marcas.json): avisar cuando aparecen.

No bloquea nada. El tester anota en su reporte si los textos del juego nombran una marca (el reviewer
decide), el orquestador avisa si la idea del usuario la nombra y el editor muestra un aviso. Las
personas reales no están en la lista: las cubren las reglas del planner y del reviewer.
La comparación ignora mayúsculas, tildes y signos, y va por palabras completas; web/app.js hace la
misma normalización con las claves que le pasa /api/clasicos.
"""
from __future__ import annotations

import re
import unicodedata

from . import config

NON_ALNUM = re.compile(r"[^a-z0-9]+")
COMMENT_RE = re.compile(r"/\*.*?\*/|(?<![:\"'\\])//[^\n]*", re.S)
STRING_RE = re.compile(r"""(["'`])((?:\\.|(?!\1)[^\\])*)\1""", re.S)
SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title\s*>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn").lower()
    return NON_ALNUM.sub(" ", text).strip()


def load() -> list[dict]:
    """[{nombre, claves}] — claves son las variantes ya normalizadas."""
    try:
        raw = config.load_json("marcas.json").get("marcas") or []
    except (OSError, ValueError):
        return []
    brands = []
    for entry in raw:
        names = [x.strip() for x in str(entry).split("|") if x.strip()]
        keys = sorted({normalize(x) for x in names if normalize(x)}, key=len, reverse=True)
        if keys:
            brands.append({"nombre": names[0], "claves": keys})
    return brands


def find(text: str, brands: list[dict] | None = None) -> list[str]:
    """Nombres de la lista que aparecen en `text`, sin repetir y en el orden de la lista."""
    haystack = f" {normalize(text)} "
    return [b["nombre"] for b in (load() if brands is None else brands)
            if any(f" {key} " in haystack for key in b["claves"])]


def visible_text(html: str) -> str:
    """Lo que el jugador puede leer: el <title>, el texto del HTML y las cadenas del JavaScript
    (no los nombres de variables ni los comentarios, para no avisar por un `const asteroids`)."""
    parts = [m.group(1) for m in TITLE_RE.finditer(html)]
    for match in SCRIPT_STYLE_RE.finditer(html):
        if match.group(1).lower() == "script":
            code = COMMENT_RE.sub(" ", match.group(2))
            parts += [m.group(2) for m in STRING_RE.finditer(code)]
    parts.append(TAG_RE.sub(" ", SCRIPT_STYLE_RE.sub(" ", TITLE_RE.sub(" ", html))))
    return "\n".join(parts)
