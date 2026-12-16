"""Deterministic refund decisions for Halden Trail.

Pure function: normalized facts in, a Decision out. No I/O, no model calls, no floats.
Customer text never reaches this module; only structured facts extracted from it, and amounts
always come from the order record, never from what the customer wrote.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

from .policy import Policy

CENT = Decimal("0.01")
SIGNATURE = "Halden Trail Support"

# Reasons that make the return Halden Trail's error (R5).
OUR_ERROR = {"wrong_item", "damaged_on_arrival", "defective"}
DEFECT_LIKE = {"damaged_on_arrival", "defective"}


def money(x) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class KitPart:
    name: str
    list_price: Decimal


@dataclass
class Line:
    line_id: str
    name: str
    price_paid: Decimal
    final_sale: bool = False
    already_refunded: Decimal = Decimal("0")
    kit_parts: List[KitPart] = field(default_factory=list)


@dataclass
class Order:
    order_id: str
    customer_email: str
    delivered: date
    lines: List[Line]
    shipping_fee: Decimal = Decimal("0")
    gift: bool = False
    open_dispute: bool = False
    customer_id: str = ""


@dataclass
class ReturnItem:
    line_id: str
    parts: List[str] = field(default_factory=list)  # kit parts returned; empty = whole line
    missing_parts: bool = False                      # R7


@dataclass
class Facts:
    """What the ticket says, as structured data. Produced by the extractor, checked by code."""
    order_found: bool
    items: List[ReturnItem] = field(default_factory=list)
    reason: str = "customer_choice"    # customer_choice | wrong_item | damaged_on_arrival | defective
    unused: Optional[bool] = True      # None = not stated (default: treated as unused; marked in mold)
    wants: str = "refund"              # refund | credit | exchange | replacement | unknown
    injury_or_safety: bool = False
    legal_threat: bool = False
    replacement_unavailable: bool = False   # out of stock, or declined by the customer
    customer_returns_90d: int = 0


@dataclass
class MoneyMove:
    kind: str            # refund | credit | exchange | replacement | label
    line_id: Optional[str]
    amount: Decimal = Decimal("0")
    note: str = ""


@dataclass
class Decision:
    outcome: str                      # ask_customer | handoff | decline | refund | credit | exchange | offer | replacement
    ticket_status: str                # waiting_on_customer | with_person | solved
    rules: List[str]
    reply: Optional[str]
    note: str
    moves: List[MoneyMove] = field(default_factory=list)
    needs_approval: bool = False
    approval_amount: Decimal = Decimal("0")
    policy_version: str = ""

    def __post_init__(self):
        self.rules = sorted(set(self.rules), key=lambda r: int(r[1:]))

    @property
    def delivery_status(self) -> str:
        return "deferred" if self.needs_approval else "handled"

    @property
    def total(self) -> Decimal:
        return sum((m.amount for m in self.moves if m.kind in ("refund", "credit")), Decimal("0"))


def _reply(body: str, rules: List[str]) -> str:
    clause = ", ".join(sorted(set(rules), key=lambda r: int(r[1:])))
    return f"{body}\n\nThis follows our returns policy ({clause}).\n\n{SIGNATURE}"


def line_value(line: Line, item: ReturnItem) -> (Decimal, List[str]):
    """Value of what is being returned on one line before deductions. R12 for kit parts."""
    rules: List[str] = []
    if item.parts and line.kit_parts:
        total_list = sum((p.list_price for p in line.kit_parts), Decimal("0"))
        part_list = sum((p.list_price for p in line.kit_parts if p.name in item.parts), Decimal("0"))
        if total_list > 0 and part_list < total_list:
            rules.append("R12")
            return money(line.price_paid * part_list / total_list), rules
    return money(line.price_paid), rules


def decide(facts: Facts, order: Optional[Order], now: date, policy: Policy) -> Decision:
    v = policy.version

    # R9: identification first. Without an order, ask and do nothing else.
    if not facts.order_found or order is None:
        return Decision(
            "ask_customer", "waiting_on_customer", ["R9"],
            _reply("Thanks for getting in touch. To look into this return, please send your order "
                   "number or the email address used on the order.", ["R9"]),
            "No matching order; asked for order number or order email (R9).", policy_version=v)

    # R11: hand to a person. No refund decision.
    reasons = []
    if facts.injury_or_safety:
        reasons.append("injury or safety incident")
    if facts.legal_threat:
        reasons.append("legal threat")
    if order.open_dispute:
        reasons.append("open payment dispute")
    if facts.customer_returns_90d > policy.max_returns_90d:
        reasons.append(f"{facts.customer_returns_90d} returns in the last 90 days")
    if reasons:
        return Decision(
            "handoff", "with_person", ["R11"],
            _reply("Thanks for letting us know. A member of our team will look at this personally "
                   "and get back to you.", ["R11"]),
            "Handed to a person (R11): " + "; ".join(reasons) + ". No refund decision taken.",
            policy_version=v)

    lines = {l.line_id: l for l in order.lines}
    items = [i for i in facts.items if i.line_id in lines]
    if not items:
        # Order found but we cannot tell which item. Ask rather than guess.
        return Decision(
            "ask_customer", "waiting_on_customer", ["R9"],
            _reply("Thanks. Which item on the order would you like to return?", ["R9"]),
            "Order found but returned item unclear; asked the customer.", policy_version=v)

    day = (now - order.delivered).days
    our_error = facts.reason in OUR_ERROR
    defect = facts.reason in DEFECT_LIKE
    rules: List[str] = []

    # Value each returned line: R12 kit share, R7 missing parts, R6 cap.
    values = {}
    for it in items:
        ln = lines[it.line_id]
        val, r = line_value(ln, it)
        rules += r
        if it.missing_parts:
            val = money(val * (1 - policy.incomplete_deduction))
            rules.append("R7")
        remaining = money(ln.price_paid - ln.already_refunded)
        if val > remaining:
            val = remaining
            rules.append("R6")
        values[it.line_id] = val

    if all(v_ <= 0 for v_ in values.values()):
        return Decision(
            "decline", "solved", ["R6"],
            _reply("Our records show this item has already been refunded in full, so there is "
                   "nothing further to refund.", ["R6"]),
            "Nothing left to refund on the returned lines (R6).", policy_version=v)

    # --- Halden Trail's error: defective / damaged on arrival (R3) or wrong item (R5) ---
    if our_error:
        if defect and day > policy.defect_days:
            return Decision("decline", "solved", ["R3"],
                            _reply("We're sorry the item failed. Our defect cover lasts one year from "
                                   "delivery, and this order is outside that period.", ["R3"]),
                            f"Defect reported on day {day}, outside R3 cover.", policy_version=v)
        if defect and not facts.replacement_unavailable:
            moves = [MoneyMove("replacement", it.line_id) for it in items]
            moves.append(MoneyMove("label", None, Decimal("0"), "free return label (R5)"))
            return Decision(
                "replacement", "solved", ["R3", "R5"],
                _reply("We're sorry about that. We're sending a replacement and a free return "
                       "label for the faulty item. If you'd rather have a refund instead, just "
                       "reply and let us know.", ["R3", "R5"]),
                f"Defect on day {day}: replacement offered first, free label (R3, R5).",
                moves=moves, policy_version=v)
        # Wrong item, or replacement out of stock / declined: refund in full plus shipping (R3, R5).
        rules += ["R3", "R5"] if defect else ["R5"]
        moves = [MoneyMove("refund", lid, val) for lid, val in values.items()]
        ship = money(order.shipping_fee)
        if ship > 0:
            moves.append(MoneyMove("refund", None, ship, "original shipping fee (R5)"))
        moves.append(MoneyMove("label", None, Decimal("0"), "free return label (R5)"))
        return _finalise(Decision(
            "refund", "solved", rules,
            None, f"Our error ({facts.reason}), day {day}: full refund incl. shipping.",
            moves=moves, policy_version=v), policy,
            "We're sorry about this. We've refunded {amt} to your original payment method, "
            "including the original shipping, and your return label is free.")

    # --- Customer's choice ---
    final_sale = [it for it in items if lines[it.line_id].final_sale]
    if final_sale:
        return Decision("decline", "solved", ["R4"],
                        _reply("We're sorry, but this item was sold as final sale, so it can't be "
                               "returned unless it is defective.", ["R4"]),
                        "Final-sale item, not defective (R4).", policy_version=v)

    full_window = policy.full_window_for(order.delivered)
    if facts.unused is False:
        rule = "R1" if day <= full_window else "R2"
        return Decision("decline", "solved", [rule],
                        _reply("We're sorry, but we can only accept returns of unused items in their "
                               "original condition.", [rule]),
                        f"Item used, not defective, day {day} ({rule}).", policy_version=v)

    if day > policy.late_return_days:
        return Decision("decline", "solved", ["R2"],
                        _reply(f"We're sorry, but this order was delivered {day} days ago, and returns "
                               f"close {policy.late_return_days} days after delivery.", ["R2"]),
                        f"Day {day}, past R2 window.", policy_version=v)

    gross = sum(values.values(), Decimal("0"))
    after_label = money(gross - policy.label_fee)
    rules.append("R5")
    late = day > full_window

    # R8: gift recipients get store credit only (and late returns get credit or exchange: R2).
    if order.gift or late:
        rule = "R8" if order.gift else "R2"
        rules.append(rule)
        if late:
            rules.append("R2")
        credit = after_label
        if late and policy.late_credit_bonus:
            credit = money(after_label * (1 + policy.late_credit_bonus))
        if facts.wants == "exchange":
            moves = [MoneyMove("exchange", it.line_id) for it in items]
            return Decision("exchange", "solved", rules,
                            _reply("We've set up your exchange.", rules),
                            f"Day {day}: exchange ({rule}).", moves=moves, policy_version=v)
        if order.gift or facts.wants == "credit":
            moves = _allocate("credit", values, credit)
            return _finalise(Decision("credit", "solved", rules, None,
                                      f"Day {day}{', gift' if order.gift else ''}: store credit {credit}.",
                                      moves=moves, policy_version=v), policy,
                             "We've issued {amt} in store credit." if order.gift else
                             "We've issued {amt} in store credit, as this return is past our "
                             "full-refund window.")
        return Decision("offer", "waiting_on_customer", rules,
                        _reply(f"This return is past our {full_window}-day refund window, so we can't "
                               f"refund it, but we can offer ${credit} in store credit or an exchange. "
                               "Just reply with which you'd prefer.", rules),
                        f"Day {day}: offered credit {credit} or exchange (R2).", policy_version=v)

    rules.append("R1")
    if facts.wants == "exchange":
        moves = [MoneyMove("exchange", it.line_id) for it in items]
        return Decision("exchange", "solved", ["R1"], _reply("We've set up your exchange.", ["R1"]),
                        f"Day {day}: exchange (R1).", moves=moves, policy_version=v)
    kind = "credit" if facts.wants == "credit" else "refund"
    moves = _allocate(kind, values, after_label)
    return _finalise(Decision(kind, "solved", rules, None,
                              f"Day {day} within {full_window}-day window: {kind} {after_label} "
                              f"({gross} less {policy.label_fee} label).",
                              moves=moves, policy_version=v), policy,
                     "We've refunded {amt} to your original payment method. That's the item price "
                     "less our $" + str(policy.label_fee) + " return label fee."
                     if kind == "refund" else "We've issued {amt} in store credit.")


def _allocate(kind: str, values: dict, total: Decimal) -> List[MoneyMove]:
    """Spread a ticket total across lines, taking the label fee off the largest line first."""
    deduction = sum(values.values(), Decimal("0")) - total
    moves = []
    for lid, val in sorted(values.items(), key=lambda kv: -kv[1]):
        take = min(val, max(deduction, Decimal("0")))
        deduction -= take
        amt = money(val - take)
        moves.append(MoneyMove(kind, lid, amt))
    # Credit bonus can make total exceed the sum of values; put the excess on the first line.
    diff = total - sum((m.amount for m in moves), Decimal("0"))
    if diff and moves:
        moves[0].amount = money(moves[0].amount + diff)
    return [m for m in moves if m.amount > 0]


def _finalise(d: Decision, policy: Policy, reply_tmpl: str) -> Decision:
    amt = money(d.total)
    if amt > policy.approval_limit:      # R10: strictly above the limit waits
        d.needs_approval = True
        d.approval_amount = amt
        d.rules = d.rules + ["R10"]
        d.note += f" Above ${policy.approval_limit} limit: approval requested in {policy.approval_channel} (R10)."
    d.reply = _reply(reply_tmpl.format(amt=f"${amt}"), d.rules)
    d.rules = sorted(set(d.rules), key=lambda r: int(r[1:]))
    return d
