"""Unit tests for polarimetry physics, ROI maps, contours, and statistics."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from pypolar.core.analysis import (
    AnalysisParams,
    compute_contour_orientation_map,
    compute_fields,
    compute_roi_map,
    compute_statistics_row,
    get_slice_roi,
    smooth_contours,
)
from pypolar.core.models import DataStack, Stack


class _Dummy4PolarCalib:
    def __init__(self, inv_k: np.ndarray) -> None:
        self.invKmat = inv_k
        self.name = "dummy_4polar"


class _Dummy1PFCalib:
    def __init__(self) -> None:
        grid = np.linspace(-1.0, 1.0, 41)
        self.xy = (grid, grid)
        b2, a2 = np.meshgrid(grid, grid, indexing="ij")
        # Simple analytical mapping: rho = angle(b2 + i*a2)/2 mod 180, psi = 90
        rho_map = (np.rad2deg(np.arctan2(a2, b2)) / 2.0) % 180.0
        psi_map = np.full_like(rho_map, 90.0)
        self.RhoPsi = np.stack((rho_map, psi_map), axis=-1)
        self.name = "dummy_1pf"


class TestAnalysis(unittest.TestCase):
    def _make_harmonic_stack(
        self,
        rho_true_deg: float,
        s2_true: float,
        s4_true: float = 0.0,
        nangle: int = 18,
        shape: tuple[int, int] = (6, 6),
        polar_dir: str = "counterclockwise",
    ) -> tuple[np.ndarray, DataStack]:
        polardir = -1 if polar_dir == "clockwise" else 1
        alpha = polardir * np.linspace(0, 180, nangle, endpoint=False)
        a0 = 1000.0
        # I(alpha) = a0 * (1 + (2/3)*S2*cos(2*(alpha-rho)) + (1/6)*S4*cos(4*(alpha-rho)))
        # Add tiny deterministic noise so chi2 > 0 (exact zero chi2 is filtered out)
        rng = np.random.default_rng(42)
        mod = (
            1.0
            + (2.0 / 3.0) * s2_true * np.cos(2 * np.deg2rad(alpha - rho_true_deg))
            + (1.0 / 6.0) * s4_true * np.cos(4 * np.deg2rad(alpha - rho_true_deg))
        )
        field = a0 * mod[:, None, None] * np.ones((nangle, *shape))
        field += rng.normal(0.0, 0.5, size=field.shape)

        stack = Stack(Path("/tmp/synth.tif"))
        stack.nangle, stack.height, stack.width = nangle, shape[0], shape[1]
        stack.values = field
        stack.intensity = np.sum(field, axis=0)
        return field, DataStack(stack)

    def test_compute_fields_shg_recovers_rho_s2_s4_and_shg(self) -> None:
        field, ds = self._make_harmonic_stack(
            rho_true_deg=35.0, s2_true=0.6, s4_true=0.25
        )
        mask = np.ones((ds.height, ds.width), dtype=bool)
        compute_fields(
            field,
            ds,
            mask,
            method="SHG",
            polar_dir="counterclockwise",
            reference_angle=10.0,
        )
        names = [v.name for v in ds.vars]
        self.assertEqual(names, ["Rho", "S2", "S4", "S_SHG", "Rho_angle"])
        np.testing.assert_allclose(ds.get_var("Rho").values, 35.0, atol=0.5)
        np.testing.assert_allclose(ds.get_var("S2").values, 0.6, atol=0.02)
        np.testing.assert_allclose(ds.get_var("S4").values, 0.25, atol=0.05)
        np.testing.assert_allclose(ds.get_var("Rho_angle").values, 25.0, atol=0.5)

    def test_compute_fields_1pf_with_disk_interpolation(self) -> None:
        field, ds = self._make_harmonic_stack(rho_true_deg=60.0, s2_true=0.75)
        mask = np.ones((ds.height, ds.width), dtype=bool)
        calib = _Dummy1PFCalib()
        compute_fields(
            field,
            ds,
            mask,
            method="1PF",
            polar_dir="counterclockwise",
            calibration=calib,
            rotation=15.0,
        )
        self.assertEqual([v.name for v in ds.vars], ["Rho", "Psi"])
        np.testing.assert_allclose(ds.get_var("Rho").values, 75.0, atol=2.0)
        np.testing.assert_allclose(ds.get_var("Psi").values, 90.0, atol=1e-6)

    def test_compute_fields_4polar_3d(self) -> None:
        # Construct identity K-matrix so mat == field directly:
        # s = mat[0] + mat[1] + mat[2] = 1.0, pxy = 0.2, puv = 0.2, pzz = 0.5
        inv_k = np.eye(4, dtype=float)
        calib = _Dummy4PolarCalib(inv_k)
        shape = (4, 4)
        field = np.zeros((4, *shape), dtype=float)
        field[0] = 0.35
        field[1] = 0.15
        field[2] = 0.50
        field[3] = 0.10

        stack = Stack(Path("/tmp/p4.tif"))
        stack.nangle, stack.height, stack.width = 4, shape[0], shape[1]
        stack.values = field
        stack.intensity = np.sum(field, axis=0)
        ds = DataStack(stack)

        compute_fields(
            field,
            ds,
            np.ones(shape, dtype=bool),
            method="4POLAR 3D",
            calibration=calib,
        )
        self.assertEqual([v.name for v in ds.vars], ["Rho", "Psi", "Eta"])
        # arctan2(puv=0.2, pxy=0.2) / 2 = 22.5 deg
        np.testing.assert_allclose(ds.get_var("Rho").values, 22.5, atol=1e-6)
        self.assertTrue(np.all(np.isfinite(ds.get_var("Psi").values)))
        self.assertTrue(np.all(np.isfinite(ds.get_var("Eta").values)))

    def test_roi_map_and_slice_selection(self) -> None:
        stack = Stack(Path("/tmp/roi_test.tif"))
        stack.nangle, stack.height, stack.width = 4, 20, 20
        stack.intensity = np.full((20, 20), 100.0)
        ds = DataStack(stack)
        ds.rois = [
            {
                "indx": 1,
                "label": (2, 2),
                "vertices": np.array([[2, 8, 8, 2], [2, 2, 8, 8]]),
                "ILow": 50.0,
                "label 1": "A",
                "label 2": "",
                "label 3": "",
                "select": True,
            },
            {
                "indx": 2,
                "label": (12, 12),
                "vertices": np.array([[12, 18, 18, 12], [12, 12, 18, 18]]),
                "ILow": 50.0,
                "label 1": "B",
                "label 2": "",
                "label 3": "",
                "select": True,
            },
        ]
        base_mask = np.ones((20, 20))
        roi_map, roi_mask = compute_roi_map(ds, base_mask, default_ilow=0.0, per_roi=True)
        self.assertEqual(roi_map.shape, (2, 20, 20))
        self.assertTrue(roi_mask[0, 5, 5])
        self.assertFalse(roi_mask[0, 15, 15])
        self.assertTrue(roi_mask[1, 15, 15])

        slice1 = get_slice_roi(roi_map, 1)
        slice_all = get_slice_roi(roi_map, None)
        self.assertTrue(slice1[5, 5] and not slice1[15, 15])
        self.assertTrue(slice_all[5, 5] and slice_all[15, 15])

    def test_contour_orientation_map_clamps_negative_shifts_safely(self) -> None:
        # Contour right on the image border (x=0, y=0) would underflow uint16 in old code
        contour = np.column_stack((np.arange(10, dtype=float), np.zeros(10)))
        smoothed = smooth_contours([contour], min_length=5, window_length=5)
        self.assertEqual(len(smoothed), 1)
        rho_ct, x_ct, y_ct = compute_contour_orientation_map(
            smoothed, shape=(15, 15), distance=0, layer_width=3
        )
        self.assertEqual(rho_ct.shape, (15, 15))
        self.assertTrue(np.any(np.isfinite(rho_ct)))
        self.assertTrue(np.all(x_ct[np.isfinite(x_ct)] >= 0))
        self.assertTrue(np.all(y_ct[np.isfinite(y_ct)] >= 0))

    def test_compute_statistics_row_outputs_expected_columns(self) -> None:
        field, ds = self._make_harmonic_stack(rho_true_deg=45.0, s2_true=0.5)
        mask = np.ones((ds.height, ds.width), dtype=bool)
        compute_fields(field, ds, mask, method="2PF", polar_dir="counterclockwise")
        roi_map = np.ones((1, ds.height, ds.width), dtype=np.int32)
        params = AnalysisParams(method="2PF", dark=0.0, ilow=10.0)
        row, dynamic_header = compute_statistics_row(ds, roi_map, params)
        self.assertIn("MeanS2", dynamic_header)
        self.assertIn("MeanS4", dynamic_header)
        self.assertIn("TotalInt", dynamic_header)
        self.assertEqual(row[0], "synth")
        self.assertAlmostEqual(float(row[5]), 45.0, delta=1.0)

    def test_s4_is_invariant_to_stick_rotation_and_contour_stats_ignore_nans(self) -> None:
        # 1. S4 must remain unchanged when stick_rotation is non-zero (e.g. 45 deg)
        field0, ds0 = self._make_harmonic_stack(
            rho_true_deg=30.0, s2_true=0.6, s4_true=0.35
        )
        field1, ds1 = self._make_harmonic_stack(
            rho_true_deg=30.0, s2_true=0.6, s4_true=0.35
        )
        mask = np.ones((ds0.height, ds0.width), dtype=bool)
        compute_fields(
            field0, ds0, mask, method="SHG", polar_dir="counterclockwise", rotation=0.0
        )
        compute_fields(
            field1, ds1, mask, method="SHG", polar_dir="counterclockwise", rotation=45.0
        )
        np.testing.assert_allclose(
            ds1.get_var("S4").values, ds0.get_var("S4").values, atol=1e-6
        )
        np.testing.assert_allclose(ds1.get_var("S4").values, 0.35, atol=0.05)

        # 2. Secondary contour statistics must filter NaNs outside the contour band
        contour_map = np.full((ds0.height, ds0.width), np.nan, dtype=float)
        contour_map[0, 0] = 20.0
        contour_map[0, 1] = 20.0
        field2, ds2 = self._make_harmonic_stack(
            rho_true_deg=30.0, s2_true=0.6, s4_true=0.35
        )
        ds2.xct = np.full((ds2.height, ds2.width), np.nan)
        ds2.yct = np.full((ds2.height, ds2.width), np.nan)
        compute_fields(
            field2,
            ds2,
            mask,
            method="SHG",
            polar_dir="counterclockwise",
            edge_contours=contour_map,
        )
        roi_map = np.ones((1, ds2.height, ds2.width), dtype=np.int32)
        row, header = compute_statistics_row(
            ds2, roi_map, AnalysisParams(method="SHG")
        )
        col_map = dict(zip(header, row[8:]))
        self.assertTrue(np.isfinite(float(col_map["MeanS2_contour"])))
        self.assertTrue(np.isfinite(float(col_map["MeanS4_contour"])))
        self.assertTrue(np.isfinite(float(col_map["MeanS_SHG_contour"])))
        self.assertAlmostEqual(float(col_map["MeanS2_contour"]), 0.6, delta=0.05)

    def test_audit_regressions_roi_map_masking_4polar_a0_and_validation(self) -> None:
        from pypolar.core.calibration import Calibration
        from pypolar.core.math_utils import adjust, enlarge_roi
        from pypolar.core.models import Variable

        # 1. compute_roi_map must zero out pixels below ilow even in non-per-ROI mode
        field, ds = self._make_harmonic_stack(rho_true_deg=30.0, s2_true=0.5, shape=(12, 12))
        ds.intensity = np.full((12, 12), 5.0, dtype=float)
        ds.intensity[2:5, 2:5] = 100.0
        ds.rois = [
            {
                "indx": 1,
                "label": (4.0, 4.0),
                "vertices": np.array([[1.0, 9.0, 9.0, 1.0], [1.0, 1.0, 9.0, 9.0]]),
                "ILow": "50",
                "select": True,
            }
        ]
        roi_map, mask = compute_roi_map(ds, np.ones((12, 12)), 0.0, False)
        self.assertEqual(roi_map[0, 3, 3], 1)
        self.assertEqual(roi_map[0, 7, 7], 0)
        self.assertFalse(bool(mask[0, 7, 7]))

        # override_roi_ilow=True enforces the global ilow over stored ROI ILow
        roi_map_ov, _ = compute_roi_map(
            ds, np.ones((12, 12)), 200.0, False, override_roi_ilow=True
        )
        self.assertEqual(int(np.count_nonzero(roi_map_ov)), 0)

        # 2. smooth_contours coerces even / small window_length safely
        contour = np.column_stack((np.arange(12, dtype=float), np.zeros(12)))
        smoothed = smooth_contours([contour], min_length=5, window_length=6)
        self.assertEqual(len(smoothed), 1)

        # 3. Validation errors in compute_fields
        with self.assertRaisesRegex(ValueError, "Calibration"):
            compute_fields(field, ds, np.ones((12, 12), dtype=bool), method="1PF", calibration=None)
        with self.assertRaisesRegex(ValueError, "4-channel"):
            compute_fields(
                field[:3],
                ds,
                np.ones((12, 12), dtype=bool),
                method="4POLAR 2D",
                calibration=Calibration("4POLAR 2D", interactive=False),
            )
        with self.assertRaisesRegex(ValueError, "polarization angles"):
            compute_fields(field[:2], ds, np.ones((12, 12), dtype=bool), method="SHG")

        # 4. Variable.histo guards degenerate bounds, polar3, and nbins < 1
        import matplotlib.pyplot as plt

        v = Variable(name="Rho", values=np.full((4, 4), 45.0))
        fig = plt.figure()
        try:
            v.histo(np.ones((4, 4), dtype=bool), htype="polar3", vmin=10.0, vmax=10.0, nbins=0, fig=fig)
            self.assertGreaterEqual(len(fig.axes), 1)
            self.assertGreaterEqual(len(fig.axes[0].patches), 1)
        finally:
            plt.close(fig)

        # 5. adjust() preserves float64 dynamic range on uint16 inputs
        u16 = np.array([[1000, 60000]], dtype=np.uint16)
        adj = adjust(u16, 0.5, 0.0, 65535.0)
        self.assertTrue(np.isfinite(adj).all())
        self.assertGreater(float(adj[0, 1]), float(adj[0, 0]))

        # 6. enlarge_roi stays bounded on collinear/sharp vertices without corner spikes
        sq = np.array([[0.0, 10.0, 10.0, 0.0], [0.0, 0.0, 10.0, 10.0]])
        enlarged_roi = enlarge_roi({"vertices": sq, "label": (5.0, 5.0)}, 2.0)
        enlarged = np.asarray(enlarged_roi["vertices"], dtype=float)
        self.assertEqual(enlarged.shape, sq.shape)
        self.assertLess(float(np.max(np.abs(enlarged))), 20.0)


if __name__ == "__main__":
    unittest.main()
