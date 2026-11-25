import json
import os
import re
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from app.config import DATA_DIR
from app.models.schedule import DailySchedule, ScheduleTemplate
from app.models.settings import SystemSettings

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class JsonStore:
    """Thread-safe JSON persistence layer with atomic file replacement."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self._lock = threading.RLock()
        self.data_dir = data_dir
        self.schedules_dir = data_dir / "schedules"
        self.settings_file = data_dir / "settings.json"
        self.templates_file = data_dir / "templates.json"
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.schedules_dir.mkdir(parents=True, exist_ok=True)

    def _atomic_write_json(self, path: Path, payload: object) -> None:
        """Write JSON to a temp file in the same directory and atomically replace target."""
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(serialized)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

    # --- Settings ---
    def load_settings(self) -> SystemSettings:
        with self._lock:
            if not self.settings_file.exists():
                settings = SystemSettings()
                self.save_settings(settings)
                return settings
            data = json.loads(self.settings_file.read_text(encoding="utf-8"))
            return SystemSettings.model_validate(data)

    def save_settings(self, settings: SystemSettings) -> SystemSettings:
        with self._lock:
            self._atomic_write_json(
                self.settings_file, settings.model_dump(mode="json")
            )
            return settings

    # --- Daily Schedules ---
    def _schedule_path(self, date_str: str) -> Path:
        if not _DATE_RE.match(date_str):
            raise ValueError(f"無效的日期格式：{date_str}")
        return self.schedules_dir / f"{date_str}.json"

    def load_schedule(self, date_str: str) -> DailySchedule:
        with self._lock:
            path = self._schedule_path(date_str)
            if not path.exists():
                return DailySchedule(date=date_str)
            data = json.loads(path.read_text(encoding="utf-8"))
            return DailySchedule.model_validate(data)

    def save_schedule(self, schedule: DailySchedule) -> DailySchedule:
        with self._lock:
            schedule.updated_at = datetime.now()
            self._atomic_write_json(
                self._schedule_path(schedule.date),
                schedule.model_dump(mode="json"),
            )
            return schedule

    # --- Templates ---
    def list_templates(self) -> List[ScheduleTemplate]:
        with self._lock:
            if not self.templates_file.exists():
                return []
            raw = json.loads(self.templates_file.read_text(encoding="utf-8"))
            return [ScheduleTemplate.model_validate(item) for item in raw]

    def _save_all_templates(self, templates: List[ScheduleTemplate]) -> None:
        self._atomic_write_json(
            self.templates_file,
            [t.model_dump(mode="json") for t in templates],
        )

    def get_template(self, template_id: str) -> Optional[ScheduleTemplate]:
        with self._lock:
            for tpl in self.list_templates():
                if tpl.id == template_id:
                    return tpl
            return None

    def save_template(self, template: ScheduleTemplate) -> ScheduleTemplate:
        with self._lock:
            templates = self.list_templates()
            template.updated_at = datetime.now()
            updated = False
            for idx, existing in enumerate(templates):
                if existing.id == template.id:
                    templates[idx] = template
                    updated = True
                    break
            if not updated:
                templates.append(template)
            self._save_all_templates(templates)
            return template

    def delete_template(self, template_id: str) -> bool:
        with self._lock:
            templates = self.list_templates()
            new_list = [t for t in templates if t.id != template_id]
            if len(new_list) == len(templates):
                return False
            self._save_all_templates(new_list)
            return True
