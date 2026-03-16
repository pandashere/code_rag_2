from __future__ import annotations



def test_api_repo_query_flow(client, basic_repo_path):
    repo_resp = client.post('/repos', json={'name': 'basic', 'root_path': basic_repo_path})
    assert repo_resp.status_code == 200
    repo_id = repo_resp.json()['id']

    index_resp = client.post(f'/repos/{repo_id}/index', json={'mode': 'incremental'})
    assert index_resp.status_code == 200
    assert index_resp.json()['status'] == 'succeeded'

    search_resp = client.post(f'/repos/{repo_id}/search', json={'query': 'greet name', 'max_results': 5})
    assert search_resp.status_code == 200
    assert search_resp.json()['items']

    definition_resp = client.post(f'/repos/{repo_id}/graph/definition', json={'qualified_name': 'pkg.consumer.run'})
    assert definition_resp.status_code == 200
    symbol_id = definition_resp.json()['items'][0]['symbol_id']

    callees_resp = client.post(f'/repos/{repo_id}/graph/callees', json={'symbol_id': symbol_id, 'include_candidates': True, 'max_results': 10})
    assert callees_resp.status_code == 200
    names = {item['qualified_name'] for item in callees_resp.json()['items']}
    assert 'pkg.core.Greeter.greet' in names

    trace_resp = client.post(f'/repos/{repo_id}/trace/local', json={'symbol': symbol_id, 'var_name': 'result'})
    assert trace_resp.status_code == 200
    assert [event['kind'] for event in trace_resp.json()['events']] == ['write', 'read', 'return']

    context_resp = client.post(f'/repos/{repo_id}/graph/context', json={'symbol_or_query': 'pkg.core.greet', 'token_budget': 400})
    assert context_resp.status_code == 200
    assert context_resp.json()['items']
