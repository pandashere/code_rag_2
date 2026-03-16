from __future__ import annotations

from storage.metadata_db import MetadataDB


class _Cursor:
    def __init__(self, one=None, many=None):
        self._one = one
        self._many = many or []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._many


class _Conn:
    def __init__(self, one=None, many=None):
        self._one = one
        self._many = many or []
        self.closed = False

    def execute(self, _sql, _params):
        return _Cursor(one=self._one, many=self._many)

    def close(self):
        self.closed = True


def test_fetch_one_closes_connection():
    db = MetadataDB.__new__(MetadataDB)
    conn = _Conn(one={"value": 1})
    db.connect = lambda: conn

    assert db.fetch_one("SELECT 1") == {"value": 1}
    assert conn.closed is True


def test_fetch_all_closes_connection():
    db = MetadataDB.__new__(MetadataDB)
    conn = _Conn(many=[{"value": 1}, {"value": 2}])
    db.connect = lambda: conn

    assert db.fetch_all("SELECT 1") == [{"value": 1}, {"value": 2}]
    assert conn.closed is True
