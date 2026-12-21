"""Unit tests for headless batch analysis and cooperative cancellation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
import tifffile

from pypolar.core.analysis import AnalysisParams
from pypolar.core.batch import (
    BatchJobConfig,
    clone_preloaded_inputs,
    process_single_stack,
    run_batch_sequence,
)
from pypolar.core.models import Stack


class TestBatchProcessing(unittest.TestCase):
    def _write_synthetic_tiff(
        self, path: Path, rho_deg: float = 40.0, nangle: int = 18
    ) -> None:
        alpha = np.linspace(0, 180, nangle, endpoint=False)
        rng = np.random.default_rng(7)
        mod = 1.0 + 0.4 * np.cos(2 * np.deg2rad(alpha - rho_deg))
        frames = (
            1000.0 * mod[:, None, None] * np.ones((nangle, 8, 8))
            + rng.normal(0.0, 2.0, size=(nangle, 8, 8))
        )
        tifffile.imwrite(str(path), np.clip(frames, 1, 65535).astype(np.uint16))

    def test_process_single_stack_from_disk_and_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tif = Path(tmp) / "fiber.tif"
            self._write_synthetic_tiff(tif, rho_deg=35.0)
            config = BatchJobConfig(
                params=AnalysisParams(
                    method="2PF",
                    polar_dir="counterclockwise",
                    dark=0.0,
                    ilow=10.0,
                ),
                manual_dark=True,
                save_csv=True,
                save_mat=True,
            )
            result = process_single_stack(tif, config)
            self.assertEqual([v.name for v in result.datastack.vars], ["Rho", "S2", "S4"])
            np.testing.assert_allclose(
                result.datastack.get_var("Rho").values, 35.0, atol=1.5
            )
            self.assertTrue((Path(tmp) / "fiber.csv").exists())
            self.assertTrue((Path(tmp) / "fiber.mat").exists())

    def test_run_batch_sequence_completion_and_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for idx in range(3):
                p = Path(tmp) / f"stack_{idx}.tif"
                self._write_synthetic_tiff(p, rho_deg=20.0 + idx * 15.0)
                files.append(p)

            config = BatchJobConfig(
                params=AnalysisParams(
                    method="SHG",
                    polar_dir="counterclockwise",
                    dark=0.0,
                    ilow=10.0,
                ),
                manual_dark=True,
                is_folder_batch=True,
            )

            # Full run
            seen = []
            completed, cancelled = run_batch_sequence(
                files,
                config,
                on_result=lambda i, n, res: seen.append((i, n, res.datastack.stem)),
            )
            self.assertFalse(cancelled)
            self.assertEqual(completed, 3)
            self.assertEqual(len(seen), 3)

            # Cooperative cancellation after 1 stack
            cancel_flag = {"stop": False}

            def _after_one(i: int, _n: int, _res) -> None:
                if i >= 1:
                    cancel_flag["stop"] = True

            completed_c, cancelled_c = run_batch_sequence(
                files,
                config,
                should_cancel=lambda: cancel_flag["stop"],
                on_result=_after_one,
            )
            self.assertTrue(cancelled_c)
            self.assertEqual(completed_c, 1)

    def test_clone_preloaded_inputs_isolates_gui_state(self) -> None:
        stack = Stack(Path("/tmp/live.tif"))
        stack.values = np.ones((4, 4, 4))
        rois = [{"indx": 1, "select": True, "vertices": np.zeros((2, 3))}]
        mask = np.ones((4, 4))

        s_copy, r_copy, m_copy, c_copy = clone_preloaded_inputs(
            stack, rois, mask, None
        )
        stack.values[0, 0, 0] = 999.0
        rois[0]["select"] = False
        mask[0, 0] = 0.0

        self.assertEqual(s_copy.values[0, 0, 0], 1.0)
        self.assertTrue(r_copy[0]["select"])
        self.assertEqual(m_copy[0, 0], 1.0)
        self.assertIsNone(c_copy)


if __name__ == "__main__":
    unittest.main()
