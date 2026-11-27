"""Diseño visual de «Crea un clásico» (config/diseno.json).

El editor de diseño de la interfaz (web/diseno.js) arma la sección Estilo del prompt a partir de
ajustes de alto nivel: una época arcade, una paleta de 7 colores con papeles fijos y opciones de
dibujo, fondo, pantalla, efectos, HUD y letras. Aquí se lee y se valida ese archivo: lo que está mal
escrito se corrige o se omite con un aviso, como en clasicos.py. Las `referencias` (juegos reales de
cada época) son documentación y no salen por la API, porque llevan marcas.

También se calculan aquí los «parecidos» de cada corrida (`parecidos`): combinaciones de época,
colores o texto que acercan el juego a un clásico concreto. La interfaz los muestra, pero el
servidor los vuelve a calcular con lo que de verdad se envía, para el reviewer y la galería.
"""
from __future__ import annotations

import colorsys
import re

from . import clasicos, config, marcas

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,30}$")
ROLES = ("fondo", "escenario", "jugador", "enemigo", "premio", "acento", "hud")
OPTIONS = ("dibujo", "pixel", "fondo", "pantalla", "efectos", "hud", "letras")
# Clases de color que pueden usar los «parecidos» (web/diseno.js → colorClass).
COLOR_CLASSES = {"negro", "blanco", "gris", "rojo", "naranja", "amarillo", "verde", "cian", "azul", "violeta", "rosa"}
GENERIC_TIPO = {
    "id": "",
    "epoca": "8bit",
    "epocas_historicas": [],
    "lienzo": [640, 480],
    "paleta": "gabinete",
    "fondo": "liso",
    "hud": "marquesina",
    "efectos": "clasico",
    "roles": {},
    "variantes": {},
    "celofan": [[0, 0.15, "enemigo"], [0.8, 1, "jugador"]],
    "reglas": [],
    "parecidos": [],
}


def _texts(value) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(x) for x in value if str(x).strip()] if isinstance(value, list) else []


