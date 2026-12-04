"""Every environment setting the backend reads, in one place. `.env` is the only source of values.

No fallback values live in code: a missing or invalid variable stops startup with a message naming it.
Real environment variables win over `.env` (see settings.load_env), so a second instance can override
API_PORT and INSTANCE_ID on its command line.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from backend.adapters.config.settings import load_env

REASONING_ADAPTERS: tuple[str, ...] = ("rules", "llm", "fault")
AI_PROVIDERS: tuple[str, ...] = ("gemini", "groq", "openrouter")
FIXTURE_READINGS: tuple[str, ...] = ("corrected", "part1")
REFERENCE_TIMES: tuple[str, ...] = ("decision_time", "wall")
AUDIT_STORES: tuple[str, ...] = ("memory", "postgres")


class EnvError(ValueError):
    """A required variable is missing or has a value outside its allowed set."""


def require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise EnvError(f"{name} is not set in .env (see .env.example)")
    return value


def optional(name: str) -> str:
    """For variables where empty is a meaningful value (API keys, FAULT_ID)."""
    return os.environ.get(name, "").strip()


def choice(name: str, allowed: Sequence[str]) -> str:
    value = require(name).lower()
    if value not in allowed:
        raise EnvError(f"{name}={value!r} is invalid; use one of: {' | '.join(allowed)}")
    return value


def require_int(name: str) -> int:
    value = require(name)
    try:
        return int(value)
    except ValueError:
        raise EnvError(f"{name}={value!r} must be an integer") from None


def require_positive_int(name: str) -> int:
    value = require_int(name)
    if value < 1:
        raise EnvError(f"{name}={value!r} must be at least 1")
    return value


def require_path(name: str, root: Path) -> Path:
    path = Path(require(name))
    path = path if path.is_absolute() else root / path
    if not path.exists():
        raise EnvError(f"{name}={str(path)!r} does not exist")
    return path


def require_list(name: str) -> tuple[str, ...]:
    items = tuple(part.strip() for part in require(name).split(",") if part.strip())
    if not items:
        raise EnvError(f"{name} must list at least one value (comma-separated)")
    return items


@dataclass(frozen=True)
class LlmEnv:
    provider: str
    api_key: str
    model: str
    url: str


@dataclass(frozen=True)
class Settings:
    audit_store: str
    database_url: str | None
    database_pool_max: int | None  # only when audit_store == "postgres"
    database_connect_timeout_seconds: int | None  # only when audit_store == "postgres"
    reasoning_adapter: str
    fault_id: str
    llm: LlmEnv | None  # only when reasoning_adapter == "llm"
    fixture_reading: str
    safety_reference_time: str
    fixtures_dir: Path
    slo_config: Path
    agent_config: Path
    faults_file: Path
    instance_id: str
    cors_origins: tuple[str, ...]
    api_host: str
    api_port: int


def _llm() -> LlmEnv:
    provider = choice("AI_PROVIDER", AI_PROVIDERS)
    prefix = provider.upper()
    return LlmEnv(
        provider=provider,
        api_key=optional(f"{prefix}_API_KEY") or optional("AI_API_KEY"),
        model=require(f"{prefix}_MODEL"),
        url=require(f"{prefix}_URL"),
    )


def load_settings(root: Path) -> Settings:
    load_env(root / ".env")
    adapter = choice("REASONING_ADAPTER", REASONING_ADAPTERS)
    audit_store = choice("AUDIT_STORE", AUDIT_STORES)
    postgres = audit_store == "postgres"
    return Settings(
        audit_store=audit_store,
        database_url=require("DATABASE_URL") if postgres else None,
        database_pool_max=require_positive_int("DATABASE_POOL_MAX") if postgres else None,
        database_connect_timeout_seconds=require_positive_int("DATABASE_CONNECT_TIMEOUT_SECONDS") if postgres else None,
        reasoning_adapter=adapter,
        fault_id=optional("FAULT_ID"),
        llm=_llm() if adapter == "llm" else None,
        fixture_reading=choice("FIXTURE_READING", FIXTURE_READINGS),
        safety_reference_time=choice("SAFETY_REFERENCE_TIME", REFERENCE_TIMES),
        fixtures_dir=require_path("FIXTURES_DIR", root),
        slo_config=require_path("SLO_CONFIG", root),
        agent_config=require_path("AGENT_CONFIG", root),
        faults_file=require_path("FAULTS_FILE", root),
        instance_id=require("INSTANCE_ID"),
        cors_origins=require_list("CORS_ORIGINS"),
        api_host=require("API_HOST"),
        api_port=require_int("API_PORT"),
    )
