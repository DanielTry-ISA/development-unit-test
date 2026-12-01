"""Prueba de humo de los proveedores de pago: UNA llamada real por proveedor, solo si su clave está en .env.

    python -m pruebas.humo_proveedores

- Anthropic: claude-haiku-5-5 (el más barato), un saludo y unos 100 tokens de salida como máximo, esfuerzo low.
- OpenAI: primero lee la lista de modelos de la cuenta (no cuesta) y llama al más barato que tenga precio en
  config/providers.json (GPT-6 Luna, por verificar). Si ninguno tiene precio, no llama y muestra la lista.
Cada llamada cuesta centésimas de centavo de dólar. Imprime el modelo, la respuesta, los tokens y el costo; nunca la
clave. Sin clave, dice que no llama y no gasta nada.
"""
from __future__ import annotations

import asyncio
import sys

from app import config, precios
from app.models import ModelError, Registry

PROMPT = "Responde solo con la palabra: listo"


async def smoke(registry: Registry, provider: str, model: str) -> bool:
    client = registry.clients[provider]
    try:
        res = await client.chat(model, "Eres una prueba de conexión. Responde en una palabra.",
                                [{"role": "user", "content": PROMPT}], max_tokens=100, reasoning_effort="low")
    except ModelError as err:
        print(f"  ✗ {provider}:{model}: {err} (tipo {err.kind})", flush=True)
        return False
    u = res.usage
    cost = precios.usage_cost(f"{provider}:{model}", u)
    extra = [f"caché leída {u.cache_read_tokens}" if u.cache_read_tokens else "",
             f"razonamiento {u.reasoning_tokens}" if u.reasoning_tokens else ""]
    print(f"  ✓ {provider}:{res.model or model}: «{res.text.strip()[:60]}» · entrada {u.input_tokens}, salida "
          f"{u.output_tokens}" + "".join(f", {e}" for e in extra if e)
          + (f" · US${cost:.6f}" if cost is not None else " · sin precio"), flush=True)
    return True


async def main_async() -> int:
    config.reload_env()
    registry = Registry()
    ok = True
    print("Anthropic", flush=True)
    anthropic = registry.clients.get("anthropic")
    if anthropic is None or not anthropic.available():
        print("  · sin ANTHROPIC_API_KEY en .env: no llama (no gasta nada)", flush=True)
    else:
        ok &= await smoke(registry, "anthropic", "claude-haiku-5-5")
    print("OpenAI", flush=True)
    openai = registry.clients.get("openai")
    if openai is None or not openai.available():
        print("  · sin OPENAI_API_KEY en .env: no llama (no gasta nada)", flush=True)
    else:
        models = [m.id.split(":", 1)[1] for m in await openai.list_models()]
        priced = sorted(((p["entrada"] + p["salida"], m) for m in models
                         if (p := precios.find(f"openai:{m}")) is not None), key=lambda x: (x[0], x[1]))
        print(f"  · {len(models)} modelos de chat en la cuenta; con precio: {', '.join(m for _, m in priced) or 'ninguno'}",
              flush=True)
        if not priced:
            print("  · ninguno tiene precio en config/providers.json: no llama. Modelos: " + ", ".join(models[:40]),
                  flush=True)
        else:
            ok &= await smoke(registry, "openai", priced[0][1])
    return 0 if ok else 1


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(main_async()))


if __name__ == "__main__":
    main()
