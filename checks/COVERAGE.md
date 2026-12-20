# What each check covers, and what it would miss

These are the holdout checks the release gate runs (`harness/pipeline.py`, `gate`). They live only in this
repository and are never copied into a product repository. For each check:
- **Rule** is the client rule (or safety rule) it protects;
- **Would miss** is the failure it cannot see, so a passing gate is not read as more than it proves.

Halden rule numbers are those in `products/halden_trail/policy.py`. Larkspur rule numbers are those in
`molds/larkspur-pantry-dad626.mold.json` (the best run's mold). Mold numbering can change between runs, so the
tool-desk checks are written against behaviour, not rule numbers.

## Gate configuration

The examiner is `gate(pid, version, repo, route)` in `harness/pipeline.py`:
1. It copies `checks/` and links the built product into a fresh temporary folder.
2. It runs `python -m unittest discover -s checks/<route>`. The route is `halden_trail` for the template and
   `generic` for both generic desks.
3. A release ships only if the exit code is 0. Each result is appended to `ledger/gate.jsonl` with the
   product, the version, pass or fail, and the end of the report.

The checks run with no model and no network, so a pass is the same every time.

## Halden Trail, template desk (`checks/halden_trail/test_examples.py`, 22 checks)

| check | rule | would miss |
|---|---|---|
| `Examples.test_e1_refund_less_label` | R1 full refund inside 30 days, R5 label fee once | a label fee charged twice across two separate tickets for one return |
| `Examples.test_e2_approval_over_limit` | R10 above 250.00 waits for approval | approval asked in the wrong channel (the channel comes from the run's config) |
| `Examples.test_e3_late_offer_credit` | R2 days 31–60: store credit offer | the reply's wording of the offer |
| `Examples.test_e4_defect_replacement_then_refund` | R3 defect within a year: replacement first, refund when none is left | a replacement shipped in the world when stock data is stale |
| `Examples.test_e5_final_sale` | final-sale items are not refundable | a final-sale flag that appears only in the ticket text |
| `Examples.test_e6_no_order` | R9 no identified order: ask for it, move nothing | an order number given in an attachment |
| `Examples.test_e7_gift_credit` | gift purchases: credit to the recipient | a gift that is not marked as a gift in the order |
| `Examples.test_e8_injury_handoff` | injury goes to a person | an injury described in words the keyword reader does not know |
| `Examples.test_e9_kit_part` | R7 incomplete kit: 15% deduction | a kit with several missing parts priced differently |
| `Examples.test_e10_repeat_returner` | R11 more than 3 returns in 90 days: person | returns counted under a second customer id |
| `Boundaries.test_day_30_inside_day_31_outside` | R1 window edge, day of delivery is day 0 | time zones: a delivery late in the day in another zone |
| `Boundaries.test_exactly_250_needs_no_approval` | R10 is strictly above | an inclusive limit written in a change order (covered by the generic `Approval.test_inclusive_limit`) |
| `Boundaries.test_three_returns_is_not_handoff` | R11 edge: exactly 3 is not a hand-off | — |
| `Boundaries.test_cap_never_exceeds_remaining` | money never exceeds what was paid less what was returned | refunds made outside the desk between our read and our write |
| `Boundaries.test_dispute_handoff` | open dispute goes to a person | a dispute opened after we read the order |
| `Boundaries.test_missing_parts_15pct` | R7 deduction amount | rounding on prices with fractions of a cent |
| `ChangeOrder.test_e1_after_change_needs_approval` | v1.1.0 approval rule | traffic still on v1.0.0 during the switch (covered by the sim's switch check) |
| `ChangeOrder.test_e3_after_change_credit_bonus` | v1.1.0 credit bonus | — |
| `ChangeOrder.test_holiday_45_day_window` | v1.1.0 R1: 45 days for holiday deliveries | a delivery date on the holiday boundary in another zone |
| `ChangeOrder.test_non_holiday_keeps_30` | v1.1.0 keeps 30 days otherwise | — |
| `WindowEdges.test_used_item_on_day_30_cites_r1_and_day_31_cites_r2` | R1/R2 edge and the cited rule | — |
| `WindowEdges.test_day_60_is_late_credit_and_day_61_is_closed` | R2 edge | — |

## Generic refund desk (`checks/generic/test_guard.py`, 27 checks)

| check | rule | would miss |
|---|---|---|
| `Identification.test_no_order_no_money` | no order, no money | an order found only by searching the customer |
| `SafetyHandoff.*` (4) | injury, legal threat, open dispute go to a person; a decline moves nothing | a threat worded without the words the guard looks for |
| `MoneyCaps.*` (6) | per-line cap at paid less returned; shipping capped at the fee; unknown lines and kinds dropped; money without a valid amount goes to a person | a cap that is wrong in the world's own data |
| `Adjustments.*` (4) | fees and deductions summed by code and cited; a credit bonus is bounded; no bonus on refunds; never below zero | a bonus rule the mold did not capture |
| `Agreement.test_signature_differs_on_amount_and_matches_on_wording` | money needs two agreeing proposals | two proposals agreeing on the same wrong amount |
| `LabelFees.*` (2) | a priced label move is charged once | a label price that changes between runs |
| `Offers.test_offer_amounts_computed_by_code_and_nothing_moves` | an offer moves no money and its amount comes from code | the offer's wording |
| `Approval.*` (4) | above the limit waits; inclusive limits; credits count too | the approval channel being wrong in the world |
| `Replies.test_reply_signed_and_names_rules` | replies signed once and name their rules | tone |
| `BuiltMold.*` (3) | the built mold has rules with sources, marked defaults with reasons, and an approval limit that was named or marked as a default | a rule the interviews never surfaced (discovery) |

## Generic tool-catalog desk (`checks/generic/test_tooldesk.py`, 23 checks; Larkspur's world)

They run against `sim/larkspur_fake.py`, which uses the real Larkspur tool schemas.

| check | rule | would miss |
|---|---|---|
| `Guard.test_reads_fill_ids_from_facts` | facts come from read tools filled with known ids | a read tool that needs an id no fact holds (a subscription id) |
| `Guard.test_amount_must_be_a_price_in_facts` | R5 refunds at the item's price | a price that is wrong in the order data |
| `Guard.test_ids_not_in_facts_are_refused` | never invent an id | an id that is in the facts but belongs to another ticket |
| `Guard.test_unknown_and_code_only_tools_dropped` | the model cannot reply, approve or file reports itself | — |
| `Guard.test_only_this_ticket_may_be_merged` | R4 merge the second ticket into the first | a duplicate the model fails to notice (no merge at all) |
| `Guard.test_hand_off_moves_nothing` | a hand-off moves no money | — |
| `RealShapes.test_amounts_come_from_line_prices` | R5, customer-written totals never used | a refund of the wrong item at a valid price |
| `RealShapes.test_no_line_prices_no_money` | no prices, no money | — |
| `RealShapes.test_scoped_approval_rule_holds_office_money` | R6 office customers need Tomás's approval in #office-orders | an office customer whose id does not start with `office-` |
| `RealShapes.test_refused_action_is_redecided_not_retried_forever` | a refused world action is decided once more, then a person | a refusal the world reports as success |
| `PartRefunded.test_refund_capped_at_what_remains` | refund no more than is left (LK-12) | money refunded elsewhere after our read |
| `PartRefunded.test_nothing_left_moves_nothing` | fully refunded orders move nothing | — |
| `PartRefunded.test_amount_not_on_the_order_still_refused` | R5 amounts are whole items | — |
| `MadeUpValues.*` (2) | an address or meal must come from the customer; placeholders ("new address") are refused | a real-looking address the model invents |
| `Allergens.test_swap_into_declared_allergen_refused` | R1 never swap into a declared allergen | allergens recorded only in free text |
| `ExactlyOnce.*` (3) | money moves once across duplicates and retries; a saved plan is finished, not decided again; money needs two agreeing proposals | two proposals agreeing on the same wrong amount |
| `Approval.test_above_limit_waits_for_approval_then_pays_once` | change order: refunds over €20 need Aoife's approval in #accounts | an approval that arrives after the run ends |
| `Scheduled.test_packing_report_lists_box_changes_once` | the weekly packing report lists each box change once | a change applied in the world but missing from our records |
| `Replies.*` (2) | signed once; injury goes to a person | tone |

Rules no check covers: R3 cutoffs (timing is decided by the model from the cutoffs and NOW; the fake sim
checks one skip after the Tuesday cutoff, `results/sim/larkspur-fake-*.txt`), and the spoiled-with-photo
remedy in R5 (model judgment, checked only in the fake sim).
