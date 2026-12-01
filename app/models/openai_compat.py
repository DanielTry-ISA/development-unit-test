"""Cliente genérico para APIs compatibles con Chat Completions.

Sirve para OpenRouter, Gemini (endpoint compatible), Groq, OpenAI, Ollama, etc.
Usa streaming para mostrar el progreso en vivo, espaciado mínimo entre
solicitudes (las APIs gratis tienen límites bajos) y errores clasificados
para que el orquestador decida si reintenta.

Opciones por proveedor en config/providers.json (las que no se ponen dejan el pedido como siempre):
- `max_tokens_param`: el nombre del tope de salida (OpenAI usa `max_completion_tokens`; los demás, `max_tokens`).
- `optional_params`: parámetros que se quitan si el modelo los rechaza con un 400 que los nombra, además de
  `stream_options` y `reasoning_effort` (OpenAI: `temperature`, que sus modelos que razonan no aceptan).
Si el proveedor los informa, se cuentan aparte los tokens leídos de su caché (`prompt_tokens_details.cached_tokens`)
y los de razonamiento (`completion_tokens_details.reasoning_tokens`), que ya van dentro de la entrada y la salida.
"""
from __future__ import annotations

import asyncio
import json
import time

import httpx

from .. import config
from .base import (IMAGE_TOKENS, ChatResult, DeltaFn, ModelError, ModelInfo, Usage, content_images, content_text,
                   estimate_tokens)

MODELS_TTL_S = 600


