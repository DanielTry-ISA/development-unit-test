"""Llama solo al reviewer sobre una corrida guardada, con las reglas de hoy, sin rehacer la corrida.

    python -m pruebas.revisar 20261127-223424-24ae --modelo gemini:gemini-3.5-flash-lite

Sirve para comparar modelos de reviewer con el mismo juego: recibe el mismo spec, el mismo código, el
mismo reporte del tester y el mismo estado que en la corrida, más la biblia si la hubo, y responde con la
evidencia que pide hoy (app/unit/evidencia.py), con un segundo pedido si la primera está incompleta.
Gasta 1 o 2 solicitudes del modelo. El resultado queda en runs/<id>/revisiones/<hora>-<modelo>/
(review_v<n>.json y events.jsonl); la corrida original no cambia.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime

from app import config, lore
from app.models import ModelError, Registry
from app.unit.orchestrator import Unit
from app.unit.run import Run

LORE_HINTS = ("biblia", "lore", "historia", "nombre")


async def review(run_id: str, model: str, version: int | None) -> dict:
    src = config.RUNS_DIR / run_id
    request = json.loads((src / "request.json").read_text(encoding="utf-8"))
    metrics = json.loads((src / "metrics.json").read_text(encoding="utf-8"))
    v = version or int(metrics.get("final_version") or 1)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = src / "revisiones" / f"{stamp}-{re.sub(r'[^a-z0-9.-]+', '-', model.lower())}"
    folder.mkdir(parents=True)
    req = {**request, "models": {**request["models"], "reviewer": model}, "agents": []}
    run = Run(f"{run_id}-revision", folder, req)
    config.reload_env()
    unit = Unit(run, Registry())
    bible_file = src / "biblia.md"
    if bible_file.exists():
        unit.bible = bible_file.read_text(encoding="utf-8")
        unit.lore_criteria = lore.criteria(unit.bible)
    spec = (src / "spec.md").read_text(encoding="utf-8")
    code = (src / f"game_v{v}.html").read_text(encoding="utf-8")
    test = json.loads((src / f"test_v{v}.json").read_text(encoding="utf-8"))
    error = None
    try:
        result = await unit.phase_reviewer(v, spec, code, test)
    except ModelError as exc:
        result, error = {}, str(exc)
    finally:
        run.finish()
    agent = run.agents["reviewer"]
    return {"carpeta": str(folder), "version": v, "modelo": model, "error": error, "review": result,
            "evidencia": unit.evidence_log, "trabas": unit.issues,
            "tokens": {"entrada": agent.tokens_in, "salida": agent.tokens_out, "llamadas": agent.calls,
                       "segundos": round(agent.elapsed, 1)}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_id")
    parser.add_argument("--modelo", required=True, help="proveedor:modelo, por ejemplo gemini:gemini-3.8-flash")
    parser.add_argument("--version", type=int, default=None, help="versión del juego (por defecto, la final)")
    args = parser.parse_args(argv)
    out = asyncio.run(review(args.run_id, args.modelo, args.version))
    r = out["review"]
    print(f"{args.run_id} v{out['version']} · reviewer {out['modelo']}")
    if out["error"]:
        print(f"  error: {out['error']}")
        return 1
    t = out["tokens"]
    print(f"  {'aprobado' if r['approved'] else 'no aprobado'} · {r['score']}/10 · {t['llamadas']} llamada(s) · "
          f"{t['entrada']} tokens de entrada · {t['salida']} de salida · {t['segundos']} s")
    for e in out["evidencia"]:
        print(f"  evidencia: faltan {e['faltan'] or 'ninguno'} · pedida otra vez: {'sí' if e['pedida_otra_vez'] else 'no'}")
    for item in r.get("rubrica") or []:
        if isinstance(item, dict):
            print(f"  · {item.get('punto')}: {item.get('puntos', item.get('cumple', ''))} · «{str(item.get('evidencia'))[:90]}» · "
                  f"{str(item.get('juicio') or '')[:120]}")
    for p in r.get("problems") or []:
        print(f"  problema: {p}")
    if r.get("instructions"):
        print(f"  instrucciones: {r['instructions'][:400]}")
    text = json.dumps(r, ensure_ascii=False).lower()
    print(f"  ¿habla del lore?: {'sí' if any(h in text for h in LORE_HINTS) else 'no'} · resultado en {out['carpeta']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
