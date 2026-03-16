from __future__ import annotations


def test_dashboard_overview(client, app, basic_repo_path):
    repo = app.state.services['repo'].register('basic', basic_repo_path)
    app.state.services['indexing'].start(repo['id'])
    response = client.get('/admin/dashboard/overview', headers={'X-Admin-Token': 'test-admin-token'})
    assert response.status_code == 200
    payload = response.json()
    assert payload['repo_count'] >= 1
    assert 'health' in payload
