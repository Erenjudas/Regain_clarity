"""
app/utils/break_timer.py
Daily screen time / social media limit tracker & break reminder for Regain Clarity.

Allows the user to set a personal goal such as:
  "I will stop using social media after X minutes"
and triggers both a Windows desktop toast notification and a frontend popup
when the daily limit is reached (e.g., "Ashar, you have done your daily screen time,
now it's time to take a break!").
"""

from __future__ import annotations

import threading
import time
from typing import Optional

from app.utils.desktop_notifier import desktop_notifier


class BreakTimer:
    """Thread-safe daily screen-time / social-media break timer."""

    def __init__(self):
        self._lock = threading.Lock()
        self._user_name: str = "Ashar"
        self._goal_label: str = "Social Media"
        self._limit_minutes: float = 30.0
        self._active: bool = False
        self._started_ts: Optional[float] = None
        self._accumulated_sec: float = 0.0
        self._triggered: bool = False
        self._acknowledged: bool = False
        self._triggered_at: Optional[float] = None
        self._stop_event = threading.Event()
        self._watcher: Optional[threading.Thread] = None

    def configure(
        self,
        user_name: Optional[str] = None,
        limit_minutes: Optional[float] = None,
        goal_label: Optional[str] = None,
        active: Optional[bool] = None,
        reset_elapsed: bool = False,
    ) -> dict:
        with self._lock:
            if user_name is not None and user_name.strip():
                self._user_name = user_name.strip()[:40]
            if goal_label is not None and goal_label.strip():
                self._goal_label = goal_label.strip()[:50]
            if limit_minutes is not None:
                self._limit_minutes = max(0.01, min(720.0, float(limit_minutes)))

            if reset_elapsed:
                self._accumulated_sec = 0.0
                self._started_ts = time.time() if self._active else None
                self._triggered = False
                self._acknowledged = False
                self._triggered_at = None

            if active is True and not self._active:
                self._active = True
                self._started_ts = time.time()
                self._ensure_watcher_locked()
            elif active is False and self._active:
                if self._started_ts is not None:
                    self._accumulated_sec += time.time() - self._started_ts
                    self._started_ts = None
                self._active = False

            # Re-evaluate trigger if limit changed
            elapsed = self._elapsed_sec_locked()
            if elapsed < self._limit_minutes * 60.0:
                self._triggered = False
                self._acknowledged = False

            return self._snapshot_locked()

    def start(
        self,
        user_name: Optional[str] = None,
        limit_minutes: Optional[float] = None,
        goal_label: Optional[str] = None,
    ) -> dict:
        return self.configure(
            user_name=user_name,
            limit_minutes=limit_minutes,
            goal_label=goal_label,
            active=True,
            reset_elapsed=False,
        )

    def pause(self) -> dict:
        return self.configure(active=False)

    def reset(self) -> dict:
        with self._lock:
            self._active = False
            self._started_ts = None
            self._accumulated_sec = 0.0
            self._triggered = False
            self._acknowledged = False
            self._triggered_at = None
            return self._snapshot_locked()

    def acknowledge(self) -> dict:
        with self._lock:
            self._acknowledged = True
            return self._snapshot_locked()

    def snooze(self, extra_minutes: float = 5.0) -> dict:
        with self._lock:
            extra = max(1.0, min(120.0, float(extra_minutes)))
            elapsed_min = self._elapsed_sec_locked() / 60.0
            self._limit_minutes = round(max(self._limit_minutes, elapsed_min) + extra, 2)
            self._triggered = False
            self._acknowledged = False
            self._triggered_at = None
            if not self._active:
                self._active = True
                self._started_ts = time.time()
                self._ensure_watcher_locked()
            return self._snapshot_locked()

    def get_status(self) -> dict:
        with self._lock:
            self._check_trigger_locked()
            return self._snapshot_locked()

    # ── Internal ──────────────────────────────────────────────────────────────

    def _elapsed_sec_locked(self) -> float:
        total = self._accumulated_sec
        if self._active and self._started_ts is not None:
            total += max(0.0, time.time() - self._started_ts)
        return total

    def _check_trigger_locked(self) -> bool:
        limit_sec = self._limit_minutes * 60.0
        elapsed = self._elapsed_sec_locked()
        if self._active and not self._triggered and elapsed >= limit_sec:
            self._triggered = True
            self._acknowledged = False
            self._triggered_at = time.time()
            msg = self._build_message_locked()
            # Fire OS notification asynchronously / non-blocking inside try
            threading.Thread(
                target=self._send_os_alert,
                args=(self._user_name, msg),
                daemon=True,
            ).start()
            return True
        return False

    def _send_os_alert(self, user_name: str, msg: str):
        try:
            desktop_notifier.send(
                title=f"Regain Clarity — Time for a Break, {user_name}!",
                message=msg,
                tag="daily-limit",
                cooldown_seconds=5,
                bypass_cooldown=True,
                actions=[
                    {"label": "Take a Break", "launch": "http://localhost:3000/?action=break"},
                    {"label": "Dismiss", "launch": "http://localhost:3000/?action=dismiss"},
                ],
            )
        except Exception as exc:
            print(f"[BreakTimer] OS notification error: {exc}")

    def _build_message_locked(self) -> str:
        mins_val = self._limit_minutes
        mins_str = str(int(mins_val)) if float(mins_val).is_integer() else f"{mins_val:g}"
        return (
            f"{self._user_name}, you have done your daily screen time "
            f"({mins_str} min on {self._goal_label}) — now it's time to break!"
        )

    def _snapshot_locked(self) -> dict:
        elapsed = self._elapsed_sec_locked()
        limit_sec = self._limit_minutes * 60.0
        remaining = max(0.0, limit_sec - elapsed)
        pct = min(100.0, (elapsed / max(limit_sec, 1.0)) * 100.0)
        return {
            "user_name": self._user_name,
            "goal_label": self._goal_label,
            "limit_minutes": self._limit_minutes,
            "limit_sec": int(round(limit_sec)),
            "elapsed_sec": int(elapsed),
            "remaining_sec": int(remaining),
            "progress_pct": round(pct, 1),
            "active": self._active,
            "triggered": self._triggered,
            "acknowledged": self._acknowledged,
            "triggered_at": self._triggered_at,
            "popup_title": f"Time for a Break, {self._user_name}!",
            "popup_message": self._build_message_locked(),
        }

    def _ensure_watcher_locked(self):
        if self._watcher is not None and self._watcher.is_alive():
            return
        self._stop_event.clear()
        self._watcher = threading.Thread(
            target=self._watch_loop,
            name="clarity-break-timer",
            daemon=True,
        )
        self._watcher.start()

    def _watch_loop(self):
        while not self._stop_event.is_set():
            with self._lock:
                if self._active:
                    self._check_trigger_locked()
                active = self._active
            self._stop_event.wait(timeout=1.0 if active else 2.5)


break_timer = BreakTimer()
