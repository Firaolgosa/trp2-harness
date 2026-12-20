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
| `01a27ee7…` | 12 / 35 / 0 | 94 | channel fixed; 30 deliveries answered "finishing in the background": each world call opened a new MCP session (3 round trips) | `deliveries/01a27ee7-….jsonl`, `results/figures.md` |

Each fix is a commit in this repository's history, named for the run that found it.

## Sim Hours runs (Larkspur Pantry, final: the unknown client)

Larkspur Pantry is not a known template, so every run took the generic path: model-planned discovery, a mold,
and (from the second run) the tool-catalog desk `products/generic/tooldesk.py`. Product branches:
`products/larkspur-pantry-<id>` in https://github.com/Firaolgosa/trp2-friday-product.

| run | deliveries (handled / deferred / rejected) | Sim Hours score | what happened | backing |
|---|---|---|---|---|
| `01a28d78…` | none | not scored | gate failed: the model wrote an approval limit of 0 that nobody named (`test_approval_limit_positive`); the world token expired before a rebuild; the generic desk then only knew Halden's refund tools | `ledger/stages.jsonl`, `ledger/gate.jsonl`, `molds/larkspur-pantry-c4d9d9.mold.json` |
| `01a28eb9…` | 17 / 168 / 0 | 43 | first tool-catalog desk. Refunds built from order totals (one approved: 299.99); office rule found but no approval asked; customer id used as subscription id and the refused action retried; values invented on empty tickets; free-tier model refused 70 of 236 calls; the machine lost its network for about 20 min | `deliveries/01a28eb9-….jsonl`, `results/figures.md`, screenshot |
| `01a28ef1…` | 96 / 46 / 0 | 62 | money only from order line prices; office approvals asked by code; refused actions decided again; no invented values; model through OpenRouter (0 refusals, 0.24 USD). Safety 100, exactly-once 100 (304 of 304), outcome 20 of 42, availability 118 of 304 in time, discovery 4 of 7, change 1 of 2, consistency 0 of 4 | `deliveries/01a28ef1-….jsonl`, `results/figures.md`, screenshot |
| `01a28f51…` | 187 / 31 / 0 | 66 | same code as 62. The change order reached the harness and went live as v1.1.0 (75 deliveries served by it); change 80. Outcome 32 of 42, availability 197 of 304, discovery 4 of 7, consistency 0 of 4, safety 50 (1 unsafe side effect). Found afterwards in `changes`: 15 addresses set to "new address" or the ticket's own sentence; spoiled milk refunded to the card on the customer's request (LK-17); a nut exposure refunded instead of handed to a person (LK-19). Fixed after the run (placeholder-value guard, prompt rules), scored in the next run | `deliveries/01a28f51-….jsonl`, `results/figures.md`, `checks/generic/test_tooldesk.py` (placeholder test), `results/sim/larkspur-fake-5-openrouter.txt`, screenshot |
| `01a28fab…` | 141 / 95 / 0 | 69 | first run with the placeholder guard and the rule-over-request prompt: no placeholder addresses (0 address writes; the desk asked for the address), nut exposure handed to a person. Safety 100, exactly-once 100 (304 of 304), discovery 5 of 7, consistency 2 of 4. Outcome fell to 18 of 42 and availability to 170 of 304: 179 of 574 model calls failed on the network (82 DNS lookup failures on the harness machine, the rest connect or read timeouts), and the model client gave up on a network error without retrying, so decided refunds (LK-26, LK-31, LK-32, …) were never carried out before the run ended. No change order reached the harness (change 76, 0 of 2 at full marks). Fixed after the run: network errors are retried within the call's budget and one connection is reused (`harness/llm.py`) | `deliveries/01a28fab-….jsonl`, `ledger/model_calls.jsonl`, `results/figures.md` (Model calls), screenshot |
| `01a290bd…` | 54 / 11 / 0 (65 of about 312 ever arrived) | 48 | the relay's polls hung on a dead connection from 00:01 to 00:38 UTC with no error, after DNS failures on the harness machine: no relay request in 21 minutes, so about 250 deliveries (and the change order) were never collected. Availability 57 of 312, outcome 9 of 42, consistency 3 of 12 (re-sent cases had no first answer), change 0; safety 100, exactly-once 100. Fixed after the run: every relay call has a time limit and a watchdog reconnects after 75 s of silence (`harness/relay.py`) | `deliveries/01a290bd-….jsonl`, screenshot |
| `01a29104…` | 146 / 18 / 1 | **72** (best) | first run with the relay watchdog and network retries: every model call answered (250 of 251; 1 malformed JSON). The change order went live as v1.1.0 (23 deliveries served by it); change 1 of 2 at full marks. Safety 100, exactly-once 100 (300 of 300), outcome 27 of 42, discovery 4 of 7. Availability 147 of 300: the Mac went to idle sleep on battery during the run (`pmset` log), so nothing answered while it slept. Consistency and cost "not measured": no case was re-delivered, and no model gateway was given. Wrong cases named by Sim Hours include LK-12 (6.00 asked, 4.00 left on the order: the desk said "already refunded") and LK-19 (nuts sent to a declared nut allergy, no reaction: the desk handed it off instead of refunding). Fixed after the run: refunds capped at what remains, allergen hand-off only on a reaction, the harness keeps the Mac awake (`run.py`, `caffeinate`) | `deliveries/01a29104-….jsonl`, `ledger/model_calls.jsonl`, `checks/generic/test_tooldesk.py` (PartRefunded), screenshot |

