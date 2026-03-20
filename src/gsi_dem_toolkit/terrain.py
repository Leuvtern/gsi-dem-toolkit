"""
Terrain Metrics Computation

Computes slope, TRI, and other terrain attributes from DEM rasters.
All computations use Horn (1981) and Riley (1999) methods.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Dict

import numpy as np
import rasterio

logger = logging.getLogger(__name__)


def _meters_per_degree(lat: float) -> tuple[float, float]:
    """Approximate meters per degree of longitude and latitude at a given latitude.

    For converting DEM in EPSG:4326 to metric cell sizes.

    Args:
        lat: Latitude in decimal degrees.

    Returns:
        Tuple of (meters_per_degree_lon, meters_per_degree_lat).
    """
    lat_rad = np.radians(lat)
    # WGS84 ellipsoid
    m_per_deg_lat = 111132.92 - 559.82 * np.cos(2 * lat_rad) + 1.175 * np.cos(4 * lat_rad)
    m_per_deg_lon = 111412.84 * np.cos(lat_rad) - 93.5 * np.cos(3 * lat_rad)
    return m_per_deg_lon, m_per_deg_lat


def compute_slope(dem: np.ndarray, transform: rasterio.transform.Affine, crs: str = "EPSG:4326") -> np.ndarray:
    """Compute slope in degrees using Horn's (1981) method.

    Uses a 3x3 moving window to estimate the gradient in x and y
    directions, then computes slope as arctan(sqrt(dz_dx^2 + dz_dy^2)).

    Args:
        dem: 2D elevation array in meters.
        transform: Rasterio affine transform for the DEM.
        crs: Coordinate reference system string.

    Returns:
        Slope array in degrees (same shape as dem, NaN at 1px border).

    Example:
        >>> import rasterio
        >>> with rasterio.open("dem.tif") as src:
        ...     slope = compute_slope(src.read(1), src.transform)  # doctest: +SKIP
    """
    if crs == "EPSG:4326":
        # Convert degree-based cell size to meters at the center latitude
        center_lat = transform.f + transform.e * dem.shape[0] / 2  # approximate center lat
        m_per_deg_lon, m_per_deg_lat = _meters_per_degree(abs(center_lat))
        cellsize_x = abs(transform.a) * m_per_deg_lon
        cellsize_y = abs(transform.e) * m_per_deg_lat
    else:
        cellsize_x = abs(transform.a)
        cellsize_y = abs(transform.e)

    # Horn's method: 3x3 window
    z1, z2, z3 = dem[:-2, :-2], dem[:-2, 1:-1], dem[:-2, 2:]
    z4, z6 = dem[1:-1, :-2], dem[1:-1, 2:]
    z7, z8, z9 = dem[2:, :-2], dem[2:, 1:-1], dem[2:, 2:]

    dz_dx = ((z3 + 2 * z6 + z9) - (z1 + 2 * z4 + z7)) / (8 * cellsize_x)
    dz_dy = ((z1 + 2 * z2 + z3) - (z7 + 2 * z8 + z9)) / (8 * cellsize_y)

    slope_rad = np.arctan(np.sqrt(dz_dx ** 2 + dz_dy ** 2))
    slope_deg = np.degrees(slope_rad)

    # Pad to match original shape (1px border lost)
    result = np.full(dem.shape, np.nan, dtype=np.float32)
    result[1:-1, 1:-1] = slope_deg
    return result


def compute_tri(dem: np.ndarray) -> np.ndarray:
    """Compute Terrain Ruggedness Index using Riley et al. (1999) method.

    TRI = sqrt(sum((z_center - z_neighbor)^2)) for all 8 neighbors.

    Args:
        dem: 2D elevation array in meters.

    Returns:
        TRI array in meters (same shape as dem, NaN at 1px border).

    Example:
        >>> import numpy as np
        >>> dem = np.random.rand(100, 100).astype(np.float32) * 1000
        >>> tri = compute_tri(dem)
        >>> tri.shape
        (100, 100)
    """
    z5 = dem[1:-1, 1:-1]
    neighbors = [
        dem[:-2, :-2], dem[:-2, 1:-1], dem[:-2, 2:],
        dem[1:-1, :-2],                 dem[1:-1, 2:],
        dem[2:, :-2],  dem[2:, 1:-1],   dem[2:, 2:],
    ]
    tri = np.sqrt(sum((z5 - n) ** 2 for n in neighbors))

    result = np.full(dem.shape, np.nan, dtype=np.float32)
    result[1:-1, 1:-1] = tri
    return result


def compute_tobler_cost(slope_deg: np.ndarray) -> np.ndarray:
    """Compute Tobler walking cost in minutes per kilometer.

    Tobler's hiking function: speed = 6 * exp(-3.5 * |gradient + 0.05|) km/h
    Cost = 60 / speed  (minutes per km)

    Args:
        slope_deg: Slope array in degrees.

    Returns:
        Cost array in minutes/km (higher = harder to walk). Values are
        clipped to a maximum speed of 6 km/h (minimum cost 10 min/km)
        and minimum speed of 0.1 km/h (maximum cost 600 min/km).

    Example:
        >>> import numpy as np
        >>> slope = np.array([[0.0, 5.0, 15.0, 30.0]])
        >>> cost = compute_tobler_cost(slope)
        >>> cost[0, 0] < cost[0, 3]  # Steeper slope = higher cost
        True
    """
    gradient = np.tan(np.radians(slope_deg))
    speed = 6.0 * np.exp(-3.5 * np.abs(gradient + 0.05))
    speed = np.clip(speed, 0.1, 6.0)
    cost = 60.0 / speed
    return cost.astype(np.float32)


def compute_terrain_rasters(
    dem_path: str | Path,
    output_dir: str | Path | None = None,
) -> dict[str, Path]:
    """Compute slope and TRI rasters from a DEM GeoTIFF.

    Reads a DEM file, computes slope (Horn's method), TRI (Riley), and
    Tobler hiking cost, and writes each as a separate GeoTIFF.

    Args:
        dem_path: Path to input DEM GeoTIFF.
        output_dir: Directory for output files (defaults to same dir as input).

    Returns:
        Dict mapping metric name ("slope", "tri", "tobler") to the output
        GeoTIFF file path.

    Example:
        >>> paths = compute_terrain_rasters("tokyo_dem.tif")  # doctest: +SKIP
        >>> list(paths.keys())
        ['slope', 'tri', 'tobler']
    """
    dem_path = Path(dem_path)
    output_dir = Path(output_dir) if output_dir else dem_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    stem = dem_path.stem

    with rasterio.open(dem_path) as src:
        dem = src.read(1).astype(np.float64)
        profile = src.profile.copy()
        transform = src.transform
        crs = str(src.crs)

    logger.info(f"Computing terrain metrics for {dem_path.name} ({dem.shape})")

    # Compute slope
    slope = compute_slope(dem, transform, crs)
    slope_path = output_dir / f"{stem}_slope.tif"
    profile.update(dtype="float32", nodata=np.nan)
    with rasterio.open(slope_path, "w", **profile) as dst:
        dst.write(slope.astype(np.float32), 1)
    logger.info(f"  Slope: mean={np.nanmean(slope):.1f} deg, max={np.nanmax(slope):.1f} deg")

    # Compute TRI
    tri = compute_tri(dem)
    tri_path = output_dir / f"{stem}_tri.tif"
    with rasterio.open(tri_path, "w", **profile) as dst:
        dst.write(tri.astype(np.float32), 1)
    logger.info(f"  TRI: mean={np.nanmean(tri):.1f}m, max={np.nanmax(tri):.1f}m")

    # Compute Tobler walking cost raster (minutes per km)
    tobler = compute_tobler_cost(slope)
    tobler_path = output_dir / f"{stem}_tobler.tif"
    with rasterio.open(tobler_path, "w", **profile) as dst:
        dst.write(tobler.astype(np.float32), 1)
    logger.info(f"  Tobler cost: mean={np.nanmean(tobler):.1f} min/km, max={np.nanmax(tobler):.1f} min/km")

    return {"slope": slope_path, "tri": tri_path, "tobler": tobler_path}
