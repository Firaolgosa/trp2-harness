#!/bin/bash
# Record sim runs as evidence: results/sim/<name>.txt (driver output) + .stages.jsonl + .calls.jsonl
cd "$(dirname "$0")/.."
rec() {  # name, then env assignments
  name=$1; shift
  D=$(mktemp -d)
  env "$@" SIM_DATA=$D sim/run_sim.sh > results/sim/$name.txt 2>&1
  cp $D/ledger/stages.jsonl results/sim/$name.stages.jsonl 2>/dev/null
  cp $D/ledger/model_calls.jsonl results/sim/$name.calls.jsonl 2>/dev/null
  .venv/bin/python - "$D" "$name" <<'PY'
import json, sys, statistics
d, name = sys.argv[1], sys.argv[2]
ms = [json.loads(l).get("ms") for l in open(f"{d}/logs/world_calls.jsonl")]
ms = sorted(m for m in ms if m is not None)
json.dump({"world_calls": len(ms), "median_ms": statistics.median(ms), "p95_ms": ms[int(len(ms) * .95)]},
          open(f"results/sim/{name}.world.json", "w"))
PY
  rm -rf $D
}
[ -n "$ONLY_FIX" ] || rec template-1
[ -n "$ONLY_FIX" ] || rec template-session-per-call WORLD_SESSION_PER_CALL=1
[ -n "$ONLY_FIX" ] || for i in 1 2 3; do rec generic-2votes-$i HARNESS_ROUTE=generic SIM_LLM=1; done
[ -z "$ONLY_FIX" ] || for i in 1 2; do rec generic-2votes-offerfix-$i HARNESS_ROUTE=generic SIM_LLM=1; done
[ -n "$ONLY_FIX" ] || rec generic-1vote-1 HARNESS_ROUTE=generic SIM_LLM=1 DECIDE_VOTES=1
echo done