class OpenAICompatClient:
    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.label = cfg.get("label", name)
        self.base_url = cfg["base_url"].rstrip("/")
        self.api_key_env = cfg.get("api_key_env", "")
        self.key_required = cfg.get("key_required", True)
        self.free_only = cfg.get("free_only", False)
        self.min_interval = float(cfg.get("min_interval_s", 0))
        self.exclude = [s.lower() for s in cfg.get("exclude", [])]
        self.fallback_models = cfg.get("models", [])
        self.stream_usage = cfg.get("stream_usage", True)
        self.max_tokens_key = str(cfg.get("max_tokens_param") or "max_tokens")
        self.optional = ("stream_options", "reasoning_effort") + tuple(cfg.get("optional_params") or ())
        self.transport = None  # las pruebas ponen uno con respuestas simuladas (pruebas/probar_proveedores.py)
        self._turn = asyncio.Lock()
        self._last_call = 0.0
        self._cache: tuple[float, list[ModelInfo]] | None = None

    # ── disponibilidad ──────────────────────────────────────────────
    @property
    def api_key(self) -> str:
        return config.env(self.api_key_env) if self.api_key_env else ""

    def available(self) -> bool:
        return bool(self.api_key) or not self.key_required

    def missing_reason(self) -> str | None:
        return None if self.available() else f"falta {self.api_key_env} en .env"

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    # ── catálogo ────────────────────────────────────────────────────
    async def list_models(self) -> list[ModelInfo]:
        if not self.available():
            return []
        if self._cache and time.time() - self._cache[0] < MODELS_TTL_S:
            return self._cache[1]
        models: list[ModelInfo] = []
        try:
            async with httpx.AsyncClient(timeout=20, transport=self.transport) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
                resp.raise_for_status()
                data = resp.json()
            items = data.get("data", []) if isinstance(data, dict) else data
            for item in items or []:
                model_id = str(item.get("id", ""))
                if model_id.startswith("models/"):
                    model_id = model_id[len("models/"):]
                if not model_id or any(x in model_id.lower() for x in self.exclude):
                    continue
                if self.free_only and not _is_free(item):
                    continue
                outputs = (item.get("architecture") or {}).get("output_modalities")
                if outputs and "text" not in outputs:
                    continue
                label = item.get("name") or item.get("display_name") or model_id
                models.append(ModelInfo(f"{self.name}:{model_id}", str(label), item.get("context_length")))
        except (httpx.HTTPError, ValueError, AttributeError):
            models = []
        if models:
            models.sort(key=lambda m: m.label.lower())
            self._cache = (time.time(), models)
            return models
        # Si no se pudo listar, se ofrecen los modelos sugeridos en la configuración.
        return [ModelInfo(f"{self.name}:{m}", m) for m in self.fallback_models]

    # ── chat ────────────────────────────────────────────────────────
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
        await self._wait_turn()
        payload: dict = {
            "model": model,
            "messages": [{"role": "system", "content": system}, *messages],
            self.max_tokens_key: max_tokens,
            "stream": True,
        }
        if tools:
            # Si el proveedor no acepta herramientas responde 400: el orquestador pasa al protocolo de texto.
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        if temperature is not None:
            payload["temperature"] = temperature
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        if self.stream_usage:
            payload["stream_options"] = {"include_usage": True}
        # Parámetros opcionales: si el proveedor o el modelo no los acepta (400 que los
        # menciona), se quitan y se reintenta. Pasa con modelos que no razonan.
        optional = self.optional
        while True:
            try:
                return await self._stream(payload, on_delta)
            except ModelError as err:
                rejected = [k for k in optional if k in payload and k in str(err).lower()]
                if err.status in (400, 422) and rejected:
                    for key in rejected:
                        payload.pop(key)
                    continue
                raise

    async def _wait_turn(self) -> None:
        """Espaciado mínimo entre solicitudes al mismo proveedor."""
        if self.min_interval <= 0:
            return
        async with self._turn:
            wait = self._last_call + self.min_interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()

    async def _stream(self, payload: dict, on_delta: DeltaFn | None) -> ChatResult:
        url = f"{self.base_url}/chat/completions"
        parts: list[str] = []
        reasoning_chars = 0
        usage_raw: dict | None = None
        finish: str | None = None
        calls: dict[int, dict] = {}  # llamadas a herramientas, armadas por partes
        model_used = payload["model"]
        timeout = httpx.Timeout(connect=20.0, read=180.0, write=30.0, pool=30.0)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self.transport) as client:
                async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise _http_error(resp.status_code, body, resp.headers)
                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue  # comentarios SSE como ": OPENROUTER PROCESSING"
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            continue
                        if chunk.get("error"):
                            raise _stream_error(chunk["error"])
                        model_used = chunk.get("model") or model_used
                        usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage")
                        if usage:
                            usage_raw = usage
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            text = delta.get("content")
                            if text:
                                parts.append(text)
                                if on_delta:
                                    on_delta("text", text)
                            for pos, part in enumerate(delta.get("tool_calls") or []):
                                _merge_tool_call(calls, pos, part)
                            thinking = delta.get("reasoning") or delta.get("reasoning_content")
                            if thinking:
                                reasoning_chars += len(thinking)
                                if on_delta:
                                    on_delta("reasoning", thinking)
                            if choice.get("finish_reason"):
                                finish = choice["finish_reason"]
        except httpx.TimeoutException as exc:
            raise ModelError(f"tiempo de espera agotado ({type(exc).__name__})", retryable=True, kind="network")
        except httpx.TransportError as exc:
            raise ModelError(f"error de red: {exc}", retryable=True, kind="network")

        text = "".join(parts)
        tool_calls = [_finish_tool_call(calls[i]) for i in sorted(calls)]
        if usage_raw:
            prompt_tokens = int(usage_raw.get("prompt_tokens") or 0)
            completion = int(usage_raw.get("completion_tokens") or 0)
            # Gemini deja el razonamiento fuera de completion_tokens, pero lo cobra y lo suma en total_tokens:
            # la diferencia cuenta como salida. Si total = entrada + salida (Groq, OpenRouter), no cambia nada.
            hidden = int(usage_raw.get("total_tokens") or 0) - prompt_tokens - completion
            usage = Usage(prompt_tokens, completion + max(0, hidden),
                          cache_read_tokens=_detail(usage_raw, "prompt_tokens_details", "cached_tokens"),
                          reasoning_tokens=_detail(usage_raw, "completion_tokens_details", "reasoning_tokens"))
        else:
            prompt_text = "".join(content_text(m.get("content", "")) for m in payload["messages"])
            images = sum(content_images(m.get("content")) for m in payload["messages"])
            usage = Usage(estimate_tokens(prompt_text) + images * IMAGE_TOKENS,
                          estimate_tokens(text) + reasoning_chars // 4, estimated=True)
        if not text.strip() and not tool_calls:
            if finish == "length":
                # Los modelos que razonan pueden gastar todo max_tokens antes de responder.
                raise ModelError(
                    f"el modelo gastó los {payload.get('max_tokens') or payload.get('max_completion_tokens')} tokens de límite razonando y no alcanzó a responder",
                    kind="length", usage=usage,
                )
            raise ModelError(f"el modelo devolvió una respuesta vacía (finish_reason={finish})",
                             retryable=True, kind="empty", usage=usage)
        return ChatResult(text=text, usage=usage, finish_reason=finish, model=model_used, tool_calls=tool_calls)


# ── utilidades ──────────────────────────────────────────────────────
def _detail(usage: dict, group: str, key: str) -> int:
    """Un detalle del uso que algunos proveedores informan (OpenAI: tokens leídos de su caché y de razonamiento)."""
    try:
        return int(((usage.get(group) or {}) if isinstance(usage.get(group), dict) else {}).get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _merge_tool_call(calls: dict[int, dict], pos: int, part: dict) -> None:
    """Junta los pedazos de una llamada a herramienta que llegan por streaming. OpenAI y Groq mandan el
    nombre una vez y los argumentos por partes, con `index`; Gemini la manda entera, a veces sin `index`,
    y con su firma en `extra_content`, que se guarda tal cual para devolverla en el siguiente pedido."""
    if not isinstance(part, dict):
        return
    idx = part.get("index")
    idx = idx if isinstance(idx, int) else pos
    slot = calls.setdefault(idx, {"id": "", "type": "function", "function": {"name": ""}, "_args": []})
    if part.get("id"):
        slot["id"] = part["id"]
    fn = part.get("function") or {}
    if fn.get("name") and not slot["function"]["name"]:
        slot["function"]["name"] = fn["name"]
    if fn.get("arguments"):
        slot["_args"].append(fn["arguments"] if isinstance(fn["arguments"], str) else json.dumps(fn["arguments"]))
    for key, value in part.items():
        if key not in ("index", "id", "type", "function"):
            slot[key] = value


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False


def _finish_tool_call(slot: dict) -> dict:
    pieces = slot.pop("_args")
    args = "".join(pieces)
    if pieces and not _is_json(args) and _is_json(pieces[-1]):
        args = pieces[-1]  # algún proveedor repite los argumentos completos en cada pedazo
    slot["function"]["arguments"] = args or "{}"
    if not slot["id"]:
        slot["id"] = f"llamada_{abs(hash(args)) % 10**8}"
    return slot
def _is_free(item: dict) -> bool:
    if str(item.get("id", "")).endswith(":free"):
        return True
    pricing = item.get("pricing") or {}
    try:
        return float(pricing.get("prompt", 1)) == 0 and float(pricing.get("completion", 1)) == 0
    except (TypeError, ValueError):
        return False


def _extract_message(body: str) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()[:300]
    if isinstance(data, list) and data:
        data = data[0]
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        msg = str(err.get("message") or "")
        raw = (err.get("metadata") or {}).get("raw")
        if raw and str(raw) not in msg:
            msg = f"{msg} · {str(raw)[:200]}"
        return msg[:400]
    if isinstance(err, str):
        return err[:400]
    return body.strip()[:300]


def _retry_after(headers: httpx.Headers) -> float | None:
    value = headers.get("retry-after")
    if value:
        try:
            return max(1.0, min(120.0, float(value)))
        except ValueError:
            pass
    reset = headers.get("x-ratelimit-reset")
    if reset:
        try:
            num = float(reset)
            secs = num / 1000 - time.time() if num > 1e12 else num
            if secs > 0:
                return max(1.0, min(120.0, secs))
        except ValueError:
            pass
    return None


def _http_error(status: int, body: str, headers: httpx.Headers) -> ModelError:
    msg = _extract_message(body) or f"HTTP {status}"
    low = msg.lower()
    if status == 429:
        if "insufficient_quota" in low or "exceeded your current quota" in low:  # OpenAI: sin saldo, no se reintenta
            return ModelError(f"la cuenta no tiene saldo (429): {msg}", status=429, kind="auth")
        if any(k in low for k in ("per-day", "per day", "perday", "daily")):
            return ModelError(f"límite diario del plan gratis alcanzado: {msg}", status=429, kind="rate_limit")
        return ModelError(f"límite de solicitudes (429): {msg}", status=429, retryable=True,
                          retry_after=_retry_after(headers), kind="rate_limit")
    if status == 413:  # Groq: la entrada sola supera los tokens por minuto del plan; reintentar no sirve
        return ModelError(f"la solicitud supera el límite de tokens por minuto del plan (413): {msg}",
                          status=413, kind="too_large")
    if status in (401, 403):
        return ModelError(f"clave inválida o sin permiso ({status}): {msg}", status=status, kind="auth")
    if status == 402:
        return ModelError(f"la cuenta no tiene saldo para este modelo (402): {msg}", status=status, kind="auth")
    if status == 404:
        return ModelError(f"modelo no encontrado (404): {msg}", status=status, kind="not_found")
    if status in (408, 409) or status >= 500:
        return ModelError(f"error del proveedor ({status}): {msg}", status=status, retryable=True, kind="server")
    return ModelError(f"solicitud rechazada ({status}): {msg}", status=status, kind="bad_request")


def _stream_error(err) -> ModelError:
    if not isinstance(err, dict):
        return ModelError(f"error del proveedor: {err}", retryable=True, kind="server")
    code = err.get("code")
    msg = str(err.get("message") or err)[:400]
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = None
    if code == 429:
        return ModelError(f"límite de solicitudes (429): {msg}", status=429, retryable=True, kind="rate_limit")
    retryable = code is None or code >= 500
    return ModelError(f"error del proveedor ({code or 'stream'}): {msg}", status=code, retryable=retryable, kind="server")
