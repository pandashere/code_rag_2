from __future__ import annotations

import hashlib


def stable_symbol_id(repo_id: str, module_name: str, qualpath: str, kind: str) -> str:
    raw = f"{repo_id}:{module_name}:{qualpath}:{kind}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def stable_chunk_id(repo_id: str, language: str, anchor: str, chunk_type: str, ordinal: int) -> str:
    raw = f"{repo_id}:chunk:{language}:{anchor}:{chunk_type}:{ordinal}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()
