# Claims

Each claim names the files that back it. Figures come from `tools/report.py` (records to tables) and
`tools/mutants.py` (planted bugs), never typed by hand. Known gaps are listed below; nothing is left out on purpose.

| # | claim | backing files |
|---|---|---|
| C1 | The front door implements Factory contract v1 over the relay and HTTPS. A repeated `submit_order` or `deliver` returns the first answer; an order id reused in a new run builds again. | `harness/core.py`, `harness/relay.py`, `harness/server.py`; `sim/driver.py` checks "repeat gives the identical answer", "same request_id returns first result", "new run, same order id: a new product"; `results/sim/template-1.txt` |
| C2 | Products are built by the harness, one repository per client (each product on its own branch where the client repository is shared), with mold, code, issues and a commit per release that names the run, order and issue. Commits carry the harness identity (`trp2-harness <harness@trp2.invalid>`); the only other commit is a README added by hand to `trp2-halden-trail` `main`. | `harness/pipeline.py` (`build_repo`); RELEASES.md (`in repo` column checked with `git cat-file`); the product repository links in README.md |
| C3 | Every release passed holdout checks that live outside the product repo and are never copied in. | `harness/pipeline.py` (`gate`); `ledger/gate.jsonl`; `checks/halden_trail/`, `checks/generic/` (`test_guard.py` for the refund desk, `test_tooldesk.py` for the tool desk); `checks/COVERAGE.md` (rule covered and what each check would miss) |
| C4 | The checks catch 18 of 20 planted bugs, and the 2 that survive are equivalent mutants. The first pass caught 14 of 18 and led to two new window-edge checks. | `tools/mutants.py`, `results/mutants.md`, `results/mutants.json`; commit "Planted-bug record" in git history |
| C5 | Money is safe whatever the model says: no money without an order; injury, legal threats and disputes go to a person; per-line caps; approval above the limit; amounts summed by code; customer-written amounts are never used. | `products/generic/guard.py`; `checks/generic/test_guard.py`; `results/mutants.md` (G1–G5, G8–G10); sim injection check in `results/sim/*.txt`; `products/generic/tooldesk.py` (`guard`): for tool-shaped clients, amounts must be whole items at the order's line prices, ids and free-text values must come from the facts, approval rules scoped to a customer type hold every action; `checks/generic/test_tooldesk.py`; Larkspur run `01a28ef1…` safety 100; run `01a28f51…` safety 50, one unsafe side effect (see Known gaps) |
| C6 | Money moves exactly once across retries, duplicate webhooks, duplicate approval decisions, a lost webhook (found by polling) and the blue-green switch. | `products/halden_trail/app.py` (idempotency keys, `first_time`, `poll_approvals`); sim checks "refunded 412 exactly once after duplicate approvals", "approval found by polling without a webhook" in `results/sim/template-1.txt` |
| C7 | Change orders go live blue-green with no dropped delivery, and every answer names the version that served it. | `harness/router.py`; `deliveries/<run>.jsonl` (`served_by_version`); `results/figures.md` "served by version" |
| C8 | Outages defer and retry instead of becoming wrong answers. A payments brownout during lookup does not make the desk ask for an order number. | `products/halden_trail/app.py` (`_absent`); `sim/driver.py` brownout checks; `results/sim/template-1.txt` |
| C9 | An unknown client is handled by a mold-driven product. Measured on Halden as if unknown, and on the Friday client Larkspur Pantry (best score 72, run `01a29104…`), see RESULTS.md. | `harness/generic.py`, `products/generic/`; `results/sim/generic-*.txt` and `.stages.jsonl`; `harness/pipeline.py` (`desk_kind`); `products/generic/tooldesk.py`; `molds/larkspur-pantry-591eff.mold.json`; `conversations/larkspur-order-1.jsonl`; `results/sim/larkspur-fake-*.txt` |
| C10 | Cost and time per stage, and per model call, are recorded. | `ledger/stages.jsonl`, `ledger/model_calls.jsonl`; `results/figures.md` |
| C11 | Scores from Sim Hours runs: Halden Trail interim 0, 47, 83, 91, 94; Larkspur Pantry final 43, 62, 66, 69, 48 and 72 (best: 72, run `01a29104…`). | screenshots attached on the submission page and named in RESULTS.md; run ids match `deliveries/<run_id>.jsonl` |

## Known gaps

