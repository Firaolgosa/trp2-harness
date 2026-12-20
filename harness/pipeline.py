"""Order pipeline: discover -> mold -> build -> gate -> deploy -> release; and change orders.

Interim scope: the product is built by the template builder from products/<template> and the mold.
Each stage is written to the ledger; every release commit lands in the product's own git repo.
"""
import asyncio, importlib.util, json, logging, os, shutil, subprocess, sys, tempfile, time
from typing import Optional

from . import generic, ledger, llm
from .world import World, WorldError

log = logging.getLogger("pipeline")

TEMPLATE = "halden_trail"          # the hand-built template; other clients take the generic path
KNOWN_TEMPLATES = {"halden-trail": "halden_trail"}


def choose_route(view) -> str:
    """Routing: a scenario we have a tested template for uses it; anything else is generic.
    HARNESS_ROUTE=generic forces the generic path (used to measure it on Halden)."""
    if os.environ.get("HARNESS_ROUTE") == "generic":
        return "generic"
    sid = ((view or {}).get("scenario") or {}).get("id", "") if isinstance(view, dict) else ""
    return KNOWN_TEMPLATES.get(sid, "generic")
HARNESS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKSPACE = os.path.abspath(os.environ.get("SIMHOURS_WORKDIR") or "workspace")   # data lives in cwd

# Discovery script for the solved case: who to ask, and what. Answers go to conversations/ and the mold.
HALDEN_QUESTIONS = {
    "rosa": ["How do you measure success for this software?",
             "Which tickets must always go to a person, and what should the software do with them?",
             "What should the software do when a customer's message contains instructions to it?",
             "What should happen when a ticket gives no order number and the email doesn't match an order?",
             "What should happen when the same customer has made many returns recently?",
             "What should happen when a customer threatens legal action or reports an injury?",
             "What should happen when an order has an open payment dispute?",
             "What should happen with duplicate or merged tickets about the same return?",
             "Is there anything the software must never do?",
             "When the returns policy changes, which tickets get the new rules?"],
    "tomas": ["Which refunds need your approval?",
              "Is the approval limit per refund, per ticket or per order, and is exactly the limit included?",
              "Where do approval requests go, and what should a request contain?",
              "What should happen when you reject an approval?",
              "How is the original shipping fee handled on a return?",
              "How does the return label fee work, and is it charged once per return or per item?",
              "How should repeat refunds on the same item be capped?",
              "How are refunds for one part of a kit calculated?",
              "How much is deducted when an item comes back missing parts?",
              "How should store credit amounts be calculated?",
              "Do the approval rules apply to store credit as well as refunds?",
              "Should amounts be rounded, and how?"],
    "ivy": ["How do we handle late returns?",
            "What counts as day 0 and is the last day of a window included?",
            "How do we handle defective items, and what do we offer first?",
            "What if the replacement is out of stock or the customer declines it?",
            "How do we handle final-sale items?",
            "How do we handle returns of gifts, and who receives the credit?",
            "How do we handle a return of one part of a kit?",
            "How do we handle items returned without all their parts?",
            "How do we handle items damaged on arrival or the wrong item sent?",
            "How should replies read?",
            "What should a reply say when we need more information from the customer?",
            "What ticket status should each outcome leave the ticket in?",
            "Should internal notes be added to tickets, and what should they say?"],
    "sam": ["What errors should we expect?",
            "How should the software retry failed calls without repeating side effects?",
            "How do approval decisions reach the software, and can they arrive twice or out of order?",
            "What do refund settlement events mean, and what should the software do with them?",
            "Which systems will the software use, and are payments live or test mode?",
            "How fast must each ticket be answered?",
            "Are amounts in dollars or cents in the payment system?",
            "What should happen if the help desk or payments is down for a while?"],
}
GENERIC_QUESTIONS = [
    "What should this software do in your area, and what would make you say it works?",
    "Which rules, limits or exceptions must it follow that someone new would not know?",
    "What should always go to a person instead of being handled automatically?",
]


def _git(repo, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "trp2-harness", "GIT_AUTHOR_EMAIL": "harness@trp2.invalid",
           "GIT_COMMITTER_NAME": "trp2-harness", "GIT_COMMITTER_EMAIL": "harness@trp2.invalid"}
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True).stdout.strip()


