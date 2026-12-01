"""Capa propia de modelos: una interfaz común para cualquier proveedor.

Cada rol llama a `ModelClient.chat(...)` sin saber qué proveedor hay detrás.
Para sumar un proveedor nuevo basta con implementar esta interfaz y registrarlo
en config/providers.json. Los mensajes van en el formato de Chat Completions; el
cliente de Anthropic (anthropic_client.py) los traduce a su API de Messages.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

# on_delta(tipo, fragmento): tipo es "text" (respuesta) o "reasoning" (razonamiento del modelo).
DeltaFn = Callable[[str, str], None]


class ModelError(Exception):
    """Error de proveedor. `kind` sirve para métricas: rate_limit, auth, not_found,
    bad_request, server, network, empty, length (se acabó max_tokens razonando).
    `usage` trae los tokens que el intento alcanzó a gastar, si se conocen."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
        kind: str = "error",
        usage: "Usage | None" = None,
    ):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after
        self.kind = kind
        self.usage = usage


@dataclass
class Usage:
    # input_tokens es TODA la entrada (sin caché + escrita en caché + leída de caché), como antes con cualquier
    # proveedor; cache_write_tokens y cache_read_tokens son partes de esa entrada. reasoning_tokens es parte de
    # output_tokens (los proveedores lo cobran como salida). Solo los informan algunos proveedores (Anthropic,
    # OpenAI); con los demás quedan en 0.
    input_tokens: int = 0
    output_tokens: int = 0
    estimated: bool = False  # True si el proveedor no informó tokens y se estimaron
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    reasoning_tokens: int = 0


@dataclass
class ChatResult:
    text: str
    usage: Usage
    finish_reason: str | None = None  # "length" = la respuesta se cortó por max_tokens
    model: str = ""
    # Llamadas a herramientas que pidió el modelo, en el formato de Chat Completions:
    # {"id", "type": "function", "function": {"name", "arguments"}} y lo que el proveedor agregue
    # (Gemini 3 manda la firma del razonamiento en extra_content y hay que devolverla tal cual).
    tool_calls: list[dict] = field(default_factory=list)


@dataclass
class ModelInfo:
    id: str  # "proveedor:modelo"
    label: str
    context: int | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "context": self.context}


class ModelClient(Protocol):
    name: str
    label: str

    def available(self) -> bool: ...

    def missing_reason(self) -> str | None: ...

    async def list_models(self) -> list[ModelInfo]: ...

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
        tools: list[dict] | None = None,       # herramientas (formato Chat Completions), p. ej. leer_skill
        tool_choice: str | None = None,        # "none" = no llamar herramientas en esta respuesta
        cache: dict | None = None,             # partes estables para la caché: {"sistema": n, "usuario": n} (caracteres
                                               # del principio del prompt de sistema y del primer mensaje); solo la usa
                                               # Anthropic, los demás la ignoran y el pedido no cambia
    ) -> ChatResult: ...


def estimate_tokens(text: str) -> int:
    """Aproximación de ~4 caracteres por token, solo cuando el proveedor no informa uso."""
    return max(1, len(text) // 4) if text else 0


IMAGE_TOKENS = 260  # lo que cuenta una imagen al estimar, sin el base64 (Gemini cobra unos 258 por imagen chica)


def content_text(content) -> str:
    """El texto de un mensaje: un string o, con imágenes, la lista de partes (solo las de texto)."""
    if isinstance(content, list):
        return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("type") == "text")
    return str(content or "")


def content_images(content) -> int:
    return sum(1 for p in content if isinstance(p, dict) and p.get("type") == "image_url") if isinstance(content, list) else 0