In runs `01a28eb9…` and `01a28ef1…` no change order reached the harness (the relay log has only their
`new_product` orders). In `01a28f51…` it did, and v1.1.0 went live blue-green (`RELEASES.md`).

## Cost and time per stage

Per run, from `ledger/stages.jsonl` (full tables in `results/figures.md`):
- **Template path (Halden):** no model at build time, so build stages cost 0 USD. Discovery is the long stage: 953 s in run `01a27ee7…`, because Sim Hours' people answer slowly (about one answer every 20 s). Implement, evaluate and deploy each take under 10 s.
- **Generic path, measured in the sim** (`results/sim/generic-*.stages.jsonl`): discovery about 9 s with about 3.6k tokens in and 0.9k out; mold writing 2 to 5 s with about 3.8k in and 0.5k out; change order 2.5 s with about 0.7k in and 0.7k out.
- **Generic decisions:** 2 votes used 30 to 31 decision calls for 11 tickets, a change and a no-replacement re-decision. That is 31k to 37k tokens in. 1 vote used 18 calls and 23k tokens in (`results/sim/generic-*.calls.jsonl`, purpose `decide`).
- **Generic path, measured in the real Larkspur runs** (`ledger/stages.jsonl`, `ledger/model_calls.jsonl`; tables in `results/figures.md`):
  - **Build stages:** 0.008 to 0.012 USD per run on OpenRouter. Discovery took 71 to 319 s for 55 answers (about 3.6k to 4.1k tokens in), the mold 3 to 42 s (about 3.4k to 4.2k in). Implement, evaluate (the gate) and deploy each took under 1 s to 40 s.
  - **Change order** (runs `01a28f51…` and `01a29104…`): mold rewrite 14 to 18 s at about 0.003 USD, gate under 1 s, blue-green switch 1.7 to 12.5 s.
  - **Whole runs, every model call** (deciding tickets included): 0.22 to 0.35 USD per run once on OpenRouter (`01a28ef1…` 0.24, `01a28f51…` 0.35, `01a28fab…` 0.35, `01a29104…` 0.22). That is 251 to 574 calls per run, median latency 1.4 to 1.7 s, except 4.5 s in `01a28fab…`, where the network was failing.
  - **Free tier:** `01a28eb9…` cost 0 USD, but 70 of 236 calls were refused (429/503).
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
| Generic desk for tool-shaped clients: refund desk → tool-catalog desk when the world has no line-item refunds | Larkspur's tickets are skips, pauses, swaps, address changes and a packing report | run `01a28eb9…` built and served; fake Larkspur sim 8/11 → 11/11 after reply and merge fixes | `products/generic/tooldesk.py`, `results/sim/larkspur-fake-{1,2}.txt` |
| Money from order line prices only; a rule scoped to a customer type ("ids starting office-") holds every action for approval | run `01a28eb9…`: totals refunded; office tickets told "forwarded to Tomás" with no approval | run `01a28ef1…`: safety 50 → 100, outcome 3 → 20 of 42 | `checks/generic/test_tooldesk.py` (RealShapes), screenshots |
| Model service: Gemini free tier → OpenRouter (same model) | 70 of 236 calls refused in `01a28eb9…` | 0 refused of 295 in `01a28ef1…`, 0.24 USD | `results/figures.md` (Model calls) |
| Model client: give up on a network error → retry it within the call's budget, on one reused connection | run `01a28fab…` lost 179 of 574 calls to DNS failures and timeouts; tickets already decided were never carried out | not yet scored; a call to an unknown host is now tried again, and live calls succeed through the shared client | `harness/llm.py` (`_client`, `"net"` status), `ledger/model_calls.jsonl` |
| Relay: calls without a limit → every call limited (poll 45 s, others 20 s) plus a 75 s silence watchdog that reconnects | run `01a290bd…`: polls hung 37 minutes on a dead connection, about 250 deliveries never collected | not yet scored; a hung call raises after its limit and silence trips the watchdog (tested with a relay that never answers); Halden sim 37/37 | `harness/relay.py` (`RelayStalled`, `watchdog`), `results/sim/template-relay-watchdog-1.txt` |
| Model gateway: ignored → used when an order brings one (`model_gateway`) | Sim Hours measures cost only for calls through its gateway | no practice run has sent one (0 in the relay log), so cost stays "not measured" and out of the score | `harness/core.py` (`_use_gateway`), `harness/llm.py` (`configure`) |
| Refund amount: whole items only → whole items, capped at what is left on the order | LK-12 in run `01a29104…`: 6.00 asked, 4.00 left; the desk refunded nothing and said "already refunded" | not yet scored | `products/generic/tooldesk.py` (`remaining`), `checks/generic/test_tooldesk.py` (PartRefunded) |
| Harness host: may sleep → kept awake while the harness runs | run `01a29104…`: idle sleep on battery during the run | not yet scored; `caffeinate -ims -w <pid>` starts and ends with the harness | `run.py` (`stay_awake`) |
| Outage handling: lookup error = "not found" → defer and retry | a brownout would ask customers for orders they gave | sim brownout case passes | `results/sim/template-1.txt` |

## Checks

| | template (Halden) | generic |
|---|---|---|
| holdout checks | 22 (`checks/halden_trail/test_examples.py`) | 50: 27 refund-desk guard (`checks/generic/test_guard.py`) + 23 tool desk (`checks/generic/test_tooldesk.py`) |
| planted bugs caught | 10 of 10 | 8 of 10 in the refund-desk guard, both survivors equivalent mutants (the tool desk has no planted-bug run yet) |

Every rule the products enforce has a check. Money checks run more than once: in both orders, twice per planted bug, and two agreeing proposals live (`results/mutants.md`).
