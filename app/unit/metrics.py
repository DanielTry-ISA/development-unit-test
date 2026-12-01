"""Métricas agregadas de la Fase 0 (lo que la sección 5 del contexto pide medir)."""
from __future__ import annotations

import json
from collections import Counter

from .. import config, metodos

FINISHED = ("approved", "not_approved")


def load_all(live: dict) -> list[dict]:
    """Lee runs/*/metrics.json; las corridas en curso salen de memoria."""
    items: list[dict] = []
    for folder in sorted(config.RUNS_DIR.iterdir(), reverse=True):
        if not folder.is_dir():
            continue
        metrics_file = folder / "metrics.json"
        if metrics_file.exists():
            try:
                items.append(json.loads(metrics_file.read_text(encoding="utf-8")))
                continue
            except ValueError:
                pass
        run = live.get(folder.name)
        request_file = folder / "request.json"
        request = run.request if run else (json.loads(request_file.read_text(encoding="utf-8")) if request_file.exists() else {})
        items.append({
            "run_id": folder.name,
            "prompt": request.get("prompt", ""),
            "models": request.get("models", {}),
            "mode": request.get("mode"),
            "clasico": request.get("clasico"),
            "clasico_nombre": request.get("clasico_nombre"),
            "agents": request.get("agents"),
            "status": "running" if run and not run.finished else "incomplete",
        })
    return items


def is_demo(item: dict) -> bool:
    models = item.get("models") or {}
    return bool(models) and all(str(m).startswith("demo:") for m in models.values())


def summarize(items: list[dict]) -> dict:
    """Las corridas con el modelo demo se muestran en la tabla pero no cuentan en las métricas."""
    items = [m for m in items if not is_demo(m)]
    finished = [m for m in items if m.get("status") in FINISHED]
    approved = [m for m in finished if m.get("approved")]
    n = len(finished)

    def avg(values: list[float], digits: int = 2) -> float | None:
        return round(sum(values) / len(values), digits) if values else None

    # Los 4 roles base y, después, los agentes extra que aparezcan en alguna corrida.
    names = list(config.ROLES)
    for m in finished:
        names += [r for r in (m.get("tokens") or {}) if r not in names]
    roles = {}
    for role in names:
        used = [m for m in finished if role in (m.get("tokens") or {})] if role not in config.ROLES else finished
        rows = [m.get("tokens", {}).get(role, {}) for m in used]
        with_skills = [m["skills"][role] for m in finished if m.get("use_skills") and role in (m.get("skills") or {})]
        roles[role] = {
            "input": avg([r.get("input", 0) for r in rows]),
            "output": avg([r.get("output", 0) for r in rows]),
            "calls": avg([r.get("calls", 0) for r in rows]),
            "skills_per_call": avg([s.get("tokens_per_call", 0) for s in with_skills], 0),
        }
    issues = Counter(f"{i['role']}·{i['kind']}" for m in items for i in m.get("issues", []))
    return {
        "runs": len(items),
        "finished": n,
        "errored": sum(1 for m in items if m.get("status") in ("error", "budget")),
        "clean_pct": round(100 * sum(1 for m in finished if m.get("runs_clean")) / n, 1) if n else None,
        "approved_pct": round(100 * len(approved) / n, 1) if n else None,
        "avg_rounds_to_approve": avg([m.get("rounds", 0) for m in approved]),
        "avg_tokens": avg([m.get("tokens_total", 0) for m in finished]),
        "avg_duration_s": avg([m.get("duration_s", 0) for m in finished]),
        "avg_claude_cost_usd": avg([m.get("claude_cost_usd_est", 0) for m in finished], 4),
        # Costo real (precios de config/providers.json): solo las corridas con proveedores de pago.
        "avg_real_cost_usd": avg([m["costo_real_usd"] for m in finished if m.get("costo_real_usd") is not None], 4),
        "real_cost_runs": sum(1 for m in finished if m.get("costo_real_usd") is not None),
        "tokens_by_role": roles,
        "top_issues": issues.most_common(6),
        "by_skills": compare_skills(finished),
        "by_mode": compare_modes(finished),
        "by_clasico": compare_classics(finished),
        "by_opciones": compare_options(finished),
        "by_skills_clasico": compare_skills_classics(finished),
        "by_skills_modo": compare_skill_modes(finished),
        "skills_pedidas": skill_requests(finished),
        "by_metodo": compare_methods(finished),
        "by_base": compare_base(finished),
        "by_biblioteca": compare_library(finished),
    }


