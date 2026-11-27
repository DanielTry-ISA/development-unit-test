"""Estado de una corrida y su flujo de eventos (lo que muestran los paneles).

Cada agente emite eventos tipo log:
  step   → "● Write(game_v1.html)"
  out    → "  ⎿ Wrote 298 lines"   (live=True se reemplaza en vivo, p. ej. "generando… 120 líneas")
  text   → línea suelta (feedback, errores, título)
  diff   → líneas +/- con fondo verde o rojo
  image  → captura del navegador
  agent  → estado, tokens y tiempo del agente (pie del panel)
Los eventos se guardan en runs/<id>/events.jsonl para poder repetir la corrida.
"""
from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator

from .. import config

RUN_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")


@dataclass
class AgentState:
    name: str
    status: str = "idle"  # idle | working | waiting | done | error
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    live_out: int = 0  # tokens estimados de la respuesta que está llegando
    calls: int = 0
    elapsed: float = 0.0
    active_since: float | None = None

    def start(self, status: str = "working") -> None:
        if self.active_since is None:
            self.active_since = time.time()
        self.status = status

    def stop(self, status: str = "done") -> None:
        if self.active_since is not None:
            self.elapsed += time.time() - self.active_since
            self.active_since = None
        self.status = status

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "model": self.model,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out + self.live_out,
            "calls": self.calls,
            "elapsed": round(self.elapsed, 2),
            "active_since": self.active_since,
        }


class Run:
    def __init__(self, run_id: str, folder: Path, request: dict):
        self.id = run_id
        self.folder = folder
        self.request = request
        self.events: list[dict] = []
        self.finished = False
        self.status = "running"
        self.task: asyncio.Task | None = None
        # Los agentes extra de config/unit.json llegan en la solicitud (request["agents"]).
        names = config.AGENTS + tuple(a for a in request.get("agents") or [] if a not in config.AGENTS)
        self.agents = {name: AgentState(name) for name in names}
        self._signal = asyncio.Event()
        self._log = (folder / "events.jsonl").open("a", encoding="utf-8")
        self._step_seq = 0
        self._step_agent: dict[int, str] = {}

    # ── emisión ─────────────────────────────────────────────────────
    def emit(self, agent: str, type_: str, **data) -> dict:
        event = {"seq": len(self.events), "t": round(time.time(), 3), "agent": agent, "type": type_, **data}
        self.events.append(event)
        if not self._log.closed:
            self._log.write(json.dumps(event, ensure_ascii=False) + "\n")
            self._log.flush()
        # despierta a los suscriptores y prepara la próxima señal
        self._signal.set()
        self._signal = asyncio.Event()
        return event

    def agent(self, name: str) -> None:
        self.emit(name, "agent", **self.agents[name].to_dict())

    def step(self, agent: str, tool: str, arg: str = "") -> int:
        self._step_seq += 1
        self._step_agent[self._step_seq] = agent
        self.emit(agent, "step", id=self._step_seq, tool=tool, arg=arg)
        return self._step_seq

    def out(self, step: int, text: str, ok: bool | None = None, live: bool = False) -> None:
        self.emit(self._step_agent.get(step, "orchestrator"), "out", step=step, text=text, ok=ok, live=live)

    def text(self, agent: str, text: str, tone: str | None = None) -> None:
        self.emit(agent, "text", text=text, tone=tone)

    def diff(self, agent: str, rows: list[dict], more: int = 0) -> None:
        self.emit(agent, "diff", rows=rows, more=more)

    def set_status(self, status: str, **extra) -> None:
        self.status = status
        self.emit("run", "run", status=status, **extra)

    def finish(self) -> None:
        self.finished = True
        self.emit("run", "end")
        self._log.close()

    # ── suscripción (SSE) ───────────────────────────────────────────
    async def subscribe(self, start: int = 0) -> AsyncIterator[dict | None]:
        """Entrega los eventos desde `start` y luego los nuevos. None = keepalive."""
        index = start
        while True:
            signal = self._signal  # se toma antes de vaciar la cola para no perder eventos
            while index < len(self.events):
                yield self.events[index]
                index += 1
            if self.finished:
                return
            try:
                await asyncio.wait_for(signal.wait(), timeout=15)
            except asyncio.TimeoutError:
                yield None


class RunManager:
    def __init__(self) -> None:
        self.runs: dict[str, Run] = {}

    def create(self, request: dict) -> Run:
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
        folder = config.RUNS_DIR / run_id
        folder.mkdir(parents=True)
        (folder / "request.json").write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        run = Run(run_id, folder, request)
        self.runs[run_id] = run
        return run

    def get(self, run_id: str) -> Run | None:
        return self.runs.get(run_id)

    @staticmethod
    def folder(run_id: str) -> Path | None:
        if not RUN_ID_RE.match(run_id):
            return None
        folder = config.RUNS_DIR / run_id
        return folder if folder.is_dir() else None
