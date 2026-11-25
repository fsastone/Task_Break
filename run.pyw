"""Windows silent entrypoint (run via pythonw.exe to hide console window)."""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# pythonw.exe sets sys.stdout / sys.stderr to None, which breaks uvicorn logging.
if sys.stdout is None or sys.stderr is None:
    log_dir = BASE_DIR / "data"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / "app.log", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file
    if sys.stderr is None:
        sys.stderr = log_file

from app.main import main

if __name__ == "__main__":
    main(open_window_on_start=True)