def _help(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {k: str(raw.get(k) or "") for k in ("que", "impacto", "ojo")}


def _options(data: dict, warnings: list[str]) -> list[dict]:
    out = []
    for i, raw in enumerate(data.get("opciones") or []):
        oid = str((raw or {}).get("id") or "") if isinstance(raw, dict) else ""
        if oid not in OPTIONS:
            warnings.append(f"opciones[{i}]: «{oid}» no es una opción conocida ({', '.join(OPTIONS)}), se omite")
            continue
        values = []
        for v in raw.get("valores") or []:
            vid = str((v or {}).get("id") or "") if isinstance(v, dict) else ""
            if not ID_RE.match(vid):
                warnings.append(f"opciones.{oid}: un valor sin id válido, se omite")
                continue
            values.append({"id": vid, "nombre": str(v.get("nombre") or vid), "texto": str(v.get("texto") or "")})
        if not values:
            warnings.append(f"opciones.{oid}: no tiene valores, se omite")
            continue
        out.append({"id": oid, "etiqueta": str(raw.get("etiqueta") or oid), "ayuda": _help(raw.get("ayuda")),
                    "valores": values})
    missing = [o for o in OPTIONS if o not in {x["id"] for x in out}]
    if missing:
        warnings.append(f"opciones: faltan {', '.join(missing)}")
    return out


def _palettes(data: dict, warnings: list[str]) -> list[dict]:
    out, seen = [], set()
    for i, raw in enumerate(data.get("paletas") or []):
        if not isinstance(raw, dict):
            continue
        pid = str(raw.get("id") or "")
        if not ID_RE.match(pid) or pid in seen:
            warnings.append(f"paletas[{i}]: id inválido o repetido, se omite")
            continue
        colors = raw.get("colores") if isinstance(raw.get("colores"), dict) else {}
        bad = [r for r in ROLES if not HEX_RE.match(str(colors.get(r) or ""))]
        if bad:
            warnings.append(f"paletas.{pid}: falta un color #rrggbb para {', '.join(bad)}, se omite")
            continue
        seen.add(pid)
        out.append({"id": pid, "nombre": str(raw.get("nombre") or pid), "tipo": str(raw.get("tipo") or ""),
                    "colores": {r: str(colors[r]).lower() for r in ROLES}})
    return out


def _epochs(data: dict, values: dict[str, set[str]], palettes: set[str], warnings: list[str]) -> list[dict]:
    out, seen = [], set()
    for i, raw in enumerate(data.get("epocas") or []):
        if not isinstance(raw, dict):
            continue
        eid = str(raw.get("id") or "")
        if not ID_RE.match(eid) or eid in seen:
            warnings.append(f"epocas[{i}]: id inválido o repetido, se omite")
            continue
        where = f"epocas.{eid}"
        dibujos = [d for d in _texts(raw.get("dibujos")) if d in values["dibujo"]] or sorted(values["dibujo"])[:1]
        fondos = [f for f in _texts(raw.get("fondos")) if f in values["fondo"]] or ["liso"]
        raw_def = raw.get("por_defecto") if isinstance(raw.get("por_defecto"), dict) else {}
        defaults = {
            "dibujo": raw_def.get("dibujo") if raw_def.get("dibujo") in dibujos else dibujos[0],
            "pixel": int(raw_def.get("pixel") or 3) if str(raw_def.get("pixel") or 3) in values["pixel"] else 3,
            "pantalla": raw_def.get("pantalla") if raw_def.get("pantalla") in values["pantalla"] else "limpia",
            "letras": raw_def.get("letras") if raw_def.get("letras") in values["letras"] else "arcade",
            "paleta": raw_def.get("paleta") if raw_def.get("paleta") in palettes else None,
            "fondo": raw_def.get("fondo") if raw_def.get("fondo") in fondos else None,
        }
        if raw_def.get("paleta") and defaults["paleta"] is None:
            warnings.append(f"{where}: la paleta «{raw_def['paleta']}» no existe; se usa la del tipo")
        seen.add(eid)
        out.append({
            "id": eid,
            "nombre": str(raw.get("nombre") or eid),
            "decada": str(raw.get("decada") or ""),
            "resumen": str(raw.get("resumen") or ""),
            "reglas": _texts(raw.get("reglas")),
            "texto": str(raw.get("texto") or ""),
            "dibujos": dibujos,
            "fondos": fondos,
            "por_defecto": defaults,
        })
    return out


def _tipo(raw: dict, epochs: dict[str, dict], palettes: dict[str, dict], values: dict[str, set[str]],
          warnings: list[str]) -> dict | None:
    tid = str(raw.get("id") or "")
    if not ID_RE.match(tid):
        warnings.append("tipos: un tipo sin id válido, se omite")
        return None
    where = f"tipos.{tid}"
    t = {**GENERIC_TIPO, "id": tid}
    epoca = raw.get("epoca")
    if epoca in epochs:
        t["epoca"] = epoca
    else:
        warnings.append(f"{where}: la época «{epoca}» no existe; se usa {t['epoca']}")
    t["epocas_historicas"] = [e for e in _texts(raw.get("epocas_historicas")) if e in epochs]
    lienzo = raw.get("lienzo")
    if (isinstance(lienzo, list) and len(lienzo) == 2 and all(isinstance(n, int) and 120 <= n <= 1600 for n in lienzo)):
        t["lienzo"] = lienzo
    elif lienzo is not None:
        warnings.append(f"{where}: lienzo debe ser [ancho, alto] entre 120 y 1600 px")
    if raw.get("paleta") in palettes:
        t["paleta"] = raw["paleta"]
    else:
        warnings.append(f"{where}: la paleta «{raw.get('paleta')}» no existe; se usa {t['paleta']}")
    for key in ("fondo", "hud", "efectos"):
        if raw.get(key) in values[key]:
            t[key] = raw[key]
        elif key in raw:
            warnings.append(f"{where}: {key} «{raw[key]}» no existe; se usa {t[key]}")
    allowed = epochs[t["epoca"]]["fondos"]
    if t["fondo"] not in allowed:
        warnings.append(f"{where}: el fondo «{t['fondo']}» no va con la época {t['epoca']}; se usa {allowed[0]}")
        t["fondo"] = allowed[0]
    roles = raw.get("roles") if isinstance(raw.get("roles"), dict) else {}
    t["roles"] = {r: str(v) for r, v in roles.items() if r in ROLES and str(v).strip()}
    variants = {}
    for role, v in (raw.get("variantes") or {}).items() if isinstance(raw.get("variantes"), dict) else []:
        try:
            n, step = int(v.get("n")), float(v.get("paso"))
        except (AttributeError, TypeError, ValueError):
            n, step = 0, 0
        if role in ROLES and 1 <= n <= 8:
            variants[role] = {"n": n, "paso": step, "nota": str(v.get("nota") or "")}
        else:
            warnings.append(f"{where}: variantes.{role} necesita n (1 a 8) y paso en grados")
    t["variantes"] = variants
    if "celofan" in raw:
        bands = []
        for band in raw.get("celofan") or []:
            ok = (isinstance(band, list) and len(band) == 3 and all(isinstance(x, (int, float)) for x in band[:2])
                  and 0 <= band[0] < band[1] <= 1 and band[2] in ROLES)
            if ok:
                bands.append([float(band[0]), float(band[1]), band[2]])
            else:
                warnings.append(f"{where}: celofan espera [desde, hasta, papel] con 0 ≤ desde < hasta ≤ 1")
        t["celofan"] = bands or GENERIC_TIPO["celofan"]
    t["reglas"] = _texts(raw.get("reglas"))
    parecidos = []
    for p in raw.get("parecidos") or []:
        if not isinstance(p, dict) or not str(p.get("nota") or "").strip():
            continue
        cond = {"nota": str(p["nota"]), "bloquea": p.get("bloquea") is not False}
        if p.get("epoca") in epochs:
            cond["epoca"] = p["epoca"]
        elif "epoca" in p:
            warnings.append(f"{where}: parecidos con la época «{p['epoca']}», que no existe")
        if isinstance(p.get("colores"), dict):
            colors = {r: c for r, c in p["colores"].items() if r in ROLES and c in COLOR_CLASSES}
            if len(colors) != len(p["colores"]):
                warnings.append(f"{where}: parecidos con colores desconocidos ({', '.join(sorted(COLOR_CLASSES))})")
            if colors:
                cond["colores"] = colors
        groups = _word_groups(p.get("texto"))
        if groups:
            cond["texto"] = groups
        elif "texto" in p:
            warnings.append(f"{where}: parecidos.texto espera palabras o grupos de palabras")
        if any(k in cond for k in ("epoca", "colores", "texto")):
            parecidos.append(cond)
    t["parecidos"] = parecidos
    return t


def _word_groups(value) -> list[list[str]]:
    """`texto` de un parecido: una lista de palabras (basta una) o una lista de grupos (hace falta
    una de cada grupo). Se guardan normalizadas como en config/marcas.json."""
    if not isinstance(value, list) or not value:
        return []
    groups = value if all(isinstance(g, list) for g in value) else [value]
    out = []
    for group in groups:
        words = sorted({marcas.normalize(str(w)) for w in group if marcas.normalize(str(w))}, key=len, reverse=True)
        if words:
            out.append(words)
    return out if len(out) == len(groups) else []


def load() -> tuple[dict, list[str]]:
    """Devuelve (diseño normalizado para la interfaz, avisos)."""
    try:
        data = config.load_json("diseno.json")
    except (OSError, ValueError) as exc:
        return {}, [f"no se pudo leer config/diseno.json: {exc}"]
    warnings: list[str] = []
    options = _options(data, warnings)
    values = {o: set() for o in OPTIONS} | {o["id"]: {v["id"] for v in o["valores"]} for o in options}
    if not all(values[o] for o in OPTIONS):
        return {}, warnings + ["config/diseno.json: faltan opciones, el diseño visual queda apagado"]
    palettes = _palettes(data, warnings)
    by_palette = {p["id"]: p for p in palettes}
    epochs = _epochs(data, values, set(by_palette), warnings)
    by_epoch = {e["id"]: e for e in epochs}
    if not epochs or "8bit" not in by_epoch or "gabinete" not in by_palette:
        return {}, warnings + ["config/diseno.json: hacen falta la época 8bit y la paleta gabinete (son el respaldo)"]
    try:
        catalog = {t["id"] for t in config.load_json("clasicos.json").get("tipos") or [] if isinstance(t, dict)}
    except (OSError, ValueError):
        catalog = set()
    tipos = {}
    for raw in data.get("tipos") or []:
        if not isinstance(raw, dict):
            continue
        t = _tipo(raw, by_epoch, by_palette, values, warnings)
        if not t:
            continue
        if catalog and t["id"] not in catalog:
            warnings.append(f"tipos.{t['id']}: no está en config/clasicos.json, se omite")
            continue
        tipos[t["id"]] = t
    roles = [{"id": r["id"], "etiqueta": str(r.get("etiqueta") or r["id"])}
             for r in data.get("roles") or [] if isinstance(r, dict) and r.get("id") in ROLES]
    if [r["id"] for r in roles] != list(ROLES):
        roles = [{"id": r, "etiqueta": r} for r in ROLES]
    checks = data.get("chequeos") if isinstance(data.get("chequeos"), dict) else {}
    ayudas = data.get("ayudas") if isinstance(data.get("ayudas"), dict) else {}
    return {
        "roles": roles,
        "epocas": epochs,
        "paletas": palettes,
        "opciones": options,
        "ayudas": {k: _help(ayudas.get(k)) for k in ("epoca", "paleta")},
        "reglas_generales": _texts(data.get("reglas_generales")),
        "texto_reglas_generales": str(data.get("texto_reglas_generales") or ""),
        "chequeos": {
            "contraste_figura": float(checks.get("contraste_figura") or 3),
            "contraste_texto": float(checks.get("contraste_texto") or 4.5),
            "distancia_jugador": float(checks.get("distancia_jugador") or 70),
            "distancia_daltonismo": float(checks.get("distancia_daltonismo") or 60),
        },
        "tipos": tipos,
        "generico": GENERIC_TIPO,
    }, warnings


def normalize_choice(choice: dict | None) -> dict | None:
    """El diseño que manda la interfaz con la corrida, para guardarlo en request.json.

    Solo se queda con ids conocidos y colores #rrggbb; si no hay época válida, devuelve None.
    """
    if not isinstance(choice, dict):
        return None
    data, _ = load()
    if not data:
        return None
    epochs = {e["id"] for e in data["epocas"]}
    values = {o["id"]: {v["id"] for v in o["valores"]} for o in data["opciones"]}
    if choice.get("epoca") not in epochs:
        return None
    out = {"epoca": choice["epoca"]}
    palettes = {p["id"] for p in data["paletas"]}
    out["paleta"] = choice.get("paleta") if choice.get("paleta") in palettes else "propia"
    for key in OPTIONS:
        value = str(choice.get(key) or "")
        if value in values.get(key, ()):
            out[key] = value
    colors = choice.get("colores") if isinstance(choice.get("colores"), dict) else {}
    out["colores"] = {r: str(colors[r]).lower() for r in ROLES if HEX_RE.match(str(colors.get(r) or ""))}
    return out


def color_class(hex_color: str) -> str:
    """Familia de un color, con los mismos cortes que web/diseno.js → colorClass."""
    n = int(hex_color[1:7], 16)
    r, g, b = ((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255
    h, light, s = colorsys.rgb_to_hls(r, g, b)
    h *= 360
    if light < 0.1:
        return "negro"
    if light > 0.92:
        return "blanco"
    if s < 0.18:
        return "gris"
    for limit, name in ((15, "rojo"), (40, "naranja"), (70, "amarillo"), (165, "verde"), (195, "cian"),
                        (255, "azul"), (290, "violeta"), (345, "rosa")):
        if h < limit:
            return name
    return "rojo"


def user_text(prompt: str, skip_estilo: bool) -> str:
    """Lo que escribió el usuario. Sin la sección Estilo cuando la armó el editor de diseño: trae
    reglas propias que nombran justo lo que hay que evitar, como «nada de fantasmas»."""
    sections, _ = clasicos.load_sections()
    if not sections or not skip_estilo:
        return prompt
    values = clasicos.from_text(prompt, sections)
    parts = []
    for sid, value in values.items():
        if sid != "estilo":
            parts += value if isinstance(value, list) else [value]
    return "\n".join(parts)


def parecidos(tipo_id: str | None, design: dict | None, prompt: str) -> list[dict]:
    """Parecidos con un clásico concreto (config/diseno.json → tipos[].parecidos) que siguen activos.

    Un parecido se cumple si se cumplen todas sus condiciones: la época y las familias de color miran
    el diseño (sin diseño no se cumplen); `texto` mira lo que escribió el usuario. Los que tienen
    `bloquea` dejan el juego para jugar en privado: no se publica en la galería. `design` solo llega
    cuando la sección Estilo es la que armó el editor (web/diseno.js → choice).
    """
    data, _ = load()
    tipo = (data.get("tipos") or {}).get(tipo_id or "")
    if not tipo:
        return []
    haystack = f" {marcas.normalize(user_text(prompt, skip_estilo=bool(design)))} "
    colors = (design or {}).get("colores") or {}
    out = []
    for rule in tipo["parecidos"]:
        if ("epoca" in rule or "colores" in rule) and not design:
            continue
        if "epoca" in rule and design.get("epoca") != rule["epoca"]:
            continue
        if "colores" in rule:
            if design.get("epoca") == "mono" or not all(
                    HEX_RE.match(colors.get(r) or "") and color_class(colors[r]) == cls
                    for r, cls in rule["colores"].items()):
                continue
        if "texto" in rule and not all(any(f" {w} " in haystack for w in group) for group in rule["texto"]):
            continue
        out.append({"nota": rule["nota"], "bloquea": rule["bloquea"],
                    "origen": "diseño" if ("epoca" in rule or "colores" in rule) else "texto"})
    return out
