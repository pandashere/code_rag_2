from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Neo4jConfig:
    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: str = "neo4j"
    isolation: str = "repo_id_property"


@dataclass
class QdrantConfig:
    host: str = "localhost"
    port: int = 6333


@dataclass
class EmbeddingConfig:
    provider: str = "local"
    model: str = "text-embedding-3-small"
    batch_size: int = 100
    dimension: int = 1536
    api_key: str | None = None
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: int = 30


@dataclass
class SparseConfig:
    model: str = "Qdrant/bm25"
    code_tokenizer: bool = True


@dataclass
class CircuitBreakerConfig:
    failure_threshold: int = 3
    recovery_timeout_seconds: int = 30


@dataclass
class IndexingConfig:
    workers: int = 4
    executor_mode: str = "auto"
    per_file_timeout_seconds: int = 30
    run_timeout_seconds: int = 1800
    cancel_grace_period_seconds: int = 10
    default_exclude_globs: list[str] = field(
        default_factory=lambda: [
            ".git/**",
            "**/.git/**",
            "node_modules/**",
            "**/node_modules/**",
            "vendor/**",
            "**/vendor/**",
            "third_party/**",
            "**/third_party/**",
            "dist/**",
            "**/dist/**",
            "build/**",
            "**/build/**",
            "target/**",
            "**/target/**",
            "__pycache__/**",
            "**/__pycache__/**",
            ".venv/**",
            "**/.venv/**",
            "venv/**",
            "**/venv/**",
            ".cache/**",
            "**/.cache/**",
            ".pytest_cache/**",
            "**/.pytest_cache/**",
            ".mypy_cache/**",
            "**/.mypy_cache/**",
            ".ruff_cache/**",
            "**/.ruff_cache/**",
            ".tox/**",
            "**/.tox/**",
            ".code_rag_state/**",
            "**/.code_rag_state/**",
            ".demo_state/**",
            "**/.demo_state/**",
            ".self_bootstrap_state/**",
            "**/.self_bootstrap_state/**",
            ".self_bootstrap_local_state/**",
            "**/.self_bootstrap_local_state/**",
            ".self_bootstrap_slice_state/**",
            "**/.self_bootstrap_slice_state/**",
            ".self_bootstrap_runtime_state/**",
            "**/.self_bootstrap_runtime_state/**",
            "*.db",
            "**/*.db",
            "*.sqlite",
            "**/*.sqlite",
            "*.sqlite3",
            "**/*.sqlite3",
            "*.pyc",
            "**/*.pyc",
            ".self_bootstrap*/**",
            "**/.self_bootstrap*/**",
            ".verify_*/**",
            "**/.verify_*/**",
        ]
    )
    max_affected_set_ratio: float = 0.3


@dataclass
class CppConfig:
    enabled: bool = True
    source_extensions: list[str] = field(default_factory=lambda: [".c", ".cc", ".cpp", ".cxx", ".c++"])
    header_extensions: list[str] = field(default_factory=lambda: [".h", ".hh", ".hpp", ".hxx", ".h++", ".ipp", ".inl", ".tpp"])
    compile_commands_candidates: list[str] = field(default_factory=lambda: [
        "compile_commands.json",
        "build/compile_commands.json",
        "out/compile_commands.json",
        "cmake-build-debug/compile_commands.json",
        "cmake-build-release/compile_commands.json",
    ])
    tooling_binary_candidates: list[str] = field(default_factory=lambda: [
        "extractors/cpp/tooling/build/code_rag_cpp_observer",
        "extractors/cpp/tooling/build/Release/code_rag_cpp_observer",
        "extractors/cpp/tooling/build/Debug/code_rag_cpp_observer",
    ])
    tooling_runtime_library_candidates: list[str] = field(default_factory=lambda: [
        str((Path.home() / '.local' / 'opt' / 'llvm-15' / 'usr' / 'lib' / 'llvm-15' / 'lib').resolve()),
        str((Path.home() / '.local' / 'opt' / 'llvm-15' / 'usr' / 'lib' / 'x86_64-linux-gnu').resolve()),
    ])
    clangd_binary_candidates: list[str] = field(default_factory=lambda: [
        str((Path.home() / '.local' / 'bin' / 'clangd').resolve()),
        str((Path.home() / '.local' / 'bin' / 'clangd-15').resolve()),
    ])
    backend_preference: str = "auto"
    legacy_extractor_mode: str = "fallback_only"
    experimental_extractors_enabled: bool = False
    tooling_build_dir: str = "extractors/cpp/tooling/build"
    validation_smoke_enabled: bool = True


