from __future__ import annotations

from config import AppConfig
from storage.graph_store import LocalGraphStore, Neo4jGraphStore, create_graph_store


class FakeRecord:
    def __init__(self, payload):
        self._payload = payload

    def data(self):
        return self._payload


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def run(self, query, **params):
        if 'RETURN 1 AS ok' in query:
            return [FakeRecord({'ok': 1})]
        return [FakeRecord({'query': query, 'params': params})]


class FakeDriver:
    def session(self):
        return FakeSession()


class FakeGraphDatabase:
    @staticmethod
    def driver(uri, auth=None, connection_timeout=None):
        return FakeDriver()



def test_graph_store_factory_falls_back_to_local_when_neo4j_unavailable(tmp_path, monkeypatch):
    config = AppConfig()
    config.metadata_db.url = f"sqlite:///{tmp_path / 'metadata.db'}"
    monkeypatch.setenv('CODE_RAG_GRAPH_BACKEND', 'auto')
    monkeypatch.setattr('storage.graph_store.GraphDatabase', None)
    store = create_graph_store(config)
    assert isinstance(store, LocalGraphStore)



def test_graph_store_factory_uses_neo4j_when_available(tmp_path, monkeypatch):
    config = AppConfig()
    config.metadata_db.url = f"sqlite:///{tmp_path / 'metadata.db'}"
    monkeypatch.setenv('CODE_RAG_GRAPH_BACKEND', 'auto')
    monkeypatch.setattr('storage.graph_store.GraphDatabase', FakeGraphDatabase)
    store = create_graph_store(config)
    assert isinstance(store, Neo4jGraphStore)
    assert store.health_check()['status'] == 'ok'
    result = store.execute_cypher('RETURN $value AS value', {'value': 42})
    assert result[0]['params']['value'] == 42
