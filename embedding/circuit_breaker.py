from __future__ import annotations

from dataclasses import dataclass
from time import monotonic


@dataclass
class CircuitState:
    state: str = "closed"
    failures: int = 0
    opened_at: float | None = None


class CircuitBreaker:
    def __init__(self, failure_threshold: int, recovery_timeout_seconds: int) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.state = CircuitState()

    def allow(self) -> bool:
        if self.state.state == "open":
            if self.state.opened_at is None:
                return False
            if monotonic() - self.state.opened_at >= self.recovery_timeout_seconds:
                self.state.state = "half-open"
                return True
            return False
        return True

    def record_success(self) -> None:
        self.state = CircuitState(state="closed", failures=0, opened_at=None)

    def record_failure(self) -> None:
        failures = self.state.failures + 1
        if failures >= self.failure_threshold:
            self.state = CircuitState(state="open", failures=failures, opened_at=monotonic())
        else:
            self.state.failures = failures

    def status(self) -> str:
        return self.state.state
