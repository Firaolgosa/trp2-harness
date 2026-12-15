"""Registered coding harnesses and models, as describe() reports them.

Interim (Halden Trail): the 'template' builder regenerates the product repo from the reference
implementation and the mold; the model is used only at run time for ticket reading.
Friday adds agent builders routed per stage (see DESIGN.md)."""
import os

HARNESSES = ["template-builder"]
MODELS = [os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")]