def group_stats(rows: list[dict]) -> dict:
    """Promedios de un grupo de corridas terminadas (para las tablas de comparación)."""
    n = len(rows)

    def avg(values: list[float], digits: int = 1) -> float | None:
        return round(sum(values) / len(values), digits) if values else None

    return {
        "runs": n,
        "approved_pct": round(100 * sum(1 for m in rows if m.get("approved")) / n, 1),
        "clean_pct": round(100 * sum(1 for m in rows if m.get("runs_clean")) / n, 1),
        "avg_rounds": avg([m.get("rounds", 0) for m in rows]),
        "avg_tester_problems": avg([(m.get("tester") or {}).get("problems_total", 0) for m in rows]),
        "avg_tokens": avg([m.get("tokens_total", 0) for m in rows], 0),
        "hooks_pct": round(100 * sum(1 for m in rows if (m.get("tester") or {}).get("hooks_final")) / n, 1),
    }


def compare_modes(finished: list[dict]) -> dict:
    """«Libertad creativa» contra «Crea un clásico». Las corridas anteriores a los modos cuentan como libres."""
    groups = {}
    for key in ("libre", "clasico"):
        rows = [m for m in finished if (m.get("mode") or "libre") == key]
        if rows:
            groups[key] = group_stats(rows)
    return groups


def compare_classics(finished: list[dict]) -> dict:
    """Resultados por plantilla de «Crea un clásico» (id → promedios), para ver qué tipos le cuestan más a la unidad."""
    rows: dict[str, list[dict]] = {}
    for m in finished:
        if m.get("mode") == "clasico" and m.get("clasico"):
            rows.setdefault(m["clasico"], []).append(m)
    return {key: group_stats(group) | {"edited": sum(1 for m in group if m.get("clasico_editado")),
                                       "criterios_pct": criteria_pct(group)}
            for key, group in rows.items()}


def compare_options(finished: list[dict]) -> dict:
    """Corridas de «Crea un clásico» por dificultad, ritmo y tema elegidos en la vista «Rápido»."""
    out: dict[str, dict] = {}
    for key in ("dificultad", "ritmo", "tema"):
        rows: dict[str, list[dict]] = {}
        for m in finished:
            value = (m.get("opciones") or {}).get(key)
            if m.get("mode") == "clasico" and value:
                label = f"{m.get('clasico')} · {value}" if key == "tema" else value
                rows.setdefault(label, []).append(m)
        if rows:
            out[key] = {k: group_stats(g) | {"criterios_pct": criteria_pct(g)} for k, g in rows.items()}
    return out


