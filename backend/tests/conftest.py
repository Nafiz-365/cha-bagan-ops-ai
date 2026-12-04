"""Tests read settings from .env.example, not a developer's .env, so results do not depend on local secrets."""
from __future__ import annotations

from pathlib import Path

from backend.adapters.config.settings import load_env

load_env(Path(__file__).resolve().parents[2] / ".env.example")
