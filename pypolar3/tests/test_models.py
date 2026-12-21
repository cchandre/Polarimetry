"""Unit tests for pypolar.core.models (Stack, DataStack, Variable)."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from pypolar.core.models import DataStack, Stack, Variable


class TestModels(unittest.TestCase):
    def _make_stack(self, shape=(18, 40, 40), fill=500.0) -> Stack:
        stack = Stack(Path("/tmp/sample_stack.tif"))
        stack.nangle, stack.height, stack.width = shape
        stack.values = np.full(shape, fill, dtype=np.float64)
        return stack

    def test_stack_get_intensity_dark_subtraction_and_binning(self) -> None:
        stack = self._make_stack(shape=(4, 10, 10), fill=100.0)
        intensity = stack.get_intensity(dark=25.0)
        np.testing.assert_allclose(intensity, 300.0)

        # Clamping below zero when dark > values
        zero_intensity = stack.get_intensity(dark=200.0)
        np.testing.assert_allclose(zero_intensity, 0.0)

        # Spatial binning preserves uniform field
        binned = stack.get_intensity(dark=25.0, bin_size=(3, 3))
        np.testing.assert_allclose(binned, 300.0)

    def test_stack_compute_dark_finds_darkest_block(self) -> None:
        stack = self._make_stack(shape=(4, 40, 40), fill=1000.0)
        stack.values[:, 20:40, 20:40] = 520.0
        self.assertAlmostEqual(stack.compute_dark(size_cell=20), 520.0, places=6)

        empty_stack = Stack(Path("/tmp/empty.tif"))
        self.assertEqual(empty_stack.compute_dark(), 0.0)

    def test_datastack_and_variable_lookup(self) -> None:
        stack = self._make_stack(shape=(4, 8, 12), fill=10.0)
        stack.intensity = stack.get_intensity()
        ds = DataStack(stack)
        rho = Variable("Rho", datastack=ds)
        psi = Variable("Psi", datastack=ds)
        s2 = Variable("S2", datastack=ds)
        ds.vars = [rho, psi, s2]

        self.assertEqual(rho.values.shape, (8, 12))
        self.assertTrue(np.all(np.isnan(rho.values)))
        self.assertIs(ds.get_var("Psi"), psi)
        self.assertIsNone(ds.get_var("NonExistent"))
        self.assertEqual(rho.unit_symbol, "\u00B0")
        self.assertEqual(s2.unit_symbol, "")
        self.assertEqual(s2.display_style, "{:.2f}")
        self.assertEqual(rho.display_style, "{:.0f}")

    def test_non_square_binning_and_rotated_imshow_preserves_zero(self) -> None:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from pypolar.core.analysis import bin_field

        # Horizontal gradient (constant along y, linear along x)
        stack = self._make_stack(shape=(2, 10, 10), fill=0.0)
        x_ramp = np.arange(10, dtype=float)[None, :]
        stack.values = np.broadcast_to(x_ramp, (2, 10, 10)).copy()

        # Binning only along height (bw=1, bh=5) leaves a purely horizontal ramp unchanged
        binned_h = stack.get_intensity(dark=0.0, bin_size=(1, 5))
        np.testing.assert_allclose(binned_h, 2.0 * np.broadcast_to(x_ramp, (10, 10)))

        # Binning only along width (bw=5, bh=1) smooths along x
        binned_w = stack.get_intensity(dark=0.0, bin_size=(5, 1))
        self.assertGreater(float(np.amax(np.abs(binned_w - binned_h))), 0.1)

        # bin_field uses the same (bw, bh) axis convention
        bf_h = bin_field(stack.values, (1, 5))
        np.testing.assert_allclose(bf_h, stack.values)

        # Variable.imshow with rotation must preserve valid 0.0 pixels at the center
        vals = np.zeros((16, 16), dtype=float)
        psi = Variable("Psi", values=vals)
        fig, ax = plt.subplots()
        try:
            handle = psi.imshow(vmin=0.0, vmax=180.0, rotation=30.0, ax=ax)
            arr = np.asarray(np.ma.filled(handle.get_array(), np.nan), dtype=float)
            self.assertTrue(np.isfinite(arr[8, 8]))
            self.assertAlmostEqual(float(arr[8, 8]), 0.0, places=3)
            # Corner rotated outside original image should be NaN
            self.assertTrue(np.isnan(arr[0, 0]))
        finally:
            plt.close(fig)


if __name__ == "__main__":
    unittest.main()
