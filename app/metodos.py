"""Métodos de desarrollo (config/metodos.json): cómo trabaja la unidad en una corrida.

Cada método es una combinación de 6 interruptores de base y 5 de mejoras opcionales:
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

Mejoras opcionales de la investigación (README → «Mejoras opcionales»), apagadas en todos los métodos salvo
«Investigación completa»:
- cascada: «no» | «si». El developer empieza con un modelo barato (`cascada.modelo_barato` de config/metodos.json, o
  `modelo_barato` en el pedido) y, si tras `cascada.vueltas` vueltas fallan criterios automáticos, escala al modelo
  elegido para el developer.
- versiones_paralelas: «1» | «2» | «3». En la vuelta 1 el developer genera N versiones a la vez, con temperaturas
  distintas; el código las verifica todas y se queda la que cumple más criterios automáticos.
- notas_en_paralelo: «no» | «si». Los agentes de notas que van tras el planner (artista, sonido, dificultad) no
  dependen del código: corren a la vez que el developer de la vuelta 1, no antes.
- veredicto_jueces: «unico» | «una_vuelta_mas». Solo con jueces al final: si el juez no aprueba, el developer recibe
  una vuelta más con lo que dijo, y esa versión se acepta si pasa los criterios del código, sin volver a juzgar.
- criterios_generales: «no» | «si». Solo en «Libertad creativa», donde no hay plantilla: 7 criterios automáticos que
  sirven para cualquier arcade (app/unit/criterios.py → general_criteria), medidos por el código como los de las
  plantillas.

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
    # Mejoras opcionales: en la firma solo aparecen cuando están encendidas.
    "cascada": ("no", "si"),
    "versiones_paralelas": ("1", "2", "3"),
    "notas_en_paralelo": ("no", "si"),
    "veredicto_jueces": ("unico", "una_vuelta_mas"),
    "criterios_generales": ("no", "si"),
}
OPTIONAL = ("cascada", "versiones_paralelas", "notas_en_paralelo", "veredicto_jueces", "criterios_generales")
DEFAULT_ID = "completo"
CUSTOM_ID = "personalizado"
# El flujo de siempre: lo que vale si falta config/metodos.json o un interruptor.
COMPLETO = {"id": DEFAULT_ID, "nombre": "Completo", "planner": "si", "jueces": "cada_vuelta",
            "retroalimentacion": "completa", "ediciones": "archivo_completo", "base": "desde_cero", "biblioteca": "no",
            "cascada": "no", "versiones_paralelas": "1", "notas_en_paralelo": "no", "veredicto_jueces": "unico",
            "criterios_generales": "no", "solo_reviewer": False}
# Valores de las mejoras que no son interruptores (config/metodos.json → cascada, versiones_paralelas).
CASCADA = {"modelo_barato": "groq:openai/gpt-oss-20b", "vueltas": 1}
WEAK_NOTICE = "Este modelo suele aprobar casi todo; para juzgar se recomienda gemini-3.8-flash o superior."
TEMPERATURAS_EXTRA = [0.8, 1.1]
SHORT = {
    "planner": {"si": "planner", "no": "sin planner"},
    "jueces": {"cada_vuelta": "jueces en cada vuelta", "al_final": "jueces al final", "ninguno": "sin jueces"},
    "retroalimentacion": {"completa": "retro completa", "precisa": "retro precisa"},
    "ediciones": {"archivo_completo": "archivo completo", "parches": "parches"},
    "base": {"desde_cero": "desde cero", "esqueleto": "esqueleto"},
    "biblioteca": {"no": "sin biblioteca", "si": "biblioteca de arreglos"},
    "cascada": {"no": "sin cascada", "si": "cascada"},
    "versiones_paralelas": {"1": "1 versión", "2": "2 versiones en paralelo", "3": "3 versiones en paralelo"},
    "notas_en_paralelo": {"no": "notas antes", "si": "notas en paralelo"},
    "veredicto_jueces": {"unico": "veredicto único", "una_vuelta_mas": "una vuelta más tras el juez"},
    "criterios_generales": {"no": "sin criterios generales", "si": "criterios generales"},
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
            value = str(value) if isinstance(value, int) and not isinstance(value, bool) else value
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
    cascade = raw.get("cascada") if isinstance(raw.get("cascada"), dict) else {}
    cheap = str(cascade.get("modelo_barato") or CASCADA["modelo_barato"])
    if ":" not in cheap:
        warnings.append(f"cascada.modelo_barato «{cheap}» no es proveedor:modelo; queda «{CASCADA['modelo_barato']}»")
        cheap = CASCADA["modelo_barato"]
    try:
        rounds = max(1, int(cascade.get("vueltas", CASCADA["vueltas"])))
    except (TypeError, ValueError):
        warnings.append("cascada.vueltas no es un número; queda 1")
        rounds = CASCADA["vueltas"]
    par = raw.get("versiones_paralelas") if isinstance(raw.get("versiones_paralelas"), dict) else {}
    temps = par.get("temperaturas_extra")
    if not (isinstance(temps, list) and len(temps) >= 2 and all(isinstance(t, (int, float)) for t in temps)):
        if temps is not None:
            warnings.append("versiones_paralelas.temperaturas_extra espera 2 números; quedan 0.8 y 1.1")
        temps = TEMPERATURAS_EXTRA
    weak = raw.get("jueces_debiles") if isinstance(raw.get("jueces_debiles"), dict) else {}
    weak = {"modelos": [str(x) for x in weak.get("modelos") or [] if str(x).strip()],
            "aviso": str(weak.get("aviso") or WEAK_NOTICE)}
    return {"por_defecto": default, "metodos": methods, "interruptores": switches, "imagenes": images,
            "jueces_debiles": weak, "cascada": {"modelo_barato": cheap, "vueltas": rounds},
            "versiones_paralelas": {"temperaturas_extra": [float(t) for t in temps[:2]]}}, warnings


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
        value = str(value) if isinstance(value, int) and not isinstance(value, bool) else value
        out[key] = value if value in values else _pick(base[key], mode)
    if mode != "clasico":
        out["base"] = "desde_cero"  # sin plantilla no hay esqueleto
    else:
        out["criterios_generales"] = "no"  # en «Crea un clásico» ya están los criterios de la plantilla
    solo = raw.get("solo_reviewer") if base["personalizado"] and "solo_reviewer" in raw else base["solo_reviewer"]
    out["solo_reviewer"] = bool(solo) and out["jueces"] == "al_final"
    if out["jueces"] != "al_final":
        out["veredicto_jueces"] = "unico"  # una vuelta más tras el juez solo vale con jueces al final
    if out["cascada"] == "si":
        # El modelo barato: el del pedido (con cualquier método) o el de config/metodos.json.
        cheap = str(raw.get("modelo_barato") or "")
        out["modelo_barato"] = cheap if ":" in cheap else data["cascada"]["modelo_barato"]
        out["vueltas_baratas"] = data["cascada"]["vueltas"]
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
        if key in OPTIONAL and (method.get(key) or COMPLETO[key]) == COMPLETO[key]:
            continue  # las mejoras opcionales apagadas no se nombran: la firma de «Completo» sigue igual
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


def weak_judge(model_id: str) -> str:
    """El aviso si el modelo («proveedor:modelo») está entre los jueces débiles de config/metodos.json; si no, ""."""
    weak = load()[0]["jueces_debiles"]
    return weak["aviso"] if any(fnmatch.fnmatchcase(model_id or "", p) for p in weak["modelos"]) else ""


def temperatures(method: dict, base: float | None) -> list[float | None]:
    """Las temperaturas de las versiones paralelas: la primera, la del developer (config/unit.json); las demás, las de
    `versiones_paralelas.temperaturas_extra` (config/metodos.json)."""
    n = int(method.get("versiones_paralelas") or 1)
    return ([base] + load()[0]["versiones_paralelas"]["temperaturas_extra"])[:max(1, n)]


def public() -> dict:
    """Lo que necesita la interfaz: métodos, interruptores con su ayuda y el por defecto."""
    data, warnings = load()
    return {"por_defecto": data["por_defecto"], "metodos": data["metodos"], "interruptores": data["interruptores"],
            "cascada": data["cascada"], "jueces_debiles": data["jueces_debiles"], "warnings": warnings}
