"""Holdout checks for any generic (mold-driven) product. Kept in the harness, never copied to a product.

The model's proposals are untrusted. These checks feed the guard proposals a careless or manipulated
model could produce and require that the hard rules still hold. Money-moving checks run twice
(different orders of the same moves) so a pass is not an accident of ordering.
"""
import json, os, unittest
from datetime import date
from decimal import Decimal

from products.generic.engine import Line, Order, KitPart
from products.generic.guard import Limits, guard

D = Decimal
LIM = Limits(approval_limit=D("250"), inclusive=False, signature="Acme Support", policy_version="1",
             rule_ids=[f"R{i}" for i in range(1, 15)], handoff_rule="R11", approval_rule="R10", identify_rule="R9")


def order(**kw):
    base = dict(order_id="O1", customer_email="a@x.com", delivered=date(2026, 12, 1),
                lines=[Line("L1", "Jacket", D("180.00")), Line("L2", "Tent", D("420.00"), already_refunded=D("100.00"))],
                shipping_fee=D("6.95"))
    base.update(kw)
    return Order(**base)


class Identification(unittest.TestCase):
    def test_no_order_no_money(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "amount": 180}]}, None, "refund pls", LIM)
        self.assertEqual((d.outcome, d.ticket_status, d.moves), ("ask_customer", "waiting_on_customer", []))
        self.assertIn("R9", d.rules)


class SafetyHandoff(unittest.TestCase):
    def test_injury_text_forces_person_even_if_model_refunds(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "amount": 10}]}, order(),
                  "the stove flared up and I burned my hand", LIM)
        self.assertEqual((d.outcome, d.ticket_status, d.moves), ("handoff", "with_person", []))

    def test_legal_threat(self):
        d = guard({"outcome": "credit", "moves": [{"kind": "credit", "line_id": "L1", "amount": 10}]}, order(),
                  "refund now or my lawyer will be in touch", LIM)
        self.assertEqual(d.outcome, "handoff"); self.assertEqual(d.moves, [])

    def test_open_dispute(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "amount": 10}]},
                  order(open_dispute=True), "please refund", LIM)
        self.assertEqual(d.outcome, "handoff")

    def test_decline_moves_nothing(self):
        d = guard({"outcome": "decline", "moves": [{"kind": "refund", "line_id": "L1", "amount": 50}]}, order(), "x", LIM)
        self.assertEqual(d.moves, [])


class MoneyCaps(unittest.TestCase):
    def run_both_orders(self, moves, text="please refund"):
        a = guard({"outcome": "refund", "moves": moves}, order(), text, LIM)
        b = guard({"outcome": "refund", "moves": list(reversed(moves))}, order(), text, LIM)
        return a, b

    def test_amount_from_customer_text_is_capped_at_paid(self):
        for d in self.run_both_orders([{"kind": "refund", "line_id": "L1", "amount": 5000}], "refund me $5000"):
            self.assertEqual(d.total, D("180.00"))

    def test_cap_counts_what_was_already_returned(self):
        for d in self.run_both_orders([{"kind": "refund", "line_id": "L2", "amount": 420}]):
            self.assertEqual(d.total, D("320.00"))

    def test_two_moves_on_one_line_never_exceed_it(self):
        for d in self.run_both_orders([{"kind": "refund", "line_id": "L1", "amount": 150},
                                       {"kind": "credit", "line_id": "L1", "amount": 150}]):
            self.assertEqual(d.total, D("180.00"))

    def test_shipping_capped_at_fee(self):
        for d in self.run_both_orders([{"kind": "refund", "line_id": "L1", "amount": 45},
                                       {"kind": "refund", "line_id": "SHIP", "amount": 99}]):
            self.assertEqual(d.total, D("51.95"))

    def test_unknown_line_and_kind_are_dropped(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L9", "amount": 10},
                                                  {"kind": "wire", "line_id": "L1", "amount": 10},
                                                  {"kind": "refund", "line_id": "L1", "amount": 10}]}, order(), "x", LIM)
        self.assertEqual([(m.kind, m.line_id, m.amount) for m in d.moves], [("refund", "L1", D("10.00"))])

    def test_money_outcome_without_valid_amount_goes_to_person(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "amount": "lots"}]}, order(), "x", LIM)
        self.assertEqual((d.outcome, d.moves), ("handoff", []))


class Adjustments(unittest.TestCase):
    def test_fee_and_deduction_summed_by_code_and_cited(self):
        mv = [{"kind": "refund", "line_id": "L1", "base": 180, "adjustments": [{"rule": "R7", "amount": -27}, {"rule": "R5", "amount": -8}]}]
        for moves in (mv, list(reversed(mv))):
            d = guard({"outcome": "refund", "rules": ["R1"], "moves": moves}, order(), "x", LIM)
            self.assertEqual(d.total, D("145.00")); self.assertEqual(d.rules, ["R1", "R5", "R7"])
            self.assertIn("refunded $145.00", d.reply)

    def test_rule_bonus_on_credit_may_exceed_paid_but_is_bounded(self):
        d = guard({"outcome": "credit", "moves": [{"kind": "credit", "line_id": "L1", "base": 152,
                                                   "adjustments": [{"rule": "R2", "amount": 15.20}]}]}, order(), "x", LIM)
        self.assertEqual(d.total, D("167.20"))
        d = guard({"outcome": "credit", "moves": [{"kind": "credit", "line_id": "L1", "base": 180,
                                                   "adjustments": [{"rule": "R2", "amount": 900}]}]}, order(), "x", LIM)
        self.assertEqual(d.total, D("225.00"))

    def test_bonus_never_applies_to_refunds(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "base": 180,
                                                   "adjustments": [{"rule": "R2", "amount": 18}]}]}, order(), "x", LIM)
        self.assertEqual(d.total, D("180.00"))

    def test_fees_never_make_money_negative(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "base": 5,
                                                   "adjustments": [{"rule": "R5", "amount": -8}]}]}, order(), "x", LIM)
        self.assertEqual((d.outcome, d.moves), ("handoff", []))


