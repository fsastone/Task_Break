from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SCHEDULES_DIR = DATA_DIR / "schedules"
SETTINGS_FILE = DATA_DIR / "settings.json"
TEMPLATES_FILE = DATA_DIR / "templates.json"
FRONTEND_DIR = BASE_DIR / "frontend"
ASSETS_DIR = BASE_DIR / "assets"

APP_NAME = "專注時鐘"
APP_EN_NAME = "Task & Break"
APP_TITLE = "專注時鐘 · Task & Break"
APP_ID = "TaskAndBreak.FocusClock"
AUTOSTART_REG_NAME = "TaskAndBreakFocusClock"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18420
