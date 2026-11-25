import logging
from typing import Optional

from app.config import APP_ID, ASSETS_DIR

logger = logging.getLogger(__name__)


class Notifier:
    """Windows native toast notification wrapper using winotify."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def _icon_path(self) -> str:
        icon = ASSETS_DIR / "icon.ico"
        return str(icon) if icon.exists() else ""

    def send_toast(
        self,
        title: str,
        message: str,
        sound: bool = True,
        long_duration: bool = False,
    ) -> bool:
        if not self.enabled:
            return False
        try:
            from winotify import Notification, audio

            toast = Notification(
                app_id=APP_ID,
                title=title,
                msg=message,
                duration="long" if long_duration else "short",
                icon=self._icon_path(),
            )
            if sound:
                toast.set_audio(audio.Default, loop=False)
            toast.show()
            return True
        except Exception as exc:
            logger.warning("Failed to send Windows toast notification: %s", exc)
            return False

    def notify_work_start(
        self, title: str, work_minutes: int, break_minutes: int, sound: bool = True
    ) -> bool:
        msg = (
            f"專注 {work_minutes} 分鐘，結束後休息 {break_minutes} 分鐘。"
            if break_minutes > 0
            else f"專注 {work_minutes} 分鐘。"
        )
        return self.send_toast(title=f"開始專注：{title}", message=msg, sound=sound)

    def notify_break_start(
        self,
        title: str,
        break_minutes: int,
        notes: str = "",
        sound: bool = True,
    ) -> bool:
        msg = f"已完成「{title}」，切換任務與休息 {break_minutes} 分鐘。"
        if notes:
            msg += f"\n備註：{notes}"
        return self.send_toast(
            title=f"休息時間（{break_minutes} 分鐘）",
            message=msg,
            sound=sound,
            long_duration=True,
        )

    def notify_alarm(
        self, title: str, notes: str = "", sound: bool = True
    ) -> bool:
        return self.send_toast(
            title=f"⏰ 鬧鐘提醒：{title}",
            message=notes or "設定的提醒時間已到。",
            sound=sound,
            long_duration=True,
        )

    def notify_break_end(
        self, next_title: Optional[str] = None, sound: bool = True
    ) -> bool:
        msg = (
            f"下一個區塊：{next_title}"
            if next_title
            else "休息結束，準備開始下一個任務。"
        )
        return self.send_toast(
            title="休息結束",
            message=msg,
            sound=sound,
        )