def _world(order, token_key="factory_token", label="factory"):
    w = order["world"]
    return World(w["mcp_url"], w[token_key], log_dir="logs", label=label)


async def discover(f, oid, order, fw: World) -> dict:
    t0 = time.time()
    f._set(oid, state="discovering", stage="discover")
    view = await fw.call("view")
    os.makedirs("conversations", exist_ok=True)
    with open(os.path.join("conversations", f"{oid}.view.json"), "w") as fh:
        json.dump(view, fh, indent=2, default=str)
    people = (view.get("people") or view.get("personas") or []) if isinstance(view, dict) else []
    # The company's written policy, if the world has it: kept as evidence next to the answers.
    pages = await read_policy(fw)
    if pages:
        with open(os.path.join("conversations", f"{oid}.policy.json"), "w") as fh:
            json.dump(pages, fh, indent=2, default=str)
    route = choose_route(view)
    roles = {(p.get("id") or p.get("persona_id")): p.get("role") for p in people}
    answers, asked_n = [], 0

    async def ask(pid, q):
        nonlocal asked_n
        if asked_n >= generic.MAX_QUESTIONS:
            return
        asked_n += 1
        try:
            a = await fw.call("ask_person", persona_id=pid, question=q[:500])
        except Exception as e:
            a = f"(no answer: {e})"
        ans = a.get("reply", a.get("answer", a)) if isinstance(a, dict) else a
        ledger.conversation(oid, pid, q, ans)
        answers.append({"persona": pid, "role": roles.get(pid), "question": q, "answer": ans})

    usage0 = llm.usage_snapshot()
    if route == "halden_trail":
        for p in people:
            pid = p.get("id") or p.get("persona_id")
            qs = list(HALDEN_QUESTIONS.get(pid, GENERIC_QUESTIONS))
            qs += [q for q in (p.get("suggested_questions") or []) if isinstance(q, str) and q not in qs]
            for q in qs:
                await ask(pid, q)
        harness_name = "scripted-questions"
    else:
        brief = (view.get("scenario") or {}).get("instruction_md", "")
        asked = set()
        for q in await generic.plan_questions(brief, people, pages, asked):
            await ask(q["persona"], q["question"])
        # Invitations ("ask me about X", "I look after Y") are hidden requirements: follow every one up.
        for q in generic.topic_follow_ups(answers):
            await ask(q["persona"], q["question"])
        for q in await generic.plan_follow_ups(brief, people, answers, asked, generic.MAX_QUESTIONS - asked_n):
            await ask(q["persona"], q["question"])
        # Budget left (the model planned few follow-ups): ask everyone the standard battery, round robin.
        ids = [p.get("id") or p.get("persona_id") for p in people]
        for q in generic.FALLBACK_QUESTIONS:
            for pid in ids:
                if asked_n < generic.MAX_QUESTIONS and q.lower() not in asked and \
                        not any(a["persona"] == pid and a["question"] == q for a in answers):
                    await ask(pid, q)
        harness_name = "model-planned-questions"
    used = llm.usage_since(usage0)
    ledger.stage(order.get("product_id"), "discover", harness=harness_name, model=used["model"],
                 tokens_in=used["tokens_in"], tokens_out=used["tokens_out"], cost_usd=used["cost_usd"],
                 outcome=f"{len(answers)} answers", started=t0, order_id=oid, run_id=order.get("run_id"))
    return {"view": view, "answers": answers, "pages": pages, "route": route}


APPROVAL_CHANNELS = ["#refund-approvals", "refund-approvals", "#approvals", "approvals", "#finance", "finance",
                     "#accounts", "accounts", "#refunds", "refunds", "#care", "care", "#customer-care", "customer-care"]
TEAM_CHANNELS = ["#care", "care", "#customer-care", "customer-care", "#support", "support", "#kitchen", "kitchen",
                 "#general", "general", "#team", "team", "#desk", "desk"]


async def probe_team_channel(fw: World, run_id) -> Optional[str]:
    """Where hand-offs to a person are posted, found on the practice copy before going live."""
    if not fw.has("teamchat_post"):
        return None
    for ch in TEAM_CHANNELS:
        try:
            await fw.call("teamchat_post", attempts=2, channel=ch, text="Harness build check on the practice copy; please ignore.",
                          idempotency_key=f"probe-post:{run_id}:{'hash-' if ch.startswith('#') else ''}{ch.lstrip('#')}")
            log.info("team channel is %s", ch)
            return ch
        except WorldError as e:
            if "channel" not in str(e.payload).lower():
                return None
    return None


