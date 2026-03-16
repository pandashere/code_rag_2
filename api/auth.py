from __future__ import annotations

from fastapi import Header, Request

from api.errors import DomainError


COOKIE_NAME = 'code_rag_admin_token'


def assert_admin_token(request: Request, token: str | None) -> None:
    expected = request.app.state.config.api.admin_token
    if not token:
        raise DomainError('UNAUTHORIZED', 'Missing admin token')
    if token != expected:
        raise DomainError('FORBIDDEN', 'Invalid admin token')



def require_admin(request: Request, x_admin_token: str | None = Header(default=None, alias='X-Admin-Token')) -> None:
    token = x_admin_token or request.cookies.get(COOKIE_NAME)
    assert_admin_token(request, token)
