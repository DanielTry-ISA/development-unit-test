"""Proveedor demo: respuestas fijas, sin API ni costo.

Sirve para ver el flujo completo (y la interfaz) antes de tener una clave.
Simula un bucle real: la versión 1 del juego trae un error que el tester
detecta en el navegador, y la versión 2 lo corrige.

Con lore, el lorista escribe una biblia fija; si el texto del usuario nombra una rana, la biblia también
(para probar el pedido de cambio por un parecido con un clásico) y al pedírselo la cambia. El planner
pasa la historia al spec, y la versión 2 del juego la muestra en la pantalla de inicio con los nombres.

Con skills bajo demanda, el planner y el developer leen una skill de su catálogo en su primera respuesta: con
la herramienta leer_skill si se la ofrecen, o con una línea «LEER_SKILL: nombre» si el catálogo pide texto.

Métodos de desarrollo (config/metodos.json): sin planner en «Libertad creativa», el developer escribe un plan corto
antes del código; con parches, la vuelta 2 es un bloque de buscar y reemplazar que arregla el error (con
`DemoClient.bad_patch = True`, uno que no aplica, para probar el pedido del archivo completo). Acepta imágenes.

Esqueletos (base «esqueleto»): en la vuelta que parte del esqueleto de la plantilla, el developer responde con un
parche que le pone «Demo · » al título; con `DemoClient.romper_esqueleto = True` también sube las vidas iniciales en 1
(el criterio vidas-iniciales falla) y, cuando la retroalimentación se lo señala, las devuelve al número del criterio.
Sirve para probar la biblioteca de arreglos (pruebas/probar_arreglos.py).

Con `DemoClient.reinicio_al_continuar` («completo», «cortado» o «pedir»), las respuestas del developer que traen un
archivo entero se cortan a mitad del script y la continuación vuelve a empezar el archivo, como hacen a veces los
modelos reales (pruebas/probar_mejoras.py).

Mejoras opcionales: con temperatura 0,8 o más (la segunda versión en paralelo), la primera versión del developer sale
sin el error; con `DemoClient.reviewer_rechaza = True`, el reviewer no aprueba (para «una vuelta más» tras el juez).
Con los criterios generales en el pedido ([gen-estado]…), el juego expone la escena con esos nombres, el jugador y
window.__pruebas con anotar() y perder().
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from .base import IMAGE_TOKENS, ChatResult, DeltaFn, ModelInfo, Usage, content_images, content_text, estimate_tokens

DATA = Path(__file__).parent / "demo_data"
BUG_FROM = "\n  dibujarJugador();\n"
BUG_TO = "\n  dibujarNave();\n"
BIBLE = """Mundo: Un puerto de pescadores al anochecer, antes de una tormenta.
Tono: Aventura tranquila con humor tierno.
Lugares: El muelle, el faro y la lonja.
Personajes: {heroe} como protagonista; ráfagas de viento traviesas como rivales.
Objetos: Linterna, red y caracola.
Conflicto: Mirna quiere encender el faro antes de que llegue la tormenta.
Nombres: Mirna — {quien}; Rafaguín — el viento travieso; Doña Brisa — la gaviota.
Historia: Mirna sube al faro con su linterna mientras Rafaguín sopla las velas del puerto. Doña Brisa la guía entre las olas para encender la luz antes de la tormenta."""
START_LINE = "    texto('Enter, Espacio o clic para empezar', H / 2 + 35, 16);\n"


PLAN = """# Lluvia de meteoritos

## Reglas y balance
- La nave se mueve en horizontal a 300 px/s; los meteoritos caen a 120–200 px/s y suben 4 px/s por segundo.
- 10 puntos por segundo vivo; 3 vidas; un choque da 1,5 s de invulnerabilidad.

