"""Client for the world's MCP tools (world.mcp_url, Bearer factory_token or app_token).

- Reads each tool's input schema once and maps our argument names onto the schema's names
  (ticket_id -> id, body -> text, ...), so small naming differences between scenarios don't break us.
- Retries transient failures (503, timeouts) with backoff. Every changing call carries an
  idempotency_key, so a retry can never repeat a side effect.
- Logs every call to logs/world_calls.jsonl.
"""
import asyncio, json, logging, os, time
from typing import Any, Dict, Optional

from mcp import ClientSession
from contextlib import asynccontextmanager

from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

log = logging.getLogger("world")

ALIASES = {
    "ticket_id": ["ticket_id", "id", "ticket"],
    "order_id": ["order_id", "order_number", "order", "id"],
    "line_id": ["line_id", "line", "item_id", "sku"],
    "body": ["body", "text", "message", "content", "reply"],
    "email": ["email", "customer_email", "customer"],
    "amount": ["amount", "amount_usd", "value"],
    "idempotency_key": ["idempotency_key", "idempotencyKey", "key"],
    "status": ["status", "state"],
    "days": ["days", "window_days", "last_days"],
    "channel": ["channel", "channel_id"],
    "summary": ["summary", "description", "reason", "note"],
    "subject": ["subject", "title"],
    "reason": ["reason", "note", "memo"],
    "persona_id": ["persona_id", "person_id", "persona"],
    "question": ["question", "text"],
}

RETRYABLE = ("503", "unavailable", "timeout", "temporar", "try again", "rate")


def _parse(result) -> Any:
    sc = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if sc:
        return sc.get("result", sc) if isinstance(sc, dict) and list(sc) == ["result"] else sc
    texts = [c.text for c in (result.content or []) if getattr(c, "type", "") == "text"]
    joined = "\n".join(texts)
    try:
        return json.loads(joined)
    except Exception:
        return joined


class WorldError(Exception):
    def __init__(self, tool, payload):
        super().__init__(f"{tool}: {payload}")
        self.tool, self.payload = tool, payload


class World:
    def __init__(self, url: str, token: str, log_dir: str = "logs", label: str = "app"):
        self.url, self.token, self.label = url, token, label
        self.schemas: Optional[Dict[str, dict]] = None
        self.sem = asyncio.Semaphore(8)
        os.makedirs(log_dir, exist_ok=True)
        self.log_path = os.path.join(log_dir, "world_calls.jsonl")

    @asynccontextmanager
    async def _client(self):
        async with create_mcp_http_client(headers={"Authorization": f"Bearer {self.token}"}) as http:
            async with streamable_http_client(self.url, http_client=http) as streams:
                yield streams[0], streams[1], None

    async def list_tools(self) -> Dict[str, dict]:
        if self.schemas is None:
            async with self._client() as (r, w, _):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    tools = (await s.list_tools()).tools
            self.schemas = {t.name: (getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {}) for t in tools}
            self._log({"kind": "tools", "tools": {k: v for k, v in self.schemas.items()}})
        return self.schemas

    def map_args(self, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        props = (self.schemas or {}).get(tool, {}).get("properties")
        if not props:
            return {k: v for k, v in args.items() if v is not None}
        out = {}
        for k, v in args.items():
            if v is None:
                continue
            if k in props:
                out[k] = v
                continue
            for alt in ALIASES.get(k, []):
                if alt in props and alt not in out:
                    out[alt] = v
                    break
            else:
                log.debug("dropping arg %s for %s (schema has %s)", k, tool, list(props))
        return out

    async def call(self, tool: str, attempts: int = 6, **args) -> Any:
        await self.list_tools()
        mapped = self.map_args(tool, args)
        delay = 0.5
        for i in range(attempts):
            t0 = time.time()
            try:
                async with self.sem:
                    async with self._client() as (r, w, _):
                        async with ClientSession(r, w) as s:
                            await s.initialize()
                            res = await s.call_tool(tool, mapped)
                out = _parse(res)
                self._log({"tool": tool, "args": mapped, "ok": not _is_err(res), "out": out,
                           "ms": int((time.time() - t0) * 1000), "attempt": i})
                if _is_err(res):
                    if any(m in str(out).lower() for m in RETRYABLE) and i < attempts - 1:
                        await asyncio.sleep(delay); delay = min(delay * 2, 8); continue
                    raise WorldError(tool, out)
                return out
            except WorldError:
                raise
            except Exception as e:  # network / 503 at transport level
                self._log({"tool": tool, "args": mapped, "ok": False, "exc": repr(e), "attempt": i})
                if i == attempts - 1:
                    raise WorldError(tool, repr(e))
                await asyncio.sleep(delay); delay = min(delay * 2, 8)

    def _log(self, rec):
        rec.update(at=time.time(), world=self.label)
        with open(self.log_path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")


def _is_err(res) -> bool:
    return bool(getattr(res, "is_error", None) or getattr(res, "isError", None))
