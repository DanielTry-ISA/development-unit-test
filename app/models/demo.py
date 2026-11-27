"""Proveedor demo: respuestas fijas, sin API ni costo.

Sirve para ver el flujo completo (y la interfaz) antes de tener una clave.
Simula un bucle real: la versión 1 del juego trae un error que el tester
detecta en el navegador, y la versión 2 lo corrige.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from .base import ChatResult, DeltaFn, ModelInfo, Usage, estimate_tokens

DATA = Path(__file__).parent / "demo_data"
BUG_FROM = "\n  dibujarJugador();\n"
BUG_TO = "\n  dibujarNave();\n"


class DemoClient:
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
    ) -> ChatResult:
        prompt = "".join(str(m.get("content", "")) for m in messages)
        text = self._answer(role, prompt, system)
        await asyncio.sleep(0.8)  # "pensando"
        step = 60 if role == "developer" else 25
        for i in range(0, len(text), step):
            if on_delta:
                on_delta("text", text[i:i + step])
            await asyncio.sleep(0.03)
        usage = Usage(estimate_tokens(system + prompt), estimate_tokens(text), estimated=True)
        return ChatResult(text=text, usage=usage, finish_reason="stop", model=model)

    @staticmethod
    def _answer(role: str, prompt: str, system: str = "") -> str:
        if role == "planner":
            return (DATA / "spec.md").read_text(encoding="utf-8")
        if role == "developer":
            game = (DATA / "game.html").read_text(encoding="utf-8")
            if "CÓDIGO ACTUAL" not in prompt:
                game = game.replace(BUG_FROM, BUG_TO, 1)  # primera versión con un error
            return f"```html\n{game}```"
        if role == "tester":
            return json.dumps({
                "veredicto": "pasa",
                "bugs": [],
                "notas": "Cumple los criterios: movimiento, colisiones, vidas, fin y reinicio.",
            }, ensure_ascii=False)
        if role == "reviewer":
            return json.dumps({
                "aprobado": True,
                "puntaje": 8,
                "problemas": ["La dificultad sube lento en los primeros 20 segundos."],
                "instrucciones": "Opcional: acelerar la aparición de meteoritos al inicio.",
            }, ensure_ascii=False)
        # Agentes extra de config/unit.json: un filtro aprueba y uno de notas devuelve viñetas.
        if '"aprobado"' in system:
            return json.dumps({
                "aprobado": True,
                "puntaje": 8,
                "problemas": ["Al perder la última vida no hay una pausa antes de la pantalla de fin."],
                "instrucciones": "Opcional: esperar medio segundo antes de mostrar la pantalla de fin.",
            }, ensure_ascii=False)
        return (
            "- Que la nave parpadee mientras es invulnerable, para que el jugador entienda por qué no muere.\n"
            "- Un sonido corto al perder una vida ayuda a notarlo sin mirar el HUD.\n"
            "- Los meteoritos grandes podrían caer más lento que los chicos."
        )
