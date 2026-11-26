"""Orquestador de la unidad: el grafo de roles con bucle. Es código, no un agente.

    planner (plan + game design) → developer → tester → reviewer
                                      ↑___________|_________|   máximo N vueltas

Reglas de paso:
- si el tester falla, se vuelve al developer sin pasar por el reviewer (ahorra solicitudes);
- si el reviewer no aprueba, se vuelve al developer con sus instrucciones;
- controlador de presupuesto: suma los tokens de cada respuesta y corta la corrida al
  pasar `max_tokens_per_run` (config/unit.json). No es un agente, así que no gasta tokens.

Además registra las "trabas" de coordinación (JSON inválido, respuestas cortadas,
límites de la API…) para medir en qué punto se atasca el flujo.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
import traceback
from datetime import datetime

from .. import config
from ..models import ChatResult, ModelError, Registry
from . import checks, skills
from .run import Run
from .textutil import (
    clean_markdown, clip, diff_rows, extract_html, fmt_duration, fmt_tokens, parse_json_obj,
    short_model, spec_criteria, spec_title, strip_leading_fence, strip_think, to_bool, to_int,
)

O = "orchestrator"
RETRY_DELAYS = [5, 15, 30, 60]
MAX_CONTINUATIONS = 2
MAX_TOKENS_CEILING = 32768  # tope al duplicar max_tokens cuando el modelo se queda razonando
CONTINUE_MSG = (
    "Tu respuesta se cortó por el límite de longitud. Continúa EXACTAMENTE donde te quedaste, "
    "sin repetir nada y sin explicaciones. Termina el archivo y cierra el bloque de código."
)
NO_HTML_FEEDBACK = (
    "Tu respuesta anterior no contenía el archivo HTML. Devuelve el juego completo dentro de un "
    "único bloque ```html … ```, sin texto adicional."
)


class BudgetExceeded(Exception):
    pass


class Unit:
    def __init__(self, run: Run, registry: Registry):
        self.run = run
        self.registry = registry
        self.cfg = config.load_json("unit.json")
        request = run.request
        self.prompt: str = request["prompt"]
        self.models: dict[str, str] = request["models"]
        self.max_rounds = int(request.get("max_rounds") or self.cfg.get("max_rounds", 3))
        self.budget = int(self.cfg.get("max_tokens_per_run") or 0)
        self.approval_score = int(self.cfg.get("approval_score", 7))
        browser_cfg = self.cfg.get("browser_check", {})
        self.realtime_s = float(browser_cfg.get("realtime_seconds", 4))
        self.simulate_s = float(browser_cfg.get("simulated_seconds", 60))
        # Skills fijas por rol (Fase 0). La corrida puede apagarlas para comparar.
        use = request.get("use_skills")
        self.use_skills = bool(self.cfg.get("use_skills", True) if use is None else use)
        self.skills: dict[str, dict] = {}
        for role in config.ROLES:
            names = list(self.cfg["roles"][role].get("skills") or []) if self.use_skills else []
            loaded, omitted = skills.for_role(names)
            self.skills[role] = {"loaded": loaded, "omitted": omitted,
                                 "block": skills.system_block(loaded), "tokens": skills.block_tokens(loaded)}
        self.skills_shown: set[str] = set()
        # Modelo de respaldo para las solicitudes que no caben en el plan del modelo elegido
        # (413 de Groq: entrada + salida superan los tokens por minuto). Vacío = sin respaldo.
        self.fallback_model: str = str(self.cfg.get("fallback_model") or "")
        self.fallbacks: list[dict] = []
        self.issues: list[dict] = []
        self.history: list[dict] = []
        self.tests: dict[int, bool] = {}
        self.final_version = 0
        self.started = time.time()

    # ── utilidades ──────────────────────────────────────────────────
    def issue(self, role: str, kind: str, detail: str) -> None:
        self.issues.append({"role": role, "kind": kind, "detail": clip(detail, 300)})

    def tokens_total(self) -> int:
        return sum(a.tokens_in + a.tokens_out for a in self.run.agents.values())

    def check_budget(self) -> None:
        if self.budget and self.tokens_total() > self.budget:
            raise BudgetExceeded(f"se pasó el presupuesto: {fmt_tokens(self.tokens_total())} de {fmt_tokens(self.budget)} tokens")

    def begin(self, role: str) -> None:
        self.run.agents[role].start()
        self.run.agent(role)
        if role not in self.skills_shown:
            self.skills_shown.add(role)
            self.show_skills(role)

    def show_skills(self, role: str) -> None:
        """La primera vez que el rol trabaja, muestra en su panel qué skills recibió."""
        if not self.use_skills:
            return
        info = self.skills[role]
        for skill in info["loaded"]:
            step = self.run.step(role, "Skill", skill.name)
            self.run.out(step, f"≈{fmt_tokens(skills.estimate_tokens(skill.block()))} tokens · {skill.layer} v{skill.version}")
        for item in info["omitted"]:
            step = self.run.step(role, "Skill", item["name"])
            self.run.out(step, f"omitida: {item['reason']}", ok=False)

    def end(self, role: str, status: str = "done") -> None:
        self.run.agents[role].stop(status)
        self.run.agent(role)

    # ── llamadas al modelo ──────────────────────────────────────────
    async def call(self, role: str, user: str, *, allow_continue: bool = False) -> str:
        """Llama al modelo del rol. Si la respuesta se corta y allow_continue, pide que continúe."""
        role_cfg = self.cfg["roles"][role]
        system = config.load_prompt(role) + self.skills[role]["block"]
        client, model = self.registry.resolve(self.models[role])
        messages = [{"role": "user", "content": user}]
        text = ""
        for part in range(1 + (MAX_CONTINUATIONS if allow_continue else 0)):
            res = await self._call_once(role, client, model, system, messages,
                                        int(role_cfg.get("max_tokens", 4096)), role_cfg.get("temperature"),
                                        role_cfg.get("reasoning_effort"))
            text += res.text if part == 0 else strip_leading_fence(res.text)
            if res.finish_reason != "length":
                break
            self.issue(role, "respuesta_cortada", f"se cortó en {fmt_tokens(res.usage.output_tokens)} tokens")
            if not allow_continue or part == MAX_CONTINUATIONS:
                break
            messages = messages + [{"role": "assistant", "content": res.text}, {"role": "user", "content": CONTINUE_MSG}]
        return text

    async def _call_once(self, role, client, model, system, messages, max_tokens, temperature, effort) -> ChatResult:
        run = self.run
        state = run.agents[role]
        step = run.step(role, "Model", short_model(model))
        attempt = 0
        while True:
            counters = {"text": 0, "reasoning": 0, "lines": 0, "last": 0.0}

            def on_delta(kind: str, chunk: str) -> None:
                counters[kind] += len(chunk)
                if kind == "text":
                    counters["lines"] += chunk.count("\n")
                now = time.monotonic()
                if now - counters["last"] < 0.25:
                    return
                counters["last"] = now
                state.live_out = (counters["text"] + counters["reasoning"]) // 4
                if counters["text"]:
                    msg = f"generando… {counters['lines']} líneas" if counters["lines"] > 2 else "escribiendo…"
                else:
                    msg = "pensando…"
                run.out(step, msg, live=True)
                run.agent(role)

            state.start("working")
            run.agent(role)
            run.out(step, "esperando respuesta…", live=True)
            t0 = time.time()
            try:
                res = await client.chat(model, system, messages, max_tokens=max_tokens, temperature=temperature,
                                        reasoning_effort=effort, on_delta=on_delta, role=role)
            except ModelError as err:
                state.live_out = 0
                if err.usage:  # los intentos fallidos también gastan tokens: cuentan en las métricas
                    state.tokens_in += err.usage.input_tokens
                    state.tokens_out += err.usage.output_tokens
                    state.calls += 1
                    run.agent(role)
                if err.kind == "length" and max_tokens < MAX_TOKENS_CEILING:
                    max_tokens = min(MAX_TOKENS_CEILING, max_tokens * 2)
                    self.issue(role, "razonamiento_sin_respuesta", str(err))
                    run.out(step, f"⚠ se quedó razonando sin responder · reintento con max_tokens={max_tokens}", live=True)
                    continue
                if err.kind == "bad_request" and max_tokens > 4096 and "token" in str(err).lower():
                    max_tokens //= 2
                    self.issue(role, "max_tokens", str(err))
                    run.out(step, f"⚠ el modelo no acepta ese largo · reintento con max_tokens={max_tokens}", live=True)
                    continue
                if err.kind == "too_large" and self.fallback_model and model != self.fallback_model.split(":", 1)[-1]:
                    try:
                        fb_client, fb_model = self.registry.resolve(self.fallback_model)
                    except ModelError as fb_err:
                        self.issue(role, "too_large", f"{err} · sin respaldo: {fb_err}")
                        run.out(step, clip(str(err), 180), ok=False)
                        raise err
                    self.issue(role, "too_large", f"{err} · se usó {self.fallback_model}")
                    self.fallbacks.append({"role": role, "from": self.models[role], "to": self.fallback_model})
                    run.out(step, f"⚠ no cabe en el plan gratis de {short_model(model)} · sigo con {short_model(fb_model)}")
                    client, model = fb_client, fb_model
                    state.model = f"{self.models[role]} → {self.fallback_model}"
                    run.agent(role)
                    step = run.step(role, "Model", short_model(model))
                    continue
                if err.retryable and attempt < len(RETRY_DELAYS):
                    wait = int(min(120, err.retry_after or RETRY_DELAYS[attempt]))
                    attempt += 1
                    self.issue(role, err.kind, str(err))
                    state.status = "waiting"
                    run.agent(role)
                    run.out(step, f"⚠ {clip(str(err), 90)} · reintento {attempt}/{len(RETRY_DELAYS)} en {wait}s", live=True)
                    await asyncio.sleep(wait)
                    continue
                self.issue(role, err.kind, str(err))
                run.out(step, clip(str(err), 180), ok=False)
                raise
            state.live_out = 0
            state.tokens_in += res.usage.input_tokens
            state.tokens_out += res.usage.output_tokens
            state.calls += 1
            approx = "≈" if res.usage.estimated else ""
            cut = res.finish_reason == "length"
            run.out(step, f"{approx}{fmt_tokens(res.usage.output_tokens)} tokens · {fmt_duration(time.time() - t0)}"
                    + (" · cortada por largo" if cut else ""), ok=not cut)
            run.agent(role)
            self.check_budget()
            return res

    # ── flujo ───────────────────────────────────────────────────────
    async def execute(self) -> None:
        run = self.run
        orch = run.agents[O]
        orch.model = "código"
        orch.start()
        run.agent(O)
        run.set_status("running", round=0, max_rounds=self.max_rounds)
        for role in config.ROLES:
            run.agents[role].model = self.models[role]
            run.agent(role)
        step = run.step(O, "Read", "prompt")
        run.out(step, clip(self.prompt, 120))
        step = run.step(O, "Plan", "unidad")
        run.out(step, f"planner → developer → tester → reviewer · máx {self.max_rounds} vueltas")
        step = run.step(O, "Skills", "por rol")
        if self.use_skills:
            count = sum(len(s["loaded"]) for s in self.skills.values())
            omitted = sum(len(s["omitted"]) for s in self.skills.values())
            run.out(step, f"{count} skills fijas · ≈{fmt_tokens(sum(s['tokens'] for s in self.skills.values()))} tokens de prompt"
                    + (f" · {omitted} omitida(s)" if omitted else ""), ok=not omitted)
        else:
            run.out(step, "apagadas en esta corrida")

        status, error = "error", None
        try:
            approved = await self.flow()
            status = "approved" if approved else "not_approved"
        except BudgetExceeded as exc:
            status, error = "budget", str(exc)
        except ModelError as exc:
            status, error = "error", str(exc)
        except asyncio.CancelledError:
            status, error = "cancelled", "cancelada por el usuario"
        except Exception as exc:  # noqa: BLE001 - la corrida siempre debe cerrarse con métricas
            status, error = "error", f"{type(exc).__name__}: {exc}"
            (run.folder / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            self.close(status, error)

    async def flow(self) -> bool:
        run = self.run
        spec = await self.phase_planner()
        code, version, feedback = "", 0, None
        for rnd in range(1, self.max_rounds + 1):
            run.set_status("running", round=rnd, max_rounds=self.max_rounds)
            step = run.step(O, "Route", "developer")
            run.out(step, f"vuelta {rnd}/{self.max_rounds}" + (" · con feedback" if feedback else ""))
            entry: dict = {"round": rnd}
            self.history.append(entry)

            new_code = await self.phase_developer(rnd, spec, code, version, feedback)
            if not new_code:
                self.issue("developer", "sin_html", "la respuesta no tenía un archivo HTML")
                entry["tester"] = "sin_html"
                feedback = NO_HTML_FEEDBACK
                step = run.step(O, "Gate", "developer")
                run.out(step, "sin HTML → developer", ok=False)
                continue
            code, version = new_code, rnd
            self.final_version = rnd

            step = run.step(O, "Route", "tester")
            run.out(step, f"game_v{rnd}.html")
            test = await self.phase_tester(rnd, spec, code)
            self.tests[rnd] = test["passed"]
            entry["tester"] = "pasa" if test["passed"] else "falla"
            entry["problems"] = len(test["problems"])
            entry["console_errors"] = len(test["browser"].get("errors") or [])
            entry["simulated_s"] = (test["browser"].get("sim") or {}).get("seconds", 0)
            entry["hooks"] = all((test["browser"].get("hooks") or {}).get(h) for h in ("advanceTime", "render_game_to_text"))
            step = run.step(O, "Gate", "tester")
            if not test["passed"]:
                run.out(step, f"falla ({len(test['problems'])} problema(s)) → developer", ok=False)
                feedback = test["feedback"]
                continue
            run.out(step, "pasa → reviewer", ok=True)

            review = await self.phase_reviewer(rnd, spec, code, test)
            entry["reviewer"] = {"approved": review["approved"], "score": review["score"]}
            step = run.step(O, "Gate", "reviewer")
            score = f"{review['score']}/10" if review["score"] is not None else "sin puntaje"
            if review["approved"]:
                run.out(step, f"aprobado {score} → fin", ok=True)
                return True
            run.out(step, f"no aprobado {score} → developer", ok=False)
            feedback = review["feedback"]

        self.issue(O, "max_vueltas", f"sin aprobación tras {self.max_rounds} vueltas")
        # Se entrega la última versión que pasó las pruebas, si la hay.
        passing = [v for v, ok in self.tests.items() if ok]
        if passing:
            self.final_version = max(passing)
        return False

    # ── fases ───────────────────────────────────────────────────────
    async def phase_planner(self) -> str:
        run, role = self.run, "planner"
        step = run.step(O, "Route", "planner")
        run.out(step, short_model(self.models[role]))
        self.begin(role)
        text = await self.call(role, f"Idea del usuario:\n{self.prompt}")
        spec = clean_markdown(text)
        (run.folder / "spec.md").write_text(spec, encoding="utf-8")
        title, criteria = spec_title(spec), spec_criteria(spec)
        step = run.step(role, "Write", "spec.md")
        run.out(step, f"Wrote {spec.count(chr(10)) + 1} lines")
        if title:
            run.text(role, title, tone="title")
        run.text(role, f"{len(criteria)} criterios de aceptación", tone="muted")
        for criterion in criteria[:4]:
            run.text(role, f"· {clip(criterion, 80)}", tone="muted")
        if not criteria:
            self.issue(role, "spec_sin_criterios", "el spec no trae criterios de aceptación")
        self.end(role)
        return spec

    async def phase_developer(self, rnd: int, spec: str, prev_code: str, prev_version: int, feedback: str | None) -> str:
        run, role = self.run, "developer"
        self.begin(role)
        if prev_code:
            step = run.step(role, "Read", "feedback")
            bullets = [l[2:] for l in (feedback or "").splitlines() if l.startswith("- ")]
            run.out(step, f"{len(bullets)} punto(s) a corregir" if bullets else clip(feedback or "", 80))
            for bullet in bullets[:3]:
                run.text(role, clip(bullet, 110), tone="muted")
            user = (
                f"SPEC DEL JUEGO:\n\n{spec}\n\n"
                f"CÓDIGO ACTUAL (game_v{prev_version}.html):\n```html\n{prev_code}\n```\n\n"
                f"FEEDBACK A CORREGIR:\n{feedback}\n\n"
                "Corrige todos los puntos y devuelve el archivo HTML completo."
            )
        else:
            step = run.step(role, "Read", "spec.md")
            run.out(step, f"{spec.count(chr(10)) + 1} líneas · {len(spec_criteria(spec))} criterios")
            user = f"SPEC DEL JUEGO:\n\n{spec}\n\nEscribe el juego completo."
            if feedback:
                user += f"\n\n{feedback}"
        text = await self.call(role, user, allow_continue=True)
        code = extract_html(text)
        if not code:
            run.text(role, "la respuesta no trae un archivo HTML", tone="error")
            self.end(role)
            return ""
        name = f"game_v{rnd}.html"
        (run.folder / name).write_text(code, encoding="utf-8")
        if prev_code:
            rows, more, added, removed = diff_rows(prev_code, code)
            step = run.step(role, "Edit", name)
            run.out(step, f"Updated {added + removed} lines (+{added} −{removed})")
            if rows:
                run.diff(role, rows, more)
        else:
            step = run.step(role, "Write", name)
            run.out(step, f"Wrote {code.count(chr(10)) + 1} lines")
        run.emit("run", "artifact", file=f"/runs/{run.id}/{name}", version=rnd, label=f"v{rnd} · en pruebas")
        self.end(role)
        return code

    async def phase_tester(self, rnd: int, spec: str, code: str) -> dict:
        run, role = self.run, "tester"
        self.begin(role)
        name = f"game_v{rnd}.html"

        # 1) Chequeos estáticos (código).
        step = run.step(role, "Bash", f"static-check {name}")
        static = await asyncio.to_thread(checks.static_checks, code, run.folder, rnd)
        static_only = [p for p in static["problems"] if p not in static["syntax"]["errors"]]
        if static_only:
            run.out(step, f"{len(static_only)} problema(s)", ok=False)
            for problem in static_only[:3]:
                run.text(role, clip(problem, 130), tone="error")
        else:
            run.out(step, "canvas · sin assets externos · html completo", ok=True)
        if static["syntax"]["available"]:
            step = run.step(role, "Bash", "node --check")
            errors = static["syntax"]["errors"]
            if errors:
                run.out(step, clip(errors[0], 130), ok=False)
            else:
                run.out(step, f"sintaxis OK ({static['syntax']['scripts']} script(s))", ok=True)

        # 2) Navegador sin interfaz (código).
        step = run.step(role, "Bash", f"browser {name}")
        run.out(step, "abriendo navegador sin interfaz y jugando…", live=True)
        shot = run.folder / f"shot_v{rnd}.png"
        browser = await asyncio.to_thread(checks.run_browser, run.folder / name, run.folder / f"browser_v{rnd}.json", shot,
                                          realtime_s=self.realtime_s, simulate_s=self.simulate_s)
        # Si el spec pide los ganchos de prueba, que falten es un bug que vuelve al developer.
        require_hooks = re.search(r"advance_?time", spec, re.I) is not None
        b_problems = checks.browser_problems(browser, require_hooks)
        if not browser.get("available"):
            run.out(step, f"no disponible · {clip(browser.get('reason', ''), 80)} · solo chequeos estáticos")
            self.issue(role, "sin_navegador", browser.get("reason", ""))
        else:
            errors = browser.get("errors", [])
            run.out(step, f"{len(errors)} error(es) en consola" if errors else "0 errores en consola", ok=not errors)
            for err in errors[:3]:
                run.text(role, clip(err["msg"], 130), tone="error")
            canvas = browser.get("canvas")
            step = run.step(role, "Bash", "simulate input")
            if canvas:
                motion = "anima" if browser.get("animates") else "estático"
                reacts = "responde" if browser.get("reacts") else "no responde"
                ok = canvas.get("colors", 0) > 1 and (browser.get("animates") or browser.get("reacts"))
                run.out(step, f"canvas {canvas['w']}×{canvas['h']} · {motion} · {reacts} a {browser.get('inputs', 0)} inputs", ok=bool(ok))
            else:
                run.out(step, "sin canvas que probar", ok=False)
            if canvas:
                self.log_simulation(browser, require_hooks)
            if shot.exists():
                run.emit(role, "image", src=f"/runs/{run.id}/{shot.name}", alt=f"captura de {name}")

        problems = static["problems"] + b_problems
        report = checks.report_text(static, browser)

        # 3) Veredicto del modelo, solo si el código no encontró fallas.
        if problems:
            run.text(role, "veredicto por código: no se llama al modelo", tone="muted")
        else:
            user = (
                f"SPEC Y CRITERIOS DE ACEPTACIÓN:\n\n{spec}\n\n"
                f"REPORTE AUTOMÁTICO:\n{report}\n\n"
                f"CÓDIGO ({name}):\n```html\n{code}\n```"
            )
            text = await self.call(role, user)
            data = parse_json_obj(text)
            if data is None:
                self.issue(role, "json_invalido", strip_think(text))
                run.text(role, "respuesta sin JSON válido · se usa el resultado automático", tone="warn")
            elif not str(data.get("veredicto", "pasa")).strip().lower().startswith("pas"):
                bugs = [clip(str(b), 300) for b in (data.get("bugs") or []) if str(b).strip()][:8]
                problems += bugs or ["el tester marcó falla sin detallar bugs"]
                for bug in bugs[:3]:
                    run.text(role, clip(bug, 130), tone="error")
            elif data.get("notas"):
                run.text(role, clip(str(data["notas"]), 130), tone="muted")

        passed = not problems
        step = run.step(role, "Write", f"test_v{rnd}.json")
        run.out(step, "pasa" if passed else f"falla · {len(problems)} problema(s)", ok=passed)
        result = {"passed": passed, "problems": problems, "report": report, "static": static, "browser": browser}
        (run.folder / f"test_v{rnd}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["feedback"] = (
            "El tester ejecutó el juego en un navegador sin interfaz y encontró estos problemas:\n"
            + "\n".join(f"- {p}" for p in problems)
        )
        self.end(role)
        return result

    def log_simulation(self, browser: dict, require_hooks: bool) -> None:
        run, role = self.run, "tester"
        hooks = browser.get("hooks") or {}
        sim = browser.get("sim")
        step = run.step(role, "Bash", f"advanceTime({self.simulate_s:g} s)")
        if sim:
            text = f"{sim['seconds']:g} s simulados en {sim['real_s']:g} s · {sim.get('errors', 0)} error(es)"
            if sim.get("error"):
                text = f"falló a los {sim['seconds']:g} s: {clip(sim['error'], 90)}"
            elif sim.get("slow"):
                text += " · demasiado lento"
            run.out(step, text, ok=not (sim.get("error") or sim.get("slow") or sim.get("errors")))
        else:
            missing = [h for h in ("advanceTime", "render_game_to_text") if not hooks.get(h)]
            run.out(step, f"el juego no expone {', '.join(missing)} · solo {self.realtime_s:g} s de juego real",
                    ok=False if require_hooks else None)
        state = browser.get("state_text") or {}
        if state.get("end"):
            step = run.step(role, "Read", "render_game_to_text()")
            run.out(step, f"{len(state['end'])} caracteres · el estado {'cambió' if state.get('changed') else 'no cambió'}",
                    ok=bool(state.get("changed")))
            run.text(role, clip(state["end"].replace("\n", " "), 130), tone="muted")

    async def phase_reviewer(self, rnd: int, spec: str, code: str, test: dict) -> dict:
        run, role = self.run, "reviewer"
        self.begin(role)
        name = f"game_v{rnd}.html"
        step = run.step(role, "Read", name)
        run.out(step, f"{code.count(chr(10)) + 1} líneas · tester: pasa")
        state = checks.state_text(test["browser"])
        if state:
            step = run.step(role, "Read", "render_game_to_text")
            run.out(step, f"estado del juego · {len(state)} caracteres")
        user = (
            f"SPEC DEL JUEGO:\n\n{spec}\n\n"
            f"REPORTE DEL TESTER:\n{test['report']}\n\n"
            + (f"ESTADO DEL JUEGO (render_game_to_text, durante la prueba automática):\n{state}\n\n" if state else "")
            + f"CÓDIGO ({name}):\n```html\n{code}\n```"
        )
        text = await self.call(role, user)
        data = parse_json_obj(text)
        if data is None:
            self.issue(role, "json_invalido", strip_think(text))
            run.text(role, "respuesta sin JSON válido · cuenta como no aprobado", tone="warn")
            approved, score, problems = False, None, []
            instructions = clip(strip_think(text), 1500)
        else:
            score = to_int(data.get("puntaje"))
            approved = to_bool(data.get("aprobado"))
            if score is not None and score < self.approval_score:
                approved = False
            problems = [clip(str(p), 300) for p in (data.get("problemas") or []) if str(p).strip()][:8]
            instructions = str(data.get("instrucciones") or "").strip()

        step = run.step(role, "Write", f"review_v{rnd}.json")
        run.out(step, ("aprobado" if approved else "no aprobado") + (f" · {score}/10" if score is not None else ""), ok=approved)
        sign = "+" if approved else "-"
        run.diff(role, [
            {"n": None, "sign": sign, "text": f"aprobado: {str(approved).lower()}"},
            {"n": None, "sign": sign, "text": f"puntaje: {score if score is not None else '?'}/10"},
        ])
        for problem in problems[:3]:
            run.text(role, clip(problem, 130), tone="muted")
        review = {"approved": approved, "score": score, "problems": problems, "instructions": instructions}
        (run.folder / f"review_v{rnd}.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
        review["feedback"] = (
            f"El reviewer no aprobó el juego (puntaje {score if score is not None else '?'}/10).\n"
            + ("Problemas:\n" + "\n".join(f"- {p}" for p in problems) + "\n" if problems else "")
            + (f"Instrucciones:\n{instructions}" if instructions else "")
        )
        self.end(role)
        return review

    # ── cierre y métricas ───────────────────────────────────────────
    def close(self, status: str, error: str | None) -> None:
        run = self.run
        for name, agent in run.agents.items():
            if agent.active_since is not None or agent.status in ("working", "waiting"):
                agent.live_out = 0
                agent.stop("error" if status == "error" and name != O else "done")
                run.agent(name)

        clean = self.tests.get(self.final_version, False)
        if self.final_version:
            src = run.folder / f"game_v{self.final_version}.html"
            if src.exists():
                shutil.copyfile(src, run.folder / "game.html")
                label = {"approved": "aprobado ✓"}.get(status, "pasa las pruebas" if clean else "con errores")
                run.emit("run", "artifact", file=f"/runs/{run.id}/game.html", version=self.final_version,
                         label=f"v{self.final_version} · {label}", final=True)

        metrics = self.metrics(status, error, clean)
        (run.folder / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

        step = run.step(O, "Done")
        text = {
            "approved": f"juego aprobado en {len(self.history)} vuelta(s)",
            "not_approved": f"sin aprobación tras {len(self.history)} vuelta(s)",
            "budget": error or "presupuesto agotado",
            "cancelled": "corrida cancelada",
        }.get(status, f"error: {error}")
        run.out(step, f"{clip(text, 160)} · {fmt_duration(time.time() - self.started)} · {fmt_tokens(self.tokens_total())} tokens",
                ok=status == "approved")
        run.agents[O].stop("done" if status != "error" else "error")
        run.agent(O)
        run.emit("run", "metrics", metrics=metrics)
        run.set_status(status, error=error, round=len(self.history), max_rounds=self.max_rounds)
        run.finish()

    def metrics(self, status: str, error: str | None, clean: bool) -> dict:
        prices = self.cfg.get("claude_prices_usd_per_mtok", {})
        tokens, claude_cost = {}, 0.0
        for role in config.ROLES:
            agent = self.run.agents[role]
            tokens[role] = {"input": agent.tokens_in, "output": agent.tokens_out, "calls": agent.calls,
                            "seconds": round(agent.elapsed, 1)}
            ref = prices.get(self.cfg["roles"][role].get("claude_reference", ""), {})
            claude_cost += agent.tokens_in / 1e6 * ref.get("input", 0) + agent.tokens_out / 1e6 * ref.get("output", 0)
        # Skills: qué recibió cada rol y cuántos tokens de entrada suman (≈ por llamada × llamadas).
        skills_used = {}
        for role in config.ROLES:
            info, calls = self.skills[role], self.run.agents[role].calls
            skills_used[role] = {
                "names": [s.name for s in info["loaded"]],
                "omitted": info["omitted"],
                "tokens_per_call": info["tokens"],
                "calls": calls,
                "tokens_total": info["tokens"] * calls,
            }
        return {
            "run_id": self.run.id,
            "prompt": self.prompt,
            "started_at": datetime.fromtimestamp(self.started).isoformat(timespec="seconds"),
            "duration_s": round(time.time() - self.started, 1),
            "status": status,
            "error": error,
            "approved": status == "approved",
            "rounds": len(self.history),
            "max_rounds": self.max_rounds,
            "final_version": self.final_version,
            "runs_clean": clean,
            "models": self.models,
            "fallbacks": self.fallbacks,
            "tokens": tokens,
            "tokens_total": self.tokens_total(),
            "claude_cost_usd_est": round(claude_cost, 4),
            "use_skills": self.use_skills,
            "skills": skills_used,
            "skills_tokens_total": sum(s["tokens_total"] for s in skills_used.values()),
            "tester": {
                "problems_total": sum(e.get("problems", 0) for e in self.history),
                "console_errors_total": sum(e.get("console_errors", 0) for e in self.history),
                "simulated_s_max": max((e.get("simulated_s", 0) for e in self.history), default=0),
                "hooks_final": bool(self.history and self.history[-1].get("hooks")),
            },
            "issues": self.issues,
            "history": self.history,
        }
