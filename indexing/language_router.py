from __future__ import annotations

from pathlib import Path
from typing import Iterable

from extractors.base import BaseExtractor
from config import AppConfig
from extractors.cpp.extractor import CppExtractor
from extractors.models import ExtractResult
from extractors.python.extractor import PythonExtractor
from indexing.chunking.treesitter_chunker import TreeSitterChunker


class TreeSitterExtractor(BaseExtractor):
    def __init__(self, repo_id: str) -> None:
        self.repo_id = repo_id
        self.chunker = TreeSitterChunker()

    def extract(self, file_path: str, content: bytes, **kwargs) -> ExtractResult:
        language = kwargs.get("language") or Path(file_path).suffix.lstrip(".") or "text"
        source = content.decode("utf-8", errors="ignore")
        chunks = self.chunker.chunk(self.repo_id, file_path, language, source)
        return ExtractResult(
            file_path=file_path,
            module_name=None,
            language=language,
            content_hash="",
            size_bytes=len(content),
            parse_status="ok",
            parse_error=None,
            active_version="window",
            chunks=chunks,
            raw={"source": source},
        )


class LanguageRouter:
    def __init__(self, repo_id: str, repo_root: str, package_roots: list[str] | None = None, config: AppConfig | None = None) -> None:
        self._default_extractor = TreeSitterExtractor(repo_id=repo_id)
        self._suffix_extractors: dict[str, BaseExtractor] = {}
        self.python = PythonExtractor(repo_id=repo_id, repo_root=repo_root, package_roots=package_roots)
        self.cpp = CppExtractor(repo_id=repo_id, repo_root=repo_root, config=config)
        self.tree_sitter = self._default_extractor
        self.register_suffixes({".py", ".pyi"}, self.python)
        cpp_suffixes = (config.cpp.source_extensions + config.cpp.header_extensions) if config else [".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"]
        self.register_suffixes(cpp_suffixes, self.cpp)

    def register_suffixes(self, suffixes: Iterable[str], extractor: BaseExtractor) -> None:
        for suffix in suffixes:
            normalized = suffix.lower()
            if not normalized.startswith('.'):
                normalized = f'.{normalized}'
            self._suffix_extractors[normalized] = extractor

    def route(self, file_path: str) -> BaseExtractor:
        suffix = Path(file_path).suffix.lower()
        return self._suffix_extractors.get(suffix, self._default_extractor)
