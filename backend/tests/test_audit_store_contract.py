"""One behaviour spec for every AuditStore adapter: memory, codec round-trip and (opt-in) PostgreSQL.

The PostgreSQL cases run only when POSTGRES_TEST_DATABASE_URL is set in the process environment. Point it at a
disposable database: these tests write rows that are never deleted (audit events are append-only).
"""
from __future__ import annotations

import os
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend.adapters.storage.memory_store import MemoryAuditStore
from backend.adapters.storage.postgres_store import PostgresAuditStore
from backend.core.domain.enums import EventType, Severity, Status
from backend.core.domain.models import HistoryEvent
from backend.core.domain.state_machine import Incident
from backend.tests.stores import CodecRoundTripStore

TEST_DATABASE_URL = os.environ.get("POSTGRES_TEST_DATABASE_URL", "").strip()
BST = timezone(timedelta(hours=6))
needs_postgres = pytest.mark.skipif(not TEST_DATABASE_URL,
                                    reason="set POSTGRES_TEST_DATABASE_URL for PostgreSQL integration checks")


def _postgres() -> PostgresAuditStore:
    return PostgresAuditStore(TEST_DATABASE_URL, pool_max=2, connect_timeout_seconds=5)


@pytest.fixture(params=[
    "memory",
    "codec-roundtrip",
    pytest.param("postgres", marks=needs_postgres),
])
def store(request):
    if request.param == "memory":
        yield MemoryAuditStore()
    elif request.param == "codec-roundtrip":
        yield CodecRoundTripStore()
    else:
        pg = _postgres()
        yield pg
        pg.close()


def _incident(store, summary: str = "contract incident") -> Incident:
    at = datetime(2026, 12, 3, 2, 0, tzinfo=BST)
    return Incident(store.next_incident_id(), "corrected/A", "payments-api", summary, at, severity=Severity.SEV2)


def _event(entity_id: str, note: str) -> HistoryEvent:
    return HistoryEvent(uuid.uuid4().hex, entity_id, EventType.STATUS_CHANGED, "operator",
                        datetime(2026, 12, 3, 2, 5, tzinfo=BST), note, {"note": note, "items": [1, 2]})


def test_incident_ids_are_unique_and_formatted(store):
    ids = [store.next_incident_id() for _ in range(3)]
    assert len(set(ids)) == 3
    assert all(i.startswith("INC-") and i[4:].isdigit() and len(i) >= 7 for i in ids)


def test_save_then_get_returns_equal_incident(store):
    incident = _incident(store)
    store.save_incident(incident)
    assert store.get_incident(incident.id) == incident


def test_get_unknown_incident_returns_none(store):
    assert store.get_incident(f"INC-MISSING-{uuid.uuid4().hex}") is None


def test_save_overwrites_existing_incident(store):
    incident = _incident(store)
    store.save_incident(incident)
    incident.transition(Status.ATTRIBUTING)
    store.save_incident(incident)
    restored = store.get_incident(incident.id)
    assert restored.status is Status.ATTRIBUTING
    assert sum(1 for i in store.list_incidents() if i.id == incident.id) == 1


def test_list_incidents_keeps_insertion_order(store):
    first, second = _incident(store, "first"), _incident(store, "second")
    store.save_incident(first)
    store.save_incident(second)
    store.save_incident(first)  # an update must not move it to the end
    ids = [i.id for i in store.list_incidents() if i.id in (first.id, second.id)]
    assert ids == [first.id, second.id]


def test_returned_incident_does_not_alias_stored_state(store):
    incident = _incident(store)
    store.save_incident(incident)
    loaded = store.get_incident(incident.id)
    loaded.transition(Status.ATTRIBUTING)
    assert store.get_incident(incident.id).status is Status.DETECTED


def test_history_is_per_entity_in_append_order_with_utc_timestamps(store):
    entity, other = f"ENT-{uuid.uuid4().hex}", f"ENT-{uuid.uuid4().hex}"
    events = [_event(entity, "one"), _event(other, "noise"), _event(entity, "two"), _event(entity, "three")]
    for e in events:
        store.append_event(e)
    history = list(store.history(entity))
    assert [e.note for e in history] == ["one", "two", "three"]
    assert [e.id for e in history] == [events[0].id, events[2].id, events[3].id]
    assert history[0].data == {"note": "one", "items": [1, 2]}
    assert all(e.timestamp == datetime(2026, 12, 2, 20, 5, tzinfo=timezone.utc) for e in history)
    assert list(store.history(f"ENT-{uuid.uuid4().hex}")) == []


def test_ping(store):
    assert store.ping() is True


# ---------------------------------------------------------------------------------------------- PostgreSQL only


@needs_postgres
def test_postgres_audit_events_are_append_only():
    import psycopg

    store = _postgres()
    entity = f"ENT-{uuid.uuid4().hex}"
    store.append_event(_event(entity, "immutable"))
    store.close()
    with psycopg.connect(TEST_DATABASE_URL) as connection:
        with pytest.raises(psycopg.Error, match="append-only"):
            connection.execute("UPDATE cha_bagan_audit_events SET note = 'x' WHERE entity_id = %s", (entity,))
        connection.rollback()
        with pytest.raises(psycopg.Error, match="append-only"):
            connection.execute("DELETE FROM cha_bagan_audit_events WHERE entity_id = %s", (entity,))
        connection.rollback()
    assert [e.note for e in _postgres().history(entity)] == ["immutable"]


@needs_postgres
def test_postgres_concurrent_schema_bootstrap():
    stores = [_postgres() for _ in range(4)]
    errors: list[BaseException] = []

    def boot(s: PostgresAuditStore) -> None:
        try:
            assert s.ping()
        except BaseException as exc:  # collected and asserted below
            errors.append(exc)

    threads = [threading.Thread(target=boot, args=(s,)) for s in stores]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for s in stores:
        s.close()
    assert errors == []


def test_postgres_ping_is_false_for_unreachable_database():
    pytest.importorskip("psycopg_pool")
    store = PostgresAuditStore("postgresql://user:pass@db.invalid:5432/none", pool_max=1, connect_timeout_seconds=1)
    try:
        assert store.ping() is False
    finally:
        store.close()
