from __future__ import annotations


def test_health_reports_cpp_mainline(client, monkeypatch):
    monkeypatch.setattr('services.health_service.ClangdBackend.probe', lambda self: {'status': 'clangd_ready', 'binary': '/tmp/clangd', 'version': 'clangd 15'})
    response = client.get('/health')
    assert response.status_code == 200
    payload = response.json()
    cpp = payload['components']['language_cpp']
    assert cpp['semantic_mainline'] == 'clangd'
    assert cpp['mainline_status'] == 'ready'
    assert cpp['legacy_extractor_mode'] == 'fallback_only'
    assert cpp['clangd']['status'] == 'clangd_ready'
