"""
app/api/schemas.py
Pydantic request/response schemas — isolated so tests can import without
pulling in heavy CV/screen/emotion detector dependencies.
"""

from typing import Optional
from pydantic import BaseModel, validator


class ContentRequest(BaseModel):
    text: str

    @validator("text")
    def text_not_empty(cls, v: str) -> str:  # noqa: N805
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v[:8000]   # hard-trim to 8k chars — protects token budget


class MoodIngestionRequest(BaseModel):
    sentiment_score: float
    label: str


class MonitoringStartRequest(BaseModel):
    interval_sec: Optional[int] = 8


class EngineVersionRequest(BaseModel):
    version: str


class BreakTimerConfigRequest(BaseModel):
    user_name: Optional[str] = "Ashar"
    limit_minutes: Optional[float] = 30.0
    goal_label: Optional[str] = "Social Media"
    reset_elapsed: Optional[bool] = False


class BreakTimerSnoozeRequest(BaseModel):
    extra_minutes: Optional[float] = 5.0
