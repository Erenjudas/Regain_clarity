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
