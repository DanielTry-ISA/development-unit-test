"""Biblioteca de arreglos verificados (config/arreglos.jsonl): la «skill de depuración» de OpenGame.

Cada vez que, en una corrida de «Crea un clásico», un criterio automático o un error de consola falla en una versión
y pasa en la siguiente versión probada, se guarda una línea con el cambio que lo arregló:

    {"id", "plantilla", "tipo": "criterio" | "error", "criterio": id o null, "clase", "firma" (en los errores),
     "detalle": lo que había fallado, "parche": {"formato": "buscar_reemplazar" | "diff", "texto", "recortado"},
     "modelo", "fecha", "corrida", "versiones": [N, N+1], "verificado": true, "origen": "corrida" | "siembra"}

- **Qué cambio se guarda:** si la versión nueva salió de parches, los bloques de buscar y reemplazar que tocan lo que
  falló (los campos y las funciones de prueba del criterio, los nombres del error, la línea del error de sintaxis);
  si salió de un archivo completo, los trozos del diff que lo tocan. Si nada del cambio toca lo que falló, no se
  guarda: pudo arreglarse de rebote.
- **Privacidad y propiedad intelectual:** solo corridas de «Crea un clásico» (no las del demo). Los textos que ve el
  jugador (cadenas, títulos y texto del HTML) se cambian por «texto», y los nombres que vienen del usuario o del
  lore (la biblia, el título del spec, lo que el usuario escribió a mano) por «nombre». Después, el registro pasa por
  el filtro de marcas (config/marcas.json) y por los parecidos con un clásico de su plantilla: si encuentra algo, no
  se guarda.
- **Uso** (interruptor `biblioteca: si` del método): cuando un criterio automático o un error de consola falla, la
  retroalimentación al developer trae hasta 3 arreglos, primero los de la misma plantilla y el mismo criterio (o la
  misma firma de error), después los del mismo criterio en otra plantilla o la misma firma, y al final los del mismo
  tipo de criterio o la misma clase de error. Cada uno se recorta a ≈180 tokens y el bloque no pasa de ≈600.
- **Siembra:** `python -m pruebas.sembrar_arreglos` busca lo mismo en las corridas guardadas en runs/.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
from datetime import date
from pathlib import Path

from .. import config, diseno, marcas
from ..models.base import estimate_tokens
from . import retro

RUTA = config.ROOT / "config" / "arreglos.jsonl"
ACEPTAR_DEMO = False          # las pruebas lo encienden para registrar arreglos del modelo demo en otra RUTA
MAXIMO = 3
TOPE_BLOQUE = 600             # tokens del bloque de arreglos en la retroalimentación
TOPE_UNO = 180                # tokens de cada arreglo
MAX_GUARDADO = 1800           # caracteres del parche guardado
_LOCK = threading.Lock()

# ── firmas ───────────────────────────────────────────────────────────
QUOTED_RE = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`")
NAME_BEFORE_RE = re.compile(r"[A-Za-z_$][\w$.]*(?=\s+is not (?:defined|a function|iterable|a constructor))")


def firma(mensaje: str) -> tuple[str, str]:
    """(firma, clase) de un error de consola: sin nombres propios del código, números ni líneas, para encontrar
    el mismo error en otro juego. «ReferenceError: dibujarNave is not defined» → «ReferenceError: ‹x› is not
    defined», clase «ReferenceError»."""
    text = str(mensaje or "").replace("Uncaught ", "").strip()
    text = re.sub(r"^error en consola:\s*", "", text)
    text = re.sub(r"\s*\(×\d+\)\s*$", "", text)
    text = re.sub(r"\s*\(l[ií]nea \d+ del HTML\)", "", text)
    text = QUOTED_RE.sub("‹x›", text)
    text = NAME_BEFORE_RE.sub("‹x›", text)
    text = re.sub(r"\d+", "N", text)
    text = re.sub(r"\s+", " ", text).strip()
    m = re.match(r"^(\w*Error)\b", text)
    return text[:160], (m.group(1) if m else "Error")


def clase_criterio(criterio: dict) -> str:
    """El tipo de criterio, según cómo se verifica: accion (con window.__pruebas), siempre, inicio (a los 0 ms),
    tiempo (tras N ms) o texto."""
    checks = criterio.get("como_verificar") or []
    if any(c.get("accion") for c in checks):
        return "accion"
    kinds = [c.get("ms") for c in checks]
    if "siempre" in kinds:
        return "siempre"
    if "texto" in kinds:
        return "texto"
    if "navegador" in kinds:
        return "navegador"
    if any(isinstance(k, int) and k > 0 for k in kinds):
        return "tiempo"
    return "inicio"


def fallas(auto: dict, errores: list[dict], criterios: list[dict]) -> dict[str, dict]:
    """Lo que falló en una versión: los criterios automáticos que fallaron y los errores de consola, por clave
    («criterio:<id>» o «error:<firma>»)."""
    by_id = {c["id"]: c for c in criterios}
    out: dict[str, dict] = {}
    for cid, r in (auto or {}).items():
        if r.get("auto") == "falla" and cid in by_id:
            out[f"criterio:{cid}"] = {"tipo": "criterio", "criterio": cid, "clase": clase_criterio(by_id[cid]),
                                      "detalle": f"[{cid}] {by_id[cid]['texto']} · {r.get('detalle') or 'falla'}"}
    for e in errores or []:
        f, clase = firma(e.get("msg", ""))
        out.setdefault(f"error:{f}", {"tipo": "error", "firma": f, "clase": clase, "detalle": str(e.get("msg", ""))[:200]})
    return out


def arreglado(clave: str, auto: dict, browser: dict, ahora: dict) -> bool:
    """¿Lo que falló pasa en esta versión? Un criterio, si su resultado automático es «pasa»; un error, si el
    navegador probó el juego y el error ya no está."""
    if clave.startswith("criterio:"):
        return ((auto or {}).get(clave.split(":", 1)[1]) or {}).get("auto") == "pasa"
    return bool(browser.get("available")) and not browser.get("timeout") and clave not in ahora


# ── el cambio que lo arregló ────────────────────────────────────────
def pistas(item: dict, criterios: list[dict], codigo: str, sintaxis: list[str] | None = None) -> tuple[list[str], list[int]]:
    """Nombres de código y líneas que señalan lo que falló: campos y funciones de prueba del criterio, o los nombres
    y la línea del error."""
    if item["tipo"] == "criterio":
        c = next((x for x in criterios if x["id"] == item["criterio"]), None) or {}
        names = retro.criterion_hints(c) if c else []
        if item.get("clase") == "accion":
            names.append("__pruebas")
        return list(dict.fromkeys(names)), []
    names = retro.code_hints(item.get("detalle", ""), codigo)
    lines: list[int] = []
    if item.get("clase") == "SyntaxError":
        for text in sintaxis or []:
            lines += [int(n) for n in retro.LINE_RE.findall(text)]
    return names, lines


def _hits(text: str, names: list[str]) -> int:
    return sum(len(re.findall(rf"(?<![\w$]){re.escape(n)}(?![\w$])", text)) for n in names)


def _block_text(b: dict) -> str:
    return f"<<<<<<< BUSCAR\n{b['buscar']}\n=======\n{b['reemplazar']}\n>>>>>>> REEMPLAZAR"


def _clip_line(line: str) -> str:
    return line if len(line) <= 200 else line[:199] + "…"


def parche(anterior: str, nuevo: str, edicion: dict | None, nombres: list[str], lineas: list[int]) -> dict | None:
    """El cambio que arregló lo que falló, o None si nada del cambio lo toca. `edicion`: cómo salió la versión
    nueva ({"formato": "parches", "bloques": […]} o {"formato": "archivo"})."""
    if edicion and edicion.get("formato") == "parches" and edicion.get("bloques"):
        blocks = edicion["bloques"]
        relevant = [b for b in blocks if _hits(b["buscar"] + "\n" + b["reemplazar"], nombres)]
        if not relevant:
            total = sum(len(_block_text(b)) for b in blocks)
            if total > MAX_GUARDADO:
                return None
            relevant = blocks
        text, cut = "", False
        for b in relevant:
            part = "\n".join(_clip_line(l) for l in _block_text(b).split("\n"))
            if text and len(text) + len(part) > MAX_GUARDADO:
                cut = True
                break
            text += ("\n" if text else "") + part
        return {"formato": "buscar_reemplazar", "texto": text[:MAX_GUARDADO], "recortado": cut or len(text) > MAX_GUARDADO}
    diff = list(difflib.unified_diff(anterior.split("\n"), nuevo.split("\n"), n=2, lineterm=""))[2:]
    hunks: list[list[str]] = []
    for line in diff:
        if line.startswith("@@"):
            hunks.append([line])
        elif hunks:
            hunks[-1].append(line)
    scored = []
    for i, h in enumerate(hunks):
        m = re.match(r"@@ -(\d+)(?:,(\d+))?", h[0])
        start, size = (int(m.group(1)), int(m.group(2) or 1)) if m else (0, 0)
        changed = "\n".join(l[1:] for l in h[1:] if l[:1] in "+-")
        score = _hits(changed, nombres) + (10 if any(start - 3 <= n <= start + size + 3 for n in lineas) else 0)
        if score:
            scored.append((score, i))
    if not scored:
        return None
    text, cut = "", False
    for _, i in sorted(scored, key=lambda x: (-x[0], x[1])):
        lines, short = _ventana(hunks[i], nombres, lineas)
        part = "\n".join(_clip_line(l) for l in lines)
        cut = cut or short
        if text and len(text) + len(part) > MAX_GUARDADO:
            cut = True
            continue
        text += ("\n" if text else "") + part
    return {"formato": "diff", "texto": text[:MAX_GUARDADO], "recortado": cut or len(text) > MAX_GUARDADO}


def _ventana(hunk: list[str], nombres: list[str], lineas: list[int], largo: int = 40, margen: int = 6) -> tuple[list[str], bool]:
    """Un trozo del diff de hasta `largo` líneas: entero si cabe; si no, las ventanas alrededor de lo que falló (las
    líneas cambiadas con un nombre implicado o cerca de la línea del error) y las primeras líneas nuevas («+»)."""
    if len(hunk) <= largo:
        return hunk, False
    m = re.match(r"@@ -(\d+)", hunk[0])
    old = int(m.group(1)) if m else 0
    keep: set[int] = set()
    for i, line in enumerate(hunk[1:], 1):
        near = any(abs(old - n) <= 3 for n in lineas)
        if line[:1] in "+-" and (near or _hits(line[1:], nombres)):
            keep.update(range(max(1, i - margen), min(len(hunk), i + margen + 1)))
        if line[:1] in " -":
            old += 1
    added = [i for i, line in enumerate(hunk) if line.startswith("+")]
    if added and not any(i in keep for i in added):
        keep.update(range(added[0], min(len(hunk), added[0] + margen)))
    out, prev = [hunk[0]], 0
    for i in sorted(keep)[:largo]:
        if prev and i != prev + 1:
            out.append(" …")
        out.append(hunk[i])
        prev = i
    return out, True


# ── privacidad ───────────────────────────────────────────────────────
CODE_STRING_RE = re.compile(
    r"^(?:#[0-9a-fA-F]{3,8}|(?:rgba?|hsla?)\(.*|[a-z_$][\w$-]*|(?:Arrow\w+|Key[A-Z]|Digit\d|Space|Enter|Escape|Shift\w*|"
    r"Control\w*|Tab|Backspace)|(?:mantener|pulsar):\w+|.*\b\d+px\b.*|[\d\s.,%+-]*|[^A-Za-zÁÉÍÓÚÑáéíóúñ]*|"
    r"[A-Z][A-Z0-9_-]*|[\w-]+/[\w.+-]+)$")   # UTF-8, MAYÚSCULAS, tipos como text/javascript
STRING_RE = re.compile(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`")
HTML_TEXT_RE = re.compile(r">([^<>\n]*[A-Za-zÁÉÍÓÚÑáéíóúñ][^<>\n]*)<")


def _scrub_string(m: re.Match) -> str:
    raw = m.group(0)
    quote, body = raw[0], raw[1:-1]
    if quote == "`" and "${" in body:
        return re.sub(r"(^|})([^$]*?)(\$\{|$)", lambda x: x.group(1) + ("«texto»" if re.search(r"[A-Za-z]{2}", x.group(2) or "")
                                                                         and not CODE_STRING_RE.match(x.group(2).strip()) else x.group(2)) + x.group(3), raw)
    if CODE_STRING_RE.match(body.strip()):
        return raw
    return f"{quote}«texto»{quote}"


def sensibles(*textos: str) -> set[str]:
    """Nombres que vienen del usuario o del lore: palabras con mayúscula (de 3 letras o más) que no van al principio
    de una frase; en las líneas «Nombres:», «Personajes:» y «Lugares:» de la biblia, todas las que llevan mayúscula; y
    en un título («# …»), también las de 5 letras o más."""
    out: set[str] = set()
    for text in textos:
        for line in (text or "").splitlines():
            label = re.match(r"^\s*(Nombres|Personajes|Lugares|Título|Titulo)\s*:\s*(.*)$", line, re.I)
            body = label.group(2) if label else line
            words = re.findall(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]{3,}", body)
            for i, w in enumerate(words):
                capital = w[0].isupper()
                if (capital and (label or i > 0)) or (line.lstrip().startswith("#") and (capital or len(w) >= 5)):
                    out.add(w)
    common = {"Para", "Con", "Los", "Las", "Del", "Una", "Uno", "Que", "Por", "Juego", "Idea", "Tema", "Reglas", "Estilo",
              "Controles", "Objetivo", "Puntaje", "Vidas", "Fin", "Dificultad", "Pantallas", "Lore", "Historia", "Mundo",
              "Tono", "Conflicto", "Objetos", "Spec", "Canvas", "Enter", "Espacio"}
    return {w for w in out if w not in common and w.lower() not in {c.lower() for c in common}}


def sensibles_de_corrida(prompt: str, opciones: dict | None, biblia: str = "", spec: str = "") -> set[str]:
    """Los nombres sensibles de una corrida: los de la biblia, el título del spec y lo que el usuario escribió a mano
    (las secciones personalizadas y el tema propio)."""
    from .. import clasicos
    from .textutil import spec_title
    texts = [biblia or ""]
    opts = opciones or {}
    manual = set(opts.get("personalizado") or [])
    if opts.get("tema") == clasicos.OWN_THEME:
        manual.add("tema")
    if manual:
        sections, _ = clasicos.load_sections()
        values = clasicos.from_text(prompt or "", sections)
        for sid in manual:
            value = values.get(sid)
            texts.append("\n".join(value) if isinstance(value, list) else str(value or ""))
    title = spec_title(spec or "")
    if title:
        texts.append("# " + title)
    return sensibles(*texts)


def anonimizar(texto: str, nombres: set[str] | None = None) -> str:
    """Quita del parche lo que ve el jugador y los nombres del usuario o del lore: cadenas y texto del HTML con
    palabras → «texto»; los nombres sensibles, también dentro de identificadores y comentarios → «nombre»."""
    out = re.sub(r"<title>[^<]*</title>", "<title>«texto»</title>", texto or "")
    out = HTML_TEXT_RE.sub(lambda m: ">«texto»<" if not CODE_STRING_RE.match(m.group(1).strip()) else m.group(0), out)
    out = STRING_RE.sub(_scrub_string, out)
    for name in sorted(nombres or (), key=len, reverse=True):
        out = re.sub(rf"(?i)(?<![A-Za-zÁÉÍÓÚÑáéíóúñ]){re.escape(name)}(?![a-záéíóúñ])", "«nombre»", out)
        cap = name[:1].upper() + name[1:]
        out = re.sub(rf"{re.escape(cap)}(?![a-záéíóúñ])", "«nombre»", out)   # dentro de camelCase: dibujarMirna
    return out


# ── guardar y leer ───────────────────────────────────────────────────
def cargar(ruta: Path | None = None) -> list[dict]:
    path = Path(ruta or RUTA)
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("id") and isinstance(rec.get("parche"), dict):
            out.append(rec)
    return out


def crear(item: dict, *, plantilla: str | None, anterior: str, nuevo: str, edicion: dict | None, criterios: list[dict],
          modelo: str, corrida: str, versiones: list[int], fecha: str | None = None, sintaxis: list[str] | None = None,
          nombres: set[str] | None = None, origen: str = "corrida") -> tuple[dict | None, str]:
    """El registro de un arreglo, listo para guardar, o (None, por qué no)."""
    hints, lines = pistas(item, criterios, anterior, sintaxis)
    patch = parche(anterior, nuevo, edicion, hints, lines)
    if not patch:
        return None, "nada del cambio toca lo que falló"
    patch["texto"] = anonimizar(patch["texto"], nombres)
    key = item.get("criterio") or item.get("firma") or ""
    rid = hashlib.sha1(f"{corrida}|{versiones}|{item['tipo']}|{key}".encode("utf-8")).hexdigest()[:12]
    record = {
        "id": rid, "plantilla": plantilla, "tipo": item["tipo"], "criterio": item.get("criterio"),
        "clase": item.get("clase"), "firma": item.get("firma"),
        "detalle": anonimizar(item.get("detalle", ""), nombres)[:240],
        "parche": patch, "modelo": modelo, "fecha": fecha or date.today().isoformat(), "corrida": corrida,
        "versiones": versiones, "verificado": True, "origen": origen,
    }
    blob = json.dumps(record, ensure_ascii=False)
    found = marcas.find(blob)
    if found:
        return None, f"el filtro de marcas encontró {', '.join(found)}"
    looks = diseno.parecidos_agregados(plantilla, None, "", patch["texto"], codigo=True) if plantilla else []
    if looks:
        return None, f"parecido con un clásico ({diseno.palabras(looks)})"
    return record, ""


def guardar(record: dict, ruta: Path | None = None) -> bool:
    """Agrega el registro a la biblioteca. No repite uno con el mismo id o el mismo parche para lo mismo."""
    path = Path(ruta or RUTA)
    with _LOCK:
        for r in cargar(path):
            if r["id"] == record["id"] or (r.get("plantilla") == record.get("plantilla") and r["tipo"] == record["tipo"]
                                           and (r.get("criterio"), r.get("firma")) == (record.get("criterio"), record.get("firma"))
                                           and r["parche"].get("texto") == record["parche"].get("texto")):
                return False
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return True


# ── ofrecerlos ───────────────────────────────────────────────────────
def _tiers(item: dict, plantilla: str | None, regs: list[dict]) -> list[list[dict]]:
    same_kind = [r for r in regs if r["tipo"] == item["tipo"]]
    field = "criterio" if item["tipo"] == "criterio" else "firma"
    t1 = [r for r in same_kind if plantilla and r.get("plantilla") == plantilla and r.get(field) == item.get(field)]
    t2 = [r for r in same_kind if r not in t1 and r.get(field) == item.get(field)]
    t3 = [r for r in same_kind if r not in t1 and r not in t2 and r.get("clase") == item.get("clase")]
    newest = lambda rs: sorted(rs, key=lambda r: (r.get("fecha") or "", r.get("corrida") or ""), reverse=True)  # noqa: E731
    return [newest(t1), newest(t2), newest(t3)]


NIVEL = {0: "misma plantilla y {cual}", 1: "{cual} igual, en otra plantilla", 2: "mismo tipo de {tipo}"}


def mostrar(record: dict) -> str:
    """El parche como diff corto (los de buscar y reemplazar también, para que no se copien como parches)."""
    p = record["parche"]
    if p.get("formato") == "buscar_reemplazar":
        lines = []
        for m in re.finditer(r"<<<<<<< BUSCAR\n(.*?)\n=======\n(.*?)\n>>>>>>> REEMPLAZAR", p.get("texto", ""), re.S):
            lines += [l for l in difflib.unified_diff(m.group(1).split("\n"), m.group(2).split("\n"), n=1, lineterm="")][2:]
        text = "\n".join(lines) or p.get("texto", "")
    else:
        text = p.get("texto", "")
    limit = TOPE_UNO * 4
    return text if len(text) <= limit else text[:limit].rsplit("\n", 1)[0] + "\n… (recortado)"


def sugerir(plantilla: str | None, fallas_: dict[str, dict], *, excluir: str | None = None, registros: list[dict] | None = None,
            maximo: int = MAXIMO, tope: int = TOPE_BLOQUE) -> list[dict]:
    """Hasta `maximo` arreglos para lo que falló, en orden: misma plantilla y mismo criterio (o firma); mismo criterio
    o firma en otra plantilla; mismo tipo de criterio o clase de error. Va uno por falla en cada nivel antes de
    repetir una falla. Devuelve [{"para", "nivel", "registro", "texto", "tokens"}]."""
    regs = [r for r in (registros if registros is not None else cargar()) if r.get("verificado") and r.get("corrida") != excluir]
    if not regs or not fallas_:
        return []
    tiers = {key: _tiers(item, plantilla, regs) for key, item in fallas_.items()}
    out, used, tokens = [], set(), 0
    for level in range(3):
        rank = 0
        while len(out) < maximo:
            added = False
            for key in fallas_:
                candidates = [r for r in tiers[key][level] if r["id"] not in used]
                if len(candidates) <= 0 or rank >= 1 and not candidates:
                    continue
                r = candidates[0]
                text = mostrar(r)
                cost = estimate_tokens(text) + 30
                used.add(r["id"])
                if tokens + cost > tope:
                    continue
                out.append({"para": key, "nivel": level, "registro": r, "texto": text, "tokens": cost})
                tokens += cost
                added = True
                if len(out) >= maximo:
                    break
            rank += 1
            if not added:
                break
    return out


def bloque(sugerencias: list[dict]) -> str:
    """El texto para el developer."""
    if not sugerencias:
        return ""
    parts = []
    for i, s in enumerate(sugerencias, 1):
        r = s["registro"]
        what = f"[{r['criterio']}]" if r["tipo"] == "criterio" else f"«{r.get('firma')}»"
        cual = "criterio" if r["tipo"] == "criterio" else "error"
        level = NIVEL[s["nivel"]].format(cual="mismo " + cual if s["nivel"] == 0 else cual, tipo=cual)
        where = r.get("plantilla") or "otra corrida"
        parts.append(f"{i}. Para {what} en {where} ({level}; arreglado en la versión {r['versiones'][-1]} de otra corrida):\n"
                     f"```diff\n{s['texto']}\n```")
    return ("\n\nARREGLOS QUE FUNCIONARON ANTES (biblioteca de arreglos verificados: en otra corrida, el mismo fallo pasó "
            "en la versión siguiente con este cambio). Son de otro código: úsalos como pista y adapta los nombres al tuyo; "
            "no los copies como bloques de BUSCAR.\n" + "\n".join(parts) + "\n")


def tamano(ruta: Path | None = None) -> int:
    return len(cargar(ruta))
