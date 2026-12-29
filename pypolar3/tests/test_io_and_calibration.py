"""Unit tests for IO readers/writers and calibration data processing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import savemat

from pypolar.core.calibration import (
    CALIBRATION_CSV_HEADER,
    NO_DISTORTION_DISK,
    Calibration,
    format_calibration_data,
    get_lowest_std_psi,
    organize_per_disk,
)
from pypolar.core.models import DataStack, Stack, Variable
from pypolar.io.readers import (
    classify_dropped_paths,
    load_rois_from_file,
    read_csv,
)
from pypolar.io.writers import (
    merge_csv_files,
    merge_mat_files,
    save_calibration_csv,
    save_rois_imagej,
    save_rois_pyroi,
    save_stack_csv,
    save_stack_gif,
    save_stack_mat,
)


class TestIOAndCalibration(unittest.TestCase):
    def test_calibration_does_not_mutate_class_dict(self) -> None:
        before = dict(Calibration.DICT_4POLAR)
        # Non-interactive load with missing file fails gracefully without mutating DICT_4POLAR
        _ = Calibration(method="4POLAR 3D", label="no distortions", interactive=False)
        self.assertEqual(Calibration.DICT_4POLAR, before)
        self.assertIn("no distortions", Calibration.list_labels("1PF"))
        self.assertIn("no distortions", Calibration.list_labels("4POLAR 3D"))
        self.assertEqual(Calibration.list_labels("SHG"), [" "])

    def test_calibration_define_disk_and_4polar_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mat_path = tmp_path / "Disk_Test.mat"
            savemat(
                str(mat_path),
                {
                    "RoTest": np.full((5, 5), 42.0),
                    "PsiTest": np.full((5, 5), 88.0),
                    "NbMapValues": 5,
                },
            )
            cal_1pf = Calibration(method="1PF", file_path=mat_path, interactive=False)
            self.assertEqual(cal_1pf.name, "Disk_Test")
            self.assertEqual(cal_1pf.RhoPsi.shape, (5, 5, 2))
            self.assertEqual(len(cal_1pf.xy[0]), 5)

            txt_path = tmp_path / "Calib_th_3D.txt"
            np.savetxt(txt_path, np.eye(4))
            cal_4p = Calibration(
                method="4POLAR 3D", file_path=txt_path, interactive=False
            )
            self.assertEqual(cal_4p.invKmat.shape, (4, 4))

    def test_format_organize_and_rank_calibration_results(self) -> None:
        rows = [
            ["f1", 1, 10, 1, 80, 2, 100, 5, 0, 50, NO_DISTORTION_DISK, 480, 0, "cw", 1, 1],
            ["f2", 1, 12, 1, 90, 2, 100, 5, 0, 50, NO_DISTORTION_DISK, 480, 0, "cw", 1, 1],
            ["f1", 1, 10, 1, 85, 2, 100, 5, 0, 50, "Disk_Best", 480, 0, "cw", 1, 1],
            ["f2", 1, 12, 1, 86, 2, 100, 5, 0, 50, "Disk_Best", 480, 0, "cw", 1, 1],
        ]
        formatted, header = format_calibration_data(rows, CALIBRATION_CSV_HEADER)
        self.assertIn("DiskNumber", header)

        with tempfile.TemporaryDirectory() as tmp:
            csv_file = Path(tmp) / "calib.csv"
            save_calibration_csv(csv_file, formatted, header)
            read_header, read_rows = read_csv(csv_file)
            self.assertEqual(read_header, header)
            disk_data = organize_per_disk(read_rows, read_header)
            lowest, no_dist = get_lowest_std_psi(disk_data, count=1)
            self.assertEqual(list(lowest.keys()), ["Disk_Best"])
            self.assertIsNotNone(no_dist)
            self.assertGreater(no_dist["std_psi"], lowest["Disk_Best"]["std_psi"])

    def test_save_and_load_pyroi_roundtrip(self) -> None:
        rois = [
            {
                "indx": 1,
                "label": (1.0, 2.0),
                "vertices": np.array([[1.0, 5.0, 5.0], [2.0, 2.0, 6.0]]),
                "ILow": "10",
                "label 1": "cellA",
                "label 2": "",
                "label 3": "",
                "select": True,
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            roi_file = Path(tmp) / "test.pyroi"
            save_rois_pyroi(rois, roi_file)
            loaded = load_rois_from_file(roi_file)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["label 1"], "cellA")
            np.testing.assert_allclose(loaded[0]["vertices"], rois[0]["vertices"])

    def test_save_stack_csv_with_edge_contours_preserves_separate_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stack = Stack(Path(tmp) / "sample.tif")
            stack.nangle, stack.height, stack.width = 4, 3, 3
            ds = DataStack(stack)
            yy, xx = np.indices((3, 3), dtype=float)
            ds.xmap, ds.ymap = xx, yy
            ds.xct, ds.yct = xx.copy(), yy.copy()

            rho = Variable("Rho", values=np.full((3, 3), 30.0))
            psi = Variable("Psi", values=np.full((3, 3), 70.0))
            # Only 2 finite pixels in contour maps vs 9 in standard maps
            rho_ct_vals = np.full((3, 3), np.nan)
            rho_ct_vals[0, 0] = 15.0
            rho_ct_vals[0, 1] = 20.0
            psi_ct_vals = np.full((3, 3), np.nan)
            psi_ct_vals[0, 0] = 70.0
            psi_ct_vals[0, 1] = 70.0
            ds.vars = [
                rho,
                psi,
                Variable("Rho_contour", values=rho_ct_vals),
                Variable("Psi_contour", values=psi_ct_vals),
            ]
            roi_map = np.ones((1, 3, 3), dtype=np.int32)
            written = save_stack_csv(
                ds, roi_map, method="1PF", has_edge_contours=True
            )
            self.assertEqual(len(written), 2)

            # Main CSV must have all 9 rows (not truncated to 2 by contour filter)
            _, main_rows = read_csv(written[0])
            # Row 0 is column header (read_csv consumes line 0 metadata as header)
            self.assertEqual(main_rows[0], ["X", "Y", "Rho", "Psi"])
            self.assertEqual(len(main_rows) - 1, 9)

            # Contour CSV must have exactly 2 rows
            _, ct_rows = read_csv(written[1])
            self.assertEqual(ct_rows[0], ["X_ct", "Y_ct", "Rho_contour", "Psi_contour"])
            self.assertEqual(len(ct_rows) - 1, 2)

    def test_merge_mat_and_csv_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for idx, rho_val in enumerate((10.0, 20.0)):
                stack = Stack(folder / f"s{idx}.tif")
                stack.nangle, stack.height, stack.width = 4, 2, 2
                ds = DataStack(stack)
                yy, xx = np.indices((2, 2), dtype=float)
                ds.xmap, ds.ymap = xx, yy
                ds.vars = [
                    Variable("Rho", values=np.full((2, 2), rho_val)),
                    Variable("Psi", values=np.full((2, 2), 90.0)),
                ]
                roi_map = np.ones((1, 2, 2), dtype=np.int32)
                save_stack_mat(ds, roi_map, method="1PF")
                save_stack_csv(ds, roi_map, method="1PF")

            mat_merged, mat_vars = merge_mat_files(folder, "1PF")
            self.assertEqual(set(mat_vars), {"Rho", "Psi"})
            self.assertEqual(mat_merged["Rho"].size, 8)
            self.assertTrue((folder / f"{folder.stem}_ConcatHisto.mat").exists())

            csv_merged, csv_vars = merge_csv_files(folder)
            self.assertEqual(set(csv_vars), {"Rho", "Psi"})
            self.assertEqual(csv_merged["Rho"].size, 8)
            self.assertTrue((folder / f"{folder.stem}_ConcatData.csv").exists())

    def test_classify_dropped_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t1 = root / "stack_a.tif"
            t2 = root / "stack_b.TIFF"
            pyfig = root / "fig.pyfig"
            pyroi = root / "cells.pyroi"
            pyreg = root / "beads.pyreg"
            params_json = root / "params.json"
            txt = root / "notes.txt"
            empty_dir = root / "empty"
            tif_dir = root / "batch"
            empty_dir.mkdir()
            tif_dir.mkdir()
            for f in (
                t1,
                t2,
                pyfig,
                pyroi,
                pyreg,
                params_json,
                txt,
                tif_dir / "img1.tif",
                tif_dir / "img2.TIF",
            ):
                f.write_bytes(b"")

            p_single = classify_dropped_paths([t1])
            self.assertEqual(p_single.kind, "tiff_file")
            self.assertEqual(p_single.source, t1)

            p_multi = classify_dropped_paths([t2, t1])
            self.assertEqual(p_multi.kind, "tiff_files")
            self.assertEqual(p_multi.paths, [t1, t2])

            p_folder = classify_dropped_paths([tif_dir])
            self.assertEqual(p_folder.kind, "tiff_folder")
            self.assertEqual(len(p_folder.paths), 2)

            self.assertEqual(classify_dropped_paths([empty_dir]).kind, "empty_folder")
            self.assertEqual(classify_dropped_paths([pyfig]).kind, "pyfig")
            self.assertEqual(classify_dropped_paths([pyroi]).kind, "roi_file")
            self.assertEqual(classify_dropped_paths([pyreg]).kind, "pyreg")
            self.assertEqual(classify_dropped_paths([params_json]).kind, "parameters")
            self.assertEqual(classify_dropped_paths([txt]).kind, "unsupported")

    def test_save_stack_gif_clamps_crop_limits_to_image_size(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            stack = Stack(Path(tmp) / "movie.tif")
            stack.nangle, stack.height, stack.width = 3, 20, 30
            stack.values = np.linspace(0, 100, 3 * 20 * 30).reshape(3, 20, 30)

            # Out-of-bounds crop should be clamped cleanly to (30, 20)
            gif_path = save_stack_gif(
                stack, contrast=1.0, xylim=(-10, 500, -5, 400)
            )
            self.assertTrue(gif_path.exists())
            with Image.open(gif_path) as im:
                self.assertEqual(im.size, (30, 20))

            # Valid sub-crop should produce exact cropped dimensions (12, 8)
            gif_path = save_stack_gif(
                stack, contrast=1.0, xylim=(4, 16, 2, 10)
            )
            with Image.open(gif_path) as im:
                self.assertEqual(im.size, (12, 8))

    def test_save_and_load_imagej_rois_zip_and_single_roundtrip(self) -> None:
        rois = [
            {
                "indx": 1,
                "label": (10.5, 20.5),
                "vertices": np.array(
                    [[10.5, 50.5, 50.5, 10.5], [20.5, 20.5, 60.5, 60.5]]
                ),
                "label 1": "fiber",
                "select": True,
            },
            {
                "indx": 2,
                "label": (5.0, 5.0),
                "vertices": np.array([[5.0, 25.0, 15.0], [5.0, 10.0, 30.0]]),
                "label 1": "fiber",  # duplicate name should be deduplicated cleanly
                "select": True,
            },
            {
                "indx": 3,
                "label": (1.0, 1.0),
                "vertices": np.array([[1.0, 4.0, 4.0], [1.0, 1.0, 4.0]]),
                "label 1": "ignored",
                "select": False,
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Multi-ROI .zip export & round-trip (with deduplicated names)
            zip_out = save_rois_imagej(rois, root / "cells.zip")
            self.assertEqual(zip_out, root / "cells.zip")
            loaded = load_rois_from_file(zip_out)
            self.assertEqual(len(loaded), 3)
            self.assertEqual(
                [r["label 1"] for r in loaded], ["fiber", "fiber_2", "ignored"]
            )
            np.testing.assert_allclose(loaded[0]["vertices"], rois[0]["vertices"], atol=1e-4)

            # selected_only=True filters out unselected ROI #3
            sel_zip = save_rois_imagej(rois, root / "selected.zip", selected_only=True)
            self.assertEqual(len(load_rois_from_file(sel_zip)), 2)

            # Single ROI .roi export & round-trip
            single_out = save_rois_imagej([rois[0]], root / "one.roi")
            self.assertEqual(single_out, root / "one.roi")
            loaded_one = load_rois_from_file(single_out)
            self.assertEqual(len(loaded_one), 1)
            self.assertEqual(loaded_one[0]["label 1"], "fiber")
            np.testing.assert_allclose(loaded_one[0]["vertices"], rois[0]["vertices"], atol=1e-4)

            # Multiple ROIs saved with .roi path automatically promote to .zip
            auto_zip = save_rois_imagej(rois[:2], root / "multi.roi")
            self.assertEqual(auto_zip, root / "multi.zip")
            self.assertEqual(len(load_rois_from_file(auto_zip)), 2)

    def test_4polar_matrix_storage_export_filename_and_dialog(self) -> None:
        from datetime import date

        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        from pypolar.core.calibration import (
            default_4polar_export_filename,
            save_4polar_matrix,
        )
        from pypolar.ui.app import Polarimetry
        from pypolar.ui.dialogs import CalibrationMatrixDialog

        # Default export filename format: Calib_YYMMDD_nD.txt
        self.assertEqual(
            default_4polar_export_filename(2, today=date(2026, 12, 21)),
            "Calib_261221_2D.txt",
        )
        self.assertEqual(
            default_4polar_export_filename(3, today=date(2026, 12, 21)),
            "Calib_261221_3D.txt",
        )

        # Calibration preserves raw Kmat and round-trips through save_4polar_matrix
        c2 = Calibration("4POLAR 2D", interactive=False)
        self.assertIsNotNone(c2.Kmat)
        self.assertEqual(c2.Kmat.shape, (4, 3))
        self.assertEqual(c2.invKmat.shape, (3, 4))

        with tempfile.TemporaryDirectory() as tmp:
            out = save_4polar_matrix(c2.Kmat, Path(tmp) / "Calib_261221_2D.txt")
            c2_reloaded = Calibration("4POLAR 2D", file_path=out, interactive=False)
            np.testing.assert_allclose(c2_reloaded.Kmat, c2.Kmat, atol=1e-6)
            np.testing.assert_allclose(c2_reloaded.invKmat, c2.invKmat, atol=1e-6)

        # Dialog behavior: 4POLAR button swap, editable toggle, Save updates CD
        app = QApplication.instance() or QApplication([])
        win = Polarimetry()
        win._apply_method_silently("4POLAR 2D")
        app.processEvents()
        self.assertTrue(win.view_disk_btn.isHidden())
        self.assertTrue(win.wizard_btn.isHidden())
        self.assertFalse(win.edit_calib_matrix_btn.isHidden())

        dlg = CalibrationMatrixDialog(win, "4POLAR 2D")
        self.assertFalse(dlg.editable_switch.isChecked())
        self.assertFalse(dlg.show_pinv_switch.isChecked())
        self.assertTrue(np.isfinite(dlg.condition_number))
        self.assertIn("well-conditioned", dlg.diag_label.text())
        self.assertFalse(
            bool(dlg.table.item(0, 0).flags() & Qt.ItemFlag.ItemIsEditable)
        )
        dlg.editable_switch.setChecked(True)
        self.assertTrue(
            bool(dlg.table.item(0, 0).flags() & Qt.ItemFlag.ItemIsEditable)
        )
        dlg.table.item(0, 0).setText("0.5123")

        # Toggling Show K+ displays read-only (3 x 4) pseudo-inverse while preserving K on Save
        dlg.show_pinv_switch.setChecked(True)
        self.assertEqual(dlg.table.rowCount(), 3)
        self.assertEqual(dlg.table.columnCount(), 4)
        self.assertFalse(dlg.editable_switch.isEnabled())
        dlg._on_save()
        self.assertAlmostEqual(float(win.CD.Kmat[0, 0]), 0.5123, places=4)

        # Toggling Show K+ back off restores the (4 x 3) K table
        dlg.show_pinv_switch.setChecked(False)
        self.assertEqual(dlg.table.rowCount(), 4)
        self.assertEqual(dlg.table.columnCount(), 3)
        self.assertTrue(dlg.editable_switch.isEnabled())

        # Singular matrix updates diagnostics label with singular warning
        dlg.set_matrix(np.zeros((4, 3), dtype=np.float64))
        self.assertIn("singular", dlg.diag_label.text().lower())
        dlg.close()
        win.close()

    def test_save_stack_mat_uses_float32_and_masked_coords_and_imagej_luts(self) -> None:
        import tifffile
        from scipy.io import loadmat

        from pypolar.io.writers import save_imagej_composite_tif

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            stack = Stack(folder / "mat_check.tif")
            stack.nangle, stack.height, stack.width = 4, 4, 4
            stack.intensity = np.full((4, 4), 100.0)
            ds = DataStack(stack)
            yy, xx = np.indices((4, 4), dtype=float)
            ds.xmap, ds.ymap = xx.copy(), yy.copy()
            # Introduce NaNs in unmasked pixels
            rho_vals = np.full((4, 4), np.nan)
            rho_vals[1, 2] = 42.5
            rho_vals[2, 3] = 84.25
            ds.xmap[np.isnan(rho_vals)] = np.nan
            ds.ymap[np.isnan(rho_vals)] = np.nan
            psi_vals = np.full((4, 4), np.nan)
            psi_vals[1, 2] = 95.0
            psi_vals[2, 3] = 105.0
            ds.vars = [
                Variable("Rho", values=rho_vals),
                Variable("Psi", values=psi_vals),
            ]
            roi_map = np.ones((1, 4, 4), dtype=np.int32)

            mat_path = save_stack_mat(ds, roi_map, method="1PF")
            loaded = loadmat(str(mat_path))
            self.assertEqual(loaded["Rho"].dtype, np.float32)
            self.assertEqual(loaded["X"].ravel().tolist(), [2, 3])
            self.assertEqual(loaded["Y"].ravel().tolist(), [1, 2])
            np.testing.assert_allclose(loaded["Rho"].ravel(), [42.5, 84.25], rtol=1e-5)

            # ImageJ composite TIFF must write planar (3, 256) LUTs
            ij_path = save_imagej_composite_tif(ds, ds.vars[0], colorblind=False)
            self.assertTrue(ij_path.is_file())
            with tifffile.TiffFile(ij_path) as tf:
                luts = tf.imagej_metadata["LUTs"]
                self.assertEqual(len(luts), 2)
                self.assertEqual(luts[0].shape, (3, 256))
                self.assertEqual(luts[1].shape, (3, 256))

    def test_p1_p2_io_and_calibration_regressions(self) -> None:
        from pypolar.core.calibration import get_lowest_std_psi, organize_per_disk
        from pypolar.io.readers import list_tiff_files
        from pypolar.io.writers import _sanitize_excel_sheet_title

        # 4POLAR 3D label list must not include 2D calibration files
        labels_3d = Calibration.list_labels("4POLAR 3D")
        self.assertTrue(all("_2D" not in lbl for lbl in labels_3d))

        # NaN values in calibration ranking must not outrank valid disks
        header = ["Calibration", "DiskNumber", "MeanPsi", "MeanRho"]
        rows = [
            ["disk_nan", 1, float("nan"), float("nan")],
            ["disk_good", 2, 100.0, 45.0],
            ["disk_good", 2, 102.0, 46.0],
        ]
        summary = organize_per_disk(rows, header)
        top_disks, _ = get_lowest_std_psi(summary, 1)
        self.assertEqual(list(top_disks.keys()), ["disk_good"])

        # Excel sheet title sanitizer removes forbidden characters and enforces 31-char max
        cleaned = _sanitize_excel_sheet_title("a:b[c]*d?/\\e_" + "x" * 40)
        self.assertLessEqual(len(cleaned), 31)
        for bad in ("[", "]", ":", "*", "?", "/", "\\"):
            self.assertNotIn(bad, cleaned)

        # list_tiff_files skips macOS AppleDouble ._*.tif dotfiles; merge_csv_files skips *_contour.csv & non-numeric
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "._hidden.tif").write_bytes(b"")
            (root / "sample_b.tif").write_bytes(b"")
            (root / "Sample_A.TIFF").write_bytes(b"")
            listed = [p.name for p in list_tiff_files(root)]
            self.assertEqual(listed, ["Sample_A.TIFF", "sample_b.tif"])

            (root / "cell1.csv").write_text(
                "PyPOLAR export\nX,Y,Rho,Psi\n1,2,45.0,90.0\n", encoding="utf-8"
            )
            (root / "cell1_contour.csv").write_text(
                "PyPOLAR export\nX,Y,Rho\n1,2,120.0\n", encoding="utf-8"
            )
            (root / "summary_notes.csv").write_text(
                "Summary\nName,Rho\ncell1,not_a_number\n", encoding="utf-8"
            )
            (root / "._cell1.csv").write_text(
                "PyPOLAR export\nX,Y,Rho\n1,2,999.0\n", encoding="utf-8"
            )
            merged, vars_found = merge_csv_files(root)
            self.assertEqual(vars_found, ["Rho", "Psi"])
            np.testing.assert_allclose(merged["Rho"], [45.0])
            np.testing.assert_allclose(merged["Psi"], [90.0])

    def test_mask_and_roi_name_matching_rules_for_batch_vs_single(self) -> None:
        from PIL import Image

        from pypolar.core.analysis import AnalysisParams
        from pypolar.core.batch import (
            BatchJobConfig,
            process_single_stack,
            validate_batch_matching_files,
        )
        from pypolar.io.readers import resolve_mask_for_stack, resolve_rois_for_stack

        def _write_shg_tiff(path: Path) -> None:
            import tifffile

            nangle, h, w = 8, 8, 8
            angles = np.linspace(0.0, np.pi, nangle, endpoint=False)
            signal = 200.0 + 100.0 * np.cos(2.0 * (angles - np.deg2rad(30.0)))
            stack = np.broadcast_to(signal[:, None, None], (nangle, h, w)).astype(
                np.uint16
            )
            tifffile.imwrite(str(path), stack)

        sample_roi = [
            {
                "indx": 1,
                "label": (4.0, 4.0),
                "vertices": np.array([[1.0, 6.0, 6.0, 1.0], [1.0, 1.0, 6.0, 6.0]]),
                "ILow": "0",
                "label 1": "cell",
                "label 2": "",
                "label 3": "",
                "select": True,
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s1 = root / "stack1.tif"
            s2 = root / "stack2.tif"
            _write_shg_tiff(s1)
            _write_shg_tiff(s2)

            # 1. Batch with folder of multiple masks enforces matching names
            multi_mask_dir = root / "masks_multi"
            multi_mask_dir.mkdir()
            mask_img = Image.fromarray(np.full((8, 8), 255, dtype=np.uint8))
            mask_img.save(multi_mask_dir / "stack1.png")
            mask_img.save(multi_mask_dir / "other_name.png")

            cfg_batch_masks = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="Mask",
                mask_folder=multi_mask_dir,
                is_folder_batch=True,
            )
            missing = validate_batch_matching_files([s1, s2], cfg_batch_masks)
            self.assertEqual(len(missing), 1)
            self.assertIn("stack2.png", missing[0])
            # Matching stack succeeds, non-matching stack raises FileNotFoundError
            process_single_stack(s1, cfg_batch_masks)
            with self.assertRaises(FileNotFoundError):
                process_single_stack(s2, cfg_batch_masks)

            # 2. Batch with a SINGLE mask (either single file or 1-file folder) does NOT enforce matching names
            single_mask_dir = root / "masks_single"
            single_mask_dir.mkdir()
            shared_mask = single_mask_dir / "arbitrary_mask.png"
            mask_img.save(shared_mask)
            self.assertEqual(
                resolve_mask_for_stack(single_mask_dir, "stack2.tif", enforce_match=True),
                shared_mask,
            )
            cfg_single_mask_folder = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="Mask",
                mask_folder=single_mask_dir,
                is_folder_batch=True,
            )
            self.assertEqual(
                validate_batch_matching_files([s1, s2], cfg_single_mask_folder), []
            )
            process_single_stack(s2, cfg_single_mask_folder)

            # 3. Batch with folder of multiple .pyroi files enforces matching names
            multi_roi_dir = root / "rois_multi"
            multi_roi_dir.mkdir()
            save_rois_pyroi(sample_roi, multi_roi_dir / "stack1.pyroi")
            save_rois_pyroi(sample_roi, multi_roi_dir / "unrelated.pyroi")

            cfg_batch_rois = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="ROI",
                roi_folder=multi_roi_dir,
                is_folder_batch=True,
            )
            missing_rois = validate_batch_matching_files([s1, s2], cfg_batch_rois)
            self.assertEqual(len(missing_rois), 1)
            self.assertIn("stack2.pyroi", missing_rois[0])
            res1 = process_single_stack(s1, cfg_batch_rois)
            self.assertEqual(len(res1.datastack.rois), 1)
            with self.assertRaises(FileNotFoundError):
                process_single_stack(s2, cfg_batch_rois)

            # 4. Batch with a SINGLE ROI file (file or 1-file folder) does NOT enforce matching names
            single_roi_dir = root / "rois_single"
            single_roi_dir.mkdir()
            shared_roi = single_roi_dir / "common_rois.pyroi"
            save_rois_pyroi(sample_roi, shared_roi)
            self.assertEqual(
                resolve_rois_for_stack(single_roi_dir, "stack2.tif", enforce_match=True),
                shared_roi,
            )
            cfg_single_roi_folder = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="ROI",
                roi_folder=single_roi_dir,
                is_folder_batch=True,
            )
            self.assertEqual(
                validate_batch_matching_files([s1, s2], cfg_single_roi_folder), []
            )
            res2 = process_single_stack(s2, cfg_single_roi_folder)
            self.assertEqual(len(res2.datastack.rois), 1)

            # 5. Single-stack analysis does NOT enforce matching names for masks or ROIs
            cfg_single_stack_mask = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="Mask",
                mask_file=shared_mask,
                is_folder_batch=False,
            )
            process_single_stack(s2, cfg_single_stack_mask)
            cfg_single_stack_roi = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="ROI",
                roi_file=shared_roi,
                is_folder_batch=False,
            )
            res_single = process_single_stack(s2, cfg_single_stack_roi)
            self.assertEqual(len(res_single.datastack.rois), 1)
            # Even with a multi-file folder, single-stack analysis does not raise on non-matching name
            cfg_single_stack_multi_dir = BatchJobConfig(
                params=AnalysisParams(method="SHG", ilow=0.0),
                analysis_option="Mask",
                mask_folder=multi_mask_dir,
                is_folder_batch=False,
            )
            process_single_stack(s2, cfg_single_stack_multi_dir)

    def test_drag_and_drop_png_mask_classification_and_validation(self) -> None:
        from PIL import Image

        from pypolar.io.readers import load_and_validate_mask_file

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            valid_mask = root / "any_mask_name.png"
            arr = np.zeros((8, 10), dtype=np.uint8)
            arr[2:6, 3:8] = 255
            Image.fromarray(arr).save(valid_mask)

            # Drag-and-drop classifies .png as mask_file
            payload = classify_dropped_paths([valid_mask])
            self.assertEqual(payload.kind, "mask_file")
            self.assertEqual(payload.source, valid_mask)

            # Valid binary mask matching (8, 10) loads normalized to {0.0, 1.0}
            loaded = load_and_validate_mask_file(valid_mask, (8, 10))
            self.assertEqual(loaded.shape, (8, 10))
            self.assertEqual(set(np.unique(loaded).tolist()), {0.0, 1.0})

            # Wrong dimensions rejected
            with self.assertRaisesRegex(ValueError, "do not match"):
                load_and_validate_mask_file(valid_mask, (12, 12))

            # Color RGB image rejected
            rgb_png = root / "photo.png"
            rgb = np.zeros((8, 10, 3), dtype=np.uint8)
            rgb[:, :, 0] = 255
            Image.fromarray(rgb).save(rgb_png)
            with self.assertRaisesRegex(ValueError, "color image"):
                load_and_validate_mask_file(rgb_png, (8, 10))

            # Non-binary multi-level grayscale image rejected
            gray_png = root / "gradient.png"
            Image.fromarray(np.arange(80, dtype=np.uint8).reshape(8, 10)).save(gray_png)
            with self.assertRaisesRegex(ValueError, "not a binary mask"):
                load_and_validate_mask_file(gray_png, (8, 10))

            # All-zero empty mask rejected
            empty_png = root / "empty.png"
            Image.fromarray(np.zeros((8, 10), dtype=np.uint8)).save(empty_png)
            with self.assertRaisesRegex(ValueError, "empty"):
                load_and_validate_mask_file(empty_png, (8, 10))

            # Corrupt PNG rejected
            bad_png = root / "corrupt.png"
            bad_png.write_bytes(b"not a png file")
            with self.assertRaisesRegex(ValueError, "valid PNG"):
                load_and_validate_mask_file(bad_png, (8, 10))

    def test_audit_regressions_io_readers_writers_and_calibration(self) -> None:
        import matplotlib.pyplot as plt
        import openpyxl
        from PIL import Image
        from scipy.io import loadmat

        from pypolar.core.analysis import AnalysisParams
        from pypolar.core.calibration import Calibration, save_4polar_matrix
        from pypolar.core.models import DataStack, Stack, Variable
        from pypolar.core.presets import AnalysisPreset, save_preset
        from pypolar.io.readers import (
            load_and_validate_mask_file,
            resolve_mask_for_stack,
            resolve_rois_for_stack,
        )
        from pypolar.io.writers import (
            append_stats_excel,
            save_figure,
            save_stack_gif,
            save_stack_mat,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Palette (P) and Grayscale+Alpha (LA) binary PNG masks load cleanly
            arr = np.zeros((8, 10), dtype=np.uint8)
            arr[2:6, 3:7] = 255
            p_png = root / "palette_mask.png"
            Image.fromarray(arr, mode="L").convert("P").save(p_png)
            loaded_p = load_and_validate_mask_file(p_png, (8, 10))
            self.assertEqual(set(np.unique(loaded_p).tolist()), {0.0, 1.0})

            la_png = root / "la_mask.png"
            Image.fromarray(arr, mode="L").convert("LA").save(la_png)
            loaded_la = load_and_validate_mask_file(la_png, (8, 10))
            self.assertEqual(set(np.unique(loaded_la).tolist()), {0.0, 1.0})

            # 2. Case-insensitive sidecar stem/extension matching
            case_dir = root / "case_dir"
            case_dir.mkdir()
            (case_dir / "SampleA.PNG").write_bytes(p_png.read_bytes())
            (case_dir / "SampleB.PNG").write_bytes(p_png.read_bytes())
            self.assertIsNotNone(
                resolve_mask_for_stack(case_dir, "samplea.tif", enforce_match=True)
            )
            (case_dir / "SampleA.PYROI").write_bytes(b"roi-placeholder")
            (case_dir / "SampleB.PYROI").write_bytes(b"roi-placeholder")
            self.assertIsNotNone(
                resolve_rois_for_stack(case_dir, "samplea.tif", enforce_match=True)
            )

            # 3. Dotted stems preserved by save_4polar_matrix and save_preset
            mat_path = save_4polar_matrix(np.eye(4), root / "calib.v2")
            self.assertEqual(mat_path.name, "calib.v2.txt")
            cal_check = Calibration("4POLAR 3D", interactive=False)
            cal_check.load_4polar_matrix(mat_path, dim=3)
            assert cal_check.Kmat is not None
            np.testing.assert_allclose(cal_check.Kmat, np.eye(4))

            preset_path = save_preset(AnalysisPreset(name="p"), root / "preset.v1")
            self.assertEqual(preset_path.name, "preset.v1.json")

            # 4. save_stack_mat with edge contours aligns non-contour variable lengths to X/Y
            stack = Stack(root / "cell.tif")
            stack.nangle, stack.height, stack.width = 4, 4, 4
            stack.values = np.linspace(100.0, 200.0, 4 * 4 * 4).reshape(4, 4, 4)
            stack.intensity = stack.values.sum(axis=0)
            ds = DataStack(stack)
            ds.method = "SHG"
            rho_vals = np.full((4, 4), np.nan)
            rho_vals[1:3, 1:3] = 45.0
            s2_vals = np.full((4, 4), 0.5)  # finite everywhere, unlike Rho
            ds.vars = [
                Variable(name="Rho", values=rho_vals),
                Variable(name="S2", values=s2_vals),
            ]
            ds.xmap, ds.ymap = np.meshgrid(np.arange(4), np.arange(4))
            ds.intmap = ds.intensity.copy()
            ds.xct = np.full((4, 4), np.nan)
            ds.yct = np.full((4, 4), np.nan)
            mat_out = save_stack_mat(
                ds, np.ones((1, 4, 4), dtype=np.int32), "SHG", has_edge_contours=True
            )
            loaded_mat = loadmat(str(mat_out))
            self.assertEqual(loaded_mat["X"].size, loaded_mat["S2"].size)
            self.assertEqual(loaded_mat["X"].size, 4)

            # 5. append_stats_excel creates a new sheet when column headers change
            xlsx = root / "stats.xlsx"
            append_stats_excel(
                xlsx, "run", ds, np.ones((1, 4, 4), dtype=np.int32), AnalysisParams(method="SHG")
            )
            ds_1pf = DataStack(stack)
            ds_1pf.method = "1PF"
            ds_1pf.intmap = ds_1pf.intensity.copy()
            ds_1pf.vars = [
                Variable(name="Rho", values=rho_vals),
                Variable(name="Psi", values=np.full((4, 4), 90.0)),
            ]
            append_stats_excel(
                xlsx, "run", ds_1pf, np.ones((1, 4, 4), dtype=np.int32), AnalysisParams(method="1PF")
            )
            wb = openpyxl.load_workbook(xlsx)
            self.assertEqual(len(wb.sheetnames), 2)

            # 6. save_figure rejects unsupported extensions and save_stack_gif normalizes non-zero min
            fig, _ax = plt.subplots()
            try:
                with self.assertRaises(ValueError):
                    save_figure(fig, root / "bad", ".bmp")
            finally:
                plt.close(fig)

            gif_out = save_stack_gif(stack, contrast=1.0)
            self.assertTrue(gif_out.exists())
            self.assertGreater(gif_out.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
