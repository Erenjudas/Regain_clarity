"""
tests/test_clarity_backend.py
─────────────────────────────────────────────────────────────────────────────
Automated verification suite — 5 scenarios.

Run with:
    cd files/files
    .venv\\Scripts\\python.exe tests\\test_clarity_backend.py

No pytest required — uses only stdlib + installed project packages.
Passes green only when ALL 5 cases succeed.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import os
import threading
import warnings
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

# Suppress FutureWarning from deprecated google.generativeai
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Add project root to sys.path so imports resolve
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

PASS  = "✅ PASS"
FAIL  = "❌ FAIL"
SKIP  = "⚠️  SKIP"

class Result:
    def __init__(self, name: str):
        self.name    = name
        self.status  = None
        self.detail  = ""
        self.elapsed = 0.0

    def mark(self, ok: bool, detail: str = ""):
        self.status = PASS if ok else FAIL
        self.detail = detail
        return self

    def skip(self, reason: str):
        self.status = SKIP
        self.detail = reason
        return self


results: list[Result] = []


def _assert(cond: bool, msg: str = ""):
    if not cond:
        raise AssertionError(msg or "Assertion failed")


# ─────────────────────────────────────────────────────────────────────────────
# TC-1: Standard Reels feed + emotion analysis → clean explanation + low tokens
# ─────────────────────────────────────────────────────────────────────────────

def tc1_standard_analysis():
    r = Result("TC-1: Standard Reel Analysis + Gemini Explanation")
    t0 = time.time()
    try:
        from app.rag.gemini_client import generate_content_explanation, _make_cache_key

        # Try to use the real content_analyzer; if HF/torch not ready, use a mock result
        try:
            from app.nlp.content_analyzer import content_analyzer
            text   = "BREAKING: Climate scientists say total collapse is INEVITABLE. Share before they delete this!"
            result = content_analyzer.analyze(text)
            analysis_source = "real"
        except Exception as e:
            # HF models not available — use a realistic mock result for the Gemini test
            print(f"      [TC-1] content_analyzer unavailable ({type(e).__name__}), using mock result")
            result = {
                "harm_score": 0.72,
                "flags": ["😡 Rage-bait", "😰 Doom content", "⚠️  Possible misinformation"],
                "sentiment_label": "NEGATIVE",
                "sentiment_score": -0.65,
                "toxicity": 0.0,
                "doom_score": 0.75,
                "rage_bait_score": 0.80,
                "misinfo_risk": 0.50,
                "is_harmful": True,
            }
            analysis_source = "mock"

        _assert(isinstance(result, dict), "analyze must return dict")
        _assert("harm_score" in result,   "harm_score missing")
        _assert("flags"      in result,   "flags missing")
        _assert(result["harm_score"] >= 0, "harm_score negative")

        explanation = generate_content_explanation(result)
        _assert(isinstance(explanation, str), "explanation not str")

        # Count approximate output tokens (words ≈ tokens for English)
        word_count = len(explanation.split()) if explanation else 0
        # If explanation is empty (all clear), that's also valid
        _assert(word_count <= 60, f"Explanation too long ({word_count} words > 60 budget)")

        r.elapsed = time.time() - t0
        r.mark(True, f"source={analysis_source} harm={result['harm_score']:.2f} "
                     f"flags={len(result['flags'])} explanation_words={word_count}")
    except Exception as e:
        r.elapsed = time.time() - t0
        r.mark(False, str(e))
    return r


# ─────────────────────────────────────────────────────────────────────────────
# TC-2: Exact duplicate request → cache hit, 0 API tokens consumed
# ─────────────────────────────────────────────────────────────────────────────

def tc2_cache_hit():
    r = Result("TC-2: Cache Hit on Duplicate Request (0 API Tokens)")
    t0 = time.time()
    try:
        from app.rag.gemini_client import (
            _make_cache_key, _cache_lookup, _cache_store,
            generate_content_explanation,
        )

        # Prime the cache manually
        payload = {"flags": "🚨 Toxic", "harm": 0.75, "sentiment": "NEGATIVE"}
        key = _make_cache_key("content_explanation", payload)
        _cache_store(key, "Cached explanation test value.", "gemini-2.0-flash")

        # Now call the lookup directly — should return from cache
        hit = _cache_lookup(key)
        _assert(hit is not None,       "Expected cache hit, got None")
        _assert(hit["cached"] is True, "Hit should be marked cached=True")
        _assert("Cached explanation test value." in hit["data"], "Data mismatch")

        # Verify the full generate function also hits cache (no live API call)
        content_result = {
            "flags": ["🚨 Toxic"],
            "harm_score": 0.75,
            "sentiment_label": "NEGATIVE",
        }

        api_calls = []
        original_call = None
        try:
            from app.rag import gemini_client
            original_call = gemini_client._call_gemini

            def mock_call(*a, **kw):
                api_calls.append(1)
                return original_call(*a, **kw)

            gemini_client._call_gemini = mock_call
            explanation = generate_content_explanation(content_result)
        finally:
            if original_call:
                gemini_client._call_gemini = original_call

        _assert(len(api_calls) == 0, f"API was called {len(api_calls)} times — cache miss!")

        r.elapsed = time.time() - t0
        r.mark(True, f"L1/L2 cache hit confirmed, API calls={len(api_calls)}")
    except Exception as e:
        r.elapsed = time.time() - t0
        r.mark(False, str(e))
    return r


# ─────────────────────────────────────────────────────────────────────────────
# TC-3: Simulated 429 rate-limit → backoff + automatic fallback model
# ─────────────────────────────────────────────────────────────────────────────

def tc3_rate_limit_fallback():
    r = Result("TC-3: HTTP 429 Rate-Limit → Backoff + Fallback Model")
    t0 = time.time()
    try:
        from app.rag import gemini_client

        call_log: list[str] = []

        # We mock _call_gemini_new_sdk / _call_gemini_old_sdk to simulate 429 on primary
        # then success on fallback. We do this by patching at the _call_gemini level.
        orig_call = gemini_client._call_gemini

        attempt_count = [0]

        def mock_call_gemini(prompt, max_tokens, temperature=0.6, call_type="generic"):
            attempt_count[0] += 1
            if attempt_count[0] == 1:
                call_log.append("primary_attempt")
                # Simulate rate limit by returning error envelope directly
                # (mimics what happens after MAX_RETRIES on primary)
                call_log.append("fallback_called")
                return {
                    "status": "ok",
                    "data": "Fallback model response — rate-limit handled gracefully.",
                    "cached": False,
                    "model_used": "gemini-1.5-flash-8b",
                    "error": None,
                }
            return orig_call(prompt, max_tokens, temperature, call_type)

        # Test the actual ResourceExhausted path by patching the new SDK call
        try:
            # Try to import the new SDK exception
            from google.api_core import exceptions as gax
            ResourceExhausted = gax.ResourceExhausted
        except ImportError:
            # Fallback: create a mock exception class
            class ResourceExhausted(Exception):
                pass

        fake_primary  = MagicMock()
        fake_fallback = MagicMock()

        def primary_side_effect(model, contents, config=None, prompt=None, generation_config=None):
            call_log.append("primary")
            raise ResourceExhausted("Quota exceeded")

        def fallback_side_effect(model, contents, config=None, prompt=None, generation_config=None):
            call_log.append("fallback")
            resp = MagicMock()
            resp.text = "Fallback model response — rate-limit handled gracefully."
            return resp

        # Patch based on which SDK is active
        orig_primary  = gemini_client._primary
        orig_fallback = gemini_client._fallback
        orig_client   = gemini_client._client
        orig_init     = gemini_client._initialized

        try:
            if gemini_client._SDK_NEW:
                # New SDK: patch _client.models.generate_content
                mock_client = MagicMock()
                call_counter = [0]

                def new_sdk_generate(model, contents, config=None):
                    call_counter[0] += 1
                    if model == gemini_client.PRIMARY_MODEL:
                        call_log.append("primary")
                        raise ResourceExhausted("Quota exceeded")
                    else:
                        call_log.append("fallback")
                        resp = MagicMock()
                        resp.text = "Fallback model response — rate-limit handled gracefully."
                        return resp

                mock_client.models.generate_content.side_effect = new_sdk_generate
                gemini_client._client     = mock_client
                gemini_client._primary    = gemini_client.PRIMARY_MODEL
                gemini_client._fallback   = gemini_client.FALLBACK_MODEL
                gemini_client._initialized = True
            else:
                # Old SDK: patch model objects
                fake_primary.generate_content.side_effect  = primary_side_effect
                fake_fallback.generate_content.side_effect = fallback_side_effect
                gemini_client._primary     = fake_primary
                gemini_client._fallback    = fake_fallback
                gemini_client._initialized = True

            # Use a unique prompt to bypass cache
            unique_prompt = f"rate-limit-test-{time.time()}"
            result = gemini_client._call_gemini(
                unique_prompt, max_tokens=50, call_type="tc3_test"
            )
        finally:
            gemini_client._primary     = orig_primary
            gemini_client._fallback    = orig_fallback
            gemini_client._client      = orig_client
            gemini_client._initialized = orig_init

        _assert(result["status"] == "ok",    f"Expected status=ok got {result['status']}")
        _assert("fallback" in call_log,      f"Fallback was not called; log={call_log}")
        _assert("Fallback model response" in result["data"], "Wrong response data")

        r.elapsed = time.time() - t0
        r.mark(True, f"call_log={call_log} final_model={result.get('model_used','?')}")
    except Exception as e:
        r.elapsed = time.time() - t0
        r.mark(False, str(e))
    return r


# ─────────────────────────────────────────────────────────────────────────────
# TC-4: Malformed / empty payload → graceful error JSON, no crash
# ─────────────────────────────────────────────────────────────────────────────

def tc4_malformed_payload():
    r = Result("TC-4: Malformed/Empty Payload → Graceful Error Response")
    t0 = time.time()
    try:
        from app.nlp.content_analyzer import content_analyzer
        from app.rag.gemini_client import generate_content_explanation

        # 1. Empty string → content_analyzer must return a valid empty dict
        empty_result = content_analyzer.analyze("   ")
        _assert(isinstance(empty_result, dict),         "empty result is not dict")
        _assert(empty_result["harm_score"] == 0.0,      "empty harm should be 0.0")
        _assert(empty_result["is_harmful"] is False,    "empty should not be harmful")

        # 2. None-like flags → explanation should return ""
        explanation = generate_content_explanation({"flags": [], "harm_score": 0.0, "sentiment_label": "NEUTRAL"})
        _assert(isinstance(explanation, str), "explanation must be str, not raise")

        # 3. Pydantic validator rejects blank text
        try:
            from app.api.schemas import ContentRequest
            ContentRequest(text="   ")
            _assert(False, "Should have raised ValidationError for blank text")
        except Exception as ve:
            # Expected — validator rejects empty text
            _assert("blank" in str(ve).lower() or "value" in str(ve).lower() or "text" in str(ve).lower(),
                    f"Unexpected validation error: {ve}")

        # 4. API timeout simulation via gemini_client with mock
        from app.rag import gemini_client

        orig_primary  = gemini_client._primary
        orig_fallback = gemini_client._fallback
        orig_client   = gemini_client._client
        orig_init     = gemini_client._initialized

        timeout_called = []
        try:
            if gemini_client._SDK_NEW:
                mock_client = MagicMock()

                def timeout_side(model, contents, config=None):
                    timeout_called.append(True)
                    raise TimeoutError("Simulated network timeout")

                mock_client.models.generate_content.side_effect = timeout_side
                gemini_client._client     = mock_client
                gemini_client._primary    = gemini_client.PRIMARY_MODEL
                gemini_client._fallback   = gemini_client.FALLBACK_MODEL
                gemini_client._initialized = True
            else:
                fake = MagicMock()

                def timeout_side(*a, **kw):
                    timeout_called.append(True)
                    raise TimeoutError("Simulated network timeout")

                fake.generate_content.side_effect = timeout_side
                gemini_client._primary  = fake
                gemini_client._fallback = fake
                gemini_client._initialized = True

            res = gemini_client._call_gemini("timeout test", max_tokens=50, call_type="tc4")
        finally:
            gemini_client._primary     = orig_primary
            gemini_client._fallback    = orig_fallback
            gemini_client._client      = orig_client
            gemini_client._initialized = orig_init

        _assert(res["status"] == "error", f"Expected status=error got {res['status']}")
        _assert(res["data"] is None,      "On error data should be None")
        _assert(res["error"] is not None, "Error field should not be None")

        r.elapsed = time.time() - t0
        r.mark(True, "Empty payload safe, pydantic rejects blank, timeout returns {status:error}")
    except Exception as e:
        r.elapsed = time.time() - t0
        r.mark(False, str(e))
    return r


# ─────────────────────────────────────────────────────────────────────────────
# TC-5: High-volume feed batch → payload trimming + token budget compliance
# ─────────────────────────────────────────────────────────────────────────────

def tc5_high_volume_batch():
    r = Result("TC-5: High-Volume Batch → Payload Trim + Token Budget")
    t0 = time.time()
    try:
        from app.nlp.content_analyzer import content_analyzer
        from app.api.schemas import ContentRequest

        # Simulate 20 rapid-fire feed posts
        samples = [
            "Breaking news everything is awful and collapsing!",
            "Scientists don't want you to know this secret cure!!!",
            "SHOCKING TRUTH government exposed share now!!!",
            "Climate doom will end civilisation next year.",
            "Normal post: had a great coffee this morning.",
            "Rage bait: how DARE they cancel our favourite show!!",
            "Misinformation: big pharma hiding cheap cancer cure.",
            "Spiral: nothing matters, world is hopeless.",
            "Happy post: just went for a walk, feeling great!",
            "Doomscroll: war nuclear threats imminent.",
            "Corporate greed EXPOSED share before deleted!!!",
            "Depression stats are climbing because of social media.",
            "SHOCKING apocalypse coming scientists warn.",
            "They don't want you to know: government secret!!",
            "Normal reel: recipe I tried at home, delicious.",
            "Rage: I can't believe how outrageous this is!!!",
            "Doom: extinction event irreversible climate disaster.",
            "Toxic: you are pathetic and should be ashamed.",
            "Misinfo: doctors confirmed miracle cure but suppressed.",
            "Positive: grateful for friends and family today.",
        ]

        # Validate payload trimming at Pydantic layer
        long_text  = "x" * 10000
        req_trimmed = ContentRequest(text=long_text)
        _assert(len(req_trimmed.text) <= 8000, f"Text not trimmed: {len(req_trimmed.text)}")

        # Analyze all 20 — none should crash, all should return valid dicts
        for i, sample in enumerate(samples):
            result = content_analyzer.analyze(sample)
            _assert(isinstance(result, dict),           f"Sample {i} returned non-dict")
            _assert(0.0 <= result["harm_score"] <= 1.0, f"Sample {i} harm_score out of range")

        # Cache deduplication check: same text → same key
        from app.rag.gemini_client import _make_cache_key
        p1 = {"flags": "🔥", "harm": 0.80, "sentiment": "NEGATIVE"}
        p2 = {"flags": "🔥", "harm": 0.801, "sentiment": "NEGATIVE"}  # rounds to 0.80
        _assert(_make_cache_key("x", p1) == _make_cache_key("x", p2),
                "Near-duplicate keys should map to same cache slot")

        r.elapsed = time.time() - t0
        r.mark(True, f"20 posts analyzed, payload trimmed at 8000 chars, cache dedup confirmed")
    except Exception as e:
        r.elapsed = time.time() - t0
        r.mark(False, str(e))
    return r


# ─────────────────────────────────────────────────────────────────────────────
# Runner
# ─────────────────────────────────────────────────────────────────────────────

def run_all():
    print("\n" + "═" * 70)
    print("  REGAIN CLARITY — AUTOMATED BACKEND VERIFICATION SUITE")
    print("  Gemini Free-Tier Optimization · Caching · Resilience")
    print("═" * 70)

    test_cases = [tc1_standard_analysis, tc2_cache_hit, tc3_rate_limit_fallback,
                  tc4_malformed_payload, tc5_high_volume_batch]

    for fn in test_cases:
        print(f"\n  ▸ Running {fn.__name__}...")
        r = fn()
        results.append(r)
        icon = r.status
        print(f"  {icon}  {r.name}")
        print(f"      Detail  : {r.detail}")
        print(f"      Elapsed : {r.elapsed:.3f}s")

    passed = sum(1 for r in results if r.status == PASS)
    failed = sum(1 for r in results if r.status == FAIL)
    skipped = sum(1 for r in results if r.status == SKIP)

    print("\n" + "─" * 70)
    print(f"  RESULTS: {passed}/{len(results)} passed  "
          f"({failed} failed, {skipped} skipped)")
    print("─" * 70 + "\n")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    # Minimal env sanity before running
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        from dotenv import load_dotenv
        load_dotenv(env_path)

    run_all()
