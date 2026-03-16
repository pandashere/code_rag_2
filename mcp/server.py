from __future__ import annotations

import uuid
from typing import Any

from api.errors import DomainError
from mcp.envelope import error_envelope, success_envelope
from mcp.session_store import SessionStore


class MCPServer:
    def __init__(self, services: dict[str, Any], session_store: SessionStore) -> None:
        self.services = services
        self.sessions = session_store

    def call_tool(self, session_id: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        request_id = f"req_{uuid.uuid4().hex}"
        session = self.sessions.get(session_id)
        try:
            if tool == "use_repo":
                repo_id = arguments["repo_id"]
                self.services["repo"].get(repo_id)
                session.active_repo_id = repo_id
                repo = self.services["repo"].get(repo_id)
                session.source_repo_id = repo.get("fork_source_id") or repo_id
                return success_envelope(
                    {"active_repo_id": repo_id, "source_repo_id": session.source_repo_id, "repo_binding": "explicit"},
                    meta={"request_id": request_id, "repo_id": repo_id, "repo_binding": "explicit"},
                )
            repo_id = arguments.get("repo_id") or session.active_repo_id
            if tool not in {"fork_repo", "list_forks"} and not repo_id:
                raise DomainError("SESSION_REPO_REQUIRED", "repo_id is required when session is not bound")
            if tool == "code_search":
                result = self.services["query"].search(repo_id, arguments["query"], arguments.get("max_results", 10))
                return success_envelope(result, warnings=result.get("warnings", []), meta={"request_id": request_id, "repo_id": repo_id, "repo_binding": "session" if session.active_repo_id == repo_id else "explicit", "search_mode": result.get("search_mode"), "degraded": result.get("degraded", False)})
            if tool == "find_definition":
                result = self.services["query"].definition(repo_id, arguments.get("symbol_id"), arguments.get("qualified_name"), arguments.get("follow_cross_repo", False))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "find_callers":
                result = self.services["query"].callers(repo_id, arguments["symbol_id"], arguments.get("depth", 2), arguments.get("include_candidates", False), arguments.get("max_results", 20))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "find_callees":
                result = self.services["query"].callees(repo_id, arguments["symbol_id"], arguments.get("depth", 2), arguments.get("include_candidates", False), arguments.get("max_results", 20))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "find_overrides":
                result = self.services["query"].overrides(repo_id, arguments["symbol_id"], arguments.get("depth", 2), arguments.get("max_results", 20))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "get_class_hierarchy":
                result = self.services["query"].hierarchy(repo_id, arguments["class_symbol_id"], arguments.get("depth", 2), arguments.get("max_results", 20))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "find_cross_repo_definition":
                result = self.services["query"].resolve_cross_repo(repo_id, arguments["symbol_or_callsite"])
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "get_code_context":
                result = self.services["query"].context(repo_id, arguments["symbol_or_query"], arguments.get("token_budget", 1200), arguments.get("follow_cross_repo", False))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id, "search_mode": result.get("search_mode")})
            if tool == "trace_local_variable":
                result = self.services["query"].trace_local(repo_id, arguments["symbol"], arguments["var_name"])
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "trace_effect":
                result = self.services["query"].trace_effect(repo_id, arguments["target"], arguments.get("direction", "forward"), arguments.get("depth", 2))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "get_native_binding":
                result = self.services["query"].native_binding(repo_id, arguments["symbol"])
                return success_envelope(result, meta={"request_id": request_id, "repo_id": repo_id})
            if tool == "fork_repo":
                idem = arguments.get("idempotency_key")
                if idem and idem in session.idempotency:
                    fork_repo_id = session.idempotency[idem]
                    repo = self.services["repo"].get(fork_repo_id)
                    return success_envelope({"fork_repo_id": fork_repo_id, "status": repo.get("lifecycle_status"), "deduplicated": True}, meta={"request_id": request_id, "repo_id": fork_repo_id})
                result = self.services["fork"].create(arguments["source_repo_id"], arguments["revision"], arguments.get("name"), origin="mcp")
                fork_repo_id = result["repo"]["id"]
                session.created_fork_ids.add(fork_repo_id)
                if idem:
                    session.idempotency[idem] = fork_repo_id
                if arguments.get("auto_bind", True):
                    session.active_repo_id = fork_repo_id
                    session.source_repo_id = result["repo"].get("fork_source_id")
                return success_envelope({"fork_repo_id": fork_repo_id, "fork_commit_sha": result["commit_sha"], "source_snapshot_run_id": result["repo"].get("fork_snapshot_run_id"), "bootstrap_mode": result["bootstrap_mode"], "deduplicated": False}, meta={"request_id": request_id, "repo_id": fork_repo_id})
            if tool == "delete_forked_repo":
                result = self.services["fork"].delete(arguments["repo_id"], via_mcp=True)
                if session.active_repo_id == arguments["repo_id"]:
                    session.active_repo_id = result.get("rebound_repo_id")
                return success_envelope(result, meta={"request_id": request_id, "repo_id": arguments["repo_id"]})
            if tool == "extend_fork_ttl":
                result = self.services["fork"].extend_ttl(arguments["repo_id"], arguments.get("hours", 24))
                return success_envelope(result, meta={"request_id": request_id, "repo_id": arguments["repo_id"]})
            if tool == "list_forks":
                result = self.services["fork"].list(arguments.get("source_repo_id"), arguments.get("offset", 0), arguments.get("limit", 20))
                items = []
                for item in result["items"]:
                    items.append({
                        "repo_id": item["id"],
                        "active_in_session": item["id"] == session.active_repo_id,
                        "status": item.get("lifecycle_status"),
                        "ready": True,
                        "expires_at": item.get("expires_at"),
                        "source_repo_id": item.get("fork_source_id"),
                        "fork_commit_sha": item.get("fork_commit_sha"),
                        "source_snapshot_run_id": item.get("fork_snapshot_run_id"),
                    })
                return success_envelope({"items": items, "total": result["total"], "offset": result["offset"], "limit": result["limit"], "has_more": result["has_more"]}, meta={"request_id": request_id})
            raise DomainError("INVALID_REQUEST", f"Unknown tool '{tool}'")
        except DomainError as exc:
            return error_envelope(exc.code, exc.message, meta={"request_id": request_id, "repo_id": repo_id if 'repo_id' in locals() else None}, details=exc.details)
