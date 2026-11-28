"""Vuelve a evaluar corridas que ya existen en runs/ con las reglas de hoy, sin llamar a ningún modelo.

    python -m pruebas.reevaluar 20261127-223424-24ae            # una o varias corridas
    python -m pruebas.reevaluar --gemini                         # las que usaron Gemini en el developer
    python -m pruebas.reevaluar --todas --guardar                # y lo anota en cada metrics.json

Qué mira en la versión final del juego (game.html):
- parecidos con un clásico en la biblia y en todo el código: textos, nombres de variables y comentarios
  (app/diseno.py → parecidos_agregados). No le pide al lorista que cambie la biblia: eso pasa en la corrida;
- los criterios del lore (app/lore.py → criteria): nombres propios y pantalla de historia;
- si el juego se puede publicar, con los motivos de antes más los nuevos.

Con --guardar actualiza `propiedad_intelectual` en metrics.json y deja lo de antes en
`reevaluacion.antes`; los criterios del lore van en `reevaluacion.criterios_lore` y no cambian el %
de la corrida, porque el developer nunca los recibió.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from app import config, diseno, lore, marcas
from app.unit import criterios

RUNS = config.RUNS_DIR
NEW_REASONS = ("parecido en la biblia", "parecido en el juego")


def evaluate(folder: Path) -> dict | None:
    metrics_path, request_path = folder / "metrics.json", folder / "request.json"
    if not metrics_path.exists() or not request_path.exists():
        return None
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    request = json.loads(request_path.read_text(encoding="utf-8"))
    game = folder / "game.html"
    code = game.read_text(encoding="utf-8") if game.exists() else ""
    bible_file = folder / "biblia.md"
    bible = bible_file.read_text(encoding="utf-8") if bible_file.exists() else ""
    tipo = request.get("clasico") if request.get("mode") == "clasico" else None
    design = request.get("diseno") if isinstance(request.get("diseno"), dict) else None
    prompt = request.get("prompt") or ""
    in_bible = diseno.parecidos_agregados(tipo, design, prompt, bible) if tipo and bible else []
    in_game = diseno.parecidos_agregados(tipo, design, prompt, code, codigo=True) if tipo and code else []
    lore_crit = lore.criteria(bible) if bible else []
    lore_res = criterios.evaluate(lore_crit, [], None, visible=marcas.visible_text(code)) if lore_crit and code else {}
    ip = metrics.get("propiedad_intelectual") or {}
    reasons = [r for r in ip.get("motivos_no_publicable") or [] if not r.startswith(NEW_REASONS)]
    if in_bible:
        reasons.append(f"parecido en la biblia ({diseno.palabras(in_bible)})")
    if in_game:
        reasons.append(f"parecido en el juego ({diseno.palabras(in_game)})")
    return {
        "folder": folder, "metrics": metrics, "tipo": tipo, "developer": (metrics.get("models") or {}).get("developer", ""),
        "status": metrics.get("status"), "has_game": bool(code),
        "publicable_antes": ip.get("publicable"), "publicable": not reasons, "motivos": reasons,
        "parecidos_biblia": in_bible, "parecidos_juego": in_game,
        "criterios_lore": {cid: {"auto": r["auto"], "detalle": r["detalle"]} for cid, r in lore_res.items()},
    }


def save(result: dict) -> None:
    metrics = result["metrics"]
    ip = metrics.setdefault("propiedad_intelectual", {})
    previous = (metrics.get("reevaluacion") or {}).get("antes") or {
        k: ip.get(k) for k in ("publicable", "motivos_no_publicable")}
    ip.update({"parecidos_biblia": result["parecidos_biblia"], "parecidos_juego": result["parecidos_juego"],
               "publicable": result["publicable"], "motivos_no_publicable": result["motivos"]})
    metrics["reevaluacion"] = {"fecha": datetime.now().isoformat(timespec="seconds"), "antes": previous,
                               "criterios_lore": result["criterios_lore"]}
    (result["folder"] / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ids", nargs="*", help="ids de corridas en runs/")
    parser.add_argument("--gemini", action="store_true", help="las corridas con Gemini en el developer")
    parser.add_argument("--todas", action="store_true", help="todas las corridas")
    parser.add_argument("--guardar", action="store_true", help="anotar el resultado en cada metrics.json")
    args = parser.parse_args(argv)
    folders = sorted(p for p in RUNS.iterdir() if p.is_dir()) if RUNS.is_dir() else []
    if args.ids:
        folders = [RUNS / i for i in args.ids]
    results = [r for r in (evaluate(f) for f in folders) if r and r["has_game"]]
    if args.gemini:
        results = [r for r in results if r["developer"].startswith("gemini:")]
    elif not args.ids and not args.todas:
        parser.error("indica ids de corridas, --gemini o --todas")
    for r in results:
        before = {True: "sí", False: "no", None: "sin dato"}[r["publicable_antes"]]
        change = "" if r["publicable"] == r["publicable_antes"] else f" (antes: {before})"
        print(f"{r['folder'].name} · {r['tipo'] or 'libre'} · {r['developer']} · {r['status']}")
        print(f"  publicable: {'sí' if r['publicable'] else 'no'}{change}" + (f" · {'; '.join(r['motivos'])}" if r["motivos"] else ""))
        for where, found in (("biblia", r["parecidos_biblia"]), ("juego", r["parecidos_juego"])):
            for p in found:
                print(f"  parecido en {where}: {', '.join(p['palabras'])}" + (" (en el editor era un aviso)" if p.get("aviso") else ""))
        for cid, res in r["criterios_lore"].items():
            print(f"  [{cid}] {res['auto'] or 'sin dato'} · {res['detalle']}")
        if args.guardar:
            save(r)
    if args.guardar:
        print(f"anotado en {len(results)} metrics.json")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
