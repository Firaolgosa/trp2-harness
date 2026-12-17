#!/bin/bash
# Run the harness against the fake world end to end. Uses a throwaway data dir.
cd "$(dirname "$0")/.."
DATA=${SIM_DATA:-/tmp/trp2-sim}; rm -rf "$DATA"; mkdir -p "$DATA"
FD=whsec_$(printf 'frontdoorsecretfrontdoorsecret12' | base64); WH=whsec_$(printf 'webhooksecretwebhooksecret123456' | base64)
.venv/bin/python sim/fake_world.py 9101 > "$DATA/world.log" 2>&1 & W=$!
export APPROVAL_POLL_S=${APPROVAL_POLL_S:-3}
[ -n "$SIM_LLM" ] || export LLM_API_KEY=   # keyword-only unless SIM_LLM=1
HARNESS_DATA="$DATA" FRONT_DOOR_SECRET=$FD PORT=9201 .venv/bin/python run.py http > "$DATA/harness.out" 2>&1 & H=$!
trap "kill $W $H 2>/dev/null" EXIT
for i in $(seq 1 40); do curl -s localhost:9201/health >/dev/null && curl -s -m 1 -o /dev/null -X POST localhost:9101/mcp && break; sleep 0.25; done
.venv/bin/python sim/driver.py http://127.0.0.1:9201 http://127.0.0.1:9101 "$FD" "$WH"
