# Hiring Reviewer Audit

## Scorecard

| Category | Assessment | Reviewer note |
|---|---:|---|
| Correctness | Strong prototype | Allocation and terminal cleanup are covered by tests. |
| Safety boundary | Strong | Pacing cannot call a provider; SafetyController clamps independently. |
| Concurrency | Strong for one process | The repository lock makes the critical section explicit. Replace with SQL row locks for multiple processes. |
| Failure handling | Good | Provider failures, leases, and event disorder are modeled. |
| Explainability | Strong | Formula and state transitions are short and inspectable. |
| Testing | Good baseline | Nine focused tests cover the highest-risk invariants; add property-based and SQL integration tests next. |
| Scalability | Intentionally limited | The 10,000-agent run demonstrates the serialized-store bottleneck rather than claiming production throughput. |

## Weakest point

The crash window between external provider initiation and persisting the provider call ID is not fully closed in an in-memory prototype. A production system should persist an idempotency key before initiation, use a transactional outbox, and reconcile unknown outcomes with the provider. This is the most important limitation to state explicitly in an interview.

## Hostile questions and answers

**Two workers see the same available agent.** Both enter the allocation function, but only one holds the repository lock. It changes the state to `RESERVED`; the second then observes no available agent and returns `None`. In PostgreSQL, use a conditional update or `SELECT FOR UPDATE SKIP LOCKED` plus a unique active-allocation constraint.

**The provider sends `ANSWERED` after `COMPLETED`.** The completion advances the call to a terminal state and releases resources. The later event has a lower sequence or is rejected by the terminal-state rule, so it cannot resurrect the call.

**The answer rate falls from 70% to 10%.** The next pacing calculation lowers expected demand and recommendation. Regardless of pacing correctness, the Safety Controller caps against available agents, active capacity, campaign limits, and provider health.

**Why did pacing choose a particular number?** Explain `d = r × T/(T+s)`, target utilization, ringing subtraction, 10% headroom, and provider-health cap. The result is deterministic for the same input.

**What breaks at 100,000 agents?** A single lock and in-memory scans become bottlenecks. Move to indexed SQL queries with row-level locking, partition campaigns, separate provider I/O, durable queues, and sharded workers/reconciliation.

**Why separate SafetyController from pacing?** Pacing is an optimization and may be stale or buggy. Safety is a small, deterministic policy boundary that must remain correct even when the optimizer is wrong.
