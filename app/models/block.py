from enum import Enum
from typing import Optional
from uuid import uuid4
from pydantic import BaseModel, Field, model_validator


class CognitiveMode(str, Enum):
    SPRINT = "sprint"           # 快速衝刺 (25+5)
    FLOW = "flow"               # 標準心流 (55+5)
    DEEP = "deep"               # 深度專案 (80+10)
    LOW_SWITCH = "low_switch"   # 低切換營運 (59+1)
    ALARM = "alarm"             # 鬧鐘提醒 (預設 5 分鐘，無工作/休息拆分)
    CUSTOM = "custom"           # 自訂區塊


class BlockStatus(str, Enum):
    PENDING = "pending"
    WORKING = "working"
    BREAKING = "breaking"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class ResolvedTiming(BaseModel):
    uses_global_break: bool
    effective_work_minutes: int
    effective_break_minutes: int
    break_start_minute: int
    end_minute: int
    is_alarm: bool = False


class TimeBlockBase(BaseModel):
    """Shared block definition used by both templates and daily schedules."""
    title: str = Field(..., min_length=1, max_length=80)
    mode: CognitiveMode = CognitiveMode.FLOW
    color: str = Field(default="#3B82F6", pattern=r"^#[0-9A-Fa-f]{6}$")

    start_minute: int = Field(..., ge=0, le=1439)
    duration_minutes: int = Field(..., ge=1, le=240)

    # None = inherit SystemSettings.default_break_minutes
    # int  = per-block override (ignored for ALARM mode which always has 0 break)
    break_override_minutes: Optional[int] = Field(default=None, ge=0, le=60)
    notes: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def validate_bounds(self) -> "TimeBlockBase":
        if self.start_minute + self.duration_minutes > 1440:
            raise ValueError("區塊結束時間不可超過當日 24:00 (1440 分鐘)")
        if self.mode == CognitiveMode.ALARM:
            self.break_override_minutes = 0
        elif (
            self.break_override_minutes is not None
            and self.break_override_minutes > self.duration_minutes
        ):
            raise ValueError("獨立覆寫的休息時間不可大於總區塊時長")
        return self

    def resolve_timing(self, default_break_minutes: int) -> ResolvedTiming:
        end_minute = self.start_minute + self.duration_minutes
        if self.mode == CognitiveMode.ALARM:
            return ResolvedTiming(
                uses_global_break=False,
                effective_work_minutes=self.duration_minutes,
                effective_break_minutes=0,
                break_start_minute=end_minute,
                end_minute=end_minute,
                is_alarm=True,
            )

        raw_break = (
            self.break_override_minutes
            if self.break_override_minutes is not None
            else default_break_minutes
        )
        effective_break = min(raw_break, self.duration_minutes)
        effective_work = self.duration_minutes - effective_break
        break_start_minute = self.start_minute + effective_work

        return ResolvedTiming(
            uses_global_break=self.break_override_minutes is None,
            effective_work_minutes=effective_work,
            effective_break_minutes=effective_break,
            break_start_minute=break_start_minute,
            end_minute=end_minute,
            is_alarm=False,
        )


class TimeBlock(TimeBlockBase):
    """Concrete scheduled block instance on a specific date."""
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    status: BlockStatus = BlockStatus.PENDING


class TimeBlockView(TimeBlock):
    """API response view enriched with resolved timing."""
    resolved: ResolvedTiming


class BlockPreset(BaseModel):
    """Minimal draggable preset block for the sidebar."""
    id: str
    mode: CognitiveMode
    name: str
    short_label: str
    duration_minutes: int
    break_override_minutes: Optional[int]
    color: str
    summary: str
