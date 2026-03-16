from __future__ import annotations


def test_trace_local_variable(app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    symbol = app.state.services['query'].definition(repo['id'], qualified_name='pkg.consumer.run')['items'][0]['symbol_id']
    trace = app.state.services['query'].trace_local(repo['id'], symbol, 'result')
    assert [event['kind'] for event in trace['events']] == ['write', 'read', 'return']
