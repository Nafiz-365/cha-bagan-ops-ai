"""`python -m backend.api`: serve the API on API_HOST:API_PORT from .env (real environment variables win).

Second instance for R17: `$env:API_PORT=8002; $env:INSTANCE_ID="api-2"; python -m backend.api`.
"""
from __future__ import annotations

import uvicorn

from backend.adapters.config.env import load_settings
from backend.api.wiring import ROOT


def main() -> None:
    settings = load_settings(ROOT)
    uvicorn.run("backend.api.main:app", host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
