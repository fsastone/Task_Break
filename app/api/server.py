from typing import Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import runtime, schedules, settings, templates
from app.config import APP_TITLE, FRONTEND_DIR
from app.core.scheduler import SchedulerEngine
from app.storage.json_store import JsonStore
from app.storage.presets import COGNITIVE_PRESETS


def create_app(
    store: Optional[JsonStore] = None,
    scheduler: Optional[SchedulerEngine] = None,
    sync_autostart: bool = True,
) -> FastAPI:
    app = FastAPI(title=APP_TITLE, version="0.3.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^http://(127\.0\.0\.1|localhost)(:\d+)?$",
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    app_store = store or JsonStore()
    app_scheduler = scheduler or SchedulerEngine(store=app_store)
    app.state.store = app_store
    app.state.scheduler = app_scheduler
    app.state.sync_autostart = sync_autostart

    app.include_router(schedules.router)
    app.include_router(templates.router)
    app.include_router(settings.router)
    app.include_router(runtime.router)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/presets")
    def get_presets() -> dict:
        return {
            "presets": [p.model_dump(mode="json") for p in COGNITIVE_PRESETS],
        }

    if FRONTEND_DIR.exists():
        for subdir in ("css", "js"):
            sub_path = FRONTEND_DIR / subdir
            if sub_path.exists():
                app.mount(f"/{subdir}", StaticFiles(directory=str(sub_path)), name=subdir)

    @app.get("/", response_class=HTMLResponse)
    def index():
        index_file = FRONTEND_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return HTMLResponse(f"<h1>{APP_TITLE}</h1>")

    return app
