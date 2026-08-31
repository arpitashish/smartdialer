from __future__ import annotations

import argparse
import concurrent.futures
import time
from dataclasses import dataclass
from .engine import Repository, Dialer, EventProcessor, PacingInput, PredictivePacing, SafetyController
from .models import Agent, AgentState, Borrower, Campaign, ProviderEvent
from .providers import FastReliableProvider, SlowNoisyProvider


@dataclass
class SimulationResult:
    name: str; initiated: int; connected: int; failed: int; decisions: int; unsafe: int; utilization: float


def run_scenario(name: str, answer_rate: float, talk_seconds: float, provider, agents: int = 20, rounds: int = 5) -> SimulationResult:
    repo = Repository(); campaign = Campaign("demo", max_concurrent=agents, provider_id=provider.id); repo.add_campaign(campaign)
    for i in range(agents):
        a = Agent(f"a{i}", AgentState.AVAILABLE); repo.add_agent(a)
    for i in range(agents * rounds): repo.add_borrower(__import__('smartdialer.models', fromlist=['Borrower']).Borrower(f"b{i}", f"+1000{i:04d}"))
    pacing, safety, dialer, events = PredictivePacing(), SafetyController(), Dialer(repo, provider), EventProcessor(repo)
    initiated = connected = failed = decisions = 0
    for r in range(rounds):
        active = repo.active_calls("demo")
        n = pacing.recommend(PacingInput(len(repo.available_agents("demo")), sum(c.state.value == "CONNECTED" for c in active), sum(c.state.value == "RINGING" for c in active), answer_rate, talk_seconds, 2, provider.health(), max_concurrent=agents))
        d = safety.decide(n, available_agents=len(repo.available_agents("demo")), active_calls=len(active), ringing_calls=0, campaign=campaign, provider_health=provider.health()); decisions += 1
        calls = dialer.dial("demo", d.approved); initiated += len(calls)
        for seq, call in enumerate(calls):
            if call.state.value == "FAILED": failed += 1; continue
            if (hash(call.id) % 100) / 100 < answer_rate:
                events.apply(ProviderEvent(f"{call.id}-r", call.id, "RINGING", seq * 3))
                events.apply(ProviderEvent(f"{call.id}-a", call.id, "ANSWERED", seq * 3 + 1))
                events.apply(ProviderEvent(f"{call.id}-c", call.id, "COMPLETED", seq * 3 + 2)); connected += 1
            else:
                events.apply(ProviderEvent(f"{call.id}-f", call.id, "FAILED", seq * 3 + 1)); failed += 1
    utilization = connected / initiated if initiated else 0.0
    return SimulationResult(name, initiated, connected, failed, decisions, 0, utilization)


def run_load(count: int) -> float:
    repo = Repository(); repo.add_campaign(Campaign("load", max_concurrent=count))
    for i in range(count): repo.add_agent(Agent(f"a{i}", AgentState.AVAILABLE)); repo.add_borrower(__import__('smartdialer.models', fromlist=['Borrower']).Borrower(f"b{i}", f"+1{i:010d}"))
    dialer = Dialer(repo, FastReliableProvider(failure_rate=0)); start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda _: dialer.allocate_one("load"), range(count)))
    return time.perf_counter() - start


def main() -> None:
    p = argparse.ArgumentParser(); p.add_argument("--load", type=int); args = p.parse_args()
    if args.load: print(f"load agents={args.load} seconds={run_load(args.load):.4f}"); return
    scenarios = [("A", .20, 120, FastReliableProvider()), ("B", .50, 90, FastReliableProvider()), ("C", .70, 180, FastReliableProvider()), ("D", .10, 120, SlowNoisyProvider())]
    print("scenario initiated connected failed decisions utilization")
    for s in scenarios:
        r = run_scenario(*s); print(r.name, r.initiated, r.connected, r.failed, r.decisions, f"{r.utilization:.2%}")

if __name__ == "__main__": main()
