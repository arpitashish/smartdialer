# SmartDialer Prototype

SmartDialer is a small, explainable prototype for safety-first outbound calling. It follows the required boundary:

> Campaign → Pacing Engine → Safety Controller → Call Allocator → Provider Adapter → Mock Provider

The predictive component only returns a recommendation. It has no provider reference and cannot place calls. The deterministic Safety Controller independently clamps that recommendation against hard capacity and provider-health rules.

## Design

The prototype uses Python standard-library data structures and a repository lock to model one authoritative database transaction boundary. In production, the same critical sections map naturally to PostgreSQL transactions with `SELECT ... FOR UPDATE`, unique constraints, and lease timestamps. SQLite or PostgreSQL can be introduced without changing the domain interfaces; the assignment’s 4–6 hour timebox favors a dependency-free core that is easy to explain.

The agent and call state machines reject illegal transitions. A worker atomically selects an available agent and unreserved borrower, assigns the same lease token to both, creates a call, and advances the agent to `DIALING`. If provider initiation fails, all resources are released. Because reservation and uniqueness checks happen while holding the repository lock, two workers that observe the same agent cannot both commit a reservation: one wins; the other sees the changed state and allocates nothing.

Provider events are idempotent through an event-ID set and monotonic sequence number. Duplicate or older events return `False`. Terminal events are treated as authoritative if they arrive before intermediate events, then resources are released. Expired leases are reconciled and cancelled, which addresses worker crashes and stale availability.

## Predictive pacing formula

Let `A` be available agents, `r` the conservative answer rate, `T` average talk time, and `s` setup time. Expected agent demand per attempt is approximated as:

`d = max(0.05, r) × T / (T + s)`

The initial recommendation is:

`N = min(A, campaign_capacity − active_calls, provider_health × campaign_capacity, max(0, floor(A × target_utilization / d) − ringing_calls − headroom))`

where headroom is 10% of available agents. This is deliberately conservative. The Safety Controller does not trust the recommendation and independently applies `min(requested, available_agents, campaign_capacity − active_calls)`, rejecting all new calls when the provider health score is below 0.50.

## Run

```bash
cd /home/ubuntu/smartdialer
python3 -m pytest
python3 -m smartdialer.simulation
python3 -m smartdialer.simulation --load 100
python3 -m smartdialer.simulation --load 1000
python3 -m smartdialer.simulation --load 10000
```

The simulation covers 20% answer/120-second talk time, 50%/90 seconds, 70%/180 seconds, and a changing low-answer-rate noisy provider. It reports initiated, connected, failed calls, decisions, and a simple utilization proxy. The load helper is not a production benchmark; it highlights lock and allocation overhead.

## Failure behavior

During provider outage, new initiation fails and releases agent and borrower reservations. Existing calls remain authoritative in the repository and continue to be resolved by events or reconciliation. A production implementation would add provider-specific retry policy, an outbox, durable event storage, and a circuit breaker. Sudden agent disappearance is safe because every new allocation rechecks current authoritative availability under the lock; stale leases are reclaimed by recovery.

## Scaling considerations

The likely bottleneck is the serialized allocation critical section and provider calls if they are made synchronously. At 10,000 agents, use PostgreSQL row-level locking with `SKIP LOCKED`, partition campaigns, separate provider I/O from DB transactions, durable queues, an outbox/inbox event table, and sharded reconciliation. Kafka or Redis are intentionally absent: they add operational complexity before the correctness model is proven.

## Known limitations and next week

This is an in-memory reference implementation, not a production telephony service. It lacks authentication, persistent SQL migrations, real-time dashboards, durable provider callbacks, and full statistical calibration. With another week, I would add PostgreSQL integration tests, an outbox/inbox schema, a circuit breaker, property-based state-machine tests, metrics/tracing, and a FastAPI control plane.

## Interview preparation

Be ready to explain that the database/repository is authoritative, the lock/transaction makes reservation atomic, leases recover crashes, event IDs plus sequence numbers provide idempotency, and the Safety Controller is a separate trust boundary precisely because pacing can be wrong, stale, or buggy. The weakest part is persistence and external side-effect reconciliation: a real system needs an outbox and provider idempotency key to close the crash window around initiation.
