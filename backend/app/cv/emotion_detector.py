"""
app/cv/emotion_detector.py
Real-time facial emotion detection using DeepFace across selectable CV backends:
  • opencv     (CV v1): Fastest OpenCV Haar/DNN face detector
  • ssd        (CV v2): OpenCV Caffe SSD ResNet face detector (balanced)
  • mtcnn      (CV v3): Multi-task Cascaded CNN (higher precision on angles)
  • retinaface (CV v4): High-accuracy RetinaFace detector (GPU recommended)
"""

from __future__ import annotations

try:
    import cv2
except ImportError:
    cv2 = None

import numpy as np
import threading
import time

try:
    from deepface import DeepFace
except ImportError:
    DeepFace = None
from config import EMOTION_CV_BACKEND, DEVICE


CV_VERSIONS = {
    "opencv": {
        "id": "opencv",
        "name": "CV v1 — OpenCV Haar/DNN + DeepFace",
        "description": "Fastest low-latency face detection; ideal for continuous CPU/laptop monitoring.",
        "speed": "Very Fast",
    },
    "ssd": {
        "id": "ssd",
        "name": "CV v2 — OpenCV SSD + DeepFace",
        "description": "Balanced single-shot detector with stronger robustness to lighting changes.",
        "speed": "Fast",
    },
    "mtcnn": {
        "id": "mtcnn",
        "name": "CV v3 — MTCNN + DeepFace",
        "description": "Cascaded landmark detector handling tilted faces and partial framing.",
        "speed": "Moderate",
    },
    "retinaface": {
        "id": "retinaface",
        "name": "CV v4 — RetinaFace + DeepFace",
        "description": "Highest facial localization accuracy; best when running on CUDA GPU.",
        "speed": "Heavy (GPU)",
    },
}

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

    def __init__(self, camera_index: int = 0, sample_interval: float = 1.5, backend: str = EMOTION_CV_BACKEND):
        self.camera_index = camera_index
        self.sample_interval = sample_interval
        self.backend = backend if backend in CV_VERSIONS else "opencv"
        self._camera_available = False
        self._smoothed_mood: float = 0.0
        self._face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml"
        )
        self._smile_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_smile.xml"
        )
        self._latest = {
            "emotion": "neutral",
            "scores": {},
            "mood_score": 0.0,
            "smile_detected": False,
            "ts": 0.0,
            "cv_backend": self.backend,
            "camera_available": False,
        }
        self._lock = threading.Lock()
        self._running = False
        self._thread = None

    def set_backend(self, backend: str) -> dict:
        if backend not in CV_VERSIONS:
            raise ValueError(f"Unsupported CV backend '{backend}'. Choose from: {list(CV_VERSIONS.keys())}")
        with self._lock:
            self.backend = backend
            self._latest["cv_backend"] = backend
        return self.get_version_info()

    def get_version_info(self) -> dict:
        with self._lock:
            active = self.backend
            cam_ok = self._camera_available
        return {
            "active": active,
            "camera_available": cam_ok,
            "details": CV_VERSIONS[active],
            "available": list(CV_VERSIONS.values()),
        }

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
            f"{self.sample_interval}s on {DEVICE.upper()} ({self.backend})"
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
            with self._lock:
                self._camera_available = False
            self._mock_loop()
            return

        # Minimize internal OpenCV frame buffer so emotion changes react immediately
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        with self._lock:
            self._camera_available = True

        while self._running:
            # Flush stale buffered frames before grabbing the live frame
            for _ in range(3):
                cap.grab()
            ret, frame = cap.read()

            if not ret:
                time.sleep(0.1)
                continue

            result = self._analyze(frame)

            with self._lock:
                self._latest = result

            time.sleep(self.sample_interval)

        cap.release()

    def _normalize_lighting(self, frame: np.ndarray) -> np.ndarray:
        """Apply gentle CLAHE luminance equalization to reduce eyeglass glare/shadow bias."""
        try:
            lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            cl = clahe.apply(l_ch)
            return cv2.cvtColor(cv2.merge((cl, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
        except Exception:
            return frame

    def _detect_lower_face_smile(self, gray: np.ndarray) -> bool:
        """
        Detects a smile in the lower 45% of the face ROI (mouth area),
        where eyeglasses do not interfere with detection.
        """
        if self._face_cascade.empty() or self._smile_cascade.empty():
            return False
        faces = self._face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(60, 60))
        if len(faces) == 0:
            return False
        # Pick largest face
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        mouth_y = y + int(h * 0.55)
        mouth_roi = gray[mouth_y:y + h, x:x + w]
        if mouth_roi.size == 0:
            return False
        smiles = self._smile_cascade.detectMultiScale(
            mouth_roi,
            scaleFactor=1.35,
            minNeighbors=10,
            minSize=(max(18, int(w * 0.22)), max(10, int(h * 0.10))),
        )
        return len(smiles) > 0

    def _calibrate_emotion(self, scores: dict, raw_dominant: str, smile_detected: bool) -> tuple[str, float]:
        """
        Calibrates DeepFace FER scores against eyeglass upper-face shadow bias
        and lower-face smile detection.
        """
        clean_scores = {str(k): float(v) for k, v in (scores or {}).items()}
        happy_pct = clean_scores.get("happy", 0.0)
        sad_pct = clean_scores.get("sad", 0.0)
        angry_pct = clean_scores.get("angry", 0.0)
        neutral_pct = clean_scores.get("neutral", 0.0)

        dominant = raw_dominant
        if smile_detected and (happy_pct >= 5.0 or dominant in ("neutral", "sad", "angry")):
            # Lower-face mouth smile overrides upper-face glasses/brow false negatives
            dominant = "happy"
            clean_scores["happy"] = max(happy_pct, 80.0)
        elif happy_pct >= 15.0 and dominant in ("angry", "sad", "neutral"):
            # Even modest happy probability while wearing glasses indicates a relaxed/smiling expression
            dominant = "happy"
            clean_scores["happy"] = max(happy_pct, 65.0)
        elif dominant in ("sad", "angry") and clean_scores.get(dominant, 0.0) < 78.0 and (neutral_pct + happy_pct) >= 15.0:
            # Avoid false sad/angry alerts from resting face + eyeglass frames
            dominant = "neutral"

        total = sum(clean_scores.values()) or 1.0
        weighted_mood = sum((val / total) * EMOTION_SCORES.get(emo, 0.0) for emo, val in clean_scores.items())
        if smile_detected:
            weighted_mood = max(weighted_mood, 0.72)
        if dominant == "happy":
            weighted_mood = max(weighted_mood, 0.65)

        # Fast EMA smoothing so expression changes show up cleanly within ~1.5-3s
        self._smoothed_mood = 0.70 * weighted_mood + 0.30 * self._smoothed_mood
        return dominant, round(float(max(-1.0, min(1.0, self._smoothed_mood))), 3)

    def _analyze(self, frame: np.ndarray) -> dict:
        with self._lock:
            backend = self.backend
        try:
            norm_frame = self._normalize_lighting(frame)
            gray = cv2.cvtColor(norm_frame, cv2.COLOR_BGR2GRAY)
            smile_detected = self._detect_lower_face_smile(gray)

            analysis = DeepFace.analyze(
                img_path=norm_frame,
                actions=["emotion"],
                detector_backend=backend,
                enforce_detection=False,
                silent=True,
            )

            if isinstance(analysis, list):
                analysis = analysis[0]

            raw_dominant = str(analysis.get("dominant_emotion", "neutral"))
            scores = analysis.get("emotion", {})
            dominant, mood = self._calibrate_emotion(scores, raw_dominant, smile_detected)

            return {
                "emotion": dominant,
                "scores": {str(k): round(float(v), 2) for k, v in scores.items()},
                "mood_score": float(mood),
                "smile_detected": smile_detected,
                "ts": float(time.time()),
                "cv_backend": backend,
                "camera_available": True,
            }

        except Exception as e:
            print(f"[EmotionDetector] Analysis error ({backend}): {e}")
            return {
                "emotion": "neutral",
                "scores": {},
                "mood_score": 0.0,
                "smile_detected": False,
                "ts": float(time.time()),
                "cv_backend": backend,
                "camera_available": self._camera_available,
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
                    "cv_backend": self.backend,
                    "camera_available": False,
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