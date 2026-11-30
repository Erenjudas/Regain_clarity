"""
app/rag/llm_generator.py
─────────────────────────────────────────────────────────────────────────────
Backward-compatibility shim.

All actual logic has moved to app/rag/gemini_client.py which implements:
  • gemini-3.8-flash primary  / gemini-3.5-flash-lite fallback
  • 60%+ compressed prompts
  • Two-layer LRU + SQLite cache
  • Exponential back-off on 429 rate-limit errors

This file keeps the old import path working so streamlit_app.py and any
external callers that import from here continue to work without change.
"""

from app.rag.gemini_client import (           # noqa: F401
    generate_intervention_message,
    generate_content_explanation,
    generate_weekly_summary,
    get_llm_status as _get_llm_status,
)

# Legacy aliases kept for backward compat
def get_model_status() -> dict:          # noqa: D401
    """Alias for get_llm_status()."""
    return _get_llm_status()
