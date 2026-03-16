from __future__ import annotations

from extractors.base import BaseExtractor
from extractors.models import ExtractResult
from indexing.language_router import LanguageRouter, TreeSitterExtractor


class DummyExtractor(BaseExtractor):
    def extract(self, file_path: str, content: bytes, **kwargs) -> ExtractResult:
        return ExtractResult(
            file_path=file_path,
            module_name=None,
            language="dummy",
            content_hash="",
            size_bytes=len(content),
            parse_status="ok",
            parse_error=None,
            active_version="dummy",
        )


def test_language_router_defaults_and_registry(basic_repo_path):
    router = LanguageRouter(repo_id="repo-test", repo_root=basic_repo_path)
    dummy = DummyExtractor()

    assert router.route("pkg/consumer.py") is router.python
    assert isinstance(router.route("README.txt"), TreeSitterExtractor)

    router.register_suffixes({".cpp", "hpp"}, dummy)

    assert router.route("src/main.cpp") is dummy
    assert router.route("include/api.hpp") is dummy
