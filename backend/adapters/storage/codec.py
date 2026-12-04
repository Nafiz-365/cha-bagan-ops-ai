"""Safe, typed JSON encoding for persisted incident snapshots."""
from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from backend.core.domain.enums import AutonomyLevel, EventType, FailureMode, Severity, Status
from backend.core.domain.models import HistoryEvent, to_utc
from backend.core.domain.state_machine import Closure, Incident, Verification
from backend.core.engines.attribution import Attribution, CoChange, EvidenceItem, RuledOut
from backend.core.engines.blast_radius import Amplification, BlastRadius, RouteImpact
from backend.core.engines.slo import Budget, ExclusionEffect, Indicator, PathResult, Ratio, TierResult, WindowBurn
from backend.core.services.incident_service import ReasoningRecord

_DATACLASSES = (
    Amplification, Attribution, BlastRadius, Budget, Closure, CoChange, EvidenceItem, ExclusionEffect,
    HistoryEvent, Incident, Indicator, PathResult, Ratio, ReasoningRecord, RouteImpact, RuledOut, TierResult,
    Verification, WindowBurn,
)
_ENUMS = (AutonomyLevel, EventType, FailureMode, Severity, Status)
_DATACLASS_BY_NAME = {f"{cls.__module__}.{cls.__qualname__}": cls for cls in _DATACLASSES}
_ENUM_BY_NAME = {f"{cls.__module__}.{cls.__qualname__}": cls for cls in _ENUMS}


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"$type": "datetime", "value": to_utc(value).isoformat()}
    if isinstance(value, Enum):
        name = f"{type(value).__module__}.{type(value).__qualname__}"
        if name not in _ENUM_BY_NAME:
            raise TypeError(f"unsupported persisted enum: {name}")
        return {"$type": "enum", "name": name, "value": value.value}
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        name = f"{type(value).__module__}.{type(value).__qualname__}"
        if name not in _DATACLASS_BY_NAME:
            raise TypeError(f"unsupported persisted dataclass: {name}")
        return {
            "$type": "dataclass",
            "name": name,
            "fields": {item.name: _encode(getattr(value, item.name)) for item in fields(value)},
        }
    if isinstance(value, dict):
        return {"$type": "dict", "items": [[_encode(key), _encode(item)] for key, item in value.items()]}
    if isinstance(value, tuple):
        return {"$type": "tuple", "items": [_encode(item) for item in value]}
    if isinstance(value, list):
        return {"$type": "list", "items": [_encode(item) for item in value]}
    if isinstance(value, frozenset):
        return {"$type": "frozenset", "items": [_encode(item) for item in value]}
    if isinstance(value, set):
        return {"$type": "set", "items": [_encode(item) for item in value]}
    raise TypeError(f"unsupported persisted value: {type(value).__name__}")


def _decode(value: Any) -> Any:
    if not isinstance(value, dict) or "$type" not in value:
        if isinstance(value, list):
            return [_decode(item) for item in value]
        if isinstance(value, dict):
            return {key: _decode(item) for key, item in value.items()}
        return value

    kind = value["$type"]
    if kind == "datetime":
        return to_utc(value["value"])
    if kind == "enum":
        enum_type = _ENUM_BY_NAME.get(value["name"])
        if enum_type is None:
            raise ValueError("unknown persisted enum type")
        return enum_type(value["value"])
    if kind == "dataclass":
        cls = _DATACLASS_BY_NAME.get(value["name"])
        if cls is None:
            raise ValueError("unknown persisted dataclass type")
        decoded = {key: _decode(item) for key, item in value["fields"].items()}
        allowed = {item.name for item in fields(cls)}
        if not set(decoded) <= allowed:
            raise ValueError("persisted dataclass contains unknown fields")
        if cls is Incident:
            status = decoded.pop("_status", Status.DETECTED)
            incident = Incident(**decoded)
            incident._status = status
            return incident
        return cls(**decoded)
    if kind == "dict":
        return {_decode(key): _decode(item) for key, item in value["items"]}
    if kind == "tuple":
        return tuple(_decode(item) for item in value["items"])
    if kind == "list":
        return [_decode(item) for item in value["items"]]
    if kind == "set":
        return set(_decode(item) for item in value["items"])
    if kind == "frozenset":
        return frozenset(_decode(item) for item in value["items"])
    raise ValueError("unknown persisted value type")


def dumps(value: Any) -> str:
    return json.dumps(_encode(value), separators=(",", ":"), allow_nan=False)


def loads(value: str | dict[str, Any]) -> Any:
    decoded = _decode(json.loads(value) if isinstance(value, str) else value)
    return decoded
