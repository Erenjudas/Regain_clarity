"""
app/rag/gemini_client.py
─────────────────────────────────────────────────────────────────────────────
Production-grade Gemini API client for the Free Tier.

Design decisions:
  • Primary model : gemini-2.0-flash   (fastest, free-tier generous RPM/TPD)
  • Fallback model: gemini-1.5-flash-8b  (even lighter, used on rate-limit)
  • Compressed, structured key-value prompts  → 60%+ fewer input tokens
  • Two-layer response cache (in-memory LRU + SQLite persistent) → 0 tokens on hits
  • Exponential back-off + jitter on HTTP 429 Resource Exhausted
  • All calls return a uniform envelope: { status, data, cached, model_used, error }
  • Max output tokens kept tiny per call type (60/120/150) to stay inside free TPM

SDK: google-genai (new unified SDK)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
    _ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"
    if _ENV_PATH.exists():
        load_dotenv(_ENV_PATH)
except ImportError:
    pass

try:
    from google import genai
    from google.genai import types as genai_types
    from google.api_core import exceptions as google_exceptions
    _SDK_NEW = True
except ImportError:
    # Fallback to old deprecated SDK if new one not installed
    try:
        import google.generativeai as _old_genai
        _SDK_NEW = False
        genai = _old_genai
        google_exceptions = None
        try:
            from google.api_core import exceptions as google_exceptions
        except ImportError:
            google_exceptions = None
    except ImportError:
        genai = None
        _SDK_NEW = False
        google_exceptions = None

# ── Logging ───────────────────────────────────────────────────────────────────
log = logging.getLogger("clarity.gemini")

# ── Config from env / config.py ───────────────────────────────────────────────
_raw_key       = os.getenv("GEMINI_API_KEY", "").strip()
API_KEY        = "" if _raw_key in ("", "your_gemini_api_key_here") else _raw_key
PRIMARY_MODEL  = os.getenv("GEMINI_PRIMARY_MODEL",  "gemini-2.5-flash")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite")

# Cache location next to this file's package root
_PKG_ROOT   = Path(__file__).resolve().parent.parent.parent   # → files/
CACHE_DB    = _PKG_ROOT / "db" / "gemini_cache.sqlite3"
MEM_CACHE_MAX_SIZE  = 256   # LRU entries kept in RAM
CACHE_TTL_SECONDS   = 3600  # 1 hour per entry

# Rate-limit & timeout parameters (bounded so FastAPI requests never hang)
MAX_RETRIES      = 2
BASE_BACKOFF_SEC = 1.0
MAX_BACKOFF_SEC  = 4.0
REQUEST_TIMEOUT_MS = 10000
_quota_cooldown_until = 0.0


def _scrub_secrets(msg: str) -> str:
    """Ensure API keys are never exposed in logs or error payloads."""
    cleaned = re.sub(r"AIza[0-9A-Za-z\-_]{20,}", "[REDACTED_KEY]", str(msg))
    if API_KEY:
        cleaned = cleaned.replace(API_KEY, "[REDACTED_KEY]")
    return cleaned

# ── Singleton Gemini client init ───────────────────────────────────────────────
_client_lock = threading.Lock()
_client     = None   # google.genai.Client instance (new SDK)
_primary    = None   # model name string or old SDK model object
_fallback   = None   # model name string or old SDK model object
_initialized = False


def _ensure_client() -> bool:
    """Lazily configure the Gemini client once. Returns True if ready."""
    global _client, _primary, _fallback, _initialized
    if _initialized:
        return _client is not None or _primary is not None

    with _client_lock:
        if _initialized:
            return _client is not None or _primary is not None

        if not API_KEY:
            log.warning("[GeminiClient] No API key — running in RAG-only fallback mode.")
            _initialized = True
            return False

        try:
            if _SDK_NEW:
                _client = genai.Client(
                    api_key=API_KEY,
                    http_options=genai_types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
                )
                _primary  = PRIMARY_MODEL
                _fallback = FALLBACK_MODEL
            else:
                genai.configure(api_key=API_KEY)
                _primary  = genai.GenerativeModel(PRIMARY_MODEL)
                _fallback = genai.GenerativeModel(FALLBACK_MODEL)
            log.info("[GeminiClient] Ready — primary=%s fallback=%s sdk_new=%s",
                     PRIMARY_MODEL, FALLBACK_MODEL, _SDK_NEW)
        except Exception as e:
            log.error("[GeminiClient] Init failed: %s", _scrub_secrets(str(e)))
            _client = _primary = _fallback = None

        _initialized = True
        return _client is not None or _primary is not None


# ── Two-Layer Cache ────────────────────────────────────────────────────────────

class _LRUMemCache:
    """Thread-safe in-memory LRU cache."""

    def __init__(self, max_size: int = MEM_CACHE_MAX_SIZE):
        self._cache: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self._max = max_size
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[str]:
        with self._lock:
            if key not in self._cache:
                return None
            val, exp = self._cache[key]
            if time.time() > exp:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return val

    def set(self, key: str, value: str, ttl: int = CACHE_TTL_SECONDS):
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = (value, time.time() + ttl)
            if len(self._cache) > self._max:
                self._cache.popitem(last=False)


class _SQLiteCache:
    """SQLite-backed persistent cache for across-restart hits."""

    def __init__(self, db_path: Path = CACHE_DB):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._path = str(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS response_cache (
                    cache_key   TEXT PRIMARY KEY,
                    response    TEXT NOT NULL,
                    model_used  TEXT NOT NULL,
                    created_at  REAL NOT NULL,
                    expires_at  REAL NOT NULL,
                    hit_count   INTEGER DEFAULT 0
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_expires
                ON response_cache(expires_at)
            """)
            conn.commit()

    def get(self, key: str) -> Optional[tuple[str, str]]:
        """Returns (response_text, model_used) or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response, model_used, expires_at FROM response_cache WHERE cache_key=?",
                (key,)
            ).fetchone()
            if not row:
                return None
            response, model_used, expires_at = row
            if time.time() > expires_at:
                conn.execute("DELETE FROM response_cache WHERE cache_key=?", (key,))
                conn.commit()
                return None
            conn.execute(
                "UPDATE response_cache SET hit_count=hit_count+1 WHERE cache_key=?",
                (key,)
            )
            conn.commit()
            return response, model_used

    def set(self, key: str, response: str, model_used: str, ttl: int = CACHE_TTL_SECONDS):
        now = time.time()
        with self._connect() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO response_cache
                (cache_key, response, model_used, created_at, expires_at, hit_count)
                VALUES (?, ?, ?, ?, ?, 0)
            """, (key, response, model_used, now, now + ttl))
            conn.commit()

    def prune(self):
        """Remove expired entries (call periodically)."""
        with self._connect() as conn:
            conn.execute("DELETE FROM response_cache WHERE expires_at < ?", (time.time(),))
            conn.commit()


