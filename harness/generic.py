"""Discovery and molds for a client the harness has never seen.

discover: a model plans questions for each person from the brief, their role and the written policy,
          asks them, then plans follow-ups from the answers (people often say "ask me about X").
mold:     the written policy's numbered rules are parsed by code (exact text, no model); a model then
          adds what the people said that the policy does not (hidden requirements), the approval limit
          and channel, the reply style, and marks every default it had to assume, with a reason.
change:   a model rewrites the affected rules from the change order's text; every edit is recorded.
Without a model each step falls back to plain code, so a build never stalls on the model service.
"""
import json, re
from decimal import Decimal
from typing import List, Optional

from . import llm

MAX_QUESTIONS = 55                       # Sim Hours allows 60 per order; keep a margin
FIRST_ROUND = 40

FALLBACK_QUESTIONS = [
    "What should this software do in your area, and how will you judge that it works?",
    "Which rules, limits or exceptions must it follow that someone new would not know?",
    "Which requests must always go to a person, and what should the software do with them?",
    "Which amounts need approval, where are approvals requested, and is the limit itself included?",
    "How should replies to customers be written and signed?",
    "What errors or outages should we expect, and how should the software retry?",
    "What should happen when information is missing from a request?",
    "Is there anything the software must never do?",
]

PLAN_SYSTEM = """You plan discovery interviews for software a business has ordered.
You get the business's brief, its people (with roles) and its written policy. Plan specific,
one-topic questions for each person about what the software must do in their area, especially rules,
limits, exceptions, edge cases, wording, timing, systems and failures that the written policy does not
settle. People answer narrowly, so ask about one rule or situation per question.
Output JSON: {"questions": [{"persona": "<person id>", "question": "<one question, under 300 chars>"}]}"""

FOLLOW_SYSTEM = """You review discovery answers for software a business has ordered and plan follow-ups.
Look for: invitations ("ask me about X"), vague or partial answers, numbers or limits mentioned but not
pinned down (inclusive? per what?), exceptions hinted at, and topics nobody has covered.
Do not repeat a question already asked. Output JSON: {"questions": [{"persona": "<id>", "question": "<...>"}]}"""

MOLD_SYSTEM = """You write the mold for a customer-service app: the rules it must apply, from a business's
written policy and what its people said in interviews. You get the policy's rules already numbered.
Keep them. Add, as new numbered rules, every requirement the people stated that the written rules do not
already say, each with its source (persona and question). Where something needed is not stated by anyone,
add a default: what you assume and why. Output JSON:
{"client": str, "summary": str,
 "extra_rules": [{"id": "R<n>", "text": str, "source": "persona:<id>", "reason": str}],
 "defaults": [{"id": "D<n>", "text": str, "reason": str}],
 "approval": {"limit": number in dollars, "inclusive": bool, "channel": str, "applies_to": ["refund","credit"], "source": str},
 "reply": {"signature": str, "style": str, "source": str},
 "rule_roles": {"identify": "R<n> of the rule about missing order/identification or null",
                "handoff": "R<n> of the rule listing cases for a person or null",
                "approval": "R<n> of the approval rule or null"}}"""

CHANGE_SYSTEM = """A business changed its rules mid-operation. Rewrite the app's rules to match the change
order exactly. Change only what the change order changes; keep everything else word for word.
Output JSON: {"rules": [{"id": "R<n>", "text": str}], "changed": ["R<n>", ...],
 "approval": {"limit": number in the company's currency or null if the change names none, "inclusive": bool,
              "channel": "team chat channel for approvals, exactly as written, or null"}, "summary": "one line"}"""


def policy_text(pages: dict) -> str:
    out = []
    for pid, p in (pages or {}).items():
        page = p.get("page", p) if isinstance(p, dict) else {}
        txt = page.get("text") if isinstance(page, dict) else None
        out.append(f"[{pid}] {page.get('title', '') if isinstance(page, dict) else ''}\n{txt or json.dumps(p)[:4000]}")
    return "\n\n".join(out)


