# Figures (generated)

Written by `python tools/report.py` at 2026-12-20T02:46Z from the files named under each table. Times are UTC wall clock on the harness machine; Sim Hours' virtual time is in the delivery records.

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
| `01a28eb9-16f8-7402-8f4c-11a4313315de` | 2026-12-19 14:38 | 185 | 17 | 168 | 0 | v1.0.0: 185 |
| `01a28ef1-15c1-75b2-8548-a6c197591eff` | 2026-12-19 15:38 | 142 | 96 | 46 | 0 | v1.0.0: 142 |
| `01a28f51-3d0b-74e8-bc3a-0365cb82810c` | 2026-12-19 17:22 | 218 | 187 | 31 | 0 | v1.0.0: 143, v1.1.0: 75 |
| `01a28fab-7094-7553-b2c3-b29220e5b827` | 2026-12-19 19:04 | 236 | 141 | 95 | 0 | v1.0.0: 236 |
| `01a290bd-5da1-7074-b909-91162fd7440c` | 2026-12-19 23:59 | 65 | 54 | 11 | 0 | v1.0.0: 65 |
| `01a29104-617e-71b1-b676-0b340adad626` | 2026-12-20 01:21 | 165 | 146 | 18 | 1 | v1.0.0: 142, v1.1.0: 23 |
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

### Run `01a28d78-65ae-7657-be3a-4332a4c4d9d9`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | gemini-3.5-flash-lite | 3556 | 2565 | 0.0000 | 85.999 | 55 answers |
| larkspur-order-1 | mold | mold-writer | gemini-3.5-flash-lite | 3919 | 740 | 0.0000 | 3.251 | 6 rules, 1 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 2.905 | pushed 16db2eb2567e v1.0.0 to refs/heads/main, refs/heads/products/lar |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 5.809 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.104 | fail |

Build stages total: 98.1 s, 0.0000 USD.

### Run `01a28eb9-16f8-7402-8f4c-11a4313315de`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | gemini-3.5-flash-lite | 4055 | 1654 | 0.0000 | 228.357 | 55 answers |
| larkspur-order-1 | mold | mold-writer | gemini-3.5-flash-lite | 3657 | 832 | 0.0000 | 18.021 | 6 rules, 1 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 5.162 | pushed 116e40fad233 v1.0.0 to refs/heads/products/larkspur-pantry-3315 |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 7.036 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.55 | pass |
| larkspur-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 3.209 | live v1.0.0 |

Build stages total: 262.3 s, 0.0000 USD.

### Run `01a28ef1-15c1-75b2-8548-a6c197591eff`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | google/gemini-3.5-flash-lite | 4043 | 1515 | 0.0050 | 181.128 | 55 answers |
| larkspur-order-1 | mold | mold-writer | google/gemini-3.5-flash-lite | 3723 | 919 | 0.0034 | 10.099 | 9 rules, 2 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 3.656 | pushed edc21aa1491a v1.0.0 to refs/heads/products/larkspur-pantry-591e |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 4.392 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.53 | pass |
| larkspur-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.625 | live v1.0.0 |

Build stages total: 201.4 s, 0.0084 USD.

### Run `01a28f51-3d0b-74e8-bc3a-0365cb82810c`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | google/gemini-3.5-flash-lite | 3907 | 2003 | 0.0062 | 136.577 | 55 answers |
| larkspur-order-1 | mold | mold-writer | google/gemini-3.5-flash-lite | 3859 | 714 | 0.0029 | 8.383 | 5 rules, 2 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 3.97 | pushed 406afc0c2b05 v1.0.0 to refs/heads/products/larkspur-pantry-8281 |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 4.857 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.536 | pass |
| larkspur-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 5.213 | live v1.0.0 |
| - | push | git | none | 0 | 0 | 0.0000 | 3.417 | pushed 617f88485829 v1.1.0 to refs/heads/products/larkspur-pantry-8281 |
| larkspur-change-1 | implement | mold-builder | google/gemini-3.5-flash-lite | 3890 | 560 | 0.0026 | 13.692 | ok |
| larkspur-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.64 | pass |
| larkspur-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 12.528 | live v1.1.0 |

Build stages total: 189.8 s, 0.0117 USD.