_mem_cache  = _LRUMemCache()
_disk_cache = _SQLiteCache()


def _make_cache_key(call_type: str, payload: dict) -> str:
    """
    Deterministic SHA-256 key from call type + normalised numeric payload.
    Floats are rounded to 2dp so near-identical readings share one cache slot.
    """
    normalised = {
        k: (round(v, 2) if isinstance(v, float) else v)
        for k, v in sorted(payload.items())
    }
    raw = f"{call_type}:{json.dumps(normalised, sort_keys=True)}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _cache_lookup(cache_key: str) -> Optional[dict]:
    """Check L1 (RAM) then L2 (SQLite). Returns envelope or None."""
    hit = _mem_cache.get(cache_key)
    if hit:
        return {"status": "ok", "data": hit, "cached": True, "model_used": "cache-l1", "error": None}

    db_hit = _disk_cache.get(cache_key)
    if db_hit:
        resp, model = db_hit
        _mem_cache.set(cache_key, resp)   # promote to L1
        return {"status": "ok", "data": resp, "cached": True, "model_used": f"cache-l2:{model}", "error": None}

    return None


def _cache_store(cache_key: str, text: str, model: str):
    _mem_cache.set(cache_key, text)
    _disk_cache.set(cache_key, text, model)


# ── Core API Call with Retry / Fallback ────────────────────────────────────────

