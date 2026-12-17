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

## Checks and how builders are kept from them

Holdout checks live in `checks/<route>/` in the harness repository:
- `test_examples.py` (Halden, 22 checks): the brief's examples plus edge cases.
- `test_guard.py` (generic, 24 checks): hostile proposals plus checks of the built mold itself.

Builders copy `products/<route>/*.py` only; `checks/` is never copied into a product repository. The gate copies the checks and the built repository into a temporary folder and runs them there. A release ships only if they pass, and the result goes to `ledger/gate.jsonl`.

Money checks run twice: guard tests feed the same moves in both orders, and live money decisions need two agreeing proposals. `tools/mutants.py` plants 18 known bugs and records which the checks catch (`results/mutants.md`).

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
