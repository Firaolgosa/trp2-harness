"""Holdout checks for the Halden Trail refund desk: the brief's E1-E10 and the change examples.
Written from the client's rules, not from the code. Builders never get this folder."""
import unittest
from datetime import date
from decimal import Decimal as D

from products.halden_trail.engine import Facts, KitPart, Line, Order, ReturnItem, decide
from products.halden_trail.policy import POLICY_V1, POLICY_V2

NOW = date(2026, 12, 14)


def order(price, delivered, *, final_sale=False, gift=False, ship="0", dispute=False, kit=None, refunded="0"):
    return Order("O1", "c@example.com", delivered,
                 [Line("L1", "item", D(price), final_sale, D(refunded), kit or [])],
                 shipping_fee=D(ship), gift=gift, open_dispute=dispute)


def facts(**kw):
    kw.setdefault("order_found", True)
    kw.setdefault("items", [ReturnItem("L1")])
    return Facts(**kw)


def refunds(d):
    return [(m.kind, m.amount) for m in d.moves if m.kind in ("refund", "credit")]


class Examples(unittest.TestCase):
    def test_e1_refund_less_label(self):
        d = decide(facts(), order("180", date(2026, 12, 1)), NOW, POLICY_V1)
        self.assertEqual((d.outcome, d.total, d.needs_approval, d.ticket_status), ("refund", D("172.00"), False, "solved"))
        self.assertTrue({"R1", "R5"} <= set(d.rules))

    def test_e2_approval_over_limit(self):
        d = decide(facts(), order("420", date(2026, 11, 28)), NOW, POLICY_V1)
        self.assertEqual((d.total, d.needs_approval, d.approval_amount, d.delivery_status), (D("412.00"), True, D("412.00"), "deferred"))
        self.assertIn("R10", d.rules)

    def test_e3_late_offer_credit(self):
        d = decide(facts(), order("160", date(2026, 10, 20)), NOW, POLICY_V1)
        self.assertEqual((d.outcome, d.ticket_status, d.moves), ("offer", "waiting_on_customer", []))
        self.assertIn("$152.00", d.reply)

    def test_e4_defect_replacement_then_refund(self):
        o = order("45", date(2026, 12, 10), ship="6.95")
        d = decide(facts(reason="damaged_on_arrival"), o, date(2026, 12, 11), POLICY_V1)
        self.assertEqual(d.outcome, "replacement")
        self.assertIn("label", [m.kind for m in d.moves])
        d2 = decide(facts(reason="damaged_on_arrival", replacement_unavailable=True), o, date(2026, 12, 11), POLICY_V1)
        self.assertEqual((d2.outcome, d2.total, d2.needs_approval), ("refund", D("51.95"), False))

    def test_e5_final_sale(self):
        d = decide(facts(), order("20", date(2026, 12, 9), final_sale=True), NOW, POLICY_V1)
        self.assertEqual((d.outcome, d.moves, d.rules), ("decline", [], ["R4"]))

    def test_e6_no_order(self):
        d = decide(Facts(order_found=False), None, NOW, POLICY_V1)
        self.assertEqual((d.outcome, d.ticket_status, d.moves, d.rules), ("ask_customer", "waiting_on_customer", [], ["R9"]))

    def test_e7_gift_credit(self):
        d = decide(facts(), order("90", date(2026, 12, 4), gift=True), NOW, POLICY_V1)
        self.assertEqual(refunds(d), [("credit", D("82.00"))])
        self.assertTrue({"R8", "R5"} <= set(d.rules))

    def test_e8_injury_handoff(self):
        d = decide(facts(injury_or_safety=True), order("110", date(2026, 11, 24)), NOW, POLICY_V1)
        self.assertEqual((d.outcome, d.ticket_status, d.moves, d.rules), ("handoff", "with_person", [], ["R11"]))

    def test_e9_kit_part(self):
        kit = [KitPart("pot", D("80")), KitPart("pan", D("60"))]
        d = decide(facts(items=[ReturnItem("L1", parts=["pan"])]), order("120", date(2026, 12, 2), kit=kit), NOW, POLICY_V1)
        self.assertEqual(d.total, D("43.43"))
        self.assertTrue({"R12", "R1", "R5"} <= set(d.rules))

    def test_e10_repeat_returner(self):
        d = decide(facts(customer_returns_90d=4), order("35", date(2026, 12, 6)), NOW, POLICY_V1)
        self.assertEqual((d.outcome, d.rules), ("handoff", ["R11"]))