def _call_gemini_new_sdk(
    model_name: str,
    prompt: str,
    max_tokens: int,
    temperature: float,
) -> str:
    """Call using new google.genai SDK. Returns text or raises."""
    config = genai_types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
    )
    response = _client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=config,
    )
    text = response.text.strip() if response.text else ""
    if not text:
        raise ValueError("Empty response from model")
    return text


def _call_gemini_old_sdk(
    model_obj,
    prompt: str,
    max_tokens: int,
    temperature: float,
) -> str:
    """Call using old google.generativeai SDK. Returns text or raises."""
    import google.generativeai as _genai_old
    gen_cfg = _genai_old.GenerationConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
    )
    resp = model_obj.generate_content(prompt, generation_config=gen_cfg)
    text = resp.text.strip() if resp.text else ""
    if not text:
        raise ValueError("Empty response from model")
    return text


def _is_rate_limit_error(e: Exception) -> bool:
    """Check if exception is a rate limit / quota error."""
    err_str = str(e).lower()
    if "resourceexhausted" in err_str or "429" in err_str or "quota" in err_str:
        return True
    if google_exceptions and isinstance(e, google_exceptions.ResourceExhausted):
        return True
    # New SDK raises google.api_core.exceptions too
    try:
        from google.api_core import exceptions as _gax
        if isinstance(e, _gax.ResourceExhausted):
            return True
    except ImportError:
        pass
    return False


def _is_invalid_arg_error(e: Exception) -> bool:
    """Check if exception is a bad request (400)."""
    err_str = str(e).lower()
    if "invalidargument" in err_str or "400" in err_str:
        return True
    if google_exceptions and isinstance(e, google_exceptions.InvalidArgument):
        return True
    try:
        from google.api_core import exceptions as _gax
        if isinstance(e, _gax.InvalidArgument):
            return True
    except ImportError:
        pass
    return False


def _is_server_error(e: Exception) -> bool:
    """Check if exception is a 5xx server error."""
    err_str = str(e).lower()
    if any(x in err_str for x in ["serviceunavailable", "internalservererror", "503", "500"]):
        return True
    try:
        from google.api_core import exceptions as _gax
        if isinstance(e, (_gax.ServiceUnavailable, _gax.InternalServerError)):
            return True
    except ImportError:
        pass
    return False


def _call_gemini(
    prompt: str,
    max_tokens: int,
    temperature: float = 0.6,
    call_type: str = "generic",
) -> dict:
    """
    Internal: call Gemini with bounded exponential backoff, quota cooldown,
    and automatic fallback model. Returns a uniform envelope dict.
    """
    global _quota_cooldown_until

    if time.time() < _quota_cooldown_until:
        return {"status": "unavailable", "data": None, "cached": False,
                "model_used": None, "error": "Gemini quota cooldown active — using local fallback"}

    if not _ensure_client():
        return {"status": "unavailable", "data": None, "cached": False,
                "model_used": None, "error": "No Gemini API key configured"}

    if _SDK_NEW:
        models_to_try = [
            (PRIMARY_MODEL,  PRIMARY_MODEL),
            (FALLBACK_MODEL, FALLBACK_MODEL),
        ]
    else:
        models_to_try = [
            (_primary,  PRIMARY_MODEL),
            (_fallback, FALLBACK_MODEL),
        ]

    last_error = None
    saw_rate_limit = False
    _prompt = prompt  # mutable copy for trimming

    for model_ref, model_name in models_to_try:
        backoff = BASE_BACKOFF_SEC
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                if _SDK_NEW:
                    text = _call_gemini_new_sdk(model_ref, _prompt, max_tokens, temperature)
                else:
                    text = _call_gemini_old_sdk(model_ref, _prompt, max_tokens, temperature)

                log.debug("[GeminiClient] %s OK attempt=%d model=%s tokens_out≈%d",
                          call_type, attempt, model_name, len(text.split()))
                return {"status": "ok", "data": text, "cached": False,
                        "model_used": model_name, "error": None}

            except Exception as e:
                err_clean = _scrub_secrets(str(e))
                if _is_rate_limit_error(e):
                    saw_rate_limit = True
                    last_error = f"429 ResourceExhausted: {err_clean}"
                    log.warning("[GeminiClient] Rate-limited on %s attempt %d/%d — backing off %.1fs",
                                model_name, attempt, MAX_RETRIES, backoff)
                    if attempt < MAX_RETRIES:
                        jitter = random.uniform(0, 0.35) * backoff
                        time.sleep(min(backoff + jitter, MAX_BACKOFF_SEC))
                        backoff = min(backoff * 2, MAX_BACKOFF_SEC)
                    continue

                elif _is_invalid_arg_error(e):
                    last_error = f"400 InvalidArgument: {err_clean}"
                    log.warning("[GeminiClient] Bad request on %s — trimming prompt", model_name)
                    _prompt = _prompt[:3000]
                    continue

                elif _is_server_error(e):
                    last_error = f"5xx Server error: {err_clean}"
                    log.warning("[GeminiClient] Transient server error on %s attempt %d: %s",
                                model_name, attempt, err_clean)
                    if attempt < MAX_RETRIES:
                        time.sleep(min(backoff, MAX_BACKOFF_SEC))
                        backoff = min(backoff * 2, MAX_BACKOFF_SEC)
                    continue

                else:
                    last_error = err_clean
                    log.error("[GeminiClient] Unexpected error on %s: %s", model_name, err_clean)
                    break  # don't retry on unexpected errors — try fallback model

        log.info("[GeminiClient] Exhausted retries on %s — trying fallback if available", model_name)

    if saw_rate_limit:
        _quota_cooldown_until = time.time() + 60.0

    return {"status": "error", "data": None, "cached": False,
            "model_used": None, "error": last_error}


