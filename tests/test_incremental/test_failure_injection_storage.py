from __future__ import annotations

from indexing.repair import RepairWorker



def test_vector_write_failure_marks_partial_and_can_be_repaired(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])

    original = app.state.services['indexing'].pipeline.vector_store.upsert_points
    state = {'raised': False}

    def flaky(repo_id, points):
        file_path = points[0]['payload']['file_path'] if points else None
        if file_path == 'pkg/consumer.py' and not state['raised']:
            state['raised'] = True
            raise RuntimeError('vector down')
        return original(repo_id, points)

    monkeypatch.setattr(app.state.services['indexing'].pipeline.vector_store, 'upsert_points', flaky)
    partial = app.state.services['indexing'].start(repo['id'], mode='full')
    assert partial['status'] == 'partial'

    metadata = app.state.services['repo'].metadata
    file_state = metadata.fetch_one(
        'SELECT * FROM file_index_states WHERE repo_id = ? AND run_id = ? AND file_path = ?',
        (repo['id'], partial['id'], 'pkg/consumer.py'),
    )
    assert file_state['graph_written'] == 1
    assert file_state['vector_written'] == 0
    assert file_state['metadata_committed'] == 0

    errors = app.state.services['repo'].errors(repo['id'])
    assert any(item['file_path'] == 'pkg/consumer.py' and item['parse_status'] == 'skipped' for item in errors['items'])

    definition = app.state.services['query'].definition(repo['id'], qualified_name='pkg.consumer.run')
    assert definition['items']

    monkeypatch.setattr(app.state.services['indexing'].pipeline.vector_store, 'upsert_points', original)
    repaired = RepairWorker(metadata).repair_run(repo, partial['id'], app.state.services['indexing'].pipeline)
    assert repaired['repaired'] is True
    assert repaired['original_run']['status'] == 'succeeded'



def test_graph_write_failure_marks_partial_and_can_be_repaired(app, basic_repo_path, monkeypatch):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])

    original = app.state.services['indexing'].pipeline.graph_store.replace_file_graph
    state = {'raised': False}

    def flaky(repo_id, file_path, payload):
        if file_path == 'pkg/consumer.py' and not state['raised']:
            state['raised'] = True
            raise RuntimeError('graph down')
        return original(repo_id, file_path, payload)

    monkeypatch.setattr(app.state.services['indexing'].pipeline.graph_store, 'replace_file_graph', flaky)
    partial = app.state.services['indexing'].start(repo['id'], mode='full')
    assert partial['status'] == 'partial'

    metadata = app.state.services['repo'].metadata
    file_state = metadata.fetch_one(
        'SELECT * FROM file_index_states WHERE repo_id = ? AND run_id = ? AND file_path = ?',
        (repo['id'], partial['id'], 'pkg/consumer.py'),
    )
    assert file_state['graph_written'] == 0
    assert file_state['vector_written'] == 0
    assert file_state['metadata_committed'] == 0

    monkeypatch.setattr(app.state.services['indexing'].pipeline.graph_store, 'replace_file_graph', original)
    repaired = RepairWorker(metadata).repair_run(repo, partial['id'], app.state.services['indexing'].pipeline)
    assert repaired['repaired'] is True
    assert repaired['repair_run']['status'] == 'succeeded'
