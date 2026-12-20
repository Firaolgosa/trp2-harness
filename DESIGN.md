# Design

## Front door

One `Factory` (`harness/core.py`) implements contract v1. Two transports feed it the same calls:
- **Relay** (`harness/relay.py`) connects out to Sim Hours. It keeps two polls waiting and acks each item before handling it.
- **HTTP** (`harness/server.py`, MCP streamable HTTP on `$PORT`) can check Standard Webhooks signatures.

The contract's repeat rules are handled like this:
- `submit_order` answers a repeated order with the first reply word for word.
- Order, product, delivery and app state are keyed by run, so an order id reused in a new run starts a new build.
- `deliver` keys each answer by product and `request_id`. A repeated request gets the stored answer, and a request still in flight waits for it.
- Every delivery answers within 50 s. If work runs longer, the answer is `deferred` and the work finishes in the background.

## Discovery and the mold

Discovery calls `view` for the brief and the people, then reads every policy page (`policy_list`, `policy_read`). Then it interviews, up to 55 questions (Sim Hours allows 60):
- **Known scenario** (Halden): 43 targeted questions, plus each person's suggested questions.
- **Unknown client:**
  - A model plans about 40 one-topic questions from the brief, each person's role and the written policy.
  - It then reads the answers and plans follow-ups: invitations to "ask me about X", vague limits, and topics nobody covered.
  - The scripted questions are the fallback.

Every question and answer goes to `conversations/<order>.jsonl`.

The mold is built in three steps (`harness/generic.py`):
1. **Parse the written rules.** Numbered rules (`R1 …`) are copied word for word by code, never by a model.
2. **Add what the model finds:**
   - every requirement a person stated that the written rules miss, as a new numbered rule with its source (`persona:<id>`);
   - every assumption nobody confirmed, as a default (`D1 …`) with its reason;
   - the approval limit and channel, and the reply signature and style;
   - which rule ids handle identification, hand-offs and approvals.
3. **Fall back if needed.** If the model is down, patterns read the limit and channel from the text and say so in a default.

Change orders rewrite only the affected rules (`apply_change`), keep the edit record in `mold.json`, and bump the policy version.

## Stages and routing

The stages are discover → mold → implement → evaluate → deploy → release. Each writes a line to `ledger/stages.jsonl` with its harness, model, tokens, cost, seconds and outcome.

**Product route.** A scenario with a tested template (Halden Trail) uses it. Any other client takes the generic path (`HARNESS_ROUTE=generic` forces it). The reason: a template beats a model where we already know the client, and an unknown client has only its mold. The generic path was measured on Halden as if unknown (RESULTS.md).

**Model route:**
- The primary model is a cheap, fast chat model, with a second model as fallback. A 429 or 503 is waited out, then the other model (with its own quota) is tried.
- In the sandbox the service's own models are discovered and verified at start.

**Decision route** (generic product, `products/generic/app.py`):
- A model applies the mold's rules to a ticket. It shows its working and proposes JSON: outcome, moves with a base amount plus fee, deduction and bonus adjustments each citing a rule, and the reply.
- When money or goods would move, a second independent proposal must agree on outcome, lines and amounts. If they disagree, a third proposal breaks the tie; with no majority, a person decides.
- When the model is unavailable, the delivery is deferred and retried. Only the final retry hands the ticket to a person.

**Guard rails** (`products/generic/guard.py`, pure code) apply whatever the model says:
- with no identified order, no money moves and the customer is asked for it;
- injury, safety, legal threats and open disputes go to a person;
- only real line ids and known move kinds are accepted;
- each line is capped at what was paid less what was already returned; a rule-cited store-credit bonus may exceed that by at most 25%;
- fees are summed by code, never below zero;
- any refund or credit above the client's limit waits for approval (inclusive limits supported);
- code states the exact total in the reply and signs it once.

The model never sets an amount that code has not bounded.

