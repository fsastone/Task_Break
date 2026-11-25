"""Standalone pywebview desktop window runner with dark titlebar & smooth frameless Mini Mode."""

import argparse
import ctypes
from ctypes import wintypes
import sys
import threading
import time
import webbrowser

from app.config import APP_ID, APP_TITLE, ASSETS_DIR

MINI_SIZES = {
    "sm": (290, 155),
    "md": (360, 200),
    "lg": (440, 245),
}
FULL_SIZE = (1280, 820)

# Win32 constants
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SW_RESTORE = 9

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000

SPI_GETWORKAREA = 0x0030

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DARK_BG_COLORREF = 0x0020110B       # #0B1120
DARK_BORDER_COLORREF = 0x003B291E   # #1E293B


def _get_user32():
    user32 = ctypes.windll.user32
    if not getattr(user32, "_tb_configured", False):
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND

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

        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL

        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long

        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long

        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL

        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL

        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE

        user32.SendMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t

        user32._tb_configured = True
    return user32


def _set_app_user_model_id() -> None:
    """Detach this process from generic pythonw.exe taskbar grouping so our custom icon shows."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def _apply_window_icon(hwnd: int) -> bool:
    """Apply assets/icon.ico to both window titlebar (small) and Windows taskbar (big)."""
    if sys.platform != "win32" or not hwnd:
        return False
    ico_path = ASSETS_DIR / "icon.ico"
    if not ico_path.exists():
        return False
    try:
        user32 = _get_user32()
        hicon_small = user32.LoadImageW(
            None, str(ico_path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE
        )
        hicon_big = user32.LoadImageW(
            None, str(ico_path), IMAGE_ICON, 48, 48, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
        return bool(hicon_small or hicon_big)
    except Exception:
        return False


def _find_hwnd(title: str) -> int:
    if sys.platform != "win32":
        return 0
    return int(_get_user32().FindWindowW(None, title) or 0)


def _apply_dark_titlebar(hwnd: int) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        dark_val = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), 4
        )
        caption_color = ctypes.c_int(DARK_BG_COLORREF)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_CAPTION_COLOR, ctypes.byref(caption_color), 4
        )
        border_color = ctypes.c_int(DARK_BORDER_COLORREF)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_BORDER_COLOR, ctypes.byref(border_color), 4
        )
    except Exception:
        pass


def _get_work_area() -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if ctypes.windll.user32.SystemParametersInfoW(
        SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
    ):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, 1920, 1080


def _apply_win32_window_mode(
    title: str,
    width: int,
    height: int,
    topmost: bool,
    frameless: bool,
    reposition_mini: bool = False,
) -> bool:
    if sys.platform != "win32":
        return False
    user32 = _get_user32()
    hwnd = _find_hwnd(title)
    if not hwnd:
        return False

    # Restore if maximized so SetWindowPos doesn't keep negative/stuck coordinates
    user32.ShowWindow(hwnd, SW_RESTORE)

    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    chrome_bits = WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
    new_style = (style & ~chrome_bits) if frameless else (style | chrome_bits)
    user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)

    scale = 1.0
    try:
        dpi = user32.GetDpiForWindow(hwnd)
        if dpi > 0:
            scale = dpi / 96.0
    except Exception:
        pass

    phys_w = int(round(width * scale))
    phys_h = int(round(height * scale))
    insert_after = HWND_TOPMOST if topmost else HWND_NOTOPMOST

    cur_rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(cur_rect))
    wa_left, wa_top, wa_right, wa_bottom = _get_work_area()

    if reposition_mini:
        # Place cleanly at top-right with 28px margin when entering mini mode
        pos_x = max(wa_left + 20, wa_right - phys_w - 28)
        pos_y = max(wa_top + 20, wa_top + 28)
        flags = SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW
    else:
        # Keep current position clamped inside work area
        pos_x = max(wa_left + 10, min(cur_rect.left, wa_right - phys_w - 10))
        pos_y = max(wa_top + 10, min(cur_rect.top, wa_bottom - phys_h - 10))
        flags = SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW

    ok = bool(user32.SetWindowPos(hwnd, insert_after, pos_x, pos_y, phys_w, phys_h, flags))
    _apply_dark_titlebar(hwnd)
    return ok


class WindowBridge:
    """Exposed to frontend JS as `window.pywebview.api`."""

    def __init__(self, title: str = APP_TITLE) -> None:
        self._window = None
        self._title = title
        self._drag_origin_cursor: tuple[int, int] | None = None
        self._drag_origin_win: tuple[int, int] | None = None
        self._drag_hwnd: int = 0

    def bind(self, window) -> None:
        self._window = window

    def _schedule_mode(
        self,
        width: int,
        height: int,
        topmost: bool,
        frameless: bool,
        reposition_mini: bool = False,
    ) -> None:
        def _worker() -> None:
            if not _apply_win32_window_mode(
                self._title,
                width,
                height,
                topmost=topmost,
                frameless=frameless,
                reposition_mini=reposition_mini,
            ):
                if self._window is not None:
                    try:
                        self._window.resize(width, height)
                    except Exception:
                        pass

        threading.Timer(0.03, _worker).start()

    def set_mini_mode(self, enabled: bool, size: str = "md") -> dict:
        if enabled:
            w, h = MINI_SIZES.get(size, MINI_SIZES["md"])
            self._schedule_mode(w, h, topmost=True, frameless=True, reposition_mini=True)
        else:
            self._schedule_mode(
                FULL_SIZE[0], FULL_SIZE[1], topmost=False, frameless=False, reposition_mini=False
            )
        return {"ok": True, "mini": enabled, "size": size}

    def resize_mini(self, size: str = "md") -> dict:
        w, h = MINI_SIZES.get(size, MINI_SIZES["md"])
        self._schedule_mode(w, h, topmost=True, frameless=True, reposition_mini=False)
        return {"ok": True, "size": size}

    def begin_drag(self) -> dict:
        """Record initial physical cursor & window position for DPI-exact frameless drag."""
        if sys.platform != "win32":
            return {"ok": False}
        user32 = _get_user32()
        hwnd = _find_hwnd(self._title)
        if not hwnd:
            return {"ok": False}
        pt = wintypes.POINT()
        rect = wintypes.RECT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        self._drag_hwnd = hwnd
        self._drag_origin_cursor = (pt.x, pt.y)
        self._drag_origin_win = (rect.left, rect.top)
        return {"ok": True}

    def update_drag(self) -> dict:
        """Move frameless window to follow physical cursor delta while staying topmost."""
        if (
            sys.platform != "win32"
            or not self._drag_hwnd
            or self._drag_origin_cursor is None
            or self._drag_origin_win is None
        ):
            return {"ok": False}
        user32 = _get_user32()
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        dx = pt.x - self._drag_origin_cursor[0]
        dy = pt.y - self._drag_origin_cursor[1]
        new_x = self._drag_origin_win[0] + dx
        new_y = self._drag_origin_win[1] + dy
        user32.SetWindowPos(
            self._drag_hwnd,
            HWND_TOPMOST,
            new_x,
            new_y,
            0,
            0,
            SWP_NOSIZE | SWP_NOACTIVATE,
        )
        return {"ok": True}

    def end_drag(self) -> dict:
        self._drag_origin_cursor = None
        self._drag_origin_win = None
        self._drag_hwnd = 0
        return {"ok": True}


def _apply_initial_dark_chrome(title: str) -> None:
    for _ in range(40):
        hwnd = _find_hwnd(title)
        if hwnd:
            _apply_dark_titlebar(hwnd)
            _apply_window_icon(hwnd)
            return
        time.sleep(0.1)


def open_webview(url: str, title: str = APP_TITLE) -> None:
    _set_app_user_model_id()
    try:
        import webview

        bridge = WindowBridge(title=title)
        win = webview.create_window(
            title=title,
            url=url,
            width=FULL_SIZE[0],
            height=FULL_SIZE[1],
            min_size=(260, 140),
            js_api=bridge,
        )
        bridge.bind(win)
        threading.Thread(
            target=_apply_initial_dark_chrome, args=(title,), daemon=True
        ).start()
        ico_path = ASSETS_DIR / "icon.ico"
        if ico_path.exists():
            webview.start(icon=str(ico_path))
        else:
            webview.start()
    except Exception:
        webbrowser.open(url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    open_webview(args.url)
