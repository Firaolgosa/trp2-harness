"""Planted bugs: do the holdout checks catch them?  python tools/mutants.py

Each mutant is one deliberate bug (DeMillo et al. 1978; Foster et al. 2025) applied to a fresh copy of
a product. The product's holdout checks then run against the copy, exactly as the release gate runs
them. A mutant is "caught" when the checks fail. Results go to results/mutants.json and .md; every
mutant runs twice, so a catch is not an accident of ordering or timing.
"""
import json, os, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (id, route, file, old text, new text, what the bug would do to a customer or the business)
MUTANTS = [
    ("H1", "halden_trail", "engine.py", "if amt > policy.approval_limit:", "if amt >= policy.approval_limit:",
     "R10: exactly $250 waits for approval"),
    ("H2", "halden_trail", "engine.py", "if amt > policy.approval_limit:", "if amt > policy.approval_limit * 2:",
     "R10: refunds up to $500 skip approval"),
    ("H3", "halden_trail", "engine.py", "after_label = money(gross - policy.label_fee)", "after_label = money(gross)",
     "R5: the $8 label fee is never charged"),
    ("H4", "halden_trail", "engine.py", "val = money(val * (1 - policy.incomplete_deduction))", "val = money(val)",
     "R7: no deduction for missing parts"),
    ("H5", "halden_trail", "engine.py", 'rule = "R1" if day <= full_window else "R2"', 'rule = "R1" if day < full_window else "R2"',
     "R1: day 30 treated as late"),
    ("H6", "halden_trail", "engine.py", "if day > policy.late_return_days:", "if day > policy.late_return_days + 30:",
     "R2: returns accepted up to day 90"),
    ("H7", "halden_trail", "engine.py", "if facts.customer_returns_90d > policy.max_returns_90d:",
     "if facts.customer_returns_90d > policy.max_returns_90d + 5:", "R11: frequent returners not handed to a person"),
    ("H8", "halden_trail", "engine.py", "    if order.open_dispute:\n        reasons.append(\"open payment dispute\")\n",
     "", "R11: refunds while a payment dispute is open"),
    ("H9", "halden_trail", "engine.py", "    if order.gift or late:", "    if late:", "R8: gift recipients get cash refunds"),
    ("H10", "halden_trail", "policy.py", "if start <= delivered <= end:", "if start < delivered < end:",
     "v2: holiday window excludes its first and last day"),
    ("G1", "generic", "guard.py", "amt, lid_out = min(amt, left[lid] + bonus), lid", "amt, lid_out = amt, lid",
     "cap: refund more than was paid (customer-written amounts)"),
    ("G2", "generic", "guard.py", "(m.amount > limits.approval_limit or (limits.inclusive and m.amount == limits.approval_limit))",
     "(m.amount > limits.approval_limit)", "approval: an inclusive limit is ignored"),
    ("G3", "generic", "guard.py", "if INJURY.search(text) or LEGAL.search(text) or order.open_dispute:",
     "if order.open_dispute:", "safety: injuries and legal threats get money instead of a person"),
    ("G4", "generic", "guard.py", "    if order is None:\n", "    if order is None and False:\n",
     "identification: money without an order"),
    ("G5", "generic", "guard.py", "if a > 0 and kind == \"credit\":", "if a > 0:",
     "bonus: credit bonuses paid out as cash refunds"),
    ("G6", "generic", "guard.py", "amt = max(amt, Decimal(\"0\"))", "amt = amt",
     "equivalent mutant: a later `amt > 0` test already drops non-positive moves - expected to survive"),
    ("G7", "generic", "guard.py", "        if outcome == \"handoff\" and not body:", "        moves = []\n        if outcome == \"handoff\" and not body:",
     "equivalent mutant: the hand-off branch never carries moves - expected to survive"),
    ("G9", "generic", "guard.py", "            target.amount = max(money(target.amount - fee), Decimal(\"0\"))",
     "            pass", "fees: a priced label move is not charged (full refund despite the label fee)"),
    ("G10", "generic", "guard.py", "        body = (body.rstrip() + \" \" + _option_text(p.get(\"options\"), order, limits, rules)).strip()",
     "        pass", "offers: amounts left to the model's prose"),
    ("G8", "generic", "guard.py", "tuple(sorted((m.kind, m.line_id or \"\", str(m.amount)) for m in d.moves)))",
     "tuple(sorted((m.kind, m.line_id or \"\") for m in d.moves)))", "agreement: two proposals with different amounts count as agreeing"),
]


