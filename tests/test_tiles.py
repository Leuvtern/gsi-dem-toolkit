"""Tests for tile coordinate math and DEM PNG decoding (no network)."""
import io
import math

import numpy as np
import pytest
from PIL import Image

from gsi_dem_toolkit.tiles import (
    decode_dem_png,
    get_tiles_for_bbox,
    lat_lon_to_tile,
    tile_bounds,
)


class TestLatLonToTile:
    def test_tokyo_station_zoom_14(self):
        """Known value: Tokyo Station (35.6812, 139.7671) at zoom 14."""
        x, y = lat_lon_to_tile(35.6812, 139.7671, 14)
        # Expected values from standard slippy map formula
        assert x == 14552
        assert y == 6451

    def test_zoom_zero_single_tile(self):
        """At zoom 0 the whole world is one tile."""
        x, y = lat_lon_to_tile(35.0, 139.0, 0)
        assert x == 0
        assert y == 0

    def test_different_hemispheres(self):
        """Negative lat/lon should still produce valid tile indices."""
        x, y = lat_lon_to_tile(-33.8688, 151.2093, 10)  # Sydney
        assert x >= 0
        assert y >= 0


class TestTileBounds:
    def test_round_trip_contains_original_point(self):
        """lat_lon_to_tile -> tile_bounds should enclose the original point."""
        lat, lon, zoom = 35.6812, 139.7671, 14
        x, y = lat_lon_to_tile(lat, lon, zoom)
        west, south, east, north = tile_bounds(x, y, zoom)
        assert west <= lon <= east, f"lon {lon} not in [{west}, {east}]"
        assert south <= lat <= north, f"lat {lat} not in [{south}, {north}]"

    def test_tile_has_positive_area(self):
        west, south, east, north = tile_bounds(14552, 6451, 14)
        assert east > west
        assert north > south

    def test_adjacent_tiles_share_edge(self):
        """Tile (x, y) east edge should equal tile (x+1, y) west edge."""
        w1, _, e1, _ = tile_bounds(100, 100, 10)
        w2, _, _, _ = tile_bounds(101, 100, 10)
        assert e1 == pytest.approx(w2, abs=1e-10)


class TestDecodeDemPng:
    @staticmethod
    def _elevation_to_rgb(elevation_m: float) -> tuple[int, int, int]:
        """Encode an elevation (meters) to GSI RGB representation."""
        elevation_cm = int(round(elevation_m * 100))
        if elevation_cm < 0:
            raw = elevation_cm + (1 << 24)
        else:
            raw = elevation_cm
        r = (raw >> 16) & 0xFF
        g = (raw >> 8) & 0xFF
        b = raw & 0xFF
        return r, g, b

    def _make_dem_png(self, elevations: list[list[float]]) -> bytes:
        """Create a PNG encoding a 2D array of elevations using GSI format."""
        rows = len(elevations)
        cols = len(elevations[0])
        img = Image.new("RGB", (cols, rows))
        pixels = img.load()
        for y in range(rows):
            for x in range(cols):
                pixels[x, y] = self._elevation_to_rgb(elevations[y][x])
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def test_known_elevations(self):
        """2x2 PNG with known elevations: 0m, 100m, 500m, 1234.56m."""
        elevations = [
            [0.0, 100.0],
            [500.0, 1234.56],
        ]
        png_bytes = self._make_dem_png(elevations)
        result = decode_dem_png(png_bytes)
        assert result.shape == (2, 2)
        assert result[0, 0] == pytest.approx(0.0, abs=0.01)
        assert result[0, 1] == pytest.approx(100.0, abs=0.01)
        assert result[1, 0] == pytest.approx(500.0, abs=0.01)
        assert result[1, 1] == pytest.approx(1234.56, abs=0.01)

    def test_negative_elevation(self):
        """Negative elevations (below sea level) should decode correctly."""
        elevations = [[-10.0, -50.0]]
        png_bytes = self._make_dem_png(elevations)
        result = decode_dem_png(png_bytes)
        assert result[0, 0] == pytest.approx(-10.0, abs=0.01)
        assert result[0, 1] == pytest.approx(-50.0, abs=0.01)

    def test_nodata_pixel(self):
        """RGB encoding of 2^23 (0x800000) should become NaN."""
        # raw = 2^23 = 8388608 → R=128, G=0, B=0
        img = Image.new("RGB", (1, 1))
        img.putpixel((0, 0), (128, 0, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        result = decode_dem_png(buf.getvalue())
        assert np.isnan(result[0, 0])

    def test_output_dtype_is_float32(self):
        elevations = [[42.0]]
        png_bytes = self._make_dem_png(elevations)
        result = decode_dem_png(png_bytes)
        assert result.dtype == np.float32


class TestGetTilesForBbox:
    def test_small_bbox_returns_tiles(self):
        tiles = get_tiles_for_bbox((139.7, 35.6, 139.8, 35.7), 14)
        assert len(tiles) > 0

    def test_correct_tile_count(self):
        """For a small bbox, verify expected grid dimensions."""
        bbox = (139.76, 35.67, 139.78, 35.69)
        tiles = get_tiles_for_bbox(bbox, 14)
        # Calculate expected count from tile range
        x_min, y_min = lat_lon_to_tile(35.69, 139.76, 14)  # NW
        x_max, y_max = lat_lon_to_tile(35.67, 139.78, 14)  # SE
        expected = (x_max - x_min + 1) * (y_max - y_min + 1)
        assert len(tiles) == expected

    def test_tiles_are_unique(self):
        tiles = get_tiles_for_bbox((139.7, 35.6, 139.8, 35.7), 14)
        assert len(tiles) == len(set(tiles))

    def test_all_tiles_cover_bbox(self):
        """All returned tiles should overlap the query bbox."""
        bbox = (139.7, 35.6, 139.8, 35.7)
        tiles = get_tiles_for_bbox(bbox, 14)
        for x, y in tiles:
            w, s, e, n = tile_bounds(x, y, 14)
            # Tile must overlap the bbox (not be completely outside)
            assert not (e < bbox[0] or w > bbox[2] or n < bbox[1] or s > bbox[3])
