from fastapi import APIRouter, Request

from app.models.schedule import ManualBreakRequest, RuntimeStatus

router = APIRouter(prefix="/api/runtime", tags=["runtime"])


@router.get("/status", response_model=RuntimeStatus)
def get_runtime_status(request: Request) -> RuntimeStatus:
    return request.app.state.scheduler.get_status()


@router.post("/pause-toggle")
def toggle_pause(request: Request) -> dict:
    paused = request.app.state.scheduler.toggle_pause_today()
    return {"is_paused_today": paused}


@router.post("/manual-break", response_model=RuntimeStatus)
def trigger_manual_break(
    payload: ManualBreakRequest, request: Request
) -> RuntimeStatus:
    return request.app.state.scheduler.trigger_manual_break(
        duration_minutes=payload.duration_minutes,
        notes=payload.notes,
    )


@router.post("/cancel-break", response_model=RuntimeStatus)
def cancel_manual_break(request: Request) -> RuntimeStatus:
    return request.app.state.scheduler.cancel_manual_break()


@router.post("/test-overlay")
def test_overlay(request: Request) -> dict:
    settings = request.app.state.store.load_settings()
    launched = request.app.state.scheduler.overlay.show_break_overlay(
        duration_seconds=10,
        title="提醒遮罩預覽（10 秒自動關閉）",
        subtitle="切換任務與休息（按 Esc 可立即關閉）",
        config=settings.overlay,
        is_alarm=False,
    )
    return {"launched": launched}
