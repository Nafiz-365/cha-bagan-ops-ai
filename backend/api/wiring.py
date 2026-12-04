"""Composition root: choose adapters from .env and config/agent.yaml, and wire the Wave 1 + Wave 2 engines."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend.adapters.config.env import Settings, load_settings
from backend.adapters.config.settings import SloConfigProvider, load_yaml
from backend.adapters.reasoning.fault_adapter import FaultReasoning
from backend.adapters.reasoning.llm_adapter import LlmReasoning, LlmSettings
from backend.adapters.reasoning.rules_adapter import RulesReasoning
from backend.adapters.remediation.git_pr_saga import GitPrSaga
from backend.adapters.remediation.router import ChannelRouter
from backend.adapters.remediation.simulated_cluster import SimulatedCluster
from backend.adapters.storage.memory_store import MemoryAuditStore
from backend.adapters.storage.postgres_store import PostgresAuditStore
from backend.adapters.system.basic import LogNotification, SystemClock
from backend.adapters.telemetry.fixture_adapter import FixtureTelemetry
from backend.core.domain.config import ConfigError
from backend.core.domain.models import to_utc
from backend.core.domain.state_machine import Incident
from backend.core.engines.agent_loop import AgentLoop, AutonomyControl, CoreTools, Corrections
from backend.core.engines.guardrails import AgentPolicy
from backend.core.engines.remediation import RemediationEngine
from backend.core.engines.safety_chain import SafetyPolicy
from backend.core.engines.verification import VerificationEngine
from backend.core.engines.workflow import IncidentWorkflow
from backend.core.ports.driven import AuditStore, Clock, Reasoning
from backend.core.services.incident_service import IncidentService

ROOT = Path(__file__).resolve().parents[2]
_LOG = logging.getLogger("cha_bagan.wiring")


@dataclass
class Container:
    service: IncidentService
    telemetry: FixtureTelemetry
    store: AuditStore
    slo: SloConfigProvider
    reading: str
    reasoning_name: str
    instance: str
    cluster: SimulatedCluster
    saga: GitPrSaga
    remediation: RemediationEngine
    verification: VerificationEngine
    workflow: IncidentWorkflow
    control: AutonomyControl
    corrections: Corrections
    agent: AgentLoop
    settings: Settings


def _reasoning(settings: Settings, agent: dict[str, Any]) -> tuple[str, Reasoning]:
    name = settings.reasoning_adapter
    if name == "rules":
        return name, RulesReasoning()
    if name == "fault":
        return name, FaultReasoning(settings.faults_file, settings.fault_id or None)
    llm = settings.llm
    assert llm is not None  # load_settings fills it whenever REASONING_ADAPTER=llm
    if not llm.api_key:
        _LOG.warning("REASONING_ADAPTER=llm but %s_API_KEY / AI_API_KEY is empty; replies fall back to rules",
                     llm.provider.upper())
    timeout = ((agent.get("reasoning") or {}).get("llm") or {}).get("timeout_seconds")
    if timeout is None:
        raise ConfigError(settings.agent_config.name, "reasoning.llm.timeout_seconds is required for the llm adapter")
    return name, LlmReasoning(LlmSettings(llm.provider, llm.api_key, llm.model, llm.url, float(timeout)),
                              RulesReasoning())


def _audit_store(settings: Settings) -> AuditStore:
    if settings.audit_store == "memory":
        return MemoryAuditStore()
    if (settings.database_url is None or settings.database_pool_max is None
            or settings.database_connect_timeout_seconds is None):
        raise ValueError("DATABASE_URL, DATABASE_POOL_MAX and DATABASE_CONNECT_TIMEOUT_SECONDS are required "
                         "when AUDIT_STORE=postgres")
    return PostgresAuditStore(settings.database_url, pool_max=settings.database_pool_max,
                              connect_timeout_seconds=settings.database_connect_timeout_seconds)


def _reference_time(mode: str, telemetry: FixtureTelemetry, clock: Clock) -> Callable[[Incident], datetime]:
    """Human-recency is judged at the scenario's `context.decision_time` when the fixture declares one (Scenario F:
    "a human just changed it"), otherwise at the wall clock. SAFETY_REFERENCE_TIME=wall forces the wall clock."""

    def reference(incident: Incident) -> datetime:
        if mode != "wall":
            at = (telemetry.scenario(incident.scenario_ref).context or {}).get("decision_time")
            if at:
                return to_utc(str(at))
        return clock.now()

    return reference


def build(*, reasoning: Reasoning | None = None, agent_reasoning: Reasoning | None = None,
          telemetry: FixtureTelemetry | None = None, clock: Clock | None = None,
          store: AuditStore | None = None) -> Container:
    """Keyword overrides exist for tests and demos; production wiring comes from .env and config files.
    `agent_reasoning` lets the bounded agent use a different adapter from the incident narrator (default: same).
    `store` replaces the AUDIT_STORE selection (tests use it to run API flows through a codec round-trip)."""
    settings = load_settings(ROOT)

    def _agent_raw() -> dict[str, Any]:
        """Re-read on every call so edits to the agent config apply without a restart."""
        return load_yaml(settings.agent_config)

    if reasoning is not None:
        name, chosen = type(reasoning).__name__, reasoning
    else:
        name, chosen = _reasoning(settings, _agent_raw())
    telemetry = telemetry or FixtureTelemetry(settings.fixtures_dir)
    clock = clock or SystemClock()
    if store is None:
        store = _audit_store(settings)
    notifier = LogNotification()
    slo = SloConfigProvider(settings.slo_config)
    service = IncidentService(telemetry, telemetry, telemetry, telemetry, chosen, notifier, store, clock, slo)

    def base_policy() -> SafetyPolicy:
        return SafetyPolicy.from_mappings(slo.raw(), _agent_raw())

    control = AutonomyControl(store, clock, base_policy)
    cluster = SimulatedCluster()
    saga = GitPrSaga(cluster)
    remediation = RemediationEngine(store, clock, ChannelRouter(cluster, saga), telemetry, telemetry, notifier,
                                    control.effective_policy, reference_time=_reference_time(settings.safety_reference_time, telemetry, clock))
    saga.bind_safety_check(remediation.safety_check)
    verification = VerificationEngine(store, clock, notifier, control.effective_policy)
    workflow = IncidentWorkflow(store, clock, telemetry, telemetry, telemetry, telemetry, notifier,
                                control.effective_policy)
    corrections = Corrections(store, clock)
    tools = CoreTools(store, clock, telemetry, telemetry, telemetry, telemetry, notifier, remediation)
    agent = AgentLoop(store, clock, agent_reasoning or chosen, tools, control, corrections, lambda: AgentPolicy.from_mapping(_agent_raw()))
    return Container(service, telemetry, store, slo, settings.fixture_reading, name,
                     settings.instance_id, cluster, saga, remediation, verification, workflow, control,
                     corrections, agent, settings)
