"""Tests for terrain metric computation (no network)."""
import numpy as np
import pytest
from rasterio.transform import from_bounds

from gsi_dem_toolkit.terrain import (
    compute_slope,
    compute_tobler_cost,
    compute_tri,
)


@pytest.fixture
def flat_dem():
    """100x100 flat plane at 100m elevation with a metric-CRS transform."""
    dem = np.full((100, 100), 100.0, dtype=np.float64)
    # ~10m cell size in a projected CRS
    transform = from_bounds(0, 0, 1000, 1000, 100, 100)
    return dem, transform


@pytest.fixture
def tilted_dem():
    """100x100 plane with a constant slope: rises 1m per cell in the x direction.

    Cell size ~10m, so gradient = 1/10 = 0.1 → slope = arctan(0.1) ≈ 5.71°.
    Uses a projected CRS so cell sizes are already in meters.
    """
    dem = np.tile(np.arange(100, dtype=np.float64), (100, 1))  # shape (100, 100)
    transform = from_bounds(0, 0, 1000, 1000, 100, 100)
    return dem, transform


class TestComputeSlope:
    def test_flat_plane_slope_near_zero(self, flat_dem):
        dem, transform = flat_dem
        slope = compute_slope(dem, transform, crs="EPSG:6677")
        # Interior pixels (exclude NaN border)
        interior = slope[1:-1, 1:-1]
        assert np.nanmax(interior) < 0.01

    def test_tilted_plane_constant_slope(self, tilted_dem):
        dem, transform = tilted_dem
        slope = compute_slope(dem, transform, crs="EPSG:6677")
        interior = slope[1:-1, 1:-1]
        # Expected: arctan(1m / 10m) ≈ 5.71°
        expected = np.degrees(np.arctan(1.0 / 10.0))
        assert np.nanmean(interior) == pytest.approx(expected, abs=0.5)
        # Should be nearly constant (low std)
        assert np.nanstd(interior) < 0.5

    def test_output_shape_matches_input(self, flat_dem):
        dem, transform = flat_dem
        slope = compute_slope(dem, transform, crs="EPSG:6677")
        assert slope.shape == dem.shape

    def test_border_is_nan(self, flat_dem):
        dem, transform = flat_dem
        slope = compute_slope(dem, transform, crs="EPSG:6677")
        assert np.all(np.isnan(slope[0, :]))
        assert np.all(np.isnan(slope[-1, :]))
        assert np.all(np.isnan(slope[:, 0]))
        assert np.all(np.isnan(slope[:, -1]))

    def test_wgs84_mode(self):
        """Slope computation in EPSG:4326 mode should use degree-to-meter conversion."""
        # A 50x50 flat DEM in WGS84 coordinates (~Tokyo latitude)
        dem = np.full((50, 50), 200.0, dtype=np.float64)
        # Small bbox in WGS84 degrees
        transform = from_bounds(139.7, 35.6, 139.71, 35.61, 50, 50)
        slope = compute_slope(dem, transform, crs="EPSG:4326")
        interior = slope[1:-1, 1:-1]
        assert np.nanmax(interior) < 0.01


class TestComputeTri:
    def test_flat_plane_tri_zero(self, flat_dem):
        dem, _ = flat_dem
        tri = compute_tri(dem)
        interior = tri[1:-1, 1:-1]
        assert np.nanmax(interior) == pytest.approx(0.0, abs=1e-10)

    def test_output_shape_matches_input(self, flat_dem):
        dem, _ = flat_dem
        tri = compute_tri(dem)
        assert tri.shape == dem.shape

    def test_border_is_nan(self, flat_dem):
        dem, _ = flat_dem
        tri = compute_tri(dem)
        assert np.all(np.isnan(tri[0, :]))
        assert np.all(np.isnan(tri[-1, :]))

    def test_rough_terrain_has_positive_tri(self):
        """Randomized terrain should have TRI > 0."""
        rng = np.random.default_rng(42)
        dem = rng.uniform(0, 1000, (50, 50)).astype(np.float64)
        tri = compute_tri(dem)
        interior = tri[1:-1, 1:-1]
        assert np.nanmean(interior) > 0


class TestComputeToblerCost:
    def test_zero_slope_cost(self):
        """On flat ground (0°), Tobler gives ~6 km/h with a slight downhill
        preference. At exactly 0° gradient, speed = 6*exp(-3.5*|0+0.05|)
        = 6*exp(-0.175) ≈ 5.037 km/h → cost ≈ 11.91 min/km."""
        slope = np.array([[0.0]])
        cost = compute_tobler_cost(slope)
        # speed = 6 * exp(-3.5 * 0.05) ≈ 5.037
        expected_cost = 60.0 / (6.0 * np.exp(-3.5 * 0.05))
        assert cost[0, 0] == pytest.approx(expected_cost, abs=0.1)

    def test_optimal_downhill_slope(self):
        """Tobler's function peaks at ~-2.86° (gradient = -0.05).
        Speed = 6*exp(0) = 6 km/h → cost = 10 min/km."""
        optimal_slope = np.degrees(np.arctan(-0.05))
        slope = np.array([[optimal_slope]])
        cost = compute_tobler_cost(slope)
        assert cost[0, 0] == pytest.approx(10.0, abs=0.1)

    def test_steep_slope_higher_cost(self):
        """Steeper slopes should produce higher cost."""
        slope = np.array([[0.0, 15.0, 30.0, 45.0]])
        cost = compute_tobler_cost(slope)
        assert cost[0, 1] > cost[0, 0]
        assert cost[0, 2] > cost[0, 1]
        assert cost[0, 3] > cost[0, 2]

    def test_output_dtype_is_float32(self):
        slope = np.array([[5.0, 10.0]], dtype=np.float64)
        cost = compute_tobler_cost(slope)
        assert cost.dtype == np.float32

    def test_cost_is_clipped(self):
        """Cost should be between 10 min/km (6 km/h) and 600 min/km (0.1 km/h)."""
        slope = np.array([[0.0, 45.0, 80.0]])
        cost = compute_tobler_cost(slope)
        assert np.all(cost >= 10.0 - 0.01)
        assert np.all(cost <= 600.0 + 0.01)
