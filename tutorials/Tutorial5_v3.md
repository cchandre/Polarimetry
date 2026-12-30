# Tutorial 5: Interactive Figures, Cropping & Colorbar Customization (PyPOLAR v3.0.0)

This tutorial walks through interactive figure exploration, live **Preferences for Figures** (including calibrated **Scale Bars** and **Colorblind-friendly colormaps**), synchronized cropping, ROI generation, and window resizing in the **Crop Manager**, and **PyPOLAR v3.0.0**'s new built-in **Colorbar Generator** on a One-Photon Fluorescence (`1PF`) stack (`Image3_SF_AF488.tif` + `Image3_SF_AF488.pyroi`).

- **Companion video:** [Tutorial5_v3.mp4](./Tutorial5_v3.mp4) (`1920×1080`, `30 fps`, narrated, `02:23`)
- **Documentation & Wiki:** [github.com/cchandre/Polarimetry/wiki](https://github.com/cchandre/Polarimetry/wiki) · [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)

---

## Video Chapter Index

| Timestamp | Step | Action |
|---|---|---|
| `00:00` | Intro | Overview of interactive figure preferences, scale bars, Crop Manager, and native Colorbar Generator in v3.0.0 |
| `00:15` | **1. Setup, Pixel Size & Docked Figures** | Load `Image3_SF_AF488.tif` + `Image3_SF_AF488.pyroi`, enter `px (nm) = 100` on **Intensity**, and run `1PF` analysis into the docked `2 × 2` **Figures** grid with calibrated scale bars |
| `00:31` | **2. Navigation Toolbar, Sync Zoom / Pan & HUD** | Point to the orange navigation toolbar, zoom and pan synchronously across **Rho Sticks** & **Psi Sticks**, and hover pixels and histogram columns for live HUD readouts |
| `00:51` | **3. Live Preferences & Calibrated Scale Bars** | Undock **Rho Sticks** & **Psi Histogram** beside **Options** to toggle Axes, Colorbars, Colorblind colormaps, Scale Bar length (`2 µm`), Stick spacing, and Histogram bins live |
| `01:13` | **4. Crop Manager (Live Crop, Create ROI & Reset)** | Open **Crop Manager** from the left sidebar, apply exact `xlim`/`ylim` (`400–470`, `355–425`), click **Create ROI**, and click **Reset** |
| `01:35` | **4b. Inspect Crop ROI & Crop Manager Resize** | Confirm rectangular `ROI 3` on **Intensity**, then undock **Rho Sticks** & **Psi Sticks**, resize the reference figure, and click **Resize** to match both window dimensions |
| `01:53` | **5. Built-In Colorbar Generator** | Open **Options → Tools → Colorbars**, switch `horizontal → vertical → polar180`, toggle colorblind palettes, set `top` labels, `5` ticks, `.pdf`, `300 DPI`, display standalone window, and export |
| `02:17` | Outro | Summary and links |

---

## Step-by-Step Walkthrough

### 1. Load Stack, Calibrate Pixel Size & Generate Docked Figures (`00:15` – `00:31`)
1. Load `Image3_SF_AF488.tif` in `1PF` mode and drag and drop `Image3_SF_AF488.pyroi` (`Fiber A`, `Fiber B`) onto PyPOLAR.
2. **Calibrate Pixel Size (New in v3.0.0):** On the **Intensity** tab's right rail, enter your microscope's pixel size in nanometers under **`px (nm)`** (e.g., **`100`** nm). This calibrates both the Line Measurement tool and automatic scale bars across all spatial figures.
3. On **Options**, select **Show** for **Sticks** and **Histogram**, check variables **$\rho$** and **$\psi$**, enable **Scale bar on figures**, and enable **Dock figures in Figures tab**. Verify experimental settings on **Advanced** and click **Run Analysis** (`Ctrl+R` / `Cmd+R`).
4. Open the **Figures** tab (`Columns = 2`) to inspect all 4 figures (`Rho Sticks` and `Psi Sticks` with calibrated `20 µm` scale bars, alongside `Rho Histogram` and `Psi Histogram`) in a clean `2 × 2` grid.

---

### 2. Navigation Toolbar, Synchronized Zoom / Pan & Live HUD Readouts (`00:31` – `00:51`)
1. Every docked figure card includes PyPOLAR's orange HiDPI navigation toolbar (**Home**, **Back**, **Forward**, **Pan**, **Zoom**, **Save**), plus card-header **Undock** (`↗`) and **Close** (`×`) controls and drag-to-reorder handles (`⋮⋮`).
2. **Synchronized Zoom & Pan:** With **Synchronize zoom / pan across figures** enabled, click **Zoom** (and **Pan**) on **Rho Sticks** to inspect a stress fiber—**Psi Sticks** zooms and pans synchronously while both scale bars adapt automatically (`20 µm → 2 µm`).
3. **Interactive Cursor HUD:** Hover over any analyzed pixel on **Rho Sticks** / **Psi Sticks** or point directly onto a column in **Psi Histogram** to view exact coordinates, angle/order values, and bin counts (e.g., `ψ 129° · Count 806`) in the bottom-right floating HUD capsule.

---

### 3. Live Figure Preferences & Calibrated Scale Bars (`00:51` – `01:13`)
All controls inside **Options → Preferences for Figures** apply **interactively** to every open figure and carry over to saved exports. Click **Undock** on any card (e.g., **Rho Sticks** and **Psi Histogram**) to place floating windows beside **Options** and watch every change live (click **Redock** anytime to return them to the **Figures** tab):

1. **Axes on figures / Colorbar on figures:** Toggle axes and colorbars on or off live across all target figures.
2. **Colorblind-friendly colormaps:** Toggle perceptually uniform colorblind-safe colormaps (`colorwheel` for $\rho$, `viridis` for $\psi$) live across Sticks, Composite, Histograms, and the inline **Colormap** swatches next to each variable.
3. **Scale bar on figures (New in v3.0.0):** Toggle calibrated scale bars and customize **Length (µm)** (`Auto` or explicit value such as `2.00 µm`), **Corner**, and **Color** live.
4. **Stick spacing X / Y:** Increase horizontal or vertical pixel spacing (`1 → 2`) to thin dense stick fields cleanly at high zoom.
5. **Histogram bins:** Adjust the bin spinner (`60 → 20 → 60`) to re-bin both polar and linear histograms interactively.

---

### 4. Synchronized Cropping, ROI Creation & Window Resizing with Crop Manager (`01:13` – `01:53`)
1. **Open Crop Manager:** Click **Crop Manager** in the left sidebar under **Figures** (always accessible without leaving the **Figures** tab).
2. **Live Numeric Cropping:** Enter or step **`xlim`** (`400`–`470`) and **`ylim`** (`355`–`425`). In v3.0.0, all **Composite**, **Sticks**, and **Intensity** figures for the active stack update **live** (check **Apply to all figures** to include figures from other stacks too), and calibrated scale bars adapt automatically to the cropped field of view.
3. **Create ROI from Crop:** Click **Create ROI** to convert the exact crop rectangle (`x = [400, 470]`, `y = [355, 425]`) into a new rectangular ROI (`ROI 3`) on the stack—immediately visible when switching back to **Intensity** or **Thresholding / Mask**.
4. **Reset:** Click **Reset** to restore full image bounds (`1`–`1024`).
5. **Match Window Sizes with Resize:** When working with undocked or standalone floating figure windows (e.g., undocked **Rho Sticks** and **Psi Sticks**), resize one reference figure window to your preferred dimensions and click **Resize** in **Crop Manager** to match the other figure windows to its exact size (and use **Get** to read the active figure's zoomed `xlim` / `ylim`).

---

### 5. Built-In Native Colorbar Generator (`01:53` – `02:17`)
In v3.0.0, colorbar customization is built directly into PyPOLAR—no browser or external Google Colab notebook is required:

1. Switch to **Options** and click **Colorbars** under **Tools** to launch the **PyPOLAR Colorbar Generator**.
2. **Variable & Colormap:** Select any polarimetry variable (e.g., `Rho`), switch **Colorbar type** (`horizontal`, `vertical`, `polar90`, or `polar180`), adjust **Minimum / Maximum value**, and toggle **Colorblind** on or off with an instant colormap swatch and **Live Preview**.
3. **Layout, Ticks & Typography:** Set **Axis / text color**, **Label side** (`bottom`, `top`, `left`, `right`, or `none`), **Number of ticks** (`5`), **Figure size (in)**, **Aspect ratio**, **Font family** (`Nunito`), **Font style**, and **Font size (pt)**.
4. **Display & Export:** Choose **Save format** (`.tif`, `.png`, `.pdf`, or `.svg`) and **Resolution (DPI)** (e.g., `300`), then click **Show Colorbar** to open a standalone interactive figure window or **Save Colorbar** to export a publication-ready colorbar with a transparent background.

---

## Key Enhancements Over v2 Tutorial 5
- **Built-In Qt Colorbar Generator:** Replaces the external Google Colab notebook with an instant, offline dialog featuring live preview, linear and polar arcs (`polar90` / `polar180`), colorblind toggle, and transparent `.pdf`/`.svg`/`.png`/`.tif` export.
- **Calibrated Scale Bars:** Enter `px (nm)` once on the **Intensity** rail and toggle customizable scale bars (`Auto` or fixed µm length, corner, color) live across all spatial maps.
- **Docked Grid + One-Click Undock/Redock:** Inspect all figures cleanly in **Figures**, undock individual cards beside **Options** for live preference tuning or window-size matching, and redock with one click.
- **Sidebar Crop Manager with Live Spinboxes:** Accessible directly from the left sidebar while viewing figures, with live `xlim`/`ylim` updates, automatic scale-bar adaptation, **Resize**, and instant **Create ROI**.
