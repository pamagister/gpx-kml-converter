"""Health and lifecycle endpoints for local diagnostics."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from gpx_kml_converter.db.schema import read_version

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    """Report process and library health for local diagnostics."""
    connection = request.app.state.database.connect()
    return {
        "ok": True,
        "service": "gpx-kml-converter",
        "schema_version": read_version(connection),
    }


@router.post("/shutdown")
async def shutdown(request: Request) -> JSONResponse:
    """Ask the local uvicorn server to exit.

    The endpoint is only available when the CLI started uvicorn and stored its
    server instance on the application state.
    """
    server = getattr(request.app.state, "server", None)
    if server is None:
        return JSONResponse(
            {
                "stopping": False,
                "message": "The server was not started by the CLI and cannot "
                "be stopped from the browser.",
            },
            status_code=503,
        )
    server.should_exit = True
    return JSONResponse({"stopping": True})
