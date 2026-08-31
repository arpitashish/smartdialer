# Requirements Checklist and ADR

## Requirements checklist

| Area | Status | Evidence |
|---|---:|---|
| Domain models | Done | `smartdialer/models.py` |
| Agent state machine | Done | Explicit transition map and validation |
| Call state machine | Done | Explicit transition map and event processor |
| Progressive dialer | Done | Atomic agent/borrower allocation and release |
| Concurrency safety | Done | Repository lock models transaction boundary; threaded test |
| Predictive pacing | Done | Conservative explainable formula |
| Independent safety boundary | Done | `SafetyController` has no pacing-side effect |
| Two mock providers | Done | FastReliableProvider and SlowNoisyProvider |
| Idempotent/out-of-order events | Done | event IDs and monotonic sequences |
| Crash/stale lease recovery | Done | `recover_expired()` |
| Provider outage behavior | Done | initiation failure release and health clamp |
| Availability drop behavior | Done | allocation rechecks authoritative state |
| Simulation | Done | four scenarios and CLI |
| Load test | Done | 100/1,000/10,000 agent command |
| Tests | Done | 9 invariant-focused tests |
| Architecture/state diagrams | Done | Mermaid files in `docs/` |
| README and ADR | Done | this file and root README |
| Hostile audit | Done | final delivery notes |

## ADR-001: Single-process authoritative core

**Decision.** Use a small Python domain core with one authoritative repository and a lock representing a database transaction. Keep provider adapters, pacing, safety, and event processing as explicit modules.

**Why this architecture?** It makes the safety boundary visible, keeps the implementation explainable in an interview, and allows concurrency behavior to be tested without hiding it behind infrastructure.

**Why this database approach?** The assignment prioritizes correctness in a short timebox. The repository expresses the invariants directly. PostgreSQL is the production mapping: row locks or conditional updates, unique constraints, and lease timestamps.

**Why not Kafka, Redis, or microservices?** They do not solve the core allocation invariant by themselves and would consume the timebox with deployment and operational concerns. They become appropriate when event volume, independent scaling, or durable replay requires them.

**Why this concurrency mechanism?** One critical section makes the answer to the double-reservation question exact: only one worker can check and mutate the same authoritative rows at a time. The losing worker observes `RESERVED` and stops.

**Why rule-based pacing instead of ML?** The safety decision must be bounded, deterministic, and explainable. A simple formula can be stress-tested and replaced later without changing the safety boundary.

**Trade-offs.** The implementation sacrifices persistence, horizontal scalability, and real provider reconciliation for clarity. The next production step is an SQL repository plus an outbox/inbox protocol with provider idempotency keys.
