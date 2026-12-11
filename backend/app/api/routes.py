"""
app/api/routes.py
FastAPI router — all endpoints for Regain Clarity.

Every handler returns a consistent JSON envelope:
  { status, data, cached, model_used, error }

Error handling matrix:
  429 rate-limit   → gemini_client handles internally (backoff + fallback)
  400 bad payload  → HTTPException 422 from FastAPI
  500/503 transient → caught here, returned as { status:"error" }
  Empty/malformed  → safe defaults, never crashes the UI
"""

from __future__ import annotations

import logging
import traceback
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, validator

from app.api.schemas import (
    BreakTimerConfigRequest,
    BreakTimerSnoozeRequest,
    ContentRequest,
    EngineVersionRequest,
    MoodIngestionRequest,
    MonitoringStartRequest,
)

from app.nlp.content_analyzer import content_analyzer
from app.mood.tracker import mood_tracker
from app.rag.intervention_engine import intervention_engine
from app.cv.emotion_detector import EmotionDetector
from app.screen.screen_monitor import screen_monitor
from app.utils.desktop_notifier import desktop_notifier
from app.utils.break_timer import break_timer
from app.rag.gemini_client import generate_weekly_summary, get_llm_status

log = logging.getLogger("clarity.routes")

router = APIRouter()

detector = EmotionDetector(sample_interval=1.5)
detector.start()


# ── Uniform response helpers ──────────────────────────────────────────────────

def _ok(data: Any, cached: bool = False, model_used: str | None = None) -> dict:
    return {"status": "ok", "data": data, "cached": cached,
            "model_used": model_used, "error": None}


def _err(msg: str, status_code: int = 500) -> JSONResponse:
    body = {"status": "error", "data": None, "cached": False,
            "model_used": None, "error": msg}
    return JSONResponse(status_code=status_code, content=body)


def _safe_content_result() -> dict:
    return {
        "sentiment_label": "NEUTRAL", "sentiment_score": 0.0,
        "toxicity": 0.0, "doom_score": 0.0, "rage_bait_score": 0.0,
        "misinfo_risk": 0.0, "harm_score": 0.0, "flags": [], "is_harmful": False,
    }


# ── Global exception handler (keeps the UI alive on any unhandled error) ──────

@router.get("/health")
def health():
    from app.rag.knowledge_base import cbt_kb
    llm = get_llm_status()
    return _ok({
        "service":     "Regain Clarity",
        "llm":         llm,
        "ocr_engine":  screen_monitor.get_ocr_engine(),
        "nlp_version": content_analyzer.nlp_version,
        "cv_backend":  detector.backend,
        "cbt_chunks":  cbt_kb.collection.count(),
    })


# ── Desktop Notification ──────────────────────────────────────────────────────

@router.get("/notify/test")
def test_desktop_notification():
    try:
        sent = desktop_notifier.send(
            title="Clarity Desktop Notification",
            message="System-wide notifications are working.",
            tag="test",
            cooldown_seconds=2,
        )
        return _ok({"sent": sent, "message": "Desktop notification attempted."})
    except Exception as exc:
        log.error("notify/test failed: %s", exc)
        return _err(str(exc))


# ── Content Analysis ──────────────────────────────────────────────────────────

@router.post("/analyze/content")
def analyze_content(req: ContentRequest):
    try:
        result = content_analyzer.analyze(req.text)
        mood_tracker.ingest_nlp(
            sentiment_score=result["sentiment_score"],
            label=result["sentiment_label"],
        )
        mood_state = mood_tracker.get_state()
        screen_monitor.record_scan(
            snippet=req.text,
            analysis=result,
            mood_state=mood_state,
            intervened=False,
            source="manual",
        )
        return _ok(result)
    except Exception as exc:
        log.error("analyze/content failed: %s\n%s", exc, traceback.format_exc())
        return _err(str(exc))


# ── Live Mood State ───────────────────────────────────────────────────────────

