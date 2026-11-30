"""Esqueletos que crecen con la experiencia (config/unit.json → proponer_mejoras_esqueletos, apagado por defecto).

Después de cada corrida **aprobada** que partió de un esqueleto (base «esqueleto»), se calcula el diff entre
`game_v0.html` (el esqueleto con los números de las opciones) y la versión final, **fuera de las zonas ADAPTA** (lo de
las zonas ADAPTA es propio de ese juego: tema, textos, historia, colores y arte). Cada cambio que queda se guarda en
`runs/<id>/mejoras_esqueleto.json` con una huella (las líneas que quita y las que agrega, sin espacios de sobra).

Si la misma huella aparece en 3 o más corridas aprobadas de la misma plantilla, hechas con modelos distintos, se
escribe una propuesta en `config/esqueletos/propuestas/<tipo>-<fecha>.md` para que la revise una persona. **Nunca
cambia el esqueleto sola**: la propuesta dice cómo aplicarla y probarla (`pruebas/probar_esqueletos.py`).

No cuentan como mejora:
- los cambios dentro de las zonas «═══ ADAPTA · … ═══»;
- los que solo cambian textos que ve el jugador o nombres (iguales después de anonimizarlos, como en la biblioteca de
  arreglos: el `<title>`, los textos del HUD…);
- los que traen una marca (config/marcas.json).
En la propuesta, las líneas van anonimizadas (textos visibles → «texto»).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path

from . import config, marcas
from .unit import arreglos

ZONE_RE = re.compile(r"═══ (.+?) ═══")
PROPUESTAS = config.ROOT / "config" / "esqueletos" / "propuestas"
ARCHIVO = "mejoras_esqueleto.json"
MINIMO = 3          # corridas aprobadas, con modelos distintos, para proponer un cambio
MAX_LINEAS = 40     # líneas de un cambio que se muestran en la propuesta


def zones(code: str) -> list[str]:
    """La zona de cada línea: el título del último «═══ … ═══» que la precede («» antes del primero)."""
    out, current = [], ""
    for line in code.splitlines():
        m = ZONE_RE.search(line)
        if m:
            current = m.group(1).strip()
        out.append(current)
    return out


def _norm(lines: list[str]) -> list[str]:
    return [" ".join(x.split()) for x in lines if x.strip()]


def huella(quita: list[str], agrega: list[str]) -> str:
    raw = json.dumps([_norm(quita), _norm(agrega)], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def cambios(v0: str, final: str) -> list[dict]:
    """Los cambios entre el esqueleto y la versión final que están fuera de las zonas ADAPTA y no son solo textos."""
    a, b = v0.splitlines(), final.splitlines()
    where = zones(v0)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        zone = where[i1] if i1 < i2 else where[max(0, i1 - 1)] if where else ""
        if zone.startswith("ADAPTA"):
            continue
        quita, agrega = a[i1:i2], b[j1:j2]
        if not _norm(quita) and not _norm(agrega):
            continue
        if arreglos.anonimizar("\n".join(_norm(quita))) == arreglos.anonimizar("\n".join(_norm(agrega))):
            continue  # solo cambian textos que ve el jugador o nombres: es adaptación, no mejora
        if marcas.find("\n".join(agrega)):
            continue
        out.append({"zona": zone or "cabecera", "linea": i1 + 1, "quita": quita, "agrega": agrega,
                    "huella": huella(quita, agrega)})
    return out


def registrar(folder: Path, *, plantilla: str, modelo: str, corrida: str, v0: str, final: str) -> dict:
    """Guarda en runs/<id>/mejoras_esqueleto.json los cambios fuera de las zonas ADAPTA de una corrida aprobada."""
    record = {"plantilla": plantilla, "modelo": modelo, "corrida": corrida,
              "fecha": datetime.now().isoformat(timespec="seconds"), "cambios": cambios(v0, final)}
    (folder / ARCHIVO).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def _propuestas_hechas(carpeta: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in carpeta.glob("*.md")) if carpeta.is_dir() else ""


def proponer(plantilla: str, *, runs: Path | None = None, carpeta: Path | None = None,
             minimo: int = MINIMO, hoy: date | None = None) -> list[Path]:
    """Busca en runs/ los cambios de esa plantilla que se repiten en `minimo` corridas aprobadas con modelos distintos
    y, si todavía no están propuestos, escribe una propuesta (Markdown) para que la revise una persona."""
    runs = runs or config.RUNS_DIR
    carpeta = carpeta or PROPUESTAS
    seen: dict[str, dict] = {}
    for f in sorted(runs.glob(f"*/{ARCHIVO}")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if rec.get("plantilla") != plantilla:
            continue
        for c in rec.get("cambios") or []:
            item = seen.setdefault(c["huella"], {"cambio": c, "corridas": {}})
            item["corridas"][rec.get("corrida")] = rec.get("modelo")
    done = _propuestas_hechas(carpeta)
    nuevos = [x for h, x in seen.items()
              if len(set(x["corridas"].values())) >= minimo and f"`{h}`" not in done]
    if not nuevos:
        return []
    carpeta.mkdir(parents=True, exist_ok=True)
    day = (hoy or date.today()).isoformat()
    path = carpeta / f"{plantilla}-{day}.md"
    n = 2
    while path.exists():
        path = carpeta / f"{plantilla}-{day}-{n}.md"
        n += 1
    path.write_text(_texto(plantilla, day, nuevos), encoding="utf-8")
    return [path]


def _texto(plantilla: str, day: str, items: list[dict]) -> str:
    lines = [f"# Propuesta de mejora del esqueleto «{plantilla}» ({day})", "",
             "La escribió la unidad (config/unit.json → `proponer_mejoras_esqueletos`). **No se aplicó**: la revisa una "
             f"persona. Cada cambio se repitió, fuera de las zonas ADAPTA, en {MINIMO} o más corridas aprobadas que "
             "partieron del esqueleto, con modelos distintos.", ""]
    for x in items:
        c = x["cambio"]
        lines += [f"## Cambio `{c['huella']}` · zona «{c['zona']}» (cerca de la línea {c['linea']} del esqueleto lleno)", "",
                  f"Corridas ({len(x['corridas'])}, {len(set(x['corridas'].values()))} modelos):"]
        lines += [f"- `{run}` · {model}" for run, model in sorted(x["corridas"].items())]
        diff = ([f"- {arreglos.anonimizar(line)}" for line in c["quita"][:MAX_LINEAS]]
                + [f"+ {arreglos.anonimizar(line)}" for line in c["agrega"][:MAX_LINEAS]])
        lines += ["", "```diff", *diff, "```", ""]
    lines += ["## Cómo aplicarla", "",
              f"1. Editar a mano `config/esqueletos/{plantilla}.html`. Ojo: los números de las opciones van como espacios "
              "`{…}` (app/esqueletos.py), y las líneas de arriba vienen del esqueleto ya lleno.",
              f"2. Probarlo: `python -m pruebas.probar_esqueletos --plantillas {plantilla} --todas-las-opciones`.",
              "3. Un commit por esqueleto. Si no conviene, no lo apliques y deja este archivo (puedes anotar arriba que "
              "se descartó): mientras exista, estas huellas no se vuelven a proponer.", ""]
    return "\n".join(lines)
