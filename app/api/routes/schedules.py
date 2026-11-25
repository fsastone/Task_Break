from datetime import datetime
from typing import List, Optional, Tuple
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.scheduler import build_block_view
from app.models.block import BlockStatus, CognitiveMode, TimeBlock, TimeBlockBase
from app.models.schedule import DailySchedule, DailyScheduleView

router = APIRouter(prefix="/api/schedules", tags=["schedules"])

CHAIN_GAP_THRESHOLD_MIN = 30  # Contiguous work-chain threshold for Method B cascade pull


class BlockPatchRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=80)
    mode: Optional[CognitiveMode] = None
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    start_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    duration_minutes: Optional[int] = Field(default=None, ge=1, le=240)
    break_override_minutes: Optional[int] = Field(default=None, ge=0, le=60)
    clear_break_override: bool = False
    notes: Optional[str] = Field(default=None, max_length=300)
    status: Optional[BlockStatus] = None


class FinishEarlyRequest(BaseModel):
    pull_block_id: Optional[str] = None  # Method A: specific block dragged onto active block
    now_minute: Optional[int] = Field(default=None, ge=0, le=1439)


def _to_schedule_view(schedule: DailySchedule, request: Request) -> DailyScheduleView:
    settings = request.app.state.store.load_settings()
    return DailyScheduleView(
        date=schedule.date,
        applied_template_id=schedule.applied_template_id,
        is_paused_today=schedule.is_paused_today,
        blocks=[build_block_view(b, settings) for b in schedule.blocks],
        updated_at=schedule.updated_at,
    )


def _find_non_overlapping_start(
    desired_start: int,
    duration: int,
    occupied: List[Tuple[int, int]],
    block_title: str = "",
) -> int:
    """Return earliest start >= desired_start that fits duration without overlapping occupied intervals."""
    candidate = desired_start
    sorted_occ = sorted(occupied, key=lambda r: r[0])
    for occ_start, occ_end in sorted_occ:
        if candidate + duration <= occ_start:
            break
        if candidate < occ_end:
            candidate = occ_end
    if candidate + duration > 1440:
        label = f"「{block_title}」" if block_title else ""
        raise ValueError(f"順延後的時間區塊{label}超過當日 24:00，無法放置")
    return candidate


def _resolve_with_ripple(
    existing_blocks: List[TimeBlock],
    target_block: TimeBlock,
    default_break_minutes: int = 5,
) -> List[TimeBlock]:
    """
    Place `target_block` into `existing_blocks` (excluding its own previous instance if any).
    - Fixed alarms never move unless `target_block` itself is an alarm.
    - If `target_block` (including an alarm) overlaps a non-alarm block at >= 60% of its duration,
      trim that block's duration to end at `target_block.start_minute` (keeping its break time);
      if the trimmed block's break time exceeds its remaining work time, delete it.
    - Otherwise, bumped non-alarm blocks ripple forward smoothly while avoiding alarms.
    - Raises ValueError cleanly (no partial mutation) if any block would exceed 24:00 (1440m).
    """
    others = [b for b in existing_blocks if b.id != target_block.id]
    other_alarms = [b for b in others if b.mode == CognitiveMode.ALARM]
    other_non_alarms = sorted(
        [b for b in others if b.mode != CognitiveMode.ALARM],
        key=lambda b: b.start_minute,
    )

    alarm_intervals: List[Tuple[int, int]] = [
        (a.start_minute, a.start_minute + a.duration_minutes) for a in other_alarms
    ]

    # 1. Place target_block itself (respecting fixed alarms)
    t_start = target_block.start_minute
    t_dur = target_block.duration_minutes
    if target_block.mode == CognitiveMode.ALARM:
        for a in other_alarms:
            if t_start < a.start_minute + a.duration_minutes and t_start + t_dur > a.start_minute:
                raise ValueError(f"鬧鐘時間與「{a.title}」重疊")
        placed_target = target_block
    else:
        safe_start = _find_non_overlapping_start(
            t_start, t_dur, alarm_intervals, target_block.title
        )
        placed_target = target_block.model_copy(update={"start_minute": safe_start})

    t_s = placed_target.start_minute
    t_e = t_s + placed_target.duration_minutes

    # 2. Classify non-alarm blocks: untouched before, 60%+ tail-trimmed (or deleted), or rippled
    before_blocks: List[TimeBlock] = []
    after_or_bumped: List[TimeBlock] = []
    for b in other_non_alarms:
        b_s = b.start_minute
        b_e = b_s + b.duration_minutes
        if b_e <= t_s:
            before_blocks.append(b)
        elif b_s < t_s < b_e:
            cut_duration = t_s - b_s
            if cut_duration / b.duration_minutes >= 0.60:
                orig_break = b.resolve_timing(default_break_minutes).effective_break_minutes
                new_work = cut_duration - orig_break
                # If break > remaining work (or no work left), delete the stub block cleanly
                if orig_break > new_work or new_work <= 0:
                    continue
                trimmed = b.model_copy(update={"duration_minutes": cut_duration})
                before_blocks.append(trimmed)
            else:
                after_or_bumped.append(b)
        else:
            after_or_bumped.append(b)

    occupied: List[Tuple[int, int]] = (
        alarm_intervals
        + [(b.start_minute, b.start_minute + b.duration_minutes) for b in before_blocks]
        + [(t_s, t_e)]
    )

    rippled: List[TimeBlock] = []
    for b in after_or_bumped:
        new_start = _find_non_overlapping_start(
            b.start_minute, b.duration_minutes, occupied, b.title
        )
        moved = b.model_copy(update={"start_minute": new_start})
        rippled.append(moved)
        occupied.append((new_start, new_start + b.duration_minutes))

    return sorted(
        [*other_alarms, *before_blocks, placed_target, *rippled],
        key=lambda b: b.start_minute,
    )


