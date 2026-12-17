# Figures (generated)

Written by `python tools/report.py` at 2026-12-17T08:31Z from the files named under each table. Times are UTC wall clock on the harness machine; Sim Hours' virtual time is in the delivery records.

## Deliveries per run

Source: `deliveries/<run_id>.jsonl` (one line per delivery and its answer).

| run | first delivery | deliveries | handled | deferred | rejected | served by version |
|---|---|---|---|---|---|---|
| `01a27dd4-5fae-74a7-861a-c535de3be425` | 2026-12-16 07:51 | 3 | 1 | 2 | 0 | v1.0.0: 1, v1.1.0: 2 |
| `01a27e31-fa41-713f-9307-00689a54598f` | 2026-12-16 09:33 | 2 | 0 | 1 | 1 | v1.0.0: 2 |
| `01a27e38-1d30-75a8-b0b5-92b9b31981a4` | 2026-12-16 09:39 | 30 | 30 | 0 | 0 | v1.0.0: 30 |
| `01a27e71-7dfe-75b0-849f-e23d863ab8d8` | 2026-12-16 10:44 | 47 | 34 | 13 | 0 | v1.0.0: 24, v1.1.0: 23 |
| `01a27ebf-9dbb-71f1-a145-d864ffefca67` | 2026-12-16 12:16 | 47 | 25 | 22 | 0 | v1.0.0: 22, v1.1.0: 25 |
| `01a27ee7-a240-718a-a197-0ae66e652943` | 2026-12-16 13:08 | 47 | 12 | 35 | 0 | v1.0.0: 19, v1.1.0: 28 |
| `check-run_id` | 2026-12-15 15:05 | 2 | 0 | 0 | 2 | vNone: 2 |
| `unknown` | 2026-12-16 09:39 | 18 | 11 | 0 | 7 | v1.1.0: 11, vNone: 7 |

## Cost and time per stage

Source: `ledger/stages.jsonl`. Cost is what the model service charged or the list price for the tokens; the Gemini free tier used for local runs costs 0.

### Run `check-run_id`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| check-order_id-change | implement | template-builder | none | 0 | 0 | 0.0000 | 0.095 | ok |
| check-order_id-change | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.072 | pass |
| check-order_id-change | implement | template-builder | none | 0 | 0 | 0.0000 | 0.066 | ok |
| check-order_id-change | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.067 | pass |

Build stages total: 0.3 s, 0.0000 USD.

### Run `01a27dd4-5fae-74a7-861a-c535de3be425`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| check-order-1 | discover | scripted-questions | none | 0 | 0 | 0.0000 | 3.293 | 0 answers |
| check-order-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.102 | ok |
| check-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.099 | pass |
| check-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.201 | live v1.0.0 |
| check-change-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.075 | ok |
| check-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.07 | pass |
| check-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.318 | live v1.1.0 |

Build stages total: 6.2 s, 0.0000 USD.

### Run `01a27e31-fa41-713f-9307-00689a54598f`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| check-order-1 | discover | scripted-questions | none | 0 | 0 | 0.0000 | 24.44 | 2 answers |
| check-order-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.073 | ok |
| check-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.072 | pass |
| check-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 2.302 | live v1.0.0 |

Build stages total: 26.9 s, 0.0000 USD.

### Run `01a27e38-1d30-75a8-b0b5-92b9b31981a4`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| halden-order-1 | discover | scripted-questions | none | 0 | 0 | 0.0000 | 10.35 | 0 answers |
| halden-order-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.087 | ok |
| halden-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.075 | pass |
| halden-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.851 | live v1.0.0 |
| halden-change-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.064 | ok |
| halden-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.077 | pass |
| halden-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.334 | live v1.1.0 |

Build stages total: 13.8 s, 0.0000 USD.

### Run `01a27e71-7dfe-75b0-849f-e23d863ab8d8`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| halden-order-1 | discover | scripted-questions | none | 0 | 0 | 0.0000 | 151.496 | 14 answers |
| halden-order-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.067 | ok |
| halden-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.067 | pass |
| halden-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.449 | live v1.0.0 |
| halden-change-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.066 | ok |
| halden-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.067 | pass |
| halden-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 2.022 | live v1.1.0 |

Build stages total: 155.2 s, 0.0000 USD.

### Run `01a27ebf-9dbb-71f1-a145-d864ffefca67`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| halden-order-1 | discover | scripted-questions | none | 0 | 0 | 0.0000 | 500.692 | 45 answers |
| halden-order-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.075 | ok |
| halden-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.078 | pass |
| halden-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 2.077 | live v1.0.0 |
| halden-change-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.058 | ok |
| halden-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.071 | pass |
| halden-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 4.458 | live v1.1.0 |

Build stages total: 507.5 s, 0.0000 USD.

### Run `01a27ee7-a240-718a-a197-0ae66e652943`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| halden-order-1 | discover | scripted-questions | none | 0 | 0 | 0.0000 | 953.218 | 45 answers |
| halden-order-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 8.467 | ok |
| halden-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.081 | pass |
| halden-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.975 | live v1.0.0 |
| halden-change-1 | implement | template-builder | none | 0 | 0 | 0.0000 | 0.058 | ok |
| halden-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.065 | pass |
| halden-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 6.266 | live v1.1.0 |

Build stages total: 970.1 s, 0.0000 USD.

## Model calls

Source: `ledger/model_calls.jsonl` (every attempt, including refused ones). Calls recorded before run tagging was added are grouped as `untagged`.

| run | calls | ok | refused (429/503) | other errors | tokens in | tokens out | cost USD | median ms |
|---|---|---|---|---|---|---|---|---|
| `untagged` | 275 | 238 | 36 | 1 | 86222 | 20678 | 0.0000 | 2265 |

Calls by purpose: halden.extract 275

