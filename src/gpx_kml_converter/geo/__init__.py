"""Geospatial helpers: bounding boxes and GeoJSON (de)serialization.

These utilities are shared by the library indexer and the spatial query service.
All public coordinates use ``(latitude, longitude)`` ordering to match GPX/KML,
while GeoJSON uses the RFC 7946 ``[longitude, latitude]`` ordering internally.
"""

from gpx_kml_converter.geo.bbox import (
    BBox,
    bbox_contains_point,
    bbox_from_geometry,
    bbox_from_points,
    bbox_intersects,
    merge_bboxes,
    normalize_bbox,
)
from gpx_kml_converter.geo.geojson import (
    geojson_to_coordinates,
    geojson_to_geometry,
    geometry_to_geojson,
    line_coordinates_to_geojson,
    make_linestring,
    make_multilinestring,
    make_point,
    point_to_geojson,
)

__all__ = [
    "BBox",
    "bbox_contains_point",
    "bbox_from_geometry",
    "bbox_from_points",
    "bbox_intersects",
    "geojson_to_coordinates",
    "geojson_to_geometry",
    "geometry_to_geojson",
    "line_coordinates_to_geojson",
    "make_linestring",
    "make_multilinestring",
    "make_point",
    "merge_bboxes",
    "normalize_bbox",
    "point_to_geojson",
]
