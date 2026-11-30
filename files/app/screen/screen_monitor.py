"""
app/screen/screen_monitor.py
Automatic screen/content monitor & background monitoring service for Regain Clarity.

Captures the visible screen, extracts text with OCR (Tesseract if available,
otherwise RapidOCR ONNX fallback), analyzes it with ContentAnalyzer, updates
MoodTracker, and triggers real Windows desktop notifications when concerning
content is detected.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import mss
import numpy as np
import pytesseract
from PIL import Image

from app.nlp.content_analyzer import content_analyzer

try:
    from rapidocr_onnxruntime import RapidOCR
    _RAPID_OCR_AVAILABLE = True
except Exception:
    RapidOCR = None
    _RAPID_OCR_AVAILABLE = False


def _find_tesseract_exe() -> Optional[str]:
    """Finds Tesseract executable if installed on the system."""
    path_from_env = shutil.which("tesseract")
    if path_from_env:
        return path_from_env

    conda_prefix = os.environ.get("CONDA_PREFIX")
    if conda_prefix:
        conda_tess = Path(conda_prefix) / "Library" / "bin" / "tesseract.exe"
        if conda_tess.exists():
            return str(conda_tess)

    for candidate in (
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ):
        if candidate.exists():
            return str(candidate)

    return None


TESSERACT_EXE = _find_tesseract_exe()
if TESSERACT_EXE:
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_EXE

_rapid_ocr_instance = None
_rapid_ocr_lock = threading.Lock()


def _get_rapid_ocr():
    global _rapid_ocr_instance
    if not _RAPID_OCR_AVAILABLE:
        return None
    if _rapid_ocr_instance is None:
        with _rapid_ocr_lock:
            if _rapid_ocr_instance is None:
                _rapid_ocr_instance = RapidOCR()
    return _rapid_ocr_instance


@dataclass
class ScreenAnalysisCache:
    last_hash: str = ""
    last_text: str = ""
    last_result: dict | None = None
    last_ts: float = 0.0


class ScreenMonitor:
    """
    Local-only screen OCR + background monitoring coordinator.
    Supports Active / Paused / Stopped states and real-time activity metrics.
    """

    def __init__(self):
        self.cache = ScreenAnalysisCache()

        # Background monitoring state
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._status: str = "stopped"  # "active" | "paused" | "stopped"
        self._interval_sec: int = 8

        # Session duration & activity insights
        self._active_started_ts: Optional[float] = None
        self._accumulated_sec: float = 0.0
        self._posts_scanned: int = 0
        self._risk_detections: int = 0
        self._intervention_count: int = 0
        self._mood_changes: int = 0
        self._last_mood_score: Optional[float] = None
        self._last_error: Optional[str] = None
        self._last_scan_ts: Optional[float] = None
        self._recent_scans: deque[dict] = deque(maxlen=15)

    # ── OCR Engine ────────────────────────────────────────────────────────────

    def get_ocr_engine(self) -> str:
        if TESSERACT_EXE:
            return "tesseract"
        if _RAPID_OCR_AVAILABLE:
            return "rapidocr"
        return "unavailable"

    def capture_screen_text(self) -> str:
        """Captures the primary monitor and extracts visible text using OCR."""
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                screenshot = sct.grab(monitor)
                image = Image.frombytes("RGB", screenshot.size, screenshot.rgb)

                if TESSERACT_EXE:
                    text = pytesseract.image_to_string(image, config="--psm 6")
                    return self._clean_text(text)

                ocr = _get_rapid_ocr()
                if ocr is not None:
                    # Downscale slightly if huge for faster CPU OCR while preserving readability
                    max_w = 1440
                    if image.width > max_w:
                        ratio = max_w / image.width
                        image = image.resize(
                            (max_w, int(image.height * ratio)),
                            Image.Resampling.BILINEAR,
                        )
                    result, _ = ocr(np.array(image))
                    if not result:
                        return ""
                    lines = [item[1] for item in result if len(item) >= 2 and item[1]]
                    return self._clean_text("\n".join(lines))

                return "OCR_ERROR: No OCR engine available (install Tesseract-OCR or rapidocr-onnxruntime)."
        except Exception as e:
            return f"OCR_ERROR: {e}"

    def analyze_current_screen(self) -> dict:
        """
        OCRs the screen, deduplicates repeated frames, analyzes readable text,
        and returns a structured insight package.
        """
        text = self.capture_screen_text()

        if text.startswith("OCR_ERROR:"):
            with self._lock:
                self._last_error = text
            return {
                "ok": False,
                "changed": False,
                "screen_text": "",
                "analysis": None,
                "message": text,
                "ocr_engine": self.get_ocr_engine(),
            }

        with self._lock:
            self._last_error = None

        if not text or len(text.strip()) < 15:
            return {
                "ok": True,
                "changed": False,
                "screen_text": "",
                "analysis": None,
                "message": "No readable post text detected on screen.",
                "ocr_engine": self.get_ocr_engine(),
            }

        text_hash = self._hash_text(text)
        changed = text_hash != self.cache.last_hash

        if not changed and self.cache.last_result:
            return {
                "ok": True,
                "changed": False,
                "screen_text": self.cache.last_text[:1500],
                "analysis": self.cache.last_result,
                "message": "Screen content unchanged; using previous analysis.",
                "ocr_engine": self.get_ocr_engine(),
            }

        analysis = content_analyzer.analyze(text)

        self.cache.last_hash = text_hash
        self.cache.last_text = text
        self.cache.last_result = analysis
        self.cache.last_ts = time.time()

        return {
            "ok": True,
            "changed": True,
            "screen_text": text[:1500],
            "analysis": analysis,
            "message": "Visible screen content analyzed successfully.",
            "ocr_engine": self.get_ocr_engine(),
        }

    # ── Background Monitoring Lifecycle ───────────────────────────────────────

    def start_monitoring(self, interval_sec: Optional[int] = None) -> dict:
        """Start (or resume) background screen monitoring."""
        with self._lock:
            if interval_sec is not None:
                self._interval_sec = max(3, min(60, int(interval_sec)))

            if self._status == "active" and self._worker and self._worker.is_alive():
                return self._status_snapshot_locked()

            if self._status == "paused" and self._worker and self._worker.is_alive():
                self._status = "active"
                self._active_started_ts = time.time()
                return self._status_snapshot_locked()

            # Fresh start
            self._stop_event.clear()
            self._status = "active"
            self._active_started_ts = time.time()
            self._last_error = None
            self._worker = threading.Thread(
                target=self._monitor_loop,
                name="clarity-bg-monitor",
                daemon=True,
            )
            self._worker.start()
            return self._status_snapshot_locked()

    def pause_monitoring(self) -> dict:
        """Pause background monitoring without resetting session stats."""
        with self._lock:
            if self._status == "active":
                if self._active_started_ts is not None:
                    self._accumulated_sec += time.time() - self._active_started_ts
                    self._active_started_ts = None
                self._status = "paused"
            return self._status_snapshot_locked()

    def resume_monitoring(self) -> dict:
        """Resume from paused state."""
        return self.start_monitoring()

    def stop_monitoring(self) -> dict:
        """Immediately stop screen scanning, analysis triggers, and alerts."""
        with self._lock:
            if self._status == "active" and self._active_started_ts is not None:
                self._accumulated_sec += time.time() - self._active_started_ts
            self._active_started_ts = None
            self._status = "stopped"
            self._stop_event.set()
            return self._status_snapshot_locked()

    def set_interval(self, interval_sec: int) -> dict:
        with self._lock:
            self._interval_sec = max(3, min(60, int(interval_sec)))
            return self._status_snapshot_locked()

    def record_scan(
        self,
        snippet: str,
        analysis: dict,
        mood_state: Optional[dict] = None,
        intervened: bool = False,
        source: str = "screen",
    ):
        """Record a completed content/screen scan in activity insights."""
        if not analysis:
            return
        harm = float(analysis.get("harm_score", 0.0))
        flags = list(analysis.get("flags", []))
        is_risk = bool(flags) or harm >= 0.45
        risk_level = "high" if harm >= 0.65 else ("moderate" if is_risk else "safe")

        mood_score = None
        emotion = "neutral"
        if mood_state:
            mood_score = float(mood_state.get("compound_score", 0.0))
            emotion = str(mood_state.get("dominant_emotion", "neutral"))

        with self._lock:
            self._posts_scanned += 1
            self._last_scan_ts = time.time()
            if is_risk:
                self._risk_detections += 1
            if intervened:
                self._intervention_count += 1
            if mood_score is not None:
                if self._last_mood_score is not None and abs(mood_score - self._last_mood_score) >= 0.15:
                    self._mood_changes += 1
                self._last_mood_score = mood_score

            clean_snip = " ".join((snippet or "").split())[:140]
            self._recent_scans.appendleft({
                "ts": round(self._last_scan_ts, 1),
                "source": source,
                "snippet": clean_snip or "Screen frame analyzed",
                "harm_score": round(harm, 3),
                "flags": flags,
                "risk_level": risk_level,
                "mood_score": round(mood_score, 3) if mood_score is not None else None,
                "emotion": emotion,
                "intervened": intervened,
            })

    def get_monitoring_status(self) -> dict:
        with self._lock:
            return self._status_snapshot_locked()

    def _status_snapshot_locked(self) -> dict:
        duration = self._accumulated_sec
        if self._status == "active" and self._active_started_ts is not None:
            duration += time.time() - self._active_started_ts

        return {
            "status": self._status,
            "interval_sec": self._interval_sec,
            "active_duration_sec": int(duration),
            "posts_scanned": self._posts_scanned,
            "risk_detections": self._risk_detections,
            "intervention_count": self._intervention_count,
            "mood_changes": self._mood_changes,
            "last_scan_ts": self._last_scan_ts,
            "last_error": self._last_error,
            "ocr_engine": self.get_ocr_engine(),
            "recent_scans": list(self._recent_scans),
        }

    def _monitor_loop(self):
        """Background worker that scans screen while status == 'active'."""
        # Lazy imports to avoid circular imports at module load time
        from app.mood.tracker import mood_tracker
        from app.rag.intervention_engine import intervention_engine
        from app.utils.desktop_notifier import desktop_notifier

        while not self._stop_event.is_set():
            with self._lock:
                status = self._status
                interval = self._interval_sec

            if status == "stopped":
                break

            if status == "active":
                try:
                    screen_res = self.analyze_current_screen()

                    # Immediately abort if stopped while OCR was running
                    if self._stop_event.is_set() or self._status != "active":
                        break

                    analysis = screen_res.get("analysis")
                    if screen_res.get("ok") and analysis and screen_res.get("changed"):
                        mood_tracker.ingest_nlp(
                            sentiment_score=analysis.get("sentiment_score", 0.0),
                            label=analysis.get("sentiment_label", "NEUTRAL"),
                        )
                        mood_state = mood_tracker.get_state()

                        should_intervene = False
                        intervention = None
                        try:
                            should_intervene = intervention_engine.should_intervene(mood_state, analysis)
                            if should_intervene:
                                intervention = intervention_engine.get_intervention(mood_state, analysis)
                        except Exception as iv_err:
                            print(f"[ScreenMonitor] Intervention check failed: {iv_err}")

                        # Double check not stopped before firing alerts or recording
                        if self._stop_event.is_set() or self._status != "active":
                            break

                        self.record_scan(
                            snippet=screen_res.get("screen_text", ""),
                            analysis=analysis,
                            mood_state=mood_state,
                            intervened=should_intervene,
                            source="background-ocr",
                        )

                        harm_score = float(analysis.get("harm_score", 0.0))
                        flags = analysis.get("flags", [])
                        if flags or harm_score >= 0.45 or should_intervene:
                            explanation = ""
                            if intervention and intervention.get("content_explanation"):
                                explanation = intervention["content_explanation"]
                            desktop_notifier.send_risk_alert(
                                flags=flags,
                                harm_score=harm_score,
                                emotion=mood_state.get("dominant_emotion", "neutral"),
                                explanation=explanation,
                                cooldown_seconds=45,
                            )
                except Exception as exc:
                    with self._lock:
                        self._last_error = str(exc)
                    print(f"[ScreenMonitor] Loop error: {exc}")

            # Wait in small slices or via stop_event.wait so stop() is instant
            self._stop_event.wait(timeout=interval if status == "active" else 1.0)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _hash_text(self, text: str) -> str:
        normalized = " ".join(text.lower().split())
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def _clean_text(self, text: str) -> str:
        lines = []
        for line in text.splitlines():
            line = " ".join(line.strip().split())
            if not line or len(line) < 3:
                continue
            lines.append(line)
        return "\n".join(lines)


screen_monitor = ScreenMonitor()