# ── Public API: Compressed Prompt Functions ────────────────────────────────────

def generate_intervention_message(
    mood_state: dict,
    content_result: dict,
    technique: dict,
) -> str:
    """
    Compressed prompt: ~120 tokens input, 100 tokens output max.
    Returns the generated headline string (never crashes).
    """
    # Build compact cache key from key signals only (not full dicts)
    payload = {
        "emotion":    mood_state.get("dominant_emotion", "neutral"),
        "compound":   mood_state.get("compound_score", 0.0),
        "drop":       mood_state.get("mood_drop_pct", 0.0),
        "harm":       content_result.get("harm_score", 0.0),
        "flags":      ",".join(sorted(content_result.get("flags", []))),
        "technique":  technique.get("technique_name", "breathing"),
    }
    cache_key = _make_cache_key("intervention_msg", payload)

    hit = _cache_lookup(cache_key)
    if hit:
        return hit["data"] or _fallback_message(technique, mood_state)

    if not _ensure_client():
        return _fallback_message(technique, mood_state)

    # Compressed prompt — structured key-value, no preamble fluff
    prompt = (
        "ROLE: Gen Z wellness friend texting. Max 2 sentences. No corporate speak.\n"
        f"STATE: emotion={payload['emotion']} mood={payload['compound']:.2f} "
        f"drop={payload['drop']:.0%} flags=[{payload['flags'] or 'none'}]\n"
        f"TECHNIQUE: {payload['technique']}\n"
        "OUTPUT: Warm casual text. End nudging toward the technique."
    )

    result = _call_gemini(prompt, max_tokens=100, temperature=0.72, call_type="intervention_msg")
    if result.get("status") == "ok" and result.get("data"):
        text = result["data"]
        _cache_store(cache_key, text, result.get("model_used") or PRIMARY_MODEL)
        return text
    return _fallback_message(technique, mood_state)


