import sys
from pathlib import Path

from app.config import AUTOSTART_REG_NAME, BASE_DIR

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _get_launch_command() -> str:
    """Build the Windows autostart command using pythonw.exe to avoid console windows."""
    exe_path = Path(sys.executable)
    pythonw = exe_path.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe_path
    script_path = BASE_DIR / "run.pyw"
    return f'"{launcher}" "{script_path}"'


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTOSTART_REG_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart(enabled: bool) -> bool:
    """Enable or disable Windows startup via HKCU Run registry key."""
    if sys.platform != "win32":
        return False
    import winreg

    if enabled:
        cmd = _get_launch_command()
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, AUTOSTART_REG_NAME, 0, winreg.REG_SZ, cmd)
        return True

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, AUTOSTART_REG_NAME)
    except FileNotFoundError:
        pass
    return False
