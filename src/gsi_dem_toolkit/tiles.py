"""
GSI DEM Tile Downloader

Downloads elevation PNG tiles from cyberjapandata.gsi.go.jp,
decodes RGB -> elevation in meters, and mosaics into a GeoTIFF.
"""
from __future__ import annotations

import math
import time
import logging
from pathlib import Path
from typing import Optional, Tuple, List, Dict
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import requests
import rasterio
from rasterio.transform import from_bounds

logger = logging.getLogger(__name__)

# GSI tile server base
GSI_TILE_URL = "https://cyberjapandata.gsi.go.jp/xyz/{layer}/{z}/{x}/{y}.png"

# DEM layers ordered by preference (best resolution first)
DEM_LAYERS = ["dem5a_png", "dem5b_png", "dem5c_png", "dem_png"]

# Rate limiting
REQUEST_DELAY = 0.05  # 50ms between requests — be respectful to GSI servers
MAX_RETRIES = 3
TIMEOUT = 30


def lat_lon_to_tile(lat: float, lon: float, zoom: int) -> tuple[int, int]:
    """Convert lat/lon (WGS84) to tile x,y indices at given zoom level.

    Args:
        lat: Latitude in decimal degrees (WGS84).
        lon: Longitude in decimal degrees (WGS84).
        zoom: Tile zoom level.

    Returns:
        Tuple of (x, y) tile indices.

    Example:
        >>> lat_lon_to_tile(35.68, 139.77, 14)
        (14552, 6451)
    """
    lat_rad = math.radians(lat)
    n = 2 ** zoom
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n)
    return x, y


def tile_bounds(x: int, y: int, zoom: int) -> tuple[float, float, float, float]:
    """Get WGS84 bounding box (west, south, east, north) for a tile.

    Args:
        x: Tile x index.
        y: Tile y index.
        zoom: Tile zoom level.

    Returns:
        Tuple of (west, south, east, north) in decimal degrees.

    Example:
        >>> tile_bounds(14552, 6451, 14)  # doctest: +SKIP
        (139.7..., 35.6..., 139.7..., 35.7...)
    """
    n = 2 ** zoom
    west = x / n * 360.0 - 180.0
    east = (x + 1) / n * 360.0 - 180.0
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return west, south, east, north


def decode_dem_png(png_bytes: bytes) -> np.ndarray:
    """Decode GSI DEM PNG tile to elevation array in meters.

    GSI encoding: elevation_cm = 2^16*R + 2^8*G + B
    If < 2^23: elevation = value * 0.01 meters
    If == 2^23: no data (NaN)
    If > 2^23: elevation = (value - 2^24) * 0.01 meters (negative)

    Args:
        png_bytes: Raw PNG file content from GSI tile server.

    Returns:
        2D numpy array of elevation values in meters (float32).
        Pixels with no data are set to NaN.

    Example:
        >>> import requests
        >>> resp = requests.get("https://cyberjapandata.gsi.go.jp/xyz/dem5a_png/14/14552/6451.png")
        >>> elev = decode_dem_png(resp.content)  # doctest: +SKIP
        >>> elev.shape
        (256, 256)
    """
    from PIL import Image
    from io import BytesIO

    img = Image.open(BytesIO(png_bytes))
    arr = np.array(img)

    if arr.ndim == 2:
        # Grayscale — shouldn't happen with DEM tiles but handle gracefully
        return np.full(arr.shape, np.nan, dtype=np.float32)

    r = arr[:, :, 0].astype(np.int64)
    g = arr[:, :, 1].astype(np.int64)
    b = arr[:, :, 2].astype(np.int64)

    raw = (r << 16) | (g << 8) | b  # = 2^16*R + 2^8*G + B

    elevation = np.where(
        raw < (1 << 23),
        raw * 0.01,
        np.where(raw == (1 << 23), np.nan, (raw - (1 << 24)) * 0.01),
    ).astype(np.float32)

    return elevation


def download_tile(
    z: int, x: int, y: int, layer: str = "dem5a_png", session: requests.Session | None = None
) -> np.ndarray | None:
    """Download a single GSI DEM tile and return elevation array (256x256).

    Falls back through DEM layers if preferred layer has no data.

    Args:
        z: Zoom level.
        x: Tile x index.
        y: Tile y index.
        layer: GSI DEM layer name (e.g. "dem5a_png").
        session: Optional requests session for connection pooling.

    Returns:
        256x256 numpy array of elevation values, or None if tile doesn't
        exist in any layer.
    """
    sess = session or requests.Session()
    layers = DEM_LAYERS[DEM_LAYERS.index(layer):] if layer in DEM_LAYERS else [layer]

    for lyr in layers:
        url = GSI_TILE_URL.format(layer=lyr, z=z, x=x, y=y)
        for attempt in range(MAX_RETRIES):
            try:
                resp = sess.get(url, timeout=TIMEOUT)
                if resp.status_code == 404:
                    break  # This layer doesn't have this tile
                resp.raise_for_status()
                elev = decode_dem_png(resp.content)
                if not np.all(np.isnan(elev)):
                    return elev
                break  # All NaN — try next layer
            except requests.RequestException as e:
                if attempt < MAX_RETRIES - 1:
                    time.sleep(1.0 * (attempt + 1))
                else:
                    logger.warning(f"Failed to download tile {z}/{x}/{y} from {lyr}: {e}")
        time.sleep(REQUEST_DELAY)

    return None


