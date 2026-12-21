"""Unit tests for pypolar.core.thresholding."""

from __future__ import annotations

import unittest

import numpy as np

from pypolar.core.thresholding import (
    AUTO_THRESHOLD_METHODS,
    compute_auto_threshold,
    compute_intensity_histogram,
    compute_retained_fraction,
)


class TestThresholding(unittest.TestCase):
    def _bimodal_image(self) -> np.ndarray:
        rng = np.random.default_rng(123)
        bg = rng.normal(100.0, 12.0, size=(80, 100))
        fg = rng.normal(900.0, 40.0, size=(20, 100))
        return np.vstack((bg, fg))

    def test_otsu_triangle_and_li_separate_bimodal_signal(self) -> None:
        img = self._bimodal_image()
        for method in ("Otsu", "Triangle", "Li"):
            thr = compute_auto_threshold(img, method=method)
            self.assertGreater(thr, 125.0, f"{method} threshold too low: {thr}")
            self.assertLess(thr, 800.0, f"{method} threshold too high: {thr}")

    def test_percentile_thresholds_are_monotonic(self) -> None:
        img = np.arange(100, dtype=float).reshape(10, 10)
        vals = [
            compute_auto_threshold(img, method=m)
            for m in ("P75", "P85", "P90", "P95")
        ]
        self.assertEqual(vals, sorted(vals))
        self.assertAlmostEqual(vals[0], np.percentile(img, 75), places=6)
        self.assertAlmostEqual(vals[-1], np.percentile(img, 95), places=6)

    def test_masked_auto_threshold_ignores_excluded_region(self) -> None:
        img = np.full((10, 10), 100.0)
        img[:5, :] = 1000.0  # bright region outside mask
        img[5:, 5:] = 300.0  # signal inside mask (100 vs 300)
        mask = np.zeros((10, 10), dtype=bool)
        mask[5:, :] = True
        thr = compute_auto_threshold(img, method="Otsu", mask=mask)
        self.assertGreater(thr, 100.0)
        self.assertLess(thr, 300.0)

    def test_edge_cases_and_invalid_method(self) -> None:
        self.assertEqual(compute_auto_threshold(np.array([]), "Otsu"), 0.0)
        self.assertEqual(compute_auto_threshold(np.full((4, 4), 42.0), "Otsu"), 42.0)
        with self.assertRaises(ValueError):
            compute_auto_threshold(self._bimodal_image(), method="UnknownMethod")

    def test_compute_intensity_histogram_log_and_linear(self) -> None:
        img = self._bimodal_image()
        hist_log = compute_intensity_histogram(img, nbins=64, log_scale=True)
        hist_lin = compute_intensity_histogram(img, nbins=64, log_scale=False)

        self.assertEqual(hist_log.counts.size, 64)
        self.assertEqual(hist_log.bin_edges.size, 65)
        self.assertAlmostEqual(float(np.amax(hist_log.display_heights)), 1.0, places=6)
        self.assertAlmostEqual(float(np.amax(hist_lin.display_heights)), 1.0, places=6)
        # Log scale boosts smaller foreground bins relative to linear scale
        self.assertGreater(
            float(np.mean(hist_log.display_heights)),
            float(np.mean(hist_lin.display_heights)),
        )

    def test_compute_retained_fraction(self) -> None:
        img = np.arange(100, dtype=float).reshape(10, 10)
        self.assertAlmostEqual(compute_retained_fraction(img, 50.0), 0.50, places=6)
        self.assertAlmostEqual(compute_retained_fraction(img, 0.0), 1.0, places=6)
        self.assertAlmostEqual(compute_retained_fraction(img, 200.0), 0.0, places=6)
        self.assertEqual(len(AUTO_THRESHOLD_METHODS), 7)


if __name__ == "__main__":
    unittest.main()