@router.get("/mood/state")
def get_mood_state():
    try:
        cv_reading = detector.get_latest()
        mood_tracker.ingest_cv(
            emotion=cv_reading["emotion"],
            mood_score=cv_reading["mood_score"],
        )
        return _ok({
            "mood":   mood_tracker.get_state(),
            "camera": cv_reading,
        })
    except Exception as exc:
        log.error("mood/state failed: %s", exc)
        return _err(str(exc))


# ── Full Pipeline: Intervene ──────────────────────────────────────────────────

@router.post("/intervene")
def get_intervention(req: ContentRequest):
    """
    Full pipeline: analyze content + check mood → return intervention if needed.
    Returns a consistent envelope even when Gemini is rate-limited or offline.
    """
    try:
        content_result = content_analyzer.analyze(req.text)
        mood_tracker.ingest_nlp(
            sentiment_score=content_result["sentiment_score"],
            label=content_result["sentiment_label"],
        )
        mood_state     = mood_tracker.get_state()

        should = intervention_engine.should_intervene(mood_state, content_result)

        intervention = None
        if should:
            try:
                intervention = intervention_engine.get_intervention(mood_state, content_result)
            except Exception as iv_exc:
                log.warning("Intervention generation failed: %s — using fallback", iv_exc)
                intervention = intervention_engine._fallback_intervention()

        screen_monitor.record_scan(
            snippet=req.text,
            analysis=content_result,
            mood_state=mood_state,
            intervened=should,
            source="manual",
        )

        return _ok({
            "content":    content_result,
            "mood":       mood_state,
            "intervene":  should,
            "intervention": intervention,
        })
    except ValueError as ve:
        return _err(str(ve), status_code=422)
    except Exception as exc:
        log.error("intervene failed: %s\n%s", exc, traceback.format_exc())
        return _err(str(exc))


# ── Therapy Mode (On-Demand) ──────────────────────────────────────────────────

@router.get("/therapy/session")
def therapy_session():
    try:
        mood_state     = mood_tracker.get_state()
        content_result = _safe_content_result()

        try:
            intervention = intervention_engine.get_intervention(
                mood_state=mood_state,
                content_result=content_result,
            )
        except Exception as iv_exc:
            log.warning("Therapy intervention failed: %s — using fallback", iv_exc)
            intervention = intervention_engine._fallback_intervention()

        desktop_notifier.send(
            title="Therapy Mode Reminder",
            message=intervention.get("headline", "Take a few minutes to reset your mind."),
            tag="therapy-session",
            cooldown_seconds=30,
        )

        return _ok({
            "mode":    "therapy",
            "message": "Therapy Mode activated. Take a few minutes to reset your mind.",
            "mood":    mood_state,
            "therapy": intervention,
        })
    except Exception as exc:
        log.error("therapy/session failed: %s", exc)
        return _err(str(exc))


# ── Therapy Reminder (Lightweight) ───────────────────────────────────────────

@router.get("/therapy/reminder")
def therapy_reminder():
    try:
        mood_state = mood_tracker.get_state()
        title = "Clarity Therapy Reminder"
        body  = "Take a 2-minute mental reset. Breathe, relax your shoulders, and look away from the screen."

        desktop_notifier.send(
            title=title,
            message=body,
            tag="therapy-reminder",
            cooldown_seconds=60,
        )
        return _ok({"title": title, "body": body, "mood": mood_state})
    except Exception as exc:
        log.error("therapy/reminder failed: %s", exc)
        return _err(str(exc))


# ── Screen OCR & Analysis ─────────────────────────────────────────────────────

