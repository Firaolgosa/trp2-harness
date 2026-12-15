"""Traffic routing by version (blue-green).

acquire() pins the live version for one request and counts it; switch() points new requests at the
new version at once, while requests already pinned to the old one finish there. No request is
dropped or served by a half-started version, and every result names the version that served it.
"""
import threading, time
from collections import defaultdict


class Router:
    def __init__(self, store):
        self.store = store
        self.live = {}                       # product_id -> app
        self.aliases = {}                    # other ids Sim Hours may use -> product_id
        self.refs = defaultdict(int)         # id(app) -> in-flight count
        self.lock = threading.Lock()

    def resolve(self, pid):
        pid = self.aliases.get(pid, pid)
        if pid in self.live:
            return pid
        if len(self.live) == 1:              # one product: route there whatever id was sent
            return next(iter(self.live))
        return None

    def acquire(self, pid):
        with self.lock:
            p = self.resolve(pid)
            if p is None:
                return None
            app = self.live[p]
            self.refs[id(app)] += 1
            return app

    def release(self, pid, app):
        with self.lock:
            if app is not None:
                self.refs[id(app)] -= 1

    def any_live(self):
        with self.lock:
            return next(iter(self.live.values()), None)

    def live_version(self, pid):
        p = self.resolve(pid)
        return self.live[p].version if p else None

    def switch(self, pid, app, aliases=()):
        with self.lock:
            old = self.live.get(pid)
            self.live[pid] = app
            for a in aliases:
                if a:
                    self.aliases[a] = pid
        self.store.put("live", pid, {"version": app.version, "at": time.time(),
                                      "previous": old.version if old else None})
        return old

    def drained(self, app):
        return self.refs[id(app)] <= 0
