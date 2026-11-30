"""Servidor: API de corridas, eventos en vivo (SSE) e interfaz web."""
from __future__ import annotations

import asyncio
import json
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import clasicos, config, diseno, estimar, limpiar, lore, marcas, metodos
from .models import ModelError, Registry
from .unit import agents as extra_agents
from .unit import metrics, skills
from .unit.orchestrator import Unit
from .unit.run import RunManager

app = FastAPI(title="Unidades de desarrollo · fase 0")
registry = Registry()
manager = RunManager()


class RunRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=clasicos.MAX_PROMPT)
    models: dict[str, str]
    max_rounds: int | None = Field(default=None, ge=1, le=6)
    use_skills: bool | None = None  # None = lo que diga config/unit.json
    # Cómo llegan las skills (app/unit/skills.py): fijas, bajo_demanda, mixto o ninguna. None = config/unit.json.
    skills_modo: Literal["fijas", "bajo_demanda", "mixto", "ninguna"] | None = None
    # Agentes extra elegidos para esta corrida. None = los que tienen enabled en config/unit.json
    # (o los de la plantilla, en modo clásico).
    agents: list[str] | None = Field(default=None, max_length=20)
    mode: Literal["libre", "clasico"] = "libre"
    clasico: str | None = Field(default=None, max_length=40)  # id de la plantilla (config/clasicos.json)
    # Diseño visual elegido (config/diseno.json), solo si la sección Estilo es la que armó el editor.
    # Los parecidos con un clásico no se reciben: el servidor los calcula (diseno.parecidos).
    diseno: dict | None = None
    # Opciones de la vista «Rápido» (tema, dificultad, ritmo, controles). Qué secciones se escribieron a
    # mano lo vuelve a calcular el servidor.
    opciones: dict | None = None
    # Lore (en los dos modos): textos que subió el usuario, la biblia que escribió el lorista y revisó el
    # usuario, si confirmó los derechos y los tokens que gastó el lorista antes de crear el juego.
    lore: dict | None = None
    # Método de desarrollo (config/metodos.json): {"id": …} y, en el personalizado, los interruptores (planner,
    # jueces, retroalimentacion, ediciones, base, biblioteca y las mejoras opcionales: cascada, versiones_paralelas,
    # notas_en_paralelo, veredicto_jueces) y solo_reviewer. Con cascada, opcional: modelo_barato. None = el por defecto.
    metodo: dict | str | None = None


class EstimateRequest(BaseModel):
    mode: Literal["libre", "clasico"] = "libre"
    clasico: str | None = Field(default=None, max_length=40)
    agents: list[str] | None = Field(default=None, max_length=20)
    use_skills: bool | None = None
    skills_modo: Literal["fijas", "bajo_demanda", "mixto", "ninguna"] | None = None
    lore_caracteres: list[int] = Field(default_factory=list, max_length=20)
    lore_tokens_previos: dict | None = None  # si la biblia ya está hecha: lo que gastó el lorista
    # Los modelos elegidos por rol: el estimado sale de las corridas con el mismo modelo en el developer.
    models: dict[str, str] | None = None
    metodo: dict | str | None = None  # el método elegido: cuentan las corridas con ese método


class LoreRequest(BaseModel):
    textos: list[dict] = Field(default_factory=list, max_length=20)
    model: str = ""
    # Para revisar los parecidos de la biblia con un clásico (solo en «Crea un clásico»): la plantilla, el
    # prompt y el diseño visual, como en /api/runs.
    mode: Literal["libre", "clasico"] = "libre"
    clasico: str | None = Field(default=None, max_length=40)
    prompt: str = Field(default="", max_length=clasicos.MAX_PROMPT)
    diseno: dict | None = None


class LoreFile(BaseModel):
    nombre: str = Field(max_length=200)
    base64: str = Field(max_length=15_000_000)  # 10 MB en base64