**Desk route** (generic products). The mold records the world's tool list, and `desk_kind` in
`harness/pipeline.py` picks one of two desks:
- the **refund desk** (`app.py` and `guard.py`, above) for worlds with line-item refund tools, such as Halden;
- the **tool-catalog desk** (`products/generic/tooldesk.py`) for every other world, such as Larkspur Pantry,
  whose tickets are skips, pauses, swaps, address changes, complaints and a scheduled packing report.

The tool-catalog desk:
- **Facts.** It calls each read-only tool (one with no idempotency key) whose arguments it can fill from ids it
  already knows, for up to three rounds.
- **Proposal.** A model applies the mold's rules and proposes write actions from the world's tool list.
  Replies, statuses, approvals and the packing report are done by code, never by the model.
- **Guard (code).** It drops unknown tools and arguments. It refuses:
  - an id that is not in the facts;
  - a free-text value (an address, a meal) that is not in the ticket or the facts;
  - a swap into a meal carrying an allergen the customer declared;
  - a merge of any ticket other than the current one.
  Money must be a whole number of items at the order's own line prices. Without line prices, no money moves.
- **Approvals.** A rule scoped to a kind of customer ("customer ids starting with 'office-' need approval in
  #office-orders") holds every action for that approval, as does any amount over a named limit.
- **Agreement.** Money needs two agreeing proposals. If they disagree, a person decides.
- **Refusals.** When the world refuses an action (an unknown subscription, bad arguments), the desk decides once
  more with that fact, then hands the ticket to a person. It never retries a refused call.
- **Exactly once.** Each write's idempotency key comes from what it does (order, tool, amount, items), so a
  duplicate ticket about the same box replays instead of paying twice.

## Checks and how builders are kept from them

Holdout checks live in `checks/<route>/` in the harness repository. `checks/COVERAGE.md` lists, for every check, the rule it covers and what it would miss, and describes the gate's configuration:
- `test_examples.py` (Halden, 22 checks): the brief's examples plus edge cases.
- `test_guard.py` (generic refund desk, 27 checks): hostile proposals plus checks of the built mold itself.
- `test_tooldesk.py` (generic tool desk, 19 checks): hostile proposals against a fake world with the real Larkspur tool schemas (`sim/larkspur_fake.py`, `sim/fixtures/larkspur_tools.json`). No model is involved.

Builders copy `products/<route>/*.py` only; `checks/` is never copied into a product repository. The gate copies the checks and the built repository into a temporary folder and runs them there. The model key is removed from the gate's environment, so no check can reach a model and a pass is the same every time. A release ships only if they pass, and the result goes to `ledger/gate.jsonl`.

Money checks run twice: guard tests feed the same moves in both orders, and live money decisions need two agreeing proposals. `tools/mutants.py` plants 20 known bugs and records which the checks catch (`results/mutants.md`).

## Deployment and the traffic channel

Each version loads as its own module from its own repository commit. Health means it can list the world's tools. The router (`harness/router.py`) handles traffic:
- each request is pinned to the live version for its whole life;
- `switch()` points new requests at the new version at once;
- the old version is drained before it is dropped;
- every answer names the version that served it.

App state lives in a per-product scoped store, so v1 and v2 share idempotency keys and saved plans and a ticket is never acted on twice across the switch.

Every world side effect carries an idempotency key derived from ticket, action and target. Sim Hours replays the first answer for a repeated key, errors included, so a retry with a different channel spelling uses a different key. Approval decisions arrive by webhook and, as a backup, by polling (`APPROVAL_POLL_S`). A `first_time` guard makes the action exactly-once whichever arrives first.

## How a change goes live

A change order:
1. builds v1.(n+1): template config, or a rewritten mold;
2. commits it to the product repo, with an issue, and pushes it;
3. runs the same holdout gate;
4. loads the new version beside the live one and waits for health;
5. switches traffic;
6. reports the change live with the commit sha, while deliveries continue on whichever version they were pinned to.

The new policy applies to every ticket handled after the change's `virtual_now`.