@router.get("/{date_str}", response_model=DailyScheduleView)
def get_schedule(date_str: str, request: Request) -> DailyScheduleView:
    store = request.app.state.store
    schedule = store.load_schedule(date_str)
    return _to_schedule_view(schedule, request)


@router.put("/{date_str}", response_model=DailyScheduleView)
def replace_schedule(
    date_str: str, payload: DailySchedule, request: Request
) -> DailyScheduleView:
    if payload.date != date_str:
        raise HTTPException(status_code=400, detail="日期路徑與請求內容不一致")
    store = request.app.state.store
    saved = store.save_schedule(payload)
    request.app.state.scheduler.tick()
    return _to_schedule_view(saved, request)


@router.post("/{date_str}/blocks", response_model=DailyScheduleView)
def add_block(
    date_str: str, payload: TimeBlockBase, request: Request
) -> DailyScheduleView:
    store = request.app.state.store
    settings = store.load_settings()
    schedule = store.load_schedule(date_str)
    new_block = TimeBlock(**payload.model_dump())
    try:
        resolved_blocks = _resolve_with_ripple(
            schedule.blocks, new_block, settings.default_break_minutes
        )
        updated = DailySchedule(
            date=schedule.date,
            applied_template_id=schedule.applied_template_id,
            is_paused_today=schedule.is_paused_today,
            blocks=resolved_blocks,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    saved = store.save_schedule(updated)
    request.app.state.scheduler.tick()
    return _to_schedule_view(saved, request)


@router.patch("/{date_str}/blocks/{block_id}", response_model=DailyScheduleView)
def update_block(
    date_str: str, block_id: str, patch: BlockPatchRequest, request: Request
) -> DailyScheduleView:
    store = request.app.state.store
    settings = store.load_settings()
    schedule = store.load_schedule(date_str)

    found_idx = next(
        (i for i, b in enumerate(schedule.blocks) if b.id == block_id), None
    )
    if found_idx is None:
        raise HTTPException(status_code=404, detail="找不到指定的時間區塊")

    current = schedule.blocks[found_idx].model_dump()
    patch_data = patch.model_dump(exclude_unset=True)
    clear_override = patch_data.pop("clear_break_override", False)
    current.update(patch_data)
    if clear_override:
        current["break_override_minutes"] = None

    try:
        updated_block = TimeBlock.model_validate(current)
        resolved_blocks = _resolve_with_ripple(
            schedule.blocks, updated_block, settings.default_break_minutes
        )
        updated = DailySchedule(
            date=schedule.date,
            applied_template_id=schedule.applied_template_id,
            is_paused_today=schedule.is_paused_today,
            blocks=resolved_blocks,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    saved = store.save_schedule(updated)
    request.app.state.scheduler.tick()
    return _to_schedule_view(saved, request)


@router.post("/{date_str}/blocks/{block_id}/finish-early", response_model=DailyScheduleView)
def finish_block_early(
    date_str: str, block_id: str, payload: FinishEarlyRequest, request: Request
) -> DailyScheduleView:
    """
    Truncate an active working block to elapsed + break so break begins immediately.
    - Method B (pull_block_id is None): cascades subsequent contiguous non-alarm blocks forward.
    - Method A (pull_block_id is set): pulls the specified non-alarm block right after the break.
    Alarms are always anchored and never moved.
    """
    store = request.app.state.store
    settings = store.load_settings()
    schedule = store.load_schedule(date_str)
    scheduler = request.app.state.scheduler

    now_dt = scheduler._now_fn() if hasattr(scheduler, "_now_fn") else datetime.now()
    now_min = (
        payload.now_minute
        if payload.now_minute is not None
        else now_dt.hour * 60 + now_dt.minute
    )

    blocks = sorted(schedule.blocks, key=lambda b: b.start_minute)
    active_idx = next((i for i, b in enumerate(blocks) if b.id == block_id), None)
    if active_idx is None:
        raise HTTPException(status_code=404, detail="找不到指定的時間區塊")

    active = blocks[active_idx]
    if active.mode == CognitiveMode.ALARM:
        raise HTTPException(status_code=400, detail="鬧鐘區塊不適用提前完成")

    resolved = active.resolve_timing(settings.default_break_minutes)
    if not (active.start_minute <= now_min < resolved.break_start_minute):
        raise HTTPException(status_code=400, detail="目前時間不在該區塊的專注時段內")

    elapsed_work = max(0, now_min - active.start_minute)
    effective_break = resolved.effective_break_minutes
    old_end = active.start_minute + active.duration_minutes

    if elapsed_work == 0 and effective_break == 0:
        new_duration = 1
        new_end = active.start_minute + 1
        updated_active = active.model_copy(
            update={"duration_minutes": 1, "status": BlockStatus.COMPLETED}
        )
    else:
        new_duration = elapsed_work + effective_break
        new_end = active.start_minute + new_duration
        updated_active = active.model_copy(update={"duration_minutes": new_duration})

    shift = max(0, old_end - new_end)
    blocks[active_idx] = updated_active

    alarm_intervals: List[Tuple[int, int]] = [
        (b.start_minute, b.start_minute + b.duration_minutes)
        for b in blocks
        if b.mode == CognitiveMode.ALARM
    ]

    try:
        if payload.pull_block_id:
            pull_idx = next(
                (i for i, b in enumerate(blocks) if b.id == payload.pull_block_id),
                None,
            )
            if pull_idx is None or pull_idx == active_idx:
                raise HTTPException(status_code=404, detail="找不到要提前拉動的目標區塊")
            pulled = blocks[pull_idx]
            if pulled.mode == CognitiveMode.ALARM:
                raise HTTPException(status_code=400, detail="鬧鐘區塊不可被覆蓋拉動")

            base_occupied = [
                (b.start_minute, b.start_minute + b.duration_minutes)
                for b in blocks[: active_idx + 1]
            ] + alarm_intervals
            pulled_start = _find_non_overlapping_start(
                new_end, pulled.duration_minutes, base_occupied, pulled.title
            )
            blocks[pull_idx] = pulled.model_copy(update={"start_minute": pulled_start})

            occupied = list(base_occupied) + [(pulled_start, pulled_start + pulled.duration_minutes)]
            for i in range(active_idx + 1, len(blocks)):
                if i == pull_idx or blocks[i].mode == CognitiveMode.ALARM:
                    continue
                blk = blocks[i]
                new_start = _find_non_overlapping_start(
                    blk.start_minute, blk.duration_minutes, occupied, blk.title
                )
                blocks[i] = blk.model_copy(update={"start_minute": new_start})
                occupied.append((new_start, new_start + blk.duration_minutes))
        elif shift > 0:
            prev_orig_end = old_end
            occupied = [
                (b.start_minute, b.start_minute + b.duration_minutes)
                for b in blocks[: active_idx + 1]
            ] + alarm_intervals

            for i in range(active_idx + 1, len(blocks)):
                blk = blocks[i]
                if blk.mode == CognitiveMode.ALARM:
                    continue
                gap = blk.start_minute - prev_orig_end
                if gap > CHAIN_GAP_THRESHOLD_MIN:
                    break

                orig_end_i = blk.start_minute + blk.duration_minutes
                desired = max(new_end, blk.start_minute - shift)
                new_start = _find_non_overlapping_start(
                    desired, blk.duration_minutes, occupied, blk.title
                )
                blocks[i] = blk.model_copy(update={"start_minute": new_start})
                occupied.append((new_start, new_start + blk.duration_minutes))
                prev_orig_end = orig_end_i

        updated = DailySchedule(
            date=schedule.date,
            applied_template_id=schedule.applied_template_id,
            is_paused_today=schedule.is_paused_today,
            blocks=blocks,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    saved = store.save_schedule(updated)
    scheduler.tick()
    return _to_schedule_view(saved, request)


@router.delete("/{date_str}/blocks/{block_id}", response_model=DailyScheduleView)
def delete_block(
    date_str: str, block_id: str, request: Request
) -> DailyScheduleView:
    store = request.app.state.store
    schedule = store.load_schedule(date_str)
    new_blocks = [b for b in schedule.blocks if b.id != block_id]
    if len(new_blocks) == len(schedule.blocks):
        raise HTTPException(status_code=404, detail="找不到指定的時間區塊")

    schedule.blocks = new_blocks
    saved = store.save_schedule(schedule)
    request.app.state.scheduler.tick()
    return _to_schedule_view(saved, request)
