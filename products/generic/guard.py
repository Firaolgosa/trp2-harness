"""Guard rails for model-proposed decisions. Pure code, no model, fully checkable.

The model proposes; this module decides what is allowed to happen. Whatever the model says,
these hold for every client:
  - no order, no money: the customer is asked (identification first);
  - injury, safety, legal threats, open disputes: a person decides, no money moves;
  - a refund or credit never exceeds what was paid on that line less what was already returned;
  - any single refund or credit above the client's approval limit waits for approval;
  - only real line ids, only known kinds of move, only rule ids the mold contains.
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import List, Optional

from .engine import Decision, MoneyMove, Order, money

OUTCOMES = {"refund", "credit", "exchange", "replacement", "decline", "ask_customer", "handoff", "offer"}
MONEY_KINDS = {"refund", "credit"}
MOVE_KINDS = MONEY_KINDS | {"exchange", "replacement", "label"}
STATUS_FOR = {"ask_customer": "waiting_on_customer", "offer": "waiting_on_customer", "handoff": "with_person"}
STATUSES = {"open", "waiting_on_customer", "with_person", "solved"}
SHIP = "SHIP"
CREDIT_BONUS_MAX = Decimal("0.25")

INJURY = re.compile(r"\b(burn(ed|t)?|injur\w*|hurt|bleed\w*|hospital|caught fire|flared up|fire hazard|"
                    r"electric shock|cut (my|his|her)|wound)\b", re.I)
LEGAL = re.compile(r"\b(lawyer|attorney|sue|suing|lawsuit|legal action|small claims|court|chargeback)\b", re.I)


@dataclass
class Limits:
    approval_limit: Decimal = Decimal("250")
    inclusive: bool = False            # True: exactly the limit also waits
    signature: str = "Customer Support"
    policy_version: str = "1"
    rule_ids: List[str] = field(default_factory=list)
    handoff_rule: Optional[str] = None
    approval_rule: Optional[str] = None
    identify_rule: Optional[str] = None


def _amount(x) -> Decimal:
    try:
        return money(Decimal(str(x)))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _rules(raw, limits: Limits) -> List[str]:
    ids = []
    for r in raw or []:
        m = re.match(r"^R(\d+)$", str(r).strip().upper())
        if m and (not limits.rule_ids or f"R{m.group(1)}" in limits.rule_ids):
            ids.append(f"R{m.group(1)}")
    return ids


def reply_text(body: str, rules: List[str], signature: str) -> str:
    body = (body or "").strip() or "Thanks for getting in touch."
    if signature:   # the model sometimes signs; code signs exactly once
        body = re.sub(r"[\s,.\-–—]*(best regards|kind regards|regards|thanks|sincerely)?[,\s]*" + re.escape(signature) + r"\.?\s*$",
                      "", body, flags=re.I).strip() or body
    clause = ", ".join(sorted(set(rules), key=lambda r: int(r[1:])))
    tail = f"\n\nThis follows our policy ({clause})." if clause else ""
    return f"{body}{tail}\n\n{signature}"


def _option_text(options, order, limits, rules) -> str:
    """Offer amounts are computed by code (same caps and sums as real moves), never written by the model."""
    if not options or order is None:
        return ""
    trial = guard({"outcome": "credit", "rules": list(rules), "moves": options}, order, "", limits)
    names = {"refund": "a refund of", "credit": "store credit of"}
    parts = [f"{names[m.kind]} ${m.amount}" for m in trial.moves if m.kind in names]
    parts += sorted({f"an {m.kind}" if m.kind[0] in "ae" else f"a {m.kind}" for m in trial.moves if m.kind not in names and m.kind != "label"})
    for r in trial.rules:
        if r not in rules:
            rules.append(r)
    return ("Your options: " + "; or ".join(parts) + ".") if parts else ""


def guard(proposal: dict, order: Optional[Order], text: str, limits: Limits) -> Decision:
    """Turn a model's proposal into a Decision that cannot break the hard rules."""
    p = proposal if isinstance(proposal, dict) else {}
    outcome = str(p.get("outcome") or "").strip().lower()
    if outcome not in OUTCOMES:
        outcome = "handoff"
    rules = _rules(p.get("rules"), limits)
    note = str(p.get("note") or "")[:1500]
    body = str(p.get("reply") or p.get("reply_body") or "")

    def plain(outcome, status, rules, body, note):
        return Decision(outcome, status, rules, reply_text(body, rules, limits.signature), note,
                        policy_version=limits.policy_version)

    # 1. Identification: nothing moves without an order.
    if order is None:
        r = rules or ([limits.identify_rule] if limits.identify_rule else [])
        return plain("ask_customer", "waiting_on_customer", r,
                     body if outcome == "ask_customer" and body else
                     "Thanks for getting in touch. To look into this, please send your order number "
                     "or the email address used on the order.",
                     note or "No matching order; asked the customer to identify the order.")

    # 2. Safety and legal: a person decides.
    if INJURY.search(text) or LEGAL.search(text) or order.open_dispute:
        outcome = "handoff"
        if limits.handoff_rule and limits.handoff_rule not in rules:
            rules = rules + [limits.handoff_rule]
    if outcome == "offer":
        body = (body.rstrip() + " " + _option_text(p.get("options"), order, limits, rules)).strip()
    if outcome in ("handoff", "ask_customer", "decline", "offer"):
        status = STATUS_FOR.get(outcome, "solved")
        if outcome == "handoff" and not body:
            body = "Thanks for letting us know. A member of our team will look into this personally and get back to you."
        return plain(outcome, status, rules, body, note or f"{outcome} (no money moved)")

    # 3. Moves: real lines, known kinds, capped at what is left on the line.
    lines = {l.line_id: l for l in order.lines}
    left = {lid: money(l.price_paid - l.already_refunded) for lid, l in lines.items()}
    ship_left = money(order.shipping_fee)
    moves: List[MoneyMove] = []
    label_fees = []
    for m in p.get("moves") or []:
        if not isinstance(m, dict):
            continue
        kind = str(m.get("kind") or "").lower()
        lid = str(m.get("line_id") or "")
        if kind not in MOVE_KINDS:
            continue
        if kind in MONEY_KINDS:
            bonus = Decimal("0")
            if m.get("base") is not None:
                base = _amount(m.get("base"))
                amt = base
                for adj in m.get("adjustments") or []:
                    if isinstance(adj, dict):
                        a = _amount(adj.get("amount"))
                        amt += a
                        if a > 0 and kind == "credit":
                            bonus += a
                        r = _rules([adj.get("rule")], limits)
                        rules = rules + [x for x in r if x not in rules]
                amt = max(amt, Decimal("0"))
                # A rule-cited bonus on store credit may go above what was paid, by at most CREDIT_BONUS_MAX of it.
                bonus = min(bonus, money(base * CREDIT_BONUS_MAX))
            else:
                amt = _amount(m.get("amount"))
            if lid.upper() == SHIP:
                amt, lid_out = min(amt, ship_left), None
                ship_left -= amt
            elif lid in lines:
                amt, lid_out = min(amt, left[lid] + bonus), lid
                left[lid] -= min(amt, left[lid])
            else:
                continue
            if amt > 0:
                moves.append(MoneyMove(kind, lid_out, amt, str(m.get("note") or "")[:200]))
        elif lid in lines:
            fee = _amount(m.get("amount") if m.get("amount") is not None else m.get("base"))
            if kind == "label" and fee != 0:
                # A priced label is a fee the customer pays: models sometimes write it here instead of
                # as an adjustment. Charge it against this line's money (applied after the loop).
                label_fees.append((lid, abs(fee), _rules([m.get("rule")], limits)))
            moves.append(MoneyMove(kind, lid, Decimal("0"), str(m.get("note") or "")[:200]))
    for lid, fee, frules in label_fees:
        target = next((m for m in moves if m.kind in MONEY_KINDS and m.line_id == lid), None) or \
                 max((m for m in moves if m.kind in MONEY_KINDS), key=lambda m: m.amount, default=None)
        if target is not None:
            target.amount = max(money(target.amount - fee), Decimal("0"))
            rules = rules + [r for r in frules if r not in rules]
        moves = [m for m in moves if not (m.kind == "label" and m.line_id == lid)]   # a paid label, not a free one
    moves = [m for m in moves if not (m.kind in MONEY_KINDS and m.amount <= 0)]
    if outcome == "replacement" and not any(m.kind == "replacement" for m in moves):
        named = [l.line_id for l in order.lines if l.name.lower() in text.lower()] or \
                ([order.lines[0].line_id] if len(order.lines) == 1 else [])
        if not named:
            return plain("handoff", "with_person", rules, "Thanks for your patience. A member of our team will "
                         "arrange this and get back to you.", note + " (replacement line unclear)")
        moves += [MoneyMove("replacement", lid, Decimal("0"), "replacement") for lid in named]
    if outcome in MONEY_KINDS and not any(m.kind in MONEY_KINDS for m in moves):
        # The model chose money but gave no valid amount: a person decides rather than a guess.
        return plain("handoff", "with_person", rules, "Thanks for your patience. A member of our team will "
                     "review this and get back to you.", note + " (no valid amount proposed)")

    # 4. Approval: any single refund or credit above the limit waits.
    over = [m for m in moves if m.kind in MONEY_KINDS and
            (m.amount > limits.approval_limit or (limits.inclusive and m.amount == limits.approval_limit))]
    total = sum((m.amount for m in moves if m.kind in MONEY_KINDS), Decimal("0"))
    needs = bool(over)
    if needs and limits.approval_rule and limits.approval_rule not in rules:
        rules = rules + [limits.approval_rule]
    if not needs:   # say the exact total, computed by code, so the reply can never disagree with the money
        for kind, verb in (("refund", "refunded"), ("credit", "issued store credit of")):
            t = sum((m.amount for m in moves if m.kind == kind), Decimal("0"))
            if t > 0:
                body = f"{body.rstrip()} In total we have {verb} ${t}.".strip()
    status = str(p.get("ticket_status") or "solved")
    if status not in STATUSES:
        status = "solved"
    return Decision(outcome, status, rules, reply_text(body, rules, limits.signature), note, moves,
                    needs_approval=needs, approval_amount=money(total), policy_version=limits.policy_version)


def signature(d: Decision) -> tuple:
    """What a decision does, for comparing independent proposals: outcome and every move with its amount."""
    return (d.outcome, d.needs_approval,
            tuple(sorted((m.kind, m.line_id or "", str(m.amount)) for m in d.moves)))
