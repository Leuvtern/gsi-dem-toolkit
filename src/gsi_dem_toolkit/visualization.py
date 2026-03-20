"""
Terrain Map Visualization

Creates interactive Folium choropleth maps of Terrain Difficulty Score
and other terrain metrics, with GSI base map layers.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import geopandas as gpd

logger = logging.getLogger(__name__)


def create_visualization(
    parquet_path: str | Path,
    output_html: str | Path | None = None,
) -> Path:
    """Create a Folium choropleth map of Terrain Difficulty Score.

    Generates an interactive HTML map with:
    - GSI Pale and Relief base map layers
    - Choropleth coloring by Terrain Difficulty Score (0-1)
    - Hover tooltips showing terrain metrics per zone
    - Layer control for toggling base maps

    Args:
        parquet_path: Path to GeoParquet file with terrain metrics
            (output from ``run_pipeline()``).
        output_html: Output HTML file path. Defaults to the same path
            as the input with ``.html`` extension.

    Returns:
        Path to the generated HTML file.

    Example:
        >>> from gsi_dem_toolkit import run_pipeline, create_visualization
        >>> output = run_pipeline(prefecture="tokyo")  # doctest: +SKIP
        >>> html = create_visualization(output)  # doctest: +SKIP
        >>> print(html)  # doctest: +SKIP
        /home/user/.cache/gsi-dem-toolkit/processed/tokyo_terrain_metrics.html
    """
    import folium
    from branca.colormap import LinearColormap

    parquet_path = Path(parquet_path)
    gdf = gpd.read_parquet(parquet_path)

    if output_html is None:
        output_html = parquet_path.with_suffix(".html")
    output_html = Path(output_html)

    # Center map on data
    center_lat = gdf.geometry.centroid.y.mean()
    center_lon = gdf.geometry.centroid.x.mean()

    m = folium.Map(location=[center_lat, center_lon], zoom_start=12)

    # Add GSI base map layers
    folium.TileLayer(
        tiles="https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png",
        attr="GSI Japan",
        name="GSI Pale",
    ).add_to(m)

    folium.TileLayer(
        tiles="https://cyberjapandata.gsi.go.jp/xyz/relief/{z}/{x}/{y}.png",
        attr="GSI Japan",
        name="GSI Relief",
        overlay=True,
        opacity=0.3,
    ).add_to(m)

    # Color map for TDS
    colormap = LinearColormap(
        colors=["#2ecc71", "#f1c40f", "#e67e22", "#e74c3c", "#8e44ad"],
        vmin=0, vmax=1,
        caption="Terrain Difficulty Score",
    )
    colormap.add_to(m)

    # Add choropleth
    def style_function(feature):
        tds = feature["properties"].get("terrain_difficulty_score", 0)
        return {
            "fillColor": colormap(tds),
            "color": "#333",
            "weight": 0.3,
            "fillOpacity": 0.6,
        }

    # Prepare GeoJSON with key properties
    display_cols = [
        "geometry", "terrain_difficulty_score", "terrain_class",
        "slope_mean", "slope_max", "pct_steep_10deg", "tobler_cost_min_per_km",
    ]
    if "grid_id" in gdf.columns:
        display_cols.insert(1, "grid_id")

    display_gdf = gdf[[c for c in display_cols if c in gdf.columns]].copy()

    # Round numeric columns for display
    for col in display_gdf.select_dtypes(include=[np.number]).columns:
        display_gdf[col] = display_gdf[col].round(2)

    folium.GeoJson(
        display_gdf.to_json(),
        style_function=style_function,
        tooltip=folium.GeoJsonTooltip(
            fields=[c for c in display_gdf.columns if c != "geometry"],
            aliases=[c.replace("_", " ").title() for c in display_gdf.columns if c != "geometry"],
        ),
    ).add_to(m)

    folium.LayerControl().add_to(m)
    m.save(str(output_html))
    logger.info(f"  Saved map: {output_html}")

    return output_html
