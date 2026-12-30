# Tutorial 2: Masks & ROI Management (PyPOLAR v3.0.0)

This tutorial demonstrates all three pixel-selection workflows in **PyPOLAR v3.0.0** on a One-Photon Fluorescence (`1PF`) stack (`Image3_SF_AF488.tif`): predefined binary `.png` masks, interactive manual ROIs with per-ROI thresholds, direct on-canvas editing and right-click options, and importing/exporting ROIs (`.pyroi` and ImageJ/Fiji `.zip`) with per-ROI analysis.

- **Companion video:** [Tutorial2_v3.mp4](./Tutorial2_v3.mp4) (`1920×1080`, `30 fps`, narrated, `02:25`)
- **Documentation & Wiki:** [github.com/cchandre/Polarimetry/wiki](https://github.com/cchandre/Polarimetry/wiki) · [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)

---

## Video Chapter Index

| Timestamp | Step | Action |
|---|---|---|
| `00:00` | Intro | Overview of binary masks, manual ROIs, and the native ROI Manager in v3.0.0 |
| `00:12` | **Option A: Binary PNG Mask** | Drag & drop `Image3_SF_AF488.png` (or select **Analysis Mode → Mask**) to isolate segmented regions |
| `00:28` | **Option B: ROI Shape Options & ROI 1** | Switch to **Thresholding**, set `Ilow = 300000`, open the gear **⚙** menu → **ROI Shape**, then draw ROI 1 over the left fiber |
| `00:44` | **Option B: ROI 2 & On-Canvas Editing** | Raise `Ilow = 340000`, draw ROI 2 over the right fiber, then hover to **move**, **rotate**, drag a **vertex**, and **right-click** for further options |
| `01:08` | **Option B: Per-ROI Thresholds (ROI 3)** | Lower `Ilow = 55000` and draw ROI 3 over dimmer cortical actin |
| `01:18` | **ROI Manager (`Ctrl+M`)** | Open the native tabular ROI Manager, assign labels (`Fiber A`, `Fiber B`, `Cortex`), and delete ROI 3 |
| `01:31` | **Option C: Save, Export ImageJ & Load ROIs** | From the ROI Manager, save `.pyroi`, export ImageJ/Fiji `.zip`, and click **Load ROIs** to reload regions onto a matching stack |
| `01:44` | **Per-ROI Output Options** | Select **Sticks** and **Histogram** for $\rho$, check **Per ROI**, and dock **Results** & **Figures** |
| `01:54` | **Experimental Parameters, Results & Highlight** | Verify experimental parameters, run analysis, inspect per-ROI rows in **Results**, and click an ROI row to highlight it in orange on **Intensity** |
| `02:12` | **Per-ROI Figures & Outro** | Switch **Figures** to `3` columns to compare **Rho Sticks** alongside separate ROI 1 & ROI 2 polar histograms side by side |

---

## Step-by-Step Walkthrough

### 1. Load Stack & Option A — Predefined Binary `.png` Mask (`00:12` – `00:28`)
1. Load `Image3_SF_AF488.tif` in `1PF` mode and adjust display contrast on the **Intensity** tab.
2. **Apply a Binary Mask:** Drag and drop a binary `.png` segmentation mask (`Image3_SF_AF488.png`) directly onto the workspace—or select **Analysis Mode → Mask** in the left sidebar and browse to the file.
   - PyPOLAR v3.0.0 validates that the mask is binary and matches the stack dimensions (`1024 × 1024`), automatically clears existing ROIs, resets `Ilow = 0`, switches **Analysis Mode** to **Mask**, and displays the masked regions on **Thresholding / Mask**.

---

### 2. Option B — Manual ROI Creation & Direct On-Canvas Editing (`00:28` – `01:18`)
1. **Return to Thresholding Mode:** Choose **Analysis Mode → Thresholding** to clear the mask and reset `Ilow = 0`.
2. **Threshold Before Drawing:** Raise **`Ilow`** to `300000` (with **Transparency** at `20%` for cell context). Each new ROI stores the active `Ilow` value.
3. **Choose ROI Shape & Draw ROI 1:** Click the gear **⚙** next to **Add ROI** in the left sidebar and open **ROI Shape** to select **Polygon / Freeform**, **Rectangle**, or **Ellipse** (the same menu also provides ImageJ-style tools such as `Specify...`, `Rotate...`, `Translate...`, `Scale...`, `Enlarge / Shrink...`, `Fit Rectangle`, `Fit Ellipse`, `Convex Hull`, and `Duplicate`). Then click **Add ROI**, place vertices around the left stress fiber, and double-click to close.
   - Press `Backspace` while drawing to undo the last vertex, or `Ctrl+Z` / `Ctrl+Shift+Z` to undo/redo any ROI edit (up to 50 steps).
4. **Draw ROI 2 & Direct On-Canvas Editing (New in v3.0.0):** Set `Ilow = 340000` and draw ROI 2 around the right stress fiber. Exit drawing mode and hover directly over any ROI on either **Intensity** or **Thresholding / Mask** to edit it interactively:
   - Drag the orange **center dot** to **move** (translate) the ROI.
   - Drag the top-right **diamond handle** to **rotate** it (hold `Shift` for `15°` steps).
   - Drag any **vertex** (or edge/corner handle on rectangles/ellipses) to **reshape** it.
   - **Right-click** any ROI on the canvas to open the quick context menu (`Specify...`, `Rotate...`, `Translate...`, `Scale...`, `Enlarge / Shrink...`, `Fit Rectangle`, `Fit Ellipse`, `Convex Hull`, `Duplicate`, `Export ImageJ (.roi)...`, `Delete ROI`).
5. **Mix Threshold Levels (ROI 3):** Lower `Ilow` to `55000` and draw ROI 3 over dimmer cortical actin at the bottom of the cell—each ROI retains its own `Ilow` threshold.

---

### 3. Native ROI Manager (`01:18` – `01:31`)
1. Open **ROI Manager** from the left sidebar or press `Ctrl+M` (`Cmd+M` on macOS).
2. Review and edit the native table:
   - **ROI** index (matches canvas labels and Excel/Results output)
   - **ILow** per-ROI threshold (`300000`, `340000`, `55000`)
   - **Label 1–3** custom metadata tags (e.g., `Fiber A`, `Fiber B`, `Cortex`)
   - **Select / Delete** checkboxes (with **Toggle Select All** and **Toggle Delete All** buttons above the table)
3. Mark ROI 3 (`Cortex`) in **Delete** and click **Delete Selected**—remaining ROIs are automatically renumbered.

---

### 4. Option C — Saving, ImageJ Export & Loading ROIs (`01:31` – `01:44`)
Keeping the **ROI Manager** open:
1. **Save (`.pyroi`):** Click **Save (.pyroi)** to preserve ROI geometry, individual `Ilow` values, and custom labels.
2. **Export ImageJ (New in v3.0.0):** Click **Export ImageJ** to export an ImageJ/Fiji-compatible `.zip` ROI set (or single `.roi`) for full round-tripping.
3. **Load ROIs:** Click **Load ROIs** inside the ROI Manager (or drag and drop any `.pyroi`, `.roi`, or `.zip` file onto an open stack, or choose **Analysis Mode → ROI**) to apply saved ROIs onto any matching stack. Close the ROI Manager once finished.

---

### 5. Per-ROI Analysis, Interactive Highlighting & Docked Figures (`01:44` – `02:25`)
1. On **Options**, check **Show** for **Sticks** and **Histogram**, check variable **$\rho$**, enable **Per ROI** (in the **Export** card header), and check **Dock results in Results tab** and **Dock figures in Figures tab**.
2. Verify your experimental parameters on **Advanced** (such as the dark value and the proper calibration data / disk cone), then click **Run Analysis** (`Ctrl+R` / `Cmd+R`).
3. **Inspect Per-ROI Results & Canvas Highlighting:** Open **Results** to view separate rows for `ROI 1 (Fiber A)` ($\rho = 53.49^\circ \pm 5.12^\circ$, `N = 1709`) and `ROI 2 (Fiber B)` ($\rho = 126.59^\circ \pm 5.03^\circ$, `N = 1458`). Clicking any ROI row in the **Results** tab highlights that exact ROI in **orange** on the **Intensity** and **Thresholding / Mask** canvases.
4. **Compare Per-ROI Histograms:** Open **Figures** and set **Columns = 3** to inspect **Rho Sticks** alongside the two separate polar histograms resolving Fiber A and Fiber B cleanly side by side.

---

## Key Enhancements Over v2 Tutorial 2
- **Drag-and-Drop Masks & ROIs:** Dropping a `.png` mask or `.pyroi`/`.roi`/`.zip` file validates dimensions, resets `Ilow`, and switches **Analysis Mode** automatically.
- **Always-On On-Canvas Hover Handles, Right-Click Menu & Undo/Redo:** Move, rotate, reshape vertices, or right-click ROIs directly on either workspace canvas with 50-step Undo/Redo (`Ctrl+Z` / `Ctrl+Shift+Z`).
- **Native Qt ROI Manager + ImageJ Export:** Clean centered table accessible from the left sidebar (`Ctrl+M`) with **Save (.pyroi)**, **Export ImageJ (`.zip`)**, and **Load ROIs**.
- **Interactive Results-to-Canvas Highlighting:** Clicking any ROI row in the **Results** tab highlights that ROI in orange on both workspace canvases.
