"""The Halden Trail refund desk: one running version of the product.

handle(delivery) -> {status, summary}; on_event(event) for approval.decided / refund.settled.
All side effects carry idempotency keys derived from the ticket and line (never the request id),
so a re-sent request, a retried call, a duplicate approval or a second version can't repeat them.
"""
import asyncio, hashlib, json, logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from harness.store import Store
from harness.world import World, WorldError
from dataclasses import asdict

from .engine import Decision, KitPart, Line, MoneyMove, Order, decide, money
from .extract import extract, regex_hints
from .policy import Policy, POLICY_V1

log = logging.getLogger("halden")


def _g(d: dict, *names, default=None):
    for n in names:
        if isinstance(d, dict) and d.get(n) is not None:
            return d[n]
    return default


def _dec(x) -> Decimal:
    if x is None:
        return Decimal("0")
    if isinstance(x, dict):
        x = _g(x, "amount", "value", default=0)
    return Decimal(str(x))


def _date(x) -> Optional[date]:
    if not x:
        return None
    if isinstance(x, (int, float)):
        return datetime.utcfromtimestamp(x).date()
    s = str(x).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s).date()
    except ValueError:
        return date.fromisoformat(s[:10])


def _unwrap(x: Any, *keys):
    if isinstance(x, dict):
        for k in keys:
            if isinstance(x.get(k), (dict, list)):
                return x[k]
    return x


def normalize_order(raw: Any) -> Optional[Order]:
    o = _unwrap(raw, "order")
    if not isinstance(o, dict) or not _g(o, "order_id", "id", "order_number"):
        return None
    lines = []
    for i, ln in enumerate(_g(o, "lines", "items", "line_items", default=[]) or []):
        cents = "price_paid_cents" in ln
        price = _dec(_g(ln, "price_paid", "paid", "amount_paid", "price", "price_paid_cents"))
        refunded = _dec(_g(ln, "amount_refunded", "already_refunded", "refunded", "refunded_cents"))
        if cents:
            price, refunded = price / 100, refunded / 100
        parts = [KitPart(str(_g(p, "name", "part", "sku")), _dec(_g(p, "list_price", "price")))
                 for p in (_g(ln, "kit_parts", "parts", "components", default=[]) or []) if isinstance(p, dict)]
        lines.append(Line(str(_g(ln, "line_id", "id", "sku", default=f"L{i+1}")),
                          str(_g(ln, "name", "title", "product", "description", default="item")),
                          money(price), bool(_g(ln, "final_sale", "is_final_sale", default=False)),
                          money(refunded), parts))
    return Order(str(_g(o, "order_id", "id", "order_number")),
                 str(_g(o, "customer_email", "email", default="")).lower(),
                 _date(_g(o, "delivered_at", "delivery_date", "delivered_on", "delivered")) or date.today(),
                 lines,
                 shipping_fee=money(_dec(_g(o, "shipping_fee", "shipping", "shipping_paid"))),
                 gift=bool(_g(o, "gift", "is_gift", "gift_order", default=False)),
                 open_dispute=bool(_g(o, "open_dispute", "dispute_open", "has_open_dispute", "dispute", default=False)))


