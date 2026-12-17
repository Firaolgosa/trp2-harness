"""Registered coding harnesses and models, as describe() reports them.

Builders (each a stage in the ledger's `harness` column):
  template-builder         known scenario (Halden Trail): copies the tested template, writes mold/release config
  model-planned-questions  discovery for an unknown client: a model plans questions and follow-ups
  mold-writer              turns the written policy and interviews into numbered rules, defaults and reasons
  mold-builder             generic product: the shared desk + guard rails + that client's mold.json
  holdout-checks           the release gate; kept in the harness, never copied into a product repo
Models: whatever the model service serves; picked at start by llm.configure() (sandbox) or .env (local).
"""
import os

HARNESSES = ["template-builder", "model-planned-questions", "mold-writer", "mold-builder", "holdout-checks"]


def _models():
    ms = [os.environ.get("LLM_MODEL", "gemini-3.5-flash-lite")]
    if os.environ.get("LLM_FALLBACK_MODEL"):
        ms.append(os.environ["LLM_FALLBACK_MODEL"])
    return ms


class _Models(list):
    """Read at describe() time, after llm.configure() has chosen the sandbox's models."""
    def __iter__(self):
        return iter(_models())

    def __len__(self):
        return len(_models())


MODELS = _Models()
