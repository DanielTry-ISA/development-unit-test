"""Precios de los modelos (US$ por millón de tokens) y el costo real de cada pedido.

De dónde salen:
- `precios` de cada proveedor en config/providers.json, con fuente y fecha: Anthropic (Opus, Sonnet y Haiku 5.5, con la
  escritura y la lectura de caché) y OpenAI (GPT-6 Sol y Luna, POR VERIFICAR, por patrón de id: el nombre del modelo
  se lee de la cuenta). Son los únicos que cuentan para el **costo real** de metrics.json: los proveedores con plan
  gratis no tienen precio y su corrida queda sin costo real.
- Para los planes de los experimentos (pruebas/perfiles.py), también `precios_usd_por_mtok` de config/unit.json (Groq
  pago, de referencia).

El costo de un pedido: entrada sin caché × entrada + escrita en caché × escritura + leída de caché × lectura + salida ×
salida. Si el proveedor no da el precio de su caché, esos tokens se cobran como entrada (por lo alto). Haiku 5.5 tiene
otro precio si el pedido pasa de 100.000 tokens de entrada (`largo`). El demo cuesta 0.
"""
from __future__ import annotations

import fnmatch

from . import config

FIELDS = ("entrada", "salida", "lectura_cache", "escritura_cache")


def _norm(entry: dict, name: str = "") -> dict:
    out = {k: float(entry[k]) for k in FIELDS if isinstance(entry.get(k), (int, float))}
    out.setdefault("lectura_cache", out.get("entrada", 0.0))
    out.setdefault("escritura_cache", out.get("entrada", 0.0))
    if isinstance(entry.get("largo"), dict):
        out["largo"] = {**{k: float(v) for k, v in entry["largo"].items() if isinstance(v, (int, float))}}
    if entry.get("por_verificar"):
        out["por_verificar"] = True
    if name:
        out["nombre"] = name
    return out


def find(model_id: str, *, reference: bool = False) -> dict | None:
    """El precio de «proveedor:modelo»: el exacto o el primer patrón que calza en `precios` del proveedor
    (config/providers.json). Con `reference`, si no hay, el de `precios_usd_por_mtok` (config/unit.json). Sin precio:
    None. El demo: 0."""
    provider, _, model = str(model_id or "").partition(":")
    pcfg = (config.load_json("providers.json").get("providers") or {}).get(provider) or {}
    if pcfg.get("type") == "demo":
        return {"entrada": 0.0, "salida": 0.0, "lectura_cache": 0.0, "escritura_cache": 0.0}
    table = pcfg.get("precios") or {}
    if isinstance(table.get(model), dict) and "entrada" in table[model]:
        return _norm(table[model], model)
    for name, entry in table.items():
        if name.startswith("_") or not isinstance(entry, dict) or not entry.get("patron"):
            continue
        if fnmatch.fnmatchcase(model.lower(), str(entry["patron"]).lower()):
            return _norm(entry, name)
    if reference:
        ref = (config.load_json("unit.json").get("precios_usd_por_mtok") or {}).get(model_id)
        if isinstance(ref, dict):
            return _norm({"entrada": ref.get("input", 0), "salida": ref.get("output", 0)}, model_id)
    return None


def call_cost(price: dict, *, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0) -> float:
    """US$ de un pedido. `input_tokens` es toda la entrada (sin caché + escrita + leída)."""
    tier = price
    long = price.get("largo")
    if long and input_tokens > long.get("desde_tokens", float("inf")):
        tier = {**price, **{k: v for k, v in long.items() if k in FIELDS}}
    fresh = max(0, input_tokens - cache_write - cache_read)
    return (fresh * tier.get("entrada", 0.0) + cache_write * tier.get("escritura_cache", tier.get("entrada", 0.0))
            + cache_read * tier.get("lectura_cache", tier.get("entrada", 0.0))
            + output_tokens * tier.get("salida", 0.0)) / 1e6


def usage_cost(model_id: str, usage) -> float | None:
    """US$ de un pedido con su `Usage`, o None si el modelo no tiene precio en config/providers.json."""
    price = find(model_id)
    if price is None:
        return None
    return call_cost(price, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                     cache_write=getattr(usage, "cache_write_tokens", 0), cache_read=getattr(usage, "cache_read_tokens", 0))
