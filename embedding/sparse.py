from __future__ import annotations

import re


def build_sparse_query_text(text: str) -> str:
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_./-]*", text)
    return " ".join(token.lower() for token in tokens)
