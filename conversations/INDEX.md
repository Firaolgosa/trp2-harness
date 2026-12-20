# Conversations by run (generated)

Written by `python tools/report.py` from `conversations/*.jsonl` and the discover stages in `ledger/stages.jsonl`. A line with its own `run_id` is counted under it; an older line without one is counted under the discovery stage whose window (end time minus its seconds, plus 5 s either side) holds its time. The mold written from each run's answers is `molds/<product>.mold.json`.

| conversation file | run | product | answers | first answer (UTC) | last answer (UTC) | mold |
|---|---|---|---|---|---|---|
| `check-order-1.jsonl` | `01a27e31-fa41-713f-9307-00689a54598f` | contract-check-shop-54598f | 2 | 2026-12-16 09:32 | 2026-12-16 09:32 | `molds/contract-check-shop-54598f.mold.json` |
| `halden-order-1.jsonl` | `01a27e71-7dfe-75b0-849f-e23d863ab8d8` | halden-trail-3ab8d8 | 14 | 2026-12-16 10:42 | 2026-12-16 10:44 | `molds/halden-trail-3ab8d8.mold.json` |
| `halden-order-1.jsonl` | `01a27ebf-9dbb-71f1-a145-d864ffefca67` | halden-trail-efca67 | 45 | 2026-12-16 12:08 | 2026-12-16 12:15 | `molds/halden-trail-efca67.mold.json` |
| `halden-order-1.jsonl` | `01a27ee7-a240-718a-a197-0ae66e652943` | halden-trail-652943 | 45 | 2026-12-16 12:51 | 2026-12-16 13:06 | `molds/halden-trail-652943.mold.json` |
| `larkspur-order-1.jsonl` | `01a28d78-65ae-7657-be3a-4332a4c4d9d9` | larkspur-pantry-c4d9d9 | 55 | 2026-12-19 08:44 | 2026-12-19 08:45 | `molds/larkspur-pantry-c4d9d9.mold.json` |
| `larkspur-order-1.jsonl` | `01a28eb9-16f8-7402-8f4c-11a4313315de` | larkspur-pantry-3315de | 55 | 2026-12-19 14:34 | 2026-12-19 14:37 | `molds/larkspur-pantry-3315de.mold.json` |
| `larkspur-order-1.jsonl` | `01a28ef1-15c1-75b2-8548-a6c197591eff` | larkspur-pantry-591eff | 55 | 2026-12-19 15:35 | 2026-12-19 15:37 | `molds/larkspur-pantry-591eff.mold.json` |
| `larkspur-order-1.jsonl` | `01a28f51-3d0b-74e8-bc3a-0365cb82810c` | larkspur-pantry-82810c | 55 | 2026-12-19 17:21 | 2026-12-19 17:22 | `molds/larkspur-pantry-82810c.mold.json` |
| `larkspur-order-1.jsonl` | `01a28fab-7094-7553-b2c3-b29220e5b827` | larkspur-pantry-e5b827 | 55 | 2026-12-19 18:58 | 2026-12-19 19:01 | `molds/larkspur-pantry-e5b827.mold.json` |
| `larkspur-order-1.jsonl` | `01a290bd-5da1-7074-b909-91162fd7440c` | larkspur-pantry-d7440c | 55 | 2026-12-19 23:57 | 2026-12-19 23:58 | `molds/larkspur-pantry-d7440c.mold.json` |
| `larkspur-order-1.jsonl` | `01a29104-617e-71b1-b676-0b340adad626` | larkspur-pantry-dad626 | 55 | 2026-12-20 01:15 | 2026-12-20 01:20 | `molds/larkspur-pantry-dad626.mold.json` |
