"""Elevation statistics and profile extraction from stored line geometry.

Elevation is stored as the third (z) coordinate of a 3D GeoJSON line. Freshly
indexed artifacts are 2D and only gain elevation after the manual ``elevate``
action, so every helper here distinguishes *unavailable* elevation from a real
zero. Gain/loss use the simplest deterministic definition supported by the data:
the sum of positive and negative elevation differences between consecutive
points that both carry elevation, accumulated per segment so that gaps between
segments never contribute an artificial connecting distance.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Default centered moving-average window (in samples) applied to elevation
#: before gain/loss are accumulated. Noise in GPS/SRTM elevation is largely
#: per-sample jitter, so averaging over a fixed number of samples suppresses it
#: regardless of the physical point spacing. The window is deliberately odd so
#: the average stays centered on each sample.
SMOOTH_WINDOW = 15


#: Elevation statistics for a selection or a single line artifact.
#:
#: ``available`` is True only when at least one point carried elevation. When it
#: is False the numeric fields are ``None`` so callers can tell missing data
#: apart from a genuine zero.
@dataclass(frozen=True)
class ElevationStats:
    """Aggregate elevation metrics derived from available z-coordinates."""

    available: bool = False
    gain_m: float | None = None
    loss_m: float | None = None
    min_m: float | None = None
    max_m: float | None = None
    points_with_elevation: int = 0

    def as_dict(self) -> dict:
        """Return a JSON-serializable representation."""
        return {
            "available": self.available,
            "gain_m": self.gain_m,
            "loss_m": self.loss_m,
            "min_m": self.min_m,
            "max_m": self.max_m,
            "points_with_elevation": self.points_with_elevation,
        }


@dataclass
class _Accumulator:
    """Mutable accumulator used while walking segment coordinates."""

    gain: float = 0.0
    loss: float = 0.0
    minimum: float | None = None
    maximum: float | None = None
    points: int = 0
    previous: float | None = None

    def add(self, elevation: float | None) -> None:
        """Fold one point's elevation into the running totals."""
        if elevation is None:
            # A missing sample breaks the chain so no artificial delta is added.
            self.previous = None
            return
        self.points += 1
        self.minimum = elevation if self.minimum is None else min(self.minimum, elevation)
        self.maximum = elevation if self.maximum is None else max(self.maximum, elevation)
        if self.previous is not None:
            delta = elevation - self.previous
            if delta > 0:
                self.gain += delta
            elif delta < 0:
                self.loss += -delta
        self.previous = elevation

    def finalize(self) -> ElevationStats:
        """Return immutable statistics, or an unavailable result when empty."""
        if self.points == 0:
            return ElevationStats()
        return ElevationStats(
            available=True,
            gain_m=self.gain,
            loss_m=self.loss,
            min_m=self.minimum,
            max_m=self.maximum,
            points_with_elevation=self.points,
        )


def _iter_segments(geometry) -> list[list[tuple]]:
    """Return the coordinate lists of a LineString/MultiLineString geometry."""
    if geometry is None or geometry.is_empty:
        return []
    geom_type = getattr(geometry, "geom_type", None)
    if geom_type == "MultiLineString":
        return [list(part.coords) for part in geometry.geoms]
    if geom_type == "LineString":
        return [list(geometry.coords)]
    return []


def _coordinate_elevation(coordinate: tuple) -> float | None:
    """Return the elevation stored as a third coordinate, if present."""
    if len(coordinate) > 2 and coordinate[2] is not None:
        return float(coordinate[2])
    return None


def _smooth(values: list[float | None], window: int = SMOOTH_WINDOW) -> list[float | None]:
    """Return a centered moving average of ``values`` (``None`` gaps preserved).

    A fixed sample count is used rather than a physical distance because the
    noise being removed is per-sample jitter: averaging ``window`` neighbours
    suppresses it no matter how densely or sparsely the track was sampled. The
    window is clamped at the ends so the series length is unchanged, which keeps
    distances and click-to-locate positions intact.
    """
    if window <= 1 or len(values) < window:
        # Too few samples to average a full window without flattening the series.
        return list(values)
    half = window // 2
    count = len(values)
    smoothed: list[float | None] = []
    for index in range(count):
        low = max(0, index - half)
        high = min(count, index + half + 1)
        window_values = [value for value in values[low:high] if value is not None]
        if window_values:
            smoothed.append(sum(window_values) / len(window_values))
        else:
            smoothed.append(None)
    return smoothed


