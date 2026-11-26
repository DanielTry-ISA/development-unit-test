"""Servidor: API de corridas, eventos en vivo (SSE) e interfaz web."""
from __future__ import annotations

import asyncio
import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .models import ModelError, Registry
from .unit import metrics
from .unit.orchestrator import Unit
from .unit.run import RunManager

app = FastAPI(title="Unidades de desarrollo · fase 0")
registry = Registry()
manager = RunManager()


class RunRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=2000)
    models: dict[str, str]
    max_rounds: int | None = Field(default=None, ge=1, le=6)
    use_skills: bool | None = None  # None = lo que diga config/unit.json


@app.middleware("http")
async def sandbox_games(request: Request, call_next):
    """Los juegos generados se sirven aislados (origen opaco), también si se abren en otra pestaña."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/runs/") and path.endswith(".html"):
        response.headers["Content-Security-Policy"] = "sandbox allow-scripts allow-pointer-lock"
    return response


@app.get("/api/config")
async def get_config():
    cfg = config.load_json("unit.json")
    return {
        "max_rounds": cfg.get("max_rounds", 3),
        "max_tokens_per_run": cfg.get("max_tokens_per_run", 0),
        "use_skills": cfg.get("use_skills", True),
        "roles": {r: {"label": c.get("label", r), "default_model": c.get("default_model", ""),
                      "skills": c.get("skills", [])}
                  for r, c in cfg["roles"].items()},
    }


@app.get("/api/models")
async def get_models():
    return {"providers": await registry.catalog()}


@app.post("/api/runs")
async def create_run(req: RunRequest):
    config.reload_env()
    models = {}
    for role in config.ROLES:
        model_id = req.models.get(role, "")
        try:
            registry.resolve(model_id)
        except ModelError as err:
            raise HTTPException(400, f"{role}: {err}")
        models[role] = model_id
    run = manager.create({"prompt": req.prompt.strip(), "models": models, "max_rounds": req.max_rounds,
                          "use_skills": req.use_skills})
    run.task = asyncio.create_task(Unit(run, registry).execute())
    return {"run_id": run.id}


@app.post("/api/runs/{run_id}/cancel")
async def cancel_run(run_id: str):
    run = manager.get(run_id)
    if not run or run.finished or not run.task:
        raise HTTPException(404, "no hay una corrida activa con ese id")
    run.task.cancel()
    return {"ok": True}


@app.get("/api/runs")
async def list_runs():
    items = metrics.load_all(manager.runs)
    for item in items:
        item["demo"] = metrics.is_demo(item)
    return {"summary": metrics.summarize(items), "runs": items[:100]}


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str, request: Request):
    last = request.headers.get("last-event-id", "")
    start = int(last) + 1 if last.isdigit() else 0
    run = manager.get(run_id)
    folder = None if run else manager.folder(run_id)
    if not run and not folder:
        raise HTTPException(404, "corrida no encontrada")

    def sse(event: dict) -> str:
        return f"id: {event['seq']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"

    async def stream():
        if run:
            async for event in run.subscribe(start):
                if await request.is_disconnected():
                    return
                yield ": ping\n\n" if event is None else sse(event)
        else:
            log = folder / "events.jsonl"
            if log.exists():
                for line in log.read_text(encoding="utf-8").splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get("seq", 0) >= start:
                        yield sse(event)
        yield "event: end\ndata: {}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


app.mount("/runs", StaticFiles(directory=config.RUNS_DIR), name="runs")
app.mount("/", StaticFiles(directory=config.WEB_DIR, html=True), name="web")