def criteria_pct(rows: list[dict]) -> float | None:
    """Promedio del % de criterios de la plantilla cumplidos en la versión final."""
    values = [(m.get("criterios") or {}).get("pct") for m in rows]
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def compare_skills_classics(finished: list[dict]) -> dict:
    """«Crea un clásico» con y sin skills: las plantillas traen sus skills por rol, así que estas corridas
    no entran en compare_skills (solo libre). Por grupo: aprobadas, vueltas, % de criterios automáticos
    cumplidos en la versión final, tokens y tiempo."""
    groups = {}
    # Solo corridas medidas con los criterios actuales (las que guardan qué % es automático): las
    # anteriores tenían menos criterios automáticos y no se comparan con estas.
    rows = [m for m in finished if m.get("mode") == "clasico" and m.get("use_skills") is not None
            and (m.get("criterios") or {}).get("automaticos") is not None]
    # «siempre»: use_skills apagado, pero con las skills de skills_siempre (config/unit.json). Van aparte
    # para que «sin» siga siendo sin ninguna skill.
    def has_always(m: dict) -> bool:
        return any((m.get("skills_siempre") or {}).values())

    groups_def = (("con", lambda m: m.get("use_skills") is True),
                  ("siempre", lambda m: m.get("use_skills") is False and has_always(m)),
                  ("sin", lambda m: m.get("use_skills") is False and not has_always(m)))
    for key, test in groups_def:
        group = [m for m in rows if test(m)]
        if not group:
            continue
        n = len(group)

        def avg(values: list[float], digits: int = 1) -> float | None:
            values = [v for v in values if v is not None]
            return round(sum(values) / len(values), digits) if values else None

        groups[key] = {
            "runs": n,
            "approved_pct": round(100 * sum(1 for m in group if m.get("approved")) / n, 1),
            "avg_rounds": avg([m.get("rounds", 0) for m in group]),
            "criterios_auto_pct": avg([(m.get("criterios") or {}).get("pct_auto") for m in group]),
            "criterios_pct": avg([(m.get("criterios") or {}).get("pct") for m in group]),
            "avg_tokens": avg([m.get("tokens_total", 0) for m in group], 0),
            "avg_skills_tokens": avg([m.get("skills_tokens_total", 0) for m in group], 0),
            "avg_duration_s": avg([m.get("duration_s", 0) for m in group]),
        }
    return groups


def compare_skills(finished: list[dict]) -> dict:
    """Corridas con y sin skills, lado a lado. Solo cuentan las que registran `use_skills`
    (las anteriores usaban el tester viejo de 4 s y no son comparables) y las de prompt libre
    sin ganchos agregados por la unidad: así la única diferencia entre los grupos son las skills."""
    groups = {}
    comparable = [m for m in finished if (m.get("mode") or "libre") == "libre" and not m.get("test_hooks")]
    for key, flag in (("con", True), ("sin", False)):
        rows = [m for m in comparable if m.get("use_skills") is flag]
        if not rows:
            continue
        n = len(rows)
        approved = [m for m in rows if m.get("approved")]

        def avg(values: list[float], digits: int = 1) -> float | None:
            return round(sum(values) / len(values), digits) if values else None

        groups[key] = {
            "runs": n,
            "approved_pct": round(100 * len(approved) / n, 1),
            "clean_pct": round(100 * sum(1 for m in rows if m.get("runs_clean")) / n, 1),
            "avg_rounds": avg([m.get("rounds", 0) for m in rows]),
            "avg_tester_problems": avg([(m.get("tester") or {}).get("problems_total", 0) for m in rows]),
            "avg_console_errors": avg([(m.get("tester") or {}).get("console_errors_total", 0) for m in rows]),
            "avg_tokens": avg([m.get("tokens_total", 0) for m in rows], 0),
            "avg_input_tokens": avg([sum(t.get("input", 0) for t in (m.get("tokens") or {}).values()) for m in rows], 0),
            "avg_skills_tokens": avg([m.get("skills_tokens_total", 0) for m in rows], 0),
            "hooks_pct": round(100 * sum(1 for m in rows if (m.get("tester") or {}).get("hooks_final")) / n, 1),
        }
    return groups


def compare_skill_modes(finished: list[dict]) -> dict:
    """Corridas por skills_modo (fijas, bajo_demanda, mixto, ninguna). Solo las que lo registran: las
    anteriores eran todas «fijas», pero con otros criterios y otro reviewer, y no se mezclan."""
    out = {}
    for key in ("fijas", "mixto", "bajo_demanda", "ninguna"):
        group = [m for m in finished if m.get("skills_modo") == key]
        if not group:
            continue

        def avg(values: list[float], digits: int = 1) -> float | None:
            values = [v for v in values if v is not None]
            return round(sum(values) / len(values), digits) if values else None

        out[key] = {
            "runs": len(group),
            "approved_pct": round(100 * sum(1 for m in group if m.get("approved")) / len(group), 1),
            "avg_rounds": avg([m.get("rounds", 0) for m in group]),
            "criterios_auto_pct": avg([(m.get("criterios") or {}).get("pct_auto") for m in group]),
            "avg_tokens": avg([m.get("tokens_total", 0) for m in group], 0),
            "avg_skills_tokens": avg([m.get("skills_tokens_total", 0) for m in group], 0),
            "avg_duration_s": avg([m.get("duration_s", 0) for m in group]),
            "avg_reads": avg([sum(len(s.get("leidas") or []) for s in (m.get("skills") or {}).values()) for m in group]),
        }
    return out


