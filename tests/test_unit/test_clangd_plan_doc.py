from __future__ import annotations

from pathlib import Path


def test_clangd_plan_doc_exists():
    assert Path('plan_clangd_backend.md').exists()
