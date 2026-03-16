from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


UTC = timezone.utc


@dataclass
class SessionState:
    active_repo_id: str | None = None
    source_repo_id: str | None = None
    created_fork_ids: set[str] = field(default_factory=set)
    default_follow_cross_repo: bool = False
    last_request_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    idempotency: dict[str, str] = field(default_factory=dict)


class SessionStore:
    def __init__(self, idle_timeout_minutes: int = 30) -> None:
        self.idle_timeout = timedelta(minutes=idle_timeout_minutes)
        self.sessions: dict[str, SessionState] = {}

    def get(self, session_id: str) -> SessionState:
        self.cleanup()
        session = self.sessions.get(session_id)
        if session is None:
            session = SessionState()
            self.sessions[session_id] = session
        session.last_request_at = datetime.now(UTC)
        return session

    def cleanup(self) -> None:
        now = datetime.now(UTC)
        expired = [key for key, session in self.sessions.items() if now - session.last_request_at > self.idle_timeout]
        for key in expired:
            self.sessions.pop(key, None)
