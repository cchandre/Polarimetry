# Tutorial 1: Single-File Analysis with Intensity Thresholding (PyPOLAR v3.0.0)

This tutorial walks through analyzing a single One-Photon Fluorescence (`1PF`) polarization-resolved microscopy stack (`Image3_SF_AF488.tif`, `1024 × 1024 × 18`) using intensity thresholding in **PyPOLAR v3.0.0**.

- **Companion video:** [Tutorial1_v3.mp4](./Tutorial1_v3.mp4) (`1920×1080`, `30 fps`, narrated, `02:06`)
- **Documentation & Wiki:** [github.com/cchandre/Polarimetry/wiki](https://github.com/cchandre/Polarimetry/wiki) · [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)

---

## Video Chapter Index

| Timestamp | Step | Action |
|---|---|---|
| `00:00` | Intro | Overview of single-file `1PF` intensity thresholding in PyPOLAR v3.0.0 |
| `00:11` | **1. Setup & Load Data** | Select `1PF` and drag & drop `Image3_SF_AF488.tif` onto the workspace |
| `00:19` | **1b. Slice & Contrast Inspection** | Scrub the **Stack Slice** slider across polarization angles and adjust display **Contrast** |
| `00:28` | **2. Intensity Thresholding** | Raise `Ilow` to `340000` and set **Transparency** to `28%` on **Thresholding / Mask** |
| `00:41` | **3. Output Options & Docked Tabs** | Select **Composite**, **Sticks**, **Histogram**, variables $\rho$ and $\psi$, **Sync Zoom / Pan**, and docked **Results** & **Figures** tabs |
| `00:56` | **4. Experimental Settings** | Override manual **Dark Signal** from `468` to `480` on **Advanced** |
| `01:08` | **5. Run Analysis & Results Table** | Run background `1PF` analysis and inspect summary statistics in **Results** |
| `01:19` | **6. Docked Figures (3-Column Grid)** | Switch the **Figures** tab to `3` columns to view all 6 outputs side by side |
| `01:27` | **6b. Synchronized Zoom & HUD Readout** | Zoom once on **Rho Composite** to synchronously zoom all 4 spatial maps; hover **Psi Histogram** for live counts |
| `01:42` | **7. Live Fit Inspector** | Hover pixels for live $I(\alpha)$ harmonic fits & residuals; double-click to `[LOCKED]` a pixel |
| `01:57` | Outro | Summary and links |

---

## Step-by-Step Walkthrough

### 1. Initial Setup, Loading Data & Visual Inspection (`00:11` – `00:28`)
1. **Select Polarimetry Method:** In the left sidebar under **Workflow**, ensure **Polarimetry Method** is set to `1PF`.
2. **Load Stack:** Drag and drop `Image3_SF_AF488.tif` directly onto the workspace (v3.0.0 displays a dashed drop zone), or click **Open Data → Open File...** (`Ctrl+O` / `Cmd+O`).
   - The summed total intensity image (`T`) appears on the **Intensity** tab, and status bar pills update live (`1PF`, `1024 × 1024 × 18`, `Dark 468`, `Offset 0°`).
3. **Inspect Polarization Slices:** Scrub the bottom-right **Stack Slice** slider (or use `←` / `→`) to inspect intensity modulation across the 18 polarization angles, then return to `T`.
4. **Adjust Display Contrast:** Drag the right-rail **Contrast** slider (e.g., to `28`) to clearly reveal both the bright peripheral stress fibers and the dimmer cortical actin meshwork.
   > Contrast adjustments affect display and intensity figures only; numerical analysis is unaffected.

---

### 2. Pixel Selection by Intensity Thresholding (`00:28` – `00:41`)
1. Switch to the **Thresholding / Mask** tab.
2. **Set `Ilow`:** Drag the **`Ilow`** slider (or type directly into the numeric box and press `Enter`) up to `340000` so only the two bright peripheral actin stress fibers remain above threshold.
3. **Adjust Transparency:** Raise the bottom-right **Transparency** slider to `28%` so the faint cell outline remains visible underneath for spatial context (visualization only).
4. *(Optional)* Use the right rail to toggle the `hot` / `gray` colormap, switch background contrast, or export a `.png` mask.

---

### 3. Configure Output Options & Docked Workspace (`00:41` – `00:56`)
1. Switch to the **Options** tab.
2. **Figures:** Under **Figures**, check **Show** (and optionally **Save**) for:
   - **Composite**
   - **Sticks**
   - **Histogram**
3. **Variables:** Under **Variables**, check **$\rho$** (`0°`–`180°`) and **$\psi$** (`40°`–`180°`).
4. **Preferences for Figures:** Verify **Axes on figures**, **Colorbar on figures**, and **Synchronize zoom / pan across figures** are checked.
5. **Export & Docking (New in v3.0.0):** Under **Export**, check:
   - **Dock results in Results tab** — adds an in-app **Results** summary table tab.
   - **Dock figures in Figures tab** — embeds all output figures inside a multi-column **Figures** tab instead of spawning separate floating windows.
   - *(Optional)* Select **Data (`.csv`)**, **Data (`.mat`)**, or **Mean values (`.xlsx`)** for file exports, and choose the saved figure format (`.pdf` by default).

---

### 4. Experimental Parameters (`00:56` – `01:08`)
1. Switch to the **Advanced** tab.
2. **Dark Signal:** Check **Calculated dark value** (`468`). Because `1PF` acquisitions on spinning-disk setups should use a dark value above `480`, toggle the **Dark Signal** switch **ON**, enter **`480`** in **Used dark value**, and press `Enter`.
   - The status bar pill updates immediately from `Dark 468` to `Dark 480`.
3. Verify **Polarization** (`Offset angle: 0.00°`, `Direction: Clockwise`) and **Disk Cone / Calibration Data** (`no distortions` or your calibrated `.mat` disk cone).

---

### 5. Run Analysis & Inspect Summary Statistics (`01:08` – `01:19`)
1. Click **Run Analysis** (`Ctrl+R` / `Cmd+R`) in the left sidebar. Analysis runs on a background thread without freezing the interface.
2. Open the **Results** tab to inspect per-stack metrics immediately inside PyPOLAR:
   - Example output on `Image3_SF_AF488`: `MeanRho = 89.02°`, `StdRho = 36.88°`, `MeanPsi = 129.67°`, `StdPsi = 4.11°`, `ILow = 339709`, `N = 2953` pixels.
3. Use **Copy Table**, **Copy Selected**, or **Export CSV...** to transfer results directly into Excel, Prism, R, or Python notebooks.

---

### 6. Explore Docked Figures & Synchronized Zoom / Pan (`01:19` – `01:42`)
1. Open the **Figures** tab to view all 6 generated figures (`Rho Composite`, `Rho Sticks`, `Rho Histogram`, `Psi Composite`, `Psi Sticks`, `Psi Histogram`).
2. Change **Columns** from `2` to **`3`** to arrange all 6 figures into a clean `2 × 3` grid with no manual window positioning.
   - *(Tip)* Drag any card's title bar (`⋮⋮`) to reorder figures, or click its **Undock** button to pop a figure out into a standalone window.
3. **Synchronized Zoom / Pan:** Click the **Zoom** tool on **Rho Composite** and drag a box over a stress fiber:
   - All four spatial maps (**Rho Composite**, **Rho Sticks**, **Psi Composite**, and **Psi Sticks**) zoom to the exact same region simultaneously, making it easy to verify stick alignment along each fiber.
4. **Interactive HUD Readout:** Deactivate Zoom and hover over **Psi Histogram** (or any map pixel) to read exact bin values and counts (e.g., `ψ 129° · Count 757`) in the bottom-right HUD capsule.

---

### 7. Inspect Pixel-Level Fits with Live Fit Inspector (`01:42` – `01:57`)
1. Open the **Live Fit Inspector** from **Options → Tools → Live Fit Inspector** or press `Ctrl+I` (`Cmd+I` on macOS).
2. Hover over any analyzed pixel on **Rho Composite** or **Psi Composite**:
   - The floating inspector updates in real time with the measured $I(\alpha)$ points, harmonic cosine fit curve, residuals against $\pm 2\sqrt{I_{\text{fit}}}$ shot-noise bounds, and live metrics ($\rho$, $\psi$, $\chi^2$, $R^2$, $I$).
   - Moving between the left fiber ($\rho \approx 50^\circ$) and right fiber ($\rho \approx 130^\circ$) clearly reveals the expected harmonic phase shift.
3. **Lock & Export:** Double-click any pixel to pin the curve (`[LOCKED]` badge and Lock toggle enabled), click **Save** to export the fit plot, or single-click to unlock.

---

## Helpful Shortcuts (v3.0.0)

| Shortcut (Win/Linux · macOS) | Action |
|---|---|
| `Ctrl+O` · `Cmd+O` | Open TIFF stack |
| `←` / `→` | Step backward / forward through stack slices |
| `Ctrl+R` · `Cmd+R` | Run Analysis |
| `Ctrl+I` · `Cmd+I` | Toggle Live Fit Inspector (`1PF`) |
| `Ctrl+B` · `Cmd+B` | Collapse / expand left sidebar |
| `Ctrl+Shift+T` · `Cmd+Shift+T` | Toggle Dark / Light theme |
| `Ctrl+Shift+W` · `Cmd+Shift+W` | Close all figures |

---

## Key Enhancements Over v2 Tutorial 1
- **Native PySide6 (Qt 6) Dark/Light UI** with drag-and-drop loading, HiDPI orange icons, and live status-bar parameter pills.
- **Docked Results & Figures Tabs** eliminate manually arranging 6 overlapping floating windows after every run.
- **Synchronized Zoom / Pan** updates all spatial Composite and Sticks views in a single drag instead of zooming each window individually.
- **Live Fit Inspector** adds real-time pixel-by-pixel harmonic fit and residual diagnostics for `1PF`.