def compare_methods(finished: list[dict]) -> dict:
    """Corridas por método de desarrollo (config/metodos.json), en el orden de la configuración; el personalizado,
    por sus interruptores. Solo las que registran el método: las anteriores corrieron el flujo completo, pero con
    otros criterios y otro reviewer, y no se mezclan. La métrica principal es **tokens por juego aprobado**: todos
    los tokens de las corridas terminadas del método (aprobadas o no) divididos por las aprobadas. Con proveedores de pago
    (precios de config/providers.json), también el **costo real** promedio y el **costo por juego aprobado**, con la
    misma cuenta pero solo con las corridas que tienen costo real."""
    groups: dict[str, list[dict]] = {}
    for m in finished:
        if isinstance(m.get("metodo"), dict) and m["metodo"].get("id"):
            groups.setdefault(metodos.key(m["metodo"]), []).append(m)
    order = {m["id"]: i for i, m in enumerate(metodos.load()[0]["metodos"])}
    out = {}
    for key in sorted(groups, key=lambda k: (order.get(k.split(" · ")[0], 99), k)):
        group = groups[key]
        n = len(group)
        approved = sum(1 for m in group if m.get("approved"))
        total = sum(m.get("tokens_total", 0) or 0 for m in group)

        def avg(values: list[float], digits: int = 1) -> float | None:
            values = [v for v in values if v is not None]
            return round(sum(values) / len(values), digits) if values else None

        out[key] = {
            "nombre": metodos.label(group[0]["metodo"]),
            "firma": metodos.signature(group[0]["metodo"]),
            "runs": n,
            "approved": approved,
            "approved_pct": round(100 * approved / n, 1),
            "avg_rounds": avg([m.get("rounds", 0) for m in group]),
            "criterios_auto_pct": avg([(m.get("criterios") or {}).get("pct_auto") for m in group]),
            "avg_tokens": avg([m.get("tokens_total", 0) for m in group], 0),
            "tokens_por_aprobado": round(total / approved) if approved else None,
            "avg_duration_s": avg([m.get("duration_s", 0) for m in group]),
            **real_cost(group),
        }
    return out


def real_cost(group: list[dict]) -> dict:
    """Costo real de un grupo de corridas: promedio y por juego aprobado (todo lo gastado, aprobadas o no, dividido por
    las aprobadas), solo con las corridas que tienen costo real (proveedores con precio en config/providers.json)."""
    paid = [m for m in group if m.get("costo_real_usd") is not None]
    if not paid:
        return {"costo_corridas": 0, "costo_promedio": None, "costo_por_aprobado": None}
    spent = sum(m["costo_real_usd"] for m in paid)
    approved = sum(1 for m in paid if m.get("approved"))
    return {"costo_corridas": len(paid), "costo_promedio": round(spent / len(paid), 4),
            "costo_por_aprobado": round(spent / approved, 4) if approved else None,
            "costo_incompleto": sum(1 for m in paid if not (m.get("costo_real") or {}).get("completo", True))}


