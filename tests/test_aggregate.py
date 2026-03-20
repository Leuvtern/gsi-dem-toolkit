"""Tests for terrain difficulty score computation (no network)."""
import numpy as np
import pandas as pd
import geopandas as gpd
import pytest
from shapely.geometry import box

from gsi_dem_toolkit.aggregate import compute_terrain_difficulty_score


@pytest.fixture
def sample_zonal_gdf():
    """GeoDataFrame mimicking output of compute_zonal_stats with 5 zones."""
    zones = [
        box(139.70, 35.60, 139.71, 35.61),
        box(139.71, 35.60, 139.72, 35.61),
        box(139.72, 35.60, 139.73, 35.61),
        box(139.73, 35.60, 139.74, 35.61),
        box(139.74, 35.60, 139.75, 35.61),
    ]
    data = {
        "zone_id": ["Z1", "Z2", "Z3", "Z4", "Z5"],
        "slope_mean": [1.0, 5.0, 15.0, 25.0, 40.0],
        "slope_max": [3.0, 12.0, 30.0, 45.0, 60.0],
        "slope_std": [0.5, 2.0, 5.0, 8.0, 12.0],
        "slope_median": [0.8, 4.5, 14.0, 24.0, 38.0],
        "slope_p90": [2.0, 9.0, 25.0, 40.0, 55.0],
        "pct_steep_5deg": [0.0, 10.0, 60.0, 85.0, 98.0],
        "pct_steep_10deg": [0.0, 2.0, 40.0, 70.0, 95.0],
        "tobler_cost_min_per_km": [11.0, 13.0, 20.0, 35.0, 80.0],
        "tri_mean": [0.1, 1.0, 5.0, 10.0, 20.0],
        "tri_max": [0.5, 3.0, 12.0, 25.0, 40.0],
        "pixel_count": [100, 100, 100, 100, 100],
        "geometry": zones,
    }
    return gpd.GeoDataFrame(data, crs="EPSG:4326")


class TestComputeTerrainDifficultyScore:
    def test_output_columns_exist(self, sample_zonal_gdf):
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        assert "terrain_difficulty_score" in result.columns
        assert "terrain_class" in result.columns

    def test_tds_between_0_and_1(self, sample_zonal_gdf):
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        for score in result["terrain_difficulty_score"]:
            assert 0.0 <= score <= 1.0

    def test_terrain_class_values(self, sample_zonal_gdf):
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        valid_classes = {"Flat", "Mild", "Moderate", "Difficult", "Very Difficult"}
        for cls in result["terrain_class"]:
            assert cls in valid_classes, f"Unexpected class: {cls}"

    def test_ordering_preserved(self, sample_zonal_gdf):
        """Zones with steeper terrain should get higher TDS."""
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        scores = result["terrain_difficulty_score"].tolist()
        # Zones are ordered from flat to steep
        assert scores == sorted(scores)

    def test_flattest_zone_scores_zero(self, sample_zonal_gdf):
        """The flattest zone should normalize to 0.0 since all metrics are min."""
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        assert result["terrain_difficulty_score"].iloc[0] == pytest.approx(0.0, abs=0.001)

    def test_steepest_zone_scores_one(self, sample_zonal_gdf):
        """The steepest zone should normalize to 1.0 since all metrics are max."""
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        assert result["terrain_difficulty_score"].iloc[-1] == pytest.approx(1.0, abs=0.001)

    def test_original_columns_preserved(self, sample_zonal_gdf):
        result = compute_terrain_difficulty_score(sample_zonal_gdf)
        assert "zone_id" in result.columns
        assert "slope_mean" in result.columns

    def test_custom_weights(self, sample_zonal_gdf):
        """Custom weights should produce valid scores."""
        custom_weights = {
            "slope_mean": 0.50,
            "pct_steep_10deg": 0.20,
            "tobler_cost_min_per_km": 0.10,
            "slope_std": 0.10,
            "tri_mean": 0.10,
        }
        result = compute_terrain_difficulty_score(sample_zonal_gdf, weights=custom_weights)
        for score in result["terrain_difficulty_score"]:
            assert 0.0 <= score <= 1.0

    def test_uniform_terrain_scores_zero(self):
        """If all zones have identical metrics, TDS should be 0 for all."""
        zones = [box(0, 0, 1, 1), box(1, 0, 2, 1)]
        data = {
            "slope_mean": [10.0, 10.0],
            "pct_steep_10deg": [50.0, 50.0],
            "tobler_cost_min_per_km": [20.0, 20.0],
            "slope_std": [3.0, 3.0],
            "tri_mean": [5.0, 5.0],
            "geometry": zones,
        }
        gdf = gpd.GeoDataFrame(data, crs="EPSG:4326")
        result = compute_terrain_difficulty_score(gdf)
        for score in result["terrain_difficulty_score"]:
            assert score == pytest.approx(0.0, abs=0.001)
