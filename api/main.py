from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from api.errors import DomainError
from api.routers import admin, dashboard, health, query, repos
from api.mcp_server import create_mcp_server
from config import load_config
from embedding.circuit_breaker import CircuitBreaker
from embedding.embedder import Embedder
from observability.logging import configure_logging
from services.dashboard_service import DashboardService
from services.fork_service import ForkService
from services.health_service import HealthService
from services.indexing_service import IndexingService
from services.query_service import QueryService
from services.repo_service import RepoService
from storage.graph_store import create_graph_store
from storage.metadata_db import MetadataDB
from storage.repositories import RepositoryStore
from storage.registry_store import RegistryStore
from storage.vector_store import LocalVectorStore
from query.search import SearchEngine


def create_app() -> FastAPI:
    configure_logging()
    config = load_config()
    metadata = MetadataDB(config)
    graph_store = create_graph_store(config)
    vector_store = LocalVectorStore(config)
    repositories = RepositoryStore(metadata)
    registry_store = RegistryStore(metadata)
    breaker = CircuitBreaker(config.circuit_breaker.failure_threshold, config.circuit_breaker.recovery_timeout_seconds)
    embedder = Embedder(config, breaker)
    search_engine = SearchEngine(vector_store, embedder)
    health_service = HealthService(metadata, graph_store, vector_store, embedder, config)
    services = {
        "repo": RepoService(repositories, metadata, graph_store, vector_store, config),
        "indexing": IndexingService(repositories, metadata, graph_store, vector_store, registry_store, embedder, config),
        "query": QueryService(repositories, metadata, graph_store, search_engine, config),
        "fork": ForkService(repositories, metadata, graph_store, vector_store, registry_store, embedder, config),
        "health": health_service,
        "dashboard": DashboardService(metadata, repositories, health_service, config.dashboard.max_recent_runs),
        "registry": registry_store,
    }
    mcp_server = create_mcp_server(services, idle_timeout_minutes=config.mcp.session_idle_timeout_minutes)
    app = FastAPI(title="Code RAG 2")
    app.state.config = config
    app.state.services = services
    app.state.graph_store = graph_store
    app.state.mcp_server = mcp_server

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request.state.request_id = f"req_{uuid.uuid4().hex}"
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        return response

    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError):
        request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex}")
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload(request_id))

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex}")
        error = DomainError("INTERNAL_ERROR", str(exc))
        return JSONResponse(status_code=500, content=error.to_payload(request_id))

    app.include_router(health.router)
    app.include_router(repos.router)
    app.include_router(query.router)
    app.include_router(admin.router)
    app.include_router(dashboard.router)

    static_dir = Path(config.dashboard.static_dir)

    @app.get("/assets/{path:path}")
    def dashboard_assets_compat(path: str, request: Request):
        from api.auth import COOKIE_NAME, assert_admin_token

        supplied = request.headers.get("X-Admin-Token") or request.cookies.get(COOKIE_NAME) or request.query_params.get("admin_token")
        assert_admin_token(request, supplied)

        if not static_dir.exists():
            return JSONResponse(status_code=404, content={"error": "dashboard dist not found"})
        target = static_dir / 'assets' / path
        if target.exists() and target.is_file():
            response = FileResponse(target)
            query_token = request.query_params.get("admin_token")
            if query_token and query_token == request.app.state.config.api.admin_token:
                response.set_cookie(COOKIE_NAME, query_token, httponly=False, samesite='lax')
            return response
        return JSONResponse(status_code=404, content={"error": "asset not found"})

    @app.get(f"{config.dashboard.mount_path}" + "/{path:path}")
    def dashboard_spa(path: str, request: Request):
        from api.auth import COOKIE_NAME, assert_admin_token

        supplied = request.headers.get("X-Admin-Token") or request.cookies.get(COOKIE_NAME) or request.query_params.get("admin_token")
        assert_admin_token(request, supplied)

        if not static_dir.exists():
            return JSONResponse(status_code=404, content={"error": "dashboard dist not found"})
        target = static_dir / path
        response = None
        if path and target.exists() and target.is_file():
            response = FileResponse(target)
        else:
            index_file = static_dir / "index.html"
            if index_file.exists():
                response = FileResponse(index_file)
            else:
                return JSONResponse(status_code=404, content={"error": "dashboard index not found"})
        query_token = request.query_params.get("admin_token")
        if query_token and query_token == request.app.state.config.api.admin_token:
            response.set_cookie(COOKIE_NAME, query_token, httponly=False, samesite='lax')
        return response

    return app


app = create_app()