def stats_from_geometry(geometry) -> ElevationStats:
    """Compute elevation statistics from a shapely line geometry.

    Elevation is smoothed with a centered moving average (see :data:`SMOOTH_WINDOW`)
    before gain/loss are accumulated so that per-sample noise does not inflate the
    totals. The reported minimum/maximum still come from the raw samples so the
    range reflects the true extremes.
    """
    accumulator = _Accumulator()
    raw_minimum: float | None = None
    raw_maximum: float | None = None
    for segment in _iter_segments(geometry):
        # Reset the chain at each segment boundary so gaps are not bridged.
        accumulator.previous = None
        elevations = [_coordinate_elevation(coordinate) for coordinate in segment]
        for value in elevations:
            if value is None:
                continue
            raw_minimum = value if raw_minimum is None else min(raw_minimum, value)
            raw_maximum = value if raw_maximum is None else max(raw_maximum, value)
        for elevation in _smooth(elevations):
            accumulator.add(elevation)
    stats = accumulator.finalize()
    if stats.available:
        return ElevationStats(
            available=True,
            gain_m=stats.gain_m,
            loss_m=stats.loss_m,
            min_m=raw_minimum,
            max_m=raw_maximum,
            points_with_elevation=stats.points_with_elevation,
        )
    return stats


def merge_stats(stats: list[ElevationStats]) -> ElevationStats:
    """Combine per-artifact statistics into one selection-wide result."""
    available = [item for item in stats if item.available]
    if not available:
        return ElevationStats()
    gains = [item.gain_m for item in available if item.gain_m is not None]
    losses = [item.loss_m for item in available if item.loss_m is not None]
    minimums = [item.min_m for item in available if item.min_m is not None]
    maximums = [item.max_m for item in available if item.max_m is not None]
    return ElevationStats(
        available=True,
        gain_m=sum(gains) if gains else None,
        loss_m=sum(losses) if losses else None,
        min_m=min(minimums) if minimums else None,
        max_m=max(maximums) if maximums else None,
        points_with_elevation=sum(item.points_with_elevation for item in available),
    )


def stats_from_geometry_json(geometry_json: str | None) -> ElevationStats:
    """Compute elevation statistics from a stored GeoJSON string."""
    if not geometry_json:
        return ElevationStats()
    from shapely import from_geojson

    try:
        geometry = from_geojson(geometry_json)
    except (ValueError, TypeError):
        return ElevationStats()
    return stats_from_geometry(geometry)


def profile_from_geometry_json(geometry_json: str | None) -> list[dict]:
    """Return per-segment profile samples for lightweight SVG rendering.

    Each segment is a list of ``{"distance": meters, "elevation": meters,
    "lat": degrees, "lon": degrees}`` samples. Distance is measured cumulatively
    within a segment using the stored point spacing so segment gaps are never
    connected. Points without elevation are kept with ``elevation`` set to
    ``None`` so the view can show gaps instead of inventing values. The
    ``lat``/``lon`` fields let the view locate a clicked sample on the map.
    """
    if not geometry_json:
        return []
    from shapely import from_geojson

    try:
        geometry = from_geojson(geometry_json)
    except (ValueError, TypeError):
        return []

    segments: list[dict] = []
    for coordinates in _iter_segments(geometry):
        # Smooth the elevation series for display; distance and position stay on
        # the raw samples so click-to-locate remains accurate.
        elevations = _smooth([_coordinate_elevation(coordinate) for coordinate in coordinates])
        samples: list[dict] = []
        cumulative = 0.0
        previous: tuple | None = None
        for index, coordinate in enumerate(coordinates):
            if previous is not None:
                cumulative += _planar_distance(previous, coordinate)
            samples.append(
                {
                    "distance": cumulative,
                    "elevation": elevations[index],
                    # Keep the geographic position so the view can locate a
                    # clicked profile point on the map.
                    "lat": coordinate[1],
                    "lon": coordinate[0],
                }
            )
            previous = coordinate
        segments.append({"samples": samples})
    return segments


def _planar_distance(first: tuple, second: tuple) -> float:
    """Return an approximate meter distance between two lon/lat coordinates."""
    import math

    lon1, lat1 = first[0], first[1]
    lon2, lat2 = second[0], second[1]
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    return 6_371_000 * 2 * math.asin(math.sqrt(a))
