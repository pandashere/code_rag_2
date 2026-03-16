from __future__ import annotations



def test_api_cross_repo_and_dashboard_flow(client, provider_repo_path, consumer_repo_path, admin_headers):
    provider = client.post('/repos', json={'name': 'provider', 'root_path': provider_repo_path}).json()
    consumer = client.post('/repos', json={'name': 'consumer', 'root_path': consumer_repo_path}).json()

    assert client.post(f"/repos/{provider['id']}/index", json={'mode': 'incremental'}).status_code == 200
    assert client.post(f"/repos/{consumer['id']}/index", json={'mode': 'incremental'}).status_code == 200

    xrepo_resp = client.post(f"/repos/{consumer['id']}/graph/xrepo/resolve", json={'symbol_or_callsite': 'external_func'})
    assert xrepo_resp.status_code == 200
    assert xrepo_resp.json()['provider_repo_id'] == provider['id']
    assert xrepo_resp.json()['target']['qualified_name'] == 'provider_pkg.api.external_func'

    overview = client.get('/admin/dashboard/overview', headers=admin_headers)
    assert overview.status_code == 200
    assert overview.json()['repo_count'] >= 2

    repos = client.get('/admin/dashboard/repos', headers=admin_headers)
    assert repos.status_code == 200
    assert repos.json()['repos']

    stats = client.get(f"/admin/dashboard/repos/{provider['id']}/stats", headers=admin_headers)
    assert stats.status_code == 200
    assert stats.json()['repo']['id'] == provider['id']