@router.get("/screen/analyze")
def analyze_screen():
    try:
        screen_result = screen_monitor.analyze_current_screen()

        cv_reading = detector.get_latest()
        mood_tracker.ingest_cv(
            emotion=cv_reading["emotion"],
            mood_score=cv_reading["mood_score"],
        )
        mood_state = mood_tracker.get_state()

        analysis = screen_result.get("analysis") or {}
        reaction = {
            "camera_emotion":   cv_reading.get("emotion", "neutral"),
            "camera_mood_score": cv_reading.get("mood_score", 0.0),
            "compound_mood":    mood_state.get("compound_score", 0.0),
            "trend":            mood_state.get("trend", "stable"),
            "mood_drop_pct":    mood_state.get("mood_drop_pct", 0.0),
            "is_spiraling":     mood_state.get("is_spiraling", False),
        }

        should_intervene = False
        intervention     = None

        if analysis:
            mood_tracker.ingest_nlp(
                sentiment_score=analysis.get("sentiment_score", 0.0),
                label=analysis.get("sentiment_label", "NEUTRAL"),
            )
            mood_state = mood_tracker.get_state()
            try:
                should_intervene = intervention_engine.should_intervene(mood_state, analysis)
                if should_intervene:
                    intervention = intervention_engine.get_intervention(mood_state, analysis)
            except Exception as iv_exc:
                log.warning("Screen intervention failed: %s", iv_exc)

            screen_monitor.record_scan(
                snippet=screen_result.get("screen_text", ""),
                analysis=analysis,
                mood_state=mood_state,
                intervened=should_intervene,
                source="manual-ocr",
            )

            harm_score = analysis.get("harm_score", 0.0)
            flags      = analysis.get("flags", [])
            if flags or harm_score >= 0.45:
                desktop_notifier.send(
                    title="Clarity Screen Insight",
                    message=(
                        f"{', '.join(flags) if flags else 'Potentially harmful content'} | "
                        f"Harm: {harm_score:.0%} | Reaction: {reaction.get('camera_emotion', 'neutral')}"
                    ),
                    tag="screen-risk",
                    cooldown_seconds=45,
                )

        return _ok({
            **screen_result,
            "reaction":   reaction,
            "mood":       mood_state,
            "camera":     cv_reading,
            "intervene":  should_intervene,
            "intervention": intervention,
            "algorithm_evaluation": screen_monitor.get_algorithm_evaluation(),
        })
    except Exception as exc:
        log.error("screen/analyze failed: %s\n%s", exc, traceback.format_exc())
        return _err(str(exc))


# ── Weekly Wellness Report ────────────────────────────────────────────────────

@router.get("/mood/weekly")
def weekly_insights():
    try:
        data    = mood_tracker.get_weekly_insights()
        summary = generate_weekly_summary(data)
        return _ok({**data, "gemini_summary": summary})
    except Exception as exc:
        log.error("mood/weekly failed: %s", exc)
        return _err(str(exc))


# ── Reset Baseline ────────────────────────────────────────────────────────────

@router.post("/mood/reset-baseline")
def reset_baseline():
    try:
        mood_tracker.reset_baseline()
        return _ok({"message": "Baseline reset successfully."})
    except Exception as exc:
        return _err(str(exc))


# ── Camera Emotion Feed ───────────────────────────────────────────────────────

@router.get("/camera/emotion")
def get_camera_emotion():
    try:
        return _ok(detector.get_latest())
    except Exception as exc:
        return _err(str(exc))


# ── Background Monitoring & Activity Insights ─────────────────────────────────

@router.post("/monitoring/start")
def start_monitoring(req: MonitoringStartRequest | None = None):
    try:
        interval = req.interval_sec if req else None
        status = screen_monitor.start_monitoring(interval_sec=interval)
        return _ok({**status, "recent_notifications": desktop_notifier.get_recent()})
    except Exception as exc:
        log.error("monitoring/start failed: %s", exc)
        return _err(str(exc))


@router.post("/monitoring/pause")
def pause_monitoring():
    try:
        status = screen_monitor.pause_monitoring()
        return _ok({**status, "recent_notifications": desktop_notifier.get_recent()})
    except Exception as exc:
        log.error("monitoring/pause failed: %s", exc)
        return _err(str(exc))


@router.post("/monitoring/resume")
def resume_monitoring():
    try:
        status = screen_monitor.resume_monitoring()
        return _ok({**status, "recent_notifications": desktop_notifier.get_recent()})
    except Exception as exc:
        log.error("monitoring/resume failed: %s", exc)
        return _err(str(exc))


