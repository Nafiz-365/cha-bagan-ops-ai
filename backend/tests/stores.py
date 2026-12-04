"""Test-only AuditStore that behaves like the PostgreSQL adapter without a database.

Every incident and event passes through the persistence codec on write and read, as with PostgreSQL. Any value the
codec cannot persist therefore fails here too. A type that only shows up in postgres mode is caught by the
ordinary test suite.
"""
from __future__ import annotations

import threading
from typing import Sequence

from backend.adapters.storage import codec
from backend.core.domain.models import HistoryEvent
from backend.core.domain.state_machine import Incident


class CodecRoundTripStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._incidents: dict[str, str] = {}
        self._events: list[str] = []
        self._sequence = 0

    def next_incident_id(self) -> str:
        with self._lock:
            self._sequence += 1
            return f"INC-{self._sequence:03d}"

    def save_incident(self, incident: Incident) -> None:
        payload = codec.dumps(incident)
        with self._lock:
            self._incidents[incident.id] = payload

    def get_incident(self, incident_id: str) -> Incident | None:
        with self._lock:
            payload = self._incidents.get(incident_id)
        return codec.loads(payload) if payload is not None else None

    def list_incidents(self) -> Sequence[Incident]:
        with self._lock:
            payloads = list(self._incidents.values())
        return [codec.loads(p) for p in payloads]

    def append_event(self, event: HistoryEvent) -> None:
        payload = codec.dumps(event)
        with self._lock:
            self._events.append(payload)

    def history(self, entity_id: str) -> Sequence[HistoryEvent]:
        with self._lock:
            payloads = list(self._events)
        events = [codec.loads(p) for p in payloads]
        return [e for e in events if e.entity_id == entity_id]

    def ping(self) -> bool:
        return True