def compare_base(finished: list[dict]) -> dict:
    """«Crea un clásico» desde cero contra el esqueleto de la plantilla (interruptor `base`). Solo las corridas que lo
    registran; tokens por juego aprobado como en la tabla por método."""
    out = {}
    for key in ("desde_cero", "esqueleto"):
        group = [m for m in finished if m.get("mode") == "clasico" and (m.get("base") or {}).get("tipo") == key]
        if not group:
            continue
        n, approved = len(group), sum(1 for m in group if m.get("approved"))
        total = sum(m.get("tokens_total", 0) or 0 for m in group)

        def avg(values: list[float], digits: int = 1) -> float | None:
            values = [v for v in values if v is not None]
            return round(sum(values) / len(values), digits) if values else None

        out[key] = {
            "runs": n, "approved": approved, "approved_pct": round(100 * approved / n, 1),
            "avg_rounds": avg([m.get("rounds", 0) for m in group]),
            "criterios_auto_pct": avg([(m.get("criterios") or {}).get("pct_auto") for m in group]),
            "criterios_v1_pct": avg([(m.get("criterios_por_version") or {}).get("1") for m in group]),
            "avg_tokens": avg([m.get("tokens_total", 0) for m in group], 0),
            "tokens_por_aprobado": round(total / approved) if approved else None,
            "avg_duration_s": avg([m.get("duration_s", 0) for m in group]),
        }
    return out


def compare_library(finished: list[dict]) -> dict:
    """Biblioteca de arreglos: de cada criterio automático o error de consola que falló en una versión, ¿pasó en la
    versión siguiente? Tres grupos: con arreglos ofrecidos, con la biblioteca encendida pero sin arreglos que ofrecer,
    y sin biblioteca. Solo las corridas que registran `biblioteca`."""
    groups: dict[str, dict] = {k: {"runs": set(), "fallas": 0, "arregladas": 0}
                               for k in ("con", "sin_coincidencias", "sin")}
    for m in finished:
        lib = m.get("biblioteca")
        if not isinstance(lib, dict):
            continue
        for f in lib.get("seguimiento") or []:
            key = ("con" if f.get("ofrecidos") else "sin_coincidencias") if lib.get("activa") else "sin"
            g = groups[key]
            g["runs"].add(m.get("run_id"))
            g["fallas"] += 1
            g["arregladas"] += 1 if f.get("arreglado") else 0
    out = {}
    for key, g in groups.items():
        if g["fallas"]:
            out[key] = {"runs": len(g["runs"]), "fallas": g["fallas"], "arregladas": g["arregladas"],
                        "tasa": round(100 * g["arregladas"] / g["fallas"], 1)}
    from . import arreglos  # tamaño actual de config/arreglos.jsonl
    return {"grupos": out, "tamano": arreglos.tamano(),
            "guardados": sum(len((m.get("biblioteca") or {}).get("guardados") or []) for m in finished)}


def skill_requests(finished: list[dict]) -> dict:
    """¿Los agentes piden las skills? En las corridas con catálogo (bajo_demanda o mixto): por skill, cuántas
    veces estuvo en un catálogo y cuántas se leyó, por rol y por plantilla («libre» en Libertad creativa).
    `nunca`: las que estuvieron en algún catálogo y nadie leyó."""
    rows = [m for m in finished if any((s.get("catalogo") for s in (m.get("skills") or {}).values()))]
    offered: Counter = Counter()
    read: Counter = Counter()
    by_role: dict[str, Counter] = {}
    by_template: dict[str, Counter] = {}
    for m in rows:
        where = m.get("clasico") or "libre"
        for role, s in (m.get("skills") or {}).items():
            for name in s.get("catalogo") or []:
                offered[name] += 1
            for r in s.get("leidas") or []:
                read[r["nombre"]] += 1
                by_role.setdefault(role, Counter())[r["nombre"]] += 1
                by_template.setdefault(where, Counter())[r["nombre"]] += 1
    return {
        "runs": len(rows),
        "skills": [{"nombre": n, "leida": read[n], "en_catalogo": offered[n],
                    "roles": {r: c[n] for r, c in by_role.items() if c[n]},
                    "plantillas": {t: c[n] for t, c in by_template.items() if c[n]}}
                   for n in sorted(set(offered) | set(read), key=lambda n: (-read[n], -offered[n], n)) if read[n]],
        "por_rol": {r: c.most_common(5) for r, c in by_role.items()},
        "por_plantilla": {t: c.most_common(5) for t, c in by_template.items()},
        "nunca": sorted(n for n in offered if not read[n]),
    }
