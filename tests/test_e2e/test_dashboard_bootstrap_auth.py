from __future__ import annotations



def test_dashboard_accepts_query_token_and_sets_cookie(client, admin_headers):
    response = client.get('/dashboard/?admin_token=test-admin-token')
    assert response.status_code in {200, 404}
    assert 'code_rag_admin_token=' in response.headers.get('set-cookie', '')

    overview = client.get('/admin/dashboard/overview', cookies={'code_rag_admin_token': 'test-admin-token'})
    assert overview.status_code == 200
