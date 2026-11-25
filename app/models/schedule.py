from datetime import datetime
from typing import List, Literal, Optional
from uuid import uuid4
from pydantic import BaseModel, Field, model_validator

from .block import TimeBlock, TimeBlockBase, TimeBlockView


class DailySchedule(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    applied_template_id: Optional[str] = None
    is_paused_today: bool = False
    blocks: List[TimeBlock] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=datetime.now)

    @model_validator(mode="after")
    def validate_no_overlap(self) -> "DailySchedule":
        sorted_blocks = sorted(self.blocks, key=lambda b: b.start_minute)
        for prev, curr in zip(sorted_blocks, sorted_blocks[1:]):
            if prev.start_minute + prev.duration_minutes > curr.start_minute:
                raise ValueError(
                    f"時間區塊重疊：'{prev.title}' 與 '{curr.title}'"
                )
        self.blocks = sorted_blocks
        return self


class DailyScheduleView(BaseModel):
    date: str
    applied_template_id: Optional[str] = None
    is_paused_today: bool = False
    blocks: List[TimeBlockView] = Field(default_factory=list)
    updated_at: datetime


class ScheduleTemplate(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)
    tags: List[str] = Field(default_factory=list)
    blocks: List[TimeBlockBase] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    @model_validator(mode="after")
    def validate_no_overlap(self) -> "ScheduleTemplate":
        sorted_blocks = sorted(self.blocks, key=lambda b: b.start_minute)
        for prev, curr in zip(sorted_blocks, sorted_blocks[1:]):
            if prev.start_minute + prev.duration_minutes > curr.start_minute:
                raise ValueError(
                    f"模板區塊重疊：'{prev.title}' 與 '{curr.title}'"
                )
        self.blocks = sorted_blocks
        return self


class CreateTemplateFromScheduleRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)
    tags: List[str] = Field(default_factory=list)
    source_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


class ApplyTemplateRequest(BaseModel):
    target_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    replace_existing: bool = True


class ManualBreakRequest(BaseModel):
    duration_minutes: Optional[int] = Field(default=None, ge=1, le=30)
    notes: Optional[str] = Field(default=None, max_length=120)


class RuntimeStatus(BaseModel):
    now: datetime
    date: str
    phase: Literal["idle", "working", "breaking", "alarm", "manual_break", "paused"]
    is_paused_today: bool
    active_block: Optional[TimeBlockView] = None
    next_block: Optional[TimeBlockView] = None
    remaining_seconds: int = 0
    total_phase_seconds: int = 0
    message: Optional[str] = None
