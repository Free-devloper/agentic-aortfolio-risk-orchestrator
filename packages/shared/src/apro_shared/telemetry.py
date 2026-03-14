from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from threading import Lock


@dataclass
class MetricsRegistry:
    counters: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    latencies_ms: list[float] = field(default_factory=list)
    lock: Lock = field(default_factory=Lock)

    def increment(self, name: str, value: float = 1.0) -> None:
        with self.lock:
            self.counters[name] += value

    def observe_latency(self, value_ms: float) -> None:
        with self.lock:
            self.latencies_ms.append(value_ms)
            if len(self.latencies_ms) > 1000:
                self.latencies_ms = self.latencies_ms[-1000:]

    def snapshot(self) -> dict[str, float]:
        with self.lock:
            snapshot = dict(self.counters)
            if self.latencies_ms:
                snapshot["latency_p50_ms"] = sorted(self.latencies_ms)[
                    len(self.latencies_ms) // 2
                ]
                snapshot["latency_avg_ms"] = sum(self.latencies_ms) / len(self.latencies_ms)
            else:
                snapshot["latency_p50_ms"] = 0.0
                snapshot["latency_avg_ms"] = 0.0
            return snapshot
