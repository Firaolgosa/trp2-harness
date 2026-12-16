"""Durable state for exactly-once behaviour. SQLite, one file per harness instance.

- deliveries: first answer per request_id; a repeat returns it and changes nothing.
- seen: webhook-ids and event ids already acted on.
- effects: results of side-effecting world calls by idempotency key (our own second guard).
- kv: orders, pending approvals, release records.
"""
import json, sqlite3, threading, time
from typing import Any, Optional

SCHEMA = """
create table if not exists deliveries(request_id text primary key, product_id text, kind text,
  status text, version text, result text, virtual_now text, received_at real, answered_at real);
create table if not exists seen(key text primary key, at real);
create table if not exists effects(key text primary key, result text, at real);
create table if not exists kv(ns text, key text, value text, at real, primary key(ns, key));
"""


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("pragma journal_mode=wal")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()

    # deliveries
    def get_delivery(self, request_id: str) -> Optional[dict]:
        r = self.db.execute("select result from deliveries where request_id=? and result is not null",
                            (request_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def claim_delivery(self, request_id, product_id, kind, virtual_now) -> bool:
        """True if this call is the first for request_id."""
        with self.lock:
            cur = self.db.execute("insert or ignore into deliveries(request_id, product_id, kind, virtual_now, received_at)"
                                  " values(?,?,?,?,?)", (request_id, product_id, kind, virtual_now, time.time()))
            return cur.rowcount == 1

    def finish_delivery(self, request_id, result: dict):
        self.db.execute("update deliveries set status=?, version=?, result=?, answered_at=? where request_id=?",
                        (result.get("status"), result.get("served_by_version"), json.dumps(result),
                         time.time(), request_id))

    def release_claim(self, request_id):
        self.db.execute("delete from deliveries where request_id=? and result is null", (request_id,))

    def all_deliveries(self):
        cols = ["request_id", "product_id", "kind", "status", "version", "virtual_now", "received_at", "answered_at"]
        return [dict(zip(cols, r)) for r in self.db.execute(
            "select " + ",".join(cols) + " from deliveries order by received_at")]

    # dedupe
    def first_time(self, key: str) -> bool:
        cur = self.db.execute("insert or ignore into seen(key, at) values(?,?)", (key, time.time()))
        return cur.rowcount == 1

    def forget(self, key: str):
        self.db.execute("delete from seen where key=?", (key,))

    # side effects
    def effect(self, key: str) -> Optional[Any]:
        r = self.db.execute("select result from effects where key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else None

    def record_effect(self, key: str, result: Any):
        self.db.execute("insert or replace into effects(key, result, at) values(?,?,?)",
                        (key, json.dumps(result, default=str), time.time()))

    # kv
    def put(self, ns, key, value):
        self.db.execute("insert or replace into kv(ns,key,value,at) values(?,?,?,?)",
                        (ns, key, json.dumps(value, default=str), time.time()))

    def get(self, ns, key, default=None):
        r = self.db.execute("select value from kv where ns=? and key=?", (ns, key)).fetchone()
        return json.loads(r[0]) if r else default

    def items(self, ns):
        return [(k, json.loads(v)) for k, v in self.db.execute("select key, value from kv where ns=? order by at", (ns,))]


class ScopedStore:
    """One product's view of the store: its keys never meet another product's (ticket ids repeat across runs)."""

    def __init__(self, base: "Store", scope: str):
        self.base, self.scope = base, scope

    def _k(self, key):
        return f"{self.scope}|{key}"

    def put(self, ns, key, value):
        return self.base.put(ns, self._k(key), value)

    def get(self, ns, key, default=None):
        return self.base.get(ns, self._k(key), default)

    def items(self, ns):
        pre = self._k("")
        return [(k[len(pre):], v) for k, v in self.base.items(ns) if str(k).startswith(pre)]

    def first_time(self, key):
        return self.base.first_time(self._k(key))

    def forget(self, key):
        return self.base.forget(self._k(key))

    def effect(self, key):
        return self.base.effect(self._k(key))

    def record_effect(self, key, result):
        return self.base.record_effect(self._k(key), result)

    def __getattr__(self, name):
        return getattr(self.base, name)