@router.post("/monitoring/stop")
def stop_monitoring():
    try:
        status = screen_monitor.stop_monitoring()
        return _ok({**status, "recent_notifications": desktop_notifier.get_recent()})
    except Exception as exc:
        log.error("monitoring/stop failed: %s", exc)
        return _err(str(exc))


@router.post("/monitoring/interval")
def set_monitoring_interval(req: MonitoringStartRequest):
    try:
        status = screen_monitor.set_interval(req.interval_sec or 8)
        return _ok({**status, "recent_notifications": desktop_notifier.get_recent()})
    except Exception as exc:
        log.error("monitoring/interval failed: %s", exc)
        return _err(str(exc))


@router.get("/monitoring/status")
def get_monitoring_status():
    try:
        status = screen_monitor.get_monitoring_status()
        return _ok({**status, "recent_notifications": desktop_notifier.get_recent()})
    except Exception as exc:
        log.error("monitoring/status failed: %s", exc)
        return _err(str(exc))


# ── Algorithm & Consumption Evaluation ────────────────────────────────────────

@router.get("/algorithm/summary")
def get_algorithm_summary():
    try:
        return _ok(screen_monitor.get_algorithm_evaluation())
    except Exception as exc:
        log.error("algorithm/summary failed: %s", exc)
        return _err(str(exc))


# ── NLP & CV Version Management ───────────────────────────────────────────────

@router.get("/engines/versions")
def get_engine_versions():
    try:
        return _ok({
            "nlp": content_analyzer.get_version_info(),
            "cv": detector.get_version_info(),
            "ocr": screen_monitor.get_ocr_engine(),
        })
    except Exception as exc:
        log.error("engines/versions failed: %s", exc)
        return _err(str(exc))


@router.post("/engines/nlp")
def set_nlp_version(req: EngineVersionRequest):
    try:
        return _ok(content_analyzer.set_version(req.version))
    except ValueError as ve:
        return _err(str(ve), status_code=422)
    except Exception as exc:
        log.error("engines/nlp failed: %s", exc)
        return _err(str(exc))


@router.post("/engines/cv")
def set_cv_version(req: EngineVersionRequest):
    try:
        return _ok(detector.set_backend(req.version))
    except ValueError as ve:
        return _err(str(ve), status_code=422)
    except Exception as exc:
        log.error("engines/cv failed: %s", exc)
        return _err(str(exc))


# ── Daily Screen Time / Social Media Break Timer ──────────────────────────────

@router.get("/break-timer/status")
def get_break_timer_status():
    try:
        return _ok(break_timer.get_status())
    except Exception as exc:
        log.error("break-timer/status failed: %s", exc)
        return _err(str(exc))


@router.post("/break-timer/start")
def start_break_timer(req: BreakTimerConfigRequest):
    try:
        data = break_timer.configure(
            user_name=req.user_name,
            limit_minutes=req.limit_minutes,
            goal_label=req.goal_label,
            active=True,
            reset_elapsed=bool(req.reset_elapsed),
        )
        return _ok(data)
    except Exception as exc:
        log.error("break-timer/start failed: %s", exc)
        return _err(str(exc))


@router.post("/break-timer/pause")
def pause_break_timer():
    try:
        return _ok(break_timer.pause())
    except Exception as exc:
        log.error("break-timer/pause failed: %s", exc)
        return _err(str(exc))


@router.post("/break-timer/reset")
def reset_break_timer():
    try:
        return _ok(break_timer.reset())
    except Exception as exc:
        log.error("break-timer/reset failed: %s", exc)
        return _err(str(exc))


@router.post("/break-timer/snooze")
def snooze_break_timer(req: BreakTimerSnoozeRequest):
    try:
        return _ok(break_timer.snooze(extra_minutes=req.extra_minutes or 5.0))
    except Exception as exc:
        log.error("break-timer/snooze failed: %s", exc)
        return _err(str(exc))


@router.post("/break-timer/acknowledge")
def acknowledge_break_timer():
    try:
        return _ok(break_timer.acknowledge())
    except Exception as exc:
        log.error("break-timer/acknowledge failed: %s", exc)
        return _err(str(exc))
