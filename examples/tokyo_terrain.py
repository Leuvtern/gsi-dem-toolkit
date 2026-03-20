"""Compute terrain metrics for central Tokyo — takes ~5 minutes (downloads DEM tiles)."""
from gsi_dem_toolkit import run_pipeline, create_visualization

output = run_pipeline(
    prefecture="tokyo",
    zoom=14,
    cell_size_deg=0.005,
)
create_visualization(output)
print(f"Terrain analysis complete — see {output.with_suffix('.html')}")
