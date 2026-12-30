# Tutorial 4: Normalizing $\rho$ to a Reference Angle or Boundary (PyPOLAR v3.0.0)

This tutorial demonstrates how to normalize molecular orientations ($\rho$) in **PyPOLAR v3.0.0** relative to either a **global reference axis** (Option A) or **local structural boundaries** detected automatically via Canny edge detection or imported from a mask (Option B), illustrated on a One-Photon Fluorescence (`1PF`) muscle stack (`Image1_muscle.tif`).

- **Companion video:** [Tutorial4_v3.mp4](./Tutorial4_v3.mp4) (`1920×1080`, `30 fps`, narrated, `02:15`)
- **Documentation & Wiki:** [github.com/cchandre/Polarimetry/wiki](https://github.com/cchandre/Polarimetry/wiki) · [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)

---

## Video Chapter Index

| Timestamp | Step | Action |
|---|---|---|
| `00:00` | Intro | Overview of reference-angle and local-boundary normalization of $\rho$ in PyPOLAR v3.0.0 |
| `00:14` | **1. Load & Threshold** | Drag & drop `Image1_muscle.tif` in `1PF` mode and set `Ilow = 135000` to isolate the bright striations |
| `00:22` | **Option A: Line Angle Tool** | Zoom into the striations on **Intensity**, click the right-rail **Angle** tool, and draw along a striation (`36.6°`) |
| `00:38` | **Option A: Reference Angle & Options** | Enter `Reference angle = 36.6°` and verify experimental parameters on **Advanced**; select **Sticks**, **Histogram**, $\rho$, and docked **Results** & **Figures** |
| `00:53` | **Option A: Synchronized Maps & Histograms** | Run analysis, view all 5 docked figures in `3` columns, and zoom synchronously (`124.7° → 88.1°` relative to the striations) |
| `01:14` | **Option B: Edge Detection & Live Undock** | Reset `Reference angle = 0°`, return to **Thresholding / Mask**, enable **Edge Detection → Compute from Threshold**, and undock the blue-accented **Edge Detection** panel to refine Canny contours live |
| `01:42` | **Option B: Verify Contours & Results** | Enable **Intensity** figure to inspect the `37°` green-yellow striation angle contours, zoom all 3 spatial maps synchronously, and review normalized metrics in **Results** |
| `02:09` | Outro | Summary and links |

---

## Step-by-Step Walkthrough

### 1. Load Stack & Isolate Bright Striations (`00:14` – `00:22`)
1. Select **Polarimetry Method → `1PF`** in the left sidebar and drag and drop `Image1_muscle.tif` onto PyPOLAR (or click **Open Data → Open File...**, `Ctrl+O` / `Cmd+O`).
2. Switch to **Thresholding / Mask** and raise **`Ilow`** (`135000`) to isolate the bright striations (you can also combine thresholding with masks or ROIs as covered in Tutorials 1 and 2).

---

### 2. Option A — Normalization to a Single Global Reference Angle (`00:22` – `01:14`)
Use Option A when normalizing molecular orientations relative to a single global axis (e.g., embryo axis, division axis, migration direction, or straight striations).

1. **Measure the Reference Axis:**
   - Switch to the **Intensity** tab and zoom into the structure of interest.
   - Click the **Angle / Line Measurement** button (triangle-ruler icon in the right rail of **Intensity**) and draw a line along a striation.
   - The native **Line Measurement** dialog reports the exact angle and distance (e.g., `Angle: 36.6°`, `Distance: 125 pixels`, plus micrometers if `px (nm)` is calibrated).
   > If you rotate the display with **Figure (°)** in **Advanced → Rotation & Reference Angle**, measure the reference angle on the newly rotated **Intensity** image.
2. **Enter Reference Angle & Verify Experimental Settings:**
   - Switch to the **Advanced** tab. Under **Rotation & Reference Angle**, enter **`36.6`** in **Reference angle (°)** and verify your experimental parameters (such as dark value and calibration data).
3. **Configure Docked Outputs:**
   - Switch to **Options**, check **Show** for **Sticks** and **Histogram**, check variable **$\rho$**, and enable **Dock results in Results tab** and **Dock figures in Figures tab** (with **Synchronize zoom / pan across figures** checked).
4. **Run Analysis & Compare Raw vs. Normalized $\rho$:**
   - Click **Run Analysis** (`Ctrl+R` / `Cmd+R`) and open the **Figures** tab with **Columns = 3** to inspect all 5 generated outputs side by side:
     - **Rho Sticks** & **Rho Histogram**: raw orientation $\rho = 124.71^\circ \pm 2.74^\circ$ (blue/violet).
     - **Rho_angle Sticks** & **Rho_angle Histograms** (`0°–180°` and folded `0°–90°`): normalized orientation $\rho_a = 88.11^\circ \pm 2.74^\circ$ (`0°–90°`: $87.27^\circ \pm 1.90^\circ$, cyan/teal), confirming dipole alignment nearly perpendicular to the striations.
   - Drag a zoom box once on **Rho Sticks**—**Rho_angle Sticks** zooms to the exact same region synchronously.

---

### 3. Option B — Normalization to Local Curved Boundaries (`01:14` – `02:09`)
Use Option B when normalizing molecular orientations relative to local structural boundaries such as cell contours, junctions, or curved filaments.

1. **Reset Reference Angle & Activate Edge Detection:**
   - Return to **Advanced** and reset **Reference angle (°)** to **`0.0`**.
   - Return to **Thresholding / Mask** and click the **Edge Detection** button at the bottom of the right rail (it turns **blue** while active).
   - In the **Edge Detection** dialog, choose:
     - **Compute from Threshold** — automatically extracts Canny edges from the current thresholded intensity image (detected contours appear in blue on **Thresholding / Mask**), or
     - **Download Mask** — loads a predefined binary `.png` boundary mask.
2. **Refine Contours in the Blue-Accented Edge Detection Tab (Undockable in v3.0.0):**
   - Switch to the newly inserted blue-accented **Edge Detection** tab to adjust:
     - **Canny Edge Detection:** `High threshold` (`100`), `Low threshold` (`60`), `Minimum length (px)` (`120`), and `Smoothing window (px)` (`25`).
     - **Analysis Layer:** `Distance from contour (px)` (`0`) and `Layer width (px)` (`10`).
   - *(New in v3.0.0)* Click the top-right **Undock** icon on **Edge Detection** to float the controls above **Thresholding / Mask** so you can watch the blue contours update **live** as you tune parameters.
3. **Verify Boundary Accuracy & Inspect Results:**
   - On **Options**, also check **Show** for **Intensity**, then click **Run Analysis** (`Ctrl+R`).
   - Open **Figures** (`Columns = 3`) to view all 6 outputs in a `2 × 3` grid and zoom once on **Intensity** to synchronously zoom **Intensity**, **Rho Sticks**, and **Rho_contour Sticks**:
     - **Intensity** overlays every detected boundary color-coded by its local tangent angle using the $\rho$ colormap (yellow-green $\approx 37^\circ$ striation angle) for immediate visual verification.
     - **Rho_contour Sticks** and **Rho_contour Histograms** (`0°–180°`: $\rho_c = 85.53^\circ \pm 10.63^\circ$; `0°–90°`: $\rho_c = 84.29^\circ \pm 9.57^\circ$) confirm perpendicular molecular alignment relative to each local boundary.
   - Open the **Results** tab to inspect and copy/export all raw and boundary-normalized summary columns (`MeanRho`, `StdRho`, `MeanRho_c_180`, `StdRho_c_180`, `MeanRho_c_90`, `StdRho_c_90`), which are also written to `.csv`, `.mat`, and `.xlsx` exports when selected.

---

## Key Enhancements Over v2 Tutorial 4
- **Native Line Measurement & Edge Choice Dialogs:** Crisp Dark/Light Qt 6 dialogs with pixel and calibrated micrometer (`px (nm)`) distance readouts.
- **Blue-Accented Undockable Edge Detection Tab:** Dedicated **Canny Edge Detection** and **Analysis Layer** cards that can be undocked over **Thresholding / Mask** for live contour tuning.
- **Docked 3-Column Figures + Synchronized Zoom:** View **Intensity** (color-coded boundary verification), **Rho Sticks**, **Rho_angle / Rho_contour Sticks**, and both `0°–180°` and `0°–90°` polar histograms in a single aligned grid—zooming all spatial maps simultaneously in one drag.
- **In-App Normalized Results Table:** Raw and normalized (`Rho_a` / `Rho_c`) summary metrics appear immediately in the **Results** tab for one-click copy or CSV export.
