from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


ERROR_STATUS = {
    "INVALID_REQUEST": 400,
    "SESSION_REPO_REQUIRED": 400,
    "INVALID_QUERY": 400,
    "UNAUTHORIZED": 401,
    "FORBIDDEN": 403,
    "CYPHER_DISABLED": 403,
    "REPO_NOT_FOUND": 404,
    "RUN_NOT_FOUND": 404,
    "FORK_SOURCE_NOT_FOUND": 404,
    "REPO_NOT_READY": 409,
    "REPO_DELETING": 409,
    "INDEX_IN_PROGRESS": 409,
    "CANCEL_NOT_ALLOWED": 409,
    "FORK_EXPIRED": 409,
    "FORK_DELETE_FORBIDDEN": 403,
    "FORK_REVISION_INVALID": 422,
    "FORK_LIMIT_EXCEEDED": 429,
    "VALIDATION_FAILED": 422,
    "UNSUPPORTED_LANGUAGE": 422,
    "TOO_MANY_REQUESTS": 429,
    "QUERY_TIMEOUT": 504,
    "INDEX_TIMEOUT": 504,
    "EMBEDDING_UNAVAILABLE": 503,
    "GRAPH_STORE_UNAVAILABLE": 503,
    "VECTOR_STORE_UNAVAILABLE": 503,
    "INTERNAL_ERROR": 500,
}


@dataclass
class DomainError(Exception):
    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    retryable: bool = False

    @property
    def status_code(self) -> int:
        return ERROR_STATUS.get(self.code, 500)

    def to_payload(self, request_id: str) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
                "retryable": self.retryable,
            },
            "request_id": request_id,
        }
