"""
Grid Zone Generation

Creates regular grids of square polygons for terrain analysis.
Useful when no administrative or custom polygon boundaries are available.
"""
from __future__ import annotations

import logging

import geopandas as gpd
from shapely.geometry import box

logger = logging.getLogger(__name__)


def create_grid_zones(
    bbox: tuple[float, float, float, float],
    cell_size_deg: float = 0.005,  # ~500m
) -> gpd.GeoDataFrame:
    """Create a regular grid of square polygons covering a bounding box.

    Default cell size ~500m (0.005 deg) to approximate MGRS 500m grid.
    Each cell is assigned a unique grid_id of the form ``R0000C0000``
    (row/column zero-padded to 4 digits).

    Args:
        bbox: (west, south, east, north) in WGS84.
        cell_size_deg: Grid cell size in degrees. Default 0.005 (~500m
            at mid-latitudes in Japan).

    Returns:
        GeoDataFrame with ``grid_id`` column and polygon geometries in
        EPSG:4326.

    Example:
        >>> grid = create_grid_zones((139.7, 35.6, 139.8, 35.7), cell_size_deg=0.01)
        >>> len(grid) > 0
        True
        >>> "grid_id" in grid.columns
        True
    """
    west, south, east, north = bbox
    cells = []
    grid_ids = []

    y = south
    row = 0
    while y < north:
        x = west
        col = 0
        while x < east:
            cell = box(x, y, min(x + cell_size_deg, east), min(y + cell_size_deg, north))
            cells.append(cell)
            grid_ids.append(f"R{row:04d}C{col:04d}")
            x += cell_size_deg
            col += 1
        y += cell_size_deg
        row += 1

    gdf = gpd.GeoDataFrame({"grid_id": grid_ids, "geometry": cells}, crs="EPSG:4326")
    logger.info(f"Created {len(gdf)} grid zones ({cell_size_deg:.4f} deg ~ {cell_size_deg * 111000:.0f}m)")
    return gdf
