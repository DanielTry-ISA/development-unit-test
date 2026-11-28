"""Lore desde historias, libros o cuentos que sube el usuario (en los dos modos).

El usuario sube o pega uno o varios textos (.txt, .md, .pdf o .docx; hasta MAX_CHARS caracteres en total). El
agente «lorista» (config/unit.json, after "inicio") los lee y escribe una BIBLIA DE LORE de hasta
BIBLE_MAX caracteres: mundo, tono, lugares, personajes, objetos, conflicto, nombres inventados y una
historia corta. Si el texto es largo, la resume por partes de PART_CHARS. La biblia llega al planner
como sección aparte, fuera del tope de 3.000 caracteres del prompt, y cambia el tema, los nombres y
los textos del juego, no la mecánica ni los números.

Privacidad: los textos se guardan solo en la carpeta de la corrida (runs/, que no va a git) y a los
demás agentes les llega solo la biblia.

Propiedad intelectual: sin la casilla «el texto es mío, es de dominio público o tengo permiso» el
juego queda para jugar en privado. El tester compara el texto visible del juego con los textos
subidos: 10 o más palabras seguidas iguales también lo dejan en privado (`copies`).
"""
from __future__ import annotations

import math
import re
from pathlib import PurePath
from typing import Awaitable, Callable

from . import marcas

MAX_CHARS = 60_000
PART_CHARS = 12_000
BIBLE_MAX = 1_500
NGRAM = 10
EXTENSIONS = (".txt", ".md", ".pdf", ".docx")
# .pdf y .docx no se leen en el navegador: los lee el servidor (extract) con pypdf y python-docx, y a la
# interfaz vuelve solo el texto. El archivo no se guarda.
BINARY = (".pdf", ".docx")
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 200
CHARS_PER_TOKEN = 3.6           # español, aproximado
PROMPT_TOKENS = 600             # prompt de sistema e instrucciones por llamada
PART_OUTPUT_TOKENS = 350        # notas por parte
BIBLE_OUTPUT_TOKENS = 500       # la biblia

SINGLE = ("Lee el texto y escribe la BIBLIA DE LORE con el formato pedido.\n\n")
PART = ("PARTE {i} DE {n} de los textos del usuario. Escribe solo notas breves, de 700 caracteres como "
        "máximo, con lo que sirva para la biblia: mundo, tono, lugares, personajes, objetos y conflicto. "
        "Con tus palabras, sin copiar frases.\n\n")
FINAL = ("Estas son tus notas de cada parte de los textos. Escribe la BIBLIA DE LORE con el formato "
         "pedido.\n\n")


def clean(raw) -> tuple[list[dict], str | None]:
    """Valida lo que manda la interfaz: [{nombre, texto}]. Devuelve (textos, error para el usuario)."""
    if not raw:
        return [], None
    if not isinstance(raw, list):
        return [], "los textos de lore llegaron en un formato que no se entiende"
    out, total = [], 0
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            return [], "los textos de lore llegaron en un formato que no se entiende"
        name = PurePath(str(item.get("nombre") or f"texto {i + 1}")).name[:80] or f"texto {i + 1}"
        ext = PurePath(name).suffix.lower()
        if ext and ext not in EXTENSIONS:
            return [], f"«{name}»: solo se aceptan .txt, .md, .pdf y .docx (o texto pegado)."
        text = str(item.get("texto") or "").replace("\r\n", "\n").strip()
        if not text:
            continue
        total += len(text)
        out.append({"nombre": name, "texto": text})
    if total > MAX_CHARS:
        return [], (f"Los textos suman {total:,} caracteres y el límite es {MAX_CHARS:,} (unas 25 páginas). "
                    "Sube solo la parte que quieres llevar al juego.").replace(",", ".")
    return out, None


def extract(name: str, data: bytes) -> tuple[str, str | None]:
    """El texto de un .pdf o un .docx. Devuelve (texto, error para el usuario)."""
    name = PurePath(str(name or "archivo")).name[:80]
    ext = PurePath(name).suffix.lower()
    if ext not in BINARY:
        return "", f"«{name}»: aquí solo se leen .pdf y .docx; los .txt y .md se leen en el navegador."
    if len(data) > MAX_FILE_BYTES:
        return "", f"«{name}» pesa más de {MAX_FILE_BYTES // (1024 * 1024)} MB. Sube solo la parte que quieres llevar al juego."
    from io import BytesIO
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(""):
                return "", f"«{name}» tiene contraseña: guárdalo sin contraseña o copia el texto."
            pages = reader.pages[:MAX_PDF_PAGES]
            text = "\n\n".join((page.extract_text() or "").strip() for page in pages)
        else:
            from docx import Document
            doc = Document(BytesIO(data))
            lines = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    lines.append(" · ".join(cell.text.strip() for cell in row.cells if cell.text.strip()))
            text = "\n".join(lines)
    except Exception:  # noqa: BLE001 - un archivo roto no debe tumbar el servidor
        return "", f"«{name}» no se pudo leer: puede estar dañado o no ser un {ext} de verdad."
    text = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n")).strip()
    if not text:
        return "", f"«{name}» no tiene texto que se pueda leer (¿es un escaneo o solo imágenes?). Copia el texto y pégalo."
    return text, None