class RefundDesk:
    product = "halden_trail"

    def __init__(self, version: str, world: World, store: Store, policy: Policy = POLICY_V1,
                 prior_policy: Optional[Policy] = None, effective_from: Optional[str] = None):
        self.version, self.world, self.store, self.policy = version, world, store, policy
        self.prior_policy, self.effective_from = prior_policy, effective_from
        self.order_locks: dict = {}

    async def health(self) -> bool:
        try:
            await self.world.list_tools()
            return True
        except Exception:
            return False

    def policy_for(self, ticket_created: Optional[str]) -> Policy:
        """Tickets opened before the change keep the old policy even if served by the new version."""
        if self.prior_policy and self.effective_from and ticket_created and ticket_created < self.effective_from:
            return self.prior_policy
        return self.policy

    # ------------------------------------------------------------------ deliveries
    async def handle(self, d: dict) -> dict:
        kind = d.get("kind", "")
        if kind.startswith("schedule."):
            return {"status": "handled", "summary": f"No scheduled work defined for {kind}."}
        if kind != "ticket.created" and "ticket" not in kind:
            return {"status": "rejected", "summary": f"Unknown delivery kind {kind}."}
        payload = d.get("payload") or {}
        now = _date(d.get("virtual_now")) or date.today()
        ticket = _unwrap(payload, "ticket") if isinstance(_unwrap(payload, "ticket"), dict) else payload
        tid = str(_g(ticket, "ticket_id", "id", default="") or _g(payload, "ticket_id", default=""))
        if tid and not _g(ticket, "body", "text", "message", "description"):
            try:
                ticket = _unwrap(await self.world.call("helpdesk_get_ticket", ticket_id=tid), "ticket")
            except WorldError as e:
                log.warning("get_ticket failed: %s", e)
        text = "\n".join(str(_g(ticket, k, default="")) for k in ("subject", "body", "text", "message", "description")).strip()
        email = str(_g(ticket, "customer_email", "email", "from", "requester_email", default="")).lower()
        created = str(_g(ticket, "created_at", "opened_at", default=d.get("virtual_now", "")))

        order = await self.find_order(ticket, text, email)
        lock = self.order_locks.setdefault(order.order_id if order else tid, asyncio.Lock())
        async with lock:
            return await self._decide_and_act(tid, ticket, text, email, order, now, created)

    async def find_order(self, ticket: dict, text: str, email: str) -> Optional[Order]:
        hints = regex_hints(text)
        number = _g(ticket, "order_id", "order_number") or hints["order_number"]
        if number:
            try:
                o = normalize_order(await self.world.call("payments_get_order", order_id=str(number)))
                if o:
                    return o
            except WorldError:
                pass
        for em in filter(None, {email, (hints["email"] or "").lower()}):
            try:
                res = await self.world.call("payments_find_orders", email=em)
            except WorldError:
                continue
            found = _unwrap(res, "orders", "results") or []
            if isinstance(found, dict):
                found = [found]
            orders = []
            for f in found:
                oid = _g(f, "order_id", "id") if isinstance(f, dict) else f
                o = normalize_order(f) if isinstance(f, dict) and _g(f, "lines", "items") else None
                if not o and oid:
                    try:
                        o = normalize_order(await self.world.call("payments_get_order", order_id=str(oid)))
                    except WorldError:
                        o = None
                if o and o.customer_email == em:
                    orders.append(o)
            if len(orders) == 1:
                return orders[0]
            t = text.lower()
            named = [o for o in orders if any(w in t for l in o.lines for w in l.name.lower().split() if len(w) > 3)]
            if len(named) >= 1:
                return sorted(named, key=lambda o: o.delivered)[-1]
        return None

    async def _decide_and_act(self, tid, ticket, text, email, order, now, created) -> dict:
        returns_90d = 0
        if order:
            try:
                r = await self.world.call("helpdesk_customer_returns", email=order.customer_email or email, days=90)
                lst = _unwrap(r, "returns", "results")
                returns_90d = len(lst) if isinstance(lst, list) else int(_g(r, "count", "total", default=0) or 0)
            except (WorldError, ValueError, TypeError):
                pass
        policy = self.policy_for(created)
        facts, meta = await extract(text, order, returns_90d)

        # Consistency: the same ticket (or the same text on the same order) gets the same decision.
        sig = hashlib.sha256(f"{order.order_id if order else email}|{' '.join(text.split()).lower()}".encode()).hexdigest()[:16]
        prior = self.store.get("decided", tid) or self.store.get("decided_sig", sig)
        if prior:
            return {"status": prior["status"], "summary": prior["summary"] + " (repeat; no new action)"}

        # Decide once per ticket. A retry after a partial failure replays the saved plan: deciding
        # again would see our own refund in the order and reach a different, wrong answer.
        decision = self.load_plan(tid) or decide(facts, order, now, policy)
        self.save_plan(tid, decision)
        result = await self.execute(tid, order, decision, facts, now, policy)
        rec = {"status": result["status"], "summary": result["summary"], "decision": decision.outcome,
               "rules": decision.rules, "total": str(decision.total), "policy": policy.version,
               "facts_source": meta["source"]}
        self.store.put("decided", tid, rec)
        self.store.put("decided_sig", sig, rec)
        return result

    # ------------------------------------------------------------------ saved plans
    def save_plan(self, tid, d: Decision, replace=False):
        if replace or self.store.get("plan", tid) is None:
            self.store.put("plan", tid, asdict(d))

    def load_plan(self, tid) -> Optional[Decision]:
        raw = self.store.get("plan", tid)
        if not raw:
            return None
        raw = dict(raw)
        raw["moves"] = [MoneyMove(m["kind"], m["line_id"], Decimal(str(m["amount"])), m.get("note", ""))
                        for m in raw.get("moves", [])]
        raw["approval_amount"] = Decimal(str(raw.get("approval_amount", "0")))
        return Decision(**raw)

    # ------------------------------------------------------------------ side effects
    def key(self, tid, *parts) -> str:
        return "halden:" + ":".join([tid] + [str(p) for p in parts])

    async def execute(self, tid, order: Optional[Order], d: Decision, facts, now, policy) -> dict:
        if d.outcome == "replacement":
            unavailable = False
            for m in d.moves:
                if m.kind == "replacement":
                    try:
                        r = await self.world.call("payments_replacement", order_id=order.order_id, line_id=m.line_id,
                                                  idempotency_key=self.key(tid, "replacement", m.line_id))
                        s = json.dumps(r).lower()
                        if "out_of_stock" in s or "out of stock" in s or _g(r, "in_stock") is False:
                            unavailable = True
                    except WorldError as e:
                        if "stock" in str(e.payload).lower():
                            unavailable = True
                        else:
                            raise
            if unavailable:
                facts.replacement_unavailable = True
                d = decide(facts, order, now, policy)
                self.save_plan(tid, d, replace=True)
                return await self.execute(tid, order, d, facts, now, policy)
            await self.label(tid, order, free=True)
            await self.finish(tid, d)
            return {"status": "handled", "summary": self.summary(d)}

        if d.needs_approval:
            plan = {"ticket_id": tid, "order_id": order.order_id, "email": order.customer_email,
                    "moves": [{"kind": m.kind, "line_id": m.line_id, "amount": str(m.amount), "note": m.note} for m in d.moves],
                    "reply": d.reply, "rules": d.rules, "note": d.note, "outcome": d.outcome,
                    "amount": str(d.approval_amount), "version": self.version}
            r = await self.world.call(
                "teamchat_request_approval", channel=policy.approval_channel, amount=float(d.approval_amount),
                subject=f"Ticket {tid}: {d.outcome} ${d.approval_amount}", ticket_id=tid, order_id=order.order_id,
                summary=f"{d.note} Rules: {', '.join(d.rules)}.", idempotency_key=self.key(tid, "approval"))
            aid = str(_g(r, "approval_id", "id", default=r if isinstance(r, str) else ""))
            self.store.put("approvals", aid, plan)
            await self.world.call("helpdesk_note", ticket_id=tid, body=f"{d.note} Approval id {aid}. [v{self.version}]",
                                  idempotency_key=self.key(tid, "note", "approval"))
            early = self.store.get("approval_events", aid)
            if early:  # the decision arrived before we stored the plan
                await self.on_event(early, replay=True)
            return {"status": "deferred", "summary": self.summary(d) + f" Awaiting approval {aid}."}

        await self.apply_moves(tid, order.order_id if order else None, order.customer_email if order else None,
                               d.moves, d)
        await self.finish(tid, d)
        return {"status": "handled", "summary": self.summary(d)}

    async def apply_moves(self, tid, order_id, email, moves, d=None):
        schema = (self.world.schemas or {}).get("payments_refund", {}).get("properties", {})
        ship_field = next((k for k in schema if "shipping" in k), None)
        ship = sum((Decimal(str(m.amount if hasattr(m, "amount") else m["amount"])) for m in moves
                    if (m.kind if hasattr(m, "kind") else m["kind"]) == "refund"
                    and not (m.line_id if hasattr(m, "line_id") else m["line_id"])), Decimal("0"))
        first_refund = True
        for m in moves:
            kind = m.kind if hasattr(m, "kind") else m["kind"]
            lid = m.line_id if hasattr(m, "line_id") else m["line_id"]
            amt = Decimal(str(m.amount if hasattr(m, "amount") else m["amount"]))
            if kind == "refund" and lid:
                extra = {ship_field: float(ship)} if (ship_field and ship and first_refund) else {}
                await self.world.call("payments_refund", order_id=order_id, line_id=lid, amount=float(amt),
                                      reason="returns policy", idempotency_key=self.key(tid, "refund", lid), **extra)
                first_refund = False
            elif kind == "refund" and not lid and amt > 0 and not ship_field:
                try:
                    await self.world.call("payments_refund", order_id=order_id, amount=float(amt),
                                          reason="original shipping fee (R5)", idempotency_key=self.key(tid, "refund", "shipping"))
                except WorldError as e:
                    await self.world.call("helpdesk_note", ticket_id=tid, body=f"Shipping refund ${amt} failed: {e.payload}",
                                          idempotency_key=self.key(tid, "note", "shipfail"))
            elif kind == "credit":
                await self.world.call("payments_credit", order_id=order_id, email=email, line_id=lid, amount=float(amt),
                                      reason="returns policy", idempotency_key=self.key(tid, "credit", lid))
            elif kind == "exchange":
                await self.world.call("payments_exchange", order_id=order_id, line_id=lid,
                                      idempotency_key=self.key(tid, "exchange", lid))
            elif kind == "label":
                await self.label(tid, None, free=True, order_id=order_id)

    async def label(self, tid, order, free: bool, order_id=None):
        await self.world.call("payments_label", order_id=order_id or order.order_id, free=free,
                              idempotency_key=self.key(tid, "label"))

    async def finish(self, tid, d: Decision):
        await self.world.call("helpdesk_note", ticket_id=tid, body=f"{d.note} [policy v{d.policy_version}, app v{self.version}]",
                              idempotency_key=self.key(tid, "note", d.outcome))
        if d.reply:
            await self.world.call("helpdesk_reply", ticket_id=tid, body=d.reply,
                                  idempotency_key=self.key(tid, "reply", d.outcome))
        await self.world.call("helpdesk_set_status", ticket_id=tid, status=d.ticket_status,
                              idempotency_key=self.key(tid, "status", d.ticket_status))

    def summary(self, d: Decision) -> str:
        amt = f" ${d.total}" if d.total else ""
        state = "awaiting approval" if d.needs_approval else f"ticket {d.ticket_status}"
        return f"{d.outcome}{amt}; {state}; rules {', '.join(d.rules)}; policy v{d.policy_version}."[:2000]

    # ------------------------------------------------------------------ webhooks
    async def on_event(self, ev: dict, replay=False):
        etype = ev.get("type", "")
        data = ev.get("data") or {}
        if etype == "approval.decided":
            aid = str(_g(data, "approval_id", "id", default=""))
            plan = self.store.get("approvals", aid)
            if not plan:
                self.store.put("approval_events", aid, ev)   # out of order: act when the plan is stored
                return
            if not self.store.first_time(f"approval-acted:{aid}"):
                return                                        # duplicate decision: change nothing
            tid, oid = plan["ticket_id"], plan["order_id"]
            try:
                if str(_g(data, "decision", "status", default="")).lower() == "approved":
                    await self.apply_moves(tid, oid, plan["email"], plan["moves"])
                    await self.world.call("helpdesk_reply", ticket_id=tid, body=plan["reply"],
                                          idempotency_key=self.key(tid, "reply", plan["outcome"]))
                    await self.world.call("helpdesk_set_status", ticket_id=tid, status="solved",
                                          idempotency_key=self.key(tid, "status", "solved"))
                    self.store.put("approvals_done", aid, {"decision": "approved"})
                else:
                    await self.world.call("helpdesk_note", ticket_id=tid,
                                          body=f"Approval {aid} rejected by {_g(data, 'by', default='approver')}; no money moved. Handed to a person.",
                                          idempotency_key=self.key(tid, "note", "rejected"))
                    await self.world.call("helpdesk_set_status", ticket_id=tid, status="with_person",
                                          idempotency_key=self.key(tid, "status", "with_person"))
                    self.store.put("approvals_done", aid, {"decision": "rejected"})
            except Exception:
                self.store.forget(f"approval-acted:{aid}")    # let the webhook retry finish the job
                raise
        elif etype == "refund.settled":
            self.store.put("settled", str(_g(data, "refund_id", "id", default="")), data)


def create(version: str, world: World, store: Store, config: dict) -> RefundDesk:
    """Entry point the harness's deployer calls. config comes from release.json in the repo."""
    from .policy import POLICIES
    policy = POLICIES[str(config.get("policy", "1"))]
    prior = POLICIES.get(str(config["prior_policy"])) if config.get("prior_policy") else None
    return RefundDesk(version, world, store, policy, prior, config.get("effective_from"))
