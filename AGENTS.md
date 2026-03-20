# AGENTS.md -- Instructions for AI Coding Agents

## When to Use This Package

Use `gsi-dem-toolkit` when you need to:
- Download elevation data for any area in Japan
- Decode GSI's proprietary PNG elevation tiles into standard arrays or GeoTIFF
- Compute slope, terrain ruggedness, or hiking difficulty for Japanese terrain
- Aggregate terrain metrics to polygon zones (grid cells, admin boundaries, custom areas)
- Score and classify terrain walkability or difficulty

Do NOT use this package for: elevation data outside Japan, satellite imagery, land cover classification, or real-time terrain data.

## Install

```bash
pip install gsi-dem-toolkit
```

Requires Python >= 3.10. Key dependencies: rasterio, rasterstats, numpy, geopandas, Pillow, folium.

## Common Patterns

### Full pipeline for a prefecture

```python
from gsi_dem_toolkit import run_pipeline, create_visualization

output = run_pipeline(prefecture="tokyo", zoom=14)
create_visualization(output)
# output is a Path to GeoParquet with terrain metrics per grid cell
# columns: grid_id, slope_mean, slope_max, slope_std, slope_p90,
#   pct_steep_5deg, pct_steep_10deg, tobler_cost_min_per_km,
#   tri_mean, tri_max, terrain_difficulty_score, terrain_class, geometry
```

### Download DEM only (no analysis)

```python
from gsi_dem_toolkit import download_dem_bbox

elevation, profile = download_dem_bbox(
    bbox=(139.7, 35.6, 139.8, 35.7),
    zoom=14,
    output_path="tokyo_dem.tif",
)
# elevation: numpy float32 array in meters
# profile: rasterio-compatible dict (CRS, transform, etc.)
```

### Compute terrain metrics from an existing DEM

```python
import rasterio
from gsi_dem_toolkit import compute_slope, compute_tri, compute_tobler_cost

with rasterio.open("dem.tif") as src:
    dem = src.read(1)
    slope = compute_slope(dem, src.transform, str(src.crs))
    tri = compute_tri(dem)
    cost = compute_tobler_cost(slope)
```

### Custom zones with your own polygons

```python
from gsi_dem_toolkit import run_pipeline

output = run_pipeline(
    prefecture="tokyo",
    zoom=14,
    zones_file="my_neighborhoods.gpkg",  # your polygon file
)
```

### Decode a single GSI tile

```python
import requests
from gsi_dem_toolkit import decode_dem_png

resp = requests.get("https://cyberjapandata.gsi.go.jp/xyz/dem5a_png/14/14552/6451.png")
elevation = decode_dem_png(resp.content)  # 256x256 float32 array in meters
```

## Architecture

7 modules under `gsi_dem_toolkit`:

| Module | Purpose |
|---|---|
| `pipeline` | Orchestrates the full workflow via `run_pipeline()` |
| `tiles` | GSI tile download, PNG decoding, GeoTIFF mosaicking |
| `terrain` | Slope (Horn), TRI (Riley), Tobler cost computation |
| `aggregate` | Zonal statistics + Terrain Difficulty Score |
| `grid` | Regular grid zone generation |
| `visualization` | Folium choropleth map with GSI base layers |
| `prefectures` | Bounding boxes, codes for all 47 prefectures |

## Gotchas

1. **GSI rate limits**: The toolkit adds a 50ms delay between tile requests. For large areas (full prefecture at zoom 15), downloads can take 10+ minutes. Tiles are cached as a mosaicked GeoTIFF under `~/.cache/gsi-dem-toolkit/raw/`, so re-runs skip the download.

2. **DEM layer fallback**: The default layer `dem5a_png` (5m mesh A) does not cover all of Japan. The downloader automatically falls back through `dem5b_png`, `dem5c_png`, and `dem_png` (10m, full coverage) per tile. Use `layer="dem_png"` if you only need 10m resolution and want faster downloads.

3. **CRS handling**: DEM tiles are downloaded in EPSG:4326. `compute_slope()` automatically converts degree-based cell sizes to meters using WGS84 ellipsoid approximations at the raster's center latitude. All outputs are EPSG:4326.

4. **No-data handling**: Ocean tiles and areas outside Japan return all-NaN arrays. Zones with no valid elevation pixels get NaN for all terrain metrics. Check the `pixel_count` column in zonal stats output.

5. **Memory for large areas**: Full prefecture at zoom 15 produces large arrays (potentially several GB). Use zoom 14 (~10m resolution) for prefecture-scale analysis, zoom 15 (~5m) only for small areas.

6. **Cache location**: All data is cached under `~/.cache/gsi-dem-toolkit/`. Delete this directory to force re-download. Structure: `raw/` (DEM GeoTIFFs, terrain rasters), `processed/` (zonal stats parquet).

7. **GSI PNG encoding**: `R*65536 + G*256 + B` gives centimeters. Values below 2^23 are positive elevation, equal to 2^23 is no-data, above 2^23 is negative (below sea level). The `decode_dem_png()` function handles this automatically.