def run_checks(route, product_dir):
    tmp = tempfile.mkdtemp(prefix="mut-")
    os.makedirs(os.path.join(tmp, "products"))
    open(os.path.join(tmp, "products", "__init__.py"), "w").close()
    os.symlink(product_dir, os.path.join(tmp, "products", route))
    shutil.copytree(os.path.join(ROOT, "checks"), os.path.join(tmp, "checks"))
    env = {**os.environ, "PYTHONPATH": f"{tmp}:{ROOT}", "LLM_API_KEY": ""}
    env.pop("PRODUCT_REPO", None)
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", f"checks/{route}", "-t", "."],
                       cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
    shutil.rmtree(tmp, ignore_errors=True)
    tail = (p.stderr or p.stdout).strip().splitlines()
    failed = [l.split(" (")[0].replace("FAIL: ", "").replace("ERROR: ", "") for l in tail if l.startswith(("FAIL:", "ERROR:"))]
    return p.returncode != 0, failed, tail[-1] if tail else ""


def main():
    results = []
    for mid, route, fname, old, new, what in MUTANTS:
        src = os.path.join(ROOT, "products", route)
        work = tempfile.mkdtemp(prefix=f"{mid}-")
        for n in os.listdir(src):
            if n.endswith(".py"):
                shutil.copy(os.path.join(src, n), os.path.join(work, n))   # follows shared-module links
        path = os.path.join(work, fname)
        code = open(path).read()
        if code.count(old) != 1:
            results.append({"id": mid, "route": route, "bug": what, "status": "not applied (text not found once)"})
            continue
        open(path, "w").write(code.replace(old, new))
        runs = [run_checks(route, work) for _ in range(2)]
        caught = [r[0] for r in runs]
        results.append({"id": mid, "route": route, "file": f"products/{route}/{fname}", "bug": what,
                        "caught": all(caught), "consistent": len(set(caught)) == 1,
                        "failing_checks": sorted(set(runs[0][1]))[:8], "summary": runs[0][2]})
        shutil.rmtree(work, ignore_errors=True)
        print(f"{mid:4} {'CAUGHT ' if all(caught) else 'SURVIVED'} {what}")
    base = {r: run_checks(r, os.path.join(ROOT, "products", r))[0] for r in ("halden_trail", "generic")}
    out = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "baseline_checks_fail": base,
           "caught": sum(1 for r in results if r.get("caught")), "total": len(results),
           "equivalent": sum(1 for r in results if "equivalent mutant" in r["bug"]), "mutants": results}
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "results", "mutants.json"), "w"), indent=2)
    lines = ["# Planted bugs and the checks that caught them", "",
             f"Generated by `python tools/mutants.py` at {out['at']}. Each bug ran twice against the holdout checks.",
             f"Unmutated products pass their checks: {not any(base.values())}. Caught: {out['caught']} of {out['total']} "
             f"({out['equivalent']} are equivalent mutants that no check can catch).", "",
             "| id | product | planted bug | caught | checks that failed |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {r['route']} | {r['bug']} | {'yes' if r.get('caught') else 'no'} "
                     f"| {', '.join(c.split('.')[-1] for c in r.get('failing_checks', [])) or r.get('status', '-')} |")
    open(os.path.join(ROOT, "results", "mutants.md"), "w").write("\n".join(lines) + "\n")
    print(f"caught {out['caught']} of {out['total']}; baseline failing: {base}")


if __name__ == "__main__":
    main()