class LoreEstimate(BaseModel):
    caracteres: list[int] = Field(default_factory=list, max_length=20)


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
    extra, warnings = extra_agents.load(cfg)
    roles = {r: {"label": c.get("label", r), "default_model": c.get("default_model", ""),
                 "skills": c.get("skills", [])}
             for r, c in cfg["roles"].items()}
    for a in extra:
        roles[a["id"]] = {"label": a["label"], "default_model": a["default_model"], "skills": a["skills"],
                          "extra": True, "after": a["after"], "kind": a["kind"], "inputs": a["inputs"],
                          "description": a["description"], "enabled": a["enabled"]}
    return {
        "max_rounds": cfg.get("max_rounds", 3),
        "max_tokens_per_run": cfg.get("max_tokens_per_run", 0),
        "use_skills": cfg.get("use_skills", True),
        "skills_modo": skills.mode_of(cfg),
        "skills_siempre": {mode: always for mode in ("libre", "clasico")
                           if (always := skills.always(cfg, mode, list(roles)))},
        "roles": roles,
        "order": extra_agents.flow_order(extra),
        "agent_warnings": warnings,
        # Métodos de desarrollo (config/metodos.json): la lista, los interruptores con su ayuda y el por defecto.
        "metodos": metodos.public(),
    }


@app.get("/api/diseno")
async def get_diseno():
    data, warnings = diseno.load()
    return {**data, "warnings": warnings}


@app.post("/api/estimar")
async def estimate_run(req: EstimateRequest):
    """Tokens, costo con Claude y tiempo de la próxima corrida, con los datos reales de runs/ (app/estimar.py)."""
    return estimar.estimate(metrics.load_all(manager.runs), mode=req.mode, clasico=req.clasico, agents=req.agents,
                            use_skills=req.use_skills, skills_modo=req.skills_modo, lore_chars=req.lore_caracteres,
                            lore_spent=req.lore_tokens_previos, models=req.models, metodo=req.metodo)


@app.post("/api/lore/estimar")
async def lore_estimate(req: LoreEstimate):
    """Cuántos tokens extra gastará el lorista con textos de estos largos."""
    return {**lore.estimate(req.caracteres), "limite": lore.MAX_CHARS}


@app.post("/api/lore/leer")
async def lore_read(req: LoreFile):
    """El texto de un .pdf o .docx que subió el usuario (app/lore.py → extract). El archivo no se guarda:
    vuelve solo el texto, que la interfaz suma a los demás como si fuera un .txt."""
    import base64
    import binascii
    try:
        data = base64.b64decode(req.base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, f"«{req.nombre}» llegó dañado; vuelve a subirlo")
    text, error = await asyncio.to_thread(lore.extract, req.nombre, data)
    if error:
        raise HTTPException(400, error)
    return {"nombre": req.nombre, "texto": text, "caracteres": len(text)}


def lorista_agent() -> dict | None:
    extra, _ = extra_agents.load(config.load_json("unit.json"))
    return next((a for a in extra if a["id"] == "lorista"), None)


@app.post("/api/lore")
async def lore_bible(req: LoreRequest):
    """Escribe la biblia de lore antes de crear el juego, para que el usuario la vea y la edite.
    Los textos no se guardan: se guardan solo si después se crea el juego, en la carpeta de la corrida."""
    config.reload_env()
    texts, error = lore.clean(req.textos)
    if error:
        raise HTTPException(400, error)
    if not texts:
        raise HTTPException(400, "no hay texto para leer: sube un .txt o .md, o pega el texto")
    agent = lorista_agent()
    if not agent:
        raise HTTPException(400, "el agente lorista no está en config/unit.json")
    model_id = req.model or agent["default_model"]
    try:
        client, model = registry.resolve(model_id)
    except ModelError as err:
        raise HTTPException(400, f"lorista: {err}")
    system = extra_agents.system_prompt(agent)
    used = {"entrada": 0, "salida": 0, "llamadas": 0}

    async def ask(user: str) -> str:
        for attempt in range(3):
            try:
                res = await client.chat(model, system, [{"role": "user", "content": user}],
                                        max_tokens=agent["max_tokens"], temperature=agent["temperature"],
                                        reasoning_effort=agent["reasoning_effort"], role="lorista")
            except ModelError as err:
                if err.retryable and attempt < 2:
                    await asyncio.sleep(min(30, err.retry_after or 10))
                    continue
                raise HTTPException(502, f"el lorista no pudo leer el texto: {err}")
            used["entrada"] += res.usage.input_tokens
            used["salida"] += res.usage.output_tokens
            used["llamadas"] += 1
            return res.text
        raise HTTPException(502, "el lorista no respondió")

    check = None
    tipo = clasicos.get(req.clasico) if req.mode == "clasico" and req.clasico else None
    if tipo:
        design = diseno.normalize_choice(req.diseno)

        def check(bible: str) -> list[dict]:
            return diseno.parecidos_agregados(tipo["id"], design, req.prompt, bible)
    elif req.mode == "libre" and config.load_json("unit.json").get("parecidos_en_libre", True) is not False:

        def check(bible: str) -> list[dict]:
            return diseno.parecidos_agregados_libre(req.prompt, bible)
    result = await lore.make_bible(ask, texts, check=check)
    return {**result, "tokens": used, "modelo": model_id, "caracteres": sum(len(t["texto"]) for t in texts)}


