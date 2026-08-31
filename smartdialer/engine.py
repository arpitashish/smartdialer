from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from .models import (
    Agent, AgentState, Borrower, Call, CallState, Campaign, ProviderEvent,
    lease_deadline, lease_expired, transition_agent, transition_call, utcnow,
)


class Repository:
    """Small authoritative store. A single lock models one DB transaction boundary."""
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.agents: dict[str, Agent] = {}
        self.borrowers: dict[str, Borrower] = {}
        self.calls: dict[str, Call] = {}
        self.campaigns: dict[str, Campaign] = {}

    def add_agent(self, agent: Agent) -> None:
        with self.lock: self.agents[agent.id] = agent

    def add_borrower(self, borrower: Borrower) -> None:
        with self.lock: self.borrowers[borrower.id] = borrower

    def add_campaign(self, campaign: Campaign) -> None:
        with self.lock: self.campaigns[campaign.id] = campaign

    def available_agents(self, campaign_id: str) -> list[Agent]:
        with self.lock:
            return [a for a in self.agents.values() if a.state == AgentState.AVAILABLE]

    def active_calls(self, campaign_id: str) -> list[Call]:
        active = {CallState.RESERVED, CallState.INITIATED, CallState.RINGING, CallState.ANSWERED, CallState.CONNECTED}
        with self.lock:
            return [c for c in self.calls.values() if c.campaign_id == campaign_id and c.state in active]

    def recover_expired(self, now: datetime | None = None) -> int:
        now = now or utcnow(); recovered = 0
        with self.lock:
            for agent in self.agents.values():
                if agent.state == AgentState.RESERVED and lease_expired(agent.lease_until, now):
                    transition_agent(agent, AgentState.AVAILABLE); agent.lease_id = agent.lease_until = None; recovered += 1
            for borrower in self.borrowers.values():
                if borrower.reserved_by and lease_expired(borrower.reserved_until, now):
                    borrower.reserved_by = borrower.reserved_until = None; recovered += 1
            for call in self.calls.values():
                if call.state == CallState.RESERVED and lease_expired(call.lease_until, now):
                    if call.agent_id in self.agents and self.agents[call.agent_id].state in {AgentState.RESERVED, AgentState.DIALING}:
                        transition_agent(self.agents[call.agent_id], AgentState.AVAILABLE)
                        self.agents[call.agent_id].lease_id = self.agents[call.agent_id].lease_until = None
                    if call.borrower_id in self.borrowers:
                        b = self.borrowers[call.borrower_id]; b.reserved_by = b.reserved_until = None
                    transition_call(call, CallState.CANCELLED); recovered += 1
        return recovered


@dataclass(frozen=True)
class PacingInput:
    available_agents: int
    connected_calls: int
    ringing_calls: int
    answer_rate: float
    avg_talk_seconds: float
    setup_seconds: float
    provider_health: float
    target_utilization: float = 0.85
    max_concurrent: int = 100


class PredictivePacing:
    def recommend(self, x: PacingInput) -> int:
        if x.available_agents <= 0 or x.provider_health < 0.25: return 0
        demand_per_call = max(0.05, min(1.0, x.answer_rate)) * max(1.0, x.avg_talk_seconds) / max(1.0, x.avg_talk_seconds + x.setup_seconds)
        desired = int(x.available_agents * x.target_utilization / max(0.05, demand_per_call))
        headroom = max(0, int(x.available_agents * 0.10))
        raw = max(0, desired - x.ringing_calls - headroom)
        health_cap = int(x.max_concurrent * max(0.0, min(1.0, x.provider_health)))
        return max(0, min(raw, x.available_agents, x.max_concurrent - x.connected_calls - x.ringing_calls, health_cap))


@dataclass(frozen=True)
class SafetyDecision:
    requested: int
    approved: int
    reason: str


