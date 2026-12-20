# trp2-harness: a verified delivery harness

A software factory behind one front door (Factory contract v1: `describe`, `submit_order`,
`order_status`, `deliver`). Given an order from a client it has never met, it:
1. interviews the client's people;
2. writes a mold of numbered rules;
3. builds a product repository;
4. gates the release on holdout checks it keeps to itself;
5. deploys the product and routes traffic to it by version;
6. ships change orders blue-green while deliveries keep flowing.

DESIGN.md explains how. RESULTS.md says what happened, and CLAIMS.md says what we claim and on what evidence.

## Start it

Local, over the Sim Hours relay (no public address needed):

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # fill in SIMHOURS_RELAY_KEY and a model key; .env is never committed
.venv/bin/python run.py relay
```

Over HTTPS, serving the front door on `$PORT` at `/mcp`: `.venv/bin/python run.py http` (set
`FRONT_DOOR_SECRET` to verify Standard Webhooks signatures). Run only one copy at a time.

Container (built for the Sim Hours sandbox, which was dropped from week 2's evaluation; kept for running the harness elsewhere):

```bash
docker buildx build --platform linux/amd64 -t trp2-harness .
docker run -e PORT=8080 -e SIMHOURS_MODEL_OPENAI_BASE_URL=... -e SIMHOURS_MODEL_API_KEY=... \
  -e SIMHOURS_BUDGET_USD=5 -e SIMHOURS_GIT_REMOTE=... -e SIMHOURS_WORKDIR=/work -p 8080:8080 trp2-harness
```

Here is what the container does with the SIMHOURS_ settings:
- **Model service.** At start, `llm.configure()` finds the service's base path and lists its models. It skips non-chat models, pings each candidate, and keeps the first two that answer.
- **Budget.** Every call is metered against 90% of `SIMHOURS_BUDGET_USD`. The service's own cost header is used when it sends one, otherwise a list-price table. When the budget runs out, tickets go to a person.
- **Releases.** Every release commit is pushed to `SIMHOURS_GIT_REMOTE`, to `main` and `products/<product>`.
- **Working files.** Ledger, repositories and state live in `SIMHOURS_WORKDIR`.

Checks, sim and figures:

```bash
.venv/bin/python -m unittest discover -s checks/halden_trail -t .   # template product's holdout checks
.venv/bin/python -m unittest discover -s checks/generic -t .        # guard rails for any generic product
sim/run_sim.sh                                                     # end to end against a local fake world
HARNESS_ROUTE=generic SIM_LLM=1 sim/run_sim.sh                     # the generic path, model deciding
.venv/bin/python tools/report.py                                     # records, RELEASES.md, results/figures.md, conversations/INDEX.md
.venv/bin/python sim/larkspur_sim.py                                 # tool desk on a fake Larkspur world, model deciding
.venv/bin/python tools/mutants.py                                  # planted bugs vs checks -> results/mutants.md
.venv/bin/python tools/report.py                                   # records -> results/figures.md, RELEASES.md
```

## Registered coding harnesses and models

`describe` reports the harnesses and models below, from `harness/builders.py`. Each stage records which one it used in `ledger/stages.jsonl`.

| harness | used for | model |
|---|---|---|
| `template-builder` | known scenario (Halden Trail): tested template plus that run's config | none |
| `model-planned-questions` | discovery for an unknown client: questions per person, then follow-ups | chat model |
| `mold-writer` | written policy plus interviews → numbered rules, marked defaults, reasons | chat model |
| `mold-builder` | generic product repo: refund desk or tool-catalog desk (by the world's tools), guard rails, the client's `mold.json` | none |
| `holdout-checks` | release gate, run outside the product repo | none |
| product at run time | the template reads tickets with a model (keyword fallback); generic products propose decisions with a model, checked by code | chat model |

Models:
- **Local runs:** `gemini-3.5-flash-lite`. Until the second Larkspur run this was through Google's free tier, falling back to `gemini-3.1-flash-lite`. From the final run (`01a28ef1…`) it is through OpenRouter (`google/gemini-3.5-flash-lite`, falling back to `openai/gpt-4.1-mini`), after the free tier refused 70 of 236 calls.
- **Sandbox:** whichever models the Sim Hours service serves, picked by `llm.configure()` as described above.

## Product repositories

The harness creates each product repository under `<workspace>/products/<product_id>`. Each holds:
- the code;
- `mold.json`, holding the rules, defaults, reasons and sources;
- `release.json`;
- `issues/NNNN.md`, one per build or change;
- a commit per release, naming the run, the order and the issue.

The published copies:
- Halden Trail: https://github.com/Firaolgosa/trp2-halden-trail (`main` is the 94-point run; `runs/<product_id>` holds every run's product; its README lists each run's score)
- Friday scenario (Larkspur Pantry): https://github.com/Firaolgosa/trp2-friday-product. The harness pushed each run's product to `products/<product_id>`. `main` is the best run's product (`01a28fab…`, score 69, also `products/larkspur-pantry-e5b827`); its README lists every run's branch and score. Each product's mold is also copied to `molds/` in this repository.

## Credit

Libraries used:
- MCP Python SDK (`mcp`, client and server);
- `httpx`;
- `uvicorn` and `starlette`;
- `pydantic`.

No third-party code is copied into this repository.

Everything under `harness/`, `products/`, `checks/`, `sim/` and `tools/` was written for this project by the
author with Claude Code (Anthropic) as the coding assistant. The holdout checks were written from the client's
briefs, not from the code. The Standard Webhooks signature check in `harness/signing.py` follows the published
spec and was written here.