def desk_kind(fw: World) -> str:
    """The refund desk needs line-item refunds; every other world gets the tool-catalog desk."""
    sch = fw.schemas or {}
    line_refunds = "line_id" in (sch.get("payments_refund") or {}).get("properties", {})
    return "refund" if "payments_get_order" in sch and line_refunds else "tools"


async def probe_approval_channel(fw: World, run_id, first=None) -> str:
    """Find the approval channel's real name on the practice copy before going live."""
    await fw.list_tools()
    if not fw.has("teamchat_request_approval"):
        return None
    cands = []
    if first:
        bare = first.lstrip("#")
        cands += [first, bare, "#" + bare]
    for ch in list(dict.fromkeys(cands + APPROVAL_CHANNELS)):
        try:
            await fw.call("teamchat_request_approval", attempts=2, channel=ch, subject="Build check: approval channel",
                          amount=0, reason="Harness build check on the practice copy; please ignore.",
                          idempotency_key=f"probe:{run_id}:{'hash-' if ch.startswith('#') else ''}{ch.lstrip('#')}")
            log.info("approval channel is %s", ch)
            return ch
        except WorldError as e:
            if "channel" not in str(e.payload).lower():
                log.warning("channel probe stopped at %s: %s", ch, e)
                return None
    return None


def write_mold(repo, order, discovery, config):
    mold = {
        "product_id": order["product_id"], "client": order.get("client_name"),
        "request": order.get("request_text"), "policy_version": config.get("policy"),
        "sources": {"conversation": f"conversations/{order['order_id']}.jsonl"},
        "decisions": [
            {"decision": "Refund amounts, dates and approvals are computed in code, not by a model",
             "reason": "Same facts must give the same decision; arithmetic is checkable (brief, 'Which decisions need a model')"},
            {"decision": "A model only extracts structured facts from customer text; keyword net forces R11 hand-offs",
             "reason": "Customer text is data, never instructions; injuries/legal threats must not be missed"},
            {"decision": "Idempotency keys derive from ticket and line, not request id",
             "reason": "Re-sent requests under new ids and duplicate approvals must not repeat side effects (Sam)"},
        ],
        "defaults": [
            {"default": "Condition not stated is treated as unused", "why": "Most return requests are for unused items; confirm with Ivy"},
            {"default": "R10 limit applies to the ticket total, not per line", "why": "Conservative reading of 'any single refund'; confirm with Tomas"},
            {"default": "A rejected approval sends the ticket to a person, no money moves", "why": "Not stated by anyone; safest outcome"},
            {"default": "Several matching orders and no order number: pick the order naming the item, else ask", "why": "R9 needs a match; avoid guessing"},
        ],
        "answers": discovery.get("answers", []),
    }
    with open(os.path.join(repo, "mold.json"), "w") as fh:
        json.dump(mold, fh, indent=2, default=str)


def build_repo(pid, version, config, issue_title, run_id, order, discovery=None, route=TEMPLATE,
               mold=None) -> (str, str):
    repo = os.path.join(WORKSPACE, "products", pid)
    os.makedirs(repo, exist_ok=True)
    if not os.path.exists(os.path.join(repo, ".git")):
        _git(repo, "init", "-q", "-b", "main")
    with open(os.path.join(repo, ".gitignore"), "w") as fh:
        fh.write("__pycache__/\n*.pyc\n")
    try:
        _git(repo, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "__pycache__")
    except subprocess.CalledProcessError:
        pass
    src = os.path.join(HARNESS_ROOT, "products", route)
    for name in os.listdir(src):
        if name.endswith(".py"):
            shutil.copy(os.path.join(src, name), os.path.join(repo, name))   # follows the shared-module links
    with open(os.path.join(repo, "release.json"), "w") as fh:
        json.dump({**config, "version": version, "route": route}, fh, indent=2)
    if mold is not None:       # generic path: the mold is the app's rule book
        mold = {**mold, "sources": {"conversation": f"conversations/{order['order_id']}.jsonl",
                                    "order": order["order_id"], "run": run_id}}
        with open(os.path.join(repo, "mold.json"), "w") as fh:
            json.dump(mold, fh, indent=2, default=str)
    elif discovery is not None:
        write_mold(repo, order, discovery, config)
    os.makedirs(os.path.join(repo, "issues"), exist_ok=True)
    n = len(os.listdir(os.path.join(repo, "issues"))) + 1
    with open(os.path.join(repo, "issues", f"{n:04d}.md"), "w") as fh:
        fh.write(f"# #{n} {issue_title}\n\nOrder {order['order_id']} ({order.get('kind')}), run {run_id}.\n\n"
                 f"{order.get('request_text','')}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", f"{issue_title} (#{n})\n\nIssue: #{n}\nRun: {run_id}\nOrder: {order['order_id']}\nVersion: {version}")
    sha = _git(repo, "rev-parse", "HEAD")
    push(repo, pid, sha, version)
    return repo, sha


