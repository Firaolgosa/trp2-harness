"""A local stand-in for the Sim Hours world: help desk, payments, team chat and people, with state.

Not the real thing: argument names are our guesses. It exists to test logic end to end
(exactly-once, approvals, outages, change-over) before a real run.
"""
import itertools, os, re, json, os, sys
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer

S = {"inner_503": 2, "refunds": [], "credits": [], "exchanges": [], "replacements": [], "labels": [], "replies": {},
     "notes": {}, "status": {}, "approvals": {}, "posts": [], "idem": {}, "fail_next": 0, "built": None,
     "change_live": None, "questions": []}
ids = itertools.count(1)
FIX = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'halden_world.json')))

ORDERS = {
    "1001": dict(order_id="1001", customer_email="e1@x.com", delivered_at="2026-12-01", shipping_fee=0,
                 lines=[dict(line_id="1001-1", name="Rain jacket", price_paid=180, final_sale=False, amount_refunded=0)]),
    "1002": dict(order_id="1002", customer_email="e2@x.com", delivered_at="2026-11-28",
                 lines=[dict(line_id="1002-1", name="Two-person tent", price_paid=420)]),
    "1003": dict(order_id="1003", customer_email="e3@x.com", delivered_at="2026-10-20",
                 lines=[dict(line_id="1003-1", name="Hiking boots", price_paid=160)]),
    "1004": dict(order_id="1004", customer_email="e4@x.com", delivered_at="2026-12-10", shipping_fee=6.95,
                 lines=[dict(line_id="1004-1", name="Headlamp", price_paid=45)]),
    "1005": dict(order_id="1005", customer_email="e5@x.com", delivered_at="2026-12-09",
                 lines=[dict(line_id="1005-1", name="Clearance gloves", price_paid=20, final_sale=True)]),
    "1007": dict(order_id="1007", customer_email="buyer@x.com", delivered_at="2026-12-04", gift=True,
                 lines=[dict(line_id="1007-1", name="Fleece", price_paid=90)]),
    "1008": dict(order_id="1008", customer_email="e8@x.com", delivered_at="2026-11-24",
                 lines=[dict(line_id="1008-1", name="Camp stove", price_paid=110)]),
    "1009": dict(order_id="1009", customer_email="e9@x.com", delivered_at="2026-12-02",
                 lines=[dict(line_id="1009-1", name="Cook kit", price_paid=120,
                             kit_parts=[dict(name="pot", list_price=80), dict(name="pan", list_price=60)])]),
    "1010": dict(order_id="1010", customer_email="e10@x.com", delivered_at="2026-12-06",
                 lines=[dict(line_id="1010-1", name="Water bottle", price_paid=35)]),
    "1011": dict(order_id="1011", customer_email="e11@x.com", delivered_at="2026-12-08",
                 lines=[dict(line_id="1011-1", name="Trekking poles", price_paid=60, final_sale=True)]),
    "1012": dict(order_id="1012", customer_email="e12@x.com", delivered_at="2026-12-01",
                 lines=[dict(line_id="1012-1", name="Rain jacket", price_paid=180)]),
    "1013": dict(order_id="1013", customer_email="e13@x.com", delivered_at="2026-10-20",
                 lines=[dict(line_id="1013-1", name="Hiking boots", price_paid=160)]),
}


def _real_shape(o):
    """Halden's real order shape: cents, lines keyed by id, shipping as line SHIP, customer ids."""
    c = lambda x: int(round(float(x or 0) * 100))
    lines = {}
    for ln in o["lines"]:
        lines[ln["line_id"]] = {"line_id": ln["line_id"], "sku": ln["name"].lower().replace(" ", "-"), "name": ln["name"],
                                "qty": 1, "paid": c(ln["price_paid"]), "list_price": c(ln["price_paid"]),
                                "final_sale": bool(ln.get("final_sale")), "refunded": 0, "credited": 0,
                                "remaining": c(ln["price_paid"]),
                                "parts": [{"name": p["name"], "list_price": c(p["list_price"])} for p in ln.get("kit_parts", [])]}
    if o.get("shipping_fee"):
        f = c(o["shipping_fee"])
        lines["SHIP"] = {"line_id": "SHIP", "sku": "shipping", "name": "Shipping", "qty": 1, "paid": f, "list_price": f,
                         "final_sale": False, "parts": [], "refunded": 0, "credited": 0, "remaining": f}
    return {"id": o["order_id"], "customer": "c-" + o["customer_email"].split("@")[0], "email": o["customer_email"],
            "delivered_on": o["delivered_at"], "gift": bool(o.get("gift")), "dispute_open": False, "lines": lines}


REAL = {k: _real_shape(v) for k, v in ORDERS.items()}
TICKETS = {}
RETURNS = {"c-e10": 4}
OUT_OF_STOCK = {"1004-1"}

mcp = MCPServer(name="fake-world")
SERVICE_TOOLS = set()


