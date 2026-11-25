import logging
from typing import Callable

from PIL import Image, ImageDraw
import pystray

from app.config import APP_NAME, APP_TITLE, ASSETS_DIR

logger = logging.getLogger(__name__)


def ensure_tray_icon() -> Image.Image:
    """Create a crisp 64x64 icon and cache it to assets/icon.ico."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    ico_path = ASSETS_DIR / "icon.ico"

    img = Image.new("RGBA", (64, 64), (15, 23, 42, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle((2, 2, 62, 62), radius=14, fill=(15, 23, 42, 255))
    draw.rounded_rectangle((11, 14, 41, 26), radius=5, fill=(59, 130, 246, 255))
    draw.rounded_rectangle((45, 14, 53, 26), radius=4, fill=(16, 185, 129, 255))
    draw.rounded_rectangle((11, 32, 53, 50), radius=6, fill=(139, 92, 246, 255))

    if not ico_path.exists():
        try:
            img.save(ico_path, format="ICO", sizes=[(64, 64), (32, 32), (16, 16)])
        except Exception as exc:
            logger.warning("Could not save assets/icon.ico: %s", exc)

    return img


class SystemTrayController:
    """Windows System Tray icon and context menu powered by pystray."""

    def __init__(
        self,
        on_open_ui: Callable[[], None],
        on_toggle_pause: Callable[[], bool],
        is_paused_fn: Callable[[], bool],
        on_manual_break: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._on_open_ui = on_open_ui
        self._on_toggle_pause = on_toggle_pause
        self._is_paused_fn = is_paused_fn
        self._on_manual_break = on_manual_break
        self._on_quit = on_quit
        self._icon: pystray.Icon | None = None

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(
                "開啟專注時鐘",
                lambda _icon, _item: self._on_open_ui(),
                default=True,
            ),
            pystray.MenuItem(
                "暫停今日提醒",
                lambda icon, _item: self._handle_toggle_pause(icon),
                checked=lambda _item: self._is_paused_fn(),
            ),
            pystray.MenuItem(
                "立即進入休息",
                lambda _icon, _item: self._on_manual_break(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "結束程式",
                lambda icon, _item: self._handle_quit(icon),
            ),
        )

    def _handle_toggle_pause(self, icon: pystray.Icon) -> None:
        self._on_toggle_pause()
        icon.update_menu()

    def _handle_quit(self, icon: pystray.Icon) -> None:
        icon.stop()
        self._on_quit()

    def run_blocking(self) -> None:
        image = ensure_tray_icon()
        self._icon = pystray.Icon(
            name=APP_NAME,
            icon=image,
            title=APP_TITLE,
            menu=self._build_menu(),
        )
        self._icon.run()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
