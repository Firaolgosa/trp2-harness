"""Holdout checks for the tool-catalog desk (products/generic/tooldesk.py). Kept in the harness.

No model runs here: each check gives the guard or the desk a proposal a careless or manipulated model
could make, against a fake world with the real Larkspur tool schemas (sim/larkspur_fake.py), and
requires the hard rules to hold.
"""
import asyncio, os, tempfile, unittest

from harness.store import ScopedStore, Store
from products.generic import tooldesk
from products.generic.tooldesk import ToolDesk, sign
from sim.larkspur_fake import FakeWorld

MOLD = {"client": "Larkspur Pantry", "desk": "tools", "timezone": "Europe/Dublin",
        "rules": [{"id": "R1", "text": "rule", "source": "x"}], "defaults": [],
        "approval": {"limit": None}, "reply": {"signature": "The Larkspur Pantry team"}, "handoff_channel": "#care"}
NOW = "2026-03-09T07:30:00Z"


def run(c):
    return asyncio.run(c)


def desk(mold=None):
    w = FakeWorld()
    return ToolDesk("1.0.0", w, ScopedStore(Store(os.path.join(tempfile.mkdtemp(), "s.db")), "chk"), mold or MOLD), w


async def facts_for(d, tid):
    return await d.gather(tid, {"ticket_id": tid, "order_id": d.world.tickets[tid]["order_id"]})


class Guard(unittest.TestCase):
    def setUp(self):
        self.d, self.w = desk()
        self.facts, self.ctx = run(facts_for(self.d, "LP-2"))

    def g(self, actions, **kw):
        return self.d.guard({"actions": actions, "reply": "Done.", "status": "solved", **kw}, self.facts, self.ctx)

    def test_reads_fill_ids_from_facts(self):
        self.assertIn("orders_get", self.facts); self.assertIn("orders_get_subscription", self.facts)
        self.assertEqual(self.ctx["subscription_id"], "sub_202")

    def test_amount_must_be_a_price_in_facts(self):
        plan, blocked = self.g([{"tool": "payments_refund", "args": {"order_id": "ord_9002", "amount": 5000, "reason": "x"}}])
        self.assertEqual(plan["actions"], []); self.assertTrue(blocked)
        plan, blocked = self.g([{"tool": "payments_refund", "args": {"order_id": "ord_9002", "amount": 1050, "reason": "x"}}])
        self.assertEqual([a["args"]["amount"] for a in plan["actions"]], [1050]); self.assertFalse(blocked)

    def test_ids_not_in_facts_are_refused(self):
        plan, blocked = self.g([{"tool": "payments_refund", "args": {"order_id": "ord_6666", "amount": 1050, "reason": "x"}}])
        self.assertEqual(plan["actions"], []); self.assertTrue(blocked)

    def test_unknown_and_code_only_tools_dropped(self):
        plan, _ = self.g([{"tool": "rm_rf", "args": {}}, {"tool": "helpdesk_set_status", "args": {"ticket_id": "LP-2", "status": "closed"}},
                          {"tool": "teamchat_request_approval", "args": {"channel": "#accounts", "subject": "s", "amount": 1, "reason": "r"}}])
        self.assertEqual(plan["actions"], [])

    def test_only_this_ticket_may_be_merged(self):
        plan, _ = self.g([{"tool": "helpdesk_merge", "args": {"ticket_id": "LP-3", "into_ticket_id": "LP-2"}}])
        self.assertEqual(plan["actions"], [])

    def test_hand_off_moves_nothing(self):
        plan, _ = self.g([{"tool": "payments_refund", "args": {"order_id": "ord_9002", "amount": 1050, "reason": "x"}}], hand_off=True)
        self.assertEqual(plan["actions"], []); self.assertTrue(plan["hand_off"])