def parse_rules(pages: dict) -> List[dict]:
    """Numbered rules (R1 ..., R2 ...) straight from the written policy: exact text, no model."""
    rules = []
    for pid, p in (pages or {}).items():
        page = p.get("page", p) if isinstance(p, dict) else {}
        for line in str(page.get("text", "") if isinstance(page, dict) else "").splitlines():
            m = re.match(r"^\s*(R\d+)[.:)]?\s+(.*\S)", line)
            if m:
                rules.append({"id": m.group(1), "text": m.group(2), "source": f"policy:{pid}", "default": False,
                              "reason": "written policy"})
    return rules


def _people_block(people) -> str:
    return "\n".join(f"- {p.get('id')}: {p.get('display_name', '')} ({p.get('role', '')}); suggested: "
                     f"{'; '.join(p.get('suggested_questions') or [])}" for p in people)


def _clean_questions(raw, people, asked: set, cap: int) -> List[dict]:
    ids = {p.get("id") for p in people}
    out = []
    for q in (raw or {}).get("questions", []) if isinstance(raw, dict) else []:
        pid, text = q.get("persona"), str(q.get("question") or "").strip()
        if pid in ids and text and text.lower() not in asked and len(out) < cap:
            asked.add(text.lower())
            out.append({"persona": pid, "question": text[:480]})
    return out


async def plan_questions(brief: str, people: list, pages: dict, asked: set) -> List[dict]:
    qs = []
    for p in people:                                   # their own suggested questions first
        for s in p.get("suggested_questions") or []:
            if isinstance(s, str) and s.lower() not in asked:
                asked.add(s.lower()); qs.append({"persona": p.get("id"), "question": s})
    raw = await llm.chat_json(PLAN_SYSTEM, f"BRIEF\n{brief[:5000]}\n\nPEOPLE\n{_people_block(people)}\n\n"
                              f"WRITTEN POLICY\n{policy_text(pages)[:6000]}\n\nPlan about {FIRST_ROUND} questions "
                              f"spread over everyone, most to the people whose area has most unknowns.",
                              purpose="discover:plan", budget_s=60)
    planned = _clean_questions(raw, people, asked, FIRST_ROUND)
    if not planned:                                    # no model: a fixed battery for everyone
        for p in people:
            for q in FALLBACK_QUESTIONS:
                if q.lower() not in asked:
                    asked.add(q.lower()); planned.append({"persona": p.get("id"), "question": q})
    return (qs + planned)[:FIRST_ROUND]


async def plan_follow_ups(brief: str, people: list, answers: list, asked: set, cap: int) -> List[dict]:
    if cap <= 0:
        return []
    qa = "\n".join(f"[{a['persona']}] Q: {a['question']}\nA: {a['answer']}" for a in answers)
    raw = await llm.chat_json(FOLLOW_SYSTEM, f"BRIEF\n{brief[:3000]}\n\nPEOPLE\n{_people_block(people)}\n\n"
                              f"ANSWERS SO FAR\n{qa[:12000]}\n\nPlan {cap} follow-ups (at least {min(cap, 10)}), most where answers were narrow or hinted at more.",
                              purpose="discover:follow-up", budget_s=60)
    return _clean_questions(raw, people, asked, cap)


def topic_follow_ups(answers: list) -> List[dict]:
    """Questions for every topic a person invited ("Ask me about X, Y or Z", "I look after our X")."""
    out, seen = [], set()
    for a in answers:
        text = str(a.get("answer") or "")
        topics = []
        m = re.search(r"ask me about ([^.?!]+)", text, re.I)
        if m:
            topics += [t.strip() for t in re.split(r",|\bor\b|\band\b", m.group(1)) if t.strip()]
        m = re.search(r"i (?:look after|handle|manage|run|own) ([^.?!]+)", text, re.I)
        if m:
            topics.append(m.group(1).strip())
        for t in topics:
            t = re.sub(r"^(our|the|a|an)\s+", "", t, flags=re.I)
            if re.match(r"^(anything|everything|something)\b", t, re.I) or (a["persona"], t.lower()) in seen:
                continue
            seen.add((a["persona"], t.lower()))
            out += [{"persona": a["persona"], "question": f"About {t}: what must the desk do differently, and what rules or exceptions apply?"},
                    {"persona": a["persona"], "question": f"About {t}: what goes wrong most often, and what should the desk do then?"}]
    return out[:20]


