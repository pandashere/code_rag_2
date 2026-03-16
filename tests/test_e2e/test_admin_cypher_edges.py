from __future__ import annotations



def test_admin_cypher_disabled_returns_forbidden(client, basic_repo_path, admin_headers):
    repo = client.post('/repos', json={'name': 'basic', 'root_path': basic_repo_path}).json()
    response = client.post(f"/repos/{repo['id']}/admin/cypher", json={'query': 'RETURN 1 AS ok', 'params': {}}, headers=admin_headers)
    assert response.status_code == 403
    assert response.json()['error']['code'] == 'CYPHER_DISABLED'
