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


# USD per million tokens (in, out), list prices. Used only to stay inside a budget; a provider's own
# cost header wins when present. Unknown models are priced high on purpose, so the meter errs safe.
PRICES = [("gpt-4.1-nano", .10, .40), ("gpt-4.1-mini", .40, 1.60), ("gpt-4o-mini", .15, .60),
          ("gpt-5-nano", .05, .40), ("gpt-5-mini", .25, 2.00), ("gpt-4.1", 2.0, 8.0), ("gpt-4o", 2.5, 10.0),
          ("claude-haiku", 1.0, 5.0), ("haiku", 1.0, 5.0), ("claude-sonnet", 3.0, 15.0), ("sonnet", 3.0, 15.0),
          ("flash-lite", .10, .40), ("flash", .30, 2.50), ("gemini", 1.25, 10.0),
          ("llama", .60, .80), ("qwen", .40, 1.20), ("deepseek", .30, 1.20), ("mistral", .40, 2.0)]
DEFAULT_PRICE = (3.0, 15.0)
NOT_CHAT = re.compile(r"tts|audio|realtime|embed|image|transcri|whisper|dall-e|moderation|search|live|native|"
                      r"computer|robotics|veo|imagen|lyria|aqa|learnlm|gemma")
# Cheap, capable chat models in order of preference, matched by substring against the service's list.
PREFERRED = ["gpt-4.1-mini", "gpt-5-mini", "gpt-4o-mini", "claude-haiku", "haiku", "gemini-2.5-flash",
             "flash", "gpt-4.1-nano", "gpt-5-nano", "llama-3.3-70b", "qwen", "deepseek-chat"]


def price(model: str) -> (float, float):
    """USD per million tokens (in, out). LLM_PRICE_IN/OUT override; free tiers set them to 0."""
    if os.environ.get("LLM_PRICE_IN") is not None:
        return float(os.environ["LLM_PRICE_IN"]), float(os.environ.get("LLM_PRICE_OUT", os.environ["LLM_PRICE_IN"]))
    m = (model or "").lower()
    for name, pin, pout in PRICES:
        if name in m:
            return pin, pout
    return DEFAULT_PRICE


async def configure():
    """Sandbox wiring: use the model service Sim Hours gives (SIMHOURS_MODEL_*), find its real base
    path and a cheap model it serves. Local runs keep the LLM_* settings from .env."""
    base = os.environ.get("SIMHOURS_MODEL_OPENAI_BASE_URL")
    if not base:
        return {"source": "env", "base": os.environ.get("LLM_BASE_URL"), "model": os.environ.get("LLM_MODEL")}
    key = os.environ.get("SIMHOURS_MODEL_API_KEY", "")
    os.environ["LLM_API_KEY"] = key
    os.environ.pop("LLM_PRICE_IN", None); os.environ.pop("LLM_PRICE_OUT", None)   # paid: meter the budget
    base = base.rstrip("/")
    found, served = base, []
    async with httpx.AsyncClient(timeout=10) as c:
        for b in ([base] if base.endswith("/v1") else [base, base + "/v1"]):
            try:
                r = await c.get(f"{b}/models", headers={"Authorization": f"Bearer {key}"})
                if r.status_code == 200:
                    found = b
                    data = r.json()
                    served = [m.get("id") for m in (data.get("data") or data.get("models") or []) if isinstance(m, dict)]
                    break
            except Exception:
                continue
    os.environ["LLM_BASE_URL"] = found
    want = os.environ.get("SIMHOURS_MODEL") or os.environ.get("LLM_MODEL_SANDBOX")
    pick = want if want and (not served or want in served) else None
    chat = [m for m in served if m and not NOT_CHAT.search(m.lower())]
    ranked = list(dict.fromkeys(([pick] if pick else []) +
                                [m for p in PREFERRED for m in sorted(chat, key=lambda x: ("preview" in x, "exp" in x, len(x)))
                                 if p in m.lower()] + chat[:3]))
    working = []
    async with httpx.AsyncClient(timeout=20) as c:     # a listed model is not always a callable one
        for m in ranked[:8]:
            try:
                r = await c.post(f"{found}/chat/completions", headers={"Authorization": f"Bearer {key}"},
                                 json={"model": m, "max_tokens": 5, "messages": [{"role": "user", "content": "ok"}]})
                if r.status_code == 200:
                    working.append(m)
                    if len(working) == 2:
                        break
            except Exception:
                continue
    pick = working[0] if working else (pick or (ranked[0] if ranked else "gpt-4.1-mini"))
    os.environ["LLM_MODEL"] = pick
    second = working[1] if len(working) > 1 else None
    if second:
        os.environ["LLM_FALLBACK_MODEL"] = second
    else:
        os.environ.pop("LLM_FALLBACK_MODEL", None)
    os.environ.setdefault("LLM_CONCURRENCY", "4")
    return {"source": "simhours", "base": found, "model": os.environ["LLM_MODEL"],
            "fallback": os.environ.get("LLM_FALLBACK_MODEL"), "served": served[:40]}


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


_http = None
_http_loop = None


def _client():
    """One client for the process: connections (and the DNS lookup) are reused between calls."""
    global _http, _http_loop
    loop = asyncio.get_running_loop()
    if _http is None or _http.is_closed or _http_loop is not loop:
        _http_loop = loop
        _http = httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8),
                                  limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=60))
    return _http


def _record(rec):
    from . import ledger
    rec.setdefault("run_id", ledger.CURRENT_RUN.get("id"))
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
        hdr = r.headers.get("x-litellm-response-cost") or r.headers.get("x-response-cost")
        try:
            cost = float(hdr) if hdr else cost          # the service's own figure, when it gives one
        except ValueError:
            pass
        TOTALS["tokens_in"] += ti; TOTALS["tokens_out"] += to; TOTALS["cost_usd"] += cost
        TOTALS["calls"] += 1; TOTALS["models"].add(model)
        rec.update(ok=True, ms=int((time.time() - t0) * 1000), tokens_in=ti, tokens_out=to, cost_usd=round(cost, 6))
        m = re.search(r"\{.*\}", text or "", re.S)
        return (json.loads(m.group(0)) if m else None), 200, None
    except (httpx.TransportError, httpx.TimeoutException) as e:
        # the network, not the model: a lookup failure, a timeout, a dropped connection. Worth another try.
        rec.update(ok=False, ms=int((time.time() - t0) * 1000), error=repr(e)[:300])
        return None, "net", None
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
        c = _client()
        if True:
            attempt = 0
            while time.time() < deadline:
                m = models[attempt % len(models)]       # alternate: each model has its own quota
                out, status, retry_after = await _once(c, base, key, m, system, user, purpose, reasoning, temperature)
                if status == 200 or status is None:
                    return out
                if status == "net":
                    global _http
                    try:
                        await _http.aclose()         # a fresh connection (and lookup) on the next try
                    except Exception:
                        pass
                    _http = None
                    c = _client()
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
