"""Prueba de los proveedores de pago (Anthropic y OpenAI) con respuestas simuladas de cada API: sin claves y sin red.

    python -m pruebas.probar_proveedores            # todo, con corridas del orquestador y el navegador (≈3 min)
    python -m pruebas.probar_proveedores --rapido   # solo las piezas, sin corridas
    python -m pruebas.probar_proveedores --solo 1,2

1. Anthropic · el pedido: el prompt de sistema y el primer mensaje repartidos en bloques con `cache_control` (lo estable
   del rol y sus skills, el spec y el esqueleto, y el final del pedido), sin `temperature`, el esfuerzo del rol en
   `output_config`, `leer_skill` en el formato de herramientas de Anthropic, las respuestas de herramientas juntas y las
   capturas como imágenes en base64. El texto que se manda es el mismo, solo repartido.
2. Anthropic · la API simulada (SSE como la de verdad): streaming, `max_tokens` como respuesta cortada, herramientas (con
   el razonamiento y su firma devueltos tal cual), lectura y escritura de caché, imágenes, errores 429, 503 y 529 (también
   un 529 en mitad del stream, con los tokens que alcanzó a gastar), rechazo y el respaldo por rechazo de Opus y Sonnet.
3. Anthropic · corridas con el orquestador (como el perfil anthropic: Opus, Sonnet y Haiku 5.5), con la API simulada que
   responde como el demo: Completo con la caché en la vuelta 2, skills bajo demanda con la herramienta, el juez final con
   capturas, la continuación de una respuesta cortada y un 529 y un 503 que se reintentan.
4. OpenAI · Chat Completions simulada, con el cliente openai_compat: la lista de modelos sale de la API (sin clave,
   vacía), max_completion_tokens, la temperatura que se quita si el modelo la rechaza, los tokens de razonamiento y de
   su caché, herramientas, imágenes, 429 (límite o sin saldo) y 503, y una corrida con el orquestador. Con Groq el
   pedido sigue siendo el de siempre.
5. Costo real (app/precios.py, precios de config/providers.json): cada pedido con su precio y su caché (y el tramo de
   Haiku sobre 100.000 tokens), metrics.json (costo_real_usd, costo_real por rol, tokens_detalle) contra la cuenta a mano
   pedido por pedido, el demo sin costo real y la tabla por método (costo promedio y por juego aprobado).
6. Perfiles y tope de gasto (pruebas/perfiles.py): el perfil anthropic (claude_reference de cada rol), el perfil openai
   (los modelos de la cuenta con precio; sin clave o sin modelos con precio, no corre), las claves antes de arrancar, el
   plan que no arranca si pasa el tope (sin --confirmar: nunca gasta), una corrida que se corta al llegar al tope y un
   experimento que suma el costo real y se detiene (con la API simulada).

La API simulada valida lo que la de verdad rechaza (temperature, más de 4 marcas de caché, bloques de texto vacíos, un
pedido que termina en el asistente, herramientas sin su respuesta o sin el razonamiento que las precedió) y simula la
caché: guarda el prefijo de cada marca (desde 512 tokens) y cuenta como leído el más largo que ya tenía.
Las corridas van a una carpeta temporal que se borra al final (no tocan runs/ ni la biblioteca de arreglos).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import httpx2
from anthropic import DefaultAsyncHttpxClient

from app import config
from app.models import ModelError
from app.models.anthropic_client import AnthropicClient, label_of
from app.models.demo import DemoClient
from app.unit import agents as extra_agents

FAILS: list[str] = []
CHECKS = 0
CLAUDE = {"planner": "anthropic:claude-opus-5-5", "developer": "anthropic:claude-sonnet-5-5",
          "tester": "anthropic:claude-haiku-5-5", "reviewer": "anthropic:claude-haiku-5-5",
          "playtester": "anthropic:claude-haiku-5-5"}
IDEA = ("Una nave esquiva meteoritos que caen del cielo; 3 vidas y 10 puntos por segundo. Pantalla de inicio y de fin "
        "con reintento.")
MIN_CACHE = 512  # tokens: lo mínimo que guarda la caché en los modelos 5.5 de Claude (documentación de Anthropic)
IMAGE_TOKENS = 800
FAKE_URL = "http://api-simulada.invalid"  # si algo no pasara por la API simulada, falla sin salir a la red
PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5E"
       "rkJggg==")


def check(ok: bool, what: str) -> None:
    global CHECKS
    CHECKS += 1
    print(("  ✓ " if ok else "  ✗ ") + what, flush=True)
    if not ok:
        FAILS.append(what)


def tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def anthropic_cfg() -> dict:
    return config.load_json("providers.json")["providers"]["anthropic"]


# ── la API de Anthropic simulada ──────────────────────────────────────
def sse(events: list[dict]) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode("utf-8")


def message_events(model: str, blocks: list[dict], stop: str, usage: dict, cut: str | None = None) -> list[dict]:
    """Los eventos SSE de una respuesta: message_start (con la entrada y la caché), los bloques por partes y message_delta
    (con la salida). `cut`: un error (overloaded_error…) en mitad del primer texto."""
    events = [{"type": "message_start", "message": {
        "id": "msg_simulado", "type": "message", "role": "assistant", "model": model, "content": [],
        "stop_reason": None, "stop_sequence": None,
        "usage": {"input_tokens": usage["input"], "output_tokens": 1, "cache_creation_input_tokens": usage["write"],
                  "cache_read_input_tokens": usage["read"]}}}]
    for i, b in enumerate(blocks):
        if b["type"] == "thinking":
            events += [{"type": "content_block_start", "index": i,
                        "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
                       {"type": "content_block_delta", "index": i, "delta": {"type": "signature_delta",
                                                                             "signature": b["signature"]}},
                       {"type": "content_block_stop", "index": i}]
        elif b["type"] == "text":
            events.append({"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
            text = b["text"]
            for k in range(0, len(text), 400):
                events.append({"type": "content_block_delta", "index": i,
                               "delta": {"type": "text_delta", "text": text[k:k + 400]}})
                if cut and k >= 400:
                    return events + [{"type": "error", "error": {"type": cut, "message": f"simulado: {cut}"}}]
            if cut:
                return events + [{"type": "error", "error": {"type": cut, "message": f"simulado: {cut}"}}]
            events.append({"type": "content_block_stop", "index": i})
        elif b["type"] == "tool_use":
            events += [{"type": "content_block_start", "index": i,
                        "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}},
                       {"type": "content_block_delta", "index": i,
                        "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"], ensure_ascii=False)}},
                       {"type": "content_block_stop", "index": i}]
    delta = {"stop_reason": stop, "stop_sequence": None}
    if stop == "refusal":
        delta["stop_details"] = {"type": "refusal", "category": "cyber", "explanation": "simulado"}
    return events + [{"type": "message_delta", "delta": delta, "usage": {"output_tokens": usage["output"]}},
                     {"type": "message_stop"}]


class FakeAnthropic:
    """La API de Messages simulada. Responde como el demo (según el rol que reconoce en el prompt de sistema) o, si se le
    da un guion (`script`), con esas respuestas. Valida lo que la API de verdad rechaza y simula la caché de prompts."""

    def __init__(self):
        self.log: list[dict] = []
        self.cache: dict[str, int] = {}
        self.fail: list[tuple[int, str, int | None]] = []  # próximos pedidos con error: (status, tipo, retry-after)
        self.cut: list[str] = []                         # próximos pedidos con un error en mitad del stream
        self.refuse = 0                                   # próximos pedidos que terminan en refusal
        self.script: list[dict] = []                      # respuestas fijas: {"text", "tool", "stop"}
        self.signatures: dict[str, str] = {}              # id de tool_use → firma del razonamiento que lo precedió
        self.demo = DemoClient("demo", {})
        self.n = 0
        defined, _ = extra_agents.load(config.load_json("unit.json"))
        self.prompts = {r: config.load_prompt(r) for r in config.ROLES}
        self.prompts.update({a["id"]: extra_agents.system_prompt(a) for a in defined})

    def http(self):
        return DefaultAsyncHttpxClient(transport=httpx2.MockTransport(self.handle))

    def role_of(self, system: str) -> str:
        found = [r for r, p in self.prompts.items() if p and system.startswith(p)]
        return max(found, key=lambda r: len(self.prompts[r])) if found else ""

    def requests(self, role: str | None = None, ok: bool = True) -> list[dict]:
        return [e for e in self.log if (role is None or e.get("role") == role) and (not ok or e.get("status") == 200)]

    async def handle(self, request):
        body = json.loads(request.content.decode("utf-8"))
        entry = {"body": body, "headers": {k.lower(): v for k, v in request.headers.items()}, "url": str(request.url)}
        self.log.append(entry)
        system = "".join(b["text"] for b in body.get("system") or [])
        entry["role"] = self.role_of(system)
        if self.fail:
            status, kind, after = self.fail.pop(0)
            entry["status"] = status
            return httpx2.Response(status, json={"type": "error", "error": {"type": kind, "message": f"simulado: {kind}"}},
                                   headers={"retry-after": str(after)} if after else {})
        problem = self.validate(body)
        if problem:
            entry["status"], entry["problema"] = 400, problem
            return httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                                                          "message": problem}})
        usage = entry["usage"] = self.cache_usage(body)
        self.n += 1
        signature = f"firma-{self.n}"
        if self.script:
            step = self.script.pop(0)
            text, finish, calls = step.get("text", ""), step.get("stop", "end_turn"), []
            if step.get("tool"):
                calls = [{"function": {"name": step["tool"][0], "arguments": json.dumps(step["tool"][1])}}]
            out_tokens = tokens(text) + 20
        else:
            msgs, choice = self.to_chat(body)
            tools = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                        "parameters": t["input_schema"]}} for t in body.get("tools") or []]
            res = await self.demo.chat(body["model"], system, msgs, max_tokens=body["max_tokens"], role=entry["role"],
                                       tools=tools or None, tool_choice=choice)
            text, calls, out_tokens = res.text, res.tool_calls, res.usage.output_tokens
            finish = {"length": "max_tokens", "tool_calls": "tool_use"}.get(res.finish_reason or "", "end_turn")
        blocks = [{"type": "thinking", "signature": signature}] + ([{"type": "text", "text": text}] if text else [])
        for i, call in enumerate(calls):
            tool_id = f"toolu_{self.n}_{i}"
            self.signatures[tool_id] = signature
            blocks.append({"type": "tool_use", "id": tool_id, "name": call["function"]["name"],
                           "input": json.loads(call["function"]["arguments"] or "{}")})
        if calls and finish == "end_turn":
            finish = "tool_use"
        if self.refuse:
            self.refuse -= 1
            finish, blocks = "refusal", blocks[:1]
        usage["output"] = out_tokens
        entry["status"] = 200
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                               content=sse(message_events(body["model"], blocks, finish, usage,
                                                          self.cut.pop(0) if self.cut else None)))

    def validate(self, body: dict) -> str | None:
        """Lo que la API de verdad rechaza con un 400 en los modelos 5.5."""
        for key in ("temperature", "top_p", "top_k"):
            if key in body:
                return f"{key}: no se acepta en este modelo"
        msgs = body.get("messages") or []
        marks = (sum(1 for b in body.get("system") or [] if b.get("cache_control"))
                 + sum(1 for m in msgs for b in m["content"] if b.get("cache_control")))
        if marks > 4:
            return f"A maximum of 4 blocks with cache_control may be provided. Found {marks}."
        if (body.get("tool_choice") or {}).get("type") in ("any", "tool"):
            return 'tool_choice: type "tool" and "any" are not supported for this model.'
        if not msgs or msgs[0]["role"] != "user":
            return "messages: first message must use the user role"
        if msgs[-1]["role"] != "user":
            return "This model does not support assistant message prefill."
        for b in body.get("system") or []:
            if not b["text"].strip():
                return "system: text content blocks must contain non-whitespace text"
        for i, m in enumerate(msgs):
            for b in m["content"]:
                if b["type"] == "text" and not b["text"].strip():
                    return f"messages.{i}: text content blocks must contain non-whitespace text"
                if b["type"] == "image" and b["source"].get("media_type") not in ("image/png", "image/jpeg",
                                                                                   "image/gif", "image/webp"):
                    return f"messages.{i}: image media type no soportado"
            uses = [b for b in m["content"] if b["type"] == "tool_use"] if m["role"] == "assistant" else []
            if uses:
                after = msgs[i + 1] if i + 1 < len(msgs) else {"role": "", "content": []}
                answered = {b.get("tool_use_id") for b in after["content"] if b["type"] == "tool_result"}
                if after["role"] != "user" or any(u["id"] not in answered for u in uses):
                    return f"messages.{i + 1}: tool_use ids were found without tool_result blocks immediately after"
                signature = self.signatures.get(uses[0]["id"])
                first = m["content"][0]
                if signature and (first.get("type") != "thinking" or first.get("signature") != signature):
                    return (f"messages.{i}.content.0: When thinking is enabled, a final assistant message must start "
                            "with a thinking block (preceding the lastmost set of tool_use and tool_result blocks)")
        return None

    def cache_usage(self, body: dict) -> dict:
        """Caché simulada: en el orden de la API (herramientas, sistema, mensajes) guarda el prefijo de cada marca de
        desde MIN_CACHE tokens; lo leído es el prefijo marcado más largo que ya estaba; lo escrito, lo que va de ahí a la
        última marca."""
        pieces: list[tuple[str, int, bool]] = []
        if body.get("tools"):
            raw = json.dumps(body["tools"], sort_keys=True, ensure_ascii=False)
            pieces.append((raw, tokens(raw), False))
        for b in body.get("system") or []:
            pieces.append(("S" + b["text"], tokens(b["text"]), bool(b.get("cache_control"))))
        for m in body["messages"]:
            for b in m["content"]:
                clean = {k: v for k, v in b.items() if k != "cache_control"}
                raw = m["role"] + json.dumps(clean, sort_keys=True, ensure_ascii=False)
                size = IMAGE_TOKENS if b["type"] == "image" else tokens(raw)
                pieces.append((raw, size, bool(b.get("cache_control"))))
        total = sum(n for _, n, _ in pieces)
        digest, prefix, marks = hashlib.sha256(body["model"].encode()), 0, []
        for raw, size, mark in pieces:
            digest.update(raw.encode("utf-8"))
            prefix += size
            if mark:
                marks.append((digest.hexdigest(), prefix))
        read = max((n for key, n in marks if key in self.cache), default=0)
        last = max((n for _, n in marks if n >= MIN_CACHE), default=0)
        for key, n in marks:
            if n >= MIN_CACHE:
                self.cache.setdefault(key, n)
        write = max(0, last - read)
        return {"input": total - read - write, "write": write, "read": read, "output": 0}

    @staticmethod
    def to_chat(body: dict) -> tuple[list[dict], str | None]:
        """El pedido de vuelta al formato de Chat Completions, para que responda el demo."""
        out: list[dict] = []
        for m in body["messages"]:
            if m["role"] == "user":
                parts = []
                for b in m["content"]:
                    if b["type"] == "tool_result":
                        out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]})
                    elif b["type"] == "text":
                        parts.append({"type": "text", "text": b["text"]})
                    elif b["type"] == "image":
                        src = b["source"]
                        parts.append({"type": "image_url", "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
                if parts:
                    only_text = all(p["type"] == "text" for p in parts)
                    out.append({"role": "user", "content": "".join(p["text"] for p in parts) if only_text else parts})
            else:
                text = "".join(b["text"] for b in m["content"] if b["type"] == "text")
                calls = [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b["input"])}}
                         for b in m["content"] if b["type"] == "tool_use"]
                out.append({"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})})
        return out, ("none" if (body.get("tool_choice") or {}).get("type") == "none" else None)


def simulated(client: AnthropicClient, fake: FakeAnthropic) -> AnthropicClient:
    client.base_url = FAKE_URL
    client.use_http_client(fake.http())
    return client


def marks_of(body: dict) -> int:
    return (sum(1 for b in body.get("system") or [] if b.get("cache_control"))
            + sum(1 for m in body["messages"] for b in m["content"] if b.get("cache_control")))


def user_text(body: dict, index: int = 0) -> str:
    return "".join(b.get("text", "") for b in body["messages"][index]["content"] if b["type"] == "text")


# ── 1. Anthropic · el pedido ──────────────────────────────────────────
def request_pieces() -> None:
    print("1. Anthropic · el pedido", flush=True)
    c = AnthropicClient("anthropic", anthropic_cfg())
    fixed = "INSTRUCCIONES DEL ROL Y SUS SKILLS. " * 40
    system = fixed + "\n\n---\n\nFORMATO DE LOS PARCHES DE ESTA VUELTA."
    head = "SPEC DEL JUEGO:\n\n# Lluvia de meteoritos\n- 3 vidas\n\n"
    user = head + "CÓDIGO ACTUAL (game_v1.html):\n```html\n<canvas></canvas>\n```\n\nFEEDBACK A CORREGIR:\n- arreglar"
    p = c.request("claude-sonnet-5-5", system, [{"role": "user", "content": user}], max_tokens=16000,
                  reasoning_effort="medium", cache={"sistema": len(fixed), "usuario": len(head)})
    sysb = p["system"]
    check(len(sysb) == 2 and sysb[0].get("cache_control") == {"type": "ephemeral"} and "cache_control" not in sysb[1]
          and "".join(b["text"] for b in sysb) == system,
          "sistema en 2 bloques: lo estable del rol y sus skills con cache_control; lo de la vuelta, después y sin marca")
    content = p["messages"][0]["content"]
    check(len(content) == 2 and content[0]["text"] == head and content[0].get("cache_control")
          and "cache_control" not in content[1] and user_text(p) == user,
          "primer mensaje: el spec en su bloque con cache_control y el resto sin marca; el texto es el mismo")
    check(marks_of(p) == 2, f"un pedido suelto: 2 marcas (sistema y spec), sin la del final, que solo pagaría la "
                            f"escritura: {marks_of(p)}")
    follow = [{"role": "user", "content": user}, {"role": "assistant", "content": "parte 1"},
              {"role": "user", "content": "Continúa."}]
    pf = c.request("claude-sonnet-5-5", system, follow, max_tokens=16000, cache={"sistema": len(fixed), "usuario": len(head)})
    check(pf["messages"][-1]["content"][-1].get("cache_control") and marks_of(pf) == 3,
          "una continuación o un reintento: también la marca del final, para que lo relea el pedido siguiente")
    check("temperature" not in p and "thinking" not in p and p.get("output_config") == {"effort": "medium"}
          and p["max_tokens"] == 16000, "sin temperature (los modelos 5.5 no la aceptan); el esfuerzo del rol va en "
          "output_config; el razonamiento, el adaptativo del modelo")
    skeleton = head + "ESQUELETO (game_v0.html):\n```html\n<canvas></canvas>\n```\n\n"
    p = c.request("claude-sonnet-5-5", system, [{"role": "user", "content": skeleton + "ADAPTA EL ESQUELETO"}],
                  max_tokens=16000, cache={"sistema": len(fixed), "usuario": [len(head), len(skeleton)]})
    content = p["messages"][0]["content"]
    check([b["text"] for b in content] == [head, skeleton[len(head):], "ADAPTA EL ESQUELETO"]
          and content[0].get("cache_control") and content[1].get("cache_control") and marks_of(p) == 3,
          "con el esqueleto: el spec y el esqueleto, cada uno con su marca (3 en total)")
    p = c.request("claude-haiku-5-5", system, [{"role": "user", "content": user}], max_tokens=4096)
    check(len(p["system"]) == 1 and p["system"][0]["text"] == system and p["system"][0].get("cache_control")
          and len(p["messages"][0]["content"]) == 1, "sin partes estables: todo el sistema con la marca y el mensaje entero")
    off = AnthropicClient("anthropic", {**anthropic_cfg(), "cache": False})
    p = off.request("claude-haiku-5-5", system, [{"role": "user", "content": user}], max_tokens=4096,
                    cache={"sistema": len(fixed), "usuario": len(head)})
    check(marks_of(p) == 0, "con \"cache\": false en config/providers.json, ninguna marca")

    tool = {"type": "function", "function": {"name": "leer_skill", "description": "Devuelve una skill.",
                                             "parameters": {"type": "object", "properties": {"nombre": {"type": "string"}},
                                                            "required": ["nombre"]}}}
    msgs = [{"role": "user", "content": "pedido"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "toolu_a", "type": "function", "function": {"name": "leer_skill", "arguments": '{"nombre": "x"}'}},
                {"id": "toolu_b", "type": "function", "function": {"name": "leer_skill", "arguments": '{"nombre": "y"}'}}]},
            {"role": "tool", "tool_call_id": "toolu_a", "name": "leer_skill", "content": "cuerpo de x"},
            {"role": "tool", "tool_call_id": "toolu_b", "name": "leer_skill", "content": "cuerpo de y"}]
    p = c.request("claude-sonnet-5-5", "sistema", msgs, max_tokens=4096, tools=[tool], tool_choice="none")
    check(p["tools"] == [{"name": "leer_skill", "description": "Devuelve una skill.",
                          "input_schema": tool["function"]["parameters"]}] and p["tool_choice"] == {"type": "none"},
          "leer_skill en el formato de Anthropic (name, description, input_schema) y tool_choice none")
    first = c.request("claude-sonnet-5-5", system, [{"role": "user", "content": user}], max_tokens=4096, tools=[tool])
    check(first["messages"][0]["content"][-1].get("cache_control"),
          "con herramientas, el primer pedido ya marca su final: las rondas de leer_skill lo releen")
    asst, answers = p["messages"][1], p["messages"][2]
    check([b["type"] for b in asst["content"]] == ["tool_use", "tool_use"] and asst["content"][0]["input"] == {"nombre": "x"}
          and len(p["messages"]) == 3 and [b["tool_use_id"] for b in answers["content"]] == ["toolu_a", "toolu_b"],
          "las llamadas pasan a tool_use y las 2 respuestas van juntas en un solo mensaje con tool_result")
    image = [{"type": "text", "text": "juzga"}, {"type": "image_url", "image_url": {"url": PNG}}]
    p = c.request("claude-haiku-5-5", "sistema", [{"role": "user", "content": image}], max_tokens=4096)
    img = p["messages"][0]["content"][1]
    check(img["type"] == "image" and img["source"]["type"] == "base64" and img["source"]["media_type"] == "image/png"
          and img["source"]["data"] == PNG.split(",", 1)[1], "las capturas (data URL) pasan a bloques image en base64")
    check(label_of("claude-opus-5-5") == "Claude Opus 5.5" and label_of("claude-haiku-5-5") == "Claude Haiku 5.5",
          "nombres de los modelos en la interfaz (Claude Opus 5.5…)")
    ids = [m.id for m in asyncio.run(_models(c))]
    check(ids == ([] if not c.available() else ["anthropic:claude-opus-5-5", "anthropic:claude-sonnet-5-5",
                                                "anthropic:claude-haiku-5-5"]),
          "la lista de modelos sale de config/providers.json (vacía sin ANTHROPIC_API_KEY)")


async def _models(c):
    return await c.list_models()


# ── 2. Anthropic · la API simulada ────────────────────────────────────
async def api_runs() -> None:
    print("2. Anthropic · la API simulada", flush=True)
    fake = FakeAnthropic()
    c = simulated(AnthropicClient("anthropic", anthropic_cfg()), fake)
    os.environ.setdefault(c.api_key_env, "clave-de-prueba-sin-red")
    system = "INSTRUCCIONES DEL ROL. " * 200
    user = "SPEC DEL JUEGO:\n\n" + "- regla con números\n" * 300 + "\nEscribe el juego completo."
    cache = {"sistema": len(system), "usuario": len(user) - len("Escribe el juego completo.")}

    deltas: list[str] = []
    fake.script = [{"text": "```html\n<canvas></canvas>\n" + "// línea\n" * 300 + "```"}]
    res = await c.chat("claude-sonnet-5-5", system, [{"role": "user", "content": user}], max_tokens=16000,
                       temperature=0.4, on_delta=lambda kind, chunk: deltas.append(kind), cache=cache)
    first = fake.log[-1]
    u = first["usage"]
    check(res.text.startswith("```html") and res.finish_reason == "stop" and deltas.count("text") >= 3,
          f"streaming: el texto llega por partes ({deltas.count('text')} fragmentos) y termina con end_turn → stop")
    check("temperature" not in first["body"] and first["url"].startswith(FAKE_URL),
          "la temperatura del rol no se manda; el pedido va a la API simulada")
    check(res.usage.input_tokens == u["input"] + u["write"] + u["read"] and res.usage.cache_write_tokens == u["write"]
          and u["write"] > 0 and res.usage.cache_read_tokens == 0 and res.usage.output_tokens == u["output"],
          f"uso: entrada = sin caché + escrita + leída ({u['input']} + {u['write']} + {u['read']}); la primera vez escribe")
    fake.script = [{"text": "segunda respuesta"}]
    res = await c.chat("claude-sonnet-5-5", system, [{"role": "user", "content": user.replace("Escribe el juego "
                                                                                              "completo.", "Corrige.")}],
                       max_tokens=16000, cache=cache)
    check(res.usage.cache_read_tokens > 0 and res.usage.cache_read_tokens >= u["write"] - tokens("Escribe el juego completo.") - 50,
          f"un pedido con el mismo sistema y spec lee de la caché ({res.usage.cache_read_tokens} tokens)")

    fake.script = [{"text": "```html\n<canvas>", "stop": "max_tokens"}]
    res = await c.chat("claude-haiku-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=64)
    check(res.finish_reason == "length", "stop_reason max_tokens → finish_reason length (el orquestador pide continuar)")
    fake.script = [{"text": "", "stop": "max_tokens"}]
    try:
        await c.chat("claude-haiku-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=64)
        check(False, "sin texto y cortada: error length")
    except ModelError as err:
        check(err.kind == "length" and err.usage is not None, "sin texto y cortada: error length (el orquestador sube "
                                                              "max_tokens), con los tokens gastados")

    tool = {"type": "function", "function": {"name": "leer_skill", "description": "skill",
                                             "parameters": {"type": "object", "properties": {"nombre": {"type": "string"}}}}}
    fake.script = [{"text": "", "tool": ("leer_skill", {"nombre": "bucle-de-juego-paso-fijo"})},
                   {"text": "listo, con la skill"}]
    msgs = [{"role": "user", "content": "pedido"}]
    res = await c.chat("claude-sonnet-5-5", system, msgs, max_tokens=4096, tools=[tool])
    call = res.tool_calls[0] if res.tool_calls else {}
    check(res.finish_reason == "tool_calls" and call.get("function", {}).get("name") == "leer_skill"
          and json.loads(call["function"]["arguments"]) == {"nombre": "bucle-de-juego-paso-fijo"},
          "herramientas: tool_use → una llamada a leer_skill con sus argumentos, como en Chat Completions")
    msgs += [{"role": "assistant", "content": res.text, "tool_calls": res.tool_calls},
             {"role": "tool", "tool_call_id": call["id"], "name": "leer_skill", "content": "cuerpo de la skill"}]
    res = await c.chat("claude-sonnet-5-5", system, msgs, max_tokens=4096, tools=[tool])
    sent = fake.log[-1]["body"]["messages"][1]["content"]
    check(res.text == "listo, con la skill" and sent[0]["type"] == "thinking" and sent[0]["signature"]
          and sent[-1]["type"] == "tool_use", "la respuesta siguiente devuelve el razonamiento (con su firma) y el tool_use "
                                              "tal cual, y la API lo acepta")
    check(fake.log[-1]["usage"]["read"] > 0, "y lee de la caché lo que escribió el pedido anterior (marca al final)")

    fake.script = [{"text": "veo la captura"}]
    res = await c.chat("claude-haiku-5-5", system, [{"role": "user", "content": [
        {"type": "text", "text": "juzga"}, {"type": "image_url", "image_url": {"url": PNG}}]}], max_tokens=4096)
    block = fake.log[-1]["body"]["messages"][0]["content"][1]
    check(res.text == "veo la captura" and block["type"] == "image" and block["source"]["media_type"] == "image/png",
          "imágenes: la captura llega como bloque image y la API la acepta")

    async def failing(status, kind, after=None, cut=None):
        if cut:
            fake.cut.append(cut)
            fake.script = [{"text": "x" * 2000}]
        else:
            fake.fail.append((status, kind, after))
        try:
            await c.chat("claude-haiku-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=4096)
        except ModelError as err:
            return err
        return None

    err = await failing(429, "rate_limit_error", 7)
    check(err is not None and err.kind == "rate_limit" and err.retryable and err.status == 429 and err.retry_after == 7,
          "429: límite de solicitudes, se reintenta con el retry-after de la API (7 s)")
    err = await failing(503, "api_error")
    check(err is not None and err.kind == "server" and err.retryable and err.status == 503, "503: error del proveedor, "
                                                                                             "se reintenta")
    err = await failing(529, "overloaded_error", 3)
    check(err is not None and err.kind == "server" and err.retryable and err.status == 529 and "sobrecargado" in str(err),
          "529: Anthropic sobrecargado, se reintenta (con --sin-reintentos-503 corta, como un 503)")
    err = await failing(0, "", cut="overloaded_error")
    check(err is not None and err.kind == "server" and err.status == 529 and err.retryable and err.usage is not None
          and err.usage.input_tokens > 0, "529 en mitad del stream: se reintenta y cuenta la entrada que ya se cobró")
    err = await failing(401, "authentication_error")
    check(err is not None and err.kind == "auth" and not err.retryable, "401: clave inválida, no se reintenta")
    err = await failing(400, "invalid_request_error")
    check(err is not None and err.kind == "bad_request" and err.status == 400 and not err.retryable,
          "400: pedido rechazado (el orquestador lo usa para seguir sin imágenes o sin herramientas)")
    fake.refuse, fake.script, err = 1, [{"text": "no"}], None
    try:
        await c.chat("claude-haiku-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=4096)
    except ModelError as e:
        err = e
    check(err is not None and err.kind == "refusal" and not err.retryable,
          "stop_reason refusal: error que no se reintenta")

    fake.script = [{"text": "opus"}, {"text": "haiku"}]
    await c.chat("claude-opus-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=4096)
    opus = fake.log[-1]
    await c.chat("claude-haiku-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=4096)
    haiku = fake.log[-1]
    check(opus["body"].get("fallbacks") == "default" and "server-side-fallback-2026-07-01" in opus["headers"].get(
          "anthropic-beta", "") and "fallbacks" not in haiku["body"] and "anthropic-beta" not in haiku["headers"],
          "respaldo por rechazo: Opus y Sonnet lo piden (fallbacks default, beta); Haiku no lo tiene")
    check(opus["headers"].get("anthropic-version") == "2026-10-21" and "authorization" in opus["headers"],
          "el SDK manda la versión de la API (2026-10-21) y la clave en la cabecera Authorization")
    fake.fail.append((400, "invalid_request_error", None))
    err = None
    try:
        await c.chat("claude-sonnet-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=4096)
    except ModelError as e:
        err = e
    check(err is not None and err.kind == "bad_request" and c.fallback is not None,
          "un 400 que no habla del respaldo es un error del pedido y el respaldo sigue")

    async def fallback_rejected(request):
        body = json.loads(request.content.decode("utf-8"))
        if "fallbacks" in body:
            return httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error",
                                                                          "message": "fallbacks: Extra inputs are not permitted"}})
        return await fake.handle(request)

    picky = AnthropicClient("anthropic", anthropic_cfg())
    picky.base_url = FAKE_URL
    picky.use_http_client(DefaultAsyncHttpxClient(transport=httpx2.MockTransport(fallback_rejected)))
    fake.script = [{"text": "sin respaldo"}]
    res = await picky.chat("claude-sonnet-5-5", system, [{"role": "user", "content": "pedido"}], max_tokens=4096)
    check(res.text == "sin respaldo" and picky.fallback is None and "fallbacks" not in fake.log[-1]["body"],
          "si la API no acepta el respaldo (400 que lo nombra), se repite sin él y se sigue sin él")


# ── 3. Anthropic · corridas con el orquestador ────────────────────────
class temp_runs:
    """Las corridas en una carpeta temporal y sin guardar arreglos (config/unit.json no se toca)."""

    def __enter__(self):
        self.folder = Path(tempfile.mkdtemp(prefix="corridas-simuladas-"))
        self.runs, config.RUNS_DIR = config.RUNS_DIR, self.folder
        self.load = config.load_json
        original = self.load

        def load_json(name: str):
            data = original(name)
            return {**data, "guardar_arreglos": False, "fallback_model": ""} if name == "unit.json" else data

        config.load_json = load_json
        return self

    def __exit__(self, *exc):
        config.RUNS_DIR, config.load_json = self.runs, self.load
        shutil.rmtree(self.folder, ignore_errors=True)


async def run_simulated(req) -> tuple:
    from app import main as server
    created = await server.create_run(req)
    run = server.manager.get(created["run_id"])
    await run.task
    m = json.loads((run.folder / "metrics.json").read_text(encoding="utf-8"))
    calls = {r: t["calls"] for r, t in m["tokens"].items() if t["calls"]}
    print(f"  · {m['metodo']['nombre']} · {m['mode']}: {m['status']}, {m['rounds']} vuelta(s), "
          f"{m['tokens_total']:,} tokens, llamadas {calls}", flush=True)
    return run, m


def free_request(metodo="completo", **kw):
    from app.main import RunRequest
    return RunRequest(prompt=IDEA, models=CLAUDE, mode="libre", metodo={"id": metodo}, **kw)


def classic_request(tipo_id: str, metodo: str):
    from app import clasicos
    from app.main import RunRequest
    tipo = clasicos.get(tipo_id)
    opts = clasicos.normalize_choice(tipo, None)
    prompt = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts), clasicos.load_sections()[0])
    return RunRequest(prompt=prompt, models=CLAUDE, mode="clasico", clasico=tipo_id, opciones=opts, metodo={"id": metodo})


async def orchestrator_runs() -> None:
    print("3. Anthropic · corridas con el orquestador", flush=True)
    from app import main as server
    from app.unit import orchestrator
    os.environ.setdefault("ANTHROPIC_API_KEY", "clave-de-prueba-sin-red")
    fake = FakeAnthropic()
    simulated(server.registry.clients["anthropic"], fake)
    with temp_runs():
        run, m = await run_simulated(free_request(agents=["playtester"]))
        ok = fake.requests()
        check(m["approved"] and m["rounds"] == 2 and not [e for e in fake.log if e.get("status") != 200],
              "Completo · libre con Opus, Sonnet y Haiku: aprobado en 2 vueltas, sin ningún pedido rechazado por la API")
        check(all("temperature" not in e["body"] and marks_of(e["body"]) <= 4 and e["body"]["system"][0].get("cache_control")
                  for e in ok), "ningún pedido manda temperature ni pasa de 4 marcas; todos marcan su prompt de sistema")
        dev = fake.requests("developer")
        check(len(dev) == 2 and dev[1]["usage"]["read"] > 0 and dev[0]["usage"]["write"] > 0,
              f"developer: la vuelta 1 escribe en la caché ({dev[0]['usage']['write'] if dev else 0} tokens) y la vuelta 2 "
              f"lee el sistema y el spec ({dev[1]['usage']['read'] if len(dev) > 1 else 0} tokens)")
        check(len(dev) == 2 and user_text(dev[0]["body"]).startswith("SPEC DEL JUEGO") and user_text(dev[1]["body"]).find(
              "CÓDIGO ACTUAL") > 0 and dev[0]["body"]["messages"][0]["content"][0]["text"]
              == dev[1]["body"]["messages"][0]["content"][0]["text"],
              "el bloque del spec es idéntico en las dos vueltas (por eso se lee de la caché)")
        total = sum(e["usage"]["input"] + e["usage"]["write"] + e["usage"]["read"] for e in dev)
        check(m["tokens"]["developer"]["input"] == total,
              f"metrics.json: la entrada del developer suma lo leído y lo escrito en caché ({total:,})")
        by_model = {e["body"]["model"]: e for e in ok}
        check(set(by_model) == {"claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"}
              and by_model["claude-opus-5-5"]["body"].get("fallbacks") == "default"
              and "fallbacks" not in by_model["claude-haiku-5-5"]["body"],
              "cada rol con su modelo (planner Opus, developer Sonnet, tester, reviewer y playtester Haiku)")
        effort = {e["role"]: (e["body"].get("output_config") or {}).get("effort") for e in ok}
        roles_cfg = config.load_json("unit.json")["roles"]
        check(all(effort.get(r) == roles_cfg[r].get("reasoning_effort") for r in ("planner", "developer", "tester", "reviewer")
                  if r in effort), f"el esfuerzo de cada rol sale de su reasoning_effort ({effort})")

        fake.log.clear()
        run, m = await run_simulated(free_request(skills_modo="bajo_demanda"))
        tool_turns = [e for e in fake.requests() if any(b["type"] == "tool_result" for msg in e["body"]["messages"]
                                                        for b in msg["content"])]
        reads = [r for role in ("planner", "developer") for r in m["skills"][role]["leidas"]]
        check(m["approved"] and tool_turns and all(r["via"] == "herramienta" for r in reads) and len(reads) >= 2
              and not [e for e in fake.log if e.get("status") != 200],
              f"skills bajo demanda: el planner y el developer leen con la herramienta ({len(reads)} lecturas) y la API "
              "acepta el razonamiento devuelto")
        check(all(e["usage"]["read"] > 0 for e in tool_turns), "cada ronda de la herramienta lee de la caché lo anterior")

        fake.log.clear()
        run, m = await run_simulated(classic_request("serpiente", "juez_final"))
        rev = fake.requests("reviewer")
        images = [b for e in rev for b in e["body"]["messages"][0]["content"] if b["type"] == "image"]
        check(m["status"] in ("approved", "not_approved") and rev and len(images) >= 1
              and all(b["source"]["type"] == "base64" for b in images) and (m["jueces_al_final"] or {}).get("capturas"),
              f"Developer + juez final · serpiente: el reviewer (Haiku) recibe {len(images)} captura(s) como imágenes")
        skel = fake.requests("developer")[:1]
        content = skel[0]["body"]["messages"][0]["content"] if skel else []
        check(len(content) == 3 and content[1]["text"].startswith("ESQUELETO") and content[0].get("cache_control")
              and content[1].get("cache_control") and "cache_control" not in content[2],
              "la vuelta del esqueleto marca el spec y el esqueleto para la caché")

        fake.log.clear()
        DemoClient.reinicio_al_continuar = "completo"
        try:
            run, m = await run_simulated(free_request())
        finally:
            DemoClient.reinicio_al_continuar = ""
        dev = fake.requests("developer")
        cont = [e for e in dev if len(e["body"]["messages"]) > 1]
        check(m["approved"] and cont and any(i["kind"] == "respuesta_cortada" for i in m["issues"])
              and all(e["usage"]["read"] > 0 and e["body"]["messages"][-1]["content"][-1].get("cache_control") for e in cont),
              "una respuesta cortada (max_tokens) se continúa: la continuación lee el sistema y el spec de la caché y marca "
              "su final para la siguiente")

        fake.log.clear()
        delays = orchestrator.RETRY_DELAYS
        orchestrator.RETRY_DELAYS = [0, 0, 0, 0]
        fake.fail = [(529, "overloaded_error", None), (503, "api_error", None)]
        try:
            run, m = await run_simulated(free_request())
        finally:
            orchestrator.RETRY_DELAYS = delays
        server_issues = [i["detail"] for i in m["issues"] if i["kind"] == "server"]
        check(m["approved"] and any("529" in d for d in server_issues) and any("503" in d for d in server_issues),
              "un 529 y un 503 del planner se reintentan y la corrida sigue")


# ── 4. OpenAI · Chat Completions simulada ─────────────────────────────
OPENAI_MODELS = ["gpt-6-sol-2026-09-15", "gpt-6-luna-2026-09-15", "text-embedding-3-large", "whisper-1", "dall-e-3",
                 "tts-1-hd", "omni-moderation-latest", "gpt-realtime"]  # nombres de prueba: los de verdad se leen de la API


def chunk(delta: dict | None = None, finish: str | None = None, usage: dict | None = None, model: str = "") -> str:
    data = {"object": "chat.completion.chunk", "model": model,
            "choices": [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish}]}
    if usage:
        data["usage"] = usage
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


class FakeOpenAI:
    """Chat Completions simulada (como la de OpenAI): lista de modelos, streaming con el uso al final (con los tokens de
    su caché y de razonamiento), herramientas por partes y errores. Responde como el demo o con un guion."""

    def __init__(self):
        self.log: list[dict] = []
        self.fail: list[tuple[int, dict, dict]] = []
        self.script: list[dict] = []
        self.reject_temperature = False
        self.demo = DemoClient("demo", {})
        defined, _ = extra_agents.load(config.load_json("unit.json"))
        self.prompts = {r: config.load_prompt(r) for r in config.ROLES}
        self.prompts.update({a["id"]: extra_agents.system_prompt(a) for a in defined})

    def transport(self):
        import httpx
        return httpx.MockTransport(self.handle)

    async def handle(self, request):
        import httpx
        if request.method == "GET":
            self.log.append({"get": str(request.url)})
            return httpx.Response(200, json={"object": "list", "data": [{"id": m, "object": "model"} for m in OPENAI_MODELS]})
        body = json.loads(request.content.decode("utf-8"))
        entry = {"body": body, "headers": {k.lower(): v for k, v in request.headers.items()}}
        self.log.append(entry)
        if self.fail:
            status, error, headers = self.fail.pop(0)
            entry["status"] = status
            return httpx.Response(status, json={"error": error}, headers=headers)
        if self.reject_temperature and "temperature" in body:
            entry["status"] = 400
            return httpx.Response(400, json={"error": {
                "message": f"Unsupported value: 'temperature' does not support {body['temperature']} with this model. "
                           "Only the default (1) value is supported.", "type": "invalid_request_error",
                "param": "temperature", "code": "unsupported_value"}})
        entry["status"] = 200
        system = body["messages"][0]["content"] if body["messages"][0]["role"] == "system" else ""
        found = [r for r, p in self.prompts.items() if p and system.startswith(p)]
        entry["role"] = max(found, key=lambda r: len(self.prompts[r])) if found else ""
        if self.script:
            step = self.script.pop(0)
            text, calls, finish = step.get("text", ""), [], "stop"
            if step.get("tool"):
                calls = [{"id": "call_1", "type": "function",
                          "function": {"name": step["tool"][0], "arguments": json.dumps(step["tool"][1])}}]
                finish = "tool_calls"
        else:
            res = await self.demo.chat(body["model"], system, body["messages"][1:], max_tokens=body["max_completion_tokens"],
                                       role=entry["role"], tools=body.get("tools"), tool_choice=body.get("tool_choice"))
            text, calls = res.text, res.tool_calls
            finish = "tool_calls" if calls else ("length" if res.finish_reason == "length" else "stop")
        model = body["model"]
        out = [chunk({"role": "assistant", "content": ""}, model=model)]
        out += [chunk({"content": text[k:k + 300]}, model=model) for k in range(0, len(text), 300)]
        for i, call in enumerate(calls):
            args = call["function"]["arguments"]
            out.append(chunk({"tool_calls": [{"index": i, "id": call["id"], "type": "function",
                                              "function": {"name": call["function"]["name"], "arguments": ""}}]}, model=model))
            out += [chunk({"tool_calls": [{"index": i, "function": {"arguments": args[k:k + 8]}}]}, model=model)
                    for k in range(0, len(args), 8)]
        out.append(chunk({}, finish, model=model))
        prompt = sum(tokens(json.dumps(m, ensure_ascii=False)) for m in body["messages"])
        completion = tokens(text) + 300
        out.append(chunk(None, usage={"prompt_tokens": prompt, "completion_tokens": completion,
                                      "total_tokens": prompt + completion,
                                      "prompt_tokens_details": {"cached_tokens": prompt // 2},
                                      "completion_tokens_details": {"reasoning_tokens": 300}}, model=model))
        entry["usage"] = {"prompt": prompt, "completion": completion}
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=("".join(out) + "data: [DONE]\n\n").encode())


def openai_client(fake: FakeOpenAI, name: str = "openai"):
    from app.models.openai_compat import OpenAICompatClient
    client = OpenAICompatClient(name, config.load_json("providers.json")["providers"][name])
    client.base_url, client.transport = FAKE_URL, fake.transport()
    return client


async def openai_runs(with_runs: bool) -> None:
    print("4. OpenAI · Chat Completions simulada", flush=True)
    saved = os.environ.get("OPENAI_API_KEY")
    fake = FakeOpenAI()
    c = openai_client(fake)
    os.environ.pop("OPENAI_API_KEY", None)
    try:
        check(await c.list_models() == [] and not c.available() and c.missing_reason() == "falta OPENAI_API_KEY en .env",
              "sin OPENAI_API_KEY: no lista modelos ni los inventa, y dice qué falta")
    finally:
        os.environ["OPENAI_API_KEY"] = saved or "clave-de-prueba-sin-red"
    listed = [m.id for m in await c.list_models()]
    check(listed == ["openai:gpt-6-luna-2026-09-15", "openai:gpt-6-sol-2026-09-15"] and fake.log[-1]["get"].endswith("/models"),
          f"con clave, la lista sale de la API (GET /models) y quita los que no son de chat: {listed}")

    fake.script = [{"text": "respuesta"}]
    image = [{"type": "text", "text": "juzga"}, {"type": "image_url", "image_url": {"url": PNG}}]
    res = await c.chat("gpt-6-sol-2026-09-15", "sistema", [{"role": "user", "content": image}], max_tokens=16000,
                       temperature=0.4, reasoning_effort="medium")
    body = fake.log[-1]["body"]
    check(body.get("max_completion_tokens") == 16000 and "max_tokens" not in body and body["stream"] is True
          and body.get("stream_options") == {"include_usage": True} and body.get("reasoning_effort") == "medium",
          "el pedido usa max_completion_tokens (OpenAI), streaming con el uso al final y el esfuerzo del rol")
    check(body["messages"][1]["content"][1] == {"type": "image_url", "image_url": {"url": PNG}},
          "las capturas van como image_url, como con los demás proveedores")
    u, sent = res.usage, fake.log[-1]["usage"]
    check(res.text == "respuesta" and u.input_tokens == sent["prompt"] and u.output_tokens == sent["completion"]
          and u.cache_read_tokens == sent["prompt"] // 2 and u.reasoning_tokens == 300,
          f"uso: entrada {u.input_tokens} (de ella {u.cache_read_tokens} de su caché), salida {u.output_tokens} "
          f"(de ella {u.reasoning_tokens} de razonamiento)")

    fake.reject_temperature = True
    fake.script = [{"text": "sin temperatura"}]
    res = await c.chat("gpt-6-sol-2026-09-15", "sistema", [{"role": "user", "content": "hola"}], max_tokens=4096,
                       temperature=0.4)
    check(res.text == "sin temperatura" and "temperature" in fake.log[-2]["body"] and "temperature" not in fake.log[-1]["body"],
          "si el modelo rechaza la temperatura (400 que la nombra), se repite sin ella")
    groq = openai_client(fake, "groq")
    os.environ.setdefault("GROQ_API_KEY", "clave-de-prueba-sin-red")
    err = None
    try:
        await groq.chat("openai/gpt-oss-120b", "sistema", [{"role": "user", "content": "hola"}], max_tokens=4096,
                        temperature=0.4, reasoning_effort="medium")
    except ModelError as e:
        err = e
    keys = set(fake.log[-1]["body"])
    check(err is not None and keys == {"model", "messages", "max_tokens", "stream", "temperature", "reasoning_effort",
                                       "stream_options"},
          "con Groq el pedido es el de siempre (max_tokens, sin quitar la temperatura): solo OpenAI tiene esas opciones")
    fake.reject_temperature = False

    tool = {"type": "function", "function": {"name": "leer_skill", "description": "skill",
                                             "parameters": {"type": "object", "properties": {"nombre": {"type": "string"}}}}}
    fake.script = [{"tool": ("leer_skill", {"nombre": "bucle-de-juego-paso-fijo"})}]
    res = await c.chat("gpt-6-sol-2026-09-15", "sistema", [{"role": "user", "content": "hola"}], max_tokens=4096,
                       tools=[tool])
    check(res.finish_reason == "tool_calls" and res.tool_calls[0]["function"]["name"] == "leer_skill"
          and json.loads(res.tool_calls[0]["function"]["arguments"]) == {"nombre": "bucle-de-juego-paso-fijo"}
          and fake.log[-1]["body"]["tools"] == [tool], "herramientas: leer_skill tal cual y la llamada armada por partes")

    async def failing(status, error, headers=None):
        fake.fail.append((status, error, headers or {}))
        try:
            await c.chat("gpt-6-luna-2026-09-15", "sistema", [{"role": "user", "content": "hola"}], max_tokens=100)
        except ModelError as e:
            return e
        return None

    err = await failing(429, {"message": "Rate limit reached for requests", "type": "requests"}, {"retry-after": "9"})
    check(err is not None and err.kind == "rate_limit" and err.retryable and err.retry_after == 9,
          "429 por límite: se reintenta con su retry-after")
    err = await failing(429, {"message": "You exceeded your current quota, please check your plan and billing details.",
                              "type": "insufficient_quota", "code": "insufficient_quota"})
    check(err is not None and err.kind == "auth" and not err.retryable and "saldo" in str(err),
          "429 sin saldo (insufficient_quota): no se reintenta")
    err = await failing(503, {"message": "The server is overloaded", "type": "server_error"})
    check(err is not None and err.kind == "server" and err.retryable, "503: se reintenta")

    if not with_runs:
        return
    from app import main as server
    with temp_runs():
        server.registry.clients["openai"].base_url = FAKE_URL
        server.registry.clients["openai"].transport = fake.transport()
        fake.log.clear()
        models = {"planner": "openai:gpt-6-sol-2026-09-15", "developer": "openai:gpt-6-sol-2026-09-15",
                  "tester": "openai:gpt-6-luna-2026-09-15", "reviewer": "openai:gpt-6-luna-2026-09-15",
                  "playtester": "openai:gpt-6-luna-2026-09-15"}
        from app.main import RunRequest
        run, m = await run_simulated(RunRequest(prompt=IDEA, models=models, mode="libre", metodo={"id": "completo"},
                                                skills_modo="bajo_demanda"))
        posts = [e for e in fake.log if "body" in e]
        check(m["approved"] and posts and all("max_completion_tokens" in e["body"] for e in posts)
              and any(e["body"].get("tools") for e in posts),
              "Completo · libre con OpenAI (skills bajo demanda): aprobado, con max_completion_tokens y la herramienta")
        reads = [r for role in ("planner", "developer") for r in m["skills"][role]["leidas"]]
        check(reads and all(r["via"] == "herramienta" for r in reads), f"leen skills con la herramienta ({len(reads)})")
        real = m.get("costo_real") or {}
        check((m.get("costo_real_usd") or 0) > 0 and real.get("completo") and len(real.get("precios_por_verificar")) == 2
              and m["tokens_detalle"]["razonamiento"] > 0 and m["tokens"]["developer"].get("reasoning", 0) > 0,
              f"metrics.json: costo real US${m.get('costo_real_usd')} con los precios POR VERIFICAR de GPT-6 Sol y Luna, "
              "y los tokens de razonamiento aparte")


# ── 5. costo real ─────────────────────────────────────────────────────
async def cost_runs(with_runs: bool) -> None:
    print("5. costo real", flush=True)
    from app import precios
    haiku = precios.find("anthropic:claude-haiku-5-5")
    cost = precios.call_cost(haiku, input_tokens=10_000, output_tokens=1_000, cache_write=2_000, cache_read=5_000)
    check(abs(cost - (3_000 * 0.10 + 2_000 * 0.125 + 5_000 * 0.01 + 1_000 * 0.50) / 1e6) < 1e-12,
          "Haiku 5.5: entrada sin caché, escritura (1,25×), lectura (0,1×) y salida, cada una con su precio")
    long = precios.call_cost(haiku, input_tokens=150_000, output_tokens=1_000)
    check(abs(long - (150_000 * 0.50 + 1_000 * 2.50) / 1e6) < 1e-12,
          "Haiku 5.5 con más de 100.000 tokens de entrada en el pedido: US$0,50 / 2,50")
    opus, sonnet = precios.find("anthropic:claude-opus-5-5"), precios.find("anthropic:claude-sonnet-5-5")
    check((opus["entrada"], opus["salida"], opus["lectura_cache"]) == (4.0, 20.0, 0.20)
          and (sonnet["entrada"], sonnet["salida"], sonnet["lectura_cache"]) == (2.0, 10.0, 0.10)
          and (haiku["entrada"], haiku["salida"]) == (0.10, 0.50), "precios de config/providers.json: Opus 4/20 (caché "
                                                                    "0,20), Sonnet 2/10 (caché 0,10), Haiku 0,10/0,50")
    sol, luna = precios.find("openai:gpt-6-sol-2026-09-15"), precios.find("openai:gpt-6-luna")
    check(sol and sol["nombre"] == "GPT-6 Sol" and sol.get("por_verificar") and (sol["entrada"], sol["salida"]) == (2.0, 10.0)
          and luna and (luna["entrada"], luna["salida"]) == (0.10, 0.50) and precios.find("openai:gpt-4o") is None,
          "OpenAI por patrón de id: GPT-6 Sol 2/10 y Luna 0,10/0,50, por verificar; otro modelo, sin precio")
    check(precios.find("groq:openai/gpt-oss-120b") is None and precios.find("groq:openai/gpt-oss-120b", reference=True)
          and precios.find("gemini:gemini-3.8-flash") is None,
          "Groq y Gemini (planes gratis) no tienen costo real; Groq pago queda solo como referencia de los planes")
    if not with_runs:
        return
    from app import main as server
    from app.main import RunRequest
    from app.unit import metrics
    os.environ.setdefault("ANTHROPIC_API_KEY", "clave-de-prueba-sin-red")
    fake = FakeAnthropic()
    simulated(server.registry.clients["anthropic"], fake)
    with temp_runs():
        run, m = await run_simulated(free_request(agents=["playtester"]))
        priced = [(precios.find("anthropic:" + e["body"]["model"]), e["usage"]) for e in fake.requests()]
        expected = sum(precios.call_cost(p, input_tokens=u["input"] + u["write"] + u["read"], output_tokens=u["output"],
                                         cache_write=u["write"], cache_read=u["read"]) for p, u in priced)
        flat = sum(precios.call_cost(p, input_tokens=u["input"] + u["write"] + u["read"], output_tokens=u["output"])
                   for p, u in priced)
        check(m["costo_real_usd"] is not None and abs(m["costo_real_usd"] - expected) < 1e-4 and m["costo_real"]["completo"]
              and set(m["costo_real"]["por_rol"]) == {"planner", "developer", "tester", "reviewer", "playtester"},
              f"metrics.json: costo real US${m['costo_real_usd']:.4f}, el mismo que da la cuenta a mano pedido por pedido, "
              "y por rol")
        d = m["tokens_detalle"]
        sums = {k: sum(u[k] for _, u in priced) for k in ("input", "write", "read", "output")}
        check(d == {"entrada_sin_cache": sums["input"], "escritura_cache": sums["write"], "lectura_cache": sums["read"],
                    "salida": sums["output"], "razonamiento": 0},
              f"metrics.json → tokens_detalle: entrada {d['entrada_sin_cache']}, escritura {d['escritura_cache']}, "
              f"lectura {d['lectura_cache']}, salida {d['salida']}")
        check(m["tokens"]["developer"].get("cache_read", 0) > 0 and m["tokens"]["developer"].get("cache_write", 0) > 0
              and m["tokens_total"] == sums["input"] + sums["write"] + sums["read"] + sums["output"],
              "por rol también van la escritura y la lectura de caché; tokens_total sigue siendo toda la entrada + la salida")
        dev = [(p, u) for (p, u), e in zip(priced, fake.requests()) if e["role"] == "developer"]
        dev_cache = sum(precios.call_cost(p, input_tokens=u["input"] + u["write"] + u["read"], output_tokens=u["output"],
                                          cache_write=u["write"], cache_read=u["read"]) for p, u in dev)
        dev_flat = sum(precios.call_cost(p, input_tokens=u["input"] + u["write"] + u["read"], output_tokens=u["output"])
                       for p, u in dev)
        check(dev_cache < dev_flat, f"developer: con la caché US${dev_cache:.5f}, sin caché US${dev_flat:.5f} (la vuelta 2 "
                                    "relee el sistema y el spec)")
        fake.log.clear()
        run2, m2 = await run_simulated(free_request(agents=["playtester"]))
        second = [(precios.find("anthropic:" + e["body"]["model"]), e["usage"]) for e in fake.requests()]
        both = priced + second
        cached = sum(precios.call_cost(p, input_tokens=u["input"] + u["write"] + u["read"], output_tokens=u["output"],
                                       cache_write=u["write"], cache_read=u["read"]) for p, u in both)
        plain = sum(precios.call_cost(p, input_tokens=u["input"] + u["write"] + u["read"], output_tokens=u["output"])
                    for p, u in both)
        check(cached < plain and all(u["read"] > 0 for _, u in second),
              f"2 corridas seguidas (como en el experimento): con la caché US${cached:.4f}, sin caché US${plain:.4f}; en la "
              f"segunda todos los roles releen su prompt de sistema")
        demo = {r: "demo:simulado" for r in CLAUDE}
        _, dm = await run_simulated(RunRequest(prompt=IDEA, models=demo, mode="libre", metodo={"id": "completo"}))
        check(dm["costo_real_usd"] is None and dm["costo_real"]["usd"] is None and "cache_read" not in dm["tokens"]["developer"],
              "una corrida demo no tiene costo real ni tokens de caché (sus métricas quedan como antes)")
        summary = metrics.summarize(metrics.load_all({}))
        group = summary["by_metodo"].get("completo") or {}
        spent = m["costo_real_usd"] + m2["costo_real_usd"]
        approved = int(m["approved"]) + int(m2["approved"])
        check(summary["real_cost_runs"] == 2 and group.get("costo_corridas") == 2 and approved
              and abs(group.get("costo_promedio", 0) - spent / 2) < 1e-4
              and abs(group.get("costo_por_aprobado", 0) - spent / approved) < 1e-4,
              f"pestaña de métricas → por método: costo real promedio (US${spent / 2:.4f}) y costo por juego aprobado "
              "(todo lo gastado ÷ las aprobadas), sin el demo")


# ── 6. perfiles y tope de gasto ───────────────────────────────────────
async def profile_runs(with_runs: bool) -> None:
    print("6. perfiles y tope de gasto", flush=True)
    import subprocess
    from types import SimpleNamespace

    from app.models import Registry
    from pruebas import perfiles
    roles = ("planner", "developer", "tester", "reviewer", "playtester")
    models = perfiles.models_for("anthropic", roles)
    check(models == {"planner": "anthropic:claude-opus-5-5", "developer": "anthropic:claude-sonnet-5-5",
                     "tester": "anthropic:claude-haiku-5-5", "reviewer": "anthropic:claude-haiku-5-5",
                     "playtester": "anthropic:claude-haiku-5-5"},
          "perfil anthropic: planner Opus, developer Sonnet; tester, reviewer y playtester Haiku (claude_reference)")
    _, cheap, problem = await perfiles.resolve("anthropic", roles)
    check(cheap == "anthropic:claude-haiku-5-5" and not problem, "con la cascada, el modelo barato es Haiku")

    fake = FakeOpenAI()
    saved = os.environ.pop("OPENAI_API_KEY", None)
    reload = config.reload_env
    config.reload_env = lambda: None  # que .env no ponga una clave de verdad en esta comprobación
    try:
        models, cheap, problem = await perfiles.resolve("openai", roles)
        check(not models and "OPENAI_API_KEY" in problem, f"perfil openai sin clave: no corre y lo dice («{problem[:60]}…»)")
        os.environ["OPENAI_API_KEY"] = "clave-de-prueba-sin-red"
        registry = Registry()
        registry.clients["openai"].base_url, registry.clients["openai"].transport = FAKE_URL, fake.transport()
        import app.models as models_pkg
        real_registry = models_pkg.Registry
        models_pkg.Registry = lambda: registry
        try:
            models, cheap, problem = await perfiles.resolve("openai", roles)
            check(models.get("planner") == models.get("developer") == "openai:gpt-6-sol-2026-09-15"
                  and {models[r] for r in ("tester", "reviewer", "playtester")} == {"openai:gpt-6-luna-2026-09-15"}
                  and cheap == "openai:gpt-6-luna-2026-09-15" and not problem,
                  "perfil openai con clave: de la lista de la cuenta, el capaz (Sol) para planner y developer y el barato "
                  "(Luna) para el resto y la cascada")
            listed = list(OPENAI_MODELS)
            OPENAI_MODELS[:] = ["gpt-4.1-mini", "text-embedding-3-large"]
            registry.clients["openai"]._cache = None
            try:
                models, cheap, problem = await perfiles.resolve("openai", roles)
            finally:
                OPENAI_MODELS[:] = listed
            check(not models and "gpt-4.1-mini" in problem and "precio" in problem,
                  "si la cuenta no tiene modelos con precio, no corre y muestra los que hay")
        finally:
            models_pkg.Registry = real_registry
        os.environ.pop("ANTHROPIC_API_KEY", None)
        missing = perfiles.missing_keys({"planner": "anthropic:claude-opus-5-5", "tester": "demo:simulado"})
        check(missing == ["anthropic:claude-opus-5-5: falta ANTHROPIC_API_KEY en .env"],
              "antes de arrancar comprueba las claves: sin ANTHROPIC_API_KEY no corre")
    finally:
        config.reload_env = reload
        if saved is not None:
            os.environ["OPENAI_API_KEY"] = saved
        os.environ.setdefault("ANTHROPIC_API_KEY", "clave-de-prueba-sin-red")

    items = []
    anth = perfiles.models_for("anthropic", roles)
    one = perfiles.estimate_run(items, tipo="laberinto", models=anth, metodo={"id": "completo"})
    ref = perfiles.REFERENCIA
    check(abs(one["usd"] - (ref["entrada"] * 2.0 + ref["salida"] * 10.0) / 1e6) < 1e-9,
          f"sin corridas de referencia, una corrida estimada con los precios de Sonnet (≈US${one['usd']:.3f})")
    plan = {"usd": 30.0}
    check(perfiles.over_budget(plan, 25.0) and not perfiles.over_budget({"usd": 24.0}, 25.0),
          "un estimado de US$30 pasa el tope de US$25 (no arranca); uno de US$24, no")
    py = sys.executable
    res = subprocess.run([py, "-m", "pruebas.experimento_metodos", "--perfil", "anthropic", "--metodos", "completo",
                          "--plantillas", "laberinto", "--tope", "0.001"], capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 1 and "pasa el tope" in res.stdout and "tope de gasto: US$0.00" in res.stdout
          and "→" not in res.stdout and "claude-opus-5-5" in res.stdout,
          "experimento_metodos --perfil anthropic --tope 0.001: imprime el plan y no arranca (pasa el tope)")
    res = subprocess.run([py, "-m", "pruebas.experimento_skills", "--perfil", "anthropic", "--modos", "fijas",
                          "--plantillas", "laberinto", "--repeticiones", "2", "--tope", "0.001"],
                         capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 1 and "PLAN · 2 corridas" in res.stdout and "pasa el tope" in res.stdout and "→" not in res.stdout,
          "experimento_skills: --repeticiones y el mismo tope")
    res = subprocess.run([py, "-m", "pruebas.experimento_metodos", "--perfil", "anthropic", "--metodos", "completo",
                          "--plantillas", "laberinto"], capture_output=True, text=True, encoding="utf-8")
    check(res.returncode == 0 and "No arrancó" in res.stdout and "tope de gasto: US$25.00" in res.stdout,
          "sin --confirmar solo imprime el plan, con el tope por defecto (US$25)")
    if not with_runs:
        return

    from app import main as server
    from app.unit import orchestrator
    fake_a = FakeAnthropic()
    simulated(server.registry.clients["anthropic"], fake_a)
    with temp_runs():
        orchestrator.COST_LIMIT_USD = 0.003
        try:
            run, m = await run_simulated(free_request(agents=["playtester"]))
        finally:
            orchestrator.COST_LIMIT_USD = None
        check(m["status"] == "budget" and "tope de gasto" in (m["error"] or "") and m["costo_real_usd"] >= 0.003
              and m["costo_real_usd"] < 0.03, f"una corrida que llega al tope se corta ahí (estado budget, gastó "
                                              f"US${m['costo_real_usd']})")
        from pruebas import experimento_metodos as exp
        over = perfiles.over_budget
        perfiles.over_budget = lambda plan, tope: ""  # el plan estima por lo alto: aquí se prueba el tope durante
        args = SimpleNamespace(demo=False, perfil="anthropic", metodos="completo", plantillas="serpiente",
                               repeticiones=2, saltar=0, reintentos=None, modelo_barato="", confirmar=True,
                               sin_reintentos_503=False, tope=0.06, **{r: "" for r in roles})
        out = __import__("io").StringIO()
        import contextlib
        try:
            with contextlib.redirect_stdout(out):
                code = await exp.main_async(args)
        finally:
            perfiles.over_budget = over
            orchestrator.COST_LIMIT_USD = None
        text = out.getvalue()
        check(code == 3 and "gastado: US$" in text and "se llegó al tope de gasto" in text and text.count("→ ") <= 2
              and orchestrator.COST_LIMIT_USD is None,
              "experimento con tope de US$0,06: suma el costo real de cada corrida, se detiene al llegar y dice cómo retomar")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rapido", action="store_true", help="solo las piezas, sin corridas")
    parser.add_argument("--solo", default="", help="partes a correr, separadas por comas (por ejemplo 1,2)")
    args = parser.parse_args()
    parts = {p.strip() for p in args.solo.split(",") if p.strip()}
    want = (lambda p: not parts or p in parts)  # noqa: E731
    if want("1"):
        request_pieces()
    if want("2"):
        asyncio.run(api_runs())
    if want("3") and not args.rapido:
        asyncio.run(orchestrator_runs())
    if want("4"):
        asyncio.run(openai_runs(not args.rapido))
    if want("5"):
        asyncio.run(cost_runs(not args.rapido))
    if want("6"):
        asyncio.run(profile_runs(not args.rapido))
    print(f"\n{CHECKS - len(FAILS)} de {CHECKS} comprobaciones" + (": todo bien" if not FAILS else ""), flush=True)
    for f in FAILS:
        print(f"  ✗ {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
