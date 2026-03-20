"""Tests for grid zone generation (no network)."""
import math
import re

import geopandas as gpd
import pytest
from shapely.geometry import box
from shapely.ops import unary_union

from gsi_dem_toolkit.grid import create_grid_zones


SMALL_BBOX = (139.70, 35.60, 139.72, 35.62)  # 0.02° x 0.02°


def _expected_cell_count(bbox, cell_size_deg):
    """Replicate the grid generation loop to count cells, matching FP behavior."""
    west, south, east, north = bbox
    count = 0
    y = south
    while y < north:
        x = west
        while x < east:
            count += 1
            x += cell_size_deg
        y += cell_size_deg
    return count


class TestCreateGridZones:
    def test_correct_cell_count(self):
        """Cell count should match the stepping loop in create_grid_zones."""
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        expected = _expected_cell_count(SMALL_BBOX, 0.01)
        assert len(grid) == expected

    def test_output_has_grid_id(self):
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        assert "grid_id" in grid.columns

    def test_grid_id_format(self):
        """Grid IDs should match pattern R####C####."""
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        pattern = re.compile(r"^R\d{4}C\d{4}$")
        for gid in grid["grid_id"]:
            assert pattern.match(gid), f"Bad grid_id format: {gid}"

    def test_grid_ids_are_unique(self):
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        assert len(grid["grid_id"].unique()) == len(grid)

    def test_crs_is_4326(self):
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        assert grid.crs.to_epsg() == 4326

    def test_cells_cover_bbox(self):
        """Union of all grid cells should cover the entire bbox."""
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        bbox_poly = box(*SMALL_BBOX)
        grid_union = unary_union(grid.geometry.tolist())
        # The bbox should be almost entirely within the grid union
        coverage = bbox_poly.intersection(grid_union).area / bbox_poly.area
        assert coverage > 0.999

    def test_larger_bbox_produces_more_cells(self):
        small = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        big_bbox = (139.70, 35.60, 139.80, 35.70)  # 10x larger
        big = create_grid_zones(big_bbox, cell_size_deg=0.01)
        assert len(big) > len(small)

    def test_default_cell_size(self):
        """Default cell_size_deg=0.005 — cell count should match stepping loop."""
        grid = create_grid_zones(SMALL_BBOX)
        expected = _expected_cell_count(SMALL_BBOX, 0.005)
        assert len(grid) == expected

    def test_cells_are_non_overlapping(self):
        """Individual cell areas should sum to approximately the union area."""
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.005)
        individual_area = grid.geometry.area.sum()
        union_area = unary_union(grid.geometry.tolist()).area
        assert individual_area == pytest.approx(union_area, rel=0.001)

    def test_grid_id_starts_at_zero(self):
        grid = create_grid_zones(SMALL_BBOX, cell_size_deg=0.01)
        assert "R0000C0000" in grid["grid_id"].values
