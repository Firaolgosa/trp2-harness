"""Minimal OpenAI-compatible chat client (Gemini's OpenAI endpoint, Groq, OpenRouter, ...).

Configured by env: LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, LLM_FALLBACK_MODEL, LLM_CONCURRENCY.
Free tiers cap requests per minute, and Sim Hours sends tickets in bursts, so calls are queued
(LLM_CONCURRENCY at a time), a 429/503 is waited out, then the fallback model (its own quota)
is tried. If all of that fails within the time budget the caller falls back to keyword rules.
Every attempt is appended to ledger/model_calls.jsonl with tokens and latency.
"""
import asyncio, json, os, re, time
from typing import Optional

import httpx

RETRYABLE = (429, 500, 502, 503)
_sem: Optional[asyncio.Semaphore] = None
TOTALS = {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "calls": 0, "models": set()}


def price(model: str) -> (float, float):
    """USD per million tokens (in, out). LLM_PRICE_IN/OUT override; free tiers cost 0."""
    return float(os.environ.get("LLM_PRICE_IN", "0")), float(os.environ.get("LLM_PRICE_OUT", "0"))


def budget_left() -> float:
    b = os.environ.get("SIMHOURS_BUDGET_USD")
    return float("inf") if not b else float(b) * 0.9 - TOTALS["cost_usd"]   # keep 10% back


def usage_snapshot() -> dict:
    return {**TOTALS, "models": set(TOTALS["models"])}


def usage_since(snap: dict) -> dict:
    new_models = TOTALS["models"] - snap["models"] or TOTALS["models"]
    return {"tokens_in": TOTALS["tokens_in"] - snap["tokens_in"], "tokens_out": TOTALS["tokens_out"] - snap["tokens_out"],
            "cost_usd": round(TOTALS["cost_usd"] - snap["cost_usd"], 6), "calls": TOTALS["calls"] - snap["calls"],
            "model": ",".join(sorted(new_models)) if TOTALS["calls"] > snap["calls"] else "none"}


def configured() -> bool:
    return bool(os.environ.get("LLM_API_KEY"))


def _semaphore() -> asyncio.Semaphore:
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(int(os.environ.get("LLM_CONCURRENCY", "2")))
    return _sem


def _record(rec):
    os.makedirs("ledger", exist_ok=True)
    with open("ledger/model_calls.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")


async def _once(c, base, key, model, system, user, purpose, reasoning=False, temperature=0):
    body = {"model": model, "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    if reasoning and os.environ.get("LLM_REASONING_EFFORT"):
        body["reasoning_effort"] = os.environ["LLM_REASONING_EFFORT"]
    t0 = time.time()
    rec = {"purpose": purpose, "model": model, "at": t0}
    try:
        r = await c.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 400 and "reasoning" in r.text and body.pop("reasoning_effort", None):
            r = await c.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 400 and "response_format" in r.text:
            body.pop("response_format")
            r = await c.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code in RETRYABLE:
            rec.update(ok=False, status=r.status_code, ms=int((time.time() - t0) * 1000),
                       retry_after=r.headers.get("retry-after"))
            return None, r.status_code, r.headers.get("retry-after")
        r.raise_for_status()
        data = r.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {}) or {}
        ti, to = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        pin, pout = price(model)
        cost = (ti * pin + to * pout) / 1e6
        TOTALS["tokens_in"] += ti; TOTALS["tokens_out"] += to; TOTALS["cost_usd"] += cost
        TOTALS["calls"] += 1; TOTALS["models"].add(model)
        rec.update(ok=True, ms=int((time.time() - t0) * 1000), tokens_in=ti, tokens_out=to, cost_usd=round(cost, 6))
        m = re.search(r"\{.*\}", text or "", re.S)
        return (json.loads(m.group(0)) if m else None), 200, None
    except Exception as e:
        rec.update(ok=False, ms=int((time.time() - t0) * 1000), error=repr(e)[:300])
        return None, None, None
    finally:
        _record(rec)


async def chat_json(system: str, user: str, *, purpose: str, model: Optional[str] = None,
                    budget_s: float = 30.0, reasoning: bool = False,
                    temperature: float = 0) -> Optional[dict]:
    key = os.environ.get("LLM_API_KEY")
    if not key:
        return None
    if budget_left() <= 0:
        _record({"purpose": purpose, "ok": False, "error": "budget exhausted", "at": time.time()})
        return None
    base = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    models = [model or os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")]
    if os.environ.get("LLM_FALLBACK_MODEL"):
        models.append(os.environ["LLM_FALLBACK_MODEL"])
    deadline = time.time() + budget_s
    async with _semaphore():
        async with httpx.AsyncClient(timeout=20) as c:
            attempt = 0
            while time.time() < deadline:
                m = models[attempt % len(models)]       # alternate: each model has its own quota
                out, status, retry_after = await _once(c, base, key, m, system, user, purpose, reasoning, temperature)
                if status == 200 or status is None:
                    return out
                attempt += 1
                try:
                    wait = float(retry_after) if retry_after else 0
                except ValueError:
                    wait = 0
                wait = max(wait, min(2 ** attempt, 8))
                if time.time() + wait >= deadline:
                    break
                await asyncio.sleep(wait)
    return None