def get_tiles_for_bbox(
    bbox: tuple[float, float, float, float], zoom: int
) -> list[tuple[int, int]]:
    """Get all tile (x, y) indices covering a bounding box.

    Args:
        bbox: (west, south, east, north) in WGS84.
        zoom: Tile zoom level.

    Returns:
        List of (x, y) tile indices covering the bounding box.

    Example:
        >>> tiles = get_tiles_for_bbox((139.7, 35.6, 139.8, 35.7), 14)
        >>> len(tiles) > 0
        True
    """
    west, south, east, north = bbox
    x_min, y_min = lat_lon_to_tile(north, west, zoom)  # NW corner
    x_max, y_max = lat_lon_to_tile(south, east, zoom)  # SE corner

    tiles = []
    for x in range(x_min, x_max + 1):
        for y in range(y_min, y_max + 1):
            tiles.append((x, y))
    return tiles


def download_dem_bbox(
    bbox: tuple[float, float, float, float],
    zoom: int = 14,
    layer: str = "dem5a_png",
    output_path: str | Path | None = None,
    max_workers: int = 4,
) -> tuple[np.ndarray, dict]:
    """Download and mosaic all DEM tiles for a bounding box.

    Fetches elevation tiles from the GSI (Geospatial Information Authority
    of Japan) tile server, decodes the proprietary PNG elevation format,
    and assembles them into a single raster.

    Args:
        bbox: (west, south, east, north) in WGS84.
        zoom: Tile zoom level (14 for ~10m, 15 for ~5m resolution).
        layer: GSI DEM layer name (e.g. "dem5a_png" for 5m mesh A).
        output_path: Optional path to save the mosaicked raster as GeoTIFF.
        max_workers: Number of parallel download threads.

    Returns:
        Tuple of (elevation_array, rasterio_profile) where the profile
        contains CRS, transform, and other metadata suitable for
        rasterio.open().

    Raises:
        ValueError: If no tiles are found for the given bbox/zoom.
        RuntimeError: If all downloaded tiles contain only no-data values.

    Example:
        >>> from gsi_dem_toolkit import download_dem_bbox
        >>> elev, profile = download_dem_bbox(
        ...     bbox=(139.7, 35.6, 139.8, 35.7),
        ...     zoom=14,
        ...     output_path="tokyo_dem.tif",
        ... )  # doctest: +SKIP
    """
    tiles = get_tiles_for_bbox(bbox, zoom)
    logger.info(f"Downloading {len(tiles)} tiles at zoom {zoom} for bbox {bbox}")

    if not tiles:
        raise ValueError(f"No tiles found for bbox {bbox} at zoom {zoom}")

    # Determine mosaic grid dimensions
    x_coords = sorted(set(t[0] for t in tiles))
    y_coords = sorted(set(t[1] for t in tiles))
    n_cols = len(x_coords)
    n_rows = len(y_coords)

    x_to_idx = {x: i for i, x in enumerate(x_coords)}
    y_to_idx = {y: i for i, y in enumerate(y_coords)}

    # Download tiles (with controlled parallelism)
    tile_data = {}
    session = requests.Session()
    session.headers.update({
        "User-Agent": "gsi-dem-toolkit/0.1 (https://github.com/Leuvtern/gsi-dem-toolkit)"
    })

    def _download(xy):
        x, y = xy
        time.sleep(REQUEST_DELAY)  # rate limit
        return xy, download_tile(zoom, x, y, layer=layer, session=session)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_download, xy): xy for xy in tiles}
        for i, future in enumerate(as_completed(futures)):
            xy, elev = future.result()
            if elev is not None:
                tile_data[xy] = elev
            if (i + 1) % 100 == 0:
                logger.info(f"  Downloaded {i + 1}/{len(tiles)} tiles...")

    logger.info(f"  Got data for {len(tile_data)}/{len(tiles)} tiles")

    if not tile_data:
        raise RuntimeError("No elevation data found for this area. All tiles returned no data.")

    # Mosaic into single array
    mosaic = np.full((n_rows * 256, n_cols * 256), np.nan, dtype=np.float32)
    for (x, y), elev in tile_data.items():
        col = x_to_idx[x]
        row = y_to_idx[y]
        mosaic[row * 256 : (row + 1) * 256, col * 256 : (col + 1) * 256] = elev

    # Compute mosaic bounds
    west = min(tile_bounds(x, y, zoom)[0] for x, y in tiles)
    south = min(tile_bounds(x, y, zoom)[1] for x, y in tiles)
    east = max(tile_bounds(x, y, zoom)[2] for x, y in tiles)
    north = max(tile_bounds(x, y, zoom)[3] for x, y in tiles)

    transform = from_bounds(west, south, east, north, mosaic.shape[1], mosaic.shape[0])

    profile = {
        "driver": "GTiff",
        "dtype": "float32",
        "width": mosaic.shape[1],
        "height": mosaic.shape[0],
        "count": 1,
        "crs": "EPSG:4326",
        "transform": transform,
        "nodata": np.nan,
        "compress": "deflate",
    }

    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(output_path, "w", **profile) as dst:
            dst.write(mosaic, 1)
        logger.info(f"  Saved DEM GeoTIFF: {output_path} ({mosaic.shape})")

    return mosaic, profile
