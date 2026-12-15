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


async def _once(c, base, key, model, system, user, purpose):
    body = {"model": model, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    t0 = time.time()
    rec = {"purpose": purpose, "model": model, "at": t0}
    try:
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
        usage = data.get("usage", {})
        rec.update(ok=True, ms=int((time.time() - t0) * 1000),
                   tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"))
        m = re.search(r"\{.*\}", text or "", re.S)
        return (json.loads(m.group(0)) if m else None), 200, None
    except Exception as e:
        rec.update(ok=False, ms=int((time.time() - t0) * 1000), error=repr(e)[:300])
        return None, None, None
    finally:
        _record(rec)


async def chat_json(system: str, user: str, *, purpose: str, model: Optional[str] = None,
                    budget_s: float = 30.0) -> Optional[dict]:
    key = os.environ.get("LLM_API_KEY")
    if not key:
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
                out, status, retry_after = await _once(c, base, key, m, system, user, purpose)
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
