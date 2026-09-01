SmartDialer

A small, explainable safety-first predictive dialer prototype designed to improve agent utilization without compromising call safety.

Architecture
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

The Pacing Engine only recommends how many calls to make. The Safety Controller is the final authority and enforces agent capacity, campaign capacity, and provider health.

Key Features
Progressive and predictive dialing
Explicit agent and call state machines
Atomic agent + borrower allocation
Repository lock for concurrent workers
Lease-based crash recovery
Duplicate and out-of-order event handling
Mock providers with different failure behavior
Provider health protection
Simulation and basic load testing
Predictive Pacing

Uses:

d = max(0.05, answer_rate) × talk_time / (talk_time + setup_time)

The recommendation considers available agents, active/ringing calls, campaign capacity, provider health, and target utilization.

The Safety Controller independently clamps the recommendation:

approved = min(
    requested,
    available_agents,
    campaign_capacity - active_calls
)

If provider health falls below 0.50, new calls are rejected.

Run
python3 -m pytest
python3 -m smartdialer.simulation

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
