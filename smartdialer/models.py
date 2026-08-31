from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentState(str, Enum):
    OFFLINE = "OFFLINE"
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    DIALING = "DIALING"
    CONNECTED = "CONNECTED"
    WRAP_UP = "WRAP_UP"
    PAUSED = "PAUSED"


class CallState(str, Enum):
    QUEUED = "QUEUED"
    RESERVED = "RESERVED"
    INITIATED = "INITIATED"
    RINGING = "RINGING"
    ANSWERED = "ANSWERED"
    CONNECTED = "CONNECTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


AGENT_TRANSITIONS: dict[AgentState, set[AgentState]] = {
    AgentState.OFFLINE: {AgentState.AVAILABLE, AgentState.PAUSED},
    AgentState.AVAILABLE: {AgentState.RESERVED, AgentState.OFFLINE, AgentState.PAUSED},
    AgentState.RESERVED: {AgentState.DIALING, AgentState.AVAILABLE, AgentState.OFFLINE},
    AgentState.DIALING: {AgentState.CONNECTED, AgentState.AVAILABLE, AgentState.OFFLINE},
    AgentState.CONNECTED: {AgentState.WRAP_UP, AgentState.OFFLINE},
    AgentState.WRAP_UP: {AgentState.AVAILABLE, AgentState.PAUSED, AgentState.OFFLINE},
    AgentState.PAUSED: {AgentState.AVAILABLE, AgentState.OFFLINE},
}

CALL_TRANSITIONS: dict[CallState, set[CallState]] = {
    CallState.QUEUED: {CallState.RESERVED, CallState.CANCELLED},
    CallState.RESERVED: {CallState.INITIATED, CallState.CANCELLED, CallState.FAILED},
    CallState.INITIATED: {CallState.RINGING, CallState.ANSWERED, CallState.CONNECTED, CallState.FAILED, CallState.CANCELLED},
    CallState.RINGING: {CallState.ANSWERED, CallState.CONNECTED, CallState.COMPLETED, CallState.FAILED, CallState.CANCELLED},
    CallState.ANSWERED: {CallState.CONNECTED, CallState.COMPLETED, CallState.FAILED},
    CallState.CONNECTED: {CallState.COMPLETED, CallState.FAILED},
    CallState.COMPLETED: set(),
    CallState.FAILED: set(),
    CallState.CANCELLED: set(),
}


@dataclass
class Agent:
    id: str
    state: AgentState = AgentState.OFFLINE
    version: int = 0
    lease_id: str | None = None
    lease_until: datetime | None = None


@dataclass
class Borrower:
    id: str
    phone: str
    reserved_by: str | None = None
    reserved_until: datetime | None = None
    attempts: int = 0


@dataclass
class Call:
    id: str
    agent_id: str
    borrower_id: str
    campaign_id: str
    provider_id: str
    state: CallState = CallState.QUEUED
    lease_id: str | None = None
    lease_until: datetime | None = None
    provider_call_id: str | None = None
    last_event_sequence: int = -1
    processed_event_ids: set[str] = field(default_factory=set)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Campaign:
    id: str
    max_concurrent: int = 100
    paused: bool = False
    provider_id: str = "A"
    target_utilization: float = 0.85


@dataclass(frozen=True)
class ProviderEvent:
    event_id: str
    call_id: str
    event: str
    sequence: int
    occurred_at: datetime = field(default_factory=utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)


def transition_agent(agent: Agent, new_state: AgentState) -> None:
    if new_state not in AGENT_TRANSITIONS[agent.state]:
        raise ValueError(f"invalid agent transition {agent.state} -> {new_state}")
    agent.state = new_state
    agent.version += 1


def transition_call(call: Call, new_state: CallState) -> None:
    if new_state not in CALL_TRANSITIONS[call.state]:
        raise ValueError(f"invalid call transition {call.state} -> {new_state}")
    call.state = new_state


def lease_expired(until: datetime | None, now: datetime | None = None) -> bool:
    return until is not None and until <= (now or utcnow())


def lease_deadline(seconds: int) -> datetime:
    return utcnow() + timedelta(seconds=seconds)
