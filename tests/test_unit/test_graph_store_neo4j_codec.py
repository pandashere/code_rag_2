from __future__ import annotations

from config import AppConfig
from storage.graph_store import (
    Neo4jGraphStore,
    _NEO4J_JSON_FIELDS_KEY,
    _decode_neo4j_properties,
    _encode_neo4j_properties,
)


class FakeRecord:
    def __init__(self, payload):
        self._payload = payload

    def data(self):
        return self._payload


class RecordingSession:
    def __init__(self, calls, responses):
        self.calls = calls
        self.responses = responses

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def run(self, query, **params):
        self.calls.append({"query": query, "params": params})
        for pattern, payload in self.responses:
            if pattern in query:
                return [FakeRecord(item) for item in payload]
        if "RETURN 1 AS ok" in query:
            return [FakeRecord({"ok": 1})]
        return []


class RecordingDriver:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = responses or []

    def session(self):
        return RecordingSession(self.calls, self.responses)


def make_store(tmp_path, monkeypatch, responses=None):
    driver = RecordingDriver(responses)

    class FakeGraphDatabase:
        @staticmethod
        def driver(uri, auth=None, connection_timeout=None):
            return driver

    config = AppConfig()
    config.metadata_db.url = f"sqlite:///{tmp_path / 'metadata.db'}"
    monkeypatch.setattr("storage.graph_store.GraphDatabase", FakeGraphDatabase)
    return Neo4jGraphStore(config), driver


def test_encode_decode_neo4j_properties_round_trip_complex_fields():
    values = {
        "id": "symbol-1",
        "labels": ["Symbol", "Function"],
        "line_start": 3,
        "metadata": {"annotation": "str", "parameters": [{"name": "arg", "kind": "positional_only"}]},
        "site_span": [3, 7],
    }

    encoded = _encode_neo4j_properties(values)

    assert encoded["labels"] == ["Symbol", "Function"]
    assert encoded["site_span"] == [3, 7]
    assert encoded[_NEO4J_JSON_FIELDS_KEY] == ["metadata"]
    assert isinstance(encoded["metadata"], str)

    decoded = _decode_neo4j_properties(encoded)

    assert decoded == values


def test_encode_neo4j_properties_rejects_reserved_field():
    try:
        _encode_neo4j_properties({_NEO4J_JSON_FIELDS_KEY: ["metadata"]})
    except ValueError as exc:
        assert _NEO4J_JSON_FIELDS_KEY in str(exc)
    else:
        raise AssertionError("expected reserved field guard to raise")


def test_replace_file_graph_encodes_complex_properties_without_mutating_input(tmp_path, monkeypatch):
    store, driver = make_store(tmp_path, monkeypatch)
    payload = {
        "nodes": [
            {
                "id": "symbol-1",
                "repo_id": "repo",
                "file_path": "pkg/core.py",
                "labels": ["Symbol", "Function"],
                "metadata": {"annotation": "str"},
            }
        ],
        "edges": [
            {
                "type": "CALLS",
                "source": "symbol-1",
                "target": "symbol-2",
                "properties": {"site_span": [10, 12]},
            }
        ],
    }

    store.replace_file_graph("repo", "pkg/core.py", payload)

    node_call = next(call for call in driver.calls if "UNWIND $nodes AS node" in call["query"])
    edge_call = next(call for call in driver.calls if "UNWIND $edges AS edge" in call["query"])

    encoded_node = node_call["params"]["nodes"][0]
    encoded_edge = edge_call["params"]["edges"][0]

    assert encoded_node["labels"] == ["Symbol", "Function"]
    assert encoded_node[_NEO4J_JSON_FIELDS_KEY] == ["metadata"]
    assert encoded_node["metadata"] == '{"annotation": "str"}'
    assert encoded_edge["properties"]["site_span"] == [10, 12]
    assert _NEO4J_JSON_FIELDS_KEY not in encoded_edge["properties"]
    assert payload["nodes"][0]["metadata"] == {"annotation": "str"}


def test_load_graph_decodes_complex_fields_from_neo4j(tmp_path, monkeypatch):
    responses = [
        (
            "MATCH (n:Entity {repo_id: $repo_id}) RETURN properties(n) AS props",
            [
                {
                    "props": {
                        "id": "symbol-1",
                        "repo_id": "repo",
                        "labels": ["Symbol"],
                        "metadata": '{"annotation": "str"}',
                        _NEO4J_JSON_FIELDS_KEY: ["metadata"],
                    }
                },
                {
                    "props": {
                        "id": "symbol-2",
                        "repo_id": "repo",
                        "labels": ["Symbol"],
                    }
                },
            ],
        ),
        (
            "MATCH (a:Entity {repo_id: $repo_id})-[r:LINK]->(b:Entity {repo_id: $repo_id})",
            [
                {
                    "rel_type": "CALLS",
                    "source_id": "symbol-1",
                    "target_id": "symbol-2",
                    "props": {
                        "repo_id": "repo",
                        "type": "CALLS",
                        "details": '{"kind": "direct"}',
                        "site_span": [10, 12],
                        _NEO4J_JSON_FIELDS_KEY: ["details"],
                    },
                }
            ],
        ),
    ]
    store, _driver = make_store(tmp_path, monkeypatch, responses=responses)

    graph = store._load_graph("repo")

    assert graph["nodes"]["symbol-1"]["metadata"] == {"annotation": "str"}
    assert _NEO4J_JSON_FIELDS_KEY not in graph["nodes"]["symbol-1"]
    assert graph["edges"][0]["properties"] == {"details": {"kind": "direct"}, "site_span": [10, 12]}
