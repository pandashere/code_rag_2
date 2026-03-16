from __future__ import annotations


def test_health_reports_embedding_configuration(client, app):
    app.state.services['health'].embedder.provider = 'local'
    response = client.get('/health')
    assert response.status_code == 200
    payload = response.json()
    assert payload['components']['embedding']['provider'] == 'local'
    assert payload['components']['embedding']['model']
    assert payload['components']['embedding']['dimension'] > 0
