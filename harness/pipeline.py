"""Order pipeline: discover -> mold -> build -> gate -> deploy -> release; and change orders.

Interim scope: the product is built by the template builder from products/<template> and the mold.
Each stage is written to the ledger; every release commit lands in the product's own git repo.
"""
import asyncio, importlib.util, json, logging, os, shutil, subprocess, sys, tempfile, time

from . import ledger
from .world import World, WorldError

log = logging.getLogger("pipeline")

TEMPLATE = "halden_trail"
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
    if pages:
        with open(os.path.join("conversations", f"{oid}.policy.json"), "w") as fh:
            json.dump(pages, fh, indent=2, default=str)
    answers, asked = [], 0
    for p in people:
        pid = p.get("id") or p.get("persona_id")
        qs = list(HALDEN_QUESTIONS.get(pid, GENERIC_QUESTIONS) if TEMPLATE == "halden_trail" else GENERIC_QUESTIONS)
        qs += [q for q in (p.get("suggested_questions") or []) if isinstance(q, str) and q not in qs]
        for q in qs:
            if asked >= 55:                      # Sim Hours allows 60 per order; keep a margin
                break
            asked += 1
            try:
                a = await fw.call("ask_person", persona_id=pid, question=q[:500])
            except Exception as e:
                a = f"(no answer: {e})"
            ans = a.get("reply", a.get("answer", a)) if isinstance(a, dict) else a
            ledger.conversation(oid, pid, q, ans)
            answers.append({"persona": pid, "role": p.get("role"), "question": q, "answer": ans})
    ledger.stage(order.get("product_id"), "discover", harness="scripted-questions", model="none",
                 outcome=f"{len(answers)} answers", started=t0, order_id=oid, run_id=order.get("run_id"))
    return {"view": view, "answers": answers}


APPROVAL_CHANNELS = ["#refund-approvals", "refund-approvals", "#approvals", "approvals", "#finance", "finance"]


async def probe_approval_channel(fw: World, run_id) -> str:
    """Find the approval channel's real name on the practice copy before going live."""
    await fw.list_tools()
    if not fw.has("teamchat_request_approval"):
        return None
    for ch in APPROVAL_CHANNELS:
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


def build_repo(pid, version, config, issue_title, run_id, order, discovery=None) -> (str, str):
    repo = os.path.join(WORKSPACE, "products", pid)
    os.makedirs(repo, exist_ok=True)
    if not os.path.exists(os.path.join(repo, ".git")):
        _git(repo, "init", "-q", "-b", "main")
    src = os.path.join(HARNESS_ROOT, "products", TEMPLATE)
    for name in os.listdir(src):
        if name.endswith(".py"):
            shutil.copy2(os.path.join(src, name), os.path.join(repo, name))
    with open(os.path.join(repo, "release.json"), "w") as fh:
        json.dump({**config, "version": version}, fh, indent=2)
    if discovery is not None:
        write_mold(repo, order, discovery, config)
    os.makedirs(os.path.join(repo, "issues"), exist_ok=True)
    n = len(os.listdir(os.path.join(repo, "issues"))) + 1
    with open(os.path.join(repo, "issues", f"{n:04d}.md"), "w") as fh:
        fh.write(f"# #{n} {issue_title}\n\nOrder {order['order_id']} ({order.get('kind')}), run {run_id}.\n\n"
                 f"{order.get('request_text','')}\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", f"{issue_title} (#{n})\n\nIssue: #{n}\nRun: {run_id}\nOrder: {order['order_id']}\nVersion: {version}")
    sha = _git(repo, "rev-parse", "HEAD")
    remote = os.environ.get("SIMHOURS_GIT_REMOTE")
    if remote:
        try:
            _git(repo, "push", "-q", f"{remote.rstrip('/')}/{pid}.git" if not remote.endswith(".git") else remote, "HEAD:main")
        except subprocess.CalledProcessError as e:
            ledger.stage(pid, "push", harness="git", model="none", outcome=f"push failed: {e.stderr[:200]}", started=time.time())
    return repo, sha


def gate(pid, version, repo) -> (bool, str):
    """Run the holdout checks (checks/<template>, never copied into the product repo) on the built code."""
    tmp = tempfile.mkdtemp(prefix="gate-")
    os.makedirs(os.path.join(tmp, "products"))
    open(os.path.join(tmp, "products", "__init__.py"), "w").close()
    os.symlink(repo, os.path.join(tmp, "products", TEMPLATE))
    shutil.copytree(os.path.join(HARNESS_ROOT, "checks"), os.path.join(tmp, "checks"))
    env = {**os.environ, "PYTHONPATH": f"{tmp}:{HARNESS_ROOT}"}
    p = subprocess.run([sys.executable, "-m", "unittest", f"checks.{TEMPLATE}.test_examples"], cwd=tmp, env=env,
                       capture_output=True, text=True, timeout=300)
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

    f._set(oid, state="building", stage="implement")
    t0 = time.time()
    config = {"policy": "1"}
    try:
        ch = await probe_approval_channel(fw, run_id)
    except Exception as e:
        log.warning("approval channel probe failed: %r", e); ch = None
    if ch:
        config["approval_channel"] = ch
        f.store.put("approval_channel", pid, ch)
    repo, sha = await asyncio.to_thread(build_repo, pid, "1.0.0", config, "Build refund desk v1.0.0", run_id, order, discovery)
    ledger.stage(pid, "implement", harness="template-builder", model="none", outcome="ok", started=t0,
                 commit=sha, order_id=oid, run_id=run_id)

    f._set(oid, state="testing", stage="evaluate")
    t0 = time.time()
    passed, report = await asyncio.to_thread(gate, pid, "1.0.0", repo)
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


async def run_change(f, oid, order):
    pid = order.get("product_id") or next(iter(f.router.live), None)
    run_id = order.get("run_id")
    fw = _world(order)
    current = f.router.live.get(pid)
    major, minor, _ = (current.version if current else "1.0.0").split(".")
    version = f"{major}.{int(minor) + 1}.0"

    f._set(oid, state="building", stage="implement", product_id=pid)
    t0 = time.time()
    config = {"policy": "2", "prior_policy": "1", "effective_from": order.get("virtual_now")}
    if f.store.get("approval_channel", pid):
        config["approval_channel"] = f.store.get("approval_channel", pid)
    repo, sha = await asyncio.to_thread(build_repo, pid, version, config, f"Change order: holiday policy v{version}", run_id, order)
    ledger.stage(pid, "implement", harness="template-builder", model="none", outcome="ok", started=t0,
                 commit=sha, order_id=oid, run_id=run_id)

    f._set(oid, state="testing", stage="evaluate")
    t0 = time.time()
    passed, report = await asyncio.to_thread(gate, pid, version, repo)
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