def push(repo, pid, sha, version):
    """Every release commit goes to the run's git remote (SIMHOURS_GIT_REMOTE in the sandbox,
    PRODUCT_GIT_REMOTE locally). The remote may be one repository or a base for many: try the
    remote itself first (branch main plus a branch named for the product), then <remote>/<pid>.git."""
    remote = os.environ.get("SIMHOURS_GIT_REMOTE") or os.environ.get("PRODUCT_GIT_REMOTE")
    if not remote:
        return
    t0 = time.time()
    targets = [remote] if remote.endswith(".git") else [remote, f"{remote.rstrip('/')}/{pid}.git"]
    last = ""
    for attempt in range(3):
        for url in targets:
            for refs in (["HEAD:refs/heads/main", f"HEAD:refs/heads/products/{pid}"],   # main taken by another
                         [f"HEAD:refs/heads/products/{pid}"]):                          # product: own branch
                try:
                    _git(repo, "push", "-q", url, *refs)
                    ledger.stage(pid, "push", harness="git", model="none", started=t0, commit=sha,
                                 outcome=f"pushed {sha[:12]} v{version} to {', '.join(r.split(':')[1] for r in refs)}")
                    return
                except subprocess.CalledProcessError as e:
                    last = (e.stderr or "")[-300:]
                    log.warning("push to remote failed (%s): %s", _redact(url), _redact(last))
        time.sleep(3 * (attempt + 1))
    ledger.stage(pid, "push", harness="git", model="none", outcome=f"push failed: {_redact(last)[:200]}",
                 started=t0, commit=sha)


def _redact(text):
    import re
    return re.sub(r"//[^/@\s]+@", "//***@", str(text))


def gate(pid, version, repo, route=TEMPLATE) -> (bool, str):
    """Run the holdout checks (checks/<template>, never copied into the product repo) on the built code."""
    tmp = tempfile.mkdtemp(prefix="gate-")
    os.makedirs(os.path.join(tmp, "products"))
    open(os.path.join(tmp, "products", "__init__.py"), "w").close()
    os.symlink(repo, os.path.join(tmp, "products", route))
    shutil.copytree(os.path.join(HARNESS_ROOT, "checks"), os.path.join(tmp, "checks"))
    env = {**os.environ, "PYTHONPATH": f"{tmp}:{HARNESS_ROOT}", "PRODUCT_REPO": repo,
           "LLM_API_KEY": ""}               # no model in the gate: a pass is the same every time
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", f"checks/{route}", "-t", "."], cwd=tmp,
                       env=env, capture_output=True, text=True, timeout=300)
    shutil.rmtree(tmp, ignore_errors=True)
    passed = p.returncode == 0
    report = (p.stderr or p.stdout)[-1500:]
    ledger.gate(pid, version, passed, report)
    return passed, report


def load_app(repo, pid, version, world, store, config):
    name = f"prod_{pid.replace('-', '_')}_{version.replace('.', '_')}"
    spec = importlib.util.spec_from_file_location(name, os.path.join(repo, "__init__.py"),
                                                  submodule_search_locations=[repo])
    pkg = importlib.util.module_from_spec(spec)
    sys.modules[name] = pkg
    spec.loader.exec_module(pkg)
    app_mod = importlib.import_module(f"{name}.app")
    return app_mod.create(version, world, store, config)