class SafetyController:
    def decide(self, requested: int, *, available_agents: int, active_calls: int,
                ringing_calls: int, campaign: Campaign, provider_health: float) -> SafetyDecision:
        if campaign.paused: return SafetyDecision(requested, 0, "campaign_paused")
        if provider_health < 0.50: return SafetyDecision(requested, 0, "provider_unhealthy")
        capacity = max(0, campaign.max_concurrent - active_calls)
        approved = max(0, min(requested, available_agents, capacity))
        reason = "approved" if approved == requested else "reduced_to_hard_capacity"
        return SafetyDecision(requested, approved, reason)


class TelecomProvider:
    id = "base"
    def initiate_call(self, call: Call) -> str: raise NotImplementedError
    def cancel_call(self, provider_call_id: str) -> None: pass
    def health(self) -> float: return 1.0


class Dialer:
    def __init__(self, repo: Repository, provider: TelecomProvider, lease_seconds: int = 30) -> None:
        self.repo, self.provider, self.lease_seconds = repo, provider, lease_seconds

    def allocate_one(self, campaign_id: str) -> Call | None:
        with self.repo.lock:
            campaign = self.repo.campaigns[campaign_id]
            agent = next((a for a in self.repo.agents.values() if a.state == AgentState.AVAILABLE), None)
            borrower = next((b for b in self.repo.borrowers.values() if not b.reserved_by), None)
            if not agent or not borrower or len(self.repo.active_calls(campaign_id)) >= campaign.max_concurrent: return None
            lease = str(uuid.uuid4()); agent.lease_id, agent.lease_until = lease, lease_deadline(self.lease_seconds); transition_agent(agent, AgentState.RESERVED)
            borrower.reserved_by, borrower.reserved_until = lease, lease_deadline(self.lease_seconds); borrower.attempts += 1
            call = Call(str(uuid.uuid4()), agent.id, borrower.id, campaign_id, self.provider.id, lease_id=lease, lease_until=lease_deadline(self.lease_seconds))
            self.repo.calls[call.id] = call
            transition_call(call, CallState.RESERVED); transition_call(call, CallState.INITIATED); transition_agent(agent, AgentState.DIALING)
        try:
            provider_id = self.provider.initiate_call(call)
        except Exception:
            with self.repo.lock:
                transition_call(call, CallState.FAILED); transition_agent(agent, AgentState.AVAILABLE); agent.lease_id = agent.lease_until = None; borrower.reserved_by = borrower.reserved_until = None
            return call
        with self.repo.lock:
            call.provider_call_id = provider_id
        return call

    def dial(self, campaign_id: str, count: int) -> list[Call]:
        result = []
        for _ in range(count):
            call = self.allocate_one(campaign_id)
            if call is None: break
            result.append(call)
        return result


class EventProcessor:
    EVENT_MAP = {"RINGING": CallState.RINGING, "ANSWERED": CallState.ANSWERED, "CONNECTED": CallState.CONNECTED, "COMPLETED": CallState.COMPLETED, "FAILED": CallState.FAILED, "CANCELLED": CallState.CANCELLED}
    def __init__(self, repo: Repository): self.repo = repo

    def apply(self, event: ProviderEvent) -> bool:
        with self.repo.lock:
            call = self.repo.calls[event.call_id]
            if event.event_id in call.processed_event_ids or event.sequence <= call.last_event_sequence: return False
            call.processed_event_ids.add(event.event_id); call.last_event_sequence = event.sequence
            target = self.EVENT_MAP[event.event]
            if target in {CallState.COMPLETED, CallState.FAILED, CallState.CANCELLED}:
                if call.state not in {CallState.COMPLETED, CallState.FAILED, CallState.CANCELLED}: call.state = target
                self._release(call)
            elif target != call.state and target in __import__('smartdialer.models', fromlist=['CALL_TRANSITIONS']).CALL_TRANSITIONS[call.state]:
                transition_call(call, target)
            return True

    def _release(self, call: Call) -> None:
        agent = self.repo.agents[call.agent_id]; borrower = self.repo.borrowers[call.borrower_id]
        if agent.state in {AgentState.DIALING, AgentState.CONNECTED}:
            transition_agent(agent, AgentState.AVAILABLE)
        agent.lease_id = agent.lease_until = None; borrower.reserved_by = borrower.reserved_until = None
