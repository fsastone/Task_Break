from fastapi import APIRouter, Request

from app.core.autostart import is_autostart_enabled, set_autostart
from app.models.settings import SystemSettings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SystemSettings)
def get_settings(request: Request) -> SystemSettings:
    settings = request.app.state.store.load_settings()
    # Keep registry state as source of truth when running on Windows
    if getattr(request.app.state, "sync_autostart", True):
        settings.auto_start_windows = is_autostart_enabled()
    return settings


@router.put("", response_model=SystemSettings)
def update_settings(payload: SystemSettings, request: Request) -> SystemSettings:
    if getattr(request.app.state, "sync_autostart", True):
        actual = set_autostart(payload.auto_start_windows)
        payload.auto_start_windows = actual
    saved = request.app.state.store.save_settings(payload)
    request.app.state.scheduler.tick()
    return saved
