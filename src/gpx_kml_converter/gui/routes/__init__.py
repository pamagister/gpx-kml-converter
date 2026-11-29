"""FastAPI route modules for the local web application."""

from gpx_kml_converter.gui.routes import health, library
from gpx_kml_converter.gui.routes import map as map_routes

__all__ = ["health", "library", "map_routes"]
