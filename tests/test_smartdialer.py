from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from smartdialer.engine import Repository, Dialer, EventProcessor, PredictivePacing, PacingInput, SafetyController
from smartdialer.models import Agent, AgentState, Borrower, CallState, Campaign, ProviderEvent, utcnow
from smartdialer.providers import FastReliableProvider, SlowNoisyProvider


def setup(n=2, provider=None):
    repo = Repository(); repo.add_campaign(Campaign("c", max_concurrent=n, provider_id=(provider.id if provider else "A")))
    for i in range(n): repo.add_agent(Agent(f"a{i}", AgentState.AVAILABLE))
    for i in range(n * 2): repo.add_borrower(Borrower(f"b{i}", f"+1{i}"))
    return repo, Dialer(repo, provider or FastReliableProvider(failure_rate=0))


def test_progressive_never_exceeds_available_agents():
    repo, dialer = setup(2); assert len(dialer.dial("c", 20)) == 2


def test_two_workers_cannot_reserve_same_agent_or_borrower():
    repo, dialer = setup(1)
    with ThreadPoolExecutor(max_workers=2) as pool: calls = list(pool.map(lambda _: dialer.allocate_one("c"), range(2)))
    assert sum(c is not None for c in calls) == 1
    assert len({c.agent_id for c in calls if c}) == 1


def test_duplicate_event_is_harmless():
    repo, dialer = setup(1); call = dialer.allocate_one("c"); ep = EventProcessor(repo)
    e = ProviderEvent("e1", call.id, "RINGING", 1); assert ep.apply(e); assert not ep.apply(e)
    assert repo.calls[call.id].state == CallState.RINGING


def test_out_of_order_event_is_harmless():
    repo, dialer = setup(1); call = dialer.allocate_one("c"); ep = EventProcessor(repo)
    assert ep.apply(ProviderEvent("e2", call.id, "COMPLETED", 2)); assert not ep.apply(ProviderEvent("e1", call.id, "ANSWERED", 1)); assert repo.calls[call.id].state == CallState.COMPLETED


def test_invalid_transition_rejected():
    repo, _ = setup(1)
    try: repo.agents["a0"].state = AgentState.OFFLINE; from smartdialer.models import transition_agent; transition_agent(repo.agents["a0"], AgentState.CONNECTED); assert False
    except ValueError: pass


def test_worker_crash_and_stale_recovery():
    repo, dialer = setup(1); call = dialer.allocate_one("c"); call.state = CallState.RESERVED; call.lease_until = utcnow() - timedelta(seconds=1); repo.agents[call.agent_id].lease_until = call.lease_until; repo.borrowers[call.borrower_id].reserved_until = call.lease_until
    assert repo.recover_expired() >= 2; assert call.state == CallState.CANCELLED; assert repo.agents[call.agent_id].state == AgentState.AVAILABLE


def test_provider_outage_is_conservative_and_failure_releases():
    provider = SlowNoisyProvider(failure_rate=1); repo, dialer = setup(1, provider); call = dialer.allocate_one("c"); assert call.state == CallState.FAILED; assert repo.agents["a0"].state == AgentState.AVAILABLE
    d = SafetyController().decide(10, available_agents=1, active_calls=0, ringing_calls=0, campaign=repo.campaigns["c"], provider_health=provider.health()); assert d.approved == 0


def test_safety_controller_cannot_be_bypassed():
    repo, _ = setup(2); d = SafetyController().decide(999, available_agents=1, active_calls=1, ringing_calls=0, campaign=repo.campaigns["c"], provider_health=1)
    assert d.approved <= 1


def test_pacing_drops_when_answer_rate_drops():
    p = PredictivePacing(); common = dict(available_agents=20, connected_calls=0, ringing_calls=0, avg_talk_seconds=120, setup_seconds=2, provider_health=1, max_concurrent=100)
    assert p.recommend(PacingInput(answer_rate=.70, **common)) >= p.recommend(PacingInput(answer_rate=.10, **common))