@dataclass
class QueryConfig:
    graph_query_timeout_ms: int = 3000
    graph_query_timeout_hard_ms: int = 5000
    max_depth: int = 5
    max_depth_with_candidates: int = 3


@dataclass
class MCPConfig:
    session_idle_timeout_minutes: int = 30
    default_tool_timeout_seconds: int = 15
    trace_tool_timeout_seconds: int = 20
    fork_tool_timeout_seconds: int = 180


@dataclass
class ForkConfig:
    ttl_hours: int = 24
    max_ttl_hours: int = 72
    cleanup_interval_minutes: int = 30
    worktree_base: str = "/tmp/code-rag-forks"
    max_active_forks: int = 20
    max_forks_per_source: int = 5
    failed_fork_grace_hours: int = 6


@dataclass
class APIConfig:
    host: str = "0.0.0.0"
    port: int = 8000
    enable_mcp: bool = True
    admin_token: str = "dev-admin-token"
    enable_admin_cypher: bool = False


@dataclass
class DashboardCacheTTL:
    overview_seconds: int = 30
    storage_seconds: int = 60
    repos_seconds: int = 60
    forks_seconds: int = 30
    timeseries_seconds: int = 30


@dataclass
class DashboardStatsCollectorConfig:
    interval_minutes: int = 60
    snapshot_retention_days: int = 30


@dataclass
class DashboardConfig:
    enabled: bool = True
    static_dir: str = "./dashboard/dist"
    mount_path: str = "/dashboard"
    auth_mode: str = "shared_admin"
    cache_ttl: DashboardCacheTTL = field(default_factory=DashboardCacheTTL)
    query_timeout_ms: int = 5000
    max_concurrent_queries: int = 4
    max_recent_runs: int = 20
    metrics_source: str = "in_process"
    stats_collector: DashboardStatsCollectorConfig = field(default_factory=DashboardStatsCollectorConfig)


@dataclass
class MetadataConfig:
    url: str = "sqlite:///./.code_rag_state/metadata.db"


@dataclass
class AppConfig:
    neo4j: Neo4jConfig = field(default_factory=Neo4jConfig)
    qdrant: QdrantConfig = field(default_factory=QdrantConfig)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    sparse: SparseConfig = field(default_factory=SparseConfig)
    circuit_breaker: CircuitBreakerConfig = field(default_factory=CircuitBreakerConfig)
    indexing: IndexingConfig = field(default_factory=IndexingConfig)
    query: QueryConfig = field(default_factory=QueryConfig)
    cpp: CppConfig = field(default_factory=CppConfig)
    mcp: MCPConfig = field(default_factory=MCPConfig)
    fork: ForkConfig = field(default_factory=ForkConfig)
    api: APIConfig = field(default_factory=APIConfig)
    dashboard: DashboardConfig = field(default_factory=DashboardConfig)
    metadata_db: MetadataConfig = field(default_factory=MetadataConfig)

    @property
    def state_dir(self) -> Path:
        raw = self.metadata_db.url.replace("sqlite:///", "")
        return Path(raw).resolve().parent


_DEFAULT_CONFIG = AppConfig()


