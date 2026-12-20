"""Figures from records, never by hand.  python tools/report.py [--data data]

1. Copies the run records (ledger/, conversations/, deliveries/) from the harness data folder into the
   repository, so every figure below has its file in the repo. logs/ and state/ stay out: they hold
   world tokens and the relay's raw traffic.
2. Writes results/figures.md (cost and time per stage, deliveries per run, model calls) and RELEASES.md
   (every release with its commit, and whether that commit is in the product repository).
"""
import argparse, collections, glob, json, os, shutil, statistics, subprocess, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def jl(path):
    out = []
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return out


def utc(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)) if ts else "-"


def commit_in_repo(repo, sha):
    if not sha or not os.path.isdir(os.path.join(repo, ".git")):
        return None
    r = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=repo, capture_output=True)
    return r.returncode == 0


def export(data):
    for d in ("ledger", "conversations", "deliveries"):
        src, dst = os.path.join(data, d), os.path.join(ROOT, d)
        if os.path.isdir(src):
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
    # Each product's live mold (the rules its desk runs on), next to the conversations it came from.
    molds = os.path.join(ROOT, "molds")
    for p in glob.glob(os.path.join(data, "workspace", "products", "*", "mold.json")):
        os.makedirs(molds, exist_ok=True)
        shutil.copy(p, os.path.join(molds, os.path.basename(os.path.dirname(p)) + ".mold.json"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(ROOT, "data"))
    ap.add_argument("--no-export", action="store_true")
    a = ap.parse_args()
    if not a.no_export:
        export(a.data)
    L = os.path.join(ROOT, "ledger")
    stages, releases, calls = jl(f"{L}/stages.jsonl"), jl(f"{L}/releases.jsonl"), jl(f"{L}/model_calls.jsonl")
    deliveries = {os.path.basename(p)[:-6]: jl(p) for p in sorted(glob.glob(os.path.join(ROOT, "deliveries", "*.jsonl")))}

    runs = collections.OrderedDict()
    for s in stages:
        runs.setdefault(s.get("run_id") or "unknown", {"stages": [], "product": s.get("product")})["stages"].append(s)
    for rid in deliveries:
        runs.setdefault(rid, {"stages": [], "product": None})

    md = ["# Figures (generated)", "",
          f"Written by `python tools/report.py` at {time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime())} from the files named "
          "under each table. Times are UTC wall clock on the harness machine; Sim Hours' virtual time is in the delivery records.", ""]

    md += ["## Deliveries per run", "", "Source: `deliveries/<run_id>.jsonl` (one line per delivery and its answer).", "",
           "| run | first delivery | deliveries | handled | deferred | rejected | served by version |", "|---|---|---|---|---|---|---|"]
    for rid, ds in deliveries.items():
        st = collections.Counter(d.get("status") for d in ds)
        ver = collections.Counter(d.get("served_by_version") for d in ds)
        md.append(f"| `{rid}` | {utc(min((d.get('at') or 0) for d in ds) if ds else 0)} | {len(ds)} | {st.get('handled', 0)} "
                  f"| {st.get('deferred', 0)} | {st.get('rejected', 0)} | {', '.join(f'v{k}: {v}' for k, v in sorted(ver.items(), key=str))} |")

    md += ["", "## Cost and time per stage", "",
           "Source: `ledger/stages.jsonl`. Cost is what the model service charged or the list price for the tokens; "
           "the Gemini free tier used for local runs costs 0.", ""]
    for rid, r in runs.items():
        if not r["stages"]:
            continue
        md += [f"### Run `{rid}`", "", "| order | stage | harness | model | tokens in | tokens out | cost USD | seconds | outcome |",
               "|---|---|---|---|---|---|---|---|---|"]
        for s in r["stages"]:
            md.append(f"| {s.get('order_id') or '-'} | {s['stage']} | {s['harness']} | {s['model']} | {s.get('tokens_in', 0)} "
                      f"| {s.get('tokens_out', 0)} | {float(s.get('cost_usd') or 0):.4f} | {s.get('seconds')} | {str(s.get('outcome'))[:70]} |")
        tot = sum(float(s.get("cost_usd") or 0) for s in r["stages"])
        secs = sum(float(s.get("seconds") or 0) for s in r["stages"])
        md += ["", f"Build stages total: {secs:.1f} s, {tot:.4f} USD.", ""]

    md += ["## Model calls", "", "Source: `ledger/model_calls.jsonl` (every attempt, including refused ones). "
           "Calls recorded before run tagging was added are grouped as `untagged`.", "",
           "| run | calls | ok | refused (429/503) | other errors | tokens in | tokens out | cost USD | median ms |",
           "|---|---|---|---|---|---|---|---|---|"]
    by = collections.defaultdict(list)
    for c in calls:
        by[c.get("run_id") or "untagged"].append(c)
    for rid, cs in by.items():
        ok = [c for c in cs if c.get("ok")]
        ms = [c["ms"] for c in ok if c.get("ms")]
        md.append(f"| `{rid}` | {len(cs)} | {len(ok)} | {sum(1 for c in cs if c.get('status') in (429, 503))} "
                  f"| {sum(1 for c in cs if not c.get('ok') and c.get('status') not in (429, 503))} "
                  f"| {sum(int(c.get('tokens_in') or 0) for c in ok)} | {sum(int(c.get('tokens_out') or 0) for c in ok)} "
                  f"| {sum(float(c.get('cost_usd') or 0) for c in ok):.4f} | {int(statistics.median(ms)) if ms else '-'} |")
    purposes = collections.Counter((c.get("purpose") or "?").split(":")[0] for c in calls)
    md += ["", "Calls by purpose: " + ", ".join(f"{k} {v}" for k, v in purposes.most_common()), ""]

    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    open(os.path.join(ROOT, "results", "figures.md"), "w").write("\n".join(md) + "\n")

    ws = os.path.join(a.data, "workspace", "products")
    rel = ["# Releases", "", "Every release the harness reported, from `ledger/releases.jsonl`. "
           "`in repo` is checked with `git cat-file` against the product repository the harness built "
           f"(`<workspace>/products/<product>`), at {time.strftime('%Y-%m-%dT%H:%MZ', time.gmtime())}. "
           "Where the product repository is published, its link is in README.md.", "",
           "| run | product | version | kind | commit | in repo | released (UTC) |", "|---|---|---|---|---|---|---|"]
    for r in releases:
        inrepo = commit_in_repo(os.path.join(ws, r.get("product", "")), r.get("commit"))
        rel.append(f"| `{r.get('run_id')}` | {r.get('product')} | {r.get('version')} | {r.get('kind')} | `{r.get('commit')}` "
                   f"| {'yes' if inrepo else 'no' if inrepo is False else 'repo not on this machine'} | {utc(r.get('at'))} |")
    open(os.path.join(ROOT, "RELEASES.md"), "w").write("\n".join(rel) + "\n")

    # Which run each conversation line belongs to. Older lines carry no run_id: they are matched to the
    # discovery stage (ledger/stages.jsonl) whose time window holds them.
    disc = [s for s in stages if s.get("stage") == "discover" and s.get("at")]
    idx = ["# Conversations by run (generated)", "",
           f"Written by `python tools/report.py` from `conversations/*.jsonl` and the discover stages in "
           f"`ledger/stages.jsonl`. A line with its own `run_id` is counted under it; an older line without one is "
           f"counted under the discovery stage whose window (end time minus its seconds, plus 5 s either side) holds "
           f"its time. The mold written from each run's answers is `molds/<product>.mold.json`.", "",
           "| conversation file | run | product | answers | first answer (UTC) | last answer (UTC) | mold |", "|---|---|---|---|---|---|---|"]
    for path in sorted(glob.glob(os.path.join(ROOT, "conversations", "*.jsonl"))):
        oid = os.path.basename(path)[:-6]
        per = collections.OrderedDict()
        for c in jl(path):
            rid = c.get("run_id")
            if not rid:
                for s in disc:
                    if s.get("order_id") == oid and s["at"] - float(s.get("seconds") or 0) - 5 <= (c.get("at") or 0) <= s["at"] + 5:
                        rid = s["run_id"]; break
            per.setdefault(rid or "unmatched", []).append(c.get("at") or 0)
        for rid, ts in per.items():
            prod = next((s.get("product") for s in stages if s.get("run_id") == rid and s.get("product")), None)
            mold = f"`molds/{prod}.mold.json`" if prod and os.path.exists(os.path.join(ROOT, "molds", f"{prod}.mold.json")) else "-"
            idx.append(f"| `{oid}.jsonl` | `{rid}` | {prod or '-'} | {len(ts)} | {utc(min(ts))} | {utc(max(ts))} | {mold} |")
    open(os.path.join(ROOT, "conversations", "INDEX.md"), "w").write("\n".join(idx) + "\n")
    print(f"{len(runs)} runs, {sum(len(v) for v in deliveries.values())} deliveries, {len(calls)} model calls, {len(releases)} releases")


if __name__ == "__main__":
    main()
