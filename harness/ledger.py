"""Append-only records: ledger/stages.jsonl, deliveries/<run>.jsonl, conversations/<order>.jsonl, logs/."""
import json, os, time

ROOT = "."   # run.py chdirs into the data directory
CURRENT_RUN = {"id": "unknown"}


def _append(path, rec):
    path = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rec.setdefault("at", time.time())
    with open(path, "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def stage(product, stage, *, harness, model, outcome, started, commit=None, tokens_in=0, tokens_out=0,
          cost_usd=0.0, run_id=None, order_id=None, detail=None):
    _append("ledger/stages.jsonl", {
        "run_id": run_id or CURRENT_RUN["id"], "order_id": order_id, "product": product, "stage": stage,
        "harness": harness, "model": model, "tokens_in": tokens_in, "tokens_out": tokens_out,
        "cost_usd": cost_usd, "seconds": round(time.time() - started, 3), "outcome": outcome,
        "commit": commit, "detail": detail})


def record_delivery(args, result):
    _append(f"deliveries/{CURRENT_RUN['id']}.jsonl", {
        "request_id": args.get("request_id"), "product_id": args.get("product_id"), "kind": args.get("kind"),
        "virtual_now": args.get("virtual_now"), "status": result.get("status"),
        "served_by_version": result.get("served_by_version"), "summary": result.get("summary"),
        "ms": result.get("ms")})


def delivery_event(rid, what):
    _append("logs/delivery_events.jsonl", {"request_id": rid, "event": what})


def webhook_event(wid, ev):
    _append("logs/webhooks.jsonl", {"webhook_id": wid, "event": ev})


def conversation(order_id, persona, question, answer):
    _append(f"conversations/{order_id}.jsonl", {"run_id": CURRENT_RUN.get("id"), "persona": persona,
                                               "question": question, "answer": answer})


def gate(product, version, passed, report):
    _append("ledger/gate.jsonl", {"product": product, "version": version, "passed": passed, "report": report})


def release(product, version, commit, run_id, kind):
    _append("ledger/releases.jsonl", {"product": product, "version": version, "commit": commit,
                                       "run_id": run_id, "kind": kind})
