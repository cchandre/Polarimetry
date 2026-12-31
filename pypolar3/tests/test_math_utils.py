"""Unit tests for pypolar.core.math_utils."""

from __future__ import annotations

import unittest

import numpy as np

from pypolar.core.math_utils import (
    adjust,
    angle_edge,
    axis_limits_to_crop_limits,
    circularmean,
    clamp_crop_limits,
    convex_hull_roi,
    crop_limits_to_axis_limits,
    divide_ext,
    duplicate_roi,
    enlarge_roi,
    find_matches,
    find_roi_at_point,
    find_roi_center_at_point,
    find_roi_handle_at_point,
    find_roi_interactive_handle,
    fit_ellipse_roi,
    fit_rectangle_roi,
    format_geometry,
    hex_to_rgb,
    image_axis_limits,
    infer_roi_shape,
    make_ellipse_vertices,
    make_rectangle_vertices,
    make_specified_roi_vertices,
    move_polygon_vertex,
    point_in_polygon,
    resize_box_roi_vertices,
    roi_center,
    roi_interactive_handles,
    roi_oriented_box,
    roi_top_right_corner,
    rotate_points,
    rotate_roi,
    scale_roi,
    translate_roi,
    wrapto180,
)


class TestMathUtils(unittest.TestCase):
    def test_format_geometry(self) -> None:
        self.assertEqual(format_geometry((300, 150)), "300x150+400+300")
        self.assertEqual(
            format_geometry((640, 480), offset_x=10, offset_y=20), "640x480+10+20"
        )

    def test_circularmean_wraparound(self) -> None:
        # 175 deg and 5 deg are symmetric around 0/180 deg for axial data
        mean_angle = circularmean(np.array([175.0, 5.0]))
        self.assertTrue(
            np.isclose(mean_angle, 0.0, atol=1e-6)
            or np.isclose(mean_angle, 180.0, atol=1e-6)
        )
        self.assertAlmostEqual(circularmean(np.array([40.0, 50.0])), 45.0, places=6)
        self.assertTrue(np.isnan(circularmean(np.array([]))))

    def test_wrapto180(self) -> None:
        wrapped = wrapto180(np.array([-270.0, -90.0, 90.0, 270.0, 360.0]))
        np.testing.assert_allclose(wrapped, [90.0, -90.0, 90.0, -90.0, 0.0], atol=1e-6)

    def test_divide_ext_real_and_complex(self) -> None:
        real_res = divide_ext(np.array([1.0, 2.0, 0.0]), np.array([2.0, 0.0, 0.0]))
        self.assertAlmostEqual(real_res[0], 0.5)
        self.assertTrue(np.isnan(real_res[1]))
        self.assertTrue(np.isnan(real_res[2]))

        complex_num = np.array([2.0 + 4.0j, 1.0 + 1.0j])
        denom = np.array([2.0, 0.0])
        complex_res = divide_ext(complex_num, denom)
        self.assertEqual(complex_res[0], 1.0 + 2.0j)
        self.assertTrue(np.isnan(complex_res[1]))

    def test_angle_edge_horizontal_and_vertical(self) -> None:
        horiz = np.array([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]])
        angles, normals = angle_edge(horiz)
        np.testing.assert_allclose(angles, [0.0, 0.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(
            normals, [[0.0, -1.0], [0.0, -1.0], [0.0, -1.0]], atol=1e-6
        )

        # Degenerate zero-length contour produces clean zero normals
        degen = np.array([[5.0, 5.0], [5.0, 5.0], [5.0, 5.0]])
        _, degen_normals = angle_edge(degen)
        np.testing.assert_allclose(degen_normals, np.zeros((3, 2)), atol=1e-6)

        vert = np.array([[0.0, 0.0], [0.0, 1.0], [0.0, 2.0]])
        angles_v, _ = angle_edge(vert)
        np.testing.assert_allclose(angles_v, [90.0, 90.0, 90.0], atol=1e-6)

    def test_find_matches_within_tolerance(self) -> None:
        a = np.array([[0.0, 0.0], [10.0, 10.0], [100.0, 100.0]])
        b = np.array([[10.5, 9.5], [0.2, -0.1], [200.0, 200.0]])
        ma, mb = find_matches(a, b, tol=5.0)
        self.assertEqual(len(ma), 2)
        self.assertEqual(len(mb), 2)
        self.assertTrue(np.all(np.linalg.norm(ma - mb, axis=1) <= 5.0))

    def test_rotate_points_roundtrip(self) -> None:
        pts = np.array([[10.0, 20.0], [30.0, 5.0]])
        center = (15.0, 15.0)
        rotated = rotate_points(pts, 37.0, center)
        restored = rotate_points(rotated, -37.0, center)
        np.testing.assert_allclose(restored, pts, atol=1e-9)

    def test_adjust_no_sharpen_identity_gamma(self) -> None:
        field = np.linspace(10.0, 110.0, 25).reshape(5, 5)
        out = adjust(field, contrast=1.0, vmin=10.0, vmax=110.0, sharpen=False)
        np.testing.assert_allclose(out, field, atol=1e-6)

    def test_hex_to_rgb(self) -> None:
        self.assertEqual(hex_to_rgb("#FF7F4F"), (255, 127, 79))
        self.assertEqual(hex_to_rgb("000000"), (0, 0, 0))

    def test_make_rectangle_vertices_normalizes_drag_direction(self) -> None:
        # Dragged bottom-right to top-left should match top-left to bottom-right
        v1 = make_rectangle_vertices((10.0, 20.0), (50.0, 80.0))
        v2 = make_rectangle_vertices((50.0, 80.0), (10.0, 20.0))
        self.assertEqual(v1.shape, (2, 4))
        np.testing.assert_allclose(v1, v2)
        np.testing.assert_allclose(v1[0], [10.0, 50.0, 50.0, 10.0])
        np.testing.assert_allclose(v1[1], [20.0, 20.0, 80.0, 80.0])

    def test_make_ellipse_vertices_inscribed_in_bounding_box(self) -> None:
        verts = make_ellipse_vertices((20.0, 40.0), (60.0, 100.0), num_points=64)
        self.assertEqual(verts.shape, (2, 64))
        self.assertAlmostEqual(float(np.amin(verts[0])), 20.0, places=5)
        self.assertAlmostEqual(float(np.amax(verts[0])), 60.0, places=5)
        self.assertAlmostEqual(float(np.amin(verts[1])), 40.0, places=5)
        self.assertAlmostEqual(float(np.amax(verts[1])), 100.0, places=5)
        # Verify ellipse equation ((x-cx)/rx)^2 + ((y-cy)/ry)^2 == 1
        norm_r2 = ((verts[0] - 40.0) / 20.0) ** 2 + ((verts[1] - 70.0) / 30.0) ** 2
        np.testing.assert_allclose(norm_r2, 1.0, atol=1e-9)

    def test_rotated_rectangle_and_ellipse_preserve_center(self) -> None:
        rect = make_rectangle_vertices((10.0, 20.0), (50.0, 40.0), angle_deg=90.0)
        # Original 40x20 centered at (30, 30) becomes 20x40 centered at (30, 30)
        self.assertEqual(roi_center(rect), (30.0, 30.0))
        self.assertAlmostEqual(float(np.ptp(rect[0])), 20.0, places=6)
        self.assertAlmostEqual(float(np.ptp(rect[1])), 40.0, places=6)

        ell = make_ellipse_vertices((10.0, 20.0), (50.0, 40.0), angle_deg=90.0)
        cx, cy = roi_center(ell)
        self.assertAlmostEqual(cx, 30.0, places=5)
        self.assertAlmostEqual(cy, 30.0, places=5)
        self.assertAlmostEqual(float(np.ptp(ell[0])), 20.0, places=4)
        self.assertAlmostEqual(float(np.ptp(ell[1])), 40.0, places=4)

    def test_rotate_roi_roundtrip_and_angle_tracking(self) -> None:
        verts = make_rectangle_vertices((0.0, 0.0), (40.0, 20.0))
        roi = {
            "indx": 1,
            "label": (0.0, 0.0),
            "vertices": verts.copy(),
            "select": True,
        }
        rotate_roi(roi, 33.5)
        self.assertAlmostEqual(roi["angle"], 33.5, places=6)
        rotate_roi(roi, -33.5)
        np.testing.assert_allclose(roi["vertices"], verts, atol=1e-9)
        np.testing.assert_allclose(roi["label"], (0.0, 0.0), atol=1e-9)

    def test_point_in_polygon_and_find_roi_at_point(self) -> None:
        diamond = make_rectangle_vertices((0.0, 0.0), (20.0, 20.0), angle_deg=45.0)
        self.assertTrue(point_in_polygon((10.0, 10.0), diamond))
        # Original corner (0, 0) is outside a 45-deg rotated square centered at (10, 10)
        self.assertFalse(point_in_polygon((0.0, 0.0), diamond))

        r1 = {
            "indx": 1,
            "label": (0.0, 0.0),
            "vertices": make_rectangle_vertices((0.0, 0.0), (20.0, 20.0)),
            "select": False,
        }
        r2 = {
            "indx": 2,
            "label": (5.0, 5.0),
            "vertices": make_rectangle_vertices((5.0, 5.0), (25.0, 25.0)),
            "select": True,
        }
        # Unselected r1 is ignored; selected r2 is matched
        self.assertIsNone(find_roi_at_point([r1, r2], (2.0, 2.0)))
        self.assertEqual(find_roi_at_point([r1, r2], (15.0, 15.0)), 1)

    def test_image_axis_limits_and_crop_roundtrip(self) -> None:
        xlim, ylim = image_axis_limits(256, 128)
        self.assertEqual(xlim, (-0.5, 255.5))
        self.assertEqual(ylim, (127.5, -0.5))

        # Full image crop limits round-trip identically to image_axis_limits
        self.assertEqual(
            crop_limits_to_axis_limits(0, 256, 0, 128, 256, 128),
            (xlim, ylim),
        )
        self.assertEqual(
            axis_limits_to_crop_limits(xlim, ylim, 256, 128),
            (0, 256, 0, 128),
        )

        # Sub-region crop round-trips cleanly
        sub_xlim, sub_ylim = crop_limits_to_axis_limits(10, 50, 20, 80, 256, 128)
        self.assertEqual(sub_xlim, (9.5, 49.5))
        self.assertEqual(sub_ylim, (79.5, 19.5))
        self.assertEqual(
            axis_limits_to_crop_limits(sub_xlim, sub_ylim, 256, 128),
            (10, 50, 20, 80),
        )

    def test_clamp_crop_limits_handles_swapped_and_out_of_bounds(self) -> None:
        # Out-of-bounds and reversed values are clamped cleanly to [0, width] x [0, height]
        self.assertEqual(
            clamp_crop_limits(300, -10, 999, -5, width=100, height=60),
            (0, 100, 0, 60),
        )
        # Collapsed single-point crop expands to at least 1 pixel
        self.assertEqual(
            clamp_crop_limits(50, 50, 60, 60, width=100, height=60),
            (50, 51, 59, 60),
        )

    def test_imagej_roi_transforms_translate_scale_enlarge_and_center_rotate(self) -> None:
        verts = make_rectangle_vertices((10.0, 20.0), (50.0, 60.0))
        roi = {"indx": 1, "label": (10.0, 20.0), "vertices": verts.copy(), "select": True}

        # Translate
        translate_roi(roi, 5.0, -4.0)
        self.assertEqual(roi_center(roi["vertices"]), (35.0, 36.0))
        self.assertEqual(roi["label"], (15.0, 16.0))

        # Scale centered preserves center and doubles span (40 -> 80)
        scale_roi(roi, 2.0, 0.5, centered=True)
        self.assertEqual(roi_center(roi["vertices"]), (35.0, 36.0))
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][0])), 80.0, places=6)
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][1])), 20.0, places=6)

        # Enlarge (+5 px expands each side by 5 -> +10 px total span) & shrink back
        enlarge_roi(roi, 5.0)
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][0])), 90.0, places=5)
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][1])), 30.0, places=5)
        enlarge_roi(roi, -5.0)
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][0])), 80.0, places=5)
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][1])), 20.0, places=5)

        # Rotate around explicit image center
        rotate_roi(roi, 180.0, center=(50.0, 50.0))
        cx, cy = roi_center(roi["vertices"])
        self.assertAlmostEqual(cx, 65.0, places=5)
        self.assertAlmostEqual(cy, 64.0, places=5)

    def test_imagej_roi_specify_fit_hull_and_duplicate(self) -> None:
        # Specify centered rectangle rotated 90 deg
        verts, lbl = make_specified_roi_vertices(
            40.0, 20.0, 100.0, 80.0, shape="Rectangle", centered=True, angle_deg=90.0
        )
        self.assertEqual(roi_center(verts), (100.0, 80.0))
        self.assertAlmostEqual(float(np.ptp(verts[0])), 20.0, places=6)
        self.assertAlmostEqual(float(np.ptp(verts[1])), 40.0, places=6)

        # Specify top-left ellipse
        ell, ell_lbl = make_specified_roi_vertices(
            30.0, 10.0, 20.0, 40.0, shape="Oval", centered=False
        )
        self.assertAlmostEqual(ell_lbl[0], 35.0, places=5)
        self.assertAlmostEqual(ell_lbl[1], 45.0, places=5)

        # Concave polygon -> Convex Hull removes interior concave point
        concave = np.array(
            [[0.0, 20.0, 10.0, 20.0, 0.0], [0.0, 0.0, 10.0, 20.0, 20.0]], dtype=float
        )
        roi = {"indx": 1, "label": (0.0, 0.0), "vertices": concave, "select": True}
        convex_hull_roi(roi)
        self.assertEqual(roi["vertices"].shape[1], 4)

        # Fit Rectangle & Fit Ellipse
        fit_rectangle_roi(roi)
        self.assertEqual(roi["vertices"].shape, (2, 4))
        self.assertAlmostEqual(float(np.ptp(roi["vertices"][0])), 20.0, places=6)
        fit_ellipse_roi(roi)
        self.assertEqual(roi["vertices"].shape, (2, 64))
        self.assertAlmostEqual(roi_center(roi["vertices"])[0], 10.0, places=4)

        # Duplicate creates independent deep copy with new index and offset
        dup = duplicate_roi(roi, new_indx=2, offset=(5.0, -5.0))
        self.assertEqual(dup["indx"], 2)
        self.assertAlmostEqual(roi_center(dup["vertices"])[0], 15.0, places=4)
        self.assertAlmostEqual(roi_center(roi["vertices"])[0], 10.0, places=4)

    def test_find_roi_center_at_point(self) -> None:
        r1 = {
            "indx": 1,
            "label": (0.0, 0.0),
            "vertices": make_rectangle_vertices((0.0, 0.0), (20.0, 20.0)),  # center (10, 10)
            "select": False,
        }
        r2 = {
            "indx": 2,
            "label": (10.0, 10.0),
            "vertices": make_rectangle_vertices((10.0, 10.0), (30.0, 30.0)),  # center (20, 20)
            "select": True,
        }
        r3 = {
            "indx": 3,
            "label": (14.0, 14.0),
            "vertices": make_rectangle_vertices((14.0, 14.0), (34.0, 34.0)),  # center (24, 24)
            "select": True,
        }
        # Unselected ROI center is ignored
        self.assertIsNone(find_roi_center_at_point([r1, r2, r3], (10.0, 10.0), radius=5.0))
        # Outside hit radius returns None
        self.assertIsNone(find_roi_center_at_point([r1, r2, r3], (50.0, 50.0), radius=5.0))
        # Exact/near center hits closest selected ROI
        self.assertEqual(find_roi_center_at_point([r1, r2, r3], (20.5, 20.0), radius=6.0), 1)
        self.assertEqual(find_roi_center_at_point([r1, r2, r3], (23.5, 24.0), radius=6.0), 2)

    def test_roi_top_right_corner_and_handle_hit_testing(self) -> None:
        # Axis-aligned rectangle [10, 50] x [20, 60]: center=(30, 40), top-right=(50, 20)
        rect = make_rectangle_vertices((10.0, 20.0), (50.0, 60.0))
        self.assertEqual(roi_top_right_corner(rect), (50.0, 20.0))

        # Rotated rectangle still finds its visual top-right vertex (max x - y)
        rot_rect = make_rectangle_vertices((10.0, 20.0), (50.0, 60.0), angle_deg=20.0)
        tx, ty = roi_top_right_corner(rot_rect)
        self.assertGreater(tx, 30.0)
        self.assertLess(ty, 40.0)

        rois = [
            {"indx": 1, "label": (10.0, 20.0), "vertices": rect, "select": True},
        ]
        # Hovering near center returns (0, "center")
        self.assertEqual(find_roi_handle_at_point(rois, (31.0, 39.5), radius=5.0), (0, "center"))
        # Hovering near top-right corner returns (0, "rotate")
        self.assertEqual(find_roi_handle_at_point(rois, (49.0, 21.0), radius=5.0), (0, "rotate"))
        # Hovering near bottom-left corner returns None
        self.assertIsNone(find_roi_handle_at_point(rois, (10.0, 60.0), radius=5.0))

    def test_infer_roi_shape_and_interactive_handles(self) -> None:
        rect = make_rectangle_vertices((10.0, 20.0), (50.0, 60.0), angle_deg=25.0)
        ell = make_ellipse_vertices((10.0, 20.0), (70.0, 60.0), angle_deg=15.0)
        poly = np.array([[0.0, 30.0, 40.0, 10.0, 5.0], [0.0, 5.0, 25.0, 35.0, 15.0]])

        r_roi = {"indx": 1, "label": (10.0, 20.0), "vertices": rect, "select": True}
        e_roi = {"indx": 2, "label": (40.0, 40.0), "vertices": ell, "select": True}
        p_roi = {"indx": 3, "label": (0.0, 0.0), "vertices": poly, "select": True}

        self.assertEqual(infer_roi_shape(r_roi), "Rectangle")
        self.assertEqual(infer_roi_shape(e_roi), "Ellipse")
        self.assertEqual(infer_roi_shape(p_roi), "Polygon")

        # Rectangle & Ellipse have center + rotate + 7 resize handles (9 total)
        self.assertEqual(len(roi_interactive_handles(r_roi)), 9)
        self.assertEqual(len(roi_interactive_handles(e_roi)), 9)
        # 5-vertex polygon has center + rotate + 4 editable vertex handles (6 total)
        p_handles = roi_interactive_handles(p_roi)
        self.assertEqual(len(p_handles), 6)
        self.assertEqual(sum(1 for h in p_handles if h["kind"] == "vertex"), 4)

        # Hit-testing a polygon vertex returns kind == "vertex" with exact vertex_idx
        hit_v = find_roi_interactive_handle([p_roi], (10.5, 34.5), radius=5.0)
        self.assertIsNotNone(hit_v)
        self.assertEqual(hit_v["kind"], "vertex")
        self.assertEqual(hit_v["vertex_idx"], 3)

    def test_resize_box_roi_and_move_polygon_vertex(self) -> None:
        # 1. Axis-aligned rectangle [10, 50] x [20, 60]: drag right edge (+1, 0) to x=70
        rect = make_rectangle_vertices((10.0, 20.0), (50.0, 60.0))
        r_roi = {"indx": 1, "label": (10.0, 20.0), "vertices": rect, "shape": "Rectangle", "angle": 0.0}
        new_v, _, ang = resize_box_roi_vertices(r_roi, (1, 0), (70.0, 40.0))
        self.assertAlmostEqual(float(np.amin(new_v[0])), 10.0, places=5)  # left edge anchored
        self.assertAlmostEqual(float(np.amax(new_v[0])), 70.0, places=5)  # right edge moved
        self.assertAlmostEqual(float(np.ptp(new_v[1])), 40.0, places=5)   # height unchanged
        self.assertAlmostEqual(ang, 0.0, places=5)

        # 2. Aspect-ratio locked corner resize on bottom-right (+1, +1)
        ar_v, _, _ = resize_box_roi_vertices(r_roi, (1, 1), (90.0, 70.0), keep_aspect=True)
        self.assertAlmostEqual(float(np.ptp(ar_v[0])), float(np.ptp(ar_v[1])), places=5)

        # 3. Rotated rectangle (30 deg) preserves rotation angle on resize
        rot_rect = make_rectangle_vertices((10.0, 20.0), (50.0, 40.0), angle_deg=30.0)
        rot_roi = {"indx": 2, "label": (10.0, 20.0), "vertices": rot_rect, "shape": "Rectangle", "angle": 30.0}
        res_v, _, res_ang = resize_box_roi_vertices(rot_roi, (0, 1), (40.0, 60.0))
        self.assertAlmostEqual(res_ang, 30.0, places=5)
        _, _, new_h, check_ang = roi_oriented_box({"vertices": res_v, "shape": "Rectangle"})
        self.assertAlmostEqual(check_ang, 30.0, places=4)
        self.assertGreater(new_h, 20.0)

        # 4. Ellipse resize preserves 64 vertices and angle
        ell = make_ellipse_vertices((20.0, 20.0), (60.0, 50.0), angle_deg=15.0)
        e_roi = {"indx": 3, "label": (40.0, 35.0), "vertices": ell, "shape": "Ellipse", "angle": 15.0}
        e_new, _, e_ang = resize_box_roi_vertices(e_roi, (1, 0), (80.0, 35.0))
        self.assertEqual(e_new.shape, (2, 64))
        self.assertAlmostEqual(e_ang, 15.0, places=5)

        # 5. Polygon individual vertex edit (and label follows vertex 0)
        poly = {"indx": 4, "label": (0.0, 0.0), "vertices": np.array([[0.0, 20.0, 10.0], [0.0, 0.0, 20.0]])}
        move_polygon_vertex(poly, 0, (4.0, 6.0))
        self.assertEqual((poly["vertices"][0, 0], poly["vertices"][1, 0]), (4.0, 6.0))
        self.assertEqual(poly["label"], (4.0, 6.0))
        move_polygon_vertex(poly, 2, (12.0, 25.0))
        self.assertEqual((poly["vertices"][0, 2], poly["vertices"][1, 2]), (12.0, 25.0))


if __name__ == "__main__":
    unittest.main()
