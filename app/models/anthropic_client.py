"""Cliente nativo de Anthropic: la API de Messages con el SDK oficial (`anthropic`), no la capa compatible con OpenAI.

El orquestador habla en el formato de Chat Completions (como con los demás proveedores) y este cliente lo traduce:
- **Mensajes:** el prompt de sistema va en `system`; las partes `image_url` (data URL de las capturas) pasan a bloques
  `image` en base64; las respuestas de herramientas (`role: "tool"`) pasan a bloques `tool_result` dentro de un mensaje
  del usuario, todas juntas.
- **Herramientas:** `leer_skill` pasa al formato de Anthropic (`name`, `description`, `input_schema`); `tool_choice:
  "none"` pasa a `{"type": "none"}`. Cuando el modelo pide una herramienta, los bloques de su respuesta (también el de
  razonamiento, con su firma) se guardan y se devuelven tal cual en el pedido siguiente, como pide la API.
- **Streaming**, con la continuación del orquestador: `stop_reason: "max_tokens"` llega como `finish_reason: "length"`.
- **Caché de prompts** (`cache_control`, 5 minutos): hasta 3 marcas por pedido. (1) Al final de la parte estable del
  prompt de sistema: las instrucciones del rol y sus skills (lo que agrega cada vuelta, como el formato de los parches,
  va después). (2) Al final de la parte estable del primer mensaje: el spec que se repite en cada vuelta y, en la vuelta
  del esqueleto, también el esqueleto. (3) Al final del pedido, solo si es probable que se relea: con herramientas
  (rondas de leer_skill) o en un pedido que ya sigue a otro (continuación, reintento); en un pedido suelto solo
  pagaría la escritura (1,25×). Las partes estables las marca el orquestador (`cache={"sistema": n, "usuario": n}`).
- **Uso:** `Usage.input_tokens` es toda la entrada (sin caché + escrita + leída), como con los demás proveedores; la
  escritura y la lectura de caché van aparte en `cache_write_tokens` y `cache_read_tokens`.
- **Sin temperatura:** los modelos 5.5 de Claude no aceptan `temperature` (400), así que no se manda. El
  `reasoning_effort` del rol (low | medium | high) pasa a `output_config.effort`; sin él, el del modelo.
- **Rechazos:** `stop_reason: "refusal"` es un error que no se reintenta. Con `respaldo_por_rechazo` encendido en
  config/providers.json (Opus y Sonnet 5.5), la API reintenta ella misma con otro modelo (`fallbacks: "default"`).
- **Errores:** 429 (límite) y 500, 503 y 529 (sobrecarga) se reintentan desde el orquestador, que decide cuántas
  veces; el SDK no reintenta solo (`max_retries=0`). Un error en mitad del stream se clasifica por su tipo.

La clave se lee de `ANTHROPIC_API_KEY` en .env y nunca se escribe en logs, métricas ni mensajes.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import OrderedDict

import anthropic

from .. import config
from .base import ChatResult, DeltaFn, ModelError, ModelInfo, Usage

EFFORTS = ("low", "medium", "high", "xhigh", "max")
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
KEEP_BLOCKS = 500  # respuestas con herramientas que se recuerdan para devolverlas tal cual
STOP = {"end_turn": "stop", "stop_sequence": "stop", "pause_turn": "stop", "tool_use": "tool_calls",
        "max_tokens": "length", "model_context_window_exceeded": "length"}


class AnthropicClient:
    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.label = cfg.get("label", name)
        self.api_key_env = cfg.get("api_key_env", "ANTHROPIC_API_KEY")
        self.base_url = cfg.get("base_url") or None
        self.models: list[str] = [str(m) for m in cfg.get("models", [])]
        self.min_interval = float(cfg.get("min_interval_s", 0))
        self.cache_on = cfg.get("cache", True) is not False
        fb = cfg.get("respaldo_por_rechazo") or {}
        self.fallback: dict | None = fb if fb.get("activo") else None
        self.http_client = None  # las pruebas ponen uno con respuestas simuladas (pruebas/probar_proveedores.py)
        self._blocks: OrderedDict[str, list[dict]] = OrderedDict()
        self._turn = asyncio.Lock()
        self._last_call = 0.0
        self._sdk: anthropic.AsyncAnthropic | None = None
        self._sdk_key = ""

    # ── disponibilidad ──────────────────────────────────────────────
    @property
    def api_key(self) -> str:
        return config.env(self.api_key_env)

    def available(self) -> bool:
        return bool(self.api_key)

    def missing_reason(self) -> str | None:
        return None if self.available() else f"falta {self.api_key_env} en .env"

    def use_http_client(self, http_client) -> None:
        """Otro cliente HTTP para el SDK (las pruebas usan uno con la API simulada, sin red)."""
        self.http_client, self._sdk = http_client, None

    def sdk(self) -> anthropic.AsyncAnthropic:
        """El cliente del SDK, creado de nuevo si cambió la clave en .env (↻ en la interfaz)."""
        key = self.api_key
        if self._sdk is None or key != self._sdk_key:
            self._sdk = anthropic.AsyncAnthropic(
                api_key=key, base_url=self.base_url, max_retries=0, http_client=self.http_client,
                timeout=anthropic.Timeout(600.0, connect=20.0, read=180.0, write=30.0))
            self._sdk_key = key
        return self._sdk

    # ── catálogo ────────────────────────────────────────────────────
    async def list_models(self) -> list[ModelInfo]:
        """La lista fija de config/providers.json (no se pide a la API)."""
        if not self.available():
            return []
        return [ModelInfo(f"{self.name}:{m}", label_of(m), 1_000_000) for m in self.models]

    # ── pedido ──────────────────────────────────────────────────────
    def request(self, model: str, system: str, messages: list[dict], *, max_tokens: int,
                reasoning_effort: str | None = None, tools: list[dict] | None = None,
                tool_choice: str | None = None, cache: dict | None = None) -> dict:
        """Los parámetros del pedido a la API de Messages (sin `stream`, que pone el SDK)."""
        cache = cache or {}
        mark = {"type": "ephemeral"}
        params: dict = {"model": model, "max_tokens": int(max_tokens),
                        "system": split_blocks(system, int(cache.get("sistema") or len(system)),
                                               mark if self.cache_on else None),
                        "messages": self.convert(messages)}
        if not params["system"]:
            params.pop("system")
        if self.cache_on and params["messages"]:
            first = params["messages"][0]
            stable = cache.get("usuario") or 0
            if first["role"] == "user" and stable:
                first["content"] = split_first_text(first["content"], stable, mark)
            # La marca del final solo cuando es probable que se relea: con herramientas (vienen rondas de leer_skill) o
            # en un pedido que ya sigue a otro (continuación, reintento). En un pedido suelto solo pagaría la escritura.
            last = params["messages"][-1]["content"]
            if (tools or len(params["messages"]) > 1) and last and isinstance(last[-1], dict) \
                    and last[-1].get("type") in ("text", "image", "tool_result", "tool_use"):
                last[-1] = {**last[-1], "cache_control": mark}
        if tools:
            params["tools"] = [convert_tool(t) for t in tools]
            if tool_choice in ("none", "auto"):
                params["tool_choice"] = {"type": tool_choice}
        if reasoning_effort in EFFORTS:
            params["output_config"] = {"effort": reasoning_effort}
        return params

    def convert(self, messages: list[dict]) -> list[dict]:
        """Mensajes de Chat Completions → mensajes de Anthropic."""
        out: list[dict] = []
        for m in messages:
            role = m.get("role")
            if role == "tool":
                block = {"type": "tool_result", "tool_use_id": str(m.get("tool_call_id") or ""),
                         "content": str(m.get("content") or "") or "(vacío)"}
                if out and out[-1]["role"] == "user" and all(b.get("type") == "tool_result" for b in out[-1]["content"]):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            elif role == "assistant":
                calls = m.get("tool_calls") or []
                raw = self._blocks.get(str(calls[0].get("id"))) if calls else None
                if raw is not None:
                    content = [dict(b) for b in raw]
                else:
                    content = text_blocks(m.get("content"))
                    for c in calls:
                        fn = c.get("function") or {}
                        content.append({"type": "tool_use", "id": str(c.get("id") or ""), "name": fn.get("name", ""),
                                        "input": parse_args(fn.get("arguments"))})
                if content:
                    out.append({"role": "assistant", "content": content})
            elif role in ("user", "system"):  # un mensaje de sistema en medio va como texto del usuario
                content = user_blocks(m.get("content"))
                if content:
                    out.append({"role": "user", "content": content})
        return out

    # ── chat ────────────────────────────────────────────────────────
    async def chat(
        self,
        model: str,
        system: str,
        messages: list[dict],
        *,
        max_tokens: int,
        temperature: float | None = None,  # no se manda: los modelos 5.5 de Claude no la aceptan
        reasoning_effort: str | None = None,
        on_delta: DeltaFn | None = None,
        role: str = "",
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        cache: dict | None = None,
    ) -> ChatResult:
        await self._wait_turn()
        params = self.request(model, system, messages, max_tokens=max_tokens, reasoning_effort=reasoning_effort,
                              tools=tools, tool_choice=tool_choice, cache=cache)
        fallback = self.fallback if self.fallback and model in (self.fallback.get("modelos") or []) else None
        while True:
            try:
                return await self._stream(params, on_delta, fallback)
            except ModelError as err:
                # Si la API no acepta el respaldo por rechazo (beta), se sigue sin él el resto de la sesión.
                if fallback and err.status == 400 and "fallback" in str(err).lower():
                    self.fallback, fallback = None, None
                    continue
                raise

    async def _wait_turn(self) -> None:
        if self.min_interval <= 0:
            return
        async with self._turn:
            wait = self._last_call + self.min_interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()

    async def _stream(self, params: dict, on_delta: DeltaFn | None, fallback: dict | None) -> ChatResult:
        client = self.sdk()
        if fallback:
            opener = client.beta.messages.stream(**params, betas=[fallback.get("beta", "server-side-fallback-2026-07-01")],
                                                 fallbacks=fallback.get("fallbacks", "default"))
        else:
            opener = client.messages.stream(**params)
        stream = None
        try:
            async with opener as stream:
                async for event in stream:
                    if event.type != "content_block_delta" or on_delta is None:
                        continue
                    delta = event.delta
                    if delta.type == "text_delta" and delta.text:
                        on_delta("text", delta.text)
                    elif delta.type == "thinking_delta" and delta.thinking:
                        on_delta("reasoning", delta.thinking)
                message = await stream.get_final_message()
        except anthropic.APIStatusError as exc:
            raise status_error(exc, partial_usage(stream)) from None
        except anthropic.APITimeoutError:
            raise ModelError("tiempo de espera agotado (Anthropic)", retryable=True, kind="network",
                             usage=partial_usage(stream)) from None
        except anthropic.APIConnectionError as exc:
            raise ModelError(f"error de red: {type(exc).__name__}", retryable=True, kind="network",
                             usage=partial_usage(stream)) from None
        return self.result(message, params)

    def result(self, message, params: dict) -> ChatResult:
        usage = usage_of(message.usage)
        content = list(message.content or [])
        text = "".join(b.text for b in content if b.type == "text")
        uses = [b for b in content if b.type == "tool_use"]
        calls = [{"id": b.id, "type": "function",
                  "function": {"name": b.name, "arguments": json.dumps(b.input or {}, ensure_ascii=False)}} for b in uses]
        if calls:
            self._blocks[calls[0]["id"]] = [block_dict(b) for b in content]
            while len(self._blocks) > KEEP_BLOCKS:
                self._blocks.popitem(last=False)
        stop = message.stop_reason or ""
        if stop == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise ModelError(f"el modelo rechazó el pedido (refusal{f': {category}' if category else ''})",
                             kind="refusal", usage=usage)
        finish = STOP.get(stop, stop or None)
        if not text.strip() and not calls:
            if finish == "length":
                raise ModelError(f"el modelo gastó los {params['max_tokens']} tokens de límite razonando y no alcanzó "
                                 "a responder", kind="length", usage=usage)
            raise ModelError(f"el modelo devolvió una respuesta vacía (stop_reason={stop})", retryable=True,
                             kind="empty", usage=usage)
        return ChatResult(text=text, usage=usage, finish_reason=finish, model=str(message.model or params["model"]),
                          tool_calls=calls)


# ── traducción de formatos ──────────────────────────────────────────
def label_of(model: str) -> str:
    """claude-opus-5-5 → Claude Opus 5.5."""
    words, nums = [], []
    for part in model.split("-"):
        (nums if part.isdigit() else words).append(part)
    return " ".join(w.capitalize() for w in words) + (f" {'.'.join(nums)}" if nums else "")


def split_blocks(text: str, stable: int, mark: dict | None) -> list[dict]:
    """El prompt de sistema en bloques: la parte estable con la marca de caché y el resto sin ella."""
    stable = max(0, min(stable, len(text)))
    head, tail = text[:stable], text[stable:]
    if not head.strip():
        head, tail = text, ""
    blocks = [{"type": "text", "text": head, **({"cache_control": mark} if mark else {})}] if head.strip() else []
    if tail.strip():
        blocks.append({"type": "text", "text": tail})
    return blocks


def split_first_text(content: list[dict], stable: int | list[int], mark: dict) -> list[dict]:
    """El primer mensaje con la parte estable de su primer texto en bloques propios con la marca de caché: un corte
    (el spec) o dos (el spec y el esqueleto). El texto queda igual, solo repartido en bloques."""
    cuts = sorted({int(c) for c in (stable if isinstance(stable, (list, tuple)) else [stable]) if int(c or 0) > 0})[:2]
    for i, block in enumerate(content):
        if block.get("type") != "text":
            continue
        text, parts, start = block["text"], [], 0
        for cut in cuts:
            piece = text[start:min(cut, len(text))]
            if piece.strip():  # un trozo vacío o solo de espacios se junta con el siguiente
                parts.append({"type": "text", "text": piece, "cache_control": mark})
                start = min(cut, len(text))
        rest = text[start:]
        if not parts:
            return content
        if rest.strip():
            parts.append({"type": "text", "text": rest})
        else:
            parts[-1]["text"] += rest
        return content[:i] + parts + content[i + 1:]
    return content


def text_blocks(content) -> list[dict]:
    if isinstance(content, list):
        return [{"type": "text", "text": str(p.get("text", ""))} for p in content
                if isinstance(p, dict) and p.get("type") == "text" and str(p.get("text", "")).strip()]
    text = str(content or "")
    return [{"type": "text", "text": text}] if text.strip() else []


def user_blocks(content) -> list[dict]:
    if not isinstance(content, list):
        return text_blocks(content)
    out = []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and str(part.get("text", "")).strip():
            out.append({"type": "text", "text": str(part["text"])})
        elif part.get("type") == "image_url":
            image = image_block(str((part.get("image_url") or {}).get("url", "")))
            if image:
                out.append(image)
    return out


def image_block(url: str) -> dict | None:
    """Una imagen de Chat Completions (data URL o http) → bloque `image` de Anthropic."""
    if url.startswith("data:"):
        head, _, data = url.partition(",")
        media = head[5:].split(";")[0].lower() or "image/png"
        if ";base64" not in head or media not in IMAGE_TYPES or not data:
            return None
        return {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}
    if url.startswith(("http://", "https://")):
        return {"type": "image", "source": {"type": "url", "url": url}}
    return None


def convert_tool(tool: dict) -> dict:
    fn = tool.get("function") or tool
    return {"name": fn.get("name", ""), "description": fn.get("description", ""),
            "input_schema": fn.get("parameters") or {"type": "object", "properties": {}}}


def parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def block_dict(block) -> dict:
    """Un bloque de la respuesta como se devuelve en el pedido siguiente (el razonamiento con su firma, tal cual)."""
    kind = block.type
    if kind == "text":
        return {"type": "text", "text": block.text}
    if kind == "thinking":
        return {"type": "thinking", "thinking": block.thinking, "signature": block.signature}
    if kind == "redacted_thinking":
        return {"type": "redacted_thinking", "data": block.data}
    if kind == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input or {}}
    return block.to_dict()


def usage_of(raw) -> Usage:
    if raw is None:
        return Usage(estimated=True)
    fresh = int(getattr(raw, "input_tokens", 0) or 0)
    write = int(getattr(raw, "cache_creation_input_tokens", 0) or 0)
    read = int(getattr(raw, "cache_read_input_tokens", 0) or 0)
    return Usage(fresh + write + read, int(getattr(raw, "output_tokens", 0) or 0),
                 cache_write_tokens=write, cache_read_tokens=read)


def partial_usage(stream) -> Usage | None:
    """Lo que alcanzó a gastar un pedido que falló a mitad del stream (la entrada ya se cobró)."""
    try:
        snapshot = stream.current_message_snapshot if stream is not None else None
    except Exception:  # noqa: BLE001 - sin mensaje todavía
        return None
    return usage_of(snapshot.usage) if snapshot is not None else None


def retry_after(headers) -> float | None:
    try:
        value = headers.get("retry-after") if headers is not None else None
        return max(1.0, min(120.0, float(value))) if value else None
    except (TypeError, ValueError):
        return None


def status_error(exc: anthropic.APIStatusError, usage: Usage | None) -> ModelError:
    """Un error de la API → ModelError con el tipo que entiende el orquestador. En mitad del stream el código HTTP es
    200: manda el tipo del error (`overloaded_error`, `rate_limit_error`, `api_error`…)."""
    kind = str(getattr(exc, "type", "") or "")
    if not kind and isinstance(exc.body, dict):
        kind = str(((exc.body.get("error") or {}) if isinstance(exc.body.get("error"), dict) else {}).get("type") or "")
    status = int(exc.status_code or 0)
    by_type = {"overloaded_error": 529, "rate_limit_error": 429, "api_error": 500, "timeout_error": 504,
               "authentication_error": 401, "permission_error": 403, "billing_error": 402, "not_found_error": 404,
               "request_too_large": 413, "invalid_request_error": 400}
    if status < 400 and kind in by_type:
        status = by_type[kind]
    msg = str(getattr(exc, "api_message", "") or getattr(exc, "message", "") or exc)[:400]
    wait = retry_after(getattr(exc.response, "headers", None))
    if status == 529 or kind == "overloaded_error":
        return ModelError(f"Anthropic está sobrecargado (529): {msg}", status=529, retryable=True, retry_after=wait,
                          kind="server", usage=usage)
    if status == 429:
        return ModelError(f"límite de solicitudes (429): {msg}", status=429, retryable=True, retry_after=wait,
                          kind="rate_limit", usage=usage)
    if status == 413:
        return ModelError(f"la solicitud es demasiado grande (413): {msg}", status=413, kind="too_large", usage=usage)
    if status in (401, 403):
        return ModelError(f"clave inválida o sin permiso ({status}): {msg}", status=status, kind="auth", usage=usage)
    if status == 402 or "credit balance" in msg.lower():
        return ModelError(f"la cuenta no tiene saldo ({status}): {msg}", status=status, kind="auth", usage=usage)
    if status == 404:
        return ModelError(f"modelo no encontrado (404): {msg}", status=404, kind="not_found", usage=usage)
    if status in (408, 409) or status >= 500:
        return ModelError(f"error del proveedor ({status}): {msg}", status=status, retryable=True, retry_after=wait,
                          kind="server", usage=usage)
    return ModelError(f"solicitud rechazada ({status}): {msg}", status=status, kind="bad_request", usage=usage)
