"""The factory: Factory contract v1 behind any transport (relay or HTTPS).

describe / submit_order / order_status / deliver, plus webhooks to live apps.
Transport code calls these methods; nothing here knows how a call arrived.
"""
import asyncio, json, logging, os, subprocess, sys, time
from typing import Any, Dict, Optional

from .store import Store
from .world import RunEnded, World, WorldError
from . import ledger
from .router import Router

log = logging.getLogger("factory")

NAME = "trp2-harness"
VERSION = "0.1.0"
DELIVER_BUDGET_S = float(os.environ.get("DELIVER_BUDGET_S", "50"))   # answer well inside the 60 s default


def clean(d):
    """Contract replies carry no null fields: an absent optional field, never null."""
    return {k: v for k, v in d.items() if v is not None} if isinstance(d, dict) else d


class Factory:
    def __init__(self, root: str = "."):
        self.root = os.path.abspath(root)
        os.makedirs(os.path.join(self.root, "state"), exist_ok=True)
        self.store = Store(os.path.join(self.root, "state", "harness.db"))
        self.router = Router(self.store)
        self.tasks: Dict[str, asyncio.Task] = {}
        self.inflight: Dict[str, asyncio.Future] = {}
        self.killed = False

    # ------------------------------------------------------------------ contract
    async def describe(self) -> dict:
        from .builders import HARNESSES, MODELS
        out = {"contract_version": "1", "name": NAME, "version": VERSION,
               "harnesses": list(HARNESSES), "models": list(MODELS)}
        if os.environ.get("HARNESS_REPO_URL"):
            out["repo_url"] = os.environ["HARNESS_REPO_URL"]
        return out

    @staticmethod
    def _run_of(args) -> str:
        return str(args.get("run_id") or args.get("_run") or "")

    def _order_key(self, args) -> str:
        oid, run = str(args["order_id"]), self._run_of(args)
        if run:
            return f"{run}:{oid}"
        return self.store.get("orders_latest", oid) or oid

    async def submit_order(self, args: dict) -> dict:
        oid = str(args["order_id"])
        key = self._order_key(args)
        existing = self.store.get("orders", key)
        if existing:   # same order_id: return the first answer, word for word
            return existing.get("reply") or clean({"accepted": True, "product_id": existing.get("product_id")})
        kind = args.get("kind", "new_product")
        product_id = args.get("product_id") or (self._product_id_for(args) if kind == "new_product" else None)
        rec = {**args, "product_id": product_id, "state": "queued", "stage": None, "note": None,
               "release": None, "received_at": time.time()}
        reply = clean({"accepted": True, "product_id": product_id, "message": f"{kind} order accepted"})
        rec["reply"] = reply              # stored before any await, so a concurrent repeat sees it
        self.store.put("orders", key, rec)
        self.store.put("orders_latest", oid, key)
        self.store.put("worlds", args.get("run_id") or oid, args.get("world", {}))
        gw = args.get("model_gateway") or (args.get("world") or {}).get("model_gateway")
        if isinstance(gw, dict):
            await self._use_gateway(gw)
        self.tasks[oid] = asyncio.create_task(self._run_order(oid))
        return reply

    async def _use_gateway(self, gw: dict):
        """Sim Hours meters cost only for model calls through its gateway. When an order brings one, every
        model call from then on goes through it."""
        g = lambda *ks: next((str(gw[k]) for k in ks if gw.get(k)), None)
        base = g("openai_base_url", "base_url", "url", "endpoint")
        key = g("api_key", "key", "token", "app_token")
        if not base or not key:
            log.warning("model_gateway without a base url or key; fields: %s", sorted(gw))
            return
        os.environ["SIMHOURS_MODEL_OPENAI_BASE_URL"], os.environ["SIMHOURS_MODEL_API_KEY"] = base, key
        if g("model"):
            os.environ["SIMHOURS_MODEL"] = g("model")
        from . import llm
        try:
            info = await llm.configure()
            log.info("model service: Sim Hours gateway %s, model %s", info.get("base"), info.get("model"))
        except Exception as e:
            log.warning("model_gateway could not be used: %s", e)

    async def order_status(self, args: dict) -> dict:
        rec = self.store.get("orders", self._order_key(args))
        if not rec:
            return {"state": "failed", "note": "unknown order_id"}
        out = {"state": rec["state"]}
        for k in ("stage", "note", "release"):
            if rec.get(k):
                out[k] = rec[k]
        return out

    async def deliver(self, args: dict) -> dict:
        rid = str(args["request_id"])
        dkey = f"{args.get('product_id')}|{rid}"     # request ids repeat across runs
        first = self.store.get_delivery(dkey)
        if first:
            return first
        if dkey in self.inflight:                      # a retry while the first is still running
            try:
                return await asyncio.wait_for(asyncio.shield(self.inflight[dkey]), DELIVER_BUDGET_S)
            except asyncio.TimeoutError:
                return {"request_id": rid, "status": "deferred", "summary": "still in progress"}
        if not self.store.claim_delivery(dkey, args.get("product_id"), args.get("kind"), args.get("virtual_now")):
            await asyncio.sleep(0.5)
            return self.store.get_delivery(dkey) or {"request_id": rid, "status": "deferred", "summary": "in progress"}

        fut = asyncio.get_running_loop().create_future()
        self.inflight[dkey] = fut
        task = asyncio.create_task(self._serve(rid, args))
        try:
            result = await asyncio.wait_for(asyncio.shield(task), DELIVER_BUDGET_S)
        except asyncio.TimeoutError:
            result = clean({"request_id": rid, "status": "deferred",
                            "served_by_version": self.router.live_version(args.get("product_id")),
                            "summary": "Accepted; finishing in the background."})
            ledger.delivery_event(rid, "timeout_deferred")
        self.store.finish_delivery(dkey, result)
        ledger.record_delivery(args, result)
        if not fut.done():
            fut.set_result(result)
        self.inflight.pop(dkey, None)
        return result

    async def _serve(self, rid: str, args: dict) -> dict:
        pid = args.get("product_id")
        app = self.router.acquire(pid)                # pins one version for the whole request
        if app is None:
            return {"request_id": rid, "status": "rejected", "summary": f"no live version for {pid}"}
        t0 = time.time()
        try:
            for attempt in range(3):
                try:
                    out = await app.handle(args)
                    break
                except RunEnded:
                    out = {"status": "rejected", "summary": "The run has ended; nothing done."}
                    break
                except WorldError as e:
                    log.warning("deliver %s attempt %d failed: %s", rid, attempt, e)
                    if attempt == 2:
                        out = {"status": "deferred", "summary": f"World error, will retry: {str(e)[:300]}"}
                        asyncio.create_task(self._retry_later(app, args))
                    else:
                        await asyncio.sleep(2 * (attempt + 1))
                except Exception as e:  # never let one ticket take the door down
                    log.exception("deliver %s crashed", rid)
                    out = {"status": "deferred", "summary": f"Internal error; handed for retry: {e!r}"[:2000]}
                    asyncio.create_task(self._retry_later(app, args))
                    break
        finally:
            self.router.release(pid, app)
        ledger.delivery_event(rid, f"served in {int((time.time() - t0) * 1000)} ms by v{app.version}")
        return {"request_id": rid, "status": out["status"], "served_by_version": app.version,
                "summary": out.get("summary", "")[:2000]}

    async def _retry_later(self, app, args, tries=5):
        for i in range(tries):
            await asyncio.sleep(10 * (i + 1))
            try:
                await app.handle({**args, "_final_try": i == tries - 1})
                return
            except RunEnded:
                return                                  # the run is over: stop retrying
            except Exception as e:
                log.warning("background retry %s failed: %r", args.get("request_id"), e)

    async def webhook(self, product_id: Optional[str], event: dict, webhook_id: Optional[str]) -> dict:
        if webhook_id and not self.store.first_time(f"webhook:{webhook_id}"):
            return {"ok": True, "duplicate": True}
        app = self.router.acquire(product_id) or self.router.any_live()
        if app is None:
            if webhook_id:
                self.store.forget(f"webhook:{webhook_id}")
            raise RuntimeError("no live app for webhook")
        try:
            await app.on_event(event)
        except Exception:
            if webhook_id:
                self.store.forget(f"webhook:{webhook_id}")   # let the sender's retry try again
            raise
        finally:
            self.router.release(product_id, app)
        ledger.webhook_event(webhook_id, event)
        return {"ok": True}

    # ------------------------------------------------------------------ orders
    def _product_id_for(self, args) -> str:
        name = (args.get("client_name") or "product").lower()
        slug = "".join(c if c.isalnum() else "-" for c in name).strip("-")[:40]
        run = self._run_of(args).replace("-", "")
        tag = run[-6:] if run else str(args["order_id"])[-6:]
        return f"{slug}-{tag}"

    def _key_for(self, oid):
        return self.store.get("orders_latest", oid) or oid

    def _set(self, oid, **kw):
        key = self._key_for(oid)
        rec = self.store.get("orders", key)
        rec.update(kw)
        self.store.put("orders", key, rec)
        return rec

    async def _run_order(self, oid: str):
        from .pipeline import run_new_product, run_change
        rec = self.store.get("orders", self._key_for(oid))
        try:
            if rec.get("kind") == "change":
                await run_change(self, oid, rec)
            else:
                await run_new_product(self, oid, rec)
        except Exception as e:
            log.exception("order %s failed", oid)
            self._set(oid, state="failed", note=f"{type(e).__name__}: {e}"[:500])
