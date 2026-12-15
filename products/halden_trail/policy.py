"""Halden Trail returns policy as data. Code reads these numbers; it never hard-codes them.

v1 is the policy in the brief. v2 is the holiday change order. Each field names the rule it encodes.
"""
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Optional, Tuple


@dataclass(frozen=True)
class Policy:
    version: str
    full_refund_days: int = 30                 # R1 (day of delivery is day 0; day 30 inside)
    holiday_full_refund_days: Optional[int] = None   # v2: R1 window for holiday deliveries
    holiday_delivery_window: Optional[Tuple[Tuple[int, int], Tuple[int, int]]] = None  # ((m,d),(m,d)) inclusive
    late_return_days: int = 60                 # R2
    defect_days: int = 365                     # R3 (1 year from delivery)
    label_fee: Decimal = Decimal("8.00")       # R5, once per return
    incomplete_deduction: Decimal = Decimal("0.15")  # R7
    approval_limit: Decimal = Decimal("250.00")      # R10: strictly above waits
    max_returns_90d: int = 3                   # R11: more than this hands to a person
    late_credit_bonus: Decimal = Decimal("0")  # v2: bonus on late-return store credit, after label fee
    approval_channel: str = "#refund-approvals"

    def full_window_for(self, delivered: date) -> int:
        if self.holiday_full_refund_days and self.holiday_delivery_window:
            (m1, d1), (m2, d2) = self.holiday_delivery_window
            start, end = date(delivered.year, m1, d1), date(delivered.year, m2, d2)
            if start <= delivered <= end:
                return self.holiday_full_refund_days
        return self.full_refund_days


POLICY_V1 = Policy(version="1")

POLICY_V2 = replace(
    POLICY_V1,
    version="2",
    holiday_full_refund_days=45,
    holiday_delivery_window=((11, 15), (12, 31)),
    late_credit_bonus=Decimal("0.10"),
    approval_limit=Decimal("150.00"),
)

POLICIES = {"1": POLICY_V1, "2": POLICY_V2}
