"""FastAPI application factory for the local gpx-kml-converter web UI.

The application is local-first: it serves the browser UI and a small JSON API
from the same process. All persistence goes through the central SQLite library.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from gpx_kml_converter.config.settings import Settings, load_settings
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.gui.routes import export as export_routes
from gpx_kml_converter.gui.routes import health, library, selection
from gpx_kml_converter.gui.routes import map as map_routes
from gpx_kml_converter.gui.routes import settings as settings_routes
from gpx_kml_converter.gui.templating import BASE_DIR


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize the library schema and close the startup connection."""
    app.state.database.connect()
    yield
    # A background indexing thread may still hold the shared connection;
    # let it finish before closing so shutdown cannot corrupt it.
    job = getattr(app.state, "index_job", None)
    thread = job.get("thread") if job else None
    if thread is not None:
        thread.join()
    app.state.database.close()


class NoCacheStaticFiles(StaticFiles):
    """Serve local static assets with revalidation.

    Revalidating on every request prevents a stale cached stylesheet from hiding
    template or style changes until a hard reload.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the local FastAPI application.

    Args:
        settings: Optional web settings. Defaults are resolved from the
            platform-specific application directories.
    """
    settings = settings or load_settings()
    settings.ensure_directories()

    app = FastAPI(
        title="gpx-kml-converter",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.database = WorkspaceDatabase(settings.workspace_path())
    # Background indexing job state (see gui.routes.settings._index_job).
    app.state.index_job = None

    def _default_elevation_provider():
        from gpx_kml_converter.core.elevation import SRTMElevationProvider

        return SRTMElevationProvider(logging.getLogger("gpx_kml_converter.elevation"))

    # Overridable in tests so the enrichment endpoint can run without SRTM data.
    app.state.elevation_provider_factory = _default_elevation_provider

    app.mount("/static", NoCacheStaticFiles(directory=str(BASE_DIR / "static")), name="static")
    app.include_router(health.router)
    app.include_router(library.router)
    app.include_router(map_routes.router)
    app.include_router(selection.router)
    app.include_router(export_routes.router)
    app.include_router(settings_routes.router)

    @app.get("/", response_class=HTMLResponse)
    def index() -> RedirectResponse:
        """Send the browser to the library workspace."""
        return RedirectResponse("/library", status_code=307)

    return app


__all__ = ["BASE_DIR", "create_app"]