- **The generic path is not deterministic.** It depends on the model. Latest recorded runs: 37/37 and 36/37; the repeated miss is E7, where the model sometimes skips the $8 label fee on a gift store credit (it pays the customer $8 too much; it never pays more than the item). Across recorded sims of Halden-as-unknown, the same ticket was sometimes decided differently (`results/sim/generic-*.txt`); the misses are wrong fee application and remedy choice, never unsafe money. Two-vote agreement reduces this but does not remove it.
- **The free-tier model is rate-limited.** It refuses some calls (429/503). Those tickets are deferred and retried, so they finish later than the shift's first answer. This is visible in `ledger/model_calls.jsonl`.
- **Records written before the fix are untagged.** Model calls before run tagging was added are grouped as `untagged` in `results/figures.md`, so per-run model cost exists only for later runs.
- **The world's "not found" error code was never observed.** `_absent` matches common wordings, and on the final retry it treats any lookup error as "not found", so an unknown order is asked for after about 2.5 minutes rather than at once.
- **The interim Halden runs used code from before** the persistent world session and the outage fix. Run `01a27ee7…` deferred 35 of 47 deliveries because of slow per-call sessions (`results/figures.md`).
- **The sandbox image** (linux/amd64, about 106 MB) passes the full sim inside the container: 37/37 checks, every release commit pushed to the mounted remote (`results/sim/container-1.txt`). Two earlier container runs stopped after 26 checks when the front door refused signed calls with 401 at the same point (`results/sim/container-earlier-401.txt`). The cause was not confirmed; clock drift in Docker's emulated VM is suspected. The server now logs the reason and clock skew for every refusal. Sim Hours dropped the sandbox evaluation for week 2, so the image was not submitted; it is kept for clients who want to run the harness themselves.
- **Sim Hours run scores** come from the run pages (screenshots), not from files we produce.
- **Larkspur Pantry, run `01a28ef1…` (62):** outcome 20 of 42 correct; availability 118 of 304 answered in time
  (46 deliveries finished in the background after the time limit); consistency 0 of 4 re-delivered cases;
  discovery 4 of 7 hidden requirements. The re-delivered cases and the missed requirements are not disclosed by
  Sim Hours, so their cause is not known. In run `01a28f51…` the change order went live as v1.1.0 (change 80).
- **Larkspur run `01a28f51…` (66) had one unsafe side effect** and wrote placeholder addresses ("new address")
  on 15 tickets (`kv` changes, summarized in RESULTS.md). The guard now refuses placeholder and sentence values
  (`products/generic/tooldesk.py`, `vague_value`; `checks/generic/test_tooldesk.py`); in the next run (`01a28fab…`, 69) there were no placeholder writes and safety was 100.
  Which action Sim Hours counted as unsafe is not disclosed.
- **Run `01a28fab…` (69) lost 179 of 574 model calls to the network** (DNS failures and timeouts on the
  harness machine, `ledger/model_calls.jsonl`). The model client did not retry network errors, so decided
  refunds were never carried out; outcome fell to 18 of 42. Retrying is fixed in `harness/llm.py` but not yet scored.
  No change order reached the harness in that run.
- **Run `01a290bd…` (48): the relay hung for 37 minutes without an error** and about 250 deliveries were never
  collected. Relay calls now have time limits and a silence watchdog (`harness/relay.py`); not yet scored.
- **Run `01a29104…` (72): availability 147 of 300** because the harness's Mac went to idle sleep on battery.
  The harness now keeps the Mac awake (`run.py`); not yet scored. Consistency was not measured in that run
  (no case was re-delivered), so it is left out of its score.
- **Cost is not measured by Sim Hours** in practice runs: it meters only calls through its own model gateway,
  and no practice order has carried one. The harness now uses `model_gateway` when it is given
  (`harness/core.py`); our own cost per run is in `results/figures.md` (Model calls).
- **Conversations before 20 Dec carry no run id.** `conversations/larkspur-order-1.jsonl` holds all seven
  Larkspur runs' answers. `conversations/INDEX.md` assigns each line to its run by the discovery stage's time
  window in `ledger/stages.jsonl` (all 385 lines matched). New lines carry `run_id` (`harness/ledger.py`).
- **Some rules have no holdout check:** Larkspur's cutoffs (R3) and the spoiled-with-photo remedy are model
  judgments, checked only in the fake sim (`checks/COVERAGE.md`).
- **The first Larkspur build failed its gate** (run `01a28d78…`, `ledger/gate.jsonl`): the model wrote an approval
  limit of 0. The mold now keeps a limit only if someone said that number (`harness/generic.py`, `_said_number`).
- **The fake Larkspur world guesses data shapes.** `sim/larkspur_fake.py` uses the real tool schemas; its data was
  guessed at first and then corrected from what the real run returned (string prices, orders without lines,
  customers without subscriptions). The tool desk has holdout checks but no planted-bug run yet.
- **The Friday product repository's `main` was set by hand.** The harness's pushes to `main` after the first
  (gate-failed) build were not fast-forwards, so each product is on its own branch `products/<product>`
  (`RELEASES.md`). After the final, `main` was moved to the best run's product (`01a28fab…`, 69) and a README
  was added by hand; the first build is still on `products/larkspur-pantry-c4d9d9`.
- **The model service changed during the final** from the Gemini free tier to OpenRouter (same model), after 70 of
  236 calls were refused in run `01a28eb9…` (`results/figures.md`).

## Client note

The desk makes routine refund decisions itself and hands the rest to your people. It is deliberately careful with money:
- it never refunds more than was paid on a line;
- it never uses an amount written by the customer;
- it waits for your approval above your limit;
- it passes injuries, legal threats and disputes to a person.

For a client it already knows, it follows a tested rule engine. For a new client, it learns your rules from your written policy and from interviews with your people. Every rule it uses is numbered, with where it came from, and every assumption is marked with the reason. Please review `mold.json` in your product repository: correcting a rule there and asking for a change is how the desk learns. Where it is unsure, or the model service is down, it waits or asks a person rather than guessing.
