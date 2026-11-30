import unittest

from gpx_kml_converter.geo.bbox import (
    bbox_contains_point,
    bbox_from_points,
    bbox_intersects,
    merge_bboxes,
    normalize_bbox,
)
from gpx_kml_converter.geo.geojson import (
    geojson_to_coordinates,
    geojson_to_geometry,
    line_coordinates_to_geojson,
    make_linestring,
    point_to_geojson,
)


class TestBbox(unittest.TestCase):
    def test_bbox_from_points_normalizes_order(self):
        bbox = bbox_from_points([(47.2, 8.2), (47.0, 8.0)])
        self.assertEqual(bbox, (47.0, 8.0, 47.2, 8.2))

    def test_bbox_from_points_empty_is_none(self):
        self.assertIsNone(bbox_from_points([]))

    def test_normalize_bbox_orders_corners(self):
        self.assertEqual(normalize_bbox(2.0, 3.0, 0.0, 1.0), (0.0, 1.0, 2.0, 3.0))

    def test_bbox_intersects_and_contains(self):
        a = (0.0, 0.0, 1.0, 1.0)
        b = (0.5, 0.5, 2.0, 2.0)
        far = (5.0, 5.0, 6.0, 6.0)
        self.assertTrue(bbox_intersects(a, b))
        self.assertFalse(bbox_intersects(a, far))
        self.assertTrue(bbox_contains_point(a, 0.5, 0.5))
        self.assertFalse(bbox_contains_point(a, 2.0, 2.0))

    def test_merge_bboxes_ignores_none(self):
        merged = merge_bboxes([(0.0, 0.0, 1.0, 1.0), None, (2.0, 2.0, 3.0, 3.0)])
        self.assertEqual(merged, (0.0, 0.0, 3.0, 3.0))
        self.assertIsNone(merge_bboxes([None]))


class TestGeoJson(unittest.TestCase):
    def test_line_round_trip_preserves_lat_lon_order(self):
        coordinates = [(47.0, 8.0), (47.1, 8.1)]
        geojson = line_coordinates_to_geojson(coordinates)
        self.assertIn("LineString", geojson)
        self.assertEqual(geojson_to_coordinates(geojson), coordinates)

    def test_point_round_trip(self):
        geojson = point_to_geojson(47.5, 8.5)
        geometry = geojson_to_geometry(geojson)
        self.assertEqual((geometry.y, geometry.x), (47.5, 8.5))

    def test_make_linestring_uses_lon_lat(self):
        line = make_linestring([(47.0, 8.0), (47.1, 8.1)])
        self.assertEqual(list(line.coords), [(8.0, 47.0), (8.1, 47.1)])

    def test_make_linestring_preserves_elevation_when_all_points_have_it(self):
        line = make_linestring([(47.0, 8.0, 100.0), (47.1, 8.1, 150.0)])
        self.assertTrue(line.has_z)
        self.assertEqual(list(line.coords), [(8.0, 47.0, 100.0), (8.1, 47.1, 150.0)])

    def test_make_linestring_drops_elevation_when_any_point_lacks_it(self):
        line = make_linestring([(47.0, 8.0, 100.0), (47.1, 8.1, None)])
        self.assertFalse(line.has_z)
        self.assertEqual(list(line.coords), [(8.0, 47.0), (8.1, 47.1)])

    def test_geojson_round_trip_keeps_elevation_in_geometry(self):
        geojson = line_coordinates_to_geojson([(47.0, 8.0, 100.0), (47.1, 8.1, 150.0)])
        geometry = geojson_to_geometry(geojson)
        self.assertTrue(geometry.has_z)
        # The coordinate reader intentionally returns 2D (lat, lon) tuples.
        self.assertEqual(geojson_to_coordinates(geojson), [(47.0, 8.0), (47.1, 8.1)])


if __name__ == "__main__":
    unittest.main()
