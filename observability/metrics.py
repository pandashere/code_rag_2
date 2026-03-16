from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Deque

try:
    from prometheus_client import CollectorRegistry, Counter, Histogram
except Exception:
    CollectorRegistry = None
    Counter = None
    Histogram = None


@dataclass
class MetricEvent:
    timestamp: datetime
    value: float


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = Lock()
        self._series: dict[str, Deque[MetricEvent]] = defaultdict(lambda: deque(maxlen=4096))
        self._registry = CollectorRegistry() if CollectorRegistry is not None else None
        self._search_counter = Counter(
            "code_rag_search_requests_total",
            "Search requests",
            registry=self._registry,
        ) if Counter and self._registry else None
        self._error_counter = Counter(
            "code_rag_errors_total",
            "Errors",
            registry=self._registry,
        ) if Counter and self._registry else None
        self._index_runs = Counter(
            "code_rag_index_runs_total",
            "Index runs",
            registry=self._registry,
        ) if Counter and self._registry else None
        self._query_latency = Histogram(
            "code_rag_query_latency_seconds",
            "Query latency",
            registry=self._registry,
        ) if Histogram and self._registry else None

    @property
    def prometheus_registry(self):
        return self._registry

    def record(self, metric: str, value: float = 1.0) -> None:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._series[metric].append(MetricEvent(timestamp=now, value=value))
        if metric == "search_qps" and self._search_counter:
            self._search_counter.inc(value)
        if metric == "error_rate" and self._error_counter:
            self._error_counter.inc(value)
        if metric == "index_run_count" and self._index_runs:
            self._index_runs.inc(value)

    def observe_latency(self, seconds: float) -> None:
        self.record("query_latency", seconds)
        if self._query_latency:
            self._query_latency.observe(seconds)

    def collect_series(self, metric: str) -> list[MetricEvent]:
        with self._lock:
            return list(self._series.get(metric, ()))


GLOBAL_METRICS = MetricsRegistry()