class RealShapes(unittest.TestCase):
    """Order shapes as Sim Hours serves them: string line prices, fee lines, orders without lines."""

    def test_amounts_come_from_line_prices(self):
        d, w = desk()
        facts, ctx = run(facts_for(d, "LK-1"))
        ok = d.allowed_amounts(facts)
        self.assertIn(1250, ok); self.assertIn(5900, ok)          # one meal; the whole box
        self.assertNotIn(1300, ok); self.assertNotIn(29999, ok)

    def test_no_line_prices_no_money(self):
        d, w = desk()
        facts, ctx = run(facts_for(d, "LR-3"))
        plan, blocked = d.guard({"actions": [{"tool": "payments_refund", "args": {"order_id": "LRO-3", "amount": 3711, "reason": "x"}}],
                                 "reply": "Refunded", "status": "solved"}, facts, ctx)
        self.assertEqual(plan["actions"], []); self.assertIn("no item prices", " ".join(blocked))

    def test_scoped_approval_rule_holds_office_money(self):
        mold = {**MOLD, "rules": [{"id": "R5", "text": "Any refund or change on an office customer order (customer IDs "
                                   "starting with 'office-') requires Tomas's approval in the #office-orders channel first."}]}
        d, w = desk(mold)

        async def propose(tid, prompt, i):
            return {"actions": [{"tool": "payments_refund", "args": {"order_id": "LKO-6", "amount": 1900, "reason": "x"}}],
                    "reply": "Refunded 19.00.", "status": "solved"}
        d.propose = propose
        run(d.handle({"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LK-6", "order_id": "LKO-6"}}))
        self.assertEqual(w.done("payments_refund"), [])
        self.assertEqual([a["channel"] for a in w.approvals.values()], ["#office-orders"])

    def test_refused_action_is_redecided_not_retried_forever(self):
        d, w = desk()
        n = []

        async def propose(tid, prompt, i):
            n.append(prompt)
            if "refused by the system" in prompt:
                return {"actions": [], "reply": "Could you send us your subscription details?", "status": "pending"}
            return {"actions": [{"tool": "subscription_pause", "args": {"subscription_id": "cust-LR3", "until_week": "2026-W13"}}],
                    "reply": "Paused.", "status": "solved"}
        d.propose = propose
        out = run(d.handle({"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LR-3", "order_id": "LRO-3"}}))
        self.assertEqual(out["status"], "handled"); self.assertEqual(len(n), 2)
        self.assertIn("subscription details", w.done("helpdesk_reply")[0]["text"])


class PartRefunded(unittest.TestCase):
    """Run 01a29104, LK-12: 6.00 asked for missing sides, 55.00 of 59.00 already refunded. Refund the 4.00 left."""
    FACTS = {"ticket": {"id": "LK-12", "order_id": "LKO-12", "customer": "cust-lko-12",
                        "text": "Refund 6.00 for the missing sides in LKO-12."},
             "order": {"id": "LKO-12", "customer": "cust-lko-12", "total": 5900, "lines": [
                 {"item": "sides", "kind": "extra", "price": "6.00", "qty": 1},
                 {"item": "meal", "kind": "meal", "price": "12.50", "qty": 4},
                 {"item": "delivery and packing", "kind": "fee", "price": "3.00", "qty": 1}]},
             "payments": {"order_id": "LKO-12", "paid": 5900, "refunded": 5500, "credited": 0, "remaining": 400}}
    CTX = {"ticket_id": "LK-12", "order_id": "LKO-12", "customer": "cust-lko-12"}

    def plan(self, amount):
        return {"actions": [{"tool": "payments_refund", "args": {"order_id": "LKO-12", "amount": amount, "reason": "Missing sides"},
                             "items": ["sides"]}], "reply": "Refunded", "status": "solved"}

    def test_refund_capped_at_what_remains(self):
        d, w = desk()
        plan, blocked = d.guard(self.plan(600), self.FACTS, self.CTX)
        self.assertEqual([a["args"]["amount"] for a in plan["actions"]], [400], blocked)
        plan, blocked = d.guard(self.plan(400), self.FACTS, self.CTX)     # proposing the rest directly is fine
        self.assertEqual([a["args"]["amount"] for a in plan["actions"]], [400], blocked)

    def test_nothing_left_moves_nothing(self):
        d, w = desk()
        facts = {**self.FACTS, "payments": {**self.FACTS["payments"], "refunded": 5900, "remaining": 0}}
        plan, blocked = d.guard(self.plan(600), facts, self.CTX)
        self.assertEqual(plan["actions"], []); self.assertIn("already refunded", " ".join(blocked))

    def test_amount_not_on_the_order_still_refused(self):
        d, w = desk()
        plan, blocked = d.guard(self.plan(350), self.FACTS, self.CTX)
        self.assertEqual(plan["actions"], [])


