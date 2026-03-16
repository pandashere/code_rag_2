from __future__ import annotations

from api.errors import DomainError
from mcp.server import MCPServer
from mcp.session_store import SessionStore


class DummyRepoService:
    def get(self, repo_id: str):
        return {'id': repo_id, 'fork_source_id': 'src' if repo_id.startswith('fork') else None, 'lifecycle_status': 'active'}


class DummyQueryService:
    def __init__(self):
        self.calls = []

    def search(self, repo_id: str, query: str, max_results: int = 10):
        self.calls.append((repo_id, query, max_results))
        return {'items': [{'repo_id': repo_id, 'query': query}], 'search_mode': 'hybrid', 'degraded': False, 'warnings': []}

    def definition(self, repo_id: str, symbol_id=None, qualified_name=None, follow_cross_repo=False):
        return {'items': [], 'resolved_by': 'internal'}

    def callers(self, repo_id: str, symbol_id: str, depth: int = 2, include_candidates: bool = False, limit: int = 20):
        return {'items': []}

    callees = callers
    overrides = callers

    def hierarchy(self, repo_id: str, class_symbol_id: str, depth: int = 2, limit: int = 20):
        return {'items': []}

    def resolve_cross_repo(self, repo_id: str, symbol_or_callsite: str):
        return {'provider_repo_id': 'provider', 'target_symbol_id': 'sid', 'hop_trace': []}

    def context(self, repo_id: str, symbol_or_query: str, token_budget: int = 1200, follow_cross_repo: bool = False):
        return {'items': [], 'token_usage': 0, 'search_mode': 'symbol_lookup'}

    def trace_local(self, repo_id: str, symbol: str, var_name: str):
        return {'events': [], 'truncated': False}

    def trace_effect(self, repo_id: str, target: str, direction: str = 'forward', depth: int = 2):
        return {'events': [], 'unresolved': [], 'confidence': 1.0}

    def native_binding(self, repo_id: str, symbol: str):
        return {'items': []}


class FailingQueryService(DummyQueryService):
    def search(self, repo_id: str, query: str, max_results: int = 10):
        raise DomainError('REPO_NOT_READY', 'not ready')


class DummyForkService:
    def __init__(self):
        self.counter = 0

    def create(self, source_repo_id: str, revision: str, name: str | None = None, origin: str = 'mcp'):
        self.counter += 1
        return {
            'repo': {'id': f'fork-{self.counter}', 'fork_source_id': source_repo_id, 'fork_snapshot_run_id': 'run-1', 'lifecycle_status': 'active'},
            'commit_sha': 'abc123',
            'bootstrap_mode': 'fork_bootstrap',
        }

    def delete(self, repo_id: str, via_mcp: bool = False):
        return {'deleted_repo_id': repo_id, 'rebound_repo_id': 'repo-main'}

    def extend_ttl(self, repo_id: str, hours: int = 24):
        return {'repo_id': repo_id, 'expires_at': 'future', 'ttl_hours': hours}

    def list(self, source_repo_id: str | None = None, offset: int = 0, limit: int = 20):
        return {'items': [{'id': 'fork-1', 'lifecycle_status': 'active', 'expires_at': 'future', 'fork_source_id': source_repo_id, 'fork_commit_sha': 'abc123', 'fork_snapshot_run_id': 'run-1'}], 'total': 1, 'offset': offset, 'limit': limit, 'has_more': False}



def build_server(query_service=None):
    return MCPServer(
        {
            'repo': DummyRepoService(),
            'query': query_service or DummyQueryService(),
            'fork': DummyForkService(),
        },
        SessionStore(idle_timeout_minutes=30),
    )



def test_mcp_requires_session_repo_for_repo_scoped_tools():
    server = build_server()
    result = server.call_tool('session-1', 'code_search', {'query': 'hello'})
    assert result['ok'] is False
    assert result['error']['code'] == 'SESSION_REPO_REQUIRED'



def test_mcp_use_repo_binds_session_and_query_uses_it():
    query_service = DummyQueryService()
    server = build_server(query_service=query_service)
    bound = server.call_tool('session-1', 'use_repo', {'repo_id': 'repo-main'})
    assert bound['ok'] is True
    result = server.call_tool('session-1', 'code_search', {'query': 'hello'})
    assert result['ok'] is True
    assert query_service.calls == [('repo-main', 'hello', 10)]
    assert result['meta']['repo_binding'] == 'session'



def test_mcp_fork_repo_supports_session_idempotency_and_auto_bind():
    server = build_server()
    first = server.call_tool('session-1', 'fork_repo', {'source_repo_id': 'repo-main', 'revision': 'HEAD', 'idempotency_key': 'same-key'})
    second = server.call_tool('session-1', 'fork_repo', {'source_repo_id': 'repo-main', 'revision': 'HEAD', 'idempotency_key': 'same-key'})
    assert first['ok'] is True and second['ok'] is True
    assert second['data']['deduplicated'] is True
    assert first['data']['fork_repo_id'] == second['data']['fork_repo_id']



def test_mcp_propagates_domain_error_in_envelope():
    server = build_server(query_service=FailingQueryService())
    result = server.call_tool('session-1', 'code_search', {'repo_id': 'repo-main', 'query': 'hello'})
    assert result['ok'] is False
    assert result['error']['code'] == 'REPO_NOT_READY'