def parts_of(texts: list[dict]) -> list[str]:
    """Los textos en partes de hasta PART_CHARS, cortando en párrafos cuando se puede."""
    whole = "\n\n".join(f"[{t['nombre']}]\n{t['texto']}" for t in texts)
    parts, current = [], ""
    for para in re.split(r"\n\s*\n", whole):
        while len(para) > PART_CHARS:  # un párrafo enorme se corta en seco
            if current:
                parts.append(current)
                current = ""
            parts.append(para[:PART_CHARS])
            para = para[PART_CHARS:]
        if current and len(current) + len(para) + 2 > PART_CHARS:
            parts.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
    if current.strip():
        parts.append(current)
    return parts


def estimate(lengths: list[int]) -> dict:
    """Cuántos tokens gastará el lorista con textos de estos largos (antes de crear el juego)."""
    total = sum(max(0, int(n)) for n in lengths)
    if not total:
        return {"caracteres": 0, "partes": 0, "llamadas": 0, "entrada": 0, "salida": 0, "total": 0, "planner": 0}
    parts = max(1, math.ceil(total / PART_CHARS))
    calls = parts + (1 if parts > 1 else 0)
    tokens_in = round(total / CHARS_PER_TOKEN) + calls * PROMPT_TOKENS + (parts * PART_OUTPUT_TOKENS if parts > 1 else 0)
    tokens_out = (parts * PART_OUTPUT_TOKENS if parts > 1 else 0) + BIBLE_OUTPUT_TOKENS
    return {"caracteres": total, "partes": parts, "llamadas": calls, "entrada": tokens_in, "salida": tokens_out,
            "total": tokens_in + tokens_out, "planner": round(BIBLE_MAX / CHARS_PER_TOKEN)}


def tidy(text: str) -> tuple[str, bool]:
    """La biblia sin adornos y con BIBLE_MAX caracteres como máximo (cortada en una línea entera)."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```[a-z]*\s*|\s*```$", "", text).strip()
    if len(text) <= BIBLE_MAX:
        return text, False
    cut = text[:BIBLE_MAX]
    return (cut[:cut.rfind("\n")] if "\n" in cut else cut).rstrip(), True


async def make_bible(ask: Callable[[str], Awaitable[str]], texts: list[dict]) -> dict:
    """Escribe la biblia. `ask(user)` llama al modelo del lorista con su prompt de sistema."""
    parts = parts_of(texts)
    if len(parts) == 1:
        raw = await ask(SINGLE + parts[0])
    else:
        notes = []
        for i, part in enumerate(parts, 1):
            notes.append(f"Notas de la parte {i}:\n{(await ask(PART.format(i=i, n=len(parts)) + part)).strip()}")
        raw = await ask(FINAL + "\n\n".join(notes))
    bible, clipped = tidy(raw)
    return {"biblia": bible, "partes": len(parts), "recortada": clipped, "marcas": marcas.find(bible)}


def planner_block(bible: str) -> str:
    if not bible:
        return ""
    return (
        "\n\nBIBLIA DE LORE (la escribió el lorista a partir de textos del usuario y el usuario la revisó). Úsala "
        "para el tema, el título, los nombres de los personajes, los textos del juego y una pantalla corta de "
        "historia de 2 o 3 frases antes de empezar. NO cambies la mecánica, las reglas ni los números de la idea. "
        f"No copies frases del texto original.\n{bible}"
    )


# ── chequeo de copia literal ──────────────────────────────────────────
def _words(text: str) -> list[str]:
    return marcas.normalize(text).split()


def index(texts: list[str]) -> set[tuple[str, ...]]:
    """Todas las secuencias de NGRAM palabras de los textos subidos (sin mayúsculas, tildes ni signos)."""
    out: set[tuple[str, ...]] = set()
    for text in texts:
        words = _words(text)
        out.update(tuple(words[i:i + NGRAM]) for i in range(len(words) - NGRAM + 1))
    return out


def copies(visible: str, idx: set[tuple[str, ...]], limit: int = 3) -> list[str]:
    """Fragmentos del texto visible del juego que repiten NGRAM o más palabras seguidas de los textos."""
    if not idx:
        return []
    words = _words(visible)
    found, i = [], 0
    while i <= len(words) - NGRAM and len(found) < limit:
        if tuple(words[i:i + NGRAM]) in idx:
            j = i + NGRAM
            while j < len(words) and tuple(words[j - NGRAM + 1:j + 1]) in idx:
                j += 1
            found.append(" ".join(words[i:j]))
            i = j
        else:
            i += 1
    return found
