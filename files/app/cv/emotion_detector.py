"""
app/cv/emotion_detector.py
Real-time facial emotion detection using DeepFace.
Optimized for RTX 4050 — uses OpenCV backend for speed.
"""

import cv2
import numpy as np
import threading
import time
from deepface import DeepFace
from config import EMOTION_CV_BACKEND, DEVICE


# Emotion → mood score mapping  (-1.0 = very negative, +1.0 = very positive)
EMOTION_SCORES = {
    "happy": 1.0,
    "surprise": 0.3,
    "neutral": 0.0,
    "sad": -0.6,
    "fear": -0.8,
    "disgust": -0.7,
    "angry": -0.9,
}


class EmotionDetector:
    """
    Continuously reads from webcam and emits emotion + mood score.
    Runs in a background thread so it never blocks the main app.
    """

    def __init__(self, camera_index: int = 0, sample_interval: float = 5.0):
        self.camera_index = camera_index
        self.sample_interval = sample_interval
        self._latest = {
            "emotion": "neutral",
            "scores": {},
            "mood_score": 0.0,
            "ts": 0.0,
        }
        self._lock = threading.Lock()
        self._running = False
        self._thread = None

    # ── Public API ────────────────────────────────────────────────────────────

    def start(self):
        """Spawn background detection thread."""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

        print(
            "[EmotionDetector] Started — sampling every "
            f"{self.sample_interval}s on {DEVICE.upper()}"
        )

    def stop(self):
        self._running = False

    def get_latest(self) -> dict:
        with self._lock:
            return dict(self._latest)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _loop(self):
        cap = cv2.VideoCapture(self.camera_index)

        if not cap.isOpened():
            print("[EmotionDetector] ⚠ Could not open camera — using mock data")
            self._mock_loop()
            return

        while self._running:
            ret, frame = cap.read()

            if not ret:
                time.sleep(0.1)
                continue

            result = self._analyze(frame)

            with self._lock:
                self._latest = result

            time.sleep(self.sample_interval)

        cap.release()

    def _analyze(self, frame: np.ndarray) -> dict:
        try:
            analysis = DeepFace.analyze(
                img_path=frame,
                actions=["emotion"],
                detector_backend=EMOTION_CV_BACKEND,
                enforce_detection=False,
                silent=True,
            )

            if isinstance(analysis, list):
                analysis = analysis[0]

            dominant = str(analysis.get("dominant_emotion", "neutral"))
            scores = analysis.get("emotion", {})
            mood = EMOTION_SCORES.get(dominant, 0.0)

            return {
                "emotion": dominant,
                "scores": {str(k): float(v) for k, v in scores.items()},
                "mood_score": float(mood),
                "ts": float(time.time()),
            }

        except Exception as e:
            print(f"[EmotionDetector] Analysis error: {e}")
            return {
                "emotion": "neutral",
                "scores": {},
                "mood_score": 0.0,
                "ts": float(time.time()),
            }

    def _mock_loop(self):
        """Fallback when no camera — cycles through emotions for demo."""
        import random

        emotions = list(EMOTION_SCORES.keys())

        while self._running:
            emotion = random.choice(emotions)

            with self._lock:
                self._latest = {
                    "emotion": str(emotion),
                    "scores": {str(e): float(10.0) for e in emotions},
                    "mood_score": float(EMOTION_SCORES[emotion]),
                    "ts": float(time.time()),
                }

            time.sleep(self.sample_interval)


# ── Standalone test ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    detector = EmotionDetector(sample_interval=3.0)
    detector.start()

    for _ in range(5):
        time.sleep(3.5)
        print(detector.get_latest())

    detector.stop()