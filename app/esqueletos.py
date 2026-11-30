"""Esqueletos de código por plantilla (config/esqueletos/<tipo>.html): la «skill de plantillas» de OpenGame.

Cada plantilla de «Crea un clásico» tiene un juego mínimo que ya funciona, en un solo HTML: bucle de paso fijo con
acumulador, teclado y táctil, pantallas de inicio, juego y fin, HUD, `advanceTime`, `render_game_to_text` con el
estado que piden los criterios, `window.__pruebas` con sus funciones de prueba y la mecánica central en su forma
mínima. Con el interruptor `base: esqueleto` del método (config/metodos.json), el developer lo recibe con los
números de las opciones ya puestos y lo adapta con parches desde la primera vuelta.

El esqueleto trae espacios `{nombre}` que se llenan aquí:
- los parámetros de la plantilla (`{vidas}`, `{vel_chispa}`…), como números de JavaScript (con punto decimal);
- las palabras del tema (`{chispa}`, `{paneles}`…), `{controles}` y `{titulo}` (el nombre del tema), dentro de
  cadenas entre comillas simples: se escapan;
- los 7 colores del editor de diseño (`{color_fondo}`… `{color_hud}`): los que eligió el usuario o, si no abrió el
  editor, la paleta de fábrica de la plantilla (config/diseno.json).

Las zonas que adapta el developer van marcadas con «═══ ADAPTA · … ═══»: tema y nombres, textos, historia del lore,
colores y arte. `python -m pruebas.probar_esqueletos` comprueba que cada esqueleto, con Normal + Clásico, el tema por
defecto y el diseño de fábrica, cumple al menos el 80 % de los criterios automáticos de su plantilla, sin errores de
consola, que pasa `node --check` y los filtros de marcas y parecidos.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import clasicos, config, diseno

DIR = config.ROOT / "config" / "esqueletos"
ZONE_RE = re.compile(r"═══ ADAPTA · ([^═]+?) ═══")
COLOR_KEYS = tuple(f"color_{r}" for r in diseno.ROLES)
# Un `${nombre}` dentro de una cadena de plantilla de JavaScript se confundiría con un espacio para llenar.
TEMPLATE_LITERAL_RE = re.compile(r"\$\{[a-z_][a-z0-9_]*\}")


def path(tipo_id: str | None) -> Path | None:
    if not tipo_id or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", tipo_id):
        return None
    return DIR / f"{tipo_id}.html"


def exists(tipo_id: str | None) -> bool:
    p = path(tipo_id)
    return bool(p and p.is_file())


def raw(tipo_id: str | None) -> str | None:
    p = path(tipo_id)
    return p.read_text(encoding="utf-8") if p and p.is_file() else None


def available() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.html")) if DIR.is_dir() else []


def js_string(text: str) -> str:
    """El texto listo para ir entre comillas simples en JavaScript."""
    return (str(text).replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ").replace("\r", " ")
            .replace("</", "<\\/"))


def js_number(value: float, decimals: int) -> str:
    """Un número de JavaScript, con punto decimal y sin ceros de más: 4.5, 300, 0.9."""
    return clasicos.fmt_number(value, decimals).replace(",", ".")


def factory_design(tipo_id: str | None) -> dict:
    """El diseño de fábrica de la plantilla: su época y su paleta (config/diseno.json), como lo manda el editor."""
    data, _ = diseno.load()
    tipo = (data.get("tipos") or {}).get(tipo_id or "") or data.get("generico") or {}
    palettes = {p["id"]: p for p in data.get("paletas") or []}
    palette = palettes.get(tipo.get("paleta")) or palettes.get("gabinete") or {"id": "gabinete", "colores": {}}
    return {"epoca": tipo.get("epoca") or "8bit", "paleta": palette["id"], "colores": dict(palette.get("colores") or {})}


def colors(tipo_id: str | None, design: dict | None) -> dict[str, str]:
    """Los 7 colores: los del diseño elegido si están todos; si no, los de fábrica de la plantilla."""
    chosen = (design or {}).get("colores") or {}
    base = factory_design(tipo_id)["colores"]
    out = {}
    for role in diseno.ROLES:
        value = chosen.get(role) if diseno.HEX_RE.match(str(chosen.get(role) or "")) else base.get(role)
        out[role] = str(value or "#888888").lower()
    return out


def values(tipo: dict, opts: dict, design: dict | None = None) -> dict[str, str]:
    """El valor de cada espacio del esqueleto con las opciones elegidas."""
    options = tipo.get("opciones") or {}
    out = {k: js_string(v) for k, v in clasicos.option_values(options, opts).items()}
    level = opts.get("dificultad") if opts.get("dificultad") in clasicos.LEVELS else "normal"
    pace = opts.get("ritmo") if opts.get("ritmo") in clasicos.PACES else "clasico"
    for p in options.get("parametros") or []:
        out[p["id"]] = js_number(p["dificultad"][level] * (p.get("ritmo") or {}).get(pace, 1), p["decimales"])
    themes = options.get("temas") or []
    theme = next((t for t in themes if t["id"] == opts.get("tema")), None)
    out["titulo"] = js_string(theme["nombre"] if theme else tipo.get("nombre") or "Juego")
    for role, value in colors(tipo.get("id"), design).items():
        out[f"color_{role}"] = value
    return out


def render(tipo: dict, opts: dict | None = None, design: dict | None = None) -> str | None:
    """El esqueleto de la plantilla con los espacios llenos, o None si la plantilla no tiene esqueleto."""
    text = raw(tipo.get("id"))
    if text is None:
        return None
    opts = opts if isinstance(opts, dict) else clasicos.default_options(tipo.get("opciones") or {})
    filled = values(tipo, opts, design)
    for _ in range(3):                                  # los controles traen palabras del tema: {chispa}
        new = clasicos.PLACEHOLDER_RE.sub(lambda m: filled.get(m.group(1), m.group(0)), text)
        if new == text:
            break
        text = new
    return text


def placeholders(text: str) -> list[str]:
    return sorted(set(clasicos.PLACEHOLDER_RE.findall(text or "")))


def expected_placeholders(tipo: dict) -> set[str]:
    """Los espacios que el esqueleto puede usar: parámetros, palabras del tema, controles, título y colores."""
    options = tipo.get("opciones") or {}
    names = {p["id"] for p in options.get("parametros") or []}
    for t in options.get("temas") or []:
        names |= set(t["valores"])
    return names | {"controles", "titulo"} | set(COLOR_KEYS)


def zones(text: str) -> list[str]:
    """Las zonas «ADAPTA» del esqueleto, en orden."""
    return [z.strip() for z in ZONE_RE.findall(text or "")]


def problems(tipo: dict) -> list[str]:
    """Lo que está mal escrito en el esqueleto de una plantilla, sin navegador (vacío si está bien)."""
    text = raw(tipo.get("id"))
    if text is None:
        return ["no tiene esqueleto"]
    out = []
    unknown = [p for p in placeholders(text) if p not in expected_placeholders(tipo)]
    if unknown:
        out.append(f"espacios que no llena nadie: {', '.join(unknown)}")
    literal = TEMPLATE_LITERAL_RE.findall(text)
    if literal:
        out.append(f"cadenas de plantilla que parecen espacios: {', '.join(sorted(set(literal)))}")
    missing = [z for z in ("TEMA Y NOMBRES", "TEXTOS QUE VE EL JUGADOR", "HISTORIA DEL LORE", "COLORES", "ARTE")
               if not any(found.startswith(z) for found in zones(text))]
    if missing:
        out.append(f"faltan las zonas ADAPTA: {', '.join(missing)}")
    for hook in ("window.advanceTime", "window.render_game_to_text", "window.__pruebas"):
        if hook not in text:
            out.append(f"no expone {hook}")
    for name in (tipo.get("pruebas") or {}):
        if not re.search(rf"\b{re.escape(name)}\s*\(", text):
            out.append(f"window.__pruebas no trae {name}()")
    return out


def summary(text: str) -> dict:
    """Tamaño del esqueleto, para el panel y las métricas."""
    from .models.base import estimate_tokens
    return {"lineas": text.count("\n") + 1, "caracteres": len(text), "tokens": estimate_tokens(text)}
