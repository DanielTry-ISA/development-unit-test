"""Rutas y configuración del proyecto."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
PROMPTS_DIR = ROOT / "app" / "prompts"
WEB_DIR = ROOT / "web"
RUNS_DIR = ROOT / "runs"
ENV_FILE = ROOT / ".env"

ROLES = ("planner", "developer", "tester", "reviewer")
AGENTS = ("orchestrator",) + ROLES


def reload_env() -> None:
    """Relee .env para tomar claves nuevas sin reiniciar el servidor.

    Solo copia valores no vacíos, para no tapar una variable ya definida en el sistema.
    """
    if ENV_FILE.exists():
        for key, value in dotenv_values(ENV_FILE).items():
            if value:
                os.environ[key] = value


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def load_json(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))


def load_prompt(role: str) -> str:
    return (PROMPTS_DIR / f"{role}.md").read_text(encoding="utf-8").strip()


reload_env()
RUNS_DIR.mkdir(exist_ok=True)