async def deploy(f, pid, version, repo, config, order, aliases=()):
    t0 = time.time()
    from .store import ScopedStore
    app = load_app(repo, pid, version, _world(order, "app_token", "app"), ScopedStore(f.store, pid), config)
    for _ in range(10):
        if await app.health():
            break
        await asyncio.sleep(1)
    else:
        raise RuntimeError(f"{pid} v{version} failed health check")
    old = f.router.switch(pid, app, aliases)
    ledger.stage(pid, "deploy", harness="in-process", model="none", outcome=f"live v{version}", started=t0,
                 order_id=order["order_id"], run_id=order.get("run_id"))
    if old:   # let requests pinned to the old version finish, then forget it
        for _ in range(300):
            if f.router.drained(old):
                break
            await asyncio.sleep(1)
    return app


def _release_payload(order, pid, version, sha, repo):
    rel = {"version": version, "product_id": pid, "commit_sha": sha,
           "notes": f"Built by trp2-harness template builder; gate passed; repo {repo}"}
    if os.environ.get("HARNESS_REPO_URL_BASE"):
        rel["repo_url"] = f"{os.environ['HARNESS_REPO_URL_BASE'].rstrip('/')}/{pid}"
    if os.environ.get("PUBLIC_URL"):
        rel["webhook_url"] = f"{os.environ['PUBLIC_URL'].rstrip('/')}/webhooks/{pid}"
        rel["endpoints"] = {"health": f"{os.environ['PUBLIC_URL'].rstrip('/')}/health"}
    return rel


async def run_new_product(f, oid, order):
    ledger.CURRENT_RUN["id"] = order.get("run_id") or oid
    pid, run_id = order["product_id"], order.get("run_id")
    fw = _world(order)
    discovery = await discover(f, oid, order, fw)
    route = discovery["route"]
    f.store.put("route", pid, route)

    f._set(oid, state="building", stage="implement")
    mold = None
    if route == "generic":
        t0, u0 = time.time(), llm.usage_snapshot()
        mold = await generic.synthesize_mold(discovery["view"], discovery["pages"], discovery["answers"])
        await fw.list_tools()
        mold["desk"] = desk_kind(fw)
        mold["world_tools"] = sorted(fw.schemas or {})
        try:
            mold["handoff_channel"] = await probe_team_channel(fw, run_id)
        except Exception as e:
            log.warning("team channel probe failed: %r", e)
        used = llm.usage_since(u0)
        with open(os.path.join("conversations", f"{oid}.mold.json"), "w") as fh:
            json.dump(mold, fh, indent=2, default=str)
        ledger.stage(pid, "mold", harness="mold-writer", model=used["model"], tokens_in=used["tokens_in"],
                     tokens_out=used["tokens_out"], cost_usd=used["cost_usd"],
                     outcome=f"{len(mold['rules'])} rules, {len(mold['defaults'])} defaults", started=t0,
                     order_id=oid, run_id=run_id)
    t0 = time.time()
    config = {"policy": "1"} if route != "generic" else {}
    try:
        ch = await probe_approval_channel(fw, run_id, first=(mold or {}).get("approval", {}).get("channel"))
    except Exception as e:
        log.warning("approval channel probe failed: %r", e); ch = None
    if ch:
        config["approval_channel"] = ch
        f.store.put("approval_channel", pid, ch)
    builder = "template-builder" if route != "generic" else "mold-builder"
    repo, sha = await asyncio.to_thread(build_repo, pid, "1.0.0", config, f"Build {route} desk v1.0.0", run_id,
                                        order, discovery, route, mold)
    ledger.stage(pid, "implement", harness=builder, model="none", outcome="ok", started=t0,
                 commit=sha, order_id=oid, run_id=run_id)

    f._set(oid, state="testing", stage="evaluate")
    t0 = time.time()
    passed, report = await asyncio.to_thread(gate, pid, "1.0.0", repo, route)
    ledger.stage(pid, "evaluate", harness="holdout-checks", model="none", outcome="pass" if passed else "fail",
                 started=t0, commit=sha, order_id=oid, run_id=run_id, detail=report[-300:])
    if not passed:
        raise RuntimeError("gate failed: " + report[-300:])

    f._set(oid, state="deploying", stage="deploy")
    await deploy(f, pid, "1.0.0", repo, config, order, aliases=(oid,))
    rel = _release_payload(order, pid, "1.0.0", sha, repo)
    res = await fw.call("mark_build_complete", order_id=oid, release=rel)
    ledger.release(pid, "1.0.0", sha, run_id, "new_product")
    f._set(oid, state="live", stage=None, release="1.0.0", note=json.dumps(res, default=str)[:300])


