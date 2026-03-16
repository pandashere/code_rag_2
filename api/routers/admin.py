from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from api.auth import require_admin
from api.errors import DomainError

router = APIRouter()


class CypherRequest(BaseModel):
    query: str
    params: dict = {}


@router.get("/registry/packages", dependencies=[Depends(require_admin)])
def registry_packages(request: Request):
    return {"items": request.app.state.services["registry"].list_packages()}


@router.post("/repos/{repo_id}/admin/cypher", dependencies=[Depends(require_admin)])
def admin_cypher(repo_id: str, payload: CypherRequest, request: Request):
    if not request.app.state.config.api.enable_admin_cypher:
        raise DomainError("CYPHER_DISABLED", "Cypher endpoint is disabled")
    graph_store = request.app.state.graph_store
    if not hasattr(graph_store, 'execute_cypher'):
        raise DomainError("GRAPH_STORE_UNAVAILABLE", "Cypher is not supported by current graph store")
    return {"items": graph_store.execute_cypher(payload.query, payload.params)}
