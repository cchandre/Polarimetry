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


if __name__ == "__main__":
    unittest.main()