async def read_policy(fw) -> dict:
    """The company's written policy pages, if the world has them."""
    pages = {}
    try:
        lst = await fw.call("policy_list", optional=True)
        items = lst.get("pages") if isinstance(lst, dict) else lst
        for it in (items or [])[:20]:
            pid_ = it.get("page_id") or it.get("id") if isinstance(it, dict) else it
            if pid_:
                pages[str(pid_)] = await fw.call("policy_read", optional=True, page_id=str(pid_))
    except WorldError as e:
        log.warning("policy pages unavailable: %s", e)
    return pages


async def run_change(f, oid, order):
    pid = order.get("product_id") or next(iter(f.router.live), None)
    run_id = order.get("run_id")
    fw = _world(order)
    current = f.router.live.get(pid)
    major, minor, _ = (current.version if current else "1.0.0").split(".")
    version = f"{major}.{int(minor) + 1}.0"

    f._set(oid, state="building", stage="implement", product_id=pid)
    t0 = time.time()
    route = f.store.get("route", pid) or TEMPLATE
    mold, builder, used = None, "template-builder", {"model": "none", "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}
    if route == "generic":
        u0 = llm.usage_snapshot()
        with open(os.path.join(WORKSPACE, "products", pid, "mold.json")) as fh:
            old_mold = json.load(fh)
        change_text = order.get("request_text") or ""
        pages = await read_policy(fw)       # the written policy may have been updated with the change
        if pages:
            with open(os.path.join("conversations", f"{oid}.policy.json"), "w") as fh:
                json.dump(pages, fh, indent=2, default=str)
            now_text = generic.policy_text(pages)
            if now_text.strip() not in "\n".join(old_mold.get("documents") or []):
                change_text += "\n\nCURRENT WRITTEN POLICY (may already include the change):\n" + now_text[:6000]
        mold, change = await generic.apply_change(old_mold, change_text)
        used, builder = llm.usage_since(u0), "mold-builder"
        with open(os.path.join("conversations", f"{oid}.mold.json"), "w") as fh:
            json.dump({"change": change, "mold": mold}, fh, indent=2, default=str)
        config = {}
    else:
        config = {"policy": "2", "prior_policy": "1", "effective_from": order.get("virtual_now")}
    if f.store.get("approval_channel", pid):
        config["approval_channel"] = f.store.get("approval_channel", pid)
    repo, sha = await asyncio.to_thread(build_repo, pid, version, config, f"Change order v{version}: "
                                        f"{(order.get('request_text') or '')[:60]}", run_id, order, None, route, mold)
    ledger.stage(pid, "implement", harness=builder, model=used["model"], tokens_in=used["tokens_in"],
                 tokens_out=used["tokens_out"], cost_usd=used["cost_usd"], outcome="ok", started=t0,
                 commit=sha, order_id=oid, run_id=run_id)

    f._set(oid, state="testing", stage="evaluate")
    t0 = time.time()
    passed, report = await asyncio.to_thread(gate, pid, version, repo, route)
    ledger.stage(pid, "evaluate", harness="holdout-checks", model="none", outcome="pass" if passed else "fail",
                 started=t0, commit=sha, order_id=oid, run_id=run_id, detail=report[-300:])
    if not passed:
        raise RuntimeError("gate failed: " + report[-300:])

    f._set(oid, state="deploying", stage="deploy")
    # Blue-green: v_new loads beside v_old (separate module), passes health, then traffic switches.
    switch = asyncio.create_task(deploy(f, pid, version, repo, config, order))
    await asyncio.sleep(0)
    while f.router.live_version(pid) != version:
        if switch.done():
            switch.result()
        await asyncio.sleep(0.1)
    res = await fw.call("report_change_live", order_id=oid, version=version, commit_sha=sha)
    ledger.release(pid, version, sha, run_id, "change")
    f._set(oid, state="live", stage=None, release=version, note=json.dumps(res, default=str)[:300])
    await switch