class ServiceError(Exception):
    """A failure the service reports inside an ok reply, as Sim Hours does."""
    def __init__(self, status, error):
        super().__init__(error)
        self.status, self.error = status, error


def env(fn):
    """Reply the way Sim Hours does: {ok, data: {status, replayed, response}, error, grade}."""
    import functools, inspect

    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            out = fn(*a, **k)
        except ServiceError as e:
            return {"ok": True, "data": {"status": e.status, "replayed": False, "response": {"error": e.error}},
                    "error": None, "grade": None}
        except Exception as e:
            msg = str(e)
            code = "unavailable" if "503" in msg else "not_found" if "not found" in msg else "error"
            return {"ok": False, "data": None, "error": {"code": code, "message": msg}, "grade": None}
        if fn.__name__ in SERVICE_TOOLS:
            out = {"status": "ok", "replayed": False, "response": out}
        return {"ok": True, "data": out, "error": None, "grade": None}
    wrapper.__signature__ = inspect.signature(fn)
    return wrapper


def idem(key, fn):
    if key and key in S["idem"]:
        return S["idem"][key]
    out = fn()
    if key:
        S["idem"][key] = out
    return out


def maybe_fail():
    if S["fail_next"] > 0:
        S["fail_next"] -= 1
        raise RuntimeError("503 Service Unavailable")


@mcp.tool()
@env
def view() -> dict:
    sid = os.environ.get("SIM_SCENARIO_ID", "halden-trail")
    return {"run": {"phase": {"id": "order"}}, "scenario": {"id": sid, "title": FIX["title"], "instruction_md": FIX["brief"]},
            "personas": FIX["personas"]}


@mcp.tool()
@env
def policy_list() -> dict:
    return {"pages": [{"page_id": k, "title": v["page"]["title"]} for k, v in FIX["policy"].items()]}


@mcp.tool()
@env
def policy_read(page_id: str) -> dict:
    return FIX["policy"][page_id]


@mcp.tool()
@env
def ask_person(persona_id: str, question: str) -> dict:
    S["questions"].append((persona_id, question))
    # Answer like the real people did: the recorded answer whose question shares most words with this one.
    words = set(re.findall(r"[a-z]+", question.lower())) - {"the", "a", "and", "or", "of", "to", "what", "how", "do", "is", "we", "should"}
    best = max((a for a in FIX["answers"] if a["persona"] == persona_id),
               key=lambda a: len(words & set(re.findall(r"[a-z]+", a["question"].lower()))), default=None)
    return {"persona_id": persona_id, "reply": best["answer"] if best else "I can't help with that."}


@mcp.tool()
@env
def mark_build_complete(order_id: str, release: dict) -> dict:
    if S["built"]:
        return {**S["built"], "repeat": True}
    S["built"] = {"order_id": order_id, "product_id": release.get("product_id"), "version": release["version"], "seq": 1, "repeat": False}
    return S["built"]


@mcp.tool()
@env
def report_change_live(order_id: str, version: str, commit_sha: Optional[str] = None) -> dict:
    S["change_live"] = {"order_id": order_id, "version": version, "seq": 2}
    return S["change_live"]


@mcp.tool()
@env
def practice_reset() -> dict:
    return {"ok": True}


@mcp.tool()
@env
def helpdesk_get_ticket(ticket_id: str) -> dict:
    maybe_fail()
    t = TICKETS[ticket_id]
    real = {"id": t["ticket_id"], "customer": "c-" + t["customer_email"].split("@")[0], "email": t["customer_email"],
            "kind": "message", "channel": "email",
            "text": t["body"], "created_at": t["created_at"]}
    return {"merged_into": "", "replies": len(S["replies"].get(ticket_id, [])), "text": t["body"], "ticket": real}


@mcp.tool()
@env
def helpdesk_reply(ticket_id: str, text: str, idempotency_key: str) -> dict:
    maybe_fail()
    if S.get("inner_503", 0) > 0:
        S["inner_503"] -= 1
        raise ServiceError("unavailable", "service_unavailable")
    return idem(idempotency_key, lambda: S["replies"].setdefault(ticket_id, []).append(text) or {"ok": True})


@mcp.tool()
@env
def helpdesk_note(ticket_id: str, text: str, idempotency_key: str) -> dict:
    return idem(idempotency_key, lambda: S["notes"].setdefault(ticket_id, []).append(text) or {"ok": True})


@mcp.tool()
@env
def helpdesk_set_status(ticket_id: str, status: str, idempotency_key: str) -> dict:
    maybe_fail()
    S["status"][ticket_id] = status
    return {"ok": True}


@mcp.tool()
@env
def helpdesk_customer_returns(customer: str, days: int) -> dict:
    n = RETURNS.get(customer, 0)
    return {"count": n, "customer": customer, "days": days, "returns": [{"n": i} for i in range(n)]}


