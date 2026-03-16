from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

router = APIRouter()


class RegisterRepoRequest(BaseModel):
    name: str
    root_path: str
    config_json: dict[str, Any] = Field(default_factory=dict)
    default_branch: str | None = None


class ScopeRequestMixin(BaseModel):
    files: list[str] = Field(default_factory=list)
    dirs: list[str] = Field(default_factory=list)
    include_globs: list[str] = Field(default_factory=list)
    exclude_globs: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    profile: str | None = None
    allow_dependency_expansion: bool = True


class IndexRequest(ScopeRequestMixin):
    mode: str = "incremental"


class IndexTaskRequest(ScopeRequestMixin):
    mode: str = "incremental"


class ForkRequest(BaseModel):
    revision: str
    name: str | None = None


class TTLRequest(BaseModel):
    hours: int = 24


@router.post("/repos")
def register_repo(payload: RegisterRepoRequest, request: Request):
    return request.app.state.services["repo"].register(payload.name, payload.root_path, payload.config_json, payload.default_branch)


@router.get("/repos")
def list_repos(request: Request, offset: int = 0, limit: int = 20):
    return request.app.state.services["repo"].list(offset=offset, limit=limit)


@router.get("/repos/{repo_id}")
def get_repo(repo_id: str, request: Request):
    return request.app.state.services["repo"].get(repo_id)


@router.delete("/repos/{repo_id}")
def delete_repo(repo_id: str, request: Request):
    request.app.state.services["repo"].delete(repo_id)
    return {"deleted": repo_id}


@router.post("/repos/{repo_id}/index")
def start_index(repo_id: str, payload: IndexRequest, request: Request):
    return request.app.state.services["indexing"].start(repo_id, mode=payload.mode, scope_request=payload.model_dump(exclude={'mode'}))


@router.post("/repos/{repo_id}/index/preview")
def preview_index(repo_id: str, payload: ScopeRequestMixin, request: Request):
    return request.app.state.services["indexing"].preview(repo_id, payload.model_dump())


@router.post("/repos/{repo_id}/index/tasks")
def create_index_task(repo_id: str, payload: IndexTaskRequest, request: Request):
    return request.app.state.services["indexing"].create_task(repo_id, mode=payload.mode, scope_request=payload.model_dump(exclude={'mode'}))


@router.get("/repos/{repo_id}/index/tasks/{run_id}")
def get_index_task(repo_id: str, run_id: str, request: Request):
    return request.app.state.services["indexing"].get_task(repo_id, run_id)


@router.get("/repos/{repo_id}/index/tasks/{run_id}/progress")
def get_index_task_progress(repo_id: str, run_id: str, request: Request):
    return request.app.state.services["indexing"].get_progress(repo_id, run_id)


@router.post("/repos/{repo_id}/index/tasks/{run_id}/cancel")
def cancel_task(repo_id: str, run_id: str, request: Request):
    return request.app.state.services["indexing"].cancel(repo_id, run_id)




@router.get("/repos/{repo_id}/coverage")
def get_repo_coverage(repo_id: str, request: Request):
    return request.app.state.services["repo"].coverage(repo_id)

@router.get("/repos/{repo_id}/index/runs")
def list_runs(repo_id: str, request: Request, offset: int = 0, limit: int = 20):
    return request.app.state.services["repo"].runs(repo_id, offset=offset, limit=limit)


@router.get("/repos/{repo_id}/index/runs/{run_id}")
def get_run(repo_id: str, run_id: str, request: Request):
    return request.app.state.services["repo"].run(repo_id, run_id)


@router.post("/repos/{repo_id}/index/runs/{run_id}/cancel")
def cancel_run(repo_id: str, run_id: str, request: Request):
    return request.app.state.services["indexing"].cancel(repo_id, run_id)


@router.get("/repos/{repo_id}/errors")
def get_errors(repo_id: str, request: Request, offset: int = 0, limit: int = 20):
    return request.app.state.services["repo"].errors(repo_id, offset=offset, limit=limit)


@router.post("/repos/{repo_id}/fork")
def create_fork(repo_id: str, payload: ForkRequest, request: Request):
    return request.app.state.services["fork"].create(repo_id, payload.revision, payload.name, origin="backend")


@router.get("/repos/{repo_id}/forks")
def list_forks(repo_id: str, request: Request, offset: int = 0, limit: int = 20):
    return request.app.state.services["fork"].list(repo_id, offset=offset, limit=limit)


@router.patch("/repos/{repo_id}/ttl")
def extend_ttl(repo_id: str, payload: TTLRequest, request: Request):
    return request.app.state.services["fork"].extend_ttl(repo_id, payload.hours)
