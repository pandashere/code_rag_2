from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter()


class SearchRequest(BaseModel):
    query: str
    max_results: int = 10


class DefinitionRequest(BaseModel):
    symbol_id: str | None = None
    qualified_name: str | None = None
    follow_cross_repo: bool = False


class GraphTraverseRequest(BaseModel):
    symbol_id: str
    depth: int = 2
    include_candidates: bool = False
    max_results: int = 20


class HierarchyRequest(BaseModel):
    class_symbol_id: str
    depth: int = 2
    max_results: int = 20


class ContextRequest(BaseModel):
    symbol_or_query: str
    token_budget: int = 1200
    follow_cross_repo: bool = False


class LocalTraceRequest(BaseModel):
    symbol: str
    var_name: str


class EffectTraceRequest(BaseModel):
    target: str
    direction: str = "forward"
    depth: int = 2


class CrossRepoRequest(BaseModel):
    symbol_or_callsite: str


class NativeBindingRequest(BaseModel):
    symbol: str


class ArchitecturePathRequest(BaseModel):
    symbol_or_query: str
    max_paths: int = 5


class ArchitectureOverviewRequest(BaseModel):
    max_items: int = 10


@router.post("/repos/{repo_id}/search")
def search(repo_id: str, payload: SearchRequest, request: Request):
    return request.app.state.services["query"].search(repo_id, payload.query, payload.max_results)


@router.post("/repos/{repo_id}/graph/definition")
def definition(repo_id: str, payload: DefinitionRequest, request: Request):
    return request.app.state.services["query"].definition(repo_id, payload.symbol_id, payload.qualified_name, payload.follow_cross_repo)


@router.post("/repos/{repo_id}/graph/callers")
def callers(repo_id: str, payload: GraphTraverseRequest, request: Request):
    return request.app.state.services["query"].callers(repo_id, payload.symbol_id, payload.depth, payload.include_candidates, payload.max_results)


@router.post("/repos/{repo_id}/graph/callees")
def callees(repo_id: str, payload: GraphTraverseRequest, request: Request):
    return request.app.state.services["query"].callees(repo_id, payload.symbol_id, payload.depth, payload.include_candidates, payload.max_results)


@router.post("/repos/{repo_id}/graph/hierarchy")
def hierarchy(repo_id: str, payload: HierarchyRequest, request: Request):
    return request.app.state.services["query"].hierarchy(repo_id, payload.class_symbol_id, payload.depth, payload.max_results)


@router.post("/repos/{repo_id}/graph/overrides")
def overrides(repo_id: str, payload: GraphTraverseRequest, request: Request):
    return request.app.state.services["query"].overrides(repo_id, payload.symbol_id, payload.depth, payload.max_results)


@router.post("/repos/{repo_id}/graph/xrepo/resolve")
def resolve_xrepo(repo_id: str, payload: CrossRepoRequest, request: Request):
    return request.app.state.services["query"].resolve_cross_repo(repo_id, payload.symbol_or_callsite)


@router.post("/repos/{repo_id}/graph/native-binding")
def native_binding(repo_id: str, payload: NativeBindingRequest, request: Request):
    return request.app.state.services["query"].native_binding(repo_id, payload.symbol)


@router.post("/repos/{repo_id}/graph/context")
def context(repo_id: str, payload: ContextRequest, request: Request):
    return request.app.state.services["query"].context(repo_id, payload.symbol_or_query, payload.token_budget, payload.follow_cross_repo)


@router.post("/repos/{repo_id}/trace/local")
def trace_local(repo_id: str, payload: LocalTraceRequest, request: Request):
    return request.app.state.services["query"].trace_local(repo_id, payload.symbol, payload.var_name)


@router.post("/repos/{repo_id}/trace/effect")
def trace_effect(repo_id: str, payload: EffectTraceRequest, request: Request):
    return request.app.state.services["query"].trace_effect(repo_id, payload.target, payload.direction, payload.depth)


@router.post("/repos/{repo_id}/architecture/paths")
def architecture_paths(repo_id: str, payload: ArchitecturePathRequest, request: Request):
    return request.app.state.services["query"].architecture_paths(repo_id, payload.symbol_or_query, payload.max_paths)


@router.post("/repos/{repo_id}/architecture/overview")
def architecture_overview(repo_id: str, payload: ArchitectureOverviewRequest, request: Request):
    return request.app.state.services["query"].architecture_overview(repo_id, payload.max_items)


@router.get("/repos/{repo_id}/architecture/overview")
def architecture_overview_get(repo_id: str, request: Request, max_items: int = 10):
    return request.app.state.services["query"].architecture_overview(repo_id, max_items)