@app.get("/api/clasicos")
async def get_clasicos():
    catalog, warnings = clasicos.load()
    return {**catalog, "warnings": warnings}


@app.get("/api/models")
async def get_models():
    return {"providers": await registry.catalog()}


@app.post("/api/runs")
async def create_run(req: RunRequest):
    config.reload_env()
    extra, _ = extra_agents.load(config.load_json("unit.json"))
    tipo = None
    if req.mode == "clasico":
        tipo = clasicos.get(req.clasico)
        if not tipo:
            raise HTTPException(400, f"no hay una plantilla clásica «{req.clasico or ''}»")
    defined = [a["id"] for a in extra]
    if req.agents is not None:
        unknown = [a for a in req.agents if a not in defined]
        if unknown:
            raise HTTPException(400, f"agentes que no están en config/unit.json: {', '.join(unknown)}")
        chosen = [a for a in defined if a in req.agents]
    elif tipo:
        chosen = [a for a in defined if a in tipo["agentes"]]
    else:
        chosen = [a["id"] for a in extra if a["enabled"]]
    # El lorista corre solo si hay textos de lore, y entonces corre siempre.
    lore_texts, lore_error = lore.clean((req.lore or {}).get("textos"))
    if lore_error:
        raise HTTPException(400, lore_error)
    chosen = [a for a in chosen if a != "lorista"]
    if lore_texts and "lorista" in defined:
        chosen = ["lorista"] + chosen
    models = {}
    for role in list(config.ROLES) + chosen:
        model_id = req.models.get(role, "")
        if role == "lorista" and not model_id:
            model_id = req.models.get("planner", "")
        try:
            registry.resolve(model_id)
        except ModelError as err:
            raise HTTPException(400, f"{role}: {err}")
        models[role] = model_id
    prompt = req.prompt.strip()
    request = {"prompt": prompt, "models": models, "max_rounds": req.max_rounds,
               "use_skills": req.use_skills, "skills_modo": req.skills_modo, "agents": chosen, "mode": req.mode,
               # El método con sus interruptores ya decididos para este modo (app/metodos.py).
               "metodo": metodos.resolve(req.metodo, req.mode)}
    method = request["metodo"]
    if method.get("cascada") == "si":
        # Cascada: el modelo barato también tiene que estar disponible. Con el demo, el barato también es el demo.
        if models.get("developer", "").startswith("demo:") and not method["modelo_barato"].startswith("demo:"):
            method["modelo_barato"] = "demo:simulado"
        try:
            registry.resolve(method["modelo_barato"])
        except ModelError as err:
            raise HTTPException(400, f"cascada (modelo barato {method['modelo_barato']}): {err}")
    if tipo:
        # Opciones elegidas: el prompt «sin editar» es el que arman esas opciones.
        opts = clasicos.normalize_choice(tipo, req.opciones)
        personal = clasicos.personalized_sections(tipo, opts, prompt)
        expected = clasicos.to_text(clasicos.render_sections(tipo["plantilla"], tipo["opciones"], opts),
                                    clasicos.load_sections()[0]) if tipo.get("plantilla") else tipo["prompt"]
        request |= {"clasico": tipo["id"], "clasico_nombre": tipo["nombre"],
                    "clasico_editado": " ".join(prompt.split()) != " ".join(expected.split())}
        if tipo.get("plantilla"):
            request["opciones"] = {**opts, "personalizado": personal}
        # Criterios de aceptación (con los números de las opciones), estado para las pruebas y skills de
        # la plantilla: quedan en la solicitud para que la corrida no dependa de cambios futuros.
        if tipo.get("criterios"):
            criteria, omitted = clasicos.criteria_for(tipo, opts, personal)
            request |= {"criterios": criteria, "estado": clasicos.estado_for(tipo, opts)}
            if tipo.get("pruebas"):
                request["pruebas"] = tipo["pruebas"]
            if omitted:
                request["criterios_omitidos"] = omitted
        if tipo.get("skills"):
            request["skills_plantilla"] = tipo["skills"]
        design = diseno.normalize_choice(req.diseno)
        # Parecidos con un clásico concreto, recalculados con lo que de verdad se envía: el reviewer
        # los ve y, si alguno bloquea, el juego queda para jugar en privado (no va a la galería).
        found = diseno.parecidos(tipo["id"], design, prompt)
        if design:
            design["parecido_activo"] = any(p["bloquea"] and p["origen"] == "diseño" for p in found)
            request["diseno"] = design
        if found:
            request["parecidos"] = found
    elif config.load_json("unit.json").get("parecidos_en_libre", True) is not False:
        # Libertad creativa: los parecidos por texto de todas las plantillas en lo que escribió el usuario.
        found = diseno.parecidos_libre(prompt)
        if found:
            request["parecidos"] = found
    if lore_texts:
        # En la solicitud va todo menos los textos: esos se guardan aparte, en la carpeta de la corrida.
        raw = req.lore or {}
        bible, _ = lore.tidy(str(raw.get("biblia") or ""))
        tokens = raw.get("tokens_previos") if isinstance(raw.get("tokens_previos"), dict) else {}
        request["lore"] = {
            "archivos": [{"nombre": t["nombre"], "caracteres": len(t["texto"])} for t in lore_texts],
            "caracteres": sum(len(t["texto"]) for t in lore_texts),
            "biblia": bible or None,
            "derechos": raw.get("derechos") is True,
            "tokens_previos": {k: int(tokens.get(k) or 0) for k in ("entrada", "salida", "llamadas")} if bible else None,
            "marcas_biblia": marcas.find(bible) if bible else [],
        }
    run = manager.create(request)
    if lore_texts:
        folder = run.folder / "lore"
        folder.mkdir()
        for i, t in enumerate(lore_texts, 1):
            (folder / f"{i:02d}.txt").write_text(t["texto"], encoding="utf-8")
    run.task = asyncio.create_task(Unit(run, registry).execute())
    return {"run_id": run.id}


@app.get("/api/runs/{run_id}/sin-pruebas/{version}")
async def download_without_tests(run_id: str, version: int):
    """La versión N del juego sin funciones de prueba (app/limpiar.py): advanceTime, render_game_to_text y __pruebas
    apagados con funciones que no hacen nada, comprobado en el navegador. 409 si el juego no funciona sin ellos (la
    descarga normal sigue igual)."""
    folder = manager.folder(run_id)
    if not folder:
        raise HTTPException(404, "corrida no encontrada")
    if not 1 <= version <= 20:
        raise HTTPException(400, "versión inválida")
    info = await asyncio.to_thread(limpiar.clean_version, folder, version)
    if not info.get("ok"):
        raise HTTPException(409, info.get("detalle") or "no se pudo preparar la descarga sin funciones de prueba")
    return FileResponse(folder / info["archivo"], media_type="text/html; charset=utf-8",
                        filename=f"juego-{run_id}-v{version}-sin-pruebas.html",
                        headers={"X-Apagados": ",".join(info.get("apagados") or [])})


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
