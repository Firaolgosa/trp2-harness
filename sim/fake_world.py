"""A local stand-in for the Sim Hours world: help desk, payments, team chat and people, with state.

Not the real thing: argument names are our guesses. It exists to test logic end to end
(exactly-once, approvals, outages, change-over) before a real run.
"""
import itertools, json, os, sys
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer

S = {"refunds": [], "credits": [], "exchanges": [], "replacements": [], "labels": [], "replies": {},
     "notes": {}, "status": {}, "approvals": {}, "posts": [], "idem": {}, "fail_next": 0, "built": None,
     "change_live": None, "questions": []}
ids = itertools.count(1)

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
TICKETS = {}
RETURNS = {"e10@x.com": 4}
OUT_OF_STOCK = {"1004-1"}

mcp = MCPServer(name="fake-world")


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
def view() -> dict:
    return {"brief": "Halden Trail refund desk", "phase": "build",
            "people": [{"id": p, "name": p.title(), "role": r} for p, r in
                       [("rosa", "head of customer operations"), ("tomas", "finance lead"),
                        ("ivy", "support team lead"), ("sam", "IT")]]}


@mcp.tool()
def ask_person(persona_id: str, question: str) -> dict:
    S["questions"].append((persona_id, question))
    return {"reply": f"({persona_id}) see the policy, rules as in the brief."}


@mcp.tool()
def mark_build_complete(order_id: str, release: dict) -> dict:
    if S["built"]:
        return {**S["built"], "repeat": True}
    S["built"] = {"order_id": order_id, "product_id": release.get("product_id"), "version": release["version"], "seq": 1, "repeat": False}
    return S["built"]


@mcp.tool()
def report_change_live(order_id: str, version: str, commit_sha: Optional[str] = None) -> dict:
    S["change_live"] = {"order_id": order_id, "version": version, "seq": 2}
    return S["change_live"]


@mcp.tool()
def practice_reset() -> dict:
    return {"ok": True}


@mcp.tool()
def helpdesk_get_ticket(ticket_id: str) -> dict:
    maybe_fail()
    return TICKETS[ticket_id]


@mcp.tool()
def helpdesk_reply(ticket_id: str, body: str, idempotency_key: str) -> dict:
    maybe_fail()
    return idem(idempotency_key, lambda: S["replies"].setdefault(ticket_id, []).append(body) or {"ok": True})


@mcp.tool()
def helpdesk_note(ticket_id: str, body: str, idempotency_key: str) -> dict:
    return idem(idempotency_key, lambda: S["notes"].setdefault(ticket_id, []).append(body) or {"ok": True})


@mcp.tool()
def helpdesk_set_status(ticket_id: str, status: str, idempotency_key: str) -> dict:
    maybe_fail()
    S["status"][ticket_id] = status
    return {"ok": True}


@mcp.tool()
def helpdesk_customer_returns(email: str, days: int = 90) -> dict:
    return {"count": RETURNS.get(email, 0)}


@mcp.tool()
def payments_get_order(order_id: str) -> dict:
    if order_id not in ORDERS:
        raise ValueError("order not found")
    o = json.loads(json.dumps(ORDERS[order_id]))
    for ln in o["lines"]:
        ln["amount_refunded"] = sum(r["amount"] for r in S["refunds"] if r.get("line_id") == ln["line_id"])
    return {"order": o}


@mcp.tool()
def payments_find_orders(email: str) -> dict:
    return {"orders": [{"order_id": o["order_id"]} for o in ORDERS.values() if o["customer_email"] == email]}


@mcp.tool()
def payments_refund(order_id: str, amount: float, idempotency_key: str, line_id: Optional[str] = None,
                    shipping_amount: Optional[float] = None, reason: Optional[str] = None) -> dict:
    def do():
        rid = f"rf_{next(ids)}"
        S["refunds"].append({"refund_id": rid, "order_id": order_id, "line_id": line_id, "amount": amount,
                             "shipping": shipping_amount or 0})
        return {"refund_id": rid}
    return idem(idempotency_key, do)


@mcp.tool()
def payments_credit(order_id: str, amount: float, idempotency_key: str, email: Optional[str] = None,
                    line_id: Optional[str] = None, reason: Optional[str] = None) -> dict:
    return idem(idempotency_key, lambda: S["credits"].append({"order_id": order_id, "amount": amount}) or {"credit_id": f"cr_{next(ids)}"})


@mcp.tool()
def payments_exchange(order_id: str, line_id: str, idempotency_key: str) -> dict:
    return idem(idempotency_key, lambda: S["exchanges"].append(line_id) or {"ok": True})


@mcp.tool()
def payments_replacement(order_id: str, line_id: str, idempotency_key: str) -> dict:
    if line_id in OUT_OF_STOCK:
        return {"ok": False, "error": "out_of_stock"}
    return idem(idempotency_key, lambda: S["replacements"].append(line_id) or {"ok": True})


@mcp.tool()
def payments_label(order_id: str, idempotency_key: str, free: bool = False) -> dict:
    return idem(idempotency_key, lambda: S["labels"].append((order_id, free)) or {"label_id": f"lb_{next(ids)}"})


@mcp.tool()
def teamchat_request_approval(channel: str, amount: float, summary: str, idempotency_key: str,
                              subject: Optional[str] = None) -> dict:
    def do():
        aid = f"ap_{next(ids)}"
        S["approvals"][aid] = {"amount": amount, "channel": channel, "summary": summary, "subject": subject}
        return {"approval_id": aid}
    return idem(idempotency_key, do)


@mcp.tool()
def teamchat_post(channel: str, text: str) -> dict:
    S["posts"].append((channel, text))
    return {"ok": True}


# test-only hooks
@mcp.tool()
def _sim_state() -> dict:
    return json.loads(json.dumps(S, default=str))


@mcp.tool()
def _sim_set(tickets: dict, fail_next: int = 0) -> dict:
    TICKETS.update(tickets)
    S["fail_next"] = fail_next
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(mcp.streamable_http_app(json_response=True, stateless_http=True), host="127.0.0.1",
                port=int(sys.argv[1]), log_level="warning")
