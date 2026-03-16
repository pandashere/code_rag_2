from __future__ import annotations

from services.cpp_backend_logic import build_cpp_health_summary


def test_build_cpp_health_summary_ready_and_disabled():
    ready = build_cpp_health_summary({'status': 'clangd_ready', 'binary': '/tmp/clangd'}, 'fallback_only', False, enabled=True)
    disabled = build_cpp_health_summary({'status': 'disabled'}, 'fallback_only', False, enabled=False)

    assert ready['semantic_mainline'] == 'clangd'
    assert ready['mainline_status'] == 'ready'
    assert disabled['status'] == 'disabled'
    assert disabled['semantic_mainline'] is None
