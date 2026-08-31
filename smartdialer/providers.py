from __future__ import annotations

import random
import time
from .models import Call
from .engine import TelecomProvider


class FastReliableProvider(TelecomProvider):
    id = "A"
    def __init__(self, failure_rate: float = 0.02, seed: int = 7): self.failure_rate, self.rng = failure_rate, random.Random(seed)
    def initiate_call(self, call: Call) -> str:
        if self.rng.random() < self.failure_rate: raise TimeoutError("provider A timeout")
        return f"A-{call.id}"
    def health(self) -> float: return 0.98


class SlowNoisyProvider(TelecomProvider):
    id = "B"
    def __init__(self, failure_rate: float = 0.20, latency_seconds: float = 0.002, seed: int = 11): self.failure_rate, self.latency, self.rng = failure_rate, latency_seconds, random.Random(seed)
    def initiate_call(self, call: Call) -> str:
        time.sleep(self.latency)
        if self.rng.random() < self.failure_rate: raise TimeoutError("provider B timeout")
        return f"B-{call.id}"
    def health(self) -> float: return max(0.0, 1.0 - self.failure_rate)