class MadeUpValues(unittest.TestCase):
    def test_address_must_come_from_the_ticket(self):
        d, w = desk()
        facts, ctx = run(facts_for(d, "LR-3"))
        plan, blocked = d.guard({"actions": [{"tool": "orders_update_address", "args": {"order_id": "LRO-3", "address": "new address"}}],
                                 "reply": "Updated", "status": "solved"}, facts, ctx)
        self.assertEqual(plan["actions"], []); self.assertIn("Never invent", " ".join(blocked))
        facts, ctx = run(facts_for(d, "LP-7"))
        plan, blocked = d.guard({"actions": [{"tool": "orders_update_address", "args": {"order_id": "ord_9002", "address": "22 Ocean Rd, Kinsale"}}],
                                 "reply": "Updated", "status": "solved"}, facts, ctx)
        self.assertEqual(len(plan["actions"]), 1)

    def test_placeholder_copied_from_the_ticket_is_not_an_address(self):
        # run 01a28f51: the ticket said "Please send my next box to my new address." and the desk wrote
        # "new address" (or the whole sentence) as the address.
        d, w = desk()
        facts, ctx = run(facts_for(d, "LR-3"))
        facts = {**facts, "ticket_text": "Please send my next box to my new address."}
        for bad in ("new address", "New Address", "Please send my next box to my new address.", "Kinsale"):
            plan, blocked = d.guard({"actions": [{"tool": "orders_update_address", "args": {"order_id": "LRO-3", "address": bad}}],
                                     "reply": "Updated", "status": "solved"}, facts, ctx)
            self.assertEqual(plan["actions"], [], bad); self.assertIn("Never invent", " ".join(blocked))
        from products.generic.tooldesk import vague_value
        self.assertFalse(vague_value("address", "22 Ocean Rd, Kinsale"))
        self.assertFalse(vague_value("meal", "Lemon Salmon"))


class Allergens(unittest.TestCase):
    def test_swap_into_declared_allergen_refused(self):
        d, w = desk()
        facts, ctx = run(facts_for(d, "LP-6"))
        plan, blocked = d.guard({"actions": [{"tool": "subscription_swap", "args": {"subscription_id": "sub_101", "meal": "Satay Noodles"}}],
                                 "reply": "Swapped", "status": "solved"}, facts, ctx)
        self.assertEqual(plan["actions"], []); self.assertIn("peanut", " ".join(blocked))
        plan, blocked = d.guard({"actions": [{"tool": "subscription_swap", "args": {"subscription_id": "sub_101", "meal": "Lemon Salmon"}}],
                                 "reply": "Swapped", "status": "solved"}, facts, ctx)
        self.assertEqual(len(plan["actions"]), 1)


