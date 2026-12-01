"""Registro de proveedores: lee config/providers.json y crea un cliente por proveedor."""
from __future__ import annotations

import asyncio

from .. import config
from .anthropic_client import AnthropicClient
from .base import ModelClient, ModelError
from .demo import DemoClient
from .openai_compat import OpenAICompatClient

CLIENT_TYPES = {
    "openai_compat": OpenAICompatClient,
    "anthropic": AnthropicClient,
    "demo": DemoClient,
}


class Registry:
    def __init__(self) -> None:
        self.clients: dict[str, ModelClient] = {}
        cfg = config.load_json("providers.json")
        for name, pcfg in cfg["providers"].items():
            if pcfg.get("enabled", True) is False:
                continue
            kind = pcfg.get("type", "openai_compat")
            if kind not in CLIENT_TYPES:
                raise ValueError(f"tipo de proveedor desconocido en providers.json: {kind}")
            self.clients[name] = CLIENT_TYPES[kind](name, pcfg)

    def resolve(self, model_id: str) -> tuple[ModelClient, str]:
        """'openrouter:qwen/qwen3-coder:free' → (cliente de openrouter, 'qwen/qwen3-coder:free')."""
        if not model_id or ":" not in model_id:
            raise ModelError(f"modelo inválido: {model_id!r} (formato proveedor:modelo)", kind="bad_request")
        provider, model = model_id.split(":", 1)
        client = self.clients.get(provider)
        if client is None:
            raise ModelError(f"proveedor desconocido: {provider}", kind="bad_request")
        if not client.available():
            raise ModelError(client.missing_reason() or f"{provider} no está disponible", kind="auth")
        return client, model

    async def catalog(self) -> list[dict]:
        config.reload_env()
        clients = list(self.clients.items())
        lists = await asyncio.gather(*(c.list_models() for _, c in clients))
        return [
            {
                "id": name,
                "label": client.label,
                "available": client.available(),
                "reason": client.missing_reason(),
                "models": [m.to_dict() for m in models],
            }
            for (name, client), models in zip(clients, lists)
        ]