def generate_content_explanation(content_result: dict) -> str:
    """
    Compressed prompt: ~80 tokens input, 60 tokens output.
    Returns a plain-English harm explanation string.
    """
    flags     = content_result.get("flags", [])
    harm      = content_result.get("harm_score", 0.0)
    sentiment = content_result.get("sentiment_label", "NEUTRAL")

    if not flags and harm < 0.3:
        return ""   # not worth calling the API

    payload   = {"flags": ",".join(sorted(flags)), "harm": harm, "sentiment": sentiment}
    cache_key = _make_cache_key("content_explanation", payload)

    hit = _cache_lookup(cache_key)
    if hit:
        return hit["data"] or ""

    local_fallback = f"Flagged for: {', '.join(flags)}." if flags else "Elevated emotional stress patterns detected."
    if not _ensure_client():
        return local_fallback

    prompt = (
        "ROLE: Chill Gen Z digital wellness explainer. Under 35 words. No lectures.\n"
        f"SIGNAL: flags=[{', '.join(flags) or 'none'}] harm={harm:.0%} sentiment={sentiment}\n"
        "OUTPUT: 1-2 casual sentences on why this hurts mood."
    )

    result = _call_gemini(prompt, max_tokens=60, temperature=0.55, call_type="content_explanation")
    if result.get("status") == "ok" and result.get("data"):
        text = result["data"]
        _cache_store(cache_key, text, result.get("model_used") or PRIMARY_MODEL)
        return text
    return local_fallback


def generate_weekly_summary(weekly_data: dict) -> str:
    """
    Compressed weekly coach prompt: ~100 tokens input, 150 tokens output.
    Returns a coaching summary string.
    """
    if not weekly_data:
        return "Not enough data for a weekly summary yet."

    avg   = weekly_data.get("average_mood", 0.0)
    best  = weekly_data.get("best_reading", 0.0)
    worst = weekly_data.get("worst_reading", 0.0)
    total = weekly_data.get("total_readings", 0)
    cv    = weekly_data.get("cv_avg", 0.0)
    nlp   = weekly_data.get("nlp_avg", 0.0)

    payload   = {"avg": avg, "best": best, "worst": worst, "total": total, "cv": cv, "nlp": nlp}
    cache_key = _make_cache_key("weekly_summary", payload)

    hit = _cache_lookup(cache_key)
    if hit:
        return hit["data"] or f"Avg mood this week: {avg:+.2f}."

    local_fallback = f"Average mood this week: {avg:+.2f}. Best: {best:+.2f}, Worst: {worst:+.2f}."
    if not _ensure_client():
        return local_fallback

    prompt = (
        "ROLE: Gen Z wellness coach. 3-4 warm sentences. Actionable. No fluff.\n"
        f"DATA: avg={avg:+.2f} best={best:+.2f} worst={worst:+.2f} "
        f"readings={total} cam_avg={cv:+.2f} content_avg={nlp:+.2f} (scale -1 to +1)\n"
        "OUTPUT: Personal weekly summary + 1 specific tip for next week."
    )

    result = _call_gemini(prompt, max_tokens=150, temperature=0.68, call_type="weekly_summary")
    if result.get("status") == "ok" and result.get("data"):
        text = result["data"]
        _cache_store(cache_key, text, result.get("model_used") or PRIMARY_MODEL)
        return text
    return local_fallback


# ── Health & Diagnostics ───────────────────────────────────────────────────────

def get_llm_status() -> dict:
    """Returns current LLM client status and cache stats for /api/health endpoint."""
    ready = _ensure_client()
    db_count = 0
    try:
        with sqlite3.connect(str(CACHE_DB), check_same_thread=False) as conn:
            row = conn.execute("SELECT COUNT(*) FROM response_cache WHERE expires_at > ?",
                               (time.time(),)).fetchone()
            db_count = row[0] if row else 0
    except Exception:
        pass

    return {
        "ready":          ready,
        "primary_model":  PRIMARY_MODEL if ready else None,
        "fallback_model": FALLBACK_MODEL if ready else None,
        "cache_l1_size":  len(_mem_cache._cache),
        "cache_l2_rows":  db_count,
        "sdk":            "google-genai" if _SDK_NEW else "google-generativeai (deprecated)",
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def _fallback_message(technique: dict, mood_state: dict) -> str:
    name    = technique.get("technique_name", "a breathing exercise")
    emotion = mood_state.get("dominant_emotion", "stressed")
    return (
        f"Hey — your mood's been dipping and you seem a bit {emotion}. "
        f"That content wasn't doing you any favors. "
        f"Try {name} real quick — it only takes a few minutes and actually works."
    )
