"""Tests for elevation statistics and profile extraction from stored geometry."""

import unittest

from gpx_kml_converter.geo.geojson import geometry_to_geojson, make_linestring
from gpx_kml_converter.library.elevation_stats import (
    ElevationStats,
    merge_stats,
    profile_from_geometry_json,
    stats_from_geometry_json,
)


class TestElevationStats(unittest.TestCase):
    def test_unavailable_when_geometry_is_missing(self):
        stats = stats_from_geometry_json(None)
        self.assertFalse(stats.available)
        self.assertIsNone(stats.gain_m)
        self.assertIsNone(stats.min_m)

    def test_unavailable_when_geometry_has_no_z(self):
        stats = stats_from_geometry_json('{"type":"LineString","coordinates":[[8,47],[8.1,47.1]]}')
        self.assertFalse(stats.available)
        self.assertEqual(stats.points_with_elevation, 0)

    def test_gain_loss_and_min_max_from_z_coordinates(self):
        stats = stats_from_geometry_json(
            '{"type":"LineString","coordinates":[[8,47,100],[8.05,47.05,150],[8.1,47.1,120]]}'
        )
        self.assertTrue(stats.available)
        self.assertEqual(stats.gain_m, 50.0)
        self.assertEqual(stats.loss_m, 30.0)
        self.assertEqual(stats.min_m, 100.0)
        self.assertEqual(stats.max_m, 150.0)
        self.assertEqual(stats.points_with_elevation, 3)

    def test_segment_boundary_resets_the_chain(self):
        # A MultiLineString stores each segment separately; the gap between the
        # last point of one segment and the first of the next is never bridged.
        stats = stats_from_geometry_json(
            '{"type":"MultiLineString","coordinates":['
            "[[8,47,100],[8.1,47.1,150]],"
            "[[9,48,400],[9.1,48.1,350]]"
            "]}"
        )
        self.assertTrue(stats.available)
        # +50 in the first segment, -50 in the second; no 150 -> 400 jump.
        self.assertEqual(stats.gain_m, 50.0)
        self.assertEqual(stats.loss_m, 50.0)
        self.assertEqual(stats.points_with_elevation, 4)

    def test_multilinestring_segments_are_not_connected(self):
        stats = stats_from_geometry_json(
            '{"type":"MultiLineString","coordinates":['
            "[[8,47,100],[8.1,47.1,200]],"
            "[[9,48,500],[9.1,48.1,400]]"
            "]}"
        )
        self.assertTrue(stats.available)
        # 100 -> 200 (+100) and 500 -> 400 (-100); the segment gap is ignored.
        self.assertEqual(stats.gain_m, 100.0)
        self.assertEqual(stats.loss_m, 100.0)
        self.assertEqual(stats.min_m, 100.0)
        self.assertEqual(stats.max_m, 500.0)

    def test_merge_combines_available_parts_only(self):
        merged = merge_stats(
            [
                ElevationStats(
                    available=True,
                    gain_m=10.0,
                    loss_m=5.0,
                    min_m=100.0,
                    max_m=120.0,
                    points_with_elevation=2,
                ),
                ElevationStats(),
                ElevationStats(
                    available=True,
                    gain_m=20.0,
                    loss_m=0.0,
                    min_m=90.0,
                    max_m=130.0,
                    points_with_elevation=3,
                ),
            ]
        )
        self.assertTrue(merged.available)
        self.assertEqual(merged.gain_m, 30.0)
        self.assertEqual(merged.loss_m, 5.0)
        self.assertEqual(merged.min_m, 90.0)
        self.assertEqual(merged.max_m, 130.0)
        self.assertEqual(merged.points_with_elevation, 5)

    def test_merge_of_empty_is_unavailable(self):
        self.assertFalse(merge_stats([ElevationStats(), ElevationStats()]).available)

    def test_smoothing_reduces_noise_in_gain_and_loss(self):
        # A steady 500 m descent with strong per-sample oscillation: raw gain/loss
        # are dominated by noise, the smoothed values should reflect the real trend.
        count = 40
        coordinates = []
        for index in range(count):
            elevation = 600.0 - (500.0 * index / (count - 1)) + (20.0 if index % 2 else -20.0)
            coordinates.append((47.0 + index * 0.001, 8.0 + index * 0.001, elevation))
        geometry_json = geometry_to_geojson(make_linestring(coordinates))

        raw_gain = raw_loss = 0.0
        previous = None
        raw_elevations = [elevation for _, _, elevation in coordinates]
        for elevation in raw_elevations:
            if previous is not None:
                delta = elevation - previous
                if delta > 0:
                    raw_gain += delta
                elif delta < 0:
                    raw_loss -= delta
            previous = elevation

        stats = stats_from_geometry_json(geometry_json)
        self.assertTrue(stats.available)
        # Smoothing removes most of the noise-driven gain/loss.
        self.assertLess(stats.gain_m, raw_gain * 0.5)
        self.assertLess(stats.loss_m, raw_loss * 0.5)
        # The net change still reflects the real ~500 m descent (edge clamping of
        # the moving average introduces a small deviation).
        self.assertAlmostEqual(stats.gain_m - stats.loss_m, -500.0, delta=150.0)
        # Min/max stay on the raw samples (true extremes).
        self.assertAlmostEqual(stats.min_m, min(raw_elevations), delta=1e-6)
        self.assertAlmostEqual(stats.max_m, max(raw_elevations), delta=1e-6)


class TestElevationProfile(unittest.TestCase):
    def test_profile_empty_without_geometry(self):
        self.assertEqual(profile_from_geometry_json(None), [])

    def test_profile_keeps_segments_separate(self):
        segments = profile_from_geometry_json(
            '{"type":"MultiLineString","coordinates":['
            "[[8,47,100],[8.1,47.1,200]],"
            "[[9,48,500],[9.1,48.1,600]]"
            "]}"
        )
        self.assertEqual(len(segments), 2)
        # Each segment restarts its cumulative distance at zero.
        self.assertEqual(segments[0]["samples"][0]["distance"], 0.0)
        self.assertEqual(segments[1]["samples"][0]["distance"], 0.0)
        self.assertEqual(segments[0]["samples"][1]["elevation"], 200.0)
        self.assertGreater(segments[0]["samples"][1]["distance"], 0.0)

    def test_profile_preserves_missing_elevation_as_none(self):
        segments = profile_from_geometry_json(
            '{"type":"LineString","coordinates":[[8,47],[8.1,47.1]]}'
        )
        self.assertIsNone(segments[0]["samples"][0]["elevation"])
        self.assertIsNone(segments[0]["samples"][1]["elevation"])

    def test_profile_samples_carry_lat_lon_for_locating(self):
        segments = profile_from_geometry_json(
            '{"type":"LineString","coordinates":[[8,47,100],[8.1,47.1,200]]}'
        )
        # GeoJSON is [lon, lat, elevation]; samples expose lat/lon for the map.
        self.assertEqual(segments[0]["samples"][0]["lat"], 47.0)
        self.assertEqual(segments[0]["samples"][0]["lon"], 8.0)
        self.assertEqual(segments[0]["samples"][1]["lat"], 47.1)
        self.assertEqual(segments[0]["samples"][1]["lon"], 8.1)


if __name__ == "__main__":
    unittest.main()
