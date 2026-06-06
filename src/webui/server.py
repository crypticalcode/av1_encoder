"""FastAPI app factory and the ``av1-web`` console-script entry point."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import db, settings
from .routes import config as config_routes
from .routes import files as files_routes
from .routes import jobs as jobs_routes
from .routes import preview as preview_routes
from .routes import setup as setup_routes
from .routes import stream as stream_routes
from .routes import wizard as wizard_routes

_STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    db.init_db()
    app = FastAPI(title="AV1 Encoder Web UI")
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    # config/wizard routers first so /jobs/new, /start, /setup win over /jobs/{job_id:int}.
    app.include_router(setup_routes.router)
    app.include_router(wizard_routes.router)
    app.include_router(files_routes.router)
    app.include_router(config_routes.router)
    app.include_router(jobs_routes.router)
    app.include_router(stream_routes.router)
    app.include_router(preview_routes.router)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(
        "webui.server:create_app",
        factory=True,
        host=settings.host(),
        port=settings.port(),
        reload=False,
    )


if __name__ == "__main__":
    main()
