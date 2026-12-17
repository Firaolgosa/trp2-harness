"""The Halden Trail refund desk: one running version of the product.

handle(delivery) -> {status, summary}; on_event(event) for approval.decided / refund.settled.
All side effects carry idempotency keys derived from the ticket and line (never the request id),
so a re-sent request, a retried call, a duplicate approval or a second version can't repeat them.
"""
import asyncio, contextvars, hashlib, json, logging, os
from datetime import date, datetime, timezone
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


def _ts(x) -> datetime:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _unwrap(x: Any, *keys):
    if isinstance(x, dict):
        for k in keys:
            if isinstance(x.get(k), (dict, list)):
                return x[k]
    return x


SHIP_IDS = {"SHIP", "SHIPPING", "shipping"}


def normalize_order(raw: Any, minor: bool = False) -> Optional[Order]:
    """Read an order in whatever shape the world sends. minor=True: integer money is in cents."""
    o = _unwrap(raw, "order")
    if not isinstance(o, dict) or not _g(o, "order_id", "id", "order_number"):
        return None
    raw_lines = _g(o, "lines", "items", "line_items", default=[]) or []
    if isinstance(raw_lines, dict):                       # {"L1": {...}, "SHIP": {...}}
        raw_lines = [{"line_id": k, **v} if isinstance(v, dict) else {"line_id": k} for k, v in raw_lines.items()]

    def amt(x, cents_hint=False):
        v = _dec(x)
        return v / 100 if (minor or cents_hint) else v

    lines, shipping = [], amt(_g(o, "shipping_fee", "shipping", "shipping_paid", "shipping_cents"),
                              "shipping_cents" in o)
    for i, ln in enumerate(raw_lines):
        if not isinstance(ln, dict):
            continue
        cents = "price_paid_cents" in ln
        lid = str(_g(ln, "line_id", "id", default=f"L{i+1}"))
        price = amt(_g(ln, "price_paid", "paid", "amount_paid", "price", "price_paid_cents"), cents)
        refunded = amt(_g(ln, "amount_refunded", "already_refunded", "refunded", "refunded_cents"), cents) \
            + amt(_g(ln, "credited", "amount_credited"), cents)
        if lid in SHIP_IDS or str(_g(ln, "sku", default="")).lower() in ("ship", "shipping"):
            shipping = price                              # shipping is its own line in some worlds
            continue
        parts = [KitPart(str(_g(p, "name", "part", "sku")), amt(_g(p, "list_price", "price"), cents))
                 for p in (_g(ln, "kit_parts", "parts", "components", default=[]) or []) if isinstance(p, dict)]
        lines.append(Line(lid, str(_g(ln, "name", "title", "product", "description", "sku", default="item")),
                          money(price), bool(_g(ln, "final_sale", "is_final_sale", default=False)),
                          money(refunded), parts))
    cust = _g(o, "customer", "customer_id", default="")
    return Order(str(_g(o, "order_id", "id", "order_number")),
                 str(_g(o, "customer_email", "email", default="")).lower(),
                 _date(_g(o, "delivered_at", "delivery_date", "delivered_on", "delivered")) or date.today(),
                 lines,
                 shipping_fee=money(shipping),
                 gift=bool(_g(o, "gift", "is_gift", "gift_order", default=False)),
                 open_dispute=bool(_g(o, "open_dispute", "dispute_open", "has_open_dispute", "dispute", default=False)),
                 customer_id=str(cust) if not isinstance(cust, dict) else str(_g(cust, "id", default="")))


ABSENT = ("not_found", "not found", "no such", "unknown_order", "unknown order", "does not exist", "no_order",
          "unknown_ticket", "invalid_order")


FINAL_TRY = contextvars.ContextVar("final_try", default=False)   # set per request by handle()


def _absent(e: Exception) -> bool:
    """True when the world says the thing does not exist (a fact); False for outages (retry).
    On the last background retry any lookup error counts as absent, so no ticket waits forever."""
    t = str(e).lower()
    if "run_ended" in t:
        return False
    return any(a in t for a in ABSENT) or FINAL_TRY.get()


