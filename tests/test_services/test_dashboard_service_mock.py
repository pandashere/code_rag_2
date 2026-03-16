from __future__ import annotations

from observability.metrics import GLOBAL_METRICS



def test_dashboard_service_caches_overview(app, monkeypatch):
    service = app.state.services['dashboard']
    calls = {'count': 0}

    def builder():
        calls['count'] += 1
        return {'ok': True}

    monkeypatch.setattr(service, '_build_overview', builder)
    first = service.overview(ttl_seconds=60)
    second = service.overview(ttl_seconds=60)
    assert first == {'ok': True}
    assert second == {'ok': True}
    assert calls['count'] == 1



def test_dashboard_timeseries_reads_runtime_metrics(app):
    GLOBAL_METRICS.record('search_qps', 2)
    payload = app.state.services['dashboard'].timeseries('search_qps', ttl_seconds=0)
    assert payload['metric'] == 'search_qps'
    assert payload['data_points']
    assert payload['data_points'][-1]['value'] == 2