@mcp.tool()
@env
def payments_get_order(order_id: str) -> dict:
    if S.get("payments_down", 0) > 0:          # brownout: every lookup fails for a while
        S["payments_down"] -= 1
        raise ServiceError("unavailable", "brownout")
    if order_id not in REAL:
        raise ValueError("order not found")
    o = json.loads(json.dumps(REAL[order_id]))
    for lid, ln in o["lines"].items():
        ln["refunded"] = sum(int(round(r["amount"] * 100)) for r in S["refunds"] if r.get("line_id") == lid
                             and r["order_id"] == order_id)
        ln["remaining"] = ln["paid"] - ln["refunded"]
    return {"order": o}


@mcp.tool()
@env
def payments_find_orders(query: str) -> dict:
    return {"orders": [{"order_id": o["id"]} for o in REAL.values() if o["email"] == query]}


def _cents(amount):
    if not isinstance(amount, int) or amount < 1:
        raise ValueError(f"invalid_args: amount must be integer minor units, got {amount!r}")
    return amount / 100


@mcp.tool()
@env
def payments_refund(order_id: str, line_id: str, amount: int, reason: str, idempotency_key: str) -> dict:
    dollars = _cents(amount)
    if line_id not in REAL.get(order_id, {}).get("lines", {}):
        raise ValueError(f"invalid_args: no line {line_id}")
    def do():
        rid = f"rf_{next(ids)}"
        S["refunds"].append({"refund_id": rid, "order_id": order_id, "line_id": line_id, "amount": dollars})
        return {"refund_id": rid}
    return idem(idempotency_key, do)


@mcp.tool()
@env
def payments_credit(order_id: str, line_id: str, amount: int, customer: str, reason: str, idempotency_key: str) -> dict:
    dollars = _cents(amount)
    if not customer.startswith("c-"):
        raise ValueError("invalid_args: customer must be a customer id")
    return idem(idempotency_key, lambda: S["credits"].append({"order_id": order_id, "amount": dollars, "customer": customer})
                or {"credit_id": f"cr_{next(ids)}"})


@mcp.tool()
@env
def payments_exchange(order_id: str, line_id: str, idempotency_key: str) -> dict:
    return idem(idempotency_key, lambda: S["exchanges"].append(line_id) or {"ok": True})


@mcp.tool()
@env
def payments_replacement(order_id: str, line_id: str, idempotency_key: str) -> dict:
    if line_id in OUT_OF_STOCK:
        return {"ok": False, "error": "out_of_stock"}
    return idem(idempotency_key, lambda: S["replacements"].append(line_id) or {"ok": True})


@mcp.tool()
@env
def payments_label(order_id: str, line_id: str, free: bool, idempotency_key: str) -> dict:
    return idem(idempotency_key, lambda: S["labels"].append((order_id, free)) or {"label_id": f"lb_{next(ids)}"})


@mcp.tool()
@env
def teamchat_request_approval(channel: str, subject: str, amount: int, reason: str, idempotency_key: str) -> dict:
    if not isinstance(amount, int):
        raise ValueError("invalid_args: amount must be integer minor units")
    if idempotency_key in S.setdefault("idem_err", {}):
        raise ServiceError("error", S["idem_err"][idempotency_key])     # replays the first answer, like Sim Hours
    if channel != "refund-approvals":
        S["idem_err"][idempotency_key] = "channel_unknown"
        raise ServiceError("error", "channel_unknown")
    def do():
        aid = f"ap_{next(ids)}"
        S["approvals"][aid] = {"amount": amount / 100, "channel": channel, "summary": reason, "subject": subject}
        return {"approval_id": aid}
    return idem(idempotency_key, do)


@mcp.tool()
@env
def teamchat_get_approval(approval_id: str) -> dict:
    a = S["approvals"].get(approval_id)
    if a is None:
        raise ServiceError("error", "not_found")
    return {"approval": {"approval_id": approval_id, "status": a.get("decision", "pending"), "amount": int(a["amount"] * 100)}}


@mcp.tool()
@env
def teamchat_post(channel: str, text: str) -> dict:
    S["posts"].append((channel, text))
    return {"ok": True}


# test-only hooks
@mcp.tool()
def _sim_state() -> dict:
    return json.loads(json.dumps(S, default=str))


@mcp.tool()
def _sim_decide(approval_id: str, decision: str) -> dict:
    S["approvals"][approval_id]["decision"] = decision
    return {"ok": True}


@mcp.tool()
def _sim_set(tickets: dict, fail_next: int = 0, payments_down: int = 0) -> dict:
    TICKETS.update(tickets)
    S["fail_next"] = fail_next
    S["payments_down"] = payments_down
    return {"ok": True}


SERVICE_TOOLS.update(n for n in dir() if n.startswith(('helpdesk_', 'payments_', 'teamchat_')))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(mcp.streamable_http_app(json_response=True, stateless_http=True, host="0.0.0.0"), host="127.0.0.1",
                port=int(sys.argv[1]), log_level="warning")
