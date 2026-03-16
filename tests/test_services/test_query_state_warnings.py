from __future__ import annotations


def create_run(metadata, repo_id: str, run_id: str, status: str, *, full_repo_scope: bool, requested_scope_complete: bool, coverage_kind: str):
    metadata.create_index_run({'id': run_id, 'repo_id': repo_id, 'mode': 'incremental', 'status': status, 'stats_json': {'files_processed': 0, 'files_failed': 0, 'files_skipped': 0}})
    metadata.save_index_scope(
        repo_id,
        run_id,
        {'profile': 'core_source' if not full_repo_scope else None},
        {
            'profile': 'core_source' if not full_repo_scope else 'full_repo',
            'included_file_count': 3,
            'effective_include_globs': ['api/**'],
            'effective_exclude_globs': ['tests/**'],
            'requested_files': ['api/main.py'],
        },
        {'enabled': True, 'added_files': 0, 'reasons': []},
        requested_scope_complete=requested_scope_complete,
        full_repo_scope=full_repo_scope,
        coverage_kind=coverage_kind,
    )


def test_query_service_scoped_empty_result_warns_out_of_scope(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('warn_scoped', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_scoped', 'succeeded', full_repo_scope=False, requested_scope_complete=True, coverage_kind='scoped_complete')
    monkeypatch.setattr(app.state.services['query'].search_engine, 'search', lambda *args, **kwargs: {'items': [], 'search_mode': 'hybrid', 'degraded': False, 'warnings': []})

    result = app.state.services['query'].search(repo['id'], 'missing symbol')

    codes = {item['code'] for item in result['warnings']}
    assert result['readiness_level'] == 'scoped_ready'
    assert 'SCOPED_INDEX_ONLY' in codes
    assert 'RESULT_MAY_BE_OUT_OF_SCOPE' in codes


def test_query_service_full_ready_empty_result_has_no_scope_warning(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('warn_full', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_full', 'succeeded', full_repo_scope=True, requested_scope_complete=True, coverage_kind='full_repo_complete')
    monkeypatch.setattr(app.state.services['query'].search_engine, 'search', lambda *args, **kwargs: {'items': [], 'search_mode': 'hybrid', 'degraded': False, 'warnings': []})

    result = app.state.services['query'].search(repo['id'], 'missing symbol')

    codes = {item['code'] for item in result['warnings']}
    assert result['readiness_level'] == 'full_ready'
    assert 'SCOPED_INDEX_ONLY' not in codes
    assert 'RESULT_MAY_BE_OUT_OF_SCOPE' not in codes


def test_query_service_partial_ready_emits_partial_warning(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('warn_partial', basic_repo_path)
    metadata = app.state.services['repo'].metadata
    create_run(metadata, repo['id'], 'run_partial', 'running', full_repo_scope=False, requested_scope_complete=False, coverage_kind='partial_in_progress')
    metadata.update_index_progress(repo['id'], 'run_partial', state='running', stage='file_processing', stage_message='writing graph vector metadata', total_files=3, processed_files=1, failed_files=0, skipped_files=0, partial_ready=True)
    monkeypatch.setattr(app.state.services['query'].search_engine, 'search', lambda *args, **kwargs: {'items': [{'qualified_name': 'pkg.core.greet'}], 'search_mode': 'hybrid', 'degraded': False, 'warnings': []})

    result = app.state.services['query'].search(repo['id'], 'greet')

    codes = {item['code'] for item in result['warnings']}
    assert result['readiness_level'] == 'partial_ready'
    assert 'PARTIAL_INDEX_IN_PROGRESS' in codes
