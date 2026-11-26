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

    roles = {}
    for role in config.ROLES:
        rows = [m.get("tokens", {}).get(role, {}) for m in finished]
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
    }


def compare_skills(finished: list[dict]) -> dict:
    """Corridas con y sin skills, lado a lado. Solo cuentan las que registran `use_skills`
    (las anteriores usaban el tester viejo de 4 s y no son comparables)."""
    groups = {}
    for key, flag in (("con", True), ("sin", False)):
        rows = [m for m in finished if m.get("use_skills") is flag]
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
