"""Minimal OpenAI-compatible chat client (Groq, OpenRouter, Gemini's OpenAI endpoint, ...).

Configured by env: LLM_BASE_URL, LLM_API_KEY, LLM_MODEL. Every call is appended to
ledger/model_calls.jsonl with tokens and latency so cost per delivery can be computed.
"""
import json, os, re, time
from typing import Optional

import httpx


def configured() -> bool:
    return bool(os.environ.get("LLM_API_KEY"))


async def chat_json(system: str, user: str, *, purpose: str, model: Optional[str] = None,
                    timeout: float = 25.0) -> Optional[dict]:
    base = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    model = model or os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")
    key = os.environ.get("LLM_API_KEY")
    if not key:
        return None
    body = {"model": model, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    t0 = time.time()
    rec = {"purpose": purpose, "model": model, "at": t0}
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(f"{base}/chat/completions", json=body,
                             headers={"Authorization": f"Bearer {key}"})
            if r.status_code == 400 and "response_format" in r.text:
                body.pop("response_format")
                r = await c.post(f"{base}/chat/completions", json=body,
                                 headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            data = r.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        rec.update(ok=True, ms=int((time.time() - t0) * 1000),
                   tokens_in=usage.get("prompt_tokens"), tokens_out=usage.get("completion_tokens"))
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0)) if m else None
    except Exception as e:
        rec.update(ok=False, ms=int((time.time() - t0) * 1000), error=repr(e)[:300])
        return None
    finally:
        os.makedirs("ledger", exist_ok=True)
        with open("ledger/model_calls.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
