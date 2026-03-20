"""
Zonal Statistics Aggregation

Aggregates terrain raster metrics to polygon zones (zipcode boundaries,
census small districts, MGRS grids, etc.) and computes a composite
Terrain Difficulty Score (TDS).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Dict

import numpy as np
import geopandas as gpd
import pandas as pd
from rasterstats import zonal_stats

logger = logging.getLogger(__name__)


# --- Custom zonal stat functions ---

def _pct_steep_5(x):
    """Percent of area with slope > 5 degrees (~8.7% grade)."""
    if x.count() == 0:
        return np.nan
    return float(np.ma.sum(x > 5) / x.count() * 100)


def _pct_steep_10(x):
    """Percent of area with slope > 10 degrees (~17.6% grade)."""
    if x.count() == 0:
        return np.nan
    return float(np.ma.sum(x > 10) / x.count() * 100)


def _tobler_cost(x):
    """Mean inverse Tobler walking speed (minutes/km).

    Tobler: speed = 6 * exp(-3.5 * |gradient + 0.05|)
    Cost = 60 / speed (minutes per km)
    """
    if x.count() == 0:
        return np.nan
    grad = np.ma.tan(np.radians(x))
    speed = 6.0 * np.exp(-3.5 * np.abs(grad + 0.05))
    speed = np.ma.clip(speed, 0.1, 6.0)  # avoid division issues
    cost = 60.0 / speed
    return float(np.ma.mean(cost))


def compute_zonal_stats(
    zones: gpd.GeoDataFrame,
    slope_raster: str | Path,
    tri_raster: str | Path,
    zone_id_col: str | None = None,
) -> gpd.GeoDataFrame:
    """Compute terrain zonal statistics for polygon zones.

    Calculates slope statistics (mean, max, std, median, p90), percentage
    of steep terrain, Tobler walking cost, and TRI statistics for each
    polygon zone.

    Args:
        zones: GeoDataFrame with polygon geometries.
        slope_raster: Path to slope GeoTIFF (degrees).
        tri_raster: Path to TRI GeoTIFF (meters).
        zone_id_col: Optional column name to use as zone identifier.

    Returns:
        GeoDataFrame with terrain metric columns added:
        slope_mean, slope_max, slope_std, slope_median, slope_p90,
        pct_steep_5deg, pct_steep_10deg, tobler_cost_min_per_km,
        tri_mean, tri_max, pixel_count.

    Example:
        >>> import geopandas as gpd
        >>> zones = gpd.read_file("zones.gpkg")  # doctest: +SKIP
        >>> result = compute_zonal_stats(zones, "slope.tif", "tri.tif")  # doctest: +SKIP
        >>> "slope_mean" in result.columns
        True
    """
    logger.info(f"Computing zonal stats for {len(zones)} zones...")

    # Slope statistics
    slope_stats = zonal_stats(
        zones,
        str(slope_raster),
        stats=["mean", "max", "std", "median", "percentile_90"],
        add_stats={
            "pct_steep_5deg": _pct_steep_5,
            "pct_steep_10deg": _pct_steep_10,
            "tobler_cost_min_per_km": _tobler_cost,
        },
        all_touched=True,
        nodata=np.nan,
    )
    slope_df = pd.DataFrame(slope_stats).rename(columns={
        "mean": "slope_mean",
        "max": "slope_max",
        "std": "slope_std",
        "median": "slope_median",
        "percentile_90": "slope_p90",
    })

    # TRI statistics
    tri_stats = zonal_stats(
        zones,
        str(tri_raster),
        stats=["mean", "max"],
        all_touched=True,
        nodata=np.nan,
    )
    tri_df = pd.DataFrame(tri_stats).rename(columns={
        "mean": "tri_mean",
        "max": "tri_max",
    })

    # Merge stats into zones
    result = zones.copy()
    for col in slope_df.columns:
        result[col] = slope_df[col].values
    for col in tri_df.columns:
        result[col] = tri_df[col].values

    # Pixel count for data quality check
    count_stats = zonal_stats(zones, str(slope_raster), stats=["count"], all_touched=True, nodata=np.nan)
    result["pixel_count"] = pd.DataFrame(count_stats)["count"].values

    logger.info(f"  Zones with data: {(result['pixel_count'] > 0).sum()}/{len(result)}")

    return result


def compute_terrain_difficulty_score(
    gdf: gpd.GeoDataFrame,
    weights: dict[str, float] | None = None,
) -> gpd.GeoDataFrame:
    """Compute composite Terrain Difficulty Score (TDS).

    TDS = weighted sum of min-max-normalized terrain metrics.
    Score range: 0 (flat) to 1 (extremely difficult terrain).

    Args:
        gdf: GeoDataFrame with terrain metric columns from
            ``compute_zonal_stats()``.
        weights: Optional custom weights dict mapping column names to
            weights (must sum to 1.0). Defaults to a balanced weighting
            of slope, steepness, Tobler cost, slope variability, and TRI.

    Returns:
        GeoDataFrame with ``terrain_difficulty_score`` (float 0-1) and
        ``terrain_class`` (categorical: Flat / Mild / Moderate / Difficult
        / Very Difficult) columns added.

    Example:
        >>> scored = compute_terrain_difficulty_score(zonal_gdf)  # doctest: +SKIP
        >>> scored["terrain_class"].value_counts()  # doctest: +SKIP
        Moderate         42
        Mild             38
        Difficult        12
        ...
    """
    if weights is None:
        weights = {
            "slope_mean": 0.30,
            "pct_steep_10deg": 0.25,
            "tobler_cost_min_per_km": 0.25,
            "slope_std": 0.10,
            "tri_mean": 0.10,
        }

    result = gdf.copy()

    # Min-max normalize each component across all zones
    normalized = {}
    for col in weights:
        vals = result[col].astype(float)
        vmin, vmax = vals.min(), vals.max()
        if vmax > vmin:
            normalized[col] = (vals - vmin) / (vmax - vmin)
        else:
            normalized[col] = pd.Series(0.0, index=result.index)

    # Weighted sum
    tds = sum(normalized[col] * w for col, w in weights.items())
    result["terrain_difficulty_score"] = tds.round(4)

    # Classification
    result["terrain_class"] = pd.cut(
        result["terrain_difficulty_score"],
        bins=[-0.001, 0.15, 0.35, 0.55, 0.75, 1.001],
        labels=["Flat", "Mild", "Moderate", "Difficult", "Very Difficult"],
    )

    logger.info(f"  TDS distribution: {result['terrain_class'].value_counts().to_dict()}")

    return result


def save_output(
    gdf: gpd.GeoDataFrame,
    output_path: str | Path,
    format: str = "geoparquet",
) -> Path:
    """Save GeoDataFrame with terrain metrics.

    Args:
        gdf: GeoDataFrame with terrain metrics.
        output_path: Output file path.
        format: Output format, either "geoparquet" or "gpkg".

    Returns:
        Path to the saved file.

    Raises:
        ValueError: If format is not "geoparquet" or "gpkg".

    Example:
        >>> save_output(gdf, "output.parquet")  # doctest: +SKIP
        PosixPath('output.parquet')
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if format == "geoparquet":
        gdf.to_parquet(output_path)
    elif format == "gpkg":
        gdf.to_file(output_path, driver="GPKG")
    else:
        raise ValueError(f"Unknown format: {format}")

    logger.info(f"  Saved output: {output_path}")
    return output_path
