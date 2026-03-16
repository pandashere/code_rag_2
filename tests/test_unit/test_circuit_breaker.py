from __future__ import annotations

from embedding.circuit_breaker import CircuitBreaker



def test_circuit_breaker_state_transitions(monkeypatch):
    ticks = iter([0.0, 1.0, 10.0])
    monkeypatch.setattr('embedding.circuit_breaker.monotonic', lambda: next(ticks))
    breaker = CircuitBreaker(failure_threshold=2, recovery_timeout_seconds=5)
    assert breaker.allow() is True
    breaker.record_failure()
    assert breaker.status() == 'closed'
    breaker.record_failure()
    assert breaker.status() == 'open'
    assert breaker.allow() is False
    assert breaker.allow() is True
    assert breaker.status() == 'half-open'
    breaker.record_success()
    assert breaker.status() == 'closed'
