"""
app/utils/desktop_notifier.py
System-wide Windows notifications for Regain Clarity.

Triggered by the backend so alerts appear even when the user is outside
the dashboard (e.g. scrolling Instagram, X, YouTube, TikTok, or news sites).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

try:
    from winotify import Notification, audio
except Exception:
    Notification = None
    audio = None


_FRIENDLY_FLAG_MAP = {
    "Toxic": "hostile or hurtful language",
    "Rage-bait": "outrage-bait designed to provoke anger",
    "Doom content": "heavy doom-and-gloom framing",
    "misinformation": "unverified or misleading claims",
}


def _friendly_reason(flags: list[str], harm_score: float) -> tuple[str, str]:
    """Return (what_detected, why_it_matters) in plain, calming English."""
    matched = []
    for f in flags or []:
        for key, desc in _FRIENDLY_FLAG_MAP.items():
            if key.lower() in f.lower():
                matched.append(desc)
                break

    if matched:
        what = "Detected " + " & ".join(dict.fromkeys(matched))
    elif harm_score >= 0.65:
        what = "High-stress or emotionally draining content detected"
    else:
        what = "Potentially draining content detected on your screen"

    why = "Repeated exposure can raise stress and pull your mood down."
    return what, why


class DesktopNotifier:
    def __init__(self, app_id: str = "Regain Clarity"):
        self.app_id = app_id
        self.last_sent: dict[str, float] = {}
        self._lock = threading.Lock()
        self.history: deque[dict] = deque(maxlen=30)

    def send(
        self,
        title: str,
        message: str,
        tag: str = "general",
        cooldown_seconds: int = 45,
        actions: Optional[list[dict]] = None,
        bypass_cooldown: bool = False,
    ) -> bool:
        """
        Sends a Windows toast notification with cooldown protection and action buttons.
        Returns True if the OS notification was shown.
        """
        now = time.time()
        with self._lock:
            last = self.last_sent.get(tag, 0.0)
            if not bypass_cooldown and (now - last < cooldown_seconds):
                return False
            self.last_sent[tag] = now

        delivered = False
        if Notification is None:
            print(f"[DesktopNotifier] winotify not installed. Skipped: {title} - {message}")
        else:
            try:
                toast = Notification(
                    app_id=self.app_id,
                    title=title,
                    msg=message,
                    duration="long" if tag in ("screen-risk", "spiral-alert") else "short",
                )

                if audio is not None:
                    toast.set_audio(audio.Default, loop=False)

                action_list = actions
                if action_list is None and tag in (
                    "screen-risk",
                    "spiral-alert",
                    "therapy-session",
                    "therapy-reminder",
                    "test",
                ):
                    action_list = [
                        {"label": "Take a Break", "launch": "http://localhost:3000/?action=break"},
                        {"label": "Dismiss", "launch": "http://localhost:3000/?action=dismiss"},
                    ]

                for act in (action_list or [])[:2]:
                    label = act.get("label")
                    launch = act.get("launch")
                    if label and launch:
                        toast.add_actions(label=label, launch=launch)

                toast.show()
                delivered = True
                print(f"[DesktopNotifier] Sent: {title} - {message}")
            except Exception as e:
                print(f"[DesktopNotifier] Error: {e}")

        with self._lock:
            self.history.appendleft({
                "ts": round(now, 1),
                "title": title,
                "message": message,
                "tag": tag,
                "delivered": delivered,
            })

        return delivered

    def send_risk_alert(
        self,
        flags: list[str],
        harm_score: float,
        emotion: str = "neutral",
        explanation: str = "",
        cooldown_seconds: int = 45,
    ) -> bool:
        """Send a beginner-friendly Windows popup explaining what was found & why it matters."""
        what, why = _friendly_reason(flags, harm_score)
        detail = explanation.strip() if explanation else why
        msg = f"{what} (Stress score: {harm_score:.0%}). {detail}"
        if len(msg) > 220:
            msg = msg[:217] + "..."

        return self.send(
            title="Regain Clarity — Mindful Check-In",
            message=msg,
            tag="screen-risk",
            cooldown_seconds=cooldown_seconds,
            actions=[
                {"label": "Take a Break", "launch": "http://localhost:3000/?action=break"},
                {"label": "Dismiss", "launch": "http://localhost:3000/?action=dismiss"},
            ],
        )

    def get_recent(self, limit: int = 10) -> list[dict]:
        with self._lock:
            return list(self.history)[:limit]


desktop_notifier = DesktopNotifier()