class RefundDesk:
    product = "halden_trail"

    def __init__(self, version: str, world: World, store: Store, policy: Policy = POLICY_V1,
                 prior_policy: Optional[Policy] = None, effective_from: Optional[str] = None):
        self.version, self.world, self.store, self.policy = version, world, store, policy
        self.ticket_customer = {}
        self.approval_channel = None
        self.prior_policy, self.effective_from = prior_policy, effective_from
        self.order_locks: dict = {}

    async def health(self) -> bool:
        try:
            await self.world.list_tools()
            return True
        except Exception:
            return False

    def policy_for(self, handled_at: Optional[str]) -> Policy:
        """The policy in force when the ticket is handled. The change order says the new policy
        "starts now", so it applies to every ticket handled from then on, whenever it was opened."""
        if self.prior_policy and self.effective_from and handled_at and _ts(handled_at) < _ts(self.effective_from):
            return self.prior_policy
        return self.policy

    # ------------------------------------------------------------------ deliveries
    @property
    def minor(self) -> bool:
        """True when this world counts money in cents (integer amounts)."""
        sch = (self.world.schemas or {}).get(self.world.resolve("payments_refund") or "", {})
        a = sch.get("properties", {}).get("amount", {})
        return a.get("type") == "integer" or "minor" in str(a.get("description", "")).lower()

    def out(self, x):
        """An amount as this world wants it."""
        d = Decimal(str(x))
        return int((d * 100).quantize(Decimal("1"))) if self.minor else float(d)

    def norm(self, raw):
        return normalize_order(raw, self.minor)

    async def handle(self, d: dict) -> dict:
        FINAL_TRY.set(bool(d.get("_final_try")))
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
                ticket = await self.world.call("helpdesk_get_ticket", ticket_id=tid)
            except WorldError as e:
                if not _absent(e):
                    raise           # outage: defer and retry, never decide on an empty ticket
                log.warning("get_ticket: no such ticket %s: %s", tid, e)
        merged = _g(ticket, "merged_into") if isinstance(ticket, dict) else None
        if isinstance(ticket, dict) and isinstance(ticket.get("ticket"), dict):
            ticket = ticket["ticket"]
        if merged:
            return {"status": "handled", "summary": f"Ticket {tid} was merged into {merged}; handled there."}
        cust = _g(ticket, "customer", "customer_id")
        if cust and not isinstance(cust, dict):
            self.ticket_customer[tid] = str(cust)
        if _g(payload, "order_id") and not _g(ticket, "order_id"):
            ticket = {**ticket, "order_id": payload["order_id"]}
        text = "\n".join(str(_g(ticket, k, default="")) for k in ("subject", "body", "text", "message", "description")).strip()
        email = str(_g(ticket, "customer_email", "email", "from", "requester_email", default="")).lower()
        created = str(d.get("virtual_now") or _g(ticket, "created_at", "opened_at", default=""))

        order = await self.find_order(ticket, text, email)
        lock = self.order_locks.setdefault(order.order_id if order else tid, asyncio.Lock())
        async with lock:
            return await self._decide_and_act(tid, ticket, text, email, order, now, created)

    async def find_order(self, ticket: dict, text: str, email: str) -> Optional[Order]:
        hints = regex_hints(text)
        number = _g(ticket, "order_id", "order_number") or hints["order_number"]
        if number:
            try:
                o = self.norm(await self.world.call("payments_get_order", order_id=str(number)))
                if o:
                    return o
            except WorldError as e:
                if not _absent(e):
                    raise           # payments down is not "no such order": retry later
        
        for em in filter(None, {email, (hints["email"] or "").lower()}):
            try:
                res = await self.world.call("payments_find_orders", optional=True, email=em, query=em)
            except WorldError as e:
                if not _absent(e):
                    raise
                continue
            found = (_unwrap(res, "orders", "results") or []) if res is not None else []
            if isinstance(found, dict):
                found = [found]
            orders = []
            for f in found:
                oid = _g(f, "order_id", "id") if isinstance(f, dict) else f
                o = self.norm(f) if isinstance(f, dict) and _g(f, "lines", "items") else None
                if not o and oid:
                    try:
                        o = self.norm(await self.world.call("payments_get_order", order_id=str(oid)))
                    except WorldError as e:
                        if not _absent(e):
                            raise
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
                r = await self.world.call("helpdesk_customer_returns", optional=True, customer=order.customer_id or order.customer_email or email,
                                         email=order.customer_email or email, days=90)
                if r is not None:
                    lst = _unwrap(r, "returns", "results")
                    returns_90d = len(lst) if isinstance(lst, list) else int(_g(r, "count", "total", default=0) or 0)
            except (WorldError, ValueError, TypeError):
                pass
        policy = self.policy_for(created)
        facts, meta = await self.read_facts(tid, text, order, returns_90d, now, policy)

        # Consistency: the same ticket (or the same text on the same order) gets the same decision.
        sig = hashlib.sha256(f"{order.order_id if order else email}|{' '.join(text.split()).lower()}".encode()).hexdigest()[:16]
        prior = self.store.get("decided", tid) or self.store.get("decided_sig", sig)
        if prior:
            return {"status": prior["status"], "summary": prior["summary"] + " (repeat; no new action)"}

        # Decide once per ticket. A retry after a partial failure replays the saved plan: deciding
        # again would see our own refund in the order and reach a different, wrong answer.
        saved = self.load_plan(tid)
        if saved and saved.moves and order is None:
            # A saved money plan needs its order; never act on it blind. Retry when payments answer.
            raise WorldError("payments_get_order", {"code": "order_unavailable", "ticket": tid})
        decision = saved or await self.make_decision(tid, text, facts, order, now, policy)
        self.save_plan(tid, decision)
        result = await self.execute(tid, order, decision, facts, now, policy)
        rec = {"status": result["status"], "summary": result["summary"], "decision": decision.outcome,
               "rules": decision.rules, "total": str(decision.total), "policy": policy.version,
               "facts_source": meta["source"]}
        self.store.put("decided", tid, rec)
        self.store.put("decided_sig", sig, rec)
        return result

    # ------------------------------------------------------------------ decision points (overridable)
    async def read_facts(self, tid, text, order, returns_90d, now, policy):
        """Customer text -> structured facts (model with keyword fallback)."""
        return await extract(text, order, returns_90d)

    async def make_decision(self, tid, text, facts, order, now, policy) -> Decision:
        """Facts -> decision. Halden: pure rule code (engine.decide)."""
        return decide(facts, order, now, policy)

    async def redecide_without_replacement(self, tid, d, facts, order, now, policy) -> Decision:
        return decide(facts, order, now, policy)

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
            if not self.world.has("payments_replacement"):
                unavailable = True          # this world can't send replacements: refund instead (R3)
            for m in d.moves:
                if m.kind == "replacement" and not unavailable:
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
                d = await self.redecide_without_replacement(tid, d, facts, order, now, policy)
                self.save_plan(tid, d, replace=True)
                return await self.execute(tid, order, d, facts, now, policy)
            await self.label(tid, order, free=True, line_id=next((m.line_id for m in d.moves if m.line_id), None))
            await self.finish(tid, d)
            return {"status": "handled", "summary": self.summary(d)}

        if d.needs_approval:
            plan = {"ticket_id": tid, "order_id": order.order_id, "email": order.customer_email,
                    "customer": self.ticket_customer.get(tid) or order.customer_id,
                    "moves": [{"kind": m.kind, "line_id": m.line_id, "amount": str(m.amount), "note": m.note} for m in d.moves],
                    "reply": d.reply, "rules": d.rules, "note": d.note, "outcome": d.outcome,
                    "amount": str(d.approval_amount), "version": self.version}
            try:
                r = await self.request_approval(tid, d, policy, order)
            except WorldError as e:
                if "channel" not in str(e.payload).lower():
                    raise
                # No approval channel exists for us: never pay above the limit unapproved; a person decides.
                await self.world.call("helpdesk_note", optional=True, ticket_id=tid,
                                      text=f"{d.note} Approval could not be requested ({e.payload}); passed to the team (R10).",
                                      idempotency_key=self.key(tid, "note", "approval-failed"))
                await self.world.call("helpdesk_reply", ticket_id=tid,
                                      text="Thanks for your request. Because of the amount, our team needs to approve this refund, "
                                           "and they'll be in touch shortly.\n\nThis follows our returns policy (R10).\n\nHalden Trail Support",
                                      idempotency_key=self.key(tid, "reply", "approval-failed"))
                await self.world.call("helpdesk_set_status", ticket_id=tid, status="with_person",
                                      idempotency_key=self.key(tid, "status", "with_person"))
                return {"status": "handled", "summary": self.summary(d) + " Approval channel unavailable; passed to the team."}
            aid = str(_g(r, "approval_id", "id", default=r if isinstance(r, str) else ""))
            if not aid:
                raise WorldError("teamchat_request_approval", {"code": "no_approval_id", "reply": r})
            self.store.put("approvals", aid, plan)
            self.start_polling()
            await self.world.call("helpdesk_note", optional=True, ticket_id=tid, body=f"{d.note} Approval id {aid}. [v{self.version}]",
                                  idempotency_key=self.key(tid, "note", "approval"))
            early = self.store.get("approval_events", aid)
            if early:  # the decision arrived before we stored the plan
                await self.on_event(early, replay=True)
            return {"status": "deferred", "summary": self.summary(d) + f" Awaiting approval {aid}."}

        await self.apply_moves(tid, order.order_id if order else None, order.customer_email if order else None,
                               d.moves, d, customer=self.ticket_customer.get(tid) or (order.customer_id if order else ""))
        await self.finish(tid, d)
        return {"status": "handled", "summary": self.summary(d)}

    def channel_candidates(self, policy: Policy):
        name = policy.approval_channel
        bare = name.lstrip("#")
        return list(dict.fromkeys(filter(None, [
            self.store.get("channel", "approvals"), self.approval_channel,
            name, bare, "#" + bare, "approvals", "#approvals"])))

    async def request_approval(self, tid, d: Decision, policy: Policy, order: Order):
        """Ask for approval. The channel's spelling differs between worlds; each spelling gets its own
        idempotency key, or the world would replay the first failure for every later spelling."""
        last = None
        for ch in self.channel_candidates(policy):
            try:
                r = await self.world.call(
                    "teamchat_request_approval", channel=ch, amount=self.out(d.approval_amount),
                    reason=f"{d.note} Rules: {', '.join(d.rules)}."[:2000],
                    subject=f"Ticket {tid}: {d.outcome} ${d.approval_amount}"[:200], ticket_id=tid,
                    order_id=order.order_id, summary=f"{d.note} Rules: {', '.join(d.rules)}.",
                    idempotency_key=self.key(tid, "approval", ("hash-" if ch.startswith("#") else "") + ch.lstrip("#")))
                self.store.put("channel", "approvals", ch)
                return r
            except WorldError as e:
                last = e
                if "channel" not in str(e.payload).lower():
                    raise
        raise last

    async def apply_moves(self, tid, order_id, email, moves, d=None, customer=""):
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
                extra = {ship_field: self.out(ship)} if (ship_field and ship and first_refund) else {}
                await self.world.call("payments_refund", order_id=order_id, line_id=lid, amount=self.out(amt),
                                      reason="returns policy", idempotency_key=self.key(tid, "refund", lid), **extra)
                first_refund = False
            elif kind == "refund" and not lid and amt > 0 and not ship_field:
                try:
                    await self.world.call("payments_refund", order_id=order_id, line_id="SHIP", amount=self.out(amt),
                                          reason="original shipping fee (R5)", idempotency_key=self.key(tid, "refund", "shipping"))
                except WorldError as e:
                    await self.world.call("helpdesk_note", optional=True, ticket_id=tid, body=f"Shipping refund ${amt} failed: {e.payload}",
                                          idempotency_key=self.key(tid, "note", "shipfail"))
            elif kind == "credit":
                await self.world.call("payments_credit", order_id=order_id, email=email, customer=customer or email,
                                      line_id=lid, amount=self.out(amt),
                                      reason="returns policy", idempotency_key=self.key(tid, "credit", lid))
            elif kind == "exchange":
                await self.world.call("payments_exchange", order_id=order_id, line_id=lid,
                                      idempotency_key=self.key(tid, "exchange", lid))
            elif kind == "label":
                first = next(((x.line_id if hasattr(x, "line_id") else x["line_id"]) for x in moves
                              if (x.line_id if hasattr(x, "line_id") else x["line_id"])), None)
                await self.label(tid, None, free=True, order_id=order_id, line_id=lid or first)

    async def label(self, tid, order, free: bool, order_id=None, line_id=None):
        if line_id is None and order and order.lines:
            line_id = order.lines[0].line_id
        await self.world.call("payments_label", optional=True, order_id=order_id or order.order_id, free=free,
                              line_id=line_id, idempotency_key=self.key(tid, "label"))

    async def finish(self, tid, d: Decision):
        await self.world.call("helpdesk_note", optional=True, ticket_id=tid, body=f"{d.note} [policy v{d.policy_version}, app v{self.version}]",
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

    # ------------------------------------------------------------------ approval polling
    def start_polling(self):
        """Webhooks may be lost or unreachable (no public address in a sandbox). Poll pending
        approvals as a backup; on_event's first_time guard keeps it exactly-once either way."""
        if getattr(self, "_poller", None) is None and os.environ.get("APPROVAL_POLL_S", "20") != "0":
            self._poller = asyncio.create_task(self._poll_loop())

    async def _poll_loop(self):
        while True:
            await asyncio.sleep(float(os.environ.get("APPROVAL_POLL_S", "20")))
            try:
                await self.poll_approvals()
            except Exception as e:
                if "run_ended" in str(e):
                    return
                log.warning("approval poll failed: %r", e)

    async def poll_approvals(self):
        done = {k for k, _ in self.store.items("approvals_done")}
        for aid, plan in self.store.items("approvals"):
            if aid in done or not self.world.has("teamchat_get_approval"):
                continue
            r = await self.world.call("teamchat_get_approval", optional=True, attempts=2, approval_id=aid)
            a = r.get("approval", r) if isinstance(r, dict) else {}
            status = str(_g(a, "decision", "status", "state", default="")).lower() if isinstance(a, dict) else ""
            if status in ("approved", "rejected", "denied", "declined"):
                log.info("approval %s found %s by polling", aid, status)
                await self.on_event({"type": "approval.decided", "data": {
                    "approval_id": aid, "decision": "approved" if status == "approved" else "rejected",
                    "by": _g(a, "decided_by", "by", default="approver")}})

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
                    await self.apply_moves(tid, oid, plan["email"], plan["moves"], customer=plan.get("customer", ""))
                    await self.world.call("helpdesk_reply", ticket_id=tid, body=plan["reply"],
                                          idempotency_key=self.key(tid, "reply", plan["outcome"]))
                    await self.world.call("helpdesk_set_status", ticket_id=tid, status="solved",
                                          idempotency_key=self.key(tid, "status", "solved"))
                    self.store.put("approvals_done", aid, {"decision": "approved"})
                else:
                    await self.world.call("helpdesk_note", optional=True, ticket_id=tid,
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
    desk = RefundDesk(version, world, store, policy, prior, config.get("effective_from"))
    desk.approval_channel = config.get("approval_channel")
    return desk
