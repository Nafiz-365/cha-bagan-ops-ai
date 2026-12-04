"""Persistence codec and opt-in PostgreSQL AuditStore integration checks."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.adapters.config.env import EnvError, load_settings
from backend.adapters.storage.codec import dumps, loads
from backend.adapters.storage.memory_store import MemoryAuditStore
from backend.adapters.storage.postgres_store import PostgresAuditStore
from backend.adapters.reasoning.rules_adapter import RulesReasoning
from backend.api.wiring import build
from backend.core.domain.enums import EventType, FailureMode, Severity, Status
from backend.core.domain.models import HistoryEvent
from backend.core.domain.state_machine import Closure, Incident, Verification
from backend.core.engines.attribution import Attribution, EvidenceItem, RuledOut
from backend.core.engines.blast_radius import Amplification, BlastRadius, RouteImpact
from backend.core.engines.slo import Budget, Indicator, Ratio, WindowBurn
from backend.core.services.incident_service import ReasoningRecord

ROOT = Path(__file__).resolve().parents[2]
TEST_DATABASE_URL = os.environ.get("POSTGRES_TEST_DATABASE_URL", "").strip()
BST = timezone(timedelta(hours=6))


def _incident(incident_id: str = "INC-TEST-001") -> Incident:
    start = datetime(2026, 12, 3, 2, 0, tzinfo=BST)
    end = datetime(2026, 12, 3, 2, 5, tzinfo=BST)
    ratio = Ratio(3, 100, 0.03, 0.97, 30.0)
    incident = Incident(incident_id, "corrected/A", "payments-api", "test incident", start,
                        severity=Severity.SEV1)
    incident.indicator = Indicator(
        service="payments-api", measured_at="gateway-edge", objective=0.999,
        window_start=start, window_end=end, requests_path=None, metrics_path=None, paths_agree=None,
        primary=ratio, single_window=WindowBurn("5m", 30.0, 1.0, 30.0, 30.0), tiers=(),
        history_assumption="sustained",
        budget=Budget(30, 0.999, 1.0, 2_592_000, 2_592, 3, 0.001, 0.999),
        shed_rate=0.0, canary=None, page_threshold=14.4, notes=("test",),
    )
    incident.attribution = Attribution(
        decision="ATTRIBUTED", failure_mode=FailureMode.POOL_OVERFLOW, response_flags="UO",
        reporter="destination", upstream="ledger-service", narrative="pool overflow",
        confidence="strong", object_kind="DestinationRule", object_name="ledger-service",
        field="maxConnections", previous_value="200", current_value="20", change_event="abc123",
        evidence=(EvidenceItem("MET-A1", "metric", "mechanism", "overflow counter"),),
        ruled_out=(RuledOut("fx-rates-cache", "off-edge object"),),
    )
    incident.blast_radius = BlastRadius(
        scope="route", services=("gateway-edge", "payments-api"),
        routes=(RouteImpact("/v1/payments", 100, 3, 0.03),), pods=(),
        user_visible_requests=100, user_visible_errors=3, user_visible_error_rate=0.03,
        internal_errors=3, internal_total=100, internal_error_rate=0.03,
        amplification=Amplification(100, 0, 3, 3, 0.03, 1.0, 1.0, {"counter": 100.0}, {}),
    )
    incident.reasoning = ReasoningRecord("rules", True, False, "pool overflow", ("MET-A1",))
    incident.verification = Verification("operator", end, True, True)
    incident.closure = Closure("operator", end, "rollback", 0.001)
    incident.transition(Status.ATTRIBUTING)
    incident.transition(Status.ATTRIBUTED)
    return incident


def test_codec_round_trips_typed_incident_and_utc_timestamps():
    original = _incident()

    restored = loads(dumps(original))

    assert restored == original
    assert restored.status is Status.ATTRIBUTED
    assert restored.created_at.utcoffset() == timedelta(0)
    assert restored.indicator.primary == original.indicator.primary


def test_codec_rejects_unregistered_types():
    with pytest.raises(TypeError, match="unsupported persisted value"):
        dumps(Path("not-serializable"))

    with pytest.raises(ValueError, match="unknown persisted dataclass"):
        loads('{"$type":"dataclass","name":"os.system","fields":{}}')


def test_memory_settings_do_not_require_database_url(monkeypatch):
    monkeypatch.setenv("AUDIT_STORE", "memory")
    monkeypatch.setenv("DATABASE_URL", "")

    settings = load_settings(ROOT)

    assert settings.audit_store == "memory"
    assert settings.database_url is None


def test_postgres_settings_require_database_url(monkeypatch):
    monkeypatch.setenv("AUDIT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "")

    with pytest.raises(EnvError, match="DATABASE_URL is not set"):
        load_settings(ROOT)


@pytest.mark.parametrize("name", ["DATABASE_POOL_MAX", "DATABASE_CONNECT_TIMEOUT_SECONDS"])
def test_postgres_settings_require_pool_values(monkeypatch, name):
    monkeypatch.setenv("AUDIT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://db.invalid/example")
    monkeypatch.setenv(name, "")
    with pytest.raises(EnvError, match=f"{name} is not set"):
        load_settings(ROOT)

    monkeypatch.setenv(name, "0")
    with pytest.raises(EnvError, match=f"{name}=0 must be at least 1"):
        load_settings(ROOT)


def test_memory_settings_ignore_pool_values(monkeypatch):
    monkeypatch.setenv("AUDIT_STORE", "memory")
    monkeypatch.setenv("DATABASE_POOL_MAX", "")
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "")

    settings = load_settings(ROOT)

    assert settings.database_pool_max is None
    assert settings.database_connect_timeout_seconds is None


def test_wiring_selects_memory_or_postgres_without_connecting(monkeypatch):
    monkeypatch.setenv("AUDIT_STORE", "memory")
    monkeypatch.setenv("DATABASE_URL", "")
    memory = build(reasoning=RulesReasoning())
    assert isinstance(memory.store, MemoryAuditStore)

    monkeypatch.setenv("AUDIT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://db.invalid/example")
    postgres = build(reasoning=RulesReasoning())
    assert isinstance(postgres.store, PostgresAuditStore)


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="set POSTGRES_TEST_DATABASE_URL for PostgreSQL integration checks")
def test_postgres_store_persists_incidents_and_ordered_history():
    first_store = PostgresAuditStore(TEST_DATABASE_URL, pool_max=2, connect_timeout_seconds=5)
    incident_id = first_store.next_incident_id()
    incident = _incident(incident_id)
    first_store.save_incident(incident)

    event_time = datetime(2026, 12, 3, 2, 5, tzinfo=BST)
    event_ids = [uuid.uuid4().hex, uuid.uuid4().hex]
    for event_id, note in zip(event_ids, ("first", "second")):
        first_store.append_event(HistoryEvent(
            id=event_id, entity_id=incident_id, event_type=EventType.STATUS_CHANGED,
            actor="operator", timestamp=event_time, note=note, data={"step": note},
        ))

    first_store.close()

    second_store = PostgresAuditStore(TEST_DATABASE_URL, pool_max=2, connect_timeout_seconds=5)
    restored = second_store.get_incident(incident_id)
    history = second_store.history(incident_id)
    second_store.close()

    assert restored == incident
    assert [event.id for event in history] == event_ids
    assert [event.note for event in history] == ["first", "second"]
    assert all(event.timestamp.utcoffset() == timedelta(0) for event in history)
