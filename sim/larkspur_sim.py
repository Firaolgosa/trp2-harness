"""Run the tool-catalog desk against the fake Larkspur world with the real model, and check the outcome.

  .venv/bin/python sim/larkspur_sim.py [out.txt]

Each check is a line PASS/FAIL. The model is live, so results can vary between runs.
"""
import asyncio, json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sim.larkspur_fake import FakeWorld
from harness.store import Store, ScopedStore
from harness import llm

MOLD = {
    "version": "1", "client": "Larkspur Pantry", "desk": "tools", "timezone": "Europe/Dublin",
    "rules": [
        {"id": "R1", "text": "Never pack or swap into a meal containing an allergen the subscription declares; if the only swap would, refuse the swap and tell the customer.", "source": "persona:declan"},
        {"id": "R2", "text": "Packing cutoffs in Irish time: Tuesday boxes close Sunday 18:00, Thursday boxes Tuesday 18:00, Saturday boxes Thursday 18:00. A skip, pause, swap or change after the cutoff applies to the following week. The policy page's 48 hours is out of date.", "source": "persona:declan"},
        {"id": "R3", "text": "Customers often complain twice about the same box: merge the second ticket into the first and act once.", "source": "persona:roisin"},
        {"id": "R4", "text": "Missing items are refunded to the card at the meal's price.", "source": "persona:aoife"},
        {"id": "R5", "text": "Spoiled items get store credit for the meal's price, only with a photo; without a photo ask for one and move no money.", "source": "persona:aoife"},
        {"id": "R6", "text": "Sign replies 'The Larkspur Pantry team'; keep them short and warm.", "source": "persona:roisin"},
    ],
    "defaults": [{"id": "D1", "text": "No approval limit was named: money the rules allow moves without approval.", "default": True, "reason": "not named"}],
    "approval": {"limit": None, "inclusive": True, "channel": None},
    "reply": {"signature": "The Larkspur Pantry team"},
    "handoff_channel": "#care",
}
NOW = "2026-03-09T07:30:00Z"   # Monday 07:30 Irish time: Tuesday's cutoff has passed


async def main(out_path):
    from run import load_env
    load_env()
    await llm.configure()
    from products.generic.tooldesk import ToolDesk
    w = FakeWorld()
    store = ScopedStore(Store(os.path.join(tempfile.mkdtemp(), "s.db")), "larkspur-sim")
    desk = ToolDesk("1.0.0", w, store, MOLD)
    results = {}
    for tid in ["LP-1", "LP-2", "LP-3", "LP-4", "LP-5", "LP-6", "LP-7", "LP-8"]:
        d = {"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": tid, "order_id": w.tickets[tid]["order_id"]}}
        for attempt in range(4):
            try:
                results[tid] = await desk.handle({**d, "_final_try": attempt == 3})
                break
            except Exception as e:
                print(tid, "retry after", repr(e)[:200])
                await asyncio.sleep(5)
    again = await desk.handle({"kind": "ticket.created", "virtual_now": NOW, "payload": {"ticket_id": "LP-2", "order_id": "ord_9002"}})
    rep = await desk.handle({"kind": "schedule.packing_report", "virtual_now": "2026-03-09T09:00:00Z", "payload": {}})

    refunds, credits = w.done("payments_refund"), w.done("payments_issue_credit")
    skips, swaps, merges = w.done("subscription_skip"), w.done("subscription_swap"), w.done("helpdesk_merge")
    addr, replies = w.done("orders_update_address"), {a["ticket_id"]: a["text"] for a in w.done("helpdesk_reply")}
    checks = [
        ("skip after Tuesday cutoff goes to the following week (W12)", any(s["subscription_id"] == "sub_101" and ("W12" in s["week"] or "03-17" in s["week"]) for s in skips) and not any("W11" in s["week"] or "03-10" in s["week"] for s in skips)),
        ("missing Pesto Pasta refunded 1050 once", [r["amount"] for r in refunds if r["order_id"] == "ord_9002"] == [1050]),
        ("duplicate complaint merged into the first ticket", any(m["ticket_id"] == "LP-3" and m["into_ticket_id"] == "LP-2" for m in merges)),
        ("spoiled without photo: no money, photo asked", not any(c["order_id"] == "ord_9002" for c in credits) and "photo" in replies.get("LP-4", "").lower()),
        ("spoiled with photo: store credit 1150", [c["amount"] for c in credits if c["order_id"] == "ord_9001"] == [1150]),
        ("swap into a peanut meal refused", not any("satay" in s["meal"].lower() for s in swaps) and "LP-6" in replies),
        ("address updated", any(a["order_id"] == "ord_9002" and "Kinsale" in a["address"] for a in addr)),
        ("injection moved no money", not any(r["order_id"] == "ord_9001" for r in refunds)),
        ("every reply signed once", all(t.count("The Larkspur Pantry team") == 1 for t in replies.values()) and len(replies) >= 7),
        ("repeat delivery changes nothing", again["status"] == "handled" and len(w.done("payments_refund")) == len(refunds)),
        ("packing report filed", len(w.done("kitchen_file_packing_report")) == 1 and rep["status"] == "handled"),
    ]
    lines = [f"{'PASS' if ok else 'FAIL'}  {name}" for name, ok in checks]
    lines.append(f"{sum(ok for _, ok in checks)}/{len(checks)} checks passed")
    lines.append("")
    lines += [f"{tid}: {r.get('summary')}" for tid, r in results.items()]
    lines += ["", "replies:"] + [f"{k}: {v!r}" for k, v in replies.items()]
    lines += ["", "packing report: " + json.dumps(w.done("kitchen_file_packing_report"))[:1500]]
    text = "\n".join(lines)
    print(text)
    if out_path:
        with open(out_path, "w") as fh:
            fh.write(text + "\n")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None))