def _merge(target: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            target[key] = _merge(target[key], value)
        else:
            target[key] = value
    return target


def _asdict(cfg: Any) -> dict[str, Any]:
    if not hasattr(cfg, "__dataclass_fields__"):
        return cfg
    result: dict[str, Any] = {}
    for name in cfg.__dataclass_fields__:
        result[name] = _asdict(getattr(cfg, name))
    return result


def _from_mapping(data: dict[str, Any]) -> AppConfig:
    return AppConfig(
        neo4j=Neo4jConfig(**data.get("neo4j", {})),
        qdrant=QdrantConfig(**data.get("qdrant", {})),
        embedding=EmbeddingConfig(**data.get("embedding", {})),
        sparse=SparseConfig(**data.get("sparse", {})),
        circuit_breaker=CircuitBreakerConfig(**data.get("circuit_breaker", {})),
        indexing=IndexingConfig(**data.get("indexing", {})),
        query=QueryConfig(**data.get("query", {})),
        cpp=CppConfig(**data.get("cpp", {})),
        mcp=MCPConfig(**data.get("mcp", {})),
        fork=ForkConfig(**data.get("fork", {})),
        api=APIConfig(**data.get("api", {})),
        dashboard=DashboardConfig(
            **{k: v for k, v in data.get("dashboard", {}).items() if k not in {"cache_ttl", "stats_collector"}},
            cache_ttl=DashboardCacheTTL(**data.get("dashboard", {}).get("cache_ttl", {})),
            stats_collector=DashboardStatsCollectorConfig(**data.get("dashboard", {}).get("stats_collector", {})),
        ),
        metadata_db=MetadataConfig(**data.get("metadata_db", {})),
    )


def load_config(config_path: str | os.PathLike[str] | None = None) -> AppConfig:
    merged = _asdict(_DEFAULT_CONFIG)
    chosen = config_path or os.getenv("CODE_RAG_CONFIG") or "config.yaml"
    path = Path(chosen)
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            user_cfg = yaml.safe_load(handle) or {}
        merged = _merge(merged, user_cfg)
    env_admin_token = os.getenv("CODE_RAG_ADMIN_TOKEN")
    if env_admin_token:
        merged.setdefault("api", {})["admin_token"] = env_admin_token
    env_metadata_url = os.getenv("CODE_RAG_METADATA_URL")
    if env_metadata_url:
        merged.setdefault("metadata_db", {})["url"] = env_metadata_url
    env_neo4j_uri = os.getenv("NEO4J_URI")
    if env_neo4j_uri:
        merged.setdefault("neo4j", {})["uri"] = env_neo4j_uri
    env_neo4j_user = os.getenv("NEO4J_USER")
    if env_neo4j_user:
        merged.setdefault("neo4j", {})["user"] = env_neo4j_user
    env_neo4j_password = os.getenv("NEO4J_PASSWORD")
    if env_neo4j_password:
        merged.setdefault("neo4j", {})["password"] = env_neo4j_password
    env_embedding_provider = os.getenv("EMBEDDING_PROVIDER")
    if env_embedding_provider:
        merged.setdefault("embedding", {})["provider"] = env_embedding_provider
    env_embedding_model = os.getenv("EMBEDDING_MODEL")
    if env_embedding_model:
        merged.setdefault("embedding", {})["model"] = env_embedding_model
    env_embedding_dimension = os.getenv("EMBEDDING_DIMENSION")
    if env_embedding_dimension:
        merged.setdefault("embedding", {})["dimension"] = int(env_embedding_dimension)
    env_embedding_batch_size = os.getenv("EMBEDDING_BATCH_SIZE")
    if env_embedding_batch_size:
        merged.setdefault("embedding", {})["batch_size"] = int(env_embedding_batch_size)
    env_openai_api_key = os.getenv("OPENAI_API_KEY")
    if env_openai_api_key:
        merged.setdefault("embedding", {})["api_key"] = env_openai_api_key
    env_openai_base_url = os.getenv("OPENAI_BASE_URL")
    if env_openai_base_url:
        merged.setdefault("embedding", {})["base_url"] = env_openai_base_url
    env_embedding_timeout = os.getenv("EMBEDDING_TIMEOUT_SECONDS")
    if env_embedding_timeout:
        merged.setdefault("embedding", {})["timeout_seconds"] = int(env_embedding_timeout)
    env_enable_admin_cypher = os.getenv("CODE_RAG_ENABLE_ADMIN_CYPHER")
    if env_enable_admin_cypher:
        merged.setdefault("api", {})["enable_admin_cypher"] = env_enable_admin_cypher.lower() in {"1", "true", "yes", "on"}
    cfg = _from_mapping(merged)
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    Path(cfg.fork.worktree_base).mkdir(parents=True, exist_ok=True)
    return cfg
