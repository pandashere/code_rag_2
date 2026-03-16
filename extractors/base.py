from __future__ import annotations

from abc import ABC, abstractmethod

from extractors.models import ExtractResult


class BaseExtractor(ABC):
    @abstractmethod
    def extract(self, file_path: str, content: bytes, **kwargs) -> ExtractResult:
        raise NotImplementedError
