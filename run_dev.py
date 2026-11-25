"""Development entrypoint with console logging."""

import argparse
from app.main import main

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run Asymmetric Time-Block & Exercise Snack Scheduler"
    )
    parser.add_argument(
        "--tray-only",
        action="store_true",
        help="Start silently in system tray without opening the UI window",
    )
    args = parser.parse_args()
    main(open_window_on_start=not args.tray_only)
