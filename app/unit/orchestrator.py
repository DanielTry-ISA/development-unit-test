"""Orquestador de la unidad: el grafo de roles con bucle. Es código, no un agente.

    planner (plan + game design) → developer → tester → reviewer
                                      ↑___________|_________|   máximo N vueltas

Reglas de paso:
- si el tester falla, se vuelve al developer sin pasar por el reviewer (ahorra solicitudes);
- si el reviewer no aprueba, se vuelve al developer con sus instrucciones;
- controlador de presupuesto: suma los tokens de cada respuesta y corta la corrida al
  pasar `max_tokens_per_run` (config/unit.json). No es un agente, así que no gasta tokens.

Además registra las "trabas" de coordinación (JSON inválido, respuestas cortadas,
límites de la API…) para medir en qué punto se atasca el flujo.

El método de desarrollo de la corrida (app/metodos.py, config/metodos.json) cambia el grafo con 6 interruptores:
sin planner (el spec sale de la plantilla o del plan corto del developer), jueces en cada vuelta, al final (una
sola vez, veredicto final, con capturas para el reviewer) o ninguno, retroalimentación precisa (app/unit/retro.py),
ediciones por parches (app/unit/parches.py), base desde el esqueleto de la plantilla (app/esqueletos.py: la vuelta 1
adapta un juego que ya funciona) y biblioteca de arreglos (app/unit/arreglos.py: arreglos verificados de otras
corridas en la retroalimentación). Con «Completo», el flujo de siempre.

Con cualquier método, en «Crea un clásico», lo que falla en una versión y pasa en la siguiente se guarda en la
biblioteca de arreglos (config/arreglos.jsonl).
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
import traceback
from datetime import datetime

from .. import clasicos, config, diseno, esqueletos, lore, marcas, metodos, precios
from ..models import ChatResult, ModelError, Registry
from ..models.base import estimate_tokens
from . import agents as extra_agents
from . import arreglos, checks, criterios, evidencia, parches, retro, skills
from .run import Run
from .textutil import (
    clean_markdown, clip, diff_rows, extract_html, fmt_duration, fmt_tokens, join_continuation, last_line,
    parse_json_obj, short_model, spec_criteria, spec_title, strip_think, to_bool, to_int,
)

O = "orchestrator"
RETRY_DELAYS = [5, 15, 30, 60]
# Errores que no se reintentan (los experimentos lo usan: con --sin-reintentos-503, «server», un 503 corta la corrida).
NO_RETRY_KINDS: set[str] = set()
# Tope de gasto de los experimentos (pruebas/perfiles.py): lo que queda, en US$, con los precios de config/providers.json.
# La corrida se corta al llegar (estado «budget»). None = sin tope (la interfaz no lo usa).
COST_LIMIT_USD: float | None = None
MAX_CONTINUATIONS = 2
MAX_TOKENS_CEILING = 32768  # tope al duplicar max_tokens cuando el modelo se queda razonando
CONTINUE_MSG = (
    "Tu respuesta se cortó por el límite de longitud. Continúa EXACTAMENTE donde te quedaste, "
    "sin repetir nada y sin explicaciones. Si estabas escribiendo un archivo, termínalo y cierra el bloque de código."
)
CONTINUE_AGAIN_MSG = (
    "Tu continuación volvió a empezar el archivo desde <!DOCTYPE html>, y así el juego queda roto. No lo repitas: "
    "continúa EXACTAMENTE donde se cortó la respuesta, sin repetir nada. La última línea que escribiste fue:\n"
    "{last}\nEscribe solo lo que sigue después de esa línea y cierra el bloque de código al terminar."
)
# Cómo se reparó una continuación que volvió a empezar el archivo (textutil.join_continuation).
CONTINUATION_FIX = {
    "recortada": "el archivo ya estaba completo: descarto lo repetido",
    "reinicio_completo": "me quedo con el archivo nuevo, que está completo",
    "reinicio_cortado": "sigo desde el archivo nuevo, que también se cortó",
    "reinicio_descartado": "tras pedirla otra vez volvió a empezar: descarto lo repetido y queda lo anterior",
}
NO_HTML_FEEDBACK = (
    "Tu respuesta anterior no contenía el archivo HTML. Devuelve el juego completo dentro de un "
    "único bloque ```html … ```, sin texto adicional."
)
HOOKS_NOTE = (
    "\n\nRequisito de la unidad para las pruebas automáticas (ponlo en Estructura técnica y en un criterio "
    "de aceptación): el juego expone window.advanceTime(ms), que avanza la lógica en pasos fijos sin esperar "
    "en tiempo real y dibuja al final, y window.render_game_to_text(), que devuelve un texto corto (mejor "
    "un JSON) con la escena, el tiempo, los puntos, las vidas, la posición del jugador y las entidades cercanas, "
    "sin cambiar el estado. No cambian el juego: sirven para que el tester simule 60 s y los agentes lean el estado."
)
# Métodos de desarrollo (app/metodos.py): sin planner en «Libertad creativa», el developer hace el plan.
DEV_HOOKS_NOTE = (
    "\n\nREQUISITO DE LA UNIDAD para las pruebas automáticas (ponlo también en un criterio del plan): el juego expone "
    "window.advanceTime(ms), que avanza la lógica en pasos fijos sin esperar en tiempo real y dibuja al final, y "
    "window.render_game_to_text(), que devuelve un texto corto (mejor un JSON) con la escena, el tiempo, los puntos, "
    "las vidas, la posición del jugador y las entidades cercanas, sin cambiar el estado."
)
PLAN_FIRST = (
    "\n\nEn esta unidad no hay planner: tú haces el plan. Responde en este orden:\n"
    "1. Un PLAN CORTO en Markdown, de 25 líneas como máximo: «# <Título del juego>», «## Reglas y balance» (números "
    "concretos: velocidades en px/s, tiempos, vidas, puntos, cómo sube la dificultad) y «## Criterios de aceptación» "
    "(de 5 a 8 puntos verificables, uno por línea, empezando con \"- \").\n"
    "2. El juego completo, dentro de un único bloque ```html … ```."
)
PLAN_SYSTEM_NOTE = (
    "\n\n---\n\nEn esta corrida no hay planner: si el pedido te pide un plan corto antes del código, escríbelo antes "
    "del bloque ```html```, como te indica."
)
TEMPLATE_TECH = (
    "Un único archivo HTML con <canvas> 2D y JavaScript puro, sin recursos externos ni almacenamiento. El juego expone "
    "window.advanceTime(ms), que avanza la lógica en pasos fijos sin esperar en tiempo real y dibuja al final, y "
    "window.render_game_to_text(), que devuelve el estado que se describe abajo sin cambiarlo."
)
# Base «esqueleto» (app/esqueletos.py): la vuelta 1 adapta el juego mínimo de la plantilla con parches.
SKELETON_SYSTEM_NOTE = (
    "\n\n---\n\nEn esta corrida partes de un esqueleto de la plantilla que ya funciona: el pedido te lo da y te pide "
    "cambios de buscar y reemplazar desde la primera vuelta. Responde solo con esos bloques, en el formato que te indica."
)
SKELETON_INTRO = (
    "ESQUELETO (game_v0.html): un juego mínimo de esta plantilla que ya funciona: bucle de paso fijo, teclado y táctil, "
    "pantallas de inicio, juego y fin, HUD, ganchos de prueba y la mecánica central en su forma mínima, con los números "
    "de las opciones ya puestos."
)
SKELETON_TASK = (
    "ADAPTA EL ESQUELETO AL SPEC con cambios de buscar y reemplazar. Ya cumple casi todos los criterios automáticos: no "
    "lo reescribas.\n"
    "- En las zonas «ADAPTA»: el título y las palabras del tema, los textos que ve el jugador, el arte (cambia las figuras "
    "genéricas por las del tema), los colores de «Estilo» y, si el spec trae «Lore», la historia (HISTORIA).\n"
    "- Completa la mecánica con las reglas del spec que el esqueleto trae en forma mínima o no trae (busca «PENDIENTE DEL "
    "SPEC»). Si el spec dice otro número, cámbialo en P.\n"
    "- No cambies el bucle de paso fijo ni los nombres de los campos de render_game_to_text ni de window.__pruebas: los "
    "leen las pruebas automáticas.\n\n"
)
IMAGES_NOTE = (
    "\n\nCAPTURAS DEL JUEGO: van {n} imagen(es) tomadas por la prueba automática: {which}. Úsalas para juzgar si se ve "
    "bien, si se entiende y si se parece a lo que pide el spec. Las citas de tu rúbrica siguen saliendo del código o "
    "del estado."
)


class BudgetExceeded(Exception):
    pass


class Unit:
    def __init__(self, run: Run, registry: Registry):
        self.run = run
        self.registry = registry
        self.cfg = config.load_json("unit.json")
        request = run.request
        self.prompt: str = request["prompt"]
        self.models: dict[str, str] = request["models"]
        self.max_rounds = int(request.get("max_rounds") or self.cfg.get("max_rounds", 3))
        self.budget = int(self.cfg.get("max_tokens_per_run") or 0)
        self.approval_score = int(self.cfg.get("approval_score", 7))
        browser_cfg = self.cfg.get("browser_check", {})
        self.realtime_s = float(browser_cfg.get("realtime_seconds", 4))
        self.simulate_s = float(browser_cfg.get("simulated_seconds", 60))
        # Agentes extra (config/unit.json → agents). La solicitud guarda cuáles eligió el usuario;
        # si no lo dice (corridas viejas o la API sin `agents`), van los que tienen enabled.
        defined, self.extra_warnings = extra_agents.load(self.cfg)
        chosen = request.get("agents")
        self.extra = [a for a in defined if (a["id"] in chosen if chosen is not None else a["enabled"])]
        self.extra_by_id = {a["id"]: a for a in self.extra}
        # Modo de la interfaz: «libre» (prompt propio) o «clasico» (plantilla de config/clasicos.json).
        self.mode: str = request.get("mode") or "libre"
        self.clasico: str | None = request.get("clasico")
        # Criterios de aceptación de la plantilla y el estado que deben exponer los ganchos de prueba
        # (config/clasicos.json, guardados en la solicitud al crear la corrida).
        self.criteria: list[dict] = [c for c in request.get("criterios") or [] if isinstance(c, dict)]
        self.state_fields: dict = request.get("estado") or {}
        self.test_functions: dict = request.get("pruebas") or {}  # window.__pruebas que piden los criterios
        self.crit: dict[int, dict] = {}  # por versión: {"auto", "tester", "agents"}
        # Si un criterio automático falla, el tester marca «falla» y la unidad da otra vuelta (config/unit.json).
        self.auto_blocks = self.cfg.get("falla_automatica_bloquea", True) is not False
        self.test_hooks, self.hooks_reason = self.want_test_hooks()
        # Propiedad intelectual: marcas que nombra la idea, el cambio que anota el planner y las
        # marcas que el tester encuentra en cada versión del juego (config/marcas.json).
        self.idea_brands: list[str] = marcas.find(self.prompt)
        self.ip_note = ""
        self.game_brands: dict[int, list[str]] = {}
        # Parecidos con un clásico concreto que el usuario dejó activos (app/diseno.py → parecidos).
        self.lookalikes: list[dict] = [p for p in request.get("parecidos") or [] if isinstance(p, dict)]
        # Y los que traen la biblia del lorista o el juego sin que el usuario los escribiera
        # (diseno.parecidos_agregados): bloquean la publicación.
        self.design: dict | None = request.get("diseno") if isinstance(request.get("diseno"), dict) else None
        self.bible_lookalikes: list[dict] = []
        self.bible_rewritten = False
        self.game_lookalikes: dict[int, list[dict]] = {}
        # ¿Se puede publicar en la galería? Se decide al cerrar, cuando ya está la versión final
        # (publish_blockers): un parecido que bloquea o una marca en el juego lo dejan para jugar en privado.
        self.publishable = True
        self.publish_reasons: list[str] = []
        # Lore: los textos que subió el usuario (solo en la carpeta de la corrida) y la biblia que llega
        # al planner. A los demás agentes no les llega el texto completo.
        self.lore: dict = request.get("lore") or {}
        lore_dir = run.folder / "lore"
        self.lore_texts: list[str] = ([f.read_text(encoding="utf-8") for f in sorted(lore_dir.glob("*.txt"))]
                                      if self.lore and lore_dir.is_dir() else [])
        self.bible: str = self.lore.get("biblia") or ""
        # Criterios automáticos que salen de la biblia (lore.criteria): nombres propios y pantalla de historia.
        self.lore_criteria: list[dict] = []
        self.lore_index = lore.index(self.lore_texts) if self.lore_texts else set()
        self.game_copies: dict[int, list[str]] = {}  # fragmentos copiados del texto subido, por versión
        self.order = extra_agents.flow_order(self.extra)
        self.all_roles = list(config.ROLES) + [a["id"] for a in self.extra]
        # Método de desarrollo (app/metodos.py): planner, jueces, retroalimentación y ediciones. Lo resolvió el
        # servidor al crear la corrida; sin método (corridas viejas o la API sin `metodo`), el por defecto.
        self.method: dict = metodos.resolve(request.get("metodo"), self.mode)
        self.judging: str = self.method["jueces"]
        # Criterios generales (solo «Libertad creativa», interruptor del método): 7 criterios automáticos para cualquier
        # arcade, con su contrato de estado y sus funciones de prueba (app/unit/criterios.py → general_criteria).
        self.general_criteria: list[dict] = []
        if self.mode == "libre" and self.method.get("criterios_generales") == "si":
            self.general_criteria = criterios.general_criteria(self.simulate_s)
            self.state_fields = self.state_fields or dict(criterios.GENERAL_STATE)
            self.test_functions = self.test_functions or dict(criterios.GENERAL_TESTS)
            if not self.test_hooks:
                self.test_hooks, self.hooks_reason = True, "criterios generales"
        self.spec_source = "planner"  # planner | plantilla | plan del developer | idea
        self.dev_plan = ""
        # Parches (ediciones: parches) y retroalimentación precisa: qué pasó en cada vuelta, para las métricas.
        self.patch_log: list[dict] = []
        self.retro_log: list[dict] = []
        self.final_verdict: dict | None = None  # con jueces al final: quién juzgó, si aprobó y con cuántas capturas
        # Base (app/esqueletos.py): «esqueleto» solo en «Crea un clásico»; skeleton: el que se usó y cómo se adaptó.
        self.base: str = self.method.get("base", "desde_cero") if self.mode == "clasico" else "desde_cero"
        self.skeleton: dict | None = None
        self.skeleton_code = ""
        # Biblioteca de arreglos (app/unit/arreglos.py): lo que falla en cada versión probada, lo que se ofreció, qué se
        # arregló en la versión siguiente y qué se guardó. version_edits: cómo salió cada versión (parches o archivo).
        self.library: bool = self.method.get("biblioteca") == "si"
        self.failing: dict[int, dict] = {}
        self.syntax_errors: dict[int, list[str]] = {}
        self.version_edits: dict[int, dict] = {}
        self.fix_offers: list[dict] = []
        self.fix_follow: list[dict] = []
        self.fix_saved: list[str] = []
        self.fix_discarded: list[dict] = []
        self.fix_tokens = 0
        self.no_images: set[str] = set()  # modelos que rechazaron las capturas en esta corrida
        # Mejoras opcionales del método (app/metodos.py), apagadas con «Completo».
        # Cascada: el developer empieza con el modelo barato y escala al elegido si fallan criterios automáticos.
        self.cascade: bool = self.method.get("cascada") == "si"
        self.cheap_model: str = str(self.method.get("modelo_barato") or "") if self.cascade else ""
        self.cheap_rounds: int = max(1, int(self.method.get("vueltas_baratas") or 1))
        self.escalated_at: int | None = None
        self.dev_model_now: str = ""          # el modelo del developer en la vuelta en curso (vacío: el elegido)
        self.version_models: dict[int, str] = {}
        self.model_tokens: dict[str, dict[str, dict]] = {}  # rol → «proveedor:modelo» → tokens, llamadas y US$
        # Costo real (app/precios.py, precios de config/providers.json): los modelos con precio y los que no tienen.
        self.priced: set[str] = set()
        self.unpriced: set[str] = set()
        # Versiones paralelas en la vuelta 1, notas en paralelo con el developer y una vuelta más tras el juez.
        self.parallel_n: int = int(self.method.get("versiones_paralelas") or 1)
        self.parallel_log: dict | None = None
        self.notes_parallel: bool = self.method.get("notas_en_paralelo") == "si"
        self.notes_task: asyncio.Task | None = None
        self.notes_log: dict | None = None
        self.one_more: bool = self.method.get("veredicto_jueces") == "una_vuelta_mas"
        self.extra_round = False             # la vuelta que da el developer tras el «no» del juez
        self.approved_status = False
        self.final_rejection: dict | None = None
        self.plan_notes: list[tuple[str, str]] = []   # notas de los agentes que corren tras el planner
        self.round_notes: list[tuple[str, str]] = []  # notas de la vuelta en curso
        # Skills por rol (app/unit/skills.py). skills_modo (la corrida o config/unit.json): fijas (la lista
        # del rol o de la plantilla si use_skills está encendido, y las de skills_siempre, pegadas en el
        # prompt), bajo_demanda (solo el catálogo con leer_skill), mixto (skills_siempre pegadas y el
        # catálogo) o ninguna.
        use = request.get("use_skills")
        self.use_skills = bool(self.cfg.get("use_skills", True) if use is None else use)
        self.skills_mode = skills.mode_of(self.cfg, request.get("skills_modo"))
        self.skills_protocol = skills.protocol_of(self.cfg)
        self.always_skills = skills.always(self.cfg, self.mode, self.all_roles)
        self.skills: dict[str, dict] = {}
        template_skills = request.get("skills_plantilla") or {}
        for role in self.all_roles:
            own = self.role_cfg(role).get("skills")
            fixed = skills.role_names(own, template_skills.get(role), self.use_skills, self.always_skills.get(role))
            loaded, omitted = skills.for_role(skills.mode_names(self.skills_mode, fixed, self.always_skills.get(role)))
            entries = []
            if self.skills_mode in ("bajo_demanda", "mixto"):
                # Primero las del rol y de la plantilla (y las de siempre, si no van pegadas), después las
                # activas que le sirven, con la capa del usuario antes que las demás.
                mine = list(self.always_skills.get(role) or []) + list(template_skills.get(role) or own or [])
                entries = skills.catalog(self.skill_aliases(role), mine, {s.name for s in loaded},
                                         int(self.cfg.get("skills_catalogo_max") or skills.CATALOG_MAX))
            self.skills[role] = {"loaded": loaded, "omitted": omitted, "catalog": entries,
                                 "block": skills.system_block(loaded), "tokens": skills.block_tokens(loaded),
                                 "catalog_tokens": estimate_tokens(skills.catalog_block(entries, self.skills_protocol))}
        self.skills_shown: set[str] = set()
        # Lecturas bajo demanda: por rol, cada skill leída (vuelta, tokens, por herramienta o por texto), los
        # pedidos que solo sirvieron para pedir skills y lo que costaron. no_tools: modelos que rechazaron la
        # herramienta en esta corrida (pasan al protocolo de texto).
        self.skill_reads: dict[str, list[dict]] = {r: [] for r in self.all_roles}
        self.skill_requests: dict[str, dict] = {r: {"pedidos": 0, "tokens": 0} for r in self.all_roles}
        self.skill_protocol_used: dict[str, set[str]] = {r: set() for r in self.all_roles}
        self.no_tools: set[str] = set()
        self.current_round = 0
        # Modelo de respaldo para las solicitudes que no caben en el plan del modelo elegido
        # (413 de Groq: entrada + salida superan los tokens por minuto). Vacío = sin respaldo.
        self.fallback_model: str = str(self.cfg.get("fallback_model") or "")
        self.fallbacks: list[dict] = []
        self.issues: list[dict] = []
        # Revisiones con evidencia (app/unit/evidencia.py): por cada una, el rol, la vuelta, los puntos sin
        # una cita que esté de verdad en el código o el estado y si se pidió otra vez.
        self.evidence_log: list[dict] = []
        self.history: list[dict] = []
        self.tests: dict[int, bool] = {}
        self.final_version = 0
        self.started = time.time()

    # ── utilidades ──────────────────────────────────────────────────
    def want_test_hooks(self) -> tuple[bool, str]:
        """¿Se le piden al planner los ganchos de prueba? config/unit.json → test_hooks:
        "auto" (con una plantilla clásica o si algún agente lee el estado), "always" o "never".
        Si no se piden, solo llegan al spec cuando la skill del planner los pide."""
        mode = str(self.cfg.get("test_hooks", "auto")).strip().lower()
        if mode == "always":
            return True, "siempre (config)"
        if mode == "never":
            return False, ""
        if self.mode == "clasico":
            return True, "plantilla clásica"
        readers = [a["id"] for a in self.extra if "estado" in a["inputs"]]
        if readers:
            return True, f"{', '.join(readers)} lee el estado"
        return False, ""

    @property
    def all_criteria(self) -> list[dict]:
        """Los de la plantilla (o los generales) y los del lore: van al spec, se miden y cuentan en el % igual."""
        return self.criteria + self.general_criteria + self.lore_criteria

    def criteria_label(self) -> str:
        own = "criterios generales" if self.general_criteria else "criterios de la plantilla"
        if (self.criteria or self.general_criteria) and self.lore_criteria:
            return f"{own} y del lore"
        return "criterios del lore" if self.lore_criteria else own

    def criteria_title(self) -> str:
        """Cómo se llaman en el pedido del planner (o del developer, sin planner) los criterios obligatorios."""
        return "CRITERIOS GENERALES DE LA UNIDAD" if self.general_criteria and not self.criteria else "CRITERIOS DE LA PLANTILLA"

    @property
    def lookalikes_on(self) -> bool:
        """¿Se buscan parecidos con un clásico? En «Crea un clásico», siempre; en «Libertad creativa», con
        parecidos_en_libre (config/unit.json, encendido): los de todas las plantillas."""
        if self.mode == "clasico":
            return bool(self.clasico)
        return self.cfg.get("parecidos_en_libre", True) is not False

    def lookalike_check(self, text: str, *, codigo: bool = False) -> list[dict]:
        """Parecidos con un clásico que trae un texto que no escribió el usuario (la biblia o el juego)."""
        if not self.lookalikes_on:
            return []
        if self.mode != "clasico":
            return diseno.parecidos_agregados_libre(self.prompt, text, codigo=codigo)
        return diseno.parecidos_agregados(self.clasico, self.design, self.prompt, text, codigo=codigo)

    def role_cfg(self, role: str) -> dict:
        return self.extra_by_id.get(role) or self.cfg["roles"][role]

    def participates(self, role: str) -> bool:
        """¿El rol trabaja con el método de esta corrida? (app/metodos.py). El lorista, siempre que haya lore."""
        return metodos.participates(self.method, role, self.extra_by_id.get(role))

    def skill_aliases(self, role: str) -> list[str]:
        """Los roles de metadata.roles que le sirven a un rol para su catálogo. Un agente extra usa su id y,
        si es un filtro (gate), también las del reviewer; los de notas, solo las suyas."""
        agent = self.extra_by_id.get(role)
        if not agent:
            return [role]
        return [role] + (["reviewer"] if agent["kind"] == "gate" else [])

    def notes_block(self, *, plan: bool = True, current: bool = True) -> str:
        """Notas de los agentes extra de tipo notes, para el mensaje de los roles siguientes."""
        items = (self.plan_notes if plan else []) + (self.round_notes if current else [])
        if not items:
            return ""
        body = "\n\n".join(f"### {label}\n{text}" for label, text in items)
        return ("\n\nNOTAS DE OTROS AGENTES (sugerencias; si algo choca con el spec, manda el spec):\n\n"
                + body + "\n")

    def criteria_summary(self, version: int) -> dict:
        """Criterios de la plantilla en una versión: automático, tester y playtester (o el primer
        agente extra que los reporte)."""
        v = self.crit.get(version) or {"auto": {}, "tester": {}, "agents": {}}
        agents = v.get("agents") or {}
        other = agents.get("playtester") or next((x for x in agents.values() if x), {})
        return criterios.summary(self.all_criteria, v.get("auto") or {}, v.get("tester") or {}, other)

    def lookalike_block(self) -> str:
        """Los parecidos que el usuario dejó activos, para el reviewer."""
        if not self.lookalikes:
            return ""
        lines = "\n".join(f"- {p.get('nota', '')}" + (" (bloquea la publicación)" if p.get("bloquea") else " (aviso)")
                          for p in self.lookalikes)
        where = "el editor avisó y el usuario los dejó así" if self.mode == "clasico" else "los trae la idea del usuario"
        return (f"PARECIDOS CON UN CLÁSICO ({where}):\n{lines}\n"
                "Con un parecido que bloquea, el juego queda para jugar en privado y no se publica en la galería. "
                "No repruebes solo por eso; sí si además copia figuras, sprites, colores o la disposición del original.\n\n")

    def publish_blockers(self) -> list[str]:
        """Por qué el juego final no se puede publicar en la galería (vacío: se puede). Vale en los
        dos modos: los parecidos solo existen en «Crea un clásico»; las marcas, en cualquiera."""
        reasons = []
        if any(p.get("bloquea") for p in self.lookalikes):
            reasons.append("parecido activo con un clásico")
        brands = self.game_brands.get(self.final_version) or []
        if brands:
            reasons.append(f"marca en el juego ({', '.join(brands)})")
        if self.lore_texts and not self.lore.get("derechos"):
            reasons.append("lore subido sin confirmar derechos")
        if self.game_copies.get(self.final_version):
            reasons.append("el juego copia frases del texto subido")
        if self.bible_lookalikes:
            reasons.append(f"parecido en la biblia ({diseno.palabras(self.bible_lookalikes)})")
        found = self.game_lookalikes.get(self.final_version) or []
        if found:
            reasons.append(f"parecido en el juego ({diseno.palabras(found)})")
        return reasons

    def issue(self, role: str, kind: str, detail: str) -> None:
        self.issues.append({"role": role, "kind": kind, "detail": clip(detail, 300)})

    def tokens_total(self) -> int:
        return sum(a.tokens_in + a.tokens_out for a in self.run.agents.values())

    def check_budget(self) -> None:
        if self.budget and self.tokens_total() > self.budget:
            raise BudgetExceeded(f"se pasó el presupuesto: {fmt_tokens(self.tokens_total())} de {fmt_tokens(self.budget)} tokens")
        if COST_LIMIT_USD is not None and self.priced and self.cost_usd() >= COST_LIMIT_USD:
            raise BudgetExceeded(f"se llegó al tope de gasto del experimento: esta corrida gastó US${self.cost_usd():.4f} y "
                                 f"quedaban US${COST_LIMIT_USD:.4f}")

    def begin(self, role: str) -> None:
        self.run.agents[role].start()
        self.run.agent(role)
        if role not in self.skills_shown:
            self.skills_shown.add(role)
            self.show_skills(role)

    def show_skills(self, role: str) -> None:
        """La primera vez que el rol trabaja, muestra en su panel qué skills recibió."""
        info = self.skills[role]
        for skill in info["loaded"]:
            step = self.run.step(role, "Skill", skill.name)
            self.run.out(step, f"fija en el prompt · ≈{fmt_tokens(skills.estimate_tokens(skill.block()))} tokens · "
                               f"{skill.layer} v{skill.version}")
        for item in info["omitted"]:
            step = self.run.step(role, "Skill", item["name"])
            self.run.out(step, f"omitida: {item['reason']}", ok=False)
        if info["catalog"]:
            names = [s.name for s in info["catalog"]]
            step = self.run.step(role, "Catalog", f"{len(names)} skills")
            self.run.out(step, f"puede leerlas con {skills.TOOL_NAME} · ≈{fmt_tokens(info['catalog_tokens'])} tokens por llamada")
            self.run.text(role, clip(", ".join(names), 160), tone="muted")

    def deliver_skill(self, role: str, name: str, taken: list[str], via: str) -> str:
        """Lo que recibe el rol al pedir una skill: su contenido o por qué no. Registra la lectura y la
        muestra en su panel («leyó la skill X»). `taken`: las que ya leyó en esta llamada."""
        name = (name or "").strip().lower()
        info = self.skills[role]
        if any(s.name == name for s in info["loaded"]):
            return f"La skill «{name}» ya está completa al final de tus instrucciones; no hace falta leerla."
        if name in taken:
            return f"Ya leíste «{name}» en esta respuesta: está más arriba."
        if len(taken) >= int(self.cfg.get("skills_lecturas_max") or skills.READS_MAX):
            return f"Ya leíste {len(taken)} skills, el máximo por respuesta. Responde con lo que tienes."
        skill = skills.find(name)
        if skill is None or skill.status != "activa":
            self.issue(role, "skill_inexistente", name or "(sin nombre)")
            step = self.run.step(role, "Skill", name or "?")
            self.run.out(step, "pidió una skill que no existe", ok=False)
            return f"No hay una skill activa llamada «{name}». Las del catálogo son: " + ", ".join(s.name for s in info["catalog"])
        taken.append(name)
        tokens = estimate_tokens(skill.block())
        in_catalog = any(s.name == name for s in info["catalog"])
        self.skill_reads[role].append({"nombre": name, "vuelta": self.current_round, "tokens": tokens, "via": via,
                                       "en_catalogo": in_catalog})
        step = self.run.step(role, "Skill", name)
        self.run.out(step, f"leyó la skill · ≈{fmt_tokens(tokens)} tokens · vuelta {self.current_round}"
                           + (" · por texto" if via == "texto" else "") + ("" if in_catalog else " · fuera del catálogo"))
        return skill.block()

    def end(self, role: str, status: str = "done") -> None:
        self.run.agents[role].stop(status)
        self.run.agent(role)

    def warn_weak_judges(self) -> None:
        """Jueces débiles (config/metodos.json → jueces_debiles): si el reviewer o un filtro (el playtester) que juzga
        con este método usa uno de esos modelos, el aviso queda en su panel y en las trabas (juez_debil). No cambia
        el modelo."""
        judges = [r for r in metodos.judges(self.method, self.extra) if r != "tester"]
        for role in judges:
            model = self.models.get(role, "")
            notice = metodos.weak_judge(model)
            if notice:
                self.issue(role, "juez_debil", f"{model}: {notice}")
                self.run.text(role, f"{short_model(model)}: {notice}", tone="warn")

    # ── llamadas al modelo ──────────────────────────────────────────
    async def call(self, role: str, user: str, *, allow_continue: bool = False,
                   followup: list[dict] | None = None, system_extra: str = "",
                   images: list[dict] | None = None, temperature: float | None = None,
                   ledger: dict | None = None, stable: int | list[int] = 0) -> str:
        """Llama al modelo del rol. Si la respuesta se corta y allow_continue, pide que continúe.
        `followup`: mensajes que siguen al pedido (la respuesta anterior y un nuevo pedido). `system_extra`: una
        nota que se suma al prompt de sistema (el formato de los parches o del plan del developer). `images`: las
        capturas del juego para un juez ({"src": data URL, "nombre"}); si el modelo las rechaza, sigue sin ellas.
        `temperature`: otra que la del rol (versiones paralelas). `ledger`: suma aquí los tokens de esta llamada.
        `stable`: cuántos caracteres del principio de `user` se repiten en otros pedidos (el spec, el esqueleto; o una
        lista de cortes); con Anthropic van a la caché de prompts, y los demás proveedores reciben el pedido de siempre.
        Con la cascada, el developer usa el modelo de la vuelta (`dev_model_now`), no siempre el elegido."""
        model_id = self.dev_model_now if role == "developer" and self.dev_model_now else self.models[role]
        client, model = self.registry.resolve(model_id)
        tune = {"temperature": temperature, "ledger": ledger, "stable": stable}
        protocol = None
        if self.skills[role]["catalog"]:
            protocol = "texto" if self.skills_protocol == "texto" or model in self.no_tools else "funciones"
        if images and model in self.no_images:
            images = None
        while True:
            try:
                return await self._call_role(role, client, model, user, followup, allow_continue, protocol,
                                             system_extra, images, tune)
            except ModelError as err:
                low = str(err).lower()
                # El modelo no acepta imágenes: se repite sin las capturas (el juez tiene el estado en texto) y el
                # modelo queda anotado para el resto de la corrida.
                if images and err.status in (400, 413, 422) and any(
                        k in low for k in ("image", "imagen", "vision", "multimodal", "modalit", "content")):
                    self.no_images.add(model)
                    self.issue(role, "juez_sin_imagenes", str(err))
                    step = self.run.step(O, "Images", f"{role} · sin capturas")
                    self.run.out(step, f"{short_model(model)} rechazó las imágenes: juzga con el estado en texto", ok=False)
                    images = None
                    continue
                # El proveedor no acepta herramientas (o rechaza el pedido que sigue a una): se repite la llamada
                # desde el principio con el protocolo de texto, y el modelo queda anotado para el resto de la corrida.
                if protocol != "funciones" or err.status not in (400, 422) or not any(k in low for k in ("tool", "function")):
                    raise
                self.no_tools.add(model)
                self.issue(role, "skills_sin_herramientas", str(err))
                step = self.run.step(O, "Skills", f"{role} · protocolo de texto")
                self.run.out(step, f"{short_model(model)} rechazó la herramienta {skills.TOOL_NAME}: pide las skills con "
                                   "«LEER_SKILL: nombre»", ok=False)
                protocol = "texto"

    async def _call_role(self, role: str, client, model: str, user: str, followup: list[dict] | None,
                         allow_continue: bool, protocol: str | None, system_extra: str = "",
                         images: list[dict] | None = None, tune: dict | None = None) -> str:
        """Una llamada del rol, con su catálogo si tiene. Con «funciones», cada pedido de leer_skill se responde
        y se vuelve a llamar (hasta 3 skills y 3 rondas; después tool_choice=none). Con cualquier protocolo,
        una respuesta que es solo «LEER_SKILL: nombre» se responde una vez. Luego, la respuesta normal, que
        se continúa si se corta."""
        role_cfg = self.role_cfg(role)
        info = self.skills[role]
        base = extra_agents.system_prompt(role_cfg) if role in self.extra_by_id else config.load_prompt(role)
        fixed = base + info["block"] + (skills.catalog_block(info["catalog"], protocol) if protocol else "")
        system = fixed + system_extra
        # Caché de prompts (solo Anthropic la usa): lo estable del sistema (instrucciones del rol y skills) y del primer
        # mensaje (el spec, el esqueleto). El texto que se manda es el mismo.
        cache = {"sistema": len(fixed), "usuario": (tune or {}).get("stable") or 0}
        tools = [skills.tool_spec(info["catalog"])] if protocol == "funciones" else None
        if protocol:
            self.skill_protocol_used[role].add(protocol)
        max_reads = int(self.cfg.get("skills_lecturas_max") or skills.READS_MAX)
        content = user
        if images:
            note = IMAGES_NOTE.format(n=len(images), which="; ".join(i["nombre"] for i in images))
            content = [{"type": "text", "text": user + note}] + [
                {"type": "image_url", "image_url": {"url": i["src"]}} for i in images]
        messages = [{"role": "user", "content": content}] + list(followup or [])
        taken: list[str] = []
        tool_rounds, text_round, part, text = 0, False, 0, ""
        asked_again = False  # una continuación que volvió a empezar el archivo se pide otra vez, una sola vez
        while True:
            closed = bool(tools) and (part > 0 or len(taken) >= max_reads or tool_rounds >= max_reads)
            temperature = (tune or {}).get("temperature")
            res = await self._call_once(role, client, model, system, messages,
                                        int(role_cfg.get("max_tokens", 4096)),
                                        role_cfg.get("temperature") if temperature is None else temperature,
                                        role_cfg.get("reasoning_effort"), tools=tools,
                                        tool_choice="none" if closed else None, ledger=(tune or {}).get("ledger"),
                                        cache=cache)
            if tools and res.tool_calls and not closed:
                tool_rounds += 1
                self.skill_requests[role]["pedidos"] += 1
                self.skill_requests[role]["tokens"] += res.usage.input_tokens + res.usage.output_tokens
                replies = []
                for tc in res.tool_calls:
                    name = skills.tool_arg(tc) if (tc.get("function") or {}).get("name") == skills.TOOL_NAME else ""
                    content = (self.deliver_skill(role, name, taken, "herramienta") if name else
                               f"Solo existe la herramienta {skills.TOOL_NAME}(nombre).")
                    replies.append({"role": "tool", "tool_call_id": tc.get("id", ""), "name": skills.TOOL_NAME,
                                    "content": content})
                messages = messages + [{"role": "assistant", "content": res.text or "", "tool_calls": res.tool_calls}] + replies
                continue
            wanted = skills.text_requests(res.text) if protocol and part == 0 and not text_round else []
            if wanted:
                # Pedido por texto (o un modelo que escribió el pedido en vez de usar la herramienta): una ronda.
                text_round = True
                self.skill_requests[role]["pedidos"] += 1
                self.skill_requests[role]["tokens"] += res.usage.input_tokens + res.usage.output_tokens
                self.skill_protocol_used[role].add("texto")
                bodies = [self.deliver_skill(role, n, taken, "texto") for n in wanted[:max_reads]]
                messages = messages + [
                    {"role": "assistant", "content": res.text},
                    {"role": "user", "content": "SKILLS QUE PEDISTE:\n\n" + "\n\n".join(bodies)
                     + "\n\nAhora responde lo que se te pidió al principio, con el formato pedido. No vuelvas a "
                       "escribir LEER_SKILL."},
                ]
                continue
            if part == 0:
                text += res.text
            else:
                # Una continuación que vuelve a empezar el archivo (<!DOCTYPE html> a mitad del script) rompía la
                # versión y se perdía una vuelta: se queda la versión coherente o se pide la continuación otra vez.
                joined = join_continuation(text, res.text, res.finish_reason == "length")
                how = joined["como"]
                if how == "pedir_otra_vez" and not asked_again:
                    asked_again = True
                    self.issue(role, "continuacion_reinicia", "volvió a empezar el archivo sin terminarlo · pido la "
                                                              "continuación otra vez")
                    step = self.run.step(O, "Check", f"continuación del {role}")
                    self.run.out(step, "volvió a empezar el archivo (<!DOCTYPE a mitad del código) · pido la "
                                       "continuación otra vez, una vez", ok=False)
                    messages = messages[:-1] + [{"role": "user", "content": CONTINUE_AGAIN_MSG.format(
                        last=last_line(text))}]
                    continue
                if how == "pedir_otra_vez":  # ya se pidió otra vez: se descarta lo que vuelve a empezar
                    joined, how = {**joined, "texto": joined["sin_reinicio"]}, "reinicio_descartado"
                if how != "normal":
                    self.issue(role, "continuacion_reinicia", CONTINUATION_FIX[how])
                    step = self.run.step(O, "Check", f"continuación del {role}")
                    self.run.out(step, f"volvió a empezar el archivo · {CONTINUATION_FIX[how]}",
                                 ok=how in ("recortada", "reinicio_completo", "reinicio_cortado"))
                text = joined["texto"]
            if res.finish_reason != "length":
                break
            self.issue(role, "respuesta_cortada", f"se cortó en {fmt_tokens(res.usage.output_tokens)} tokens")
            if not allow_continue or part == MAX_CONTINUATIONS:
                break
            part += 1
            messages = messages + [{"role": "assistant", "content": res.text}, {"role": "user", "content": CONTINUE_MSG}]
        return text

    def count_usage(self, role: str, client, model: str, usage, ledger: dict | None) -> None:
        """Tokens por modelo de cada rol (la cascada los registra por separado) y, si hay, en el `ledger` de la llamada.
        Con los proveedores que los informan (Anthropic, OpenAI), también la escritura y la lectura de caché y el
        razonamiento; con precio en config/providers.json, el costo real del pedido (app/precios.py)."""
        key = f"{getattr(client, 'name', '?')}:{model}"
        row = self.model_tokens.setdefault(role, {}).setdefault(key, {"input": 0, "output": 0, "calls": 0})
        for target in (row, ledger) if ledger is not None else (row,):
            target["input"] = target.get("input", 0) + usage.input_tokens
            target["output"] = target.get("output", 0) + usage.output_tokens
            target["calls"] = target.get("calls", 0) + 1
        for field, value in (("cache_write", usage.cache_write_tokens), ("cache_read", usage.cache_read_tokens),
                             ("reasoning", usage.reasoning_tokens)):
            if value:
                row[field] = row.get(field, 0) + value
        price = precios.find(key)
        if price is None:
            self.unpriced.add(key)
        elif not key.startswith("demo:"):
            self.priced.add(key)
            row["usd"] = row.get("usd", 0.0) + precios.call_cost(
                price, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                cache_write=usage.cache_write_tokens, cache_read=usage.cache_read_tokens)

    def cost_usd(self) -> float:
        """Lo que va costando la corrida con los precios de config/providers.json (0 sin modelos con precio)."""
        return sum(r.get("usd", 0.0) for models in self.model_tokens.values() for r in models.values())

    def cost_report(self) -> dict:
        """Costo real de la corrida (metrics.json → costo_real): total y por rol, con la caché incluida. `usd` es None si
        ningún modelo tiene precio (proveedores gratis); `completo` es False si algún modelo no tiene precio."""
        per_role = {role: round(sum(r.get("usd", 0.0) for r in models.values()), 6)
                    for role, models in self.model_tokens.items() if any(k in self.priced for k in models)}
        check = sorted(k for k in self.priced if (precios.find(k) or {}).get("por_verificar"))
        return {"usd": round(self.cost_usd(), 6) if self.priced else None,
                "completo": bool(self.priced) and not self.unpriced, "por_rol": per_role,
                "sin_precio": sorted(self.unpriced - {k for k in self.unpriced if k.startswith("demo:")}),
                "precios_por_verificar": check, "fuente": "config/providers.json → precios (app/precios.py)"}

    def token_detail(self) -> dict:
        """Los tokens de la corrida por separado: entrada sin caché, escritura y lectura de caché, salida y, dentro de la
        salida, el razonamiento (si el proveedor lo informa)."""
        rows = [r for models in self.model_tokens.values() for r in models.values()]
        write = sum(r.get("cache_write", 0) for r in rows)
        read = sum(r.get("cache_read", 0) for r in rows)
        return {"entrada_sin_cache": sum(r["input"] for r in rows) - write - read, "escritura_cache": write,
                "lectura_cache": read, "salida": sum(r["output"] for r in rows),
                "razonamiento": sum(r.get("reasoning", 0) for r in rows)}

    async def _call_once(self, role, client, model, system, messages, max_tokens, temperature, effort, *,
                         tools: list[dict] | None = None, tool_choice: str | None = None,
                         ledger: dict | None = None, cache: dict | None = None) -> ChatResult:
        run = self.run
        state = run.agents[role]
        step = run.step(role, "Model", short_model(model))
        attempt = 0
        while True:
            counters = {"text": 0, "reasoning": 0, "lines": 0, "last": 0.0}

            def on_delta(kind: str, chunk: str) -> None:
                counters[kind] += len(chunk)
                if kind == "text":
                    counters["lines"] += chunk.count("\n")
                now = time.monotonic()
                if now - counters["last"] < 0.25:
                    return
                counters["last"] = now
                state.live_out = (counters["text"] + counters["reasoning"]) // 4
                if counters["text"]:
                    msg = f"generando… {counters['lines']} líneas" if counters["lines"] > 2 else "escribiendo…"
                else:
                    msg = "pensando…"
                run.out(step, msg, live=True)
                run.agent(role)

            state.start("working")
            run.agent(role)
            run.out(step, "esperando respuesta…", live=True)
            t0 = time.time()
            try:
                res = await client.chat(model, system, messages, max_tokens=max_tokens, temperature=temperature,
                                        reasoning_effort=effort, on_delta=on_delta, role=role, cache=cache,
                                        **({"tools": tools, "tool_choice": tool_choice} if tools else {}))
            except ModelError as err:
                state.live_out = 0
                if err.usage:  # los intentos fallidos también gastan tokens: cuentan en las métricas
                    state.tokens_in += err.usage.input_tokens
                    state.tokens_out += err.usage.output_tokens
                    state.calls += 1
                    self.count_usage(role, client, model, err.usage, ledger)
                    run.agent(role)
                if err.kind == "length" and max_tokens < MAX_TOKENS_CEILING:
                    max_tokens = min(MAX_TOKENS_CEILING, max_tokens * 2)
                    self.issue(role, "razonamiento_sin_respuesta", str(err))
                    run.out(step, f"⚠ se quedó razonando sin responder · reintento con max_tokens={max_tokens}", live=True)
                    continue
                if err.kind == "bad_request" and max_tokens > 4096 and "token" in str(err).lower():
                    max_tokens //= 2
                    self.issue(role, "max_tokens", str(err))
                    run.out(step, f"⚠ el modelo no acepta ese largo · reintento con max_tokens={max_tokens}", live=True)
                    continue
                if err.kind == "too_large" and self.fallback_model and model != self.fallback_model.split(":", 1)[-1]:
                    try:
                        fb_client, fb_model = self.registry.resolve(self.fallback_model)
                    except ModelError as fb_err:
                        self.issue(role, "too_large", f"{err} · sin respaldo: {fb_err}")
                        run.out(step, clip(str(err), 180), ok=False)
                        raise err
                    self.issue(role, "too_large", f"{err} · se usó {self.fallback_model}")
                    self.fallbacks.append({"role": role, "from": self.models[role], "to": self.fallback_model})
                    run.out(step, f"⚠ no cabe en el plan gratis de {short_model(model)} · sigo con {short_model(fb_model)}")
                    client, model = fb_client, fb_model
                    state.model = f"{self.models[role]} → {self.fallback_model}"
                    run.agent(role)
                    step = run.step(role, "Model", short_model(model))
                    continue
                if err.retryable and err.kind not in NO_RETRY_KINDS and attempt < len(RETRY_DELAYS):
                    wait = int(min(120, err.retry_after or RETRY_DELAYS[attempt]))
                    attempt += 1
                    self.issue(role, err.kind, str(err))
                    state.status = "waiting"
                    run.agent(role)
                    run.out(step, f"⚠ {clip(str(err), 90)} · reintento {attempt}/{len(RETRY_DELAYS)} en {wait}s", live=True)
                    await asyncio.sleep(wait)
                    continue
                self.issue(role, err.kind, str(err))
                run.out(step, clip(str(err), 180), ok=False)
                raise
            state.live_out = 0
            state.tokens_in += res.usage.input_tokens
            state.tokens_out += res.usage.output_tokens
            state.calls += 1
            self.count_usage(role, client, model, res.usage, ledger)
            approx = "≈" if res.usage.estimated else ""
            cut = res.finish_reason == "length"
            asked = [skills.tool_arg(tc) for tc in res.tool_calls] if tools and tool_choice != "none" else []
            run.out(step, f"{approx}{fmt_tokens(res.usage.output_tokens)} tokens · {fmt_duration(time.time() - t0)}"
                    + (f" · pide {', '.join(a or '?' for a in asked)}" if asked else "")
                    + (" · cortada por largo" if cut else ""), ok=not cut)
            run.agent(role)
            self.check_budget()
            return res

    async def call_with_evidence(self, role: str, user: str, sources: list[str], rnd: int,
                                 images: list[dict] | None = None, stable: int = 0) -> tuple[str, dict | None, dict]:
        """Llama a un rol que revisa (reviewer, playtester) y exige una cita por cada punto de su rúbrica
        (app/unit/evidencia.py). Si falta alguna o la respuesta no es JSON, es una «revisión incompleta» y se
        le pide otra vez, una sola vez. Devuelve (texto, JSON, cómo quedó la evidencia)."""
        run = self.run
        pts = evidencia.points(role, bool(self.bible))
        text = await self.call(role, user + evidencia.block(role, pts), images=images, stable=stable)
        data = parse_json_obj(text)
        info = {"role": role, "round": rnd, "puntos": [p for p, _ in pts], "faltan": [], "pedida_otra_vez": False}
        if not pts:
            return text, data, info
        absent = evidencia.missing(data, pts, sources)
        if absent:
            info["pedida_otra_vez"] = True
            self.issue(role, "revision_incompleta", f"sin evidencia en {', '.join(absent)}")
            step = run.step(O, "Check", f"evidencia del {role}")
            run.out(step, f"revisión incompleta: sin cita en {', '.join(absent)} · se le pide otra vez", ok=False)
            retry = evidencia.retry_message(role, absent, pts, data is None)
            second = await self.call(role, user + evidencia.block(role, pts), images=images, stable=stable,
                                     followup=[{"role": "assistant", "content": text}, {"role": "user", "content": retry}])
            second_data = parse_json_obj(second)
            if second_data is not None or data is None:
                text, data = second, second_data
            absent = evidencia.missing(data, pts, sources)
            if absent:
                self.issue(role, "revision_incompleta", f"tras pedirla otra vez, sin evidencia en {', '.join(absent)}")
        step = run.step(O, "Check", f"evidencia del {role}")
        cited = len(pts) - len(absent)
        run.out(step, f"{cited} de {len(pts)} puntos con una cita {evidencia.where(role)}"
                + (" · tras pedirla otra vez" if info["pedida_otra_vez"] else "")
                + (f" · sigue sin cita en {', '.join(absent)}: el veredicto cuenta igual" if absent else ""), ok=not absent)
        info["faltan"] = absent
        self.evidence_log.append(info)
        return text, data, info

    # ── flujo ───────────────────────────────────────────────────────
    async def execute(self) -> None:
        run = self.run
        orch = run.agents[O]
        orch.model = "código"
        orch.start()
        run.agent(O)
        run.set_status("running", round=0, max_rounds=self.max_rounds)
        for role in self.all_roles:
            run.agents[role].model = self.models.get(role, "")
            run.agent(role)
        step = run.step(O, "Read", "prompt")
        run.out(step, clip(self.prompt, 120))
        if self.idea_brands:
            run.text(O, f"la idea nombra {', '.join(self.idea_brands)}: el planner toma solo la mecánica", tone="warn")
        if self.mode == "clasico":
            step = run.step(O, "Template", self.run.request.get("clasico_nombre") or self.clasico or "clásico")
            run.out(step, "plantilla editada" if self.run.request.get("clasico_editado") else "plantilla sin cambios")
            opts = self.run.request.get("opciones")
            if opts:
                step = run.step(O, "Options", " · ".join(x for x in (opts.get("dificultad"), opts.get("ritmo"),
                                                                     opts.get("controles"), opts.get("tema")) if x))
                manual = opts.get("personalizado") or []
                omitted = self.run.request.get("criterios_omitidos") or []
                run.out(step, (f"escrito a mano: {', '.join(manual)}" if manual else "todas las secciones de las opciones")
                        + (f" · {len(omitted)} criterio(s) omitido(s)" if omitted else ""))
        if self.mode == "clasico" or self.lookalikes:
            for item in self.lookalikes[:3]:
                run.text(O, clip(("parecido activo · solo para jugar en privado: " if item.get("bloquea") else "aviso: ")
                                 + str(item.get("nota") or ""), 160), tone="warn")
        step = run.step(O, "Method", self.method["nombre"])
        run.out(step, metodos.signature(self.method))
        self.warn_weak_judges()
        working = [r for r in self.order if self.participates(r)]
        step = run.step(O, "Plan", "unidad")
        run.out(step, f"{' → '.join(working)} · máx {self.max_rounds} vueltas")
        for role in self.all_roles:
            if not self.participates(role):
                run.agents[role].status = "off"
                run.agent(role)
                run.text(role, "no participa con este método", tone="muted")
        if not metodos.tester_model(self.method):
            run.text("tester", "con este método es solo el verificador de código: no llama a su modelo", tone="muted")
        if self.extra or self.extra_warnings:
            step = run.step(O, "Agents", "extra")
            kinds = {"notes": "notas", "gate": "filtro"}
            run.out(step, " · ".join(f"{a['id']} ({kinds[a['kind']]}, tras {a['after']})" for a in self.extra)
                    or "ninguno activo", ok=not self.extra_warnings)
            for warning in self.extra_warnings[:4]:
                run.text(O, clip(warning, 130), tone="warn")
        if self.test_hooks:
            step = run.step(O, "Hooks", "advanceTime · render_game_to_text")
            who = ("se piden al planner" if self.method["planner"] == "si" else
                   "van en el spec de la plantilla" if self.mode == "clasico" else "se le piden al developer")
            run.out(step, f"{who} · {self.hooks_reason}")
        step = run.step(O, "Skills", "por rol")
        catalogs = {r: len(i["catalog"]) for r, i in self.skills.items() if i["catalog"]}
        if self.skills_mode == "ninguna":
            run.out(step, "modo ninguna: sin skills, ni siquiera las de siempre")
        elif self.skills_mode in ("bajo_demanda", "mixto"):
            fixed = " · ".join(f"{', '.join(s.name for s in info['loaded'])} ({role})"
                               for role, info in self.skills.items() if info["loaded"])
            run.out(step, f"modo {self.skills_mode.replace('_', ' ')}: catálogo con {skills.TOOL_NAME} en "
                          f"{', '.join(f'{r} ({n})' for r, n in catalogs.items()) or 'ningún rol'}"
                          + (f" · fijas: {fixed}" if fixed else "") + f" · protocolo {self.skills_protocol}")
        elif self.use_skills:
            count = sum(len(s["loaded"]) for s in self.skills.values())
            omitted = sum(len(s["omitted"]) for s in self.skills.values())
            run.out(step, f"{count} skills fijas · ≈{fmt_tokens(sum(s['tokens'] for s in self.skills.values()))} tokens de prompt"
                    + (f" · {omitted} omitida(s)" if omitted else ""), ok=not omitted)
        elif any(s["loaded"] for s in self.skills.values()):
            always = " · ".join(f"{', '.join(s.name for s in info['loaded'])} ({role})"
                                for role, info in self.skills.items() if info["loaded"])
            run.out(step, f"apagadas, salvo las de siempre: {always} · "
                          f"≈{fmt_tokens(sum(s['tokens'] for s in self.skills.values()))} tokens de prompt")
        else:
            run.out(step, "apagadas en esta corrida")

        status, error = "error", None
        try:
            approved = await self.flow()
            status = "approved" if approved else "not_approved"
        except BudgetExceeded as exc:
            status, error = "budget", str(exc)
        except ModelError as exc:
            status, error = "error", str(exc)
        except asyncio.CancelledError:
            status, error = "cancelled", "cancelada por el usuario"
        except Exception as exc:  # noqa: BLE001 - la corrida siempre debe cerrarse con métricas
            status, error = "error", f"{type(exc).__name__}: {exc}"
            (run.folder / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            self.close(status, error)

    async def flow(self) -> bool:
        run = self.run
        if self.lore_texts:
            await self.phase_lore()
        if self.method["planner"] == "si":
            spec = await self.phase_planner()
        elif self.mode == "clasico":
            spec = self.template_spec()
        else:
            spec = ""  # sin planner en «Libertad creativa»: el developer escribe un plan corto en la vuelta 1
        await self.start_plan_notes(spec)
        each_round = self.judging == "cada_vuelta"
        # Con jueces al final o sin jueces, los filtros no juzgan en cada vuelta (los de notas sí corren).
        kinds = ("notes", "gate") if each_round else ("notes",)
        code, version, feedback, failure = "", 0, None, None
        if self.base == "esqueleto":
            code = self.load_skeleton()  # la versión 0: la vuelta 1 la adapta con parches
        rnd, limit = 0, self.max_rounds
        while rnd < limit:
            rnd += 1
            self.current_round = rnd
            run.set_status("running", round=rnd, max_rounds=limit)
            self.pick_developer_model(rnd)
            step = run.step(O, "Route", "developer")
            run.out(step, f"vuelta {rnd}/{limit}" + (" · con feedback" if feedback else "")
                    + (" · una vuelta más tras el juez" if self.extra_round else ""))
            entry: dict = {"round": rnd}
            if self.extra_round:
                entry["vuelta_extra"] = True
            self.history.append(entry)
            self.round_notes = []

            new_code = await self.phase_developer(rnd, spec, code, version, feedback, failure)
            await self.join_plan_notes()  # notas en paralelo: llegan al tester, a los jueces y a la vuelta siguiente
            if not spec and self.dev_plan:
                spec = self.dev_plan
            if not new_code:
                self.issue("developer", "sin_html", "la respuesta no tenía un archivo HTML")
                entry["tester"] = "sin_html"
                feedback, failure = NO_HTML_FEEDBACK, {"fuente": "sin_html", "problemas": [NO_HTML_FEEDBACK]}
                step = run.step(O, "Gate", "developer")
                run.out(step, "sin HTML → developer", ok=False)
                continue
            if not spec:
                spec = self.idea_spec()
            code, version = new_code, rnd
            self.final_version = rnd
            self.version_models[rnd] = self.dev_model_now or self.models["developer"]
            ctx = {"spec": spec, "code": code, "rnd": rnd}

            rejected = await self.run_extras("developer", rnd, ctx, kinds)
            if rejected:
                feedback = rejected["feedback"] + self.notes_block(plan=False)
                failure = self.judge_failure(rejected)
                continue

            step = run.step(O, "Route", "tester")
            run.out(step, f"game_v{rnd}.html")
            test = await self.phase_tester(rnd, spec, code)
            self.tests[rnd] = test["passed"]
            self.track_fixes(rnd, code, test)
            entry["tester"] = "pasa" if test["passed"] else "falla"
            entry["problems"] = len(test["problems"])
            entry["console_errors"] = len(test["browser"].get("errors") or [])
            entry["simulated_s"] = (test["browser"].get("sim") or {}).get("seconds", 0)
            entry["hooks"] = all((test["browser"].get("hooks") or {}).get(h) for h in ("advanceTime", "render_game_to_text"))
            step = run.step(O, "Gate", "tester")
            if not test["passed"]:
                if self.extra_round:
                    # La vuelta más tras el juez solo se acepta si pasa el código: no hay otra.
                    run.out(step, f"falla ({len(test['problems'])} problema(s)) → fin: la vuelta más tras el juez no pasó "
                                  "los criterios del código", ok=False)
                    self.issue(O, "vuelta_extra_falla", f"la versión {rnd}, tras el «no» del juez, no pasó el código")
                    (self.final_verdict or {}).setdefault("vuelta_extra", {}).update({"vuelta": rnd, "pasa": False})
                    break
                run.out(step, f"falla ({len(test['problems'])} problema(s)) → developer", ok=False)
                fixes = self.library_block(rnd)
                feedback = test["feedback"] + fixes + self.notes_block(plan=False)
                failure = {"fuente": "tester", "problemas": test["problems"],
                           "auto": (test.get("criterios") or {}).get("auto") or {}, "arreglos": fixes}
                continue
            ctx["test"] = test
            if self.judging == "ninguno":
                run.out(step, "pasa → fin: con este método aprueba el verificador de código", ok=True)
                await self.run_extras("tester", rnd, ctx, ("notes",))
                return True
            if self.judging == "al_final":
                if self.extra_round:
                    run.out(step, "pasa → fin: la vuelta más tras el juez se acepta si pasa el código, sin volver a juzgar",
                            ok=True)
                    (self.final_verdict or {}).setdefault("vuelta_extra", {}).update({"vuelta": rnd, "pasa": True})
                    self.final_verdict["aprobado"] = True
                    return True
                run.out(step, "pasa → jueces al final", ok=True)
                if await self.final_judges(rnd, spec, code, test, ctx):
                    return True
                if not self.one_more or not self.final_rejection:
                    return False
                # Una vuelta más: el developer recibe lo que dijo el juez; esa versión no se vuelve a juzgar.
                self.extra_round = True
                limit = rnd + 1
                rejection = self.final_rejection
                feedback = rejection["feedback"] + self.notes_block(plan=False)
                failure = self.judge_failure(rejection, "reviewer" if rejection.get("id") is None else None)
                self.final_verdict["vuelta_extra"] = {"vuelta": rnd + 1, "pasa": None}
                continue
            after_tester = [a["id"] for a in self.extra if a["after"] == "tester"]
            run.out(step, f"pasa → {(after_tester or ['reviewer'])[0]}", ok=True)

            rejected = await self.run_extras("tester", rnd, ctx)
            if rejected:
                feedback = rejected["feedback"] + self.notes_block(plan=False)
                failure = self.judge_failure(rejected)
                continue

            review = await self.phase_reviewer(rnd, spec, code, test)
            entry["reviewer"] = {"approved": review["approved"], "score": review["score"]}
            step = run.step(O, "Gate", "reviewer")
            score = f"{review['score']}/10" if review["score"] is not None else "sin puntaje"
            if not review["approved"]:
                run.out(step, f"no aprobado {score} → developer", ok=False)
                feedback = review["feedback"] + self.notes_block(plan=False)
                failure = self.judge_failure(review, "reviewer")
                continue
            after_reviewer = [a["id"] for a in self.extra if a["after"] == "reviewer"]
            run.out(step, f"aprobado {score} → {after_reviewer[0] if after_reviewer else 'fin'}", ok=True)
            ctx["review"] = review

            rejected = await self.run_extras("reviewer", rnd, ctx)
            if rejected:
                feedback = rejected["feedback"] + self.notes_block(plan=False)
                failure = self.judge_failure(rejected)
                continue
            return True

        if not self.extra_round:
            self.issue(O, "max_vueltas", f"sin aprobación tras {self.max_rounds} vueltas")
        # Se entrega la última versión que pasó las pruebas, si la hay.
        passing = [v for v, ok in self.tests.items() if ok]
        if passing:
            self.final_version = max(passing)
        return False

    # ── mejoras opcionales: cascada, versiones y notas en paralelo ──
    def pick_developer_model(self, rnd: int) -> None:
        """Cascada: las primeras `cheap_rounds` vueltas, el modelo barato; después, si la última versión probada no
        pasó los criterios automáticos del código, escala al modelo elegido para el developer y se queda ahí."""
        if not self.cascade or not self.cheap_model:
            return
        run, strong = self.run, self.models["developer"]
        state = run.agents["developer"]
        if rnd == 1:
            self.dev_model_now = self.cheap_model
            state.model = self.cheap_model
            run.agent("developer")
            step = run.step(O, "Cascade", "developer")
            run.out(step, f"empieza con el modelo barato {short_model(self.cheap_model)}; si tras {self.cheap_rounds} "
                          f"vuelta(s) fallan criterios automáticos, sigue con {short_model(strong)}")
            return
        if self.escalated_at is not None or rnd <= self.cheap_rounds:
            return
        prev = self.history[-1] if self.history else {}
        if prev.get("tester") not in ("falla", "sin_html"):
            return  # la última versión pasó el código (o la frenó un juez): sigue el modelo barato
        self.escalated_at = rnd
        self.dev_model_now = strong
        state.model = f"{self.cheap_model} → {strong}"
        run.agent("developer")
        step = run.step(O, "Cascade", "developer")
        run.out(step, f"la vuelta {rnd - 1} no pasó los criterios automáticos con {short_model(self.cheap_model)} · "
                      f"escalo a {short_model(strong)}", ok=False)

    async def start_plan_notes(self, spec: str) -> None:
        """Los agentes de notas que van tras el planner. Con notas en paralelo, no dependen del código: corren a la vez
        que el developer de la vuelta 1 (que no las recibe) y sus notas llegan al tester, a los jueces y a la vuelta 2."""
        notes = [a for a in self.extra if a["after"] == "planner" and a["kind"] == "notes"]
        if not self.notes_parallel or not notes:
            await self.run_extras("planner", 0, {"spec": spec})
            return
        self.notes_log = {"agentes": [a["id"] for a in notes], "en_paralelo": True}
        step = self.run.step(O, "Parallel", "notas")
        self.run.out(step, f"{', '.join(a['id'] for a in notes)} corre(n) a la vez que el developer de la vuelta 1 · sus "
                           "notas llegan al tester, a los jueces y a la vuelta siguiente")
        self.notes_task = asyncio.create_task(self.run_extras("planner", 0, {"spec": spec}, ("notes",)))

    async def join_plan_notes(self) -> None:
        if self.notes_task is not None:
            task, self.notes_task = self.notes_task, None
            t0 = time.time()
            await task
            if self.notes_log is not None:
                self.notes_log["espera_tras_developer_s"] = round(time.time() - t0, 1)

    # ── métodos de desarrollo (app/metodos.py) ──────────────────────
    def judge_failure(self, verdict: dict, source: str | None = None) -> dict:
        """Lo que dejó un juez que no aprobó, para la retroalimentación precisa."""
        return {"fuente": source or verdict.get("id") or "juez", "problemas": verdict.get("problems") or [],
                "instrucciones": verdict.get("instructions") or "", "puntaje": verdict.get("score")}

    def template_spec(self) -> str:
        """Sin planner en «Crea un clásico»: el spec lo arma el orquestador con la plantilla y sus opciones (las
        secciones del prompt), los criterios de la plantilla y del lore y el contrato del estado. Sin modelo."""
        run = self.run
        sections, _ = clasicos.load_sections()
        values = clasicos.from_text(self.prompt, sections)
        name = self.run.request.get("clasico_nombre") or self.clasico or "Juego"
        lines = [f"# {name}", "", "> Spec armado por el orquestador con la plantilla y las opciones elegidas, sin planner."]
        for s in sections:
            value = values.get(s["id"])
            if not value:
                continue
            lines += ["", f"## {s['etiqueta']}", "\n".join(f"- {x}" for x in value) if isinstance(value, list) else str(value)]
        if self.bible:
            lines += ["", "## Lore", "Usa este mundo para el título, los nombres, los textos y una pantalla corta de historia "
                      "(2 o 3 frases, al empezar); no cambia la mecánica, las reglas ni los números:", self.bible]
        lines += ["", "## Estructura técnica", TEMPLATE_TECH, "", "## Criterios de aceptación",
                  *[criterios.spec_line(c) for c in self.all_criteria]]
        spec, _, _ = criterios.ensure_in_spec("\n".join(lines), self.all_criteria, self.state_fields, self.test_functions)
        self.spec_source = "plantilla"
        (run.folder / "spec.md").write_text(spec, encoding="utf-8")
        step = run.step(O, "Write", "spec.md")
        run.out(step, f"armado con la plantilla, sin planner · {spec.count(chr(10)) + 1} líneas · "
                      f"{len(self.all_criteria)} criterios", ok=True)
        return spec

    def idea_spec(self) -> str:
        """Si el developer no escribió un plan (sin planner en «Libertad creativa»), la idea hace de spec."""
        spec = f"# Juego\n\n## Idea del usuario\n{self.prompt}\n"
        if self.all_criteria:
            spec, _, _ = criterios.ensure_in_spec(spec, self.all_criteria, self.state_fields, self.test_functions)
        self.spec_source = "idea"
        (self.run.folder / "spec.md").write_text(spec, encoding="utf-8")
        return spec

    def dev_plan_from(self, text: str) -> str:
        """El plan corto que el developer escribe antes del código (sin planner en «Libertad creativa»)."""
        text = strip_think(text)
        fence = re.search(r"```[ \t]*(?:html|HTML|htm)\b", text)
        head = text[:fence.start()] if fence else text.split("```", 1)[0]
        head = re.sub(r"```[A-Za-z]*", "", head).strip()  # por si lo envolvió en ```markdown
        if not head:
            return ""
        spec = clean_markdown(head)
        if self.all_criteria:
            spec, _, _ = criterios.ensure_in_spec(spec, self.all_criteria, self.state_fields, self.test_functions)
        return spec

    def screenshots(self, rnd: int) -> list[dict]:
        """Las capturas de la prueba automática de una versión, como data URL: durante la partida y al final."""
        import base64
        out = []
        for path, name in ((self.run.folder / f"shot_v{rnd}_juego.png", "durante la partida, tras unos segundos con teclas al azar"),
                           (self.run.folder / f"shot_v{rnd}.png", "al final de la prueba, tras la simulación")):
            if path.exists() and path.stat().st_size:
                out.append({"src": "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii"),
                            "nombre": name, "archivo": path.name})
        return out

    # ── esqueleto y biblioteca de arreglos ──────────────────────────
    def load_skeleton(self) -> str:
        """Base «esqueleto»: el juego mínimo de la plantilla con los números de las opciones y los colores del diseño
        (app/esqueletos.py). Queda como game_v0.html. Si la plantilla no tiene esqueleto, la corrida sigue desde cero."""
        run = self.run
        tipo = clasicos.get(self.clasico)
        code = esqueletos.render(tipo, self.run.request.get("opciones") or None, self.design) if tipo else None
        step = run.step(O, "Read", "esqueleto")
        if not code:
            self.base = "desde_cero"
            self.issue(O, "sin_esqueleto", f"la plantilla {self.clasico} no tiene esqueleto")
            run.out(step, "esta plantilla no tiene esqueleto: el developer escribe desde cero", ok=False)
            return ""
        info = esqueletos.summary(code)
        (run.folder / "game_v0.html").write_text(code, encoding="utf-8")
        self.skeleton = {"plantilla": self.clasico, **info, "adaptado": None}
        self.skeleton_code = code
        run.out(step, f"config/esqueletos/{self.clasico}.html · {info['lineas']} líneas · ≈{fmt_tokens(info['tokens'])} "
                      "tokens · con los números de las opciones → developer", ok=True)
        return code

    def sensitive_names(self) -> set[str]:
        """Nombres del usuario o del lore que no pueden ir a la biblioteca: los de la biblia, el título del spec y lo
        que el usuario escribió a mano (secciones personalizadas y el tema propio)."""
        spec_file = self.run.folder / "spec.md"
        spec = spec_file.read_text(encoding="utf-8") if spec_file.exists() else ""
        return arreglos.sensibles_de_corrida(self.prompt, self.run.request.get("opciones"), self.bible, spec)

    def track_fixes(self, rnd: int, code: str, test: dict) -> None:
        """Biblioteca de arreglos: anota lo que falló en esta versión (criterios automáticos y errores de consola) y, de
        lo que falló en la versión probada anterior, qué pasó ahora. Lo arreglado se guarda en config/arreglos.jsonl
        (solo en «Crea un clásico» y sin el demo), con el cambio que lo arregló."""
        run = self.run
        browser = test.get("browser") or {}
        auto = (self.crit.get(rnd) or {}).get("auto") or {}
        now = arreglos.fallas(auto, browser.get("errors") or [], self.all_criteria)
        self.failing[rnd] = now
        earlier = [v for v in self.failing if v < rnd]
        if not earlier or not self.failing[max(earlier)]:
            return
        prev = max(earlier)
        offered = {o["para"]: o["arreglos"] for o in self.fix_offers if o["vuelta"] == prev}
        fixed = [k for k in self.failing[prev] if arreglos.arreglado(k, auto, browser, now)]
        for key in self.failing[prev]:
            self.fix_follow.append({"vuelta": prev, "siguiente": rnd, "para": key, "ofrecidos": len(offered.get(key) or []),
                                    "arreglos": offered.get(key) or [], "arreglado": key in fixed})
        if not fixed:
            return
        saved: list[str] = []
        demo = str(self.models.get("developer", "")).startswith("demo:") and not arreglos.ACEPTAR_DEMO
        keep = self.cfg.get("guardar_arreglos", True) is not False  # interruptor global (config/unit.json)
        if self.mode != "clasico" or demo or not keep:
            why = ("guardar_arreglos está apagado (config/unit.json)" if not keep else
                   "solo se guardan los de Crea un clásico" if self.mode != "clasico" else "corrida del demo")
            self.fix_discarded += [{"para": k, "motivo": why} for k in fixed]
        else:
            prev_file = run.folder / f"game_v{prev}.html"
            prev_code = prev_file.read_text(encoding="utf-8") if prev_file.exists() else ""
            names = self.sensitive_names()
            for key in fixed:
                record, why = arreglos.crear(
                    self.failing[prev][key], plantilla=self.clasico, anterior=prev_code, nuevo=code,
                    edicion=self.version_edits.get(rnd), criterios=self.all_criteria,
                    modelo=self.models.get("developer", ""), corrida=run.id, versiones=[prev, rnd],
                    sintaxis=self.syntax_errors.get(prev), nombres=names)
                if record and arreglos.guardar(record):
                    saved.append(record["id"])
                    self.fix_saved.append(record["id"])
                else:
                    self.fix_discarded.append({"para": key, "motivo": why or "ya estaba en la biblioteca"})
        step = run.step(O, "Fixes", "biblioteca de arreglos")
        run.out(step, f"{len(fixed)} falla(s) de la versión {prev} se arreglaron en la {rnd} · {len(saved)} guardada(s) en "
                      "config/arreglos.jsonl", ok=True)
        for key in fixed[:3]:
            run.text(O, clip(key.split(":", 1)[1], 110), tone="muted")

    def library_block(self, rnd: int) -> str:
        """Con `biblioteca: si`: hasta 3 arreglos verificados para lo que falló en esta versión, para el developer."""
        if not self.library or not self.failing.get(rnd):
            return ""
        run = self.run
        found = arreglos.sugerir(self.clasico, self.failing[rnd], excluir=run.id)
        by_key: dict[str, list[str]] = {}
        for s in found:
            by_key.setdefault(s["para"], []).append(s["registro"]["id"])
        tokens = sum(s["tokens"] for s in found)
        for key in self.failing[rnd]:
            self.fix_offers.append({"vuelta": rnd, "para": key, "arreglos": by_key.get(key, []),
                                    "tokens": sum(s["tokens"] for s in found if s["para"] == key)})
        self.fix_tokens += tokens
        step = run.step(O, "Fixes", "biblioteca de arreglos")
        if found:
            run.out(step, f"{len(found)} arreglo(s) para {len(by_key)} de {len(self.failing[rnd])} falla(s) · "
                          f"≈{fmt_tokens(tokens)} tokens → developer", ok=True)
        else:
            run.out(step, f"ningún arreglo para {len(self.failing[rnd])} falla(s) · {arreglos.tamano()} en la biblioteca")
        return arreglos.bloque(found)

    def final_no_text(self) -> str:
        """Qué pasa cuando un juez al final no aprueba: fin (veredicto único) o una vuelta más del developer."""
        if self.one_more and not self.extra_round:
            return "developer: una vuelta más con lo que dijo el juez, que se acepta si pasa el código, sin volver a juzgar"
        return "fin: con jueces al final el veredicto es uno solo"

    async def final_judges(self, rnd: int, spec: str, code: str, test: dict, ctx: dict) -> bool:
        """Jueces al final: el código ya pasó sus criterios; el reviewer (y los filtros, salvo con solo_reviewer)
        juzgan una sola vez y su veredicto es el final. Si no aprueban, la corrida termina sin aprobar."""
        run = self.run
        gates = metodos.gates_judge(self.method)
        names = ["reviewer"] + ([a["id"] for a in self.extra if a["kind"] == "gate"] if gates else [])
        step = run.step(O, "Route", "jueces al final")
        run.out(step, f"el código pasó sus criterios en la vuelta {rnd} · juzga{'n' if len(names) > 1 else ''} "
                      f"{', '.join(names)}, una sola vez")
        verdict = {"vuelta": rnd, "jueces": names, "aprobado": False, "rechazo": None, "capturas": 0}
        self.final_verdict = verdict

        def stop(who: str, result: dict) -> bool:
            verdict["rechazo"] = who
            self.final_rejection = result  # con «una vuelta más», lo que dijo el juez va al developer
            self.issue(O, "veredicto_final", f"{who} no aprobó la versión {rnd}")
            return False

        # Los de notas tras el developer ya corrieron en la vuelta; los de tras el tester, todavía no.
        for point, kinds in (("developer", ("gate",)), ("tester", ("notes", "gate"))):
            kinds = kinds if gates else tuple(k for k in kinds if k != "gate")
            rejected = await self.run_extras(point, rnd, ctx, kinds, final=True) if kinds else None
            if rejected:
                return stop(rejected.get("id") or "filtro", rejected)
        review = await self.phase_reviewer(rnd, spec, code, test, final=True)
        verdict["capturas"] = review.get("capturas", 0)
        self.history[-1]["reviewer"] = {"approved": review["approved"], "score": review["score"], "final": True}
        if not review["approved"]:
            step = run.step(O, "Gate", "reviewer")
            score = f"{review['score']}/10" if review["score"] is not None else "sin puntaje"
            run.out(step, f"no aprobado {score} → {self.final_no_text()}", ok=False)
            return stop("reviewer", review)
        step = run.step(O, "Gate", "reviewer")
        run.out(step, f"aprobado {review['score'] if review['score'] is not None else '?'}/10 → fin", ok=True)
        ctx["review"] = review
        rejected = await self.run_extras("reviewer", rnd, ctx, ("notes", "gate") if gates else ("notes",), final=True)
        if rejected:
            return stop(rejected.get("id") or "filtro", rejected)
        verdict["aprobado"] = True
        return True

    # ── fases ───────────────────────────────────────────────────────
    async def phase_planner(self) -> str:
        run, role = self.run, "planner"
        step = run.step(O, "Route", "planner")
        run.out(step, short_model(self.models[role]))
        self.begin(role)
        # allow_continue: con modelos que razonan (Gemini 3.x), el razonamiento puede gastar casi todo max_tokens
        # y el spec se corta a mitad; sin continuar, el developer recibía un spec sin reglas ni puntaje.
        text = await self.call(role, f"Idea del usuario:\n{self.prompt}" + (HOOKS_NOTE if self.test_hooks else "")
                               + criterios.planner_block(self.all_criteria, self.state_fields, self.test_functions,
                                                         self.criteria_title())
                               + lore.planner_block(self.bible), allow_continue=True)
        spec = clean_markdown(text)
        if self.all_criteria:
            # El planner puede agregar criterios, pero no quitar ni cambiar los de la plantilla ni los del lore.
            spec, missing, changed = criterios.ensure_in_spec(spec, self.all_criteria, self.state_fields,
                                                              self.test_functions)
            step = run.step(O, "Check", self.criteria_label())
            fixed = missing + changed
            run.out(step, f"{len(self.all_criteria)} en el spec" + (f" · repuse {len(fixed)}: {', '.join(fixed)}" if fixed else " tal cual"),
                    ok=not fixed)
            if missing:
                self.issue(role, "criterio_quitado", ", ".join(missing))
            if changed:
                self.issue(role, "criterio_cambiado", ", ".join(changed))
        (run.folder / "spec.md").write_text(spec, encoding="utf-8")
        title, criteria = spec_title(spec), spec_criteria(spec)
        step = run.step(role, "Write", "spec.md")
        run.out(step, f"Wrote {spec.count(chr(10)) + 1} lines")
        if title:
            run.text(role, title, tone="title")
        run.text(role, f"{len(criteria)} criterios de aceptación", tone="muted")
        for criterion in criteria[:4]:
            run.text(role, f"· {clip(criterion, 80)}", tone="muted")
        if not criteria:
            self.issue(role, "spec_sin_criterios", "el spec no trae criterios de aceptación")
        # Si cambió marcas, personajes o personas reales de la idea, el planner lo anota bajo el título.
        self.ip_note = next((line.strip().lstrip(">").strip() for line in spec.splitlines()
                             if line.strip().lstrip(">").strip().lower().startswith("propiedad intelectual")), "")
        if self.ip_note:
            run.text(role, clip(self.ip_note, 130), tone="warn")
        self.end(role)
        return spec

    async def phase_lore(self) -> None:
        """La biblia de lore: la que el usuario ya revisó o, si no la hay, la escribe el lorista ahora."""
        run, role = self.run, "lorista"
        step = run.step(O, "Read", "textos de lore")
        run.out(step, f"{len(self.lore_texts)} texto(s) · {self.lore.get('caracteres', 0):,} caracteres · solo en la carpeta de la corrida".replace(",", "."))
        if not self.lore.get("derechos"):
            run.text(O, "sin confirmar los derechos del texto: el juego queda para jugar en privado", tone="warn")
        self.begin(role)
        if self.bible:
            before = self.lore.get("tokens_previos") or {}
            agent = run.agents[role]
            agent.tokens_in += int(before.get("entrada") or 0)
            agent.tokens_out += int(before.get("salida") or 0)
            agent.calls += int(before.get("llamadas") or 0)
            step = run.step(role, "Read", "biblia revisada por el usuario")
            run.out(step, f"{len(self.bible)} caracteres · la escribió antes de crear el juego"
                    + (f" (≈{fmt_tokens(int(before.get('entrada') or 0) + int(before.get('salida') or 0))} tokens)" if before else ""))
        else:
            texts = [{"nombre": f"texto {i}", "texto": t} for i, t in enumerate(self.lore_texts, 1)]
            result = await lore.make_bible(lambda user: self.call(role, user), texts, check=self.lookalike_check)
            self.bible = result["biblia"]
            self.bible_rewritten = result["reescrita"]
            self.bible_lookalikes = result["parecidos"]
            step = run.step(role, "Write", "biblia.md")
            run.out(step, f"{len(self.bible)} caracteres · {result['partes']} parte(s)" + (" · recortada" if result["recortada"] else ""),
                    ok=bool(self.bible))
            if result["marcas"]:
                run.text(role, f"la biblia nombra {', '.join(result['marcas'])}: el planner los cambia", tone="warn")
            if result["reescrita"]:
                step = run.step(O, "Check", "parecidos en la biblia")
                run.out(step, f"traía {diseno.palabras(result['parecidos_antes'])} · se le pidió al lorista que la cambie"
                        + ("" if self.bible_lookalikes else " · la cambió"), ok=not self.bible_lookalikes)
        if self.bible and not self.bible_rewritten and not self.bible_lookalikes:
            # La biblia que revisó el usuario no se reescribe (es suya), pero cuenta para publicar.
            self.bible_lookalikes = self.lookalike_check(self.bible)
        if self.bible_lookalikes:
            run.text(O, clip(f"la biblia sigue con {diseno.palabras(self.bible_lookalikes)}: solo para jugar en privado · "
                             f"{self.bible_lookalikes[0]['nota']}", 200), tone="warn")
        (run.folder / "biblia.md").write_text(self.bible, encoding="utf-8")
        for line in self.bible.splitlines()[:3]:
            run.text(role, clip(line, 120), tone="muted")
        self.lore_criteria = lore.criteria(self.bible)
        if self.lore_criteria:
            step = run.step(O, "Check", "criterios del lore")
            run.out(step, " · ".join(c["id"] for c in self.lore_criteria) + " · los mide el código en el texto del juego")
        self.end(role)

    def precise_request(self, rnd: int, prev_code: str, prev_version: int, failure: dict, patches: bool) -> tuple[str, bool]:
        """Retroalimentación precisa: solo lo que falló y la parte del código implicada (app/unit/retro.py). Con
        archivo completo, va el código entero porque el developer tiene que devolverlo; si no se encuentra la parte
        implicada, también. Devuelve (pedido, si va el código completo)."""
        run, role = self.run, "developer"
        items, hints, line_numbers = retro.failed_items(failure, self.all_criteria)
        hints = list(dict.fromkeys(hints + [h for text in items for h in retro.code_hints(text, prev_code)]))
        fragment, shown = retro.excerpt(prev_code, hints, line_numbers) if patches else ("", 0)
        full = not patches or not fragment
        step = run.step(role, "Read", "lo que falló")
        run.out(step, f"{len(items)} punto(s) · " + (f"{shown} líneas del código implicadas ({', '.join(hints[:4])}"
                                                      f"{'…' if len(hints) > 4 else ''})" if not full else
                                                      "con el código completo" + ("" if not patches else
                                                                                  ": no encontré la parte implicada")))
        for item in items[:3]:
            run.text(role, clip(item, 110), tone="muted")
        self.retro_log.append({"vuelta": rnd, "fuente": failure.get("fuente"), "puntos": len(items),
                               "nombres": hints[:12], "lineas_mostradas": shown if not full else None,
                               "lineas_codigo": prev_code.count("\n") + 1, "codigo_completo": full})
        user = retro.message(prev_version, failure, items, prev_code, fragment, full)
        if failure.get("arreglos"):  # biblioteca de arreglos: hasta 3 que funcionaron en otras corridas
            user += failure["arreglos"].strip("\n") + "\n\n"
        return user + (parches.FORMAT if patches else "Devuelve el archivo HTML completo, con los arreglos."), full

    async def apply_patches(self, rnd: int, text: str, user: str, prev_code: str, prev_version: int,
                            code_sent: bool, system_extra: str, stable: int | list[int] = 0) -> str:
        """Ediciones por parches: aplica los bloques de buscar y reemplazar. Si alguno no aplica, se le pide al
        developer el archivo completo, una sola vez. Si respondió con el archivo completo, se usa tal cual."""
        run, role = self.run, "developer"
        blocks = parches.parse(text)
        log = {"vuelta": rnd, "bloques": len(blocks), "aplicado": False, "fallas": [],
               "archivo_completo_pedido": False, "archivo_en_vez_de_parches": False}
        self.patch_log.append(log)
        if blocks:
            (run.folder / f"parches_v{rnd}.txt").write_text(
                "\n\n".join(f"<<<<<<< BUSCAR\n{b['buscar']}\n=======\n{b['reemplazar']}\n>>>>>>> REEMPLAZAR" for b in blocks),
                encoding="utf-8")
        if not blocks:
            code = extract_html(text)
            if code:
                log["archivo_en_vez_de_parches"] = True
                run.text(role, "mandó el archivo completo en vez de parches: se usa tal cual", tone="warn")
            return code
        new_code, failures, how = parches.apply(prev_code, blocks)
        if not failures:
            log["aplicado"] = True
            self.version_edits[rnd] = {"formato": "parches", "bloques": blocks}
            step = run.step(role, "Patch", f"game_v{prev_version}.html")
            loose = [h for h in how if h != "exacto"]
            run.out(step, f"{len(blocks)} cambio(s) de buscar y reemplazar aplicados"
                    + (f" · {len(loose)} {loose[0]}" if loose else ""), ok=True)
            return new_code
        log["fallas"] = failures
        log["archivo_completo_pedido"] = True
        self.issue(role, "parche_no_aplica", "; ".join(f"bloque {f['bloque']}: {f['motivo']}" for f in failures))
        step = run.step(role, "Patch", f"game_v{prev_version}.html")
        run.out(step, f"{len(failures)} de {len(blocks)} bloque(s) no aplican ({failures[0]['motivo']}) · "
                      "pido el archivo completo, una vez", ok=False)
        retry = parches.failed_message(failures, len(blocks), None if code_sent else prev_code, prev_version)
        second = await self.call(role, user, allow_continue=True, system_extra=system_extra, stable=stable,
                                 followup=[{"role": "assistant", "content": text}, {"role": "user", "content": retry}])
        return extract_html(second)

    async def phase_developer(self, rnd: int, spec: str, prev_code: str, prev_version: int, feedback: str | None,
                              failure: dict | None = None) -> str:
        run, role = self.run, "developer"
        self.begin(role)
        # Método de desarrollo: parches desde la vuelta 2, retroalimentación precisa y, sin planner en «Libertad
        # creativa», un plan corto antes del código en la primera llamada.
        # Con base «esqueleto», la vuelta que parte de la versión 0 adapta el esqueleto con parches, sea cual sea `ediciones`.
        skeleton_round = bool(prev_code) and prev_version == 0
        patches = bool(prev_code) and (self.method["ediciones"] == "parches" or skeleton_round)
        precise = (bool(prev_code) and not skeleton_round and self.method["retroalimentacion"] == "precisa"
                   and failure is not None)
        plan_first = not prev_code and not spec
        system_extra = ((SKELETON_SYSTEM_NOTE if skeleton_round else parches.SYSTEM_NOTE) if patches else
                        PLAN_SYSTEM_NOTE if plan_first else "")
        code_sent = True
        # Lo que se repite entre vueltas va primero (spec y notas; en la vuelta del esqueleto, también el esqueleto):
        # con Anthropic va a la caché de prompts (`stable`). El texto es el mismo de siempre.
        head = f"SPEC DEL JUEGO:\n\n{spec}\n{self.notes_block(current=False)}\n"
        stable: int | list[int] = 0
        if skeleton_round:
            step = run.step(role, "Read", "game_v0.html (esqueleto)")
            run.out(step, f"{prev_code.count(chr(10)) + 1} líneas · lo adapta al spec con parches")
            again = ""
            if feedback:
                again = ("Tu respuesta anterior no traía bloques de buscar y reemplazar que se pudieran usar.\n\n"
                         if feedback.startswith(NO_HTML_FEEDBACK[:40]) else f"{feedback}\n\n")
            skeleton = head + f"{SKELETON_INTRO}\n```html\n{prev_code}\n```\n\n"
            user = skeleton + f"{SKELETON_TASK}{again}{parches.FORMAT}"
            stable = [len(head), len(skeleton)]
        elif precise:
            user, code_sent = self.precise_request(rnd, prev_code, prev_version, failure, patches)
        elif prev_code:
            step = run.step(role, "Read", "feedback")
            bullets = [l[2:] for l in (feedback or "").splitlines() if l.startswith("- ")]
            run.out(step, f"{len(bullets)} punto(s) a corregir" if bullets else clip(feedback or "", 80))
            for bullet in bullets[:3]:
                run.text(role, clip(bullet, 110), tone="muted")
            stable = len(head)
            user = (
                head
                + f"CÓDIGO ACTUAL (game_v{prev_version}.html):\n```html\n{prev_code}\n```\n\n"
                f"FEEDBACK A CORREGIR:\n{feedback}\n\n"
                + ("Corrige todos los puntos.\n\n" + parches.FORMAT if patches else
                   "Corrige todos los puntos y devuelve el archivo HTML completo.")
            )
        elif plan_first:
            step = run.step(role, "Read", "idea")
            run.out(step, "sin planner: escribe un plan corto y el código en la misma llamada")
            user = (f"IDEA DEL USUARIO:\n{self.prompt}" + (DEV_HOOKS_NOTE if self.test_hooks else "")
                    + criterios.planner_block(self.all_criteria, self.state_fields, self.test_functions,
                                              self.criteria_title())
                    + lore.planner_block(self.bible) + self.notes_block(current=False) + PLAN_FIRST)
            if feedback:
                user += f"\n\n{feedback}"
        else:
            step = run.step(role, "Read", "spec.md")
            run.out(step, f"{spec.count(chr(10)) + 1} líneas · {len(spec_criteria(spec))} criterios")
            user = head + "Escribe el juego completo."
            stable = len(head)
            if feedback:
                user += f"\n\n{feedback}"
        if self.parallel_n > 1 and rnd == 1:
            # Versiones paralelas: N respuestas a la vez, con temperaturas distintas; se queda la que más cumple.
            text, code = await self.parallel_versions(rnd, spec, user, prev_code, prev_version, patches, plan_first,
                                                      code_sent, system_extra, stable)
        else:
            text = await self.call(role, user, allow_continue=True, system_extra=system_extra, stable=stable)
            if plan_first:
                self.save_dev_plan(text)
            code = (await self.apply_patches(rnd, text, user, prev_code, prev_version, code_sent, system_extra, stable)
                    if patches else extract_html(text))
        if not code:
            run.text(role, "la respuesta no trae un archivo HTML", tone="error")
            self.end(role)
            return ""
        self.version_edits.setdefault(rnd, {"formato": "archivo"})
        if skeleton_round and self.skeleton is not None:
            self.skeleton["adaptado"] = {"vuelta": rnd, "como": "parches" if self.version_edits[rnd]["formato"] == "parches"
                                         else "archivo completo"}
        name = f"game_v{rnd}.html"
        (run.folder / name).write_text(code, encoding="utf-8")
        if prev_code:
            rows, more, added, removed = diff_rows(prev_code, code)
            step = run.step(role, "Edit", name)
            run.out(step, f"Updated {added + removed} lines (+{added} −{removed})")
            if rows:
                run.diff(role, rows, more)
        else:
            step = run.step(role, "Write", name)
            run.out(step, f"Wrote {code.count(chr(10)) + 1} lines")
        run.emit("run", "artifact", file=f"/runs/{run.id}/{name}", version=rnd, label=f"v{rnd} · en pruebas")
        self.end(role)
        return code

    def save_dev_plan(self, text: str) -> None:
        """Sin planner en «Libertad creativa»: el plan corto del developer queda como spec.md."""
        run, role = self.run, "developer"
        self.dev_plan = self.dev_plan_from(text)
        if not self.dev_plan:
            return
        self.spec_source = "plan del developer"
        (run.folder / "spec.md").write_text(self.dev_plan, encoding="utf-8")
        step = run.step(role, "Write", "spec.md")
        run.out(step, f"plan corto · {self.dev_plan.count(chr(10)) + 1} líneas · {len(spec_criteria(self.dev_plan))} criterios")
        if spec_title(self.dev_plan):
            run.text(role, spec_title(self.dev_plan), tone="title")
        if not spec_criteria(self.dev_plan):
            self.issue(role, "spec_sin_criterios", "el plan del developer no trae criterios de aceptación")

    async def parallel_versions(self, rnd: int, spec: str, user: str, prev_code: str, prev_version: int, patches: bool,
                                plan_first: bool, code_sent: bool, system_extra: str,
                                stable: int | list[int] = 0) -> tuple[str, str]:
        """Versiones paralelas (vuelta 1): el mismo pedido N veces a la vez, con temperaturas distintas. El código
        verifica cada versión (chequeos estáticos, navegador y criterios automáticos) y se queda la que cumple más
        criterios automáticos; si empatan, la de menos problemas del verificador y, después, la que gastó menos
        tokens. Una versión cuyos parches no aplican no cuenta; si ninguna sirve, se sigue con la primera como si
        fuera la única (con el pedido del archivo completo). Devuelve (respuesta, código) de la elegida."""
        run, role = self.run, "developer"
        temps = metodos.temperatures(self.method, self.role_cfg(role).get("temperature"))
        letters = "abc"[:len(temps)]
        step = run.step(O, "Parallel", f"{len(temps)} versiones")
        shown = " · ".join(f"{letter} {temp if temp is not None else 'del rol'}" for letter, temp in zip(letters, temps))
        run.out(step, f"temperaturas {shown} · el código las verifica y me quedo con la que cumple más criterios automáticos")
        ledgers = [{"input": 0, "output": 0, "calls": 0} for _ in temps]
        results = await asyncio.gather(*(self.call(role, user, allow_continue=True, system_extra=system_extra,
                                                   temperature=t, ledger=led, stable=stable)
                                         for t, led in zip(temps, ledgers)),
                                       return_exceptions=True)
        for res in results:
            if isinstance(res, (BudgetExceeded, asyncio.CancelledError)):
                raise res
        if all(isinstance(res, BaseException) for res in results):
            raise results[0]
        model = self.dev_model_now or self.models[role]
        cands: list[dict] = []
        for letter, temp, led, res in zip(letters, temps, ledgers, results):
            c = {"letra": letter, "temperatura": temp, "modelo": model, "tokens": led["input"] + led["output"],
                 "tokens_entrada": led["input"], "tokens_salida": led["output"], "llamadas": led["calls"],
                 "texto": "", "codigo": "", "plan": "", "bloques": None, "error": None}
            if isinstance(res, BaseException):
                c["error"] = clip(f"{type(res).__name__}: {res}", 200)
            else:
                c["texto"] = res
                c["plan"] = self.dev_plan_from(res) if plan_first else ""
                blocks = parches.parse(res) if patches else []
                if blocks:
                    new, failures, _ = parches.apply(prev_code, blocks)
                    if failures:
                        c["error"] = f"{len(failures)} de {len(blocks)} parche(s) no aplican ({failures[0]['motivo']})"
                    else:
                        c["codigo"], c["bloques"] = new, blocks
                else:
                    c["codigo"] = extract_html(res)
                    if not c["codigo"]:
                        c["error"] = "sin archivo HTML"
            cands.append(c)
        valid = [c for c in cands if c["codigo"]]
        checked = await asyncio.gather(*(self.verify_candidate(rnd, c["letra"], c["codigo"], c["plan"] or spec)
                                         for c in valid))
        for c, v in zip(valid, checked):
            c.update(v)
        ranked = sorted(valid, key=lambda c: (-c["pasan"], c["problemas"], c["tokens"]))
        keys = ("letra", "temperatura", "modelo", "tokens", "tokens_entrada", "tokens_salida", "llamadas", "archivo",
                "pasan", "fallan", "medidos", "problemas", "errores_consola", "error")
        for c in cands:
            step = run.step(O, "Parallel", f"versión {c['letra']}")
            if c["codigo"]:
                run.out(step, f"{c['pasan']} de {c['medidos']} criterios automáticos · {c['problemas']} problema(s) · "
                              f"{fmt_tokens(c['tokens'])} tokens · temperatura {c['temperatura']}",
                        ok=bool(ranked) and c is ranked[0])
            else:
                run.out(step, f"no sirve: {c['error']} · {fmt_tokens(c['tokens'])} tokens", ok=False)
        self.parallel_log = {"n": len(temps), "vuelta": rnd, "elegida": ranked[0]["letra"] if ranked else None,
                             "regla": "más criterios automáticos; si empatan, menos problemas del verificador y menos tokens",
                             "candidatas": [{k: c.get(k) for k in keys} for c in cands]}
        if not ranked:
            first = next(c for c in cands if c["texto"])
            step = run.step(O, "Parallel", "ninguna sirve")
            run.out(step, f"sigo con la versión {first['letra']} como si fuera la única", ok=False)
            if plan_first:
                self.save_dev_plan(first["texto"])
            code = (await self.apply_patches(rnd, first["texto"], user, prev_code, prev_version, code_sent, system_extra)
                    if patches else extract_html(first["texto"]))
            return first["texto"], code
        win = ranked[0]
        step = run.step(O, "Parallel", f"elijo la versión {win['letra']}")
        run.out(step, f"{win['pasan']} de {win['medidos']} criterios automáticos → game_v{rnd}.html", ok=True)
        if plan_first:
            self.save_dev_plan(win["texto"])
        if patches:
            blocks = win["bloques"] or []
            self.patch_log.append({"vuelta": rnd, "bloques": len(blocks), "aplicado": bool(blocks), "fallas": [],
                                   "archivo_completo_pedido": False, "archivo_en_vez_de_parches": not blocks})
            if blocks:
                self.version_edits[rnd] = {"formato": "parches", "bloques": blocks}
                (run.folder / f"parches_v{rnd}.txt").write_text("\n\n".join(
                    f"<<<<<<< BUSCAR\n{b['buscar']}\n=======\n{b['reemplazar']}\n>>>>>>> REEMPLAZAR" for b in blocks),
                    encoding="utf-8")
                step = run.step(role, "Patch", f"game_v{prev_version}.html")
                run.out(step, f"{len(blocks)} cambio(s) de buscar y reemplazar aplicados (versión {win['letra']})", ok=True)
        return win["texto"], win["codigo"]

    @property
    def measured_criteria(self) -> list[dict]:
        """Los criterios que se miden con el estado del juego en el navegador (los del lore miran el texto)."""
        return self.criteria + self.general_criteria

    def browser_plan(self) -> tuple[list[int] | None, list[dict] | None]:
        """Cuándo leer el estado y qué partidas de prueba hacer en el navegador, según los criterios que se miden así."""
        crit = self.measured_criteria
        if not crit:
            return None, None
        return criterios.snapshot_times(crit, self.simulate_s), criterios.action_groups(crit)

    async def verify_candidate(self, rnd: int, letter: str, code: str, spec: str) -> dict:
        """Verifica una versión paralela como el verificador de código (sin modelo y sin el panel del tester)."""
        folder = self.run.folder
        name = f"game_v{rnd}_{letter}.html"
        (folder / name).write_text(code, encoding="utf-8")
        static = await asyncio.to_thread(checks.static_checks, code, folder, f"{rnd}{letter}")
        snaps, groups = self.browser_plan()
        browser = await asyncio.to_thread(checks.run_browser, folder / name, folder / f"browser_v{rnd}_{letter}.json",
                                          folder / f"shot_v{rnd}_{letter}.png", realtime_s=self.realtime_s,
                                          simulate_s=self.simulate_s, snapshots=snaps, actions=groups,
                                          timeout=90 + 10 * len(groups or []))
        require_hooks = re.search(r"advance_?time", spec, re.I) is not None
        problems = static["problems"] + checks.browser_problems(browser, require_hooks)
        auto = (criterios.evaluate(self.all_criteria, (browser.get("state_text") or {}).get("snapshots") or [],
                                   browser.get("acciones"), visible=marcas.visible_text(code), browser=browser)
                if self.all_criteria else {})
        values = [r["auto"] for r in auto.values()]
        fails = values.count("falla")
        return {"archivo": name, "pasan": values.count("pasa"), "fallan": fails, "medidos": values.count("pasa") + fails,
                "problemas": len(problems) + (fails if self.auto_blocks else 0),
                "errores_consola": len(browser.get("errors") or [])}

    async def phase_tester(self, rnd: int, spec: str, code: str) -> dict:
        run, role = self.run, "tester"
        self.begin(role)
        name = f"game_v{rnd}.html"

        # 1) Chequeos estáticos (código).
        step = run.step(role, "Bash", f"static-check {name}")
        static = await asyncio.to_thread(checks.static_checks, code, run.folder, rnd)
        self.syntax_errors[rnd] = list(static["syntax"]["errors"])
        static_only = [p for p in static["problems"] if p not in static["syntax"]["errors"]]
        if static_only:
            run.out(step, f"{len(static_only)} problema(s)", ok=False)
            for problem in static_only[:3]:
                run.text(role, clip(problem, 130), tone="error")
        else:
            run.out(step, "canvas · sin assets externos · html completo", ok=True)
        brands = static.get("brands") or []
        self.game_brands[rnd] = brands
        # Parecidos con un clásico en todo el juego: textos, nombres de variables y comentarios.
        lookalikes = self.lookalike_check(code, codigo=True)
        self.game_lookalikes[rnd] = lookalikes
        if self.lookalikes_on:
            step = run.step(role, "Grep", "parecidos con un clásico")
            if lookalikes:
                run.out(step, f"el código trae {diseno.palabras(lookalikes)} · el juego no se puede publicar", ok=False)
                run.text(role, clip(lookalikes[0]["nota"], 130), tone="warn")
                self.issue(role, "parecido_juego", diseno.palabras(lookalikes))
            else:
                run.out(step, "ninguno en textos, variables ni comentarios", ok=True)
        if self.lore_index:
            found = lore.copies(marcas.visible_text(code), self.lore_index)
            self.game_copies[rnd] = found
            step = run.step(role, "Grep", "copia del texto subido")
            if found:
                run.out(step, f"{len(found)} fragmento(s) de 10 o más palabras seguidas · el juego no se puede publicar", ok=False)
                for frag in found:
                    run.text(role, clip(f"«{frag}»", 120), tone="error")
                self.issue(role, "copia_lore", " | ".join(found))
            else:
                run.out(step, "ningún fragmento de 10 palabras seguidas", ok=True)
        if brands:
            step = run.step(role, "Grep", "marcas")
            run.out(step, f"advertencia: los textos nombran {', '.join(brands)} · lo decide el reviewer")
            self.issue(role, "marca", ", ".join(brands))
        if static["syntax"]["available"]:
            step = run.step(role, "Bash", "node --check")
            errors = static["syntax"]["errors"]
            if errors:
                run.out(step, clip(errors[0], 130), ok=False)
            else:
                run.out(step, f"sintaxis OK ({static['syntax']['scripts']} script(s))", ok=True)

        # 2) Navegador sin interfaz (código).
        step = run.step(role, "Bash", f"browser {name}")
        run.out(step, "abriendo navegador sin interfaz y jugando…", live=True)
        shot = run.folder / f"shot_v{rnd}.png"
        snaps, groups = self.browser_plan()
        browser = await asyncio.to_thread(checks.run_browser, run.folder / name, run.folder / f"browser_v{rnd}.json", shot,
                                          realtime_s=self.realtime_s, simulate_s=self.simulate_s, snapshots=snaps,
                                          actions=groups, timeout=90 + 10 * len(groups or []))
        # Si el spec pide los ganchos de prueba, que falten es un bug que vuelve al developer.
        require_hooks = re.search(r"advance_?time", spec, re.I) is not None
        b_problems = checks.browser_problems(browser, require_hooks)
        if not browser.get("available"):
            run.out(step, f"no disponible · {clip(browser.get('reason', ''), 80)} · solo chequeos estáticos")
            self.issue(role, "sin_navegador", browser.get("reason", ""))
        else:
            errors = browser.get("errors", [])
            run.out(step, f"{len(errors)} error(es) en consola" if errors else "0 errores en consola", ok=not errors)
            for err in errors[:3]:
                run.text(role, clip(err["msg"], 130), tone="error")
            canvas = browser.get("canvas")
            step = run.step(role, "Bash", "simulate input")
            if canvas:
                motion = "anima" if browser.get("animates") else "estático"
                reacts = "responde" if browser.get("reacts") else "no responde"
                ok = canvas.get("colors", 0) > 1 and (browser.get("animates") or browser.get("reacts"))
                run.out(step, f"canvas {canvas['w']}×{canvas['h']} · {motion} · {reacts} a {browser.get('inputs', 0)} inputs", ok=bool(ok))
            else:
                run.out(step, "sin canvas que probar", ok=False)
            if canvas:
                self.log_simulation(browser, require_hooks)
            if shot.exists():
                run.emit(role, "image", src=f"/runs/{run.id}/{shot.name}", alt=f"captura de {name}")

        problems = static["problems"] + b_problems
        report = checks.report_text(static, browser)
        if lookalikes:
            report += ("\n- ADVERTENCIA DE PARECIDO: el código (textos, nombres de variables o comentarios) usa "
                       + ", ".join(f"«{w}»" for w in diseno.palabras(lookalikes).split(", "))
                       + ". " + " ".join(p["nota"] for p in lookalikes)
                       + " Mientras siga así, el juego queda para jugar en privado.")
        if self.game_copies.get(rnd):
            report += ("\n- ADVERTENCIA DE COPIA: los textos del juego repiten 10 o más palabras seguidas del texto que "
                       "subió el usuario: " + "; ".join(f"«{f}»" for f in self.game_copies[rnd])
                       + ". Hay que reescribirlos con otras palabras.")
        auto = (criterios.evaluate(self.all_criteria, (browser.get("state_text") or {}).get("snapshots") or [],
                                   browser.get("acciones"), visible=marcas.visible_text(code), browser=browser)
                if self.all_criteria else {})
        self.crit[rnd] = {"auto": auto, "tester": {}, "agents": {}}
        if self.all_criteria:
            values = [r["auto"] for r in auto.values()]
            step = run.step(role, "Check", f"{self.criteria_label()} ({len(self.all_criteria)})")
            run.out(step, f"automático: {values.count('pasa')} pasan · {values.count('falla')} fallan · "
                          f"{values.count(None)} los juzga el modelo", ok=not values.count("falla"))
            for cid, r in auto.items():
                if r["auto"] == "falla":
                    run.text(role, clip(f"[{cid}] {r['detalle']}", 130), tone="error")

        # Criterios automáticos que fallan: con falla_automatica_bloquea, son problemas del tester. El modelo
        # igual se llama (si el código no encontró otras fallas) para que juzgue los criterios «codigo».
        crit_problems = [f"criterio {'del lore' if cid.startswith('lore-') else 'general' if cid.startswith('gen-') else 'de la plantilla'} [{cid}] falla en "
                         f"la prueba automática: {r['detalle']}"
                         for cid, r in auto.items() if r["auto"] == "falla"] if self.auto_blocks else []

        # 3) Veredicto del modelo, solo si el código no encontró fallas.
        if problems:
            run.text(role, "veredicto por código: no se llama al modelo", tone="muted")
        elif not metodos.tester_model(self.method):
            run.text(role, "con este método decide el verificador de código: no se llama al modelo", tone="muted")
        else:
            crit_block = criterios.tester_block(self.all_criteria, auto)
            head = f"SPEC Y CRITERIOS DE ACEPTACIÓN:\n\n{spec}\n\n"  # se repite en cada vuelta (caché de Anthropic)
            user = (
                head
                + f"REPORTE AUTOMÁTICO:\n{report}\n{self.notes_block()}\n"
                + (f"{crit_block}\nAgrega a tu JSON{criterios.CRITERIA_FORMAT}.\n\n" if crit_block else "")
                + f"CÓDIGO ({name}):\n```html\n{code}\n```"
            )
            text = await self.call(role, user, stable=len(head))
            data = parse_json_obj(text)
            self.crit[rnd]["tester"] = criterios.read_verdicts(data, self.all_criteria)
            if data is None:
                self.issue(role, "json_invalido", strip_think(text))
                run.text(role, "respuesta sin JSON válido · se usa el resultado automático", tone="warn")
            elif not str(data.get("veredicto", "pasa")).strip().lower().startswith("pas"):
                bugs = [clip(str(b), 300) for b in (data.get("bugs") or []) if str(b).strip()][:8]
                problems += bugs or ["el tester marcó falla sin detallar bugs"]
                for bug in bugs[:3]:
                    run.text(role, clip(bug, 130), tone="error")
            elif data.get("notas"):
                run.text(role, clip(str(data["notas"]), 130), tone="muted")
        if crit_problems:
            step = run.step(role, "Gate", "criterios automáticos")
            run.out(step, f"{len(crit_problems)} criterio(s) fallan → falla (falla_automatica_bloquea)", ok=False)
            problems += [p for p in crit_problems if p not in problems]

        passed = not problems
        step = run.step(role, "Write", f"test_v{rnd}.json")
        run.out(step, "pasa" if passed else f"falla · {len(problems)} problema(s)", ok=passed)
        result = {"passed": passed, "problems": problems, "report": report, "static": static, "browser": browser,
                  "criterios": self.crit.get(rnd)}
        (run.folder / f"test_v{rnd}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["feedback"] = (
            "El tester ejecutó el juego en un navegador sin interfaz y encontró estos problemas:\n"
            + "\n".join(f"- {p}" for p in problems)
        )
        self.end(role)
        return result

    def log_simulation(self, browser: dict, require_hooks: bool) -> None:
        run, role = self.run, "tester"
        hooks = browser.get("hooks") or {}
        sim = browser.get("sim")
        step = run.step(role, "Bash", f"advanceTime({self.simulate_s:g} s)")
        if sim:
            text = f"{sim['seconds']:g} s simulados en {sim['real_s']:g} s · {sim.get('errors', 0)} error(es)"
            if sim.get("error"):
                text = f"falló a los {sim['seconds']:g} s: {clip(sim['error'], 90)}"
            elif sim.get("slow"):
                text += " · demasiado lento"
            run.out(step, text, ok=not (sim.get("error") or sim.get("slow") or sim.get("errors")))
        else:
            missing = [h for h in ("advanceTime", "render_game_to_text") if not hooks.get(h)]
            run.out(step, f"el juego no expone {', '.join(missing)} · solo {self.realtime_s:g} s de juego real",
                    ok=False if require_hooks else None)
        state = browser.get("state_text") or {}
        if state.get("end"):
            step = run.step(role, "Read", "render_game_to_text()")
            run.out(step, f"{len(state['end'])} caracteres · el estado {'cambió' if state.get('changed') else 'no cambió'}",
                    ok=bool(state.get("changed")))
            run.text(role, clip(state["end"].replace("\n", " "), 130), tone="muted")

    async def phase_reviewer(self, rnd: int, spec: str, code: str, test: dict, final: bool = False) -> dict:
        """El reviewer. Con `final` (jueces al final) juzga una sola vez y, si su modelo acepta imágenes
        (config/metodos.json → imagenes), recibe también las capturas de la prueba automática."""
        run, role = self.run, "reviewer"
        self.begin(role)
        name = f"game_v{rnd}.html"
        step = run.step(role, "Read", name)
        run.out(step, f"{code.count(chr(10)) + 1} líneas · tester: pasa" + (" · juzga una sola vez, al final" if final else ""))
        state = checks.state_text(test["browser"])
        if state:
            step = run.step(role, "Read", "render_game_to_text")
            run.out(step, f"estado del juego · {len(state)} caracteres")
        images = None
        if final:
            model_id = self.models.get(role, "")
            shots = self.screenshots(rnd)
            step = run.step(role, "Read", "capturas")
            if not shots:
                run.out(step, "la prueba automática no dejó capturas · juzga con el estado en texto")
            elif not metodos.accepts_images(model_id):
                run.out(step, f"{short_model(model_id)} no acepta imágenes (config/metodos.json) · juzga con el estado en texto")
            else:
                images = shots
                run.out(step, f"{len(shots)} imagen(es): {', '.join(s['archivo'] for s in shots)}", ok=True)
        if self.bible:
            step = run.step(role, "Read", "biblia.md")
            run.out(step, f"biblia de lore · {len(self.bible)} caracteres · revisa si el juego la respeta")
        head = f"SPEC DEL JUEGO:\n\n{spec}\n\n"  # se repite en cada vuelta (caché de Anthropic)
        user = (
            head
            + f"REPORTE DEL TESTER:\n{test['report']}\n\n"
            + (f"ESTADO DEL JUEGO (render_game_to_text, durante la prueba automática):\n{state}\n\n" if state else "")
            + (f"BIBLIA DE LORE (el mundo que el usuario quiere en el juego; juzga si el juego la respeta):\n"
               f"{self.bible}\n\n" if self.bible else "")
            + self.lookalike_block()
            + self.notes_block()
            + f"CÓDIGO ({name}):\n```html\n{code}\n```"
        )
        text, data, evidence = await self.call_with_evidence(role, user, [code, state], rnd, images=images,
                                                             stable=len(head))
        sent = len(images or []) if self.models.get(role, "").split(":", 1)[-1] not in self.no_images else 0
        if data is None:
            self.issue(role, "json_invalido", strip_think(text))
            run.text(role, "respuesta sin JSON válido · cuenta como no aprobado", tone="warn")
            approved, score, problems = False, None, []
            instructions = clip(strip_think(text), 1500)
        else:
            score = to_int(data.get("puntaje"))
            approved = to_bool(data.get("aprobado"))
            if score is not None and score < self.approval_score:
                approved = False
            problems = [clip(str(p), 300) for p in (data.get("problemas") or []) if str(p).strip()][:8]
            instructions = str(data.get("instrucciones") or "").strip()

        step = run.step(role, "Write", f"review_v{rnd}.json")
        run.out(step, ("aprobado" if approved else "no aprobado") + (f" · {score}/10" if score is not None else ""), ok=approved)
        sign = "+" if approved else "-"
        run.diff(role, [
            {"n": None, "sign": sign, "text": f"aprobado: {str(approved).lower()}"},
            {"n": None, "sign": sign, "text": f"puntaje: {score if score is not None else '?'}/10"},
        ])
        for problem in problems[:3]:
            run.text(role, clip(problem, 130), tone="muted")
        review = {"approved": approved, "score": score, "problems": problems, "instructions": instructions,
                  "rubrica": (data or {}).get("rubrica"), "evidencia": {k: evidence[k] for k in ("faltan", "pedida_otra_vez")}}
        if final:
            review |= {"final": True, "capturas": sent}
        (run.folder / f"review_v{rnd}.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
        review["feedback"] = (
            f"El reviewer no aprobó el juego (puntaje {score if score is not None else '?'}/10).\n"
            + ("Problemas:\n" + "\n".join(f"- {p}" for p in problems) + "\n" if problems else "")
            + (f"Instrucciones:\n{instructions}" if instructions else "")
        )
        self.end(role)
        return review

    # ── agentes extra (config/unit.json → agents) ───────────────────
    async def run_extras(self, point: str, rnd: int, ctx: dict, kinds: tuple[str, ...] = ("notes", "gate"),
                         final: bool = False) -> dict | None:
        """Corre los agentes extra que van tras `point`, en el orden de la configuración. `kinds`: cuáles corren
        (con jueces al final o sin jueces, los filtros no juzgan en cada vuelta). Devuelve el resultado del primer
        filtro (gate) que no aprueba, o None si todos pasan."""
        run = self.run
        entry = self.history[-1] if rnd and self.history else None
        for agent in (a for a in self.extra if a["after"] == point and a["kind"] in kinds):
            result = await self.phase_extra(agent, rnd, ctx)
            if agent["kind"] == "notes":
                if result["notes"]:
                    (self.plan_notes if point == "planner" else self.round_notes).append((agent["label"], result["notes"]))
                if entry is not None:
                    entry.setdefault("agents", {})[agent["id"]] = "notas"
                continue
            if entry is not None:
                entry.setdefault("agents", {})[agent["id"]] = {"approved": result["approved"], "score": result["score"],
                                                                **({"final": True} if final else {})}
            step = run.step(O, "Gate", agent["id"])
            score = f"{result['score']}/10" if result["score"] is not None else "sin puntaje"
            if not result["approved"]:
                run.out(step, f"no aprobado {score} → " + (self.final_no_text() if final else "developer"), ok=False)
                return result
            run.out(step, f"aprobado {score} → sigue", ok=True)
        return None

    def extra_input(self, key: str, ctx: dict) -> str:
        rnd, test, review = ctx.get("rnd", 0), ctx.get("test") or {}, ctx.get("review") or {}
        if key == "idea":
            return f"IDEA DEL USUARIO:\n{self.prompt}"
        if key == "spec":
            if not ctx.get("spec"):  # sin planner en «Libertad creativa», antes de que el developer haga su plan
                return f"IDEA DEL USUARIO (todavía no hay spec: con este método no hay planner):\n{self.prompt}"
            return f"SPEC DEL JUEGO:\n\n{ctx.get('spec', '')}"
        if key == "codigo" and ctx.get("code"):
            return f"CÓDIGO (game_v{rnd}.html):\n```html\n{ctx['code']}\n```"
        if key == "reporte" and test:
            return f"REPORTE DEL TESTER (pasó las pruebas):\n{test.get('report', '')}"
        if key == "estado" and test:
            state = checks.state_text(test.get("browser") or {})
            return ("ESTADO DEL JUEGO (render_game_to_text, durante la prueba automática):\n" + state if state
                    else "ESTADO DEL JUEGO: el juego no expone window.render_game_to_text().")
        if key == "criterios" and self.all_criteria:
            auto = ((test.get("criterios") or {}).get("auto")) or {}
            return criterios.tester_block(self.all_criteria, auto) + f"\nAgrega a tu JSON{criterios.CRITERIA_FORMAT}."
        if key == "revision" and review:
            problems = "".join(f"\n- {p}" for p in review.get("problems") or [])
            return (f"REVISIÓN DEL REVIEWER: aprobado, {review.get('score', '?')}/10."
                    + (f"\nProblemas que señaló:{problems}" if problems else ""))
        return ""

    async def phase_extra(self, agent: dict, rnd: int, ctx: dict) -> dict:
        run, role = self.run, agent["id"]
        step = run.step(O, "Route", role)
        run.out(step, f"{agent['label']} · {short_model(self.models.get(role, ''))}")
        self.begin(role)
        parts = {key: self.extra_input(key, ctx) for key in agent["inputs"]}
        parts = {k: v for k, v in parts.items() if v}
        user = "\n\n".join(parts.values()) + self.notes_block()
        stable = len(parts["spec"]) if next(iter(parts), "") == "spec" else 0  # el spec va primero (caché de Anthropic)
        step = run.step(role, "Read", ", ".join(parts) or "contexto")
        run.out(step, f"≈{fmt_tokens(estimate_tokens(user))} tokens de contexto")
        evidence = None
        if agent["kind"] == "gate" and evidencia.points(role):
            # Las citas valen si están en lo que recibió: el estado y el reporte (el playtester no lee el código).
            sources = [v for k, v in parts.items() if k in ("estado", "reporte", "codigo")]
            text, _, evidence = await self.call_with_evidence(role, user, sources, rnd, stable=stable)
        else:
            text = await self.call(role, user, stable=stable)
        suffix = f"_v{rnd}" if rnd else ""

        if agent["kind"] == "notes":
            notes = clean_markdown(strip_think(text)).strip()
            name = f"{role}{suffix}.md"
            (run.folder / name).write_text(notes, encoding="utf-8")
            bullets = [l.strip()[2:] for l in notes.splitlines() if l.strip()[:2] in ("- ", "* ", "• ")]
            step = run.step(role, "Write", name)
            run.out(step, f"{len(bullets)} nota(s)" if bullets else f"{len(notes)} caracteres", ok=bool(notes))
            for bullet in (bullets or [notes])[:3]:
                run.text(role, clip(bullet, 120), tone="muted")
            if not notes:
                self.issue(role, "sin_notas", "el agente no devolvió notas")
            self.end(role)
            return {"kind": "notes", "notes": notes}

        threshold = to_int(agent.get("approval_score"))
        threshold = self.approval_score if threshold is None else threshold
        data = parse_json_obj(text)
        if data is None:
            # Un filtro mal configurado no debe trabar la corrida: se registra y no bloquea.
            self.issue(role, "json_invalido", strip_think(text))
            run.text(role, "respuesta sin JSON válido · no bloquea", tone="warn")
            approved, score, problems, instructions = True, None, [], ""
        else:
            score = to_int(data.get("puntaje"))
            approved = to_bool(data.get("aprobado"))
            if score is not None and score < threshold:
                approved = False
            problems = [clip(str(p), 300) for p in (data.get("problemas") or []) if str(p).strip()][:8]
            instructions = str(data.get("instrucciones") or "").strip()
        if "criterios" in agent["inputs"] and self.all_criteria and rnd in self.crit:
            self.crit[rnd]["agents"][role] = criterios.read_verdicts(data, self.all_criteria)
        name = f"{role}{suffix}.json"
        result = {"kind": "gate", "approved": approved, "score": score, "problems": problems, "instructions": instructions}
        if evidence:
            result |= {"rubrica": (data or {}).get("rubrica"),
                       "evidencia": {k: evidence[k] for k in ("faltan", "pedida_otra_vez")}}
        (run.folder / name).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        step = run.step(role, "Write", name)
        run.out(step, ("aprobado" if approved else "no aprobado") + (f" · {score}/10" if score is not None else ""), ok=approved)
        for problem in problems[:3]:
            run.text(role, clip(problem, 130), tone="muted")
        result["id"] = role
        result["feedback"] = (
            f"El agente «{agent['label']}» no aprobó el juego (puntaje {score if score is not None else '?'}/10).\n"
            + ("Problemas:\n" + "\n".join(f"- {p}" for p in problems) + "\n" if problems else "")
            + (f"Instrucciones:\n{instructions}" if instructions else "")
        )
        self.end(role)
        return result

    # ── cierre y métricas ───────────────────────────────────────────
    def close(self, status: str, error: str | None) -> None:
        run = self.run
        for name, agent in run.agents.items():
            if agent.active_since is not None or agent.status in ("working", "waiting"):
                agent.live_out = 0
                agent.stop("error" if status == "error" and name != O else "done")
                run.agent(name)

        if self.notes_task is not None and not self.notes_task.done():
            self.notes_task.cancel()  # notas en paralelo que no alcanzaron a terminar (error o cancelación)
        self.approved_status = status == "approved"
        clean = self.tests.get(self.final_version, False)
        if self.final_version:
            src = run.folder / f"game_v{self.final_version}.html"
            if src.exists():
                shutil.copyfile(src, run.folder / "game.html")
                label = {"approved": "aprobado ✓"}.get(status, "pasa las pruebas" if clean else "con errores")
                run.emit("run", "artifact", file=f"/runs/{run.id}/game.html", version=self.final_version,
                         label=f"v{self.final_version} · {label}", final=True)

        self.publish_reasons = self.publish_blockers()
        self.publishable = not self.publish_reasons
        self.growth_log = self.skeleton_growth(status)
        metrics = self.metrics(status, error, clean)
        metrics["mejoras_esqueleto"] = self.growth_log
        (run.folder / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

        step = run.step(O, "Done")
        text = {
            "approved": f"juego aprobado en {len(self.history)} vuelta(s)",
            "not_approved": f"sin aprobación tras {len(self.history)} vuelta(s)",
            "budget": error or "presupuesto agotado",
            "cancelled": "corrida cancelada",
        }.get(status, f"error: {error}")
        run.out(step, f"{clip(text, 160)} · {fmt_duration(time.time() - self.started)} · {fmt_tokens(self.tokens_total())} tokens",
                ok=status == "approved")
        if not self.publishable and self.final_version:
            run.text(O, clip(f"solo para jugar en privado, no se publica en la galería: {'; '.join(self.publish_reasons)}", 200),
                     tone="warn")
        run.agents[O].stop("done" if status != "error" else "error")
        run.agent(O)
        run.emit("run", "metrics", metrics=metrics)
        run.set_status(status, error=error, round=len(self.history), max_rounds=self.max_rounds)
        run.finish()

    def skeleton_growth(self, status: str) -> dict | None:
        """Esqueletos que crecen (config/unit.json → proponer_mejoras_esqueletos, apagado): en una corrida aprobada que
        partió del esqueleto, guarda los cambios fuera de las zonas ADAPTA y, si uno se repite en 3 corridas con
        modelos distintos, escribe una propuesta para que la revise una persona. Nunca cambia el esqueleto."""
        if self.cfg.get("proponer_mejoras_esqueletos") is not True or status != "approved" or not self.skeleton_code:
            return None
        from .. import mejoras_esqueletos as growth
        run = self.run
        final = run.folder / f"game_v{self.final_version}.html"
        if not final.exists():
            return None
        try:
            model = self.version_models.get(self.final_version) or self.models.get("developer", "")
            record = growth.registrar(run.folder, plantilla=self.clasico, modelo=model, corrida=run.id,
                                      v0=self.skeleton_code, final=final.read_text(encoding="utf-8"))
            demo = model.startswith("demo:")  # el demo no propone: no es un modelo real
            made = [] if demo else growth.proponer(self.clasico)
        except Exception as exc:  # noqa: BLE001 - registrar una propuesta nunca debe romper el cierre de la corrida
            self.issue(O, "mejoras_esqueleto", f"{type(exc).__name__}: {exc}")
            return {"error": str(exc)}
        step = run.step(O, "Skeleton", "mejoras del esqueleto")
        run.out(step, f"{len(record['cambios'])} cambio(s) fuera de las zonas ADAPTA → {growth.ARCHIVO}"
                + (f" · propuesta nueva: {', '.join(p.name for p in made)} (la revisa una persona)" if made else ""),
                ok=True)
        return {"cambios": len(record["cambios"]), "huellas": [c["huella"] for c in record["cambios"]],
                "propuestas": [str(p.relative_to(config.ROOT)).replace("\\", "/") for p in made]}

    def cascade_report(self) -> dict | None:
        """Cascada: qué modelo hizo cada versión, cuál hizo la final (y la aprobada) y los tokens de cada modelo."""
        if not self.cascade:
            return None
        final = self.version_models.get(self.final_version) if self.final_version else None
        return {"modelo_barato": self.cheap_model, "modelo_fuerte": self.models.get("developer"),
                "vueltas_baratas": self.cheap_rounds, "escalo": self.escalated_at is not None,
                "escalo_en_vuelta": self.escalated_at,
                "modelo_por_version": {str(v): m for v, m in sorted(self.version_models.items())},
                "modelo_version_final": final, "modelo_aprobada": final if self.approved_status else None,
                "tokens_por_modelo": self.model_tokens.get("developer") or {}}

    def footprint_report(self) -> dict:
        """Huellas en la versión final del juego: por cada skill activa con metadata.huella, si el patrón está
        en el código y cómo le llegó al developer (fija, leida, catalogo o no), con los roles que la leyeron."""
        src = self.run.folder / f"game_v{self.final_version}.html" if self.final_version else None
        if not src or not src.exists():
            return {}
        code = src.read_text(encoding="utf-8")
        dev = self.skills.get("developer") or {"loaded": [], "catalog": []}
        found = skills.footprints(code, skills.all_active())
        in_skeleton = skills.footprints(self.skeleton_code, skills.all_active()) if self.skeleton_code else {}
        out = {}
        for name, present in sorted(found.items()):
            readers = sorted(r for r, reads in self.skill_reads.items() if any(x["nombre"] == name for x in reads))
            how = ("fija" if any(s.name == name for s in dev["loaded"]) else
                   "leida" if "developer" in readers else
                   "catalogo" if any(s.name == name for s in dev["catalog"]) else "no")
            out[name] = {"presente": present, "developer": how, "leida_por": readers}
            if self.skeleton_code:  # con base «esqueleto», la huella puede venir del esqueleto y no de la skill
                out[name]["en_esqueleto"] = bool(in_skeleton.get(name))
        return out

    def metrics(self, status: str, error: str | None, clean: bool) -> dict:
        prices = self.cfg.get("claude_prices_usd_per_mtok", {})
        tokens, claude_cost = {}, 0.0
        for role in self.all_roles:
            agent = self.run.agents[role]
            tokens[role] = {"input": agent.tokens_in, "output": agent.tokens_out, "calls": agent.calls,
                            "seconds": round(agent.elapsed, 1)}
            for field in ("cache_write", "cache_read", "reasoning"):  # solo si el proveedor los informa
                value = sum(r.get(field, 0) for r in (self.model_tokens.get(role) or {}).values())
                if value:
                    tokens[role][field] = value
            ref = prices.get(self.role_cfg(role).get("claude_reference", ""), {})
            claude_cost += agent.tokens_in / 1e6 * ref.get("input", 0) + agent.tokens_out / 1e6 * ref.get("output", 0)
        # Skills: qué recibió cada rol y cuántos tokens de entrada suman (≈ por llamada × llamadas). Con
        # catálogo: qué tenía, qué leyó (vuelta y tokens) y lo que costaron los pedidos que solo pedían skills.
        skills_used = {}
        for role in self.all_roles:
            info, calls = self.skills[role], self.run.agents[role].calls
            reads = self.skill_reads[role]
            catalog_total = info["catalog_tokens"] * calls if info["catalog"] else 0
            skills_used[role] = {
                "names": [s.name for s in info["loaded"]],
                "omitted": info["omitted"],
                "tokens_per_call": info["tokens"],
                "calls": calls,
                "catalogo": [s.name for s in info["catalog"]],
                "catalogo_tokens_por_llamada": info["catalog_tokens"] if info["catalog"] else 0,
                "protocolo": sorted(self.skill_protocol_used[role]),
                "leidas": reads,
                "tokens_leidas": sum(r["tokens"] for r in reads),
                "pedidos_de_skills": self.skill_requests[role]["pedidos"],
                "tokens_pedidos_de_skills": self.skill_requests[role]["tokens"],
                # Lo que entra al modelo por las skills: fijas y catálogo en cada llamada, y cada skill leída.
                "tokens_total": info["tokens"] * calls + catalog_total + sum(r["tokens"] for r in reads),
            }
        return {
            "run_id": self.run.id,
            "prompt": self.prompt,
            "started_at": datetime.fromtimestamp(self.started).isoformat(timespec="seconds"),
            "duration_s": round(time.time() - self.started, 1),
            "status": status,
            "error": error,
            "approved": status == "approved",
            "rounds": len(self.history),
            "max_rounds": self.max_rounds,
            "final_version": self.final_version,
            "runs_clean": clean,
            "models": self.models,
            "mode": self.mode,
            "clasico": self.clasico,
            "clasico_nombre": self.run.request.get("clasico_nombre"),
            "clasico_editado": self.run.request.get("clasico_editado"),
            "test_hooks": self.test_hooks,
            "opciones": self.run.request.get("opciones"),
            # Lore: sin los textos (quedan solo en runs/<id>/lore/).
            "lore": ({**{k: v for k, v in self.lore.items() if k != "biblia"},
                      "biblia_caracteres": len(self.bible),
                      "biblia_reescrita": self.bible_rewritten,
                      "criterios_lore": [c["id"] for c in self.lore_criteria],
                      "copia_literal": self.game_copies.get(self.final_version, [])} if self.lore else None),
            "criterios_omitidos": self.run.request.get("criterios_omitidos") or [],
            # Criterios generales (Libertad creativa, interruptor del método): sus ids; None si están apagados.
            "criterios_generales": [c["id"] for c in self.general_criteria] or None,
            # % de criterios de la plantilla cumplidos en la versión final (y en cada versión probada).
            "criterios": self.criteria_summary(self.final_version) if self.all_criteria else None,
            "criterios_por_version": ({str(v): self.criteria_summary(v)["pct"] for v in sorted(self.crit)}
                                      if self.all_criteria else None),
            "propiedad_intelectual": {
                "marcas_en_idea": self.idea_brands,
                "ajuste_del_planner": self.ip_note or None,
                "marcas_en_el_juego": self.game_brands.get(self.final_version, []),
                # La galería solo debe aceptar juegos con publicable true.
                "parecidos": self.lookalikes,
                "parecidos_biblia": self.bible_lookalikes,
                "parecidos_juego": self.game_lookalikes.get(self.final_version, []),
                "publicable": self.publishable,
                "motivos_no_publicable": self.publish_reasons,
            },
            "order": self.order,
            "extra_agents": [
                {"id": a["id"], "label": a["label"], "after": a["after"], "kind": a["kind"], "inputs": a["inputs"],
                 "rejections": sum(1 for e in self.history
                                   if isinstance((e.get("agents") or {}).get(a["id"]), dict)
                                   and not e["agents"][a["id"]]["approved"])}
                for a in self.extra
            ],
            "fallbacks": self.fallbacks,
            # Método de desarrollo (app/metodos.py): los 6 interruptores y quién juzgó con un modelo.
            "metodo": {**self.method, "jueces_activos": metodos.judges(self.method, self.extra)},
            "spec_origen": self.spec_source,
            "jueces_al_final": self.final_verdict,
            # Base (app/esqueletos.py): desde cero o el esqueleto de la plantilla, con su tamaño y cómo se adaptó.
            "base": {"tipo": self.base, "esqueleto": self.skeleton},
            # Biblioteca de arreglos (app/unit/arreglos.py): lo ofrecido, qué pasó en la versión siguiente y lo guardado.
            "biblioteca": {"activa": self.library, "tamano": arreglos.tamano(), "ofrecidos": self.fix_offers,
                           "tokens_ofrecidos": self.fix_tokens, "seguimiento": self.fix_follow,
                           "guardados": self.fix_saved, "descartados": self.fix_discarded},
            # Mejoras opcionales (README → «Mejoras opcionales»): None si están apagadas.
            "cascada": self.cascade_report(),
            "versiones_paralelas": self.parallel_log,
            "notas_en_paralelo": self.notes_log,
            "parches": ({"vueltas": len(self.patch_log),
                         "aplicados": sum(1 for p in self.patch_log if p["aplicado"]),
                         "no_aplicaron": sum(1 for p in self.patch_log if p["fallas"]),
                         "archivo_completo_en_vez": sum(1 for p in self.patch_log if p["archivo_en_vez_de_parches"]),
                         "detalle": self.patch_log} if self.method["ediciones"] == "parches" or self.skeleton else None),
            "retroalimentacion_precisa": ({"vueltas": len(self.retro_log),
                                           "con_fragmentos": sum(1 for r in self.retro_log if not r["codigo_completo"]),
                                           "detalle": self.retro_log}
                                          if self.method["retroalimentacion"] == "precisa" else None),
            "tokens": tokens,
            "tokens_total": self.tokens_total(),
            "claude_cost_usd_est": round(claude_cost, 4),
            # Costo real con los precios de config/providers.json (Anthropic, OpenAI), caché incluida; None con los
            # proveedores sin precio. Y los tokens por separado (entrada, escritura y lectura de caché, salida).
            "costo_real_usd": round(self.cost_usd(), 4) if self.priced else None,
            "costo_real": self.cost_report(),
            "tokens_detalle": self.token_detail(),
            "tokens_por_modelo": self.model_tokens,
            "use_skills": self.use_skills,
            "skills_modo": self.skills_mode,
            "skills_protocolo": self.skills_protocol if any(i["catalog"] for i in self.skills.values()) else None,
            "huellas": self.footprint_report(),
            # Las de skills_siempre que sí se cargaron en esta corrida (también con use_skills apagado).
            "skills_siempre": {r: [n for n in names if n in skills_used[r]["names"]]
                               for r, names in self.always_skills.items() if r in skills_used},
            "skills": skills_used,
            "skills_tokens_total": sum(s["tokens_total"] for s in skills_used.values()),
            "tester": {
                "problems_total": sum(e.get("problems", 0) for e in self.history),
                "console_errors_total": sum(e.get("console_errors", 0) for e in self.history),
                "simulated_s_max": max((e.get("simulated_s", 0) for e in self.history), default=0),
                "hooks_final": bool(self.history and self.history[-1].get("hooks")),
            },
            "issues": self.issues,
            # Revisiones con evidencia: cuántas hubo que pedir otra vez y cuántas quedaron sin cita en algún punto.
            "evidencia": {
                "revisiones": len(self.evidence_log),
                "pedidas_otra_vez": sum(1 for e in self.evidence_log if e["pedida_otra_vez"]),
                "incompletas": sum(1 for e in self.evidence_log if e["faltan"]),
                "detalle": self.evidence_log,
            },
            "history": self.history,
        }
