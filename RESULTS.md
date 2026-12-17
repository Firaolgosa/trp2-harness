# Results

Every figure here comes from a file in this repository, named beside it. Machine-made tables:
- `results/figures.md` (from `ledger/` and `deliveries/` by `tools/report.py`);
- `results/mutants.md` (from `tools/mutants.py`);
- `results/sim/*` (from `tools/sim_record.sh`).

Sim Hours scores come from the run pages, attached as screenshots on the submission page.

## Sim Hours runs (Halden Trail, interim)

| run | deliveries (handled / deferred / rejected) | Sim Hours score | what happened | backing |
|---|---|---|---|---|
| `01a27e31…` | 0 / 1 / 1 | 0 | order id reused from an earlier run; treated as a duplicate | `deliveries/01a27e31-….jsonl`, screenshot |
| `01a27e38…` | 30 / 0 / 0 | 47 | a stale harness process without envelope unwrapping answered: every ticket was asked for its order (R9) | `deliveries/01a27e38-….jsonl`, screenshot |
| `01a27e71…` | 34 / 13 / 0 | 83 | approval channel unknown, inner 503 not retried, policy timing, gift credit to buyer | `deliveries/01a27e71-….jsonl`, screenshot |
| `01a27ebf…` | 25 / 22 / 0 | 91 | only misses: approval retries reused one idempotency key and were replayed | `deliveries/01a27ebf-….jsonl`, screenshot |
| `01a27ee7…` | 12 / 35 / 0 | see screenshot | channel fixed; 30 deliveries answered "finishing in the background": each world call opened a new MCP session (3 round trips) | `deliveries/01a27ee7-….jsonl`, `results/figures.md` |

Each fix is a commit in this repository's history, named for the run that found it.

## Cost and time per stage

Per run, from `ledger/stages.jsonl` (full tables in `results/figures.md`):
- **Template path (Halden):** no model at build time, so build stages cost 0 USD. Discovery is the long stage: 953 s in run `01a27ee7…`, because Sim Hours' people answer slowly (about one answer every 20 s). Implement, evaluate and deploy each take under 10 s.
- **Generic path, measured in the sim** (`results/sim/generic-*.stages.jsonl`): discovery about 9 s with about 3.6k tokens in and 0.9k out; mold writing 2 to 5 s with about 3.8k in and 0.5k out; change order 2.5 s with about 0.7k in and 0.7k out.
- **Generic decisions:** 2 votes used 30 to 31 decision calls for 11 tickets, a change and a no-replacement re-decision. That is 31k to 37k tokens in. 1 vote used 18 calls and 23k tokens in (`results/sim/generic-*.calls.jsonl`, purpose `decide`).
- **Cost:** on the Gemini free tier, 0 USD. At the list price of a flash-lite class model (0.10 / 0.40 USD per million tokens) that is under 0.01 USD for the whole sim run. The sandbox meters real prices against `SIMHOURS_BUDGET_USD`.

## Change and delivery

From `deliveries/<run>.jsonl` (`served_by_version`), see `results/figures.md`:
- Every Halden run with a change order served traffic from both v1.0.0 and v1.1.0. The switch dropped no delivery: each request id has exactly one answer.
- In the sim, the change goes live while 5 deliveries are in flight. "No delivery dropped during switch", "change live as 1.1.0" and "report_change_live called" pass in every recorded run (`results/sim/*.txt`).

## Routing changes, with reason and effect

| change | reason | effect | backing |
|---|---|---|---|
| Product route: known scenario → template; unknown → generic mold-driven product | the template is exact where we know the client; for an unknown client only its mold exists | Halden in the sim: template 37/37 checks; generic (Halden treated as unknown) 34 to 35 of 37, misses being E7 label fee on a gift credit, C3 bonus amount written by the model, E5 wording, never unsafe money | `results/sim/template-1.txt`, `results/sim/generic-2votes-{1,2,3}.txt`, `generic-1vote-1.txt` |
| Generic decisions: 1 proposal → 2 agreeing proposals for money | a single model answer varies run to run | same pass count in these runs (35/37 both), at 1.7 times the decision calls. Kept for safety: disagreement sends money to a person instead of guessing | `results/sim/generic-1vote-1.*`, `generic-2votes-*` |
| Offer amounts computed by code, not written by the model | C3 in all three 2-vote runs: the model wrote $167.00 instead of $167.20 | C3 passes in every later run; `offerfix-1` 36/37 (E7 only) | `results/sim/generic-2votes-offerfix-*.txt`, `checks/generic/test_guard.py` (Offers) |
| Priced "label" moves charged as fees; fee conditions only from the rule's own words | `offerfix-2` refunded E2 $420 (fee written as a label move); E7's fee skipped because "no label was requested" | `feefix-1` 37/37, `feefix-2` 36/37 (E7 again): better, not yet reliable | `results/sim/generic-2votes-labelfix-1.txt`, `generic-2votes-feefix-{1,2}.txt`, `results/mutants.md` (G9) |
| World transport: a session per call → one persistent session | run `01a27ee7…` deferred 30 deliveries past the 50 s budget | sim world-call latency median 11 → 2 ms, p95 48 → 15 ms, same 37/37 checks | `results/sim/template-session-per-call.world.json`, `template-1.world.json` |
| Model route: primary flash-lite → alternate model on 429/503 | free-tier quota per model | in the recorded generic runs, 7 to 13 of 28 to 40 calls were refused and retried on the other model; no ticket was lost | `results/sim/generic-*.calls.jsonl` |
| Outage handling: lookup error = "not found" → defer and retry | a brownout would ask customers for orders they gave | sim brownout case passes | `results/sim/template-1.txt` |

## Checks

| | template (Halden) | generic |
|---|---|---|
| holdout checks | 22 (`checks/halden_trail/test_examples.py`) | 27 (`checks/generic/test_guard.py`) |
| planted bugs caught | 10 of 10 | 8 of 10, both survivors equivalent mutants |

Every rule the products enforce has a check. Money checks run more than once: in both orders, twice per planted bug, and two agreeing proposals live (`results/mutants.md`).
