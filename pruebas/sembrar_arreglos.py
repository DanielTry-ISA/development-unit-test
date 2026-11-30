"""Siembra la biblioteca de arreglos (config/arreglos.jsonl) con las corridas que ya existen en runs/, sin API.

    python -m pruebas.sembrar_arreglos              # lista lo que sembraría, sin guardar
    python -m pruebas.sembrar_arreglos --guardar    # y lo agrega a config/arreglos.jsonl (no repite)

Recorre las corridas de «Crea un clásico» que no son del demo y, para cada par de versiones probadas seguidas (N y la
siguiente), busca los criterios automáticos y los errores de consola que fallaron en N y pasaron en la siguiente, con
los resultados que guardó el tester en test_vN.json. Arma cada registro igual que el orquestador
(app/unit/arreglos.py → crear): el parche de buscar y reemplazar si la corrida lo guardó (parches_vN.txt), si no el
diff entre los dos archivos, recortado a lo que toca lo que falló; sin textos visibles ni nombres del usuario o del
lore, y solo si pasa el filtro de marcas y de parecidos.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app import config
from app.unit import arreglos, parches


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def candidatos(runs: Path) -> tuple[list[dict], list[dict], dict]:
    """(registros listos, descartados con su motivo, cuentas)."""
    listos, descartes = [], []
    cuentas = {"corridas": 0, "clasico_reales": 0, "pares": 0, "arreglados": 0}
    for folder in sorted(p for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else []:
        request_file = folder / "request.json"
        if not request_file.exists():
            continue
        cuentas["corridas"] += 1
        request = json.loads(request_file.read_text(encoding="utf-8"))
        dev = str((request.get("models") or {}).get("developer") or "")
        if request.get("mode") != "clasico" or dev.startswith("demo:"):
            continue
        cuentas["clasico_reales"] += 1
        tests = {}
        for f in folder.glob("test_v*.json"):
            try:
                tests[int(f.stem.split("_v")[1])] = json.loads(f.read_text(encoding="utf-8"))
            except (ValueError, IndexError):
                continue
        versions = sorted(v for v in tests if (folder / f"game_v{v}.html").exists())
        criteria = request.get("criterios") or []
        names = arreglos.sensibles_de_corrida(request.get("prompt", ""), request.get("opciones"),
                                              _read(folder / "biblia.md"), _read(folder / "spec.md"))
        fecha = f"{folder.name[:4]}-{folder.name[4:6]}-{folder.name[6:8]}"
        for v, w in zip(versions, versions[1:]):
            cuentas["pares"] += 1
            tv, tw = tests[v], tests[w]
            bv, bw = tv.get("browser") or {}, tw.get("browser") or {}
            auto_v = (tv.get("criterios") or {}).get("auto") or {}
            auto_w = (tw.get("criterios") or {}).get("auto") or {}
            before = arreglos.fallas(auto_v, bv.get("errors") or [], criteria)
            now = arreglos.fallas(auto_w, bw.get("errors") or [], criteria)
            for key, item in before.items():
                if not arreglos.arreglado(key, auto_w, bw, now):
                    continue
                cuentas["arreglados"] += 1
                blocks = parches.parse(_read(folder / f"parches_v{w}.txt"))
                edit = {"formato": "parches", "bloques": blocks} if blocks else {"formato": "archivo"}
                record, why = arreglos.crear(
                    item, plantilla=request.get("clasico"), anterior=_read(folder / f"game_v{v}.html"),
                    nuevo=_read(folder / f"game_v{w}.html"), edicion=edit, criterios=criteria, modelo=dev,
                    corrida=folder.name, versiones=[v, w], fecha=fecha,
                    sintaxis=((tv.get("static") or {}).get("syntax") or {}).get("errors") or [], nombres=names,
                    origen="siembra")
                if record:
                    listos.append(record)
                else:
                    descartes.append({"corrida": folder.name, "versiones": [v, w], "para": key, "motivo": why})
    return listos, descartes, cuentas


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--guardar", action="store_true", help="agregarlos a config/arreglos.jsonl")
    parser.add_argument("--runs", default=str(config.RUNS_DIR), help="carpeta de las corridas")
    args = parser.parse_args()
    listos, descartes, cuentas = candidatos(Path(args.runs))
    print(f"{cuentas['corridas']} corridas · {cuentas['clasico_reales']} de Crea un clásico con un modelo real · "
          f"{cuentas['pares']} pares de versiones probadas seguidas · {cuentas['arreglados']} fallas arregladas en la "
          "versión siguiente")
    for r in listos:
        que = f"[{r['criterio']}]" if r["tipo"] == "criterio" else f"«{r['firma']}»"
        print(f"\n+ {r['id']} · {r['plantilla']} · {que} · {r['corrida']} v{r['versiones'][0]}→v{r['versiones'][1]} · "
              f"{r['modelo']} · {r['parche']['formato']}{' (recortado)' if r['parche'].get('recortado') else ''}")
        for line in r["parche"]["texto"].splitlines()[:14]:
            print(f"    {line}")
    for d in descartes:
        print(f"\n- {d['corrida']} v{d['versiones'][0]}→v{d['versiones'][1]} · {d['para']}: {d['motivo']}")
    if args.guardar:
        nuevos = sum(1 for r in listos if arreglos.guardar(r))
        print(f"\n{nuevos} nuevo(s) en config/arreglos.jsonl · {arreglos.tamano()} en total")
    else:
        print(f"\n{len(listos)} listo(s) para sembrar; con --guardar se agregan a config/arreglos.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