## Criterios de aceptación
- La pantalla de inicio se dibuja al cargar; Enter, Espacio o clic empiezan la partida.
- La nave se mueve con flechas y con A / D sin salirse del canvas.
- Un choque resta una vida; con 0 vidas aparece la pantalla de fin y se puede reiniciar.
- Expone window.advanceTime(ms) y window.render_game_to_text() para las pruebas.
- No hay errores en la consola durante 60 s de juego.
"""


SKELETON_MARK = "ESQUELETO (game_v0.html)"
# Citas para los jueces cuando el juego salió de un esqueleto (app/unit/evidencia.py pide que estén en el código).
SKELETON_QUOTES = ["while (acumulado >= PASO) { actualizar(PASO); acumulado -= PASO; }", "function dibujarHUD() {",
                   "function empezar() {", "const P = {"]


def _anchor(rubric: list[dict], prompt: str, fallbacks: list[str]) -> list[dict]:
    """Las citas de la rúbrica que no están en lo que recibió el juez se cambian por otras que sí (sin espacios ni
    mayúsculas, como las compara app/unit/evidencia.py)."""
    flat = re.sub(r"\s+", "", prompt.lower())
    alts = [f for f in fallbacks if re.sub(r"\s+", "", f.lower()) in flat]
    for i, item in enumerate(rubric):
        if re.sub(r"\s+", "", item["evidencia"].lower()) not in flat and alts:
            item["evidencia"] = alts[i % len(alts)]
    return rubric


def _patch(pairs: list[tuple[str, str]]) -> str:
    return "\n".join(f"<<<<<<< BUSCAR\n{a}\n=======\n{b}\n>>>>>>> REEMPLAZAR" for a, b in pairs) + "\n"


class DemoClient:
    bad_patch = False  # para probar un parche que no aplica (pruebas/probar_metodos.py)
    romper_esqueleto = False  # la adaptación del esqueleto sube las vidas iniciales (pruebas/probar_arreglos.py)
    # Respuestas cortadas cuya continuación vuelve a empezar el archivo: "" (no), "completo", "cortado" o "pedir"
    # (pruebas/probar_mejoras.py).
    reinicio_al_continuar = ""
    reviewer_rechaza = False  # el reviewer no aprueba (para probar «una vuelta más» tras el juez)

    @classmethod
    def _restart_on_continue(cls, system: str, messages: list[dict], last: str) -> tuple[str, str] | None:
        """Respuesta cortada que, al continuar, vuelve a empezar el archivo (reinicio_al_continuar). La respuesta
        completa sale del primer pedido; se corta al 45 % (a mitad del script) y la continuación, según el modo:
        «completo» manda el archivo entero otra vez; «cortado», el archivo de nuevo hasta el 60 % (y se corta otra
        vez); «pedir», el principio del archivo sin cortarse y, cuando se le pide otra vez, lo que faltaba. Solo
        en respuestas que traen un archivo HTML entero."""
        first = content_text(messages[0].get("content", ""))
        full = cls._answer("developer", first, system, first)
        if "<!DOCTYPE" not in full:
            return None
        start = full.index("<!DOCTYPE")
        cut = len(full) * 45 // 100
        mode = cls.reinicio_al_continuar
        if "Tu continuación volvió a empezar el archivo" in last:
            return full[cut:], "stop"  # pedida otra vez: ahora sí sigue donde se cortó
        if "Tu respuesta se cortó por el límite de longitud" in last:
            continued = sum(1 for m in messages if m.get("role") == "assistant")
            if mode == "cortado" and continued >= 2:  # la segunda continuación sigue el archivo nuevo
                return full[len(full) * 60 // 100:], "stop"
            if mode == "completo":
                return "```html\n" + full[start:], "stop"
            if mode == "cortado":
                return "```html\n" + full[start:len(full) * 60 // 100], "length"
            return "```html\n" + full[start:start + (len(full) - start) * 30 // 100], "stop"
        return full[:cut], "length"

    @classmethod
    def _adapt_skeleton(cls, prompt: str) -> str:
        """La vuelta 1 con base «esqueleto»: un parche al título (y, para probar, otro que rompe las vidas)."""
        pairs = []
        title = re.search(r"^(  titulo: '([^'\n]*)',)$", prompt, re.M)
        if title:
            pairs.append((title.group(1), f"  titulo: 'Demo · {title.group(2)}',"))
        lives = re.search(r"^(  vidas: (\d+),[^\n]*)$", prompt, re.M)
        if cls.romper_esqueleto and lives:
            pairs.append((lives.group(1), lives.group(1).replace(f"vidas: {lives.group(2)},", f"vidas: {int(lives.group(2)) + 1},", 1)))
        return _patch(pairs) if pairs else "Sin cambios."

    @staticmethod
    def _restore_lives(prompt: str) -> str:
        """Si lo que falló es [vidas-iniciales], devuelve las vidas del esqueleto al número del criterio."""
        want = re.search(r"\[vidas-iniciales\][^\n]*?hay (\d+) vidas", prompt)
        line = re.search(r"^(?:\s*\d+: )?(  vidas: (\d+),[^\n]*)$", prompt, re.M)
        if not want or not line or line.group(2) == want.group(1):
            return ""
        return _patch([(line.group(1), line.group(1).replace(f"vidas: {line.group(2)},", f"vidas: {want.group(1)},", 1))])

    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.label = cfg.get("label", "Demo")

    def available(self) -> bool:
        return True

    def missing_reason(self) -> str | None:
        return None

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(f"{self.name}:simulado", "simulado · respuestas fijas")]

    async def chat(
        self,
        model: str,
        system: str,
        messages: list[dict],
        *,
        max_tokens: int,
        temperature: float | None = None,
        reasoning_effort: str | None = None,
        on_delta: DeltaFn | None = None,
        role: str = "",
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        cache: dict | None = None,  # solo la usa Anthropic (partes estables para la caché)
    ) -> ChatResult:
        prompt = "".join(content_text(m.get("content", "")) for m in messages)
        last = content_text(messages[-1].get("content", "")) if messages else ""
        images = sum(content_images(m.get("content")) for m in messages)
        if role == "developer" and self.reinicio_al_continuar:
            forced = self._restart_on_continue(system, messages, last)
            if forced:
                text, finish = forced
                usage = Usage(estimate_tokens(system + prompt), estimate_tokens(text), estimated=True)
                await asyncio.sleep(0.3)
                return ChatResult(text=text, usage=usage, finish_reason=finish, model=model)
        wanted = self._skill_wanted(role, system, messages, tools, tool_choice)
        if wanted and tools:
            await asyncio.sleep(0.3)
            call = {"id": f"demo-{role}-1", "type": "function",
                    "function": {"name": "leer_skill", "arguments": json.dumps({"nombre": wanted})}}
            return ChatResult(text="", usage=Usage(estimate_tokens(system + prompt), 12, estimated=True),
                              finish_reason="tool_calls", model=model, tool_calls=[call])
        text = f"LEER_SKILL: {wanted}" if wanted else self._answer(role, prompt, system, last)
        if role == "developer" and "[gen-estado]" in prompt and "window.render_game_to_text" in text:
            text = self._general_contract(text)  # criterios generales: el estado y las funciones de prueba que piden
        if role == "developer" and (temperature or 0) >= 0.8 and BUG_TO in text:
            text = text.replace(BUG_TO, BUG_FROM, 1)  # versiones paralelas: con más temperatura sale sin el error
        if role == "reviewer" and self.reviewer_rechaza:
            data = json.loads(text)
            data.update({"aprobado": False, "puntaje": 5, "problemas": ["El HUD no muestra las vidas que quedan."],
                         "instrucciones": "Dibuja las vidas que quedan arriba a la derecha."})
            text = json.dumps(data, ensure_ascii=False)
        await asyncio.sleep(0.8)  # "pensando"
        step = 60 if role == "developer" else 25
        for i in range(0, len(text), step):
            if on_delta:
                on_delta("text", text[i:i + step])
            await asyncio.sleep(0.03)
        usage = Usage(estimate_tokens(system + prompt) + images * IMAGE_TOKENS, estimate_tokens(text), estimated=True)
        return ChatResult(text=text, usage=usage, finish_reason="stop", model=model)

    @staticmethod
    def _skill_wanted(role: str, system: str, messages: list[dict], tools: list[dict] | None,
                      tool_choice: str | None) -> str:
        """La skill que pide el demo, si le ofrecen un catálogo y todavía no leyó ninguna en esta llamada."""
        if role not in ("planner", "developer") or tool_choice == "none":
            return ""
        if any(m.get("role") == "tool" or "SKILLS QUE PEDISTE" in str(m.get("content", "")) for m in messages):
            return ""
        if tools:
            names = (((tools[0].get("function") or {}).get("parameters") or {}).get("properties") or {})                 .get("nombre", {}).get("enum") or []
        elif "LEER_SKILL: nombre" in system:
            names = re.findall(r"^- ([a-z0-9-]+): ", system.split("# Skills que puedes leer", 1)[-1], re.M)
        else:
            return ""
        prefer = {"developer": "bucle-de-juego-paso-fijo", "planner": "spec-verificable-para-juegos"}[role]
        return prefer if prefer in names else (names[0] if names else "")

    @classmethod
    def _answer(cls, role: str, prompt: str, system: str = "", last: str = "") -> str:
        if role == "lorista":
            frog = re.search(r"\branas?\b", prompt, re.I) and not prompt.startswith("Tu biblia trae")
            return BIBLE.format(heroe="Una rana faroleta" if frog else "Una faroleta valiente",
                                quien="la rana faroleta" if frog else "la faroleta")
        if role == "planner":
            spec = (DATA / "spec.md").read_text(encoding="utf-8")
            story = re.search(r"^Historia:\s*(.+)$", prompt, re.M)
            if "BIBLIA DE LORE" in prompt and story:
                spec += f"\n\n## Historia (pantalla de inicio)\n{story.group(1).strip()}\n"
            return spec
        if role == "developer":
            game = (DATA / "game.html").read_text(encoding="utf-8")
            fix = any(k in prompt for k in ("CÓDIGO ACTUAL", "QUÉ FALLÓ"))
            if "Devuelve ahora el archivo HTML COMPLETO" in last:
                return f"```html\n{DemoClient._with_story(game, prompt)}```"  # tras un parche que no aplicó
            if SKELETON_MARK in prompt and "<<<<<<< BUSCAR" in prompt and not fix:
                return cls._adapt_skeleton(prompt)  # base «esqueleto»: la vuelta 1 lo adapta con parches
            if fix and "<<<<<<< BUSCAR" in prompt and cls._restore_lives(prompt):
                return cls._restore_lives(prompt)
            if fix and "<<<<<<< BUSCAR" in prompt:
                # Parche: cambia la llamada que no existe por la buena (o, para probar, busca un texto que no está).
                search = "  dibujarNaveEspacial();" if cls.bad_patch else BUG_TO.strip("\n")
                return f"<<<<<<< BUSCAR\n{search}\n=======\n{BUG_FROM.strip(chr(10))}\n>>>>>>> REEMPLAZAR\n"
            if not fix:
                game = game.replace(BUG_FROM, BUG_TO, 1)  # primera versión con un error
                if "PLAN CORTO" in prompt:  # sin planner: el plan va antes del código
                    return f"{PLAN}\n```html\n{game}```"
            else:
                game = DemoClient._with_story(game, prompt)  # y la segunda trae la historia del lore
            return f"```html\n{game}```"
        if role == "tester":
            return json.dumps({
                "veredicto": "pasa",
                "bugs": [],
                "notas": "Cumple los criterios: movimiento, colisiones, vidas, fin y reinicio.",
            }, ensure_ascii=False)
        if role == "reviewer":
            # Con evidencia (app/unit/evidencia.py): líneas que están de verdad en demo_data/game.html.
            rubric = [
                {"punto": "fidelidad", "puntos": 2, "evidencia": "jugador = { x: W / 2, y: H - 70, ancho: 34, alto: 40, vel: 300 };",
                 "juicio": "la nave tiene la velocidad del spec"},
                {"punto": "jugabilidad", "puntos": 2, "evidencia": "for (let i = 0; i < pasos; i++) actualizar(PASO);",
                 "juicio": "paso fijo: no depende de los FPS"},
                {"punto": "claridad", "puntos": 2, "evidencia": "ctx.fillText('Puntos: ' + Math.floor(puntos), 12, 26);",
                 "juicio": "el puntaje se ve arriba a la izquierda"},
                {"punto": "codigo", "puntos": 2, "evidencia": "function reiniciar() {", "juicio": "el estado se reinicia en un solo lugar"},
            ]
            if "BIBLIA DE LORE" in prompt:
                rubric.append({"punto": "lore", "evidencia": "<title>Lluvia de meteoritos</title>",
                               "juicio": "el título no sale de la biblia"})
            return json.dumps({
                "aprobado": True,
                "puntaje": 8,
                "rubrica": _anchor(rubric, prompt, SKELETON_QUOTES),
                "problemas": ["La dificultad sube lento en los primeros 20 segundos."],
                "instrucciones": "Opcional: acelerar la aparición de meteoritos al inicio.",
            }, ensure_ascii=False)
        # Agentes extra de config/unit.json: un filtro aprueba y uno de notas devuelve viñetas.
        if '"aprobado"' in system:
            return json.dumps({
                "aprobado": True,
                "puntaje": 8,
                # La rúbrica del playtester, con citas del estado (render_game_to_text) del juego demo.
                "rubrica": _anchor([
                    {"punto": "avance", "cumple": True, "evidencia": '"total_meteoros":', "juicio": "hay meteoritos en juego"},
                    {"punto": "dificultad", "cumple": True, "evidencia": '"invulnerable":', "juicio": "hay invulnerabilidad tras un choque"},
                    {"punto": "coherencia", "cumple": True, "evidencia": '"coordenadas":"px del canvas',
                     "juicio": "las posiciones están en px del canvas"},
                    {"punto": "ciclo", "cumple": True, "evidencia": '"escena":', "juicio": "el estado dice en qué escena está"},
                ], prompt, ['"escena":', '"puntos":']),
                "problemas": ["Al perder la última vida no hay una pausa antes de la pantalla de fin."],
                "instrucciones": "Opcional: esperar medio segundo antes de mostrar la pantalla de fin.",
            }, ensure_ascii=False)
        return (
            "- Que la nave parpadee mientras es invulnerable, para que el jugador entienda por qué no muere.\n"
            "- Un sonido corto al perder una vida ayuda a notarlo sin mirar el HUD.\n"
            "- Los meteoritos grandes podrían caer más lento que los chicos."
        )

    @staticmethod
    def _general_contract(game: str) -> str:
        """Con los criterios generales (Libertad creativa): la escena con sus nombres (inicio, juego, fin), el jugador
        en el estado y window.__pruebas con anotar() y perder()."""
        if "anotar()" in game:
            return game
        game = game.replace("  escena: estado,\n", "  escena: estado === 'jugando' ? 'juego' : estado,\n"
                                                    "  jugador: { x: Math.round(jugador.x), y: Math.round(jugador.y) },\n", 1)
        return game.replace("window.__juego = {", "window.__pruebas = {\n  anotar() { puntos += 10; },\n"
                                                  "  perder() { vidas = 0; estado = 'fin'; },\n};\nwindow.__juego = {", 1)

    @staticmethod
    def _with_story(game: str, prompt: str) -> str:
        """La pantalla de inicio con la historia del spec y los nombres del criterio [lore-nombres]."""
        story = re.search(r"^## Historia \(pantalla de inicio\)\n(.+)$", prompt, re.M)
        names = re.search(r"\[lore-nombres\][^:]*:\s*(.+?)\.?$", prompt, re.M)
        lines = re.split(r"(?<=\.)\s+", story.group(1).strip()) if story else []
        if names:
            lines.append("Con " + names.group(1).strip() + ".")
        extra = "".join(f"    texto({json.dumps(line, ensure_ascii=False)}, H / 2 + {70 + 22 * i}, 12);\n"
                        for i, line in enumerate(lines))
        return game.replace(START_LINE, START_LINE + extra, 1) if extra else game
