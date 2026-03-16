from __future__ import annotations


def test_repo_cpp_language_support_exposes_atomic_backend_and_derived_status(app, tmp_path, monkeypatch):
    repo_root = tmp_path / 'cpp_repo_meta'
    repo_root.mkdir(parents=True, exist_ok=True)
    inspect_payload = {
        'status': 'ok',
        'message': None,
        'language_support': {
            'cpp': {
                'detected': True,
                'compile_db_status': 'found',
                'clangd': {'status': 'clangd_ready'},
                'source_file_count': 1,
                'header_file_count': 0,
            }
        },
    }
    monkeypatch.setattr(app.state.services['repo'].validator, 'inspect', lambda root_path, config_json=None: inspect_payload)

    repo = app.state.services['repo'].register('cpp_meta', repo_root.as_posix())
    fetched = app.state.services['repo'].get(repo['id'])
    coverage = app.state.services['repo'].coverage(repo['id'])

    assert fetched['language_support']['cpp']['atomic_backend'] == 'clangd_primary'
    assert fetched['language_support']['cpp']['derived_graph_status'] == 'not_built'
    assert 'derived_graph_missing' in fetched['language_support']['cpp']['limitations']
    assert coverage['language_coverage']['cpp']['atomic_backend'] == 'clangd_primary'
    assert coverage['language_coverage']['cpp']['derived_graph_status'] == 'not_built'


def test_repo_cpp_language_support_falls_back_to_graph_without_compile_db(app, tmp_path, monkeypatch):
    repo_root = tmp_path / 'cpp_repo_meta_graph'
    repo_root.mkdir(parents=True, exist_ok=True)
    inspect_payload = {
        'status': 'warning',
        'message': 'cpp degraded',
        'language_support': {
            'cpp': {
                'detected': True,
                'compile_db_status': 'missing',
                'clangd': {'status': 'clangd_missing'},
                'source_file_count': 1,
                'header_file_count': 0,
            }
        },
    }
    monkeypatch.setattr(app.state.services['repo'].validator, 'inspect', lambda root_path, config_json=None: inspect_payload)

    repo = app.state.services['repo'].register('cpp_meta_graph', repo_root.as_posix())
    fetched = app.state.services['repo'].get(repo['id'])

    assert fetched['language_support']['cpp']['atomic_backend'] == 'graph'
    assert 'compile_db_missing' in fetched['language_support']['cpp']['limitations']
