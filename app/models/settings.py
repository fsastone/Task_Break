from typing import Literal
from pydantic import BaseModel, Field


class OverlayConfig(BaseModel):
    enabled: bool = True
    opacity: float = Field(default=0.90, ge=0.3, le=1.0)
    fullscreen: bool = True
    allow_early_dismiss: bool = True
    auto_close_on_finish: bool = True


class SystemSettings(BaseModel):
    default_break_minutes: int = Field(default=5, ge=0, le=30)
    timeline_step_minutes: Literal[1, 5, 15] = 5
    day_start_hour: int = Field(default=8, ge=0, le=12)
    day_end_hour: int = Field(default=20, ge=18, le=24)

    # Mini timer window preset size: sm (280x150), md (340x190), lg (420x230)
    mini_window_size: Literal["sm", "md", "lg"] = "md"

    windows_toast_enabled: bool = True
    sound_enabled: bool = True
    overlay: OverlayConfig = Field(default_factory=OverlayConfig)

    auto_start_windows: bool = False
    minimize_to_tray_on_close: bool = True
    api_port: int = Field(default=18420, ge=1024, le=65535)
