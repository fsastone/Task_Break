from typing import List
from fastapi import APIRouter, HTTPException, Request

from app.core.scheduler import build_block_view
from app.models.block import TimeBlock, TimeBlockBase
from app.models.schedule import (
    ApplyTemplateRequest,
    CreateTemplateFromScheduleRequest,
    DailySchedule,
    DailyScheduleView,
    ScheduleTemplate,
)

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("", response_model=List[ScheduleTemplate])
def list_templates(request: Request) -> List[ScheduleTemplate]:
    return request.app.state.store.list_templates()


@router.post("", response_model=ScheduleTemplate)
def save_template(payload: ScheduleTemplate, request: Request) -> ScheduleTemplate:
    return request.app.state.store.save_template(payload)


@router.post("/from-schedule", response_model=ScheduleTemplate)
def create_template_from_schedule(
    payload: CreateTemplateFromScheduleRequest, request: Request
) -> ScheduleTemplate:
    store = request.app.state.store
    schedule = store.load_schedule(payload.source_date)
    if not schedule.blocks:
        raise HTTPException(status_code=400, detail="來源日期目前沒有任何時間區塊可存成模板")

    base_blocks = [
        TimeBlockBase.model_validate(
            b.model_dump(exclude={"id", "status"})
        )
        for b in schedule.blocks
    ]
    template = ScheduleTemplate(
        name=payload.name,
        description=payload.description,
        tags=payload.tags,
        blocks=base_blocks,
    )
    return store.save_template(template)


@router.post("/{template_id}/apply", response_model=DailyScheduleView)
def apply_template(
    template_id: str, payload: ApplyTemplateRequest, request: Request
) -> DailyScheduleView:
    store = request.app.state.store
    template = store.get_template(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="找不到指定的排程模板")

    existing = store.load_schedule(payload.target_date)
    new_blocks = [TimeBlock(**b.model_dump()) for b in template.blocks]
    combined = new_blocks if payload.replace_existing else [*existing.blocks, *new_blocks]

    try:
        updated = DailySchedule(
            date=payload.target_date,
            applied_template_id=template.id,
            is_paused_today=existing.is_paused_today,
            blocks=combined,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    saved = store.save_schedule(updated)
    request.app.state.scheduler.tick()

    settings = store.load_settings()
    return DailyScheduleView(
        date=saved.date,
        applied_template_id=saved.applied_template_id,
        is_paused_today=saved.is_paused_today,
        blocks=[build_block_view(b, settings) for b in saved.blocks],
        updated_at=saved.updated_at,
    )


@router.delete("/{template_id}")
def delete_template(template_id: str, request: Request) -> dict:
    deleted = request.app.state.store.delete_template(template_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="找不到指定的排程模板")
    return {"deleted": True, "id": template_id}