### Run `01a28fab-7094-7553-b2c3-b29220e5b827`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | google/gemini-3.5-flash-lite | 3969 | 1869 | 0.0059 | 171.718 | 55 answers |
| larkspur-order-1 | mold | mold-writer | google/gemini-3.5-flash-lite | 3728 | 733 | 0.0030 | 41.815 | 4 rules, 3 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 63.173 | pushed 759e83436c31 v1.0.0 to refs/heads/products/larkspur-pantry-e5b8 |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 65.825 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.588 | pass |
| larkspur-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 39.669 | live v1.0.0 |

Build stages total: 382.8 s, 0.0088 USD.

### Run `01a290bd-5da1-7074-b909-91162fd7440c`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | google/gemini-3.5-flash-lite | 3945 | 2107 | 0.0065 | 70.971 | 55 answers |
| larkspur-order-1 | mold | mold-writer | google/gemini-3.5-flash-lite | 4212 | 674 | 0.0029 | 5.926 | 5 rules, 2 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 4.098 | pushed c96c0ac37719 v1.0.0 to refs/heads/products/larkspur-pantry-d744 |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 4.619 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.554 | pass |
| larkspur-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 2.588 | live v1.0.0 |

Build stages total: 88.8 s, 0.0094 USD.

### Run `01a29104-617e-71b1-b676-0b340adad626`

| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |
|---|---|---|---|---|---|---|---|---|
| larkspur-order-1 | discover | model-planned-questions | google/gemini-3.5-flash-lite | 3829 | 1228 | 0.0042 | 319.085 | 55 answers |
| larkspur-order-1 | mold | mold-writer | google/gemini-3.5-flash-lite | 3441 | 755 | 0.0029 | 7.416 | 6 rules, 2 defaults |
| - | push | git | none | 0 | 0 | 0.0000 | 3.406 | pushed 299b22736da9 v1.0.0 to refs/heads/products/larkspur-pantry-dad6 |
| larkspur-order-1 | implement | mold-builder | none | 0 | 0 | 0.0000 | 3.953 | ok |
| larkspur-order-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.547 | pass |
| larkspur-order-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.718 | live v1.0.0 |
| - | push | git | none | 0 | 0 | 0.0000 | 3.248 | pushed cfda51e3b515 v1.1.0 to refs/heads/products/larkspur-pantry-dad6 |
| larkspur-change-1 | implement | mold-builder | google/gemini-3.5-flash-lite | 6075 | 661 | 0.0035 | 18.149 | ok |
| larkspur-change-1 | evaluate | holdout-checks | none | 0 | 0 | 0.0000 | 0.551 | pass |
| larkspur-change-1 | deploy | in-process | none | 0 | 0 | 0.0000 | 1.748 | live v1.1.0 |

Build stages total: 359.8 s, 0.0106 USD.

## Model calls

Source: `ledger/model_calls.jsonl` (every attempt, including refused ones). Calls recorded before run tagging was added are grouped as `untagged`.

| run | calls | ok | refused (429/503) | other errors | tokens in | tokens out | cost USD | median ms |
|---|---|---|---|---|---|---|---|---|
| `untagged` | 275 | 238 | 36 | 1 | 86222 | 20678 | 0.0000 | 2265 |
| `01a28d78-65ae-7657-be3a-4332a4c4d9d9` | 3 | 3 | 0 | 0 | 7475 | 3305 | 0.0000 | 3229 |
| `01a28eb9-16f8-7402-8f4c-11a4313315de` | 236 | 156 | 70 | 10 | 270156 | 26391 | 0.0000 | 1455 |
| `01a28ef1-15c1-75b2-8548-a6c197591eff` | 295 | 268 | 0 | 27 | 491983 | 36945 | 0.2399 | 1547 |
| `01a28f51-3d0b-74e8-bc3a-0365cb82810c` | 409 | 406 | 0 | 3 | 724175 | 52572 | 0.3487 | 1713 |
| `01a28fab-7094-7553-b2c3-b29220e5b827` | 574 | 395 | 0 | 179 | 747719 | 49348 | 0.3477 | 4459 |
| `01a290bd-5da1-7074-b909-91162fd7440c` | 111 | 107 | 0 | 4 | 197457 | 15352 | 0.0976 | 1573 |
| `01a29104-617e-71b1-b676-0b340adad626` | 251 | 250 | 0 | 1 | 478241 | 30891 | 0.2207 | 1397 |

Calls by purpose: decide 1856, halden.extract 275, discover 14, mold 9

