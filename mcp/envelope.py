from __future__ import annotations

from typing import Any


def success_envelope(data: Any, warnings: list[dict] | None = None, meta: dict | None = None) -> dict:
    return {"ok": True, "data": data, "warnings": warnings or [], "meta": meta or {}}


def error_envelope(code: str, message: str, meta: dict | None = None, details: dict | None = None) -> dict:
    return {"ok": False, "error": {"code": code, "message": message, "details": details or {}}, "warnings": [], "meta": meta or {}}