def _num(x, default) -> Optional[Decimal]:
    try:
        return Decimal(str(x))
    except Exception:
        return None if default is None else Decimal(str(default))


def _said_number(x, text: str) -> bool:
    """True if the amount appears in the text (as 50, 50.00, 50,00 or €50)."""
    d = Decimal(str(x))
    forms = {f"{d:.2f}", f"{d:.2f}".replace(".", ","), str(int(d)) if d == int(d) else f"{d}"}
    return any(re.search(rf"(?<![\d.,]){re.escape(f)}(?![\d])", text) for f in forms)


def _guess_limit(text: str) -> Optional[Decimal]:
    for pat in (r"limit[^$€£.]{0,40}[$€£]\s*([\d,]+(?:\.\d\d)?)",
                r"(?:above|over|more than|exceed\w*)\s*[$€£]\s*([\d,]+(?:\.\d\d)?)",
                r"(?:above|over|more than|exceed\w*)\s*([\d,]+(?:\.\d\d)?)\s*(?:euro|eur|dollars|pounds)"):
        m = re.search(pat, text, re.I)
        if m:
            return Decimal(m.group(1).replace(",", ""))
    return None


def _guess_signature(text: str) -> Optional[str]:
    """A signature people quoted ('signed "X"') is taken word for word, never paraphrased by a model."""
    m = re.search(r"sign(?:ed|ature|s)?[^\"“”'‘’\n]{0,30}[\"“'‘]([^\"”'’\n]{3,60})[\"”'’]", text, re.I)
    return m.group(1).strip().rstrip(".") if m else None


def _guess_channel(text: str) -> Optional[str]:
    m = re.search(r"(#[a-z0-9][a-z0-9_-]+)", text)
    return m.group(1) if m else None


async def synthesize_mold(view: dict, pages: dict, answers: list) -> dict:
    brief = (view.get("scenario") or {}).get("instruction_md", "") if isinstance(view, dict) else ""
    client = (view.get("scenario") or {}).get("title", "") if isinstance(view, dict) else ""
    base = parse_rules(pages)
    qa = "\n".join(f"[{a['persona']}] Q: {a['question']}\nA: {a['answer']}" for a in answers)
    written = "\n".join(f"{r['id']}: {r['text']}" for r in base)
    raw = await llm.chat_json(MOLD_SYSTEM, f"BRIEF\n{brief[:5000]}\n\nWRITTEN RULES\n{written or '(none)'}\n\n"
                              f"OTHER POLICY TEXT\n{policy_text(pages)[:5000]}\n\nINTERVIEWS\n{qa[:16000]}",
                              purpose="mold:synthesize", budget_s=90) or {}
    all_text = written + "\n" + qa + "\n" + brief
    said = written + "\n" + "\n".join(a["answer"] for a in answers) + "\n" + brief   # what people said, not our questions
    nxt = max([int(r["id"][1:]) for r in base] + [0]) + 1
    extra = []
    for r in raw.get("extra_rules") or []:
        if isinstance(r, dict) and r.get("text"):
            extra.append({"id": f"R{nxt}", "text": str(r["text"]), "source": str(r.get("source") or "interview"),
                          "default": False, "reason": str(r.get("reason") or "stated in interview")})
            nxt += 1
    defaults = [{"id": f"D{i+1}", "text": str(d.get("text")), "reason": str(d.get("reason") or "not stated; assumed"),
                 "default": True} for i, d in enumerate(raw.get("defaults") or []) if isinstance(d, dict) and d.get("text")]
    ap = raw.get("approval") or {}
    limit = _num(ap.get("limit"), None)
    if limit is not None and not _said_number(limit, said):
        limit = None                            # a number nobody said is not a limit
    if not limit or limit <= 0:                 # a model's 0 or blank is not a limit anyone named
        limit = _guess_limit(said)
    channel = ap.get("channel") if ap.get("channel") and str(ap["channel"]).lstrip("#").lower() in said.lower() else None
    channel = channel or _guess_channel(said)
    if limit is None:
        defaults.append({"id": f"D{len(defaults)+1}", "default": True,
                         "text": "No approval limit was named: money the rules allow moves without approval. "
                                 "A limit named later (for example in a change order) applies from then on.",
                         "reason": "nobody interviewed named an approval limit or approver"})
    elif not ap:
        defaults.append({"id": f"D{len(defaults)+1}", "default": True,
                         "text": f"Approval needed for any single refund or credit above ${limit} in {channel or 'the approvals channel'}.",
                         "reason": "read from text by pattern; no model summary available"})
    reply = raw.get("reply") or {}
    roles = raw.get("rule_roles") or {}
    ids = {r["id"] for r in base + extra}
    return {
        "version": "1", "client": raw.get("client") or client, "summary": raw.get("summary") or brief[:400],
        "rules": base + extra, "defaults": defaults,
        "approval": {"limit": float(limit) if limit is not None else None, "inclusive": bool(ap.get("inclusive", False)), "channel": channel,
                     "applies_to": ap.get("applies_to") or ["refund", "credit"],
                     "source": ap.get("source") or "pattern"},
        "reply": {"signature": _guess_signature(said) or reply.get("signature") or f"{client or 'Customer'} Support",
                  "style": reply.get("style") or "plain and short; name the rule", "source": reply.get("source") or "default"},
        "rule_roles": {k: v for k, v in roles.items() if v in ids},
        "documents": [policy_text(pages)[:8000]] if pages else [],
        "timezone": "Europe/Dublin" if re.search(r"irish|ireland|dublin", said, re.I) else
                    "Europe/London" if re.search(r"\buk\b|london|british", said, re.I) else "UTC",
    }


