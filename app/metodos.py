"""Métodos de desarrollo (config/metodos.json): cómo trabaja la unidad en una corrida.

Cada método es una combinación de 6 interruptores:
- planner: «si» | «no». Con «no», en «Crea un clásico» el spec lo arma el orquestador con la plantilla y sus
  opciones, sin modelo; en «Libertad creativa» el developer escribe primero un plan corto y luego el código, en
  la misma llamada. Un método puede dar un valor por modo: {"libre": "si", "clasico": "no"}.
- jueces: «cada_vuelta» (como hasta hoy: el modelo del tester, el reviewer y los filtros en cada vuelta),
  «al_final» (el reviewer y los filtros juzgan una sola vez, cuando el código ya pasó sus criterios
  automáticos, y su veredicto es el final; con `solo_reviewer`, solo el reviewer) o «ninguno» (aprueba el
  verificador de código). Fuera de «cada_vuelta», el tester es solo el verificador de código: no llama a su modelo.
- retroalimentacion: «completa» (como hasta hoy) o «precisa» (el developer recibe solo lo que falló y la parte
  del código implicada).
- ediciones: «archivo_completo» (como hasta hoy) o «parches» (buscar y reemplazar desde la vuelta 2).
- base: «desde_cero» (como hasta hoy) o «esqueleto»: en «Crea un clásico», el developer parte del esqueleto de la
  plantilla (config/esqueletos/<tipo>.html, app/esqueletos.py) y lo adapta con parches desde la primera vuelta. En
  «Libertad creativa» no hay plantilla: siempre vale «desde_cero».
- biblioteca: «no» o «si»: cuando falla un criterio automático o hay un error de consola, la retroalimentación al
  developer incluye hasta 3 arreglos verificados de otras corridas (config/arreglos.jsonl, app/unit/arreglos.py).

`resolve` devuelve el método de una corrida con los interruptores ya decididos para su modo; eso es lo que
guardan request.json y metrics.json. Las corridas anteriores a los métodos cuentan como «Completo».
"""
from __future__ import annotations

import fnmatch

from . import config

SWITCHES: dict[str, tuple[str, ...]] = {
    "planner": ("si", "no"),
    "jueces": ("cada_vuelta", "al_final", "ninguno"),
    "retroalimentacion": ("completa", "precisa"),
    "ediciones": ("archivo_completo", "parches"),
    "base": ("desde_cero", "esqueleto"),
    "biblioteca": ("no", "si"),
}
DEFAULT_ID = "completo"
CUSTOM_ID = "personalizado"
# El flujo de siempre: lo que vale si falta config/metodos.json o un interruptor.
COMPLETO = {"id": DEFAULT_ID, "nombre": "Completo", "planner": "si", "jueces": "cada_vuelta",
            "retroalimentacion": "completa", "ediciones": "archivo_completo", "base": "desde_cero", "biblioteca": "no",
            "solo_reviewer": False}
SHORT = {
    "planner": {"si": "planner", "no": "sin planner"},
    "jueces": {"cada_vuelta": "jueces en cada vuelta", "al_final": "jueces al final", "ninguno": "sin jueces"},
    "retroalimentacion": {"completa": "retro completa", "precisa": "retro precisa"},
    "ediciones": {"archivo_completo": "archivo completo", "parches": "parches"},
    "base": {"desde_cero": "desde cero", "esqueleto": "esqueleto"},
    "biblioteca": {"no": "sin biblioteca", "si": "biblioteca de arreglos"},
}


def load() -> tuple[dict, list[str]]:
    """config/metodos.json validado: (datos, avisos). Lo mal escrito se omite o vuelve al valor de «Completo»."""
    warnings: list[str] = []
    try:
        raw = config.load_json("metodos.json")
    except (OSError, ValueError) as exc:
        raw = {}
        warnings.append(f"no se pudo leer config/metodos.json: {exc}")
    methods: list[dict] = []
    seen: set[str] = set()
    for i, item in enumerate(raw.get("metodos") or []):
        mid = str((item or {}).get("id") or "").strip() if isinstance(item, dict) else ""
        if not mid or mid in seen:
            warnings.append(f"metodos[{i}]: id vacío o repetido, se omite")
            continue
        seen.add(mid)
        entry = {"id": mid, "nombre": str(item.get("nombre") or mid), "descripcion": str(item.get("descripcion") or ""),
                 "personalizado": bool(item.get("personalizado")) or mid == CUSTOM_ID,
                 "solo_reviewer": bool(item.get("solo_reviewer"))}
        for key, values in SWITCHES.items():
            value = item.get(key, COMPLETO[key])
            if isinstance(value, dict):
                by_mode = {m: value.get(m) for m in ("libre", "clasico")}
                bad = [m for m, v in by_mode.items() if v not in values]
                if bad:
                    warnings.append(f"{mid}.{key}: valor inválido para {', '.join(bad)}; queda «{COMPLETO[key]}»")
                entry[key] = {m: (v if v in values else COMPLETO[key]) for m, v in by_mode.items()}
            elif value in values:
                entry[key] = value
            else:
                warnings.append(f"{mid}.{key}: «{value}» no es un valor válido ({', '.join(values)}); queda «{COMPLETO[key]}»")
                entry[key] = COMPLETO[key]
        methods.append(entry)
    if not any(m["id"] == DEFAULT_ID for m in methods):
        methods.insert(0, {**COMPLETO, "descripcion": "El flujo de hoy.", "personalizado": False})
    if not any(m["personalizado"] for m in methods):
        methods.append({**COMPLETO, "id": CUSTOM_ID, "nombre": "Personalizado",
                        "descripcion": "Tú mueves los 6 interruptores.", "personalizado": True})
    default = str(raw.get("por_defecto") or DEFAULT_ID)
    if default not in {m["id"] for m in methods}:
        warnings.append(f"por_defecto «{default}» no es un método; queda «{DEFAULT_ID}»")
        default = DEFAULT_ID
    switches = {}
    for key, values in SWITCHES.items():
        info = (raw.get("interruptores") or {}).get(key) or {}
        labels = info.get("valores") if isinstance(info.get("valores"), dict) else {}
        switches[key] = {"etiqueta": str(info.get("etiqueta") or key), "ayuda": str(info.get("ayuda") or ""),
                         "valores": {v: str(labels.get(v) or v) for v in values}}
    images = [str(p) for p in ((raw.get("imagenes") or {}).get("modelos") or []) if str(p).strip()]
    return {"por_defecto": default, "metodos": methods, "interruptores": switches, "imagenes": images}, warnings


