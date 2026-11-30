"""Parches de buscar y reemplazar: cómo corrige el developer desde la vuelta 2 con `ediciones: parches`.

El developer responde con bloques así:

    <<<<<<< BUSCAR
    líneas exactas del código actual
    =======
    las líneas nuevas
    >>>>>>> REEMPLAZAR

`apply` los aplica en orden. Cada BUSCAR tiene que aparecer una sola vez. Si no aparece tal cual, se prueba
sin los espacios del final de cada línea y sin números de línea copiados de los fragmentos («123: …»). Si un
bloque no aplica, no se aplica ninguno: el orquestador le pide al developer el archivo completo, una vez.
"""
from __future__ import annotations

import re

FORMAT = (
    "FORMATO DE RESPUESTA (esta vez): NO devuelvas el archivo completo. Responde SOLO con uno o más bloques de "
    "buscar y reemplazar, sin texto fuera de ellos:\n\n"
    "<<<<<<< BUSCAR\n"
    "(líneas exactas del código actual, copiadas tal cual con su sangría, las suficientes para que aparezcan una "
    "sola vez en el archivo)\n"
    "=======\n"
    "(las líneas que van en su lugar)\n"
    ">>>>>>> REEMPLAZAR\n\n"
    "- BUSCAR tiene que estar en el archivo actual exactamente una vez. Cópialo, no lo resumas.\n"
    "- Los números de línea de los fragmentos no son parte del código: no los copies.\n"
    "- Para agregar código, busca la línea junto a la que va y repítela en el reemplazo con lo nuevo.\n"
    "- Un bloque por cambio; varios bloques si hay varios cambios."
)
SYSTEM_NOTE = (
    "\n\n---\n\nEn esta corrida, desde la vuelta 2 el pedido te puede pedir cambios de buscar y reemplazar en vez "
    "del archivo completo. Si lo pide, responde solo con esos bloques, en el formato que te indica."
)
BLOCK_RE = re.compile(
    r"^[ \t]*<{5,9}[ \t]*(?:BUSCAR|SEARCH)[ \t]*\r?\n(.*?)^[ \t]*={5,9}[ \t]*\r?\n(.*?)^[ \t]*>{5,9}[ \t]*(?:REEMPLAZAR|REPLACE)[ \t]*$",
    re.S | re.M,
)
LINE_NO_RE = re.compile(r"^\s*\d+\s*[:|]\s?")


def parse(text: str) -> list[dict]:
    """Los bloques de la respuesta, en orden: [{"buscar", "reemplazar"}]."""
    out = []
    for match in BLOCK_RE.finditer(text or ""):
        search, replace = match.group(1), match.group(2)
        out.append({"buscar": search[:-1] if search.endswith("\n") else search,
                    "reemplazar": replace[:-1] if replace.endswith("\n") else replace})
    return out


def _count_lines(haystack: list[str], needle: list[str]) -> list[int]:
    """Dónde empieza `needle` (líneas sin espacios al final) dentro de `haystack`."""
    n = len(needle)
    if not n:
        return []
    first = needle[0]
    return [i for i in range(len(haystack) - n + 1) if haystack[i] == first and haystack[i:i + n] == needle]


def _apply_one(code: str, search: str, replace: str) -> tuple[str | None, str]:
    """(código nuevo, cómo se encontró) o (None, por qué no)."""
    if not search.strip():
        return None, "el bloque BUSCAR está vacío"
    hits = code.count(search)
    if hits == 1:
        return code.replace(search, replace, 1), "exacto"
    if hits > 1:
        return None, f"el texto de BUSCAR aparece {hits} veces; hacen falta más líneas para que sea único"
    lines = code.split("\n")
    stripped = [l.rstrip() for l in lines]
    for how, needle_lines, repl_lines in (
        ("sin espacios al final", search.split("\n"), replace.split("\n")),
        ("sin números de línea", [LINE_NO_RE.sub("", l, count=1) for l in search.split("\n")],
         [LINE_NO_RE.sub("", l, count=1) for l in replace.split("\n")]),
    ):
        needle = [l.rstrip() for l in needle_lines]
        if how == "sin números de línea" and needle == [l.rstrip() for l in search.split("\n")]:
            continue
        starts = _count_lines(stripped, needle)
        if len(starts) == 1:
            i = starts[0]
            return "\n".join(lines[:i] + repl_lines + lines[i + len(needle):]), how
        if len(starts) > 1:
            return None, f"el texto de BUSCAR aparece {len(starts)} veces; hacen falta más líneas para que sea único"
    return None, "el texto de BUSCAR no está en el código actual"


def apply(code: str, blocks: list[dict]) -> tuple[str, list[dict], list[str]]:
    """Aplica los bloques en orden. Devuelve (código nuevo, fallas, cómo aplicó cada uno). Si alguno falla, el
    código vuelve sin cambios: un parche a medias deja el juego en un estado que nadie escribió."""
    current, failures, how = code, [], []
    for i, block in enumerate(blocks, 1):
        new, info = _apply_one(current, block["buscar"], block["reemplazar"])
        if new is None:
            first = next((l.strip() for l in block["buscar"].splitlines() if l.strip()), "")
            failures.append({"bloque": i, "motivo": info, "inicio": first[:120]})
            continue
        current = new
        how.append(info)
    if failures:
        return code, failures, how
    return current, [], how


def failed_message(failures: list[dict], total: int, code: str | None, version: int) -> str:
    """Lo que se le dice al developer cuando un parche no aplica: por qué y que devuelva el archivo completo."""
    lines = "\n".join(f"- bloque {f['bloque']} de {total}: {f['motivo']}" + (f" (empieza con «{f['inicio']}»)" if f["inicio"] else "")
                      for f in failures)
    text = f"Tus cambios no se pudieron aplicar, así que no se aplicó ninguno:\n{lines}\n\n"
    if code is not None:
        text += f"CÓDIGO ACTUAL COMPLETO (game_v{version}.html):\n```html\n{code}\n```\n\n"
    return text + ("Devuelve ahora el archivo HTML COMPLETO, con tus cambios ya hechos, dentro de un único bloque "
                   "```html … ```, sin explicaciones.")
