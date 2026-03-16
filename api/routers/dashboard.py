from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from api.auth import require_admin

router = APIRouter(dependencies=[Depends(require_admin)])


@router.get("/admin/dashboard/overview")
def overview(request: Request):
    return request.app.state.services["dashboard"].overview(request.app.state.config.dashboard.cache_ttl.overview_seconds)


@router.get("/admin/dashboard/storage")
def storage(request: Request):
    return request.app.state.services["dashboard"].storage(request.app.state.config.dashboard.cache_ttl.storage_seconds)


@router.get("/admin/dashboard/repos")
def repos(request: Request, search: str | None = None, sort_by: str = "created_at", offset: int = 0, limit: int = 20):
    return request.app.state.services["dashboard"].repos(search=search, sort_by=sort_by, offset=offset, limit=limit, ttl_seconds=request.app.state.config.dashboard.cache_ttl.repos_seconds)


@router.get("/admin/dashboard/repos/{repo_id}/stats")
def repo_stats(repo_id: str, request: Request):
    return request.app.state.services["dashboard"].repo_stats(repo_id, ttl_seconds=request.app.state.config.dashboard.cache_ttl.repos_seconds)


@router.get("/admin/dashboard/forks")
def forks(request: Request, offset: int = 0, limit: int = 20):
    return request.app.state.services["dashboard"].forks(offset=offset, limit=limit, ttl_seconds=request.app.state.config.dashboard.cache_ttl.forks_seconds)


@router.get("/admin/dashboard/timeseries")
def timeseries(request: Request, metric: str, repo_id: str | None = None, range: str = "24h", step: str = "5m"):
    return request.app.state.services["dashboard"].timeseries(metric=metric, repo_id=repo_id, range_=range, step=step, ttl_seconds=request.app.state.config.dashboard.cache_ttl.timeseries_seconds)