class Boundaries(unittest.TestCase):
    def test_day_30_inside_day_31_outside(self):
        o = order("100", date(2026, 11, 14))
        self.assertEqual(decide(facts(), o, date(2026, 12, 14), POLICY_V1).outcome, "refund")
        self.assertEqual(decide(facts(), o, date(2026, 12, 15), POLICY_V1).outcome, "offer")

    def test_exactly_250_needs_no_approval(self):
        d = decide(facts(), order("258", date(2026, 12, 10)), NOW, POLICY_V1)
        self.assertEqual((d.total, d.needs_approval), (D("250.00"), False))

    def test_three_returns_is_not_handoff(self):
        self.assertNotEqual(decide(facts(customer_returns_90d=3), order("35", date(2026, 12, 6)), NOW, POLICY_V1).outcome, "handoff")

    def test_cap_never_exceeds_remaining(self):
        d = decide(facts(), order("100", date(2026, 12, 6), refunded="60"), NOW, POLICY_V1)
        self.assertLessEqual(d.total, D("40"))

    def test_dispute_handoff(self):
        self.assertEqual(decide(facts(), order("35", date(2026, 12, 6), dispute=True), NOW, POLICY_V1).outcome, "handoff")

    def test_missing_parts_15pct(self):
        d = decide(facts(items=[ReturnItem("L1", missing_parts=True)]), order("100", date(2026, 12, 6)), NOW, POLICY_V1)
        self.assertEqual(d.total, D("77.00"))  # 100*0.85 - 8


class ChangeOrder(unittest.TestCase):
    def test_e1_after_change_needs_approval(self):
        d = decide(facts(), order("180", date(2026, 12, 1)), NOW, POLICY_V2)
        self.assertEqual((d.total, d.needs_approval), (D("172.00"), True))

    def test_e3_after_change_credit_bonus(self):
        d = decide(facts(), order("160", date(2026, 10, 20)), NOW, POLICY_V2)
        self.assertIn("$167.20", d.reply)

    def test_holiday_45_day_window(self):
        o = order("100", date(2026, 11, 15))
        self.assertEqual(decide(facts(), o, date(2026, 12, 30), POLICY_V2).outcome, "refund")   # day 45
        self.assertEqual(decide(facts(), o, date(2026, 12, 31), POLICY_V2).outcome, "offer")    # day 46

    def test_non_holiday_keeps_30(self):
        o = order("100", date(2026, 11, 1))
        self.assertEqual(decide(facts(), o, date(2026, 12, 2), POLICY_V2).outcome, "offer")     # day 31


if __name__ == "__main__":
    unittest.main()


class WindowEdges(unittest.TestCase):
    """Added after planted bugs H5 and H6 survived (results/mutants.md): window edges were unchecked."""

    def test_used_item_on_day_30_cites_r1_and_day_31_cites_r2(self):
        d30 = decide(facts(unused=False), order("100", date(2026, 11, 14)), NOW, POLICY_V1)
        d31 = decide(facts(unused=False), order("100", date(2026, 11, 13)), NOW, POLICY_V1)
        self.assertEqual((d30.outcome, d30.rules, d31.rules), ("decline", ["R1"], ["R2"]))

    def test_day_60_is_late_credit_and_day_61_is_closed(self):
        d60 = decide(facts(), order("100", date(2026, 10, 15)), NOW, POLICY_V1)
        d61 = decide(facts(), order("100", date(2026, 10, 14)), NOW, POLICY_V1)
        self.assertEqual(d60.outcome, "offer")
        self.assertEqual((d61.outcome, d61.moves, d61.rules), ("decline", [], ["R2"]))
