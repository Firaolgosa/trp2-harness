#!/bin/bash
# Run the sandbox image end to end against the local fake world: the same driver checks as run_sim.sh,
# with the harness inside the linux/amd64 container (as Sim Hours runs it) and a bare git remote mounted
# as SIMHOURS_GIT_REMOTE, so every release commit can be checked in the remote afterwards.
cd "$(dirname "$0")/.."
IMAGE=${IMAGE:-trp2-harness:local}
DATA=${SIM_DATA:-/tmp/trp2-sim-container}; rm -rf "$DATA"; mkdir -p "$DATA/remote" "$DATA/work"
git init -q --bare "$DATA/remote/products.git"
FD=whsec_$(printf 'frontdoorsecretfrontdoorsecret12' | base64); WH=whsec_$(printf 'webhooksecretwebhooksecret123456' | base64)
.venv/bin/python sim/fake_world.py 9101 > "$DATA/world.log" 2>&1 & W=$!
CID=$(docker run -d --platform linux/amd64 -p 9201:8080 -e PORT=8080 -e FRONT_DOOR_SECRET=$FD -e APPROVAL_POLL_S=3 \
  -e SIMHOURS_WORKDIR=/work -e SIMHOURS_GIT_REMOTE=/remote/products.git -e SIMHOURS_BUDGET_USD=1 \
  -v "$DATA/remote:/remote" -v "$DATA/work:/work" --add-host host.docker.internal:host-gateway $IMAGE)
trap "kill $W 2>/dev/null; docker logs $CID > $DATA/container.log 2>&1; docker rm -f $CID >/dev/null" EXIT
for i in $(seq 1 120); do curl -s localhost:9201/health >/dev/null && break; sleep 0.5; done
SIM_WORLD_URL_FOR_HARNESS=http://host.docker.internal:9101 .venv/bin/python sim/driver.py http://127.0.0.1:9201 http://127.0.0.1:9101 "$FD" "$WH"
echo "--- release commits in the git remote:"
git --git-dir="$DATA/remote/products.git" log --all --oneline
