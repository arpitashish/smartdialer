SmartDialer

SmartDialer is a small, explainable prototype for safety-first predictive outbound calling. The goal is to improve agent utilization while ensuring that predictive dialing never compromises call safety.

The design follows the required separation:

Campaign
   ↓
Pacing Engine
   ↓
Safety Controller
   ↓
Call Allocator
   ↓
Provider Adapter
   ↓
Mock Provider

The Pacing Engine decides how aggressively the system should dial, but it only produces a recommendation. The Safety Controller independently checks whether that recommendation is safe before any call is allocated.

Key Features
Progressive dialing with one call per available agent
Predictive pacing based on answer rate, talk time, setup time, ringing calls, campaign capacity, and provider health
Explicit agent and call state machines
Atomic reservation of agents and borrowers
Safe concurrent allocation using a repository lock
Lease-based recovery from worker crashes
Idempotent handling of duplicate provider events
Protection against out-of-order provider events
Mock providers with different latency and failure behavior
Provider-health-based safety control
Simulation for different answer rates and talk times
Basic load testing
Predictive Pacing

The pacing engine estimates expected agent demand using:

d = max(0.05, answer_rate) × talk_time / (talk_time + setup_time)

It then calculates how many calls could be started based on current agent availability, active calls, ringing calls, campaign capacity, provider health, and target utilization.

The recommendation is intentionally conservative and is not directly connected to the provider.

Safety Controller

The Safety Controller is the main safety boundary of the system.

Even if the pacing engine recommends 15 calls, the Safety Controller independently applies hard limits:

approved_calls =
    min(
        requested_calls,
        available_agents,
        campaign_capacity - active_calls
    )

If provider health falls below 0.50, new call initiation is rejected.

This means a bug or incorrect prediction cannot cause the system to exceed the available agent capacity.

Concurrency

Multiple workers may try to allocate calls at the same time.

Agent and borrower reservation, call creation, and the agent state transition happen inside the same repository critical section.

For example:

Worker 1 ──┐
Worker 2 ──┼──→ Repository Lock
Worker 3 ──┘

If two workers try to reserve the same agent, only one can successfully reserve it. The second worker sees that the agent is no longer available and does not allocate it.

Failure Handling
Worker Crash

If a worker crashes after reserving an agent and borrower, leases allow the system to identify stale reservations and reclaim the resources.

Provider Failure

If provider initiation fails, the call is marked as failed and the agent and borrower reservations are released.

Existing calls remain authoritative in the repository and can be resolved through provider events or reconciliation.

Duplicate Events

Provider events are tracked using event IDs and sequence numbers.

For example:

ANSWERED
ANSWERED
ANSWERED
COMPLETED

The duplicate ANSWERED events are ignored.

Similarly, older events cannot move a call back to an earlier state.

State Machines

Agents follow explicit states such as:

OFFLINE → AVAILABLE → RESERVED → DIALING
                                  ↓
                              CONNECTED
                                  ↓
                               WRAP_UP
                                  ↓
                              AVAILABLE

Calls follow an explicit lifecycle:

QUEUED → RESERVED → INITIATED → RINGING
                                  ↓
                               ANSWERED
                                  ↓
                              CONNECTED
                                  ↓
                              COMPLETED

Invalid state transitions are rejected.

Simulation

The simulation tests different operating conditions:

Scenario	Answer Rate	Average Talk Time
A	20%	120 seconds
B	50%	90 seconds
C	70%	180 seconds
D	Changing	Changing

It also introduces provider latency and failures and reports initiated calls, connected calls, failed calls, pacing decisions, safety-controller decisions, and a simple utilization proxy.

Running

Run the test suite:

python3 -m pytest

Run the simulation:

python3 -m smartdialer.simulation

Run load scenarios:

python3 -m smartdialer.simulation --load 100
python3 -m smartdialer.simulation --load 1000
python3 -m smartdialer.simulation --load 10000
Project Structure
smartdialer/
├── smartdialer/
│   ├── models.py
│   ├── engine.py
│   ├── providers.py
│   └── simulation.py
├── tests/
├── docs/
├── scripts/
└── README.md
Technology Decision

The prototype uses Python standard-library data structures and a repository lock instead of introducing a database, Redis, Kafka, or other infrastructure.

This keeps the prototype simple and focuses on the most important requirements: correctness, concurrency, safety, failure handling, and explainability.

In production, the repository could be replaced with PostgreSQL using transactions, row-level locking, SELECT ... FOR UPDATE, unique constraints, and lease timestamps.

Scaling

At larger scale, the likely bottleneck is the allocation critical section.

For 1,000–10,000+ agents, I would introduce:

PostgreSQL row-level locking with SKIP LOCKED
Campaign partitioning
Durable queues
Separate provider I/O from database transactions
Transactional outbox/inbox
Provider idempotency keys
Sharded reconciliation
Metrics and tracing

The goal would be to scale the infrastructure without changing the core safety model.

Limitations

This is an in-memory reference implementation, not a production telephony platform.

It currently does not include persistent SQL storage, real telecom integration, durable provider callbacks, authentication, real-time dashboards, or production-grade distributed coordination.

With another week, I would prioritize PostgreSQL integration, an outbox/inbox design, a circuit breaker, provider idempotency, property-based state-machine tests, and production observability.

Design Principle

The central idea behind SmartDialer is:

Use prediction to improve agent utilization, but use deterministic safety checks to decide what the system is actually allowed to do.

This allows the system to get the utilization benefits of predictive dialing while retaining the safety characteristics of progressive dialing. The assignment specifically emphasizes this separation and asks for the predictive algorithm to have no way to bypass the safety mechanism.
