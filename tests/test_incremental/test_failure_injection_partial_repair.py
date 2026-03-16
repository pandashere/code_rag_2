from __future__ import annotations

import shutil
from pathlib import Path

from indexing.repair import RepairWorker



def test_partial_run_keeps_previous_successful_artifacts(app, temp_git_repo):
    repo = app.state.services['repo'].register('temp', temp_git_repo)
    first = app.state.services['indexing'].start(repo['id'])
    assert first['status'] == 'succeeded'

    definition_before = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.greet')
    assert definition_before['items']
    old_symbol_id = definition_before['items'][0]['symbol_id']

    broken = Path(temp_git_repo) / 'pkg' / 'core.py'
    broken.write_text('def broken(:\n    pass\n', encoding='utf-8')

    second = app.state.services['indexing'].start(repo['id'])
    assert second['status'] == 'partial'
    assert second['stats_json']['files_failed'] >= 1

    errors = app.state.services['repo'].errors(repo['id'])
    assert any(item['file_path'] == 'pkg/core.py' and item['parse_status'] == 'syntax_error' for item in errors['items'])

    definition_after = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.greet')
    assert definition_after['items']
    assert definition_after['items'][0]['symbol_id'] == old_symbol_id



def test_repair_worker_can_replay_partial_syntax_failure(app, temp_git_repo):
    repo = app.state.services['repo'].register('temp', temp_git_repo)
    app.state.services['indexing'].start(repo['id'])

    core = Path(temp_git_repo) / 'pkg' / 'core.py'
    original = core.read_text(encoding='utf-8')
    core.write_text('def broken(:\n    pass\n', encoding='utf-8')
    partial = app.state.services['indexing'].start(repo['id'])
    assert partial['status'] == 'partial'

    core.write_text(original, encoding='utf-8')
    worker = RepairWorker(app.state.services['repo'].metadata)
    result = worker.repair_run(repo, partial['id'], app.state.services['indexing'].pipeline)

    assert result['repaired'] is True
    assert 'pkg/core.py' in result['requested_files']
    assert result['repair_run']['status'] == 'succeeded'
    assert result['original_run']['status'] == 'succeeded'

    definition = app.state.services['query'].definition(repo['id'], qualified_name='pkg.core.greet')
    assert definition['items']



def test_repair_worker_can_replay_incomplete_file_index_state(app, basic_repo_path, tmp_path):
    repo_root = tmp_path / 'repo-copy'
    shutil.copytree(basic_repo_path, repo_root, dirs_exist_ok=True)
    repo = app.state.services['repo'].register('basic', repo_root.as_posix())
    app.state.services['indexing'].start(repo['id'])

    metadata = app.state.services['repo'].metadata
    partial = metadata.create_index_run(
        {
            'id': 'run_manual_partial',
            'repo_id': repo['id'],
            'mode': 'incremental',
            'status': 'partial',
            'stats_json': {'files_processed': 0, 'files_failed': 1},
        }
    )
    with metadata.transaction() as conn:
        conn.execute(
            '''
            INSERT INTO file_index_states (run_id, repo_id, file_path, produced_version, graph_written, vector_written, metadata_committed)
            VALUES (?, ?, ?, ?, 0, 0, 0)
            ''',
            ('run_manual_partial', repo['id'], 'pkg/consumer.py', 'manual-version'),
        )

    worker = RepairWorker(metadata)
    targets = worker.collect_repair_targets(repo['id'], partial['id'])
    assert targets == ['pkg/consumer.py']

    result = worker.repair_run(repo, partial['id'], app.state.services['indexing'].pipeline)
    assert result['repaired'] is True
    assert result['repair_run']['status'] == 'succeeded'
    assert result['original_run']['status'] == 'succeeded'
