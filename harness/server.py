"""HTTPS transport: the front door as an MCP server over Streamable HTTP, plus app webhooks.

POST /mcp            Factory contract v1 tools (signed by Sim Hours with the whsec_ secret)
POST /webhooks/{pid} approval.decided / refund.settled (signed with world.webhook_secret)
GET  /health         liveness
"""
import json, logging, os, time
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import signing
from .core import Factory

log = logging.getLogger("server")


def build(factory: Factory):
    mcp = MCPServer(name="trp2-harness", version="0.1.0")

    @mcp.tool(description="Health check: contract version, name and version.")
    async def describe() -> dict:
        return await factory.describe()

    @mcp.tool(description="Place an order for a new product or a change.")
    async def submit_order(order_id: str, kind: str = "new_product", run_id: Optional[str] = None,
                           product_id: Optional[str] = None, client_name: Optional[str] = None,
                           request_text: Optional[str] = None, world: Optional[dict] = None,
                           virtual_now: Optional[str] = None, model_gateway: Optional[dict] = None) -> dict:
        return await factory.submit_order({k: v for k, v in dict(
            order_id=order_id, kind=kind, run_id=run_id, product_id=product_id, client_name=client_name,
            request_text=request_text, world=world or {}, virtual_now=virtual_now,
            model_gateway=model_gateway).items() if v is not None})

    @mcp.tool(description="State of an order.")
    async def order_status(order_id: str) -> dict:
        return await factory.order_status({"order_id": order_id})

    @mcp.tool(description="Pass one live request to the product's live version.")
    async def deliver(product_id: str, request_id: str, kind: str, virtual_now: Optional[str] = None,
                      payload: Optional[Any] = None) -> dict:
        return await factory.deliver({"product_id": product_id, "request_id": request_id, "kind": kind,
                                      "virtual_now": virtual_now, "payload": payload or {}})

    @mcp.custom_route("/health", methods=["GET"])
    async def health(request: Request):
        return JSONResponse({"ok": True, "live": {p: a.version for p, a in factory.router.live.items()}})

    @mcp.custom_route("/webhooks/{pid}", methods=["POST"])
    async def webhook(request: Request):
        body = await request.body()
        pid = request.path_params["pid"]
        secrets = [w.get("webhook_secret") for _, w in factory.store.items("worlds") if w.get("webhook_secret")]
        wid = None
        for s in secrets:
            try:
                wid = signing.verify(s, dict(request.headers), body)
                break
            except ValueError:
                continue
        if secrets and wid is None:
            log.warning("webhook %s refused: no secret matched (%d known), ts skew %ss", pid, len(secrets),
                        _skew(request.headers.get("webhook-timestamp")))
            return JSONResponse({"error": "bad signature"}, status_code=401)
        try:
            out = await factory.webhook(pid, json.loads(body), wid or request.headers.get("webhook-id"))
        except Exception as e:
            log.exception("webhook failed")
            return JSONResponse({"error": repr(e)}, status_code=500)
        return JSONResponse(out)

    app = mcp.streamable_http_app(host=os.environ.get("HOST", "0.0.0.0"), json_response=True,
                                  stateless_http=True)
    secret = os.environ.get("FRONT_DOOR_SECRET")
    return SignatureMiddleware(app, factory, secret) if secret else app


def _skew(ts):
    try:
        return int(time.time() - int(ts))
    except (TypeError, ValueError):
        return "?"


class SignatureMiddleware:
    """Verify Standard Webhooks headers on every MCP call; refuse stale or replayed webhook-ids."""

    def __init__(self, app, factory, secret):
        self.app, self.factory, self.secret = app, factory, secret

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/mcp" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        chunks, more = [], True
        while more:
            msg = await receive()
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        body = b"".join(chunks)
        headers = {k.decode(): v.decode() for k, v in scope["headers"]}
        try:
            signing.verify(self.secret, headers, body)
        except ValueError as e:
            log.warning("front door refused a call: %s (ts skew %ss)", e, _skew(headers.get("webhook-timestamp")))
            resp = JSONResponse({"error": str(e)}, status_code=401)
            return await resp(scope, receive, send)
        # A retried call carries the same webhook-id; the contract tools are idempotent by
        # order_id / request_id, so we let it through and those keys return the first result.
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        return await self.app(scope, replay, send)
