"""Arranca el servidor: python -m app"""
import sys

import uvicorn

from . import config


def main() -> None:
    # La consola de Windows suele usar cp1252 y no imprime ✻ ni →.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    host = config.env("HOST", "127.0.0.1") or "127.0.0.1"
    port = int(config.env("PORT", "8000") or 8000)
    print(f"\n  ✻ Unidades de desarrollo · fase 0  →  http://{host}:{port}\n")
    uvicorn.run("app.main:app", host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