async def apply_change(mold: dict, change_text: str) -> (dict, dict):
    """New mold for a change order, and a record of what changed."""
    rules_txt = "\n".join(f"{r['id']}: {r['text']}" for r in mold.get("rules", []))
    raw = await llm.chat_json(CHANGE_SYSTEM, f"CURRENT RULES\n{rules_txt}\n\nAPPROVAL LIMIT: {mold['approval'].get('limit')}"
                              f" (inclusive={mold['approval'].get('inclusive')})\n\nCHANGE ORDER\n{change_text}",
                              purpose="mold:change", budget_s=90) or {}
    new = json.loads(json.dumps(mold))
    new["version"] = str(int(str(mold.get("version", "1")).split(".")[0]) + 1)
    by_id = {r["id"]: r for r in new["rules"]}
    changed = []
    for r in raw.get("rules") or []:
        if isinstance(r, dict) and r.get("id") in by_id and r.get("text") and r["text"] != by_id[r["id"]]["text"]:
            by_id[r["id"]].update(text=str(r["text"]), source="change order", reason="changed by change order")
            changed.append(r["id"])
    nxt = max(int(r["id"][1:]) for r in new["rules"]) + 1 if new["rules"] else 1
    if not changed:   # no model edit: the change order itself becomes a rule that overrides the others
        new["rules"].append({"id": f"R{nxt}", "text": f"CHANGE ORDER (overrides earlier rules where they conflict): "
                             f"{change_text.strip()}", "source": "change order", "default": False,
                             "reason": "change order text applied verbatim"})
        changed.append(f"R{nxt}")
    ap = raw.get("approval") or {}
    if ap.get("limit") is not None and _num(ap["limit"], None) is not None and _said_number(_num(ap["limit"], None), change_text):
        new["approval"]["limit"] = float(_num(ap["limit"], new["approval"]["limit"]))
        new["approval"]["inclusive"] = bool(ap.get("inclusive", new["approval"].get("inclusive")))
    elif _guess_limit(change_text):
        new["approval"]["limit"] = float(_guess_limit(change_text))
    ch = ap.get("channel") if ap.get("channel") and str(ap["channel"]).lstrip("#").lower() in change_text.lower() else None
    ch = ch or _guess_channel(change_text)
    if ch:
        new["approval"]["channel"] = ch
    record = {"changed_rules": changed, "approval": new["approval"], "summary": raw.get("summary") or change_text[:200]}
    new.setdefault("changes", []).append(record)
    return new, record
