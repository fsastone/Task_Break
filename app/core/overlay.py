"""Semi-transparent topmost break / alarm countdown overlay (Tkinter subprocess)."""

import argparse
import json
import logging
import subprocess
import sys
import threading
from typing import Optional

from app.config import BASE_DIR
from app.models.settings import OverlayConfig

logger = logging.getLogger(__name__)


class OverlayManager:
    """Spawns and manages the independent Tkinter overlay subprocess."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None

    def show_break_overlay(
        self,
        duration_seconds: int,
        title: str,
        subtitle: str,
        config: OverlayConfig,
        is_alarm: bool = False,
    ) -> bool:
        if not config.enabled or duration_seconds <= 0:
            return False

        self.dismiss()

        payload = {
            "duration_seconds": duration_seconds,
            "title": title,
            "subtitle": subtitle,
            "is_alarm": is_alarm,
            "opacity": config.opacity,
            "fullscreen": config.fullscreen,
            "allow_early_dismiss": config.allow_early_dismiss,
            "auto_close_on_finish": config.auto_close_on_finish,
        }

        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NO_WINDOW

        try:
            with self._lock:
                self._proc = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "app.core.overlay",
                        "--payload",
                        json.dumps(payload, ensure_ascii=False),
                    ],
                    cwd=str(BASE_DIR),
                    creationflags=creationflags,
                )
            return True
        except Exception as exc:
            logger.warning("Failed to launch overlay: %s", exc)
            return False

    def dismiss(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=2)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None


def _force_overlay_topmost_and_focus(root) -> None:
    """Enforce Win32 WS_EX_TOPMOST and foreground keyboard focus so Esc works immediately."""
    try:
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
    except Exception:
        pass

    if sys.platform != "win32":
        return

    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.AttachThreadInput.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.BOOL,
        ]
        user32.AttachThreadInput.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.SetFocus.argtypes = [wintypes.HWND]
        user32.SetFocus.restype = wintypes.HWND

        wid = root.winfo_id()
        hwnd = user32.GetParent(wid) or wid
        if not hwnd:
            return

        HWND_TOPMOST = -1
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_SHOWWINDOW = 0x0040

        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = (
            user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        )

        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            user32.SetWindowPos(
                hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
            )
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetFocus(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
    except Exception as exc:
        logger.debug("Could not force overlay foreground focus: %s", exc)


def _run_tk_overlay(payload: dict) -> None:
    import tkinter as tk

    total_seconds = max(1, int(payload.get("duration_seconds", 300)))
    remaining = [total_seconds]
    title = payload.get("title", "休息時間")
    subtitle = payload.get("subtitle", "")
    is_alarm = bool(payload.get("is_alarm", False))
    opacity = float(payload.get("opacity", 0.90))
    fullscreen = bool(payload.get("fullscreen", True))
    allow_dismiss = bool(payload.get("allow_early_dismiss", True))
    auto_close = bool(payload.get("auto_close_on_finish", True))

    bg_color = "#1F1218" if is_alarm else "#0F172A"
    card_color = "#2D1822" if is_alarm else "#1E293B"
    accent_color = "#FB7185" if is_alarm else "#38BDF8"
    badge_text = "⏰ 鬧鐘提醒 · Task & Break" if is_alarm else "休息與任務切換 · Task & Break"

    root = tk.Tk()
    root.title("專注時鐘 · 提醒")
    root.configure(bg=bg_color)
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", opacity)

    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()

    if fullscreen:
        root.geometry(f"{screen_w}x{screen_h}+0+0")
    else:
        win_w, win_h = 720, 400
        pos_x = (screen_w - win_w) // 2
        pos_y = (screen_h - win_h) // 2
        root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")

    container = tk.Frame(root, bg=bg_color)
    container.place(relx=0.5, rely=0.5, anchor="center")

    tk.Label(
        container,
        text=badge_text,
        font=("Microsoft JhengHei UI", 14, "bold"),
        fg=accent_color,
        bg=bg_color,
    ).pack(pady=(0, 12))

    tk.Label(
        container,
        text=title,
        font=("Microsoft JhengHei UI", 24, "bold"),
        fg="#F8FAFC",
        bg=bg_color,
    ).pack(pady=(0, 18))

    timer_var = tk.StringVar()
    tk.Label(
        container,
        textvariable=timer_var,
        font=("Consolas", 76, "bold"),
        fg="#FFFFFF",
        bg=bg_color,
    ).pack(pady=(0, 16))

    bar_width = 500
    canvas = tk.Canvas(
        container,
        width=bar_width,
        height=10,
        bg="#334155",
        highlightthickness=0,
    )
    canvas.pack(pady=(0, 22))
    bar_rect = canvas.create_rectangle(0, 0, bar_width, 10, fill=accent_color, width=0)

    if subtitle:
        card = tk.Frame(container, bg=card_color, padx=26, pady=14)
        card.pack(pady=(0, 22), fill="x")
        tk.Label(
            card,
            text=subtitle,
            font=("Microsoft JhengHei UI", 16, "bold"),
            fg="#E2E8F0",
            bg=card_color,
            wraplength=500,
            justify="center",
        ).pack()

    if allow_dismiss:
        btn = tk.Button(
            container,
            text="關閉 (Esc)",
            font=("Microsoft JhengHei UI", 11),
            fg="#CBD5E1",
            bg="#334155",
            activebackground="#475569",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=20,
            pady=8,
            cursor="hand2",
            command=root.destroy,
        )
        btn.pack()
        root.bind_all("<Escape>", lambda _e: root.destroy())

    def _tick() -> None:
        sec = remaining[0]
        mins, secs = divmod(max(0, sec), 60)
        timer_var.set(f"{mins:02d}:{secs:02d}")
        ratio = max(0.0, sec / total_seconds)
        canvas.coords(bar_rect, 0, 0, int(bar_width * ratio), 10)

        if sec <= 0:
            if auto_close:
                root.destroy()
            return
        remaining[0] -= 1
        root.after(1000, _tick)

    _tick()
    root.update_idletasks()
    root.update()
    _force_overlay_topmost_and_focus(root)
    # Re-assert once after 150ms in case Windows Toast notification fires simultaneously
    root.after(150, lambda: _force_overlay_topmost_and_focus(root))
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--payload", required=True)
    args = parser.parse_args()
    _run_tk_overlay(json.loads(args.payload))