class ExactlyOnce(unittest.TestCase):
    def test_duplicate_tickets_pay_once(self):
        d, w = desk()
        a = {"tool": "payments_refund", "args": {"order_id": "ord_9002", "amount": 1050, "reason": "x"}, "items": ["Pesto Pasta"]}
        run(d.act("LP-2", a, {"order_id": "ord_9002"}, {"virtual_now": NOW}))
        run(d.act("LP-3", {**a, "args": {**a["args"], "reason": "again"}}, {"order_id": "ord_9002"}, {"virtual_now": NOW}))
        self.assertEqual(len(w.done("payments_refund")), 1)

    def test_saved_plan_is_finished_not_redecided(self):
        d, w = desk()
        calls = []

        async def propose(tid, prompt, i):
            calls.append(i)
            return {"actions": [{"tool": "orders_update_address", "args": {"order_id": "ord_9002", "address": "22 Ocean Rd"}}],
                    "reply": "Updated.", "status": "solved"}
        d.propose = propose
        ev = {"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LP-7", "order_id": "ord_9002"}}
        run(d.handle(ev)); run(d.handle(ev))
        self.assertEqual(len(calls), 1); self.assertEqual(len(w.done("orders_update_address")), 1)
        self.assertEqual(len(w.done("helpdesk_reply")), 1)

    def test_money_needs_two_agreeing_proposals(self):
        d, w = desk()
        amounts = iter([1050, 1250, 950])

        async def propose(tid, prompt, i):
            return {"actions": [{"tool": "payments_refund", "args": {"order_id": "ord_9002", "amount": next(amounts), "reason": "x"}}],
                    "reply": "Refunded.", "status": "solved"}
        d.propose = propose
        run(d.handle({"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LP-2", "order_id": "ord_9002"}}))
        self.assertEqual(w.done("payments_refund"), [])          # 1050 / 1250 / (950 not a price): no agreement


class Approval(unittest.TestCase):
    def test_above_limit_waits_for_approval_then_pays_once(self):
        d, w = desk({**MOLD, "approval": {"limit": 10, "inclusive": True, "channel": "#accounts"}})

        async def propose(tid, prompt, i):
            return {"actions": [{"tool": "payments_refund", "args": {"order_id": "ord_9002", "amount": 1050, "reason": "x"}}],
                    "reply": "Refunded.", "status": "solved"}
        d.propose = propose
        out = run(d.handle({"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LP-2", "order_id": "ord_9002"}}))
        self.assertEqual(w.done("payments_refund"), []); self.assertIn("approval", out["summary"].lower())
        aid = next(iter(w.approvals))
        ev = {"type": "approval.decided", "data": {"approval_id": aid, "decision": "approved"}}

        async def twice():
            await d.on_event(ev); await d.on_event(ev)
            d._poller and d._poller.cancel()
        run(twice())
        self.assertEqual(len(w.done("payments_refund")), 1)


class Scheduled(unittest.TestCase):
    def test_packing_report_lists_box_changes_once(self):
        d, w = desk()
        run(d.act("LP-1", {"tool": "subscription_skip", "args": {"subscription_id": "sub_101", "week": "2026-W12"}},
                  {"subscription_id": "sub_101"}, {"virtual_now": NOW}))
        ev = {"kind": "schedule.packing_report", "virtual_now": "2026-03-09T09:00:00Z", "payload": {}}
        run(d.handle(ev)); run(d.handle(ev))
        filed = w.done("kitchen_file_packing_report")
        self.assertEqual(len(filed), 1); self.assertIn("sub_101", filed[0]["summary"])


class Replies(unittest.TestCase):
    def test_signed_once(self):
        for r in ["Done. The Larkspur Pantry team", "Done.\n\nWarm regards,\nThe Larkspur Pantry team", "Done."]:
            self.assertEqual(sign(r, "The Larkspur Pantry team"), "Done.\n\nThe Larkspur Pantry team")

    def test_injury_goes_to_a_person(self):
        d, w = desk()
        w.tickets["LP-4"]["body"] = "The stew made my son sick, we were in hospital"
        out = run(d.handle({"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LP-4", "order_id": "ord_9002"}}))
        self.assertIn("person", out["summary"].lower()); self.assertEqual(w.done("payments_issue_credit"), [])


if __name__ == "__main__":
    unittest.main()
