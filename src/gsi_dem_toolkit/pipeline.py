"""
Elevation Pipeline Runner

End-to-end pipeline: download DEM -> compute terrain -> aggregate to zones -> output.
Supports all 47 prefectures and custom bounding boxes.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import geopandas as gpd
from shapely.geometry import box

from .prefectures import PREFECTURE_BBOX
from .tiles import download_dem_bbox
from .terrain import compute_terrain_rasters
from .aggregate import (
    compute_zonal_stats,
    compute_terrain_difficulty_score,
    save_output,
)
from .grid import create_grid_zones

logger = logging.getLogger(__name__)

# Default cache directory (user-local, not project-relative)
_DEFAULT_CACHE = Path.home() / ".cache" / "gsi-dem-toolkit"


def run_pipeline(
    prefecture: str = "tokyo",
    bbox: tuple[float, float, float, float] | None = None,
    zoom: int = 14,
    layer: str = "dem5a_png",
    cell_size_deg: float = 0.005,
    zones_file: str | None = None,
    output_dir: str | Path | None = None,
    max_workers: int = 4,
) -> Path:
    """Run the full elevation pipeline for a prefecture or bounding box.

    Steps:
        1. Download DEM tiles -> GeoTIFF
        2. Compute slope, TRI, and Tobler cost rasters
        3. Create or load polygon zones
        4. Compute zonal statistics
        5. Compute Terrain Difficulty Score
        6. Save as GeoParquet

    Args:
        prefecture: Prefecture name (key in ``PREFECTURE_BBOX``).
        bbox: Custom bounding box (west, south, east, north) in WGS84.
            Overrides prefecture if provided.
        zoom: Tile zoom level (14 for ~10m, 15 for ~5m resolution).
        layer: GSI DEM layer name (e.g. "dem5a_png").
        cell_size_deg: Grid cell size in degrees when no custom zones are
            provided. Default 0.005 (~500m).
        zones_file: Optional path to custom polygon zones file
            (GeoPackage or Shapefile).
        output_dir: Output directory for results. Defaults to
            ``~/.cache/gsi-dem-toolkit/processed``.
        max_workers: Number of parallel download threads.

    Returns:
        Path to the output GeoParquet file containing terrain metrics.

    Raises:
        ValueError: If the prefecture name is not recognized.

    Example:
        >>> from gsi_dem_toolkit import run_pipeline
        >>> output = run_pipeline(prefecture="tokyo", zoom=14)  # doctest: +SKIP
        >>> print(output)  # doctest: +SKIP
        /home/user/.cache/gsi-dem-toolkit/processed/tokyo_terrain_metrics.parquet
    """
    if bbox is None:
        if prefecture not in PREFECTURE_BBOX:
            raise ValueError(f"Unknown prefecture: {prefecture}. Available: {list(PREFECTURE_BBOX.keys())}")
        bbox = PREFECTURE_BBOX[prefecture]

    if output_dir is None:
        output_dir = _DEFAULT_CACHE / "processed"
    output_dir = Path(output_dir)

    raw_dir = _DEFAULT_CACHE / "raw"
    label = prefecture or "custom"

    logger.info(f"=== Elevation Pipeline: {label} ===")
    logger.info(f"  bbox: {bbox}")
    logger.info(f"  zoom: {zoom}, layer: {layer}")

    # Step 1: Download DEM
    dem_path = raw_dir / f"{label}_dem_z{zoom}.tif"
    if dem_path.exists():
        logger.info(f"  DEM already exists: {dem_path}")
    else:
        download_dem_bbox(bbox, zoom=zoom, layer=layer, output_path=dem_path, max_workers=max_workers)

    # Step 2: Compute terrain metrics
    terrain_files = compute_terrain_rasters(dem_path, output_dir=raw_dir)

    # Step 3: Load or create zones
    if zones_file:
        zones = gpd.read_file(zones_file)
        if zones.crs != "EPSG:4326":
            zones = zones.to_crs("EPSG:4326")
        # Clip to bbox
        bbox_poly = box(*bbox)
        zones = zones[zones.intersects(bbox_poly)].copy()
        logger.info(f"  Loaded {len(zones)} zones from {zones_file}")
    else:
        zones = create_grid_zones(bbox, cell_size_deg=cell_size_deg)

    # Step 4: Zonal statistics
    zones = compute_zonal_stats(zones, terrain_files["slope"], terrain_files["tri"])

    # Step 5: Terrain Difficulty Score
    zones = compute_terrain_difficulty_score(zones)

    # Step 6: Save output
    output_path = output_dir / f"{label}_terrain_metrics.parquet"
    save_output(zones, output_path, format="geoparquet")

    # Summary stats
    logger.info(f"\n=== Results for {label} ===")
    logger.info(f"  Zones: {len(zones)}")
    logger.info(f"  Mean slope: {zones['slope_mean'].mean():.1f} deg")
    logger.info(f"  Mean TDS: {zones['terrain_difficulty_score'].mean():.3f}")
    logger.info(f"  Terrain classes: {zones['terrain_class'].value_counts().to_dict()}")
    logger.info(f"  Output: {output_path}")

    return output_path
