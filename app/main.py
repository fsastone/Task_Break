import logging
import subprocess
import sys
import threading
import time
from typing import Optional

import uvicorn

from app.api.server import create_app
from app.config import BASE_DIR, DATA_DIR, DEFAULT_HOST
from app.core.scheduler import SchedulerEngine
from app.core.tray import SystemTrayController, ensure_tray_icon
from app.storage.json_store import JsonStore

logger = logging.getLogger(__name__)


class DesktopApplication:
    """Orchestrates FastAPI server, SchedulerEngine, System Tray, and on-demand UI."""

    def __init__(self, open_window_on_start: bool = True) -> None:
        self.store = JsonStore()
        self.settings = self.store.load_settings()
        self.scheduler = SchedulerEngine(store=self.store)
        self.app = create_app(store=self.store, scheduler=self.scheduler)
        self.open_window_on_start = open_window_on_start

        self._server: Optional[uvicorn.Server] = None
        self._server_thread: Optional[threading.Thread] = None
        self._ui_proc: Optional[subprocess.Popen] = None
        self._ui_lock = threading.Lock()
        self._tray: Optional[SystemTrayController] = None

    @property
    def base_url(self) -> str:
        return f"http://{DEFAULT_HOST}:{self.settings.api_port}"

    def _start_api_server(self) -> None:
        config = uvicorn.Config(
            self.app,
            host=DEFAULT_HOST,
            port=self.settings.api_port,
            log_level="warning",
            log_config=None,  # Safe under pythonw.exe where stdout/stderr may not be a TTY
        )
        self._server = uvicorn.Server(config)
        self._server_thread = threading.Thread(
            target=self._server.run, name="FastAPIServer", daemon=True
        )
        self._server_thread.start()

        for _ in range(40):
            if self._server.started:
                break
            time.sleep(0.1)

    def open_ui_window(self) -> None:
        with self._ui_lock:
            if self._ui_proc and self._ui_proc.poll() is None:
                return
            creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            self._ui_proc = subprocess.Popen(
                [sys.executable, "-m", "app.ui_window", "--url", self.base_url],
                cwd=str(BASE_DIR),
                creationflags=creationflags,
            )

    def _is_paused_today(self) -> bool:
        return self.scheduler.get_status().is_paused_today

    def _trigger_manual_break(self) -> None:
        self.scheduler.trigger_manual_break()

    def shutdown(self) -> None:
        logger.info("Shutting down DesktopApplication...")
        self.scheduler.stop()
        with self._ui_lock:
            if self._ui_proc and self._ui_proc.poll() is None:
                self._ui_proc.terminate()
                self._ui_proc = None
        if self._server is not None:
            self._server.should_exit = True

    def run(self) -> None:
        ensure_tray_icon()
        self.scheduler.start()
        self._start_api_server()

        if self.open_window_on_start:
            self.open_ui_window()

        self._tray = SystemTrayController(
            on_open_ui=self.open_ui_window,
            on_toggle_pause=self.scheduler.toggle_pause_today,
            is_paused_fn=self._is_paused_today,
            on_manual_break=self._trigger_manual_break,
            on_quit=self.shutdown,
        )
        self._tray.run_blocking()


def main(open_window_on_start: bool = True) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        logging.FileHandler(DATA_DIR / "app.log", encoding="utf-8")
    ]
    if sys.stderr is not None and hasattr(sys.stderr, "write"):
        handlers.append(logging.StreamHandler(sys.stderr))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    app = DesktopApplication(open_window_on_start=open_window_on_start)
    app.run()


if __name__ == "__main__":
    main()