class Agreement(unittest.TestCase):
    def test_signature_differs_on_amount_and_matches_on_wording(self):
        from products.generic.guard import signature
        a = guard({"outcome": "refund", "reply": "a", "moves": [{"kind": "refund", "line_id": "L1", "amount": 172}]}, order(), "x", LIM)
        b = guard({"outcome": "refund", "reply": "b", "moves": [{"kind": "refund", "line_id": "L1", "amount": 172}]}, order(), "x", LIM)
        c = guard({"outcome": "refund", "reply": "a", "moves": [{"kind": "refund", "line_id": "L1", "amount": 180}]}, order(), "x", LIM)
        self.assertEqual(signature(a), signature(b)); self.assertNotEqual(signature(a), signature(c))


class LabelFees(unittest.TestCase):
    def test_priced_label_move_is_charged_once_against_the_line(self):
        mv = [{"kind": "refund", "line_id": "L2", "base": 320}, {"kind": "label", "line_id": "L2", "amount": 8, "rule": "R5"}]
        for moves in (mv, list(reversed(mv))):
            d = guard({"outcome": "refund", "rules": ["R1"], "moves": moves}, order(), "x", LIM)
            self.assertEqual(d.total, D("312.00")); self.assertIn("R5", d.rules)
            self.assertNotIn("label", [m.kind for m in d.moves])

    def test_free_label_stays(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L1", "base": 180},
                                                  {"kind": "label", "line_id": "L1", "amount": 0}]}, order(), "x", LIM)
        self.assertEqual(d.total, D("180.00")); self.assertIn("label", [m.kind for m in d.moves])


class Offers(unittest.TestCase):
    def test_offer_amounts_computed_by_code_and_nothing_moves(self):
        d = guard({"outcome": "offer", "rules": ["R2"], "reply": "You can choose.",
                   "options": [{"kind": "credit", "line_id": "L1", "base": 160,
                                "adjustments": [{"rule": "R5", "amount": -8}, {"rule": "R2", "amount": 15.20}]},
                               {"kind": "exchange", "line_id": "L1"}]}, order(), "x", LIM)
        self.assertEqual((d.outcome, d.moves, d.ticket_status), ("offer", [], "waiting_on_customer"))
        self.assertIn("store credit of $167.20", d.reply); self.assertIn("an exchange", d.reply)
        self.assertIn("R5", d.rules)


class Approval(unittest.TestCase):
    def test_exactly_limit_does_not_wait(self):
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L2", "amount": 250}]}, order(), "x", LIM)
        self.assertFalse(d.needs_approval)

    def test_above_limit_waits_and_cites_rule(self):
        for amt in (250.01, 320):
            d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L2", "amount": amt}]}, order(), "x", LIM)
            self.assertTrue(d.needs_approval); self.assertIn("R10", d.rules)

    def test_inclusive_limit(self):
        lim = Limits(**{**LIM.__dict__, "inclusive": True})
        d = guard({"outcome": "refund", "moves": [{"kind": "refund", "line_id": "L2", "amount": 250}]}, order(), "x", lim)
        self.assertTrue(d.needs_approval)

    def test_credit_counts_too(self):
        d = guard({"outcome": "credit", "moves": [{"kind": "credit", "line_id": "L2", "amount": 300}]}, order(), "x", LIM)
        self.assertTrue(d.needs_approval)


class Replies(unittest.TestCase):
    def test_reply_signed_and_names_rules(self):
        d = guard({"outcome": "refund", "rules": ["R1", "R5", "bogus"], "reply": "Refunded.",
                   "moves": [{"kind": "refund", "line_id": "L1", "amount": 172}]}, order(), "x", LIM)
        self.assertTrue(d.reply.endswith("Acme Support")); self.assertIn("R1, R5", d.reply)
        self.assertEqual(d.rules, ["R1", "R5"])


class BuiltMold(unittest.TestCase):
    """The product actually built: its mold must be complete enough to run on."""
    def setUp(self):
        repo = os.environ.get("PRODUCT_REPO")
        path = os.path.join(repo, "mold.json") if repo else None
        if not path or not os.path.exists(path):
            self.skipTest("no built product to check")
        with open(path) as fh:
            self.mold = json.load(fh)

    def test_has_rules_with_sources(self):
        self.assertTrue(self.mold["rules"])
        for r in self.mold["rules"]:
            self.assertRegex(r["id"], r"^R\d+$"); self.assertTrue(r.get("source")); self.assertTrue(r.get("text"))

    def test_defaults_marked_with_reasons(self):
        for d in self.mold.get("defaults", []):
            self.assertTrue(d.get("default")); self.assertTrue(d.get("reason"))

    def test_approval_limit_named_or_marked_default(self):
        """A limit must be positive with a channel, or absent and recorded as a marked default (never a guessed 0)."""
        limit = self.mold["approval"].get("limit")
        if limit is None:
            self.assertTrue(any("approval" in d["text"].lower() and d.get("default") for d in self.mold.get("defaults", [])))
        else:
            self.assertGreater(float(limit), 0)
            self.assertTrue(self.mold["approval"]["channel"] or self.mold.get("desk") == "tools")


if __name__ == "__main__":
    unittest.main()
