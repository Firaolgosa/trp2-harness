"""Print one line per notable harness event (relay items, errors, world failures, releases).

python sim/watch.py [data_dir]   -- follows the logs from their current end; flushes every line.
"""
import json, os, sys, time

data = sys.argv[1] if len(sys.argv) > 1 else "data"
files = {"relay": os.path.join(data, "logs", "relay.jsonl"),
         "world": os.path.join(data, "logs", "world_calls.jsonl"),
         "log": "harness.log"}
pos = {k: (os.path.getsize(p) if os.path.exists(p) else 0) for k, p in files.items()}
last_disconnect = 0


def show(kind, line):
    global last_disconnect
    if kind == "log":
        if any(w in line for w in ("ERROR", "Traceback", "WARNING")) and "relay connection lost" not in line:
            return line.strip()[:300]
        return None
    try:
        r = json.loads(line)
    except ValueError:
        return None
    if kind == "relay":
        if "item" in r:
            it = r["item"]
            return f"relay item {it.get('kind')} {it.get('tool')} run={it.get('run_id')}"
        if "reply" in r and "error" in r:
            return f"relay reply ERROR {r['error'][:200]}"
        if "connected" in r:
            return "relay connected"
        if "disconnect" in r and time.time() - last_disconnect > 300:   # at most one per 5 min
            last_disconnect = time.time()
            return f"relay down: {str(r['disconnect'])[:160]}"
    if kind == "world":
        if r.get("kind") == "tools":
            return f"world tools seen: {len(r.get('tools', {}))}"
        if r.get("ok") is False:
            return f"world call failed {r.get('tool')}: {str(r.get('out') or r.get('exc'))[:200]}"
        if r.get("tool") in ("mark_build_complete", "report_change_live"):
            return f"world {r['tool']} ok: {str(r.get('out'))[:200]}"
    return None


while True:
    for k, p in files.items():
        if not os.path.exists(p):
            continue
        size = os.path.getsize(p)
        if size < pos[k]:
            pos[k] = 0
        if size > pos[k]:
            with open(p) as f:
                f.seek(pos[k])
                chunk = f.read()
                pos[k] = f.tell()
            for line in chunk.splitlines():
                msg = show(k, line)
                if msg:
                    print(msg, flush=True)
    time.sleep(1)
