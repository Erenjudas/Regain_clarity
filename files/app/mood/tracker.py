"""
app/mood/tracker.py
Maintains a rolling time-series of mood scores (CV + NLP fused).
Detects spirals, mood drops, and trend direction.
"""

import time
import threading
from collections import deque
from config import MOOD_WINDOW_SECONDS, SPIRAL_THRESHOLD, ANXIETY_SPIKE_THRESHOLD


class MoodTracker:
    """
    Fuses facial emotion scores (CV) with text sentiment (NLP)
    into a unified rolling mood timeline.
    """

    def __init__(self, window_seconds: float = MOOD_WINDOW_SECONDS):
        self.window = window_seconds
        self._lock  = threading.Lock()
        # Each entry: {"ts": float, "score": float, "source": "cv"|"nlp", "label": str}
        self._history: deque = deque(maxlen=500)
        self._baseline: float | None = None
        self._baseline_samples: list = []

    # ── Ingest ────────────────────────────────────────────────────────────────

    def ingest_cv(self, emotion: str, mood_score: float):
        """Call this every time EmotionDetector produces a new reading."""
        self._add(mood_score, source="cv", label=emotion)

    def ingest_nlp(self, sentiment_score: float, label: str):
        """Call this every time ContentAnalyzer produces a sentiment score."""
        self._add(sentiment_score, source="nlp", label=label)

    # ── State ─────────────────────────────────────────────────────────────────

    def get_state(self) -> dict:
        """
        Returns a snapshot of the current mood state.
        Called by the API and Intervention Engine.
        """
        with self._lock:
            now    = time.time()
            window = [e for e in self._history if now - e["ts"] <= self.window]

            if not window:
                return self._empty_state()

            scores   = [e["score"] for e in window]
            compound = sum(scores) / len(scores)   # rolling average

            # Dominant emotion in the window (most recent CV reading)
            cv_entries  = [e for e in window if e["source"] == "cv"]
            dominant_em = cv_entries[-1]["label"] if cv_entries else "neutral"

            # Mood drop vs baseline
            mood_drop = 0.0
            if self._baseline is not None:
                drop      = self._baseline - compound
                mood_drop = max(drop / max(abs(self._baseline), 0.01), 0.0)

            # Trend — compare first vs second half of window
            mid      = len(scores) // 2
            first    = sum(scores[:mid]) / max(mid, 1)
            second   = sum(scores[mid:]) / max(len(scores) - mid, 1)
            trend    = "declining" if second < first - 0.1 else \
                       "improving" if second > first + 0.1 else "stable"

            is_spiral = compound < SPIRAL_THRESHOLD or mood_drop > ANXIETY_SPIKE_THRESHOLD

            return {
                "compound_score":    round(compound, 3),
                "dominant_emotion":  dominant_em,
                "mood_drop_pct":     round(mood_drop, 3),
                "trend":             trend,
                "is_spiraling":      is_spiral,
                "window_entries":    len(window),
                "baseline":          round(self._baseline, 3) if self._baseline else None,
                "history_scores":    [round(s, 3) for s in scores[-30:]],   # last 30 for chart
                "history_ts":        [round(e["ts"], 1) for e in window[-30:]],
            }

    def get_weekly_insights(self) -> dict:
        """Aggregate stats across entire history (for weekly report card)."""
        with self._lock:
            if not self._history:
                return {}

            all_scores = [e["score"] for e in self._history]
            cv_scores  = [e["score"] for e in self._history if e["source"] == "cv"]
            nlp_scores = [e["score"] for e in self._history if e["source"] == "nlp"]

            avg       = sum(all_scores) / len(all_scores)
            worst_day = min(all_scores)
            best_day  = max(all_scores)

            return {
                "average_mood":   round(avg, 3),
                "worst_reading":  round(worst_day, 3),
                "best_reading":   round(best_day, 3),
                "total_readings": len(all_scores),
                "cv_avg":         round(sum(cv_scores)/max(len(cv_scores),1), 3),
                "nlp_avg":        round(sum(nlp_scores)/max(len(nlp_scores),1), 3),
            }

    def reset_baseline(self):
        """Reset the baseline to current compound score (after intervention)."""
        with self._lock:
            self._baseline = None
            self._baseline_samples = []

    # ── Internal ──────────────────────────────────────────────────────────────

    def _add(self, score: float, source: str, label: str):
        with self._lock:
            entry = {"ts": time.time(), "score": score, "source": source, "label": label}
            self._history.append(entry)

            # Build baseline from first 6 readings (first ~30 seconds)
            if self._baseline is None:
                self._baseline_samples.append(score)
                if len(self._baseline_samples) >= 6:
                    self._baseline = sum(self._baseline_samples) / len(self._baseline_samples)
                    print(f"[MoodTracker] Baseline set: {self._baseline:.3f}")

    def _empty_state(self) -> dict:
        return {
            "compound_score": 0.0, "dominant_emotion": "neutral",
            "mood_drop_pct": 0.0, "trend": "stable",
            "is_spiraling": False, "window_entries": 0,
            "baseline": None, "history_scores": [], "history_ts": [],
        }


# ── Singleton ─────────────────────────────────────────────────────────────────
mood_tracker = MoodTracker()
