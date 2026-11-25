import logging
import threading
from datetime import datetime, timedelta
from typing import Callable, Optional, Set, Tuple

from app.core.notifier import Notifier
from app.core.overlay import OverlayManager
from app.models.block import BlockStatus, CognitiveMode, TimeBlock, TimeBlockView
from app.models.schedule import RuntimeStatus
from app.models.settings import SystemSettings
from app.storage.json_store import JsonStore

logger = logging.getLogger(__name__)


def build_block_view(block: TimeBlock, settings: SystemSettings) -> TimeBlockView:
    resolved = block.resolve_timing(
        default_break_minutes=settings.default_break_minutes
    )
    return TimeBlockView(**block.model_dump(), resolved=resolved)


class SchedulerEngine:
    """1-second background state machine that drives focus, break, and alarm reminders."""

    def __init__(
        self,
        store: JsonStore,
        notifier: Optional[Notifier] = None,
        overlay: Optional[OverlayManager] = None,
        now_fn: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.store = store
        self.notifier = notifier or Notifier()
        self.overlay = overlay or OverlayManager()
        self._now_fn = now_fn

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._fired_events: Set[Tuple[str, str, str]] = set()
        self._last_date: Optional[str] = None

        self._manual_break_end: Optional[datetime] = None
        self._manual_break_total_seconds: int = 0
        self._manual_break_message: Optional[str] = None

        self._last_status: Optional[RuntimeStatus] = None

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop, name="SchedulerEngine", daemon=True
            )
            self._thread.start()
            logger.info("SchedulerEngine started.")

    def stop(self) -> None:
        self._stop_event.set()
        self.overlay.dismiss()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        logger.info("SchedulerEngine stopped.")

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception as exc:
                logger.exception("Error in SchedulerEngine tick: %s", exc)
            self._stop_event.wait(1.0)

    def trigger_manual_break(
        self,
        duration_minutes: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> RuntimeStatus:
        with self._lock:
            now = self._now_fn()
            settings = self.store.load_settings()
            minutes = (
                duration_minutes
                if duration_minutes is not None
                else max(1, settings.default_break_minutes)
            )
            total_seconds = minutes * 60
            msg = (notes or "").strip() or "暫時離開螢幕，切換狀態與休息"

            self._manual_break_end = now + timedelta(seconds=total_seconds)
            self._manual_break_total_seconds = total_seconds
            self._manual_break_message = msg

            if settings.windows_toast_enabled:
                self.notifier.notify_break_start(
                    title="立即休息",
                    break_minutes=minutes,
                    notes=msg,
                    sound=settings.sound_enabled,
                )
            if settings.overlay.enabled:
                self.overlay.show_break_overlay(
                    duration_seconds=total_seconds,
                    title="休息時間",
                    subtitle=msg,
                    config=settings.overlay,
                    is_alarm=False,
                )

            return self.tick(now=now)

    def cancel_manual_break(self) -> RuntimeStatus:
        with self._lock:
            self._manual_break_end = None
            self._manual_break_total_seconds = 0
            self._manual_break_message = None
            self.overlay.dismiss()
            return self.tick()

    def toggle_pause_today(self) -> bool:
        with self._lock:
            today = self._now_fn().strftime("%Y-%m-%d")
            schedule = self.store.load_schedule(today)
            schedule.is_paused_today = not schedule.is_paused_today
            self.store.save_schedule(schedule)
            if schedule.is_paused_today:
                self.overlay.dismiss()
            self.tick()
            return schedule.is_paused_today

    def get_status(self) -> RuntimeStatus:
        with self._lock:
            if self._last_status is None:
                return self.tick()
            return self._last_status

    def tick(self, now: Optional[datetime] = None) -> RuntimeStatus:
        with self._lock:
            now = now or self._now_fn()
            today = now.strftime("%Y-%m-%d")
            if self._last_date != today:
                self._fired_events.clear()
                self._last_date = today

            settings = self.store.load_settings()
            schedule = self.store.load_schedule(today)
            now_seconds = now.hour * 3600 + now.minute * 60 + now.second

            views = [build_block_view(b, settings) for b in schedule.blocks]
            next_block = self._find_next_block(views, now_seconds)

            # 1. Manual break takes precedence
            if self._manual_break_end is not None:
                rem = int((self._manual_break_end - now).total_seconds())
                if rem > 0:
                    status = RuntimeStatus(
                        now=now,
                        date=today,
                        phase="manual_break",
                        is_paused_today=schedule.is_paused_today,
                        active_block=None,
                        next_block=next_block,
                        remaining_seconds=rem,
                        total_phase_seconds=self._manual_break_total_seconds,
                        message=self._manual_break_message,
                    )
                    self._last_status = status
                    return status
                else:
                    self._manual_break_end = None
                    self._manual_break_total_seconds = 0
                    self._manual_break_message = None
                    if settings.windows_toast_enabled:
                        self.notifier.notify_break_end(
                            next_title=next_block.title if next_block else None,
                            sound=settings.sound_enabled,
                        )

            # 2. Paused today
            if schedule.is_paused_today:
                status = RuntimeStatus(
                    now=now,
                    date=today,
                    phase="paused",
                    is_paused_today=True,
                    active_block=None,
                    next_block=next_block,
                    remaining_seconds=0,
                    total_phase_seconds=0,
                    message=None,
                )
                self._last_status = status
                return status

            # 3. Evaluate scheduled blocks
            active_view: Optional[TimeBlockView] = None
            phase: str = "idle"
            remaining_seconds = 0
            total_phase_seconds = 0
            message: Optional[str] = None
            schedule_dirty = False

            for idx, view in enumerate(views):
                block = schedule.blocks[idx]
                if block.status in (BlockStatus.COMPLETED, BlockStatus.SKIPPED):
                    continue
                start_sec = view.start_minute * 60
                break_start_sec = view.resolved.break_start_minute * 60
                end_sec = view.resolved.end_minute * 60

                # Alarm block handling
                if block.mode == CognitiveMode.ALARM:
                    if start_sec <= now_seconds < end_sec:
                        active_view = view
                        phase = "alarm"
                        remaining_seconds = end_sec - now_seconds
                        total_phase_seconds = block.duration_minutes * 60
                        message = block.notes or block.title

                        if block.status != BlockStatus.WORKING:
                            block.status = BlockStatus.WORKING
                            schedule_dirty = True

                        evt_key = (today, block.id, "alarm_trigger")
                        if evt_key not in self._fired_events:
                            self._fired_events.add(evt_key)
                            if settings.windows_toast_enabled:
                                self.notifier.notify_alarm(
                                    title=block.title,
                                    notes=block.notes,
                                    sound=settings.sound_enabled,
                                )
                            if settings.overlay.enabled:
                                self.overlay.show_break_overlay(
                                    duration_seconds=remaining_seconds,
                                    title=block.title,
                                    subtitle=block.notes or "設定的鬧鐘時間已到",
                                    config=settings.overlay,
                                    is_alarm=True,
                                )
                        break
                    elif now_seconds >= end_sec and block.status == BlockStatus.WORKING:
                        block.status = BlockStatus.COMPLETED
                        schedule_dirty = True
                    continue

                # Regular work + break block
                if start_sec <= now_seconds < break_start_sec:
                    active_view = view
                    phase = "working"
                    remaining_seconds = break_start_sec - now_seconds
                    total_phase_seconds = view.resolved.effective_work_minutes * 60
                    message = block.notes or None

                    if block.status != BlockStatus.WORKING:
                        block.status = BlockStatus.WORKING
                        schedule_dirty = True

                    evt_key = (today, block.id, "work_start")
                    if evt_key not in self._fired_events:
                        self._fired_events.add(evt_key)
                        if settings.windows_toast_enabled:
                            self.notifier.notify_work_start(
                                title=block.title,
                                work_minutes=view.resolved.effective_work_minutes,
                                break_minutes=view.resolved.effective_break_minutes,
                                sound=settings.sound_enabled,
                            )
                    break

                elif break_start_sec <= now_seconds < end_sec:
                    active_view = view
                    phase = "breaking"
                    remaining_seconds = end_sec - now_seconds
                    total_phase_seconds = view.resolved.effective_break_minutes * 60
                    message = block.notes or "切換任務與休息"

                    if block.status != BlockStatus.BREAKING:
                        block.status = BlockStatus.BREAKING
                        schedule_dirty = True

                    evt_key = (today, block.id, "break_start")
                    if evt_key not in self._fired_events:
                        self._fired_events.add(evt_key)
                        if settings.windows_toast_enabled:
                            self.notifier.notify_break_start(
                                title=block.title,
                                break_minutes=view.resolved.effective_break_minutes,
                                notes=block.notes,
                                sound=settings.sound_enabled,
                            )
                        if settings.overlay.enabled:
                            self.overlay.show_break_overlay(
                                duration_seconds=remaining_seconds,
                                title=f"完成：{block.title}",
                                subtitle=block.notes or "切換任務與休息",
                                config=settings.overlay,
                                is_alarm=False,
                            )
                    break

                elif now_seconds >= end_sec and block.status in (
                    BlockStatus.WORKING,
                    BlockStatus.BREAKING,
                ):
                    block.status = BlockStatus.COMPLETED
                    schedule_dirty = True
                    evt_key = (today, block.id, "block_end")
                    if evt_key not in self._fired_events:
                        self._fired_events.add(evt_key)
                        if settings.windows_toast_enabled and not (
                            next_block and next_block.start_minute * 60 == end_sec
                        ):
                            self.notifier.notify_break_end(
                                next_title=next_block.title if next_block else None,
                                sound=settings.sound_enabled,
                            )

            if schedule_dirty:
                self.store.save_schedule(schedule)

            status = RuntimeStatus(
                now=now,
                date=today,
                phase=phase,  # type: ignore[arg-type]
                is_paused_today=False,
                active_block=active_view,
                next_block=next_block,
                remaining_seconds=remaining_seconds,
                total_phase_seconds=total_phase_seconds,
                message=message,
            )
            self._last_status = status
            return status

    @staticmethod
    def _find_next_block(
        views: list[TimeBlockView], now_seconds: int
    ) -> Optional[TimeBlockView]:
        for view in views:
            if view.start_minute * 60 > now_seconds:
                return view
        return None