def get(mid: str | None) -> dict | None:
    return next((m for m in load()[0]["metodos"] if m["id"] == mid), None)


def _pick(value, mode: str):
    return value.get(mode if mode in ("libre", "clasico") else "libre") if isinstance(value, dict) else value


def resolve(raw, mode: str = "libre") -> dict:
    """El método de una corrida con los interruptores ya decididos para su modo. `raw`: el id, o
    {"id": …, y los 6 interruptores si es el personalizado}. Sin método (o uno que no existe): el por defecto. En
    «Libertad creativa», `base` siempre es «desde_cero»."""
    data, _ = load()
    raw = {"id": raw} if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
    base = next((m for m in data["metodos"] if m["id"] == raw.get("id")), None)
    if base is None:
        base = next(m for m in data["metodos"] if m["id"] == data["por_defecto"])
    out = {"id": base["id"], "nombre": base["nombre"]}
    for key, values in SWITCHES.items():
        value = raw.get(key) if base["personalizado"] else None
        out[key] = value if value in values else _pick(base[key], mode)
    if mode != "clasico":
        out["base"] = "desde_cero"  # sin plantilla no hay esqueleto
    solo = raw.get("solo_reviewer") if base["personalizado"] and "solo_reviewer" in raw else base["solo_reviewer"]
    out["solo_reviewer"] = bool(solo) and out["jueces"] == "al_final"
    return out


def of_run(m: dict) -> dict:
    """El método que registra una corrida (metrics.json o request.json); las anteriores, «Completo»."""
    method = m.get("metodo")
    return method if isinstance(method, dict) and method.get("id") else dict(COMPLETO)


def signature(method: dict) -> str:
    """Los interruptores en pocas palabras: «sin planner · jueces al final (solo reviewer) · retro precisa · parches ·
    esqueleto · biblioteca de arreglos». Las corridas anteriores a un interruptor tienen el valor de «Completo»."""
    parts = []
    for key in SWITCHES:
        text = SHORT[key].get(method.get(key) or COMPLETO[key], str(method.get(key)))
        if key == "jueces" and method.get("solo_reviewer"):
            text += " (solo reviewer)"
        parts.append(text)
    return " · ".join(parts)


def key(method: dict) -> str:
    """Cómo se agrupan las corridas: por método; el personalizado, por sus interruptores."""
    if method.get("id") == CUSTOM_ID:
        return f"{CUSTOM_ID} · {signature(method)}"
    return str(method.get("id") or DEFAULT_ID)


def label(method: dict) -> str:
    if method.get("id") == CUSTOM_ID:
        return f"Personalizado ({signature(method)})"
    return str(method.get("nombre") or method.get("id") or "Completo")


def tester_model(method: dict) -> bool:
    """¿El tester llama a su modelo? Solo con jueces en cada vuelta; si no, es solo el verificador de código."""
    return method.get("jueces", "cada_vuelta") == "cada_vuelta"


def gates_judge(method: dict) -> bool:
    """¿Los filtros (agentes extra de tipo gate, como el playtester) juzgan con este método?"""
    jueces = method.get("jueces", "cada_vuelta")
    return jueces == "cada_vuelta" or (jueces == "al_final" and not method.get("solo_reviewer"))


def participates(method: dict, role: str, agent: dict | None = None) -> bool:
    """¿El rol trabaja con este método? El tester siempre (el verificador de código es parte de su panel); los
    agentes de notas también, salvo los que van tras el reviewer cuando no hay jueces."""
    if role == "planner":
        return method.get("planner", "si") == "si"
    if role == "reviewer":
        return method.get("jueces", "cada_vuelta") != "ninguno"
    if agent:
        if agent.get("kind") == "gate":
            return gates_judge(method)
        return not (agent.get("after") == "reviewer" and method.get("jueces") == "ninguno")
    return True


def judges(method: dict, extra: list[dict]) -> list[str]:
    """Los roles que juzgan con un modelo: el tester (su modelo), el reviewer y los filtros."""
    out = ["tester"] if tester_model(method) else []
    if method.get("jueces", "cada_vuelta") != "ninguno":
        out.append("reviewer")
    if gates_judge(method):
        out += [a["id"] for a in extra if a.get("kind") == "gate"]
    return out


def accepts_images(model_id: str) -> bool:
    """¿El modelo («proveedor:modelo») acepta imágenes en el pedido? Según `imagenes.modelos` de config/metodos.json."""
    patterns = load()[0]["imagenes"]
    return any(fnmatch.fnmatchcase(model_id or "", p) for p in patterns)


def public() -> dict:
    """Lo que necesita la interfaz: métodos, interruptores con su ayuda y el por defecto."""
    data, warnings = load()
    return {"por_defecto": data["por_defecto"], "metodos": data["metodos"], "interruptores": data["interruptores"],
            "warnings": warnings}
