import tempfile
import unittest
import zipfile
from pathlib import Path

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.library.archive import is_archive, list_archive_members


def _write_gpx(path: Path, name: str) -> None:
    gpx = GPX()
    track = GPXTrack(name=name)
    segment = GPXTrackSegment()
    segment.points.extend(
        [
            GPXTrackPoint(latitude=47.0, longitude=8.0),
            GPXTrackPoint(latitude=47.1, longitude=8.1),
        ]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    path.write_text(gpx.to_xml(), encoding="utf-8")


class TestArchive(unittest.TestCase):
    def test_is_archive_recognizes_extensions(self):
        self.assertTrue(is_archive(Path("a.zip")))
        self.assertTrue(is_archive(Path("a.kmz")))
        self.assertFalse(is_archive(Path("a.gpx")))

    def test_list_members_returns_only_gpx_and_kml(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            gpx_path = root / "hike.gpx"
            _write_gpx(gpx_path, "Hike")
            kml_path = root / "place.kml"
            kml_path.write_text("<kml></kml>", encoding="utf-8")
            readme = root / "readme.txt"
            readme.write_text("hello", encoding="utf-8")
            archive = root / "bundle.zip"
            with zipfile.ZipFile(archive, "w") as zip_file:
                zip_file.write(gpx_path, "trails/hike.gpx")
                zip_file.write(kml_path, "places/place.kml")
                zip_file.write(readme, "readme.txt")

            members = list_archive_members(archive)
            names = [member["name"] for member in members]
            self.assertEqual(names, ["trails/hike.gpx", "places/place.kml"])
            self.assertTrue(all(member["size"] > 0 for member in members))

    def test_non_archive_returns_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "walk.gpx"
            _write_gpx(path, "Walk")
            self.assertEqual(list_archive_members(path), [])

    def test_corrupt_archive_returns_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "broken.zip"
            path.write_bytes(b"not a zip")
            self.assertEqual(list_archive_members(path), [])


if __name__ == "__main__":
    unittest.main()
