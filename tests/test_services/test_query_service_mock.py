from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from api.errors import DomainError

UTC = timezone.utc



def test_query_service_rejects_repo_not_ready(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    with pytest.raises(DomainError) as exc:
        app.state.services['query'].search(repo['id'], 'greet')
    assert exc.value.code == 'REPO_NOT_READY'



def test_query_service_rejects_expired_fork(app, basic_repo_path):
    source = app.state.services['repo'].register('source', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    metadata.create_repository(
        {
            'id': 'fork_expired',
            'name': 'expired-fork',
            'root_path': basic_repo_path,
            'origin': 'mcp',
            'fork_source_id': source['id'],
            'is_ephemeral': 1,
            'expires_at': (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        }
    )
    with pytest.raises(DomainError) as exc:
        app.state.services['query'].definition('fork_expired', qualified_name='pkg.core.greet')
    assert exc.value.code == 'FORK_EXPIRED'



def test_query_service_definition_delegates_to_planner(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    service = app.state.services['query']
    monkeypatch.setattr(service.planner, 'find_definition', lambda *args, **kwargs: {'items': [{'symbol_id': 'x'}], 'resolved_by': 'mock'})
    result = service.definition(repo['id'], qualified_name='pkg.core.greet')
    assert result['resolved_by'] == 'mock'
    assert result['items'][0]['symbol_id'] == 'x'


def test_query_service_allows_partial_ready_active_run(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic_partial_active', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    metadata.create_index_run({'id': 'run_partial_active', 'repo_id': repo['id'], 'mode': 'incremental', 'status': 'running'})
    metadata.update_index_progress(repo['id'], 'run_partial_active', state='running', stage='processing', total_files=1, processed_files=1, failed_files=0, skipped_files=0, partial_ready=True)
    service = app.state.services['query']
    monkeypatch.setattr(service.search_engine, 'search', lambda *args, **kwargs: {'items': [{'qualified_name': 'pkg.core.greet'}], 'search_mode': 'hybrid', 'degraded': False, 'warnings': []})

    result = service.search(repo['id'], 'greet')

    assert result['partial'] is True
    assert result['readiness_level'] == 'partial_ready'
    assert result['items'][0]['qualified_name'] == 'pkg.core.greet'
