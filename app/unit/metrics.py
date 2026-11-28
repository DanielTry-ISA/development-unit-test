"""Métricas agregadas de la Fase 0 (lo que la sección 5 del contexto pide medir)."""
from __future__ import annotations

import json
from collections import Counter

from .. import config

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
        "tokens_by_role": roles,
        "top_issues": issues.most_common(6),
        "by_skills": compare_skills(finished),
        "by_mode": compare_modes(finished),
        "by_clasico": compare_classics(finished),
        "by_opciones": compare_options(finished),
        "by_skills_clasico": compare_skills_classics(finished),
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
