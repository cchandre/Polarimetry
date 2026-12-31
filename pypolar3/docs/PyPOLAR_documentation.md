# PyPOLAR Documentation

**Version 3.0.1 (December 31, 2026)**  
**Platform:** macOS | Windows | Linux · **License:** BSD-2-Clause · **PyPI:** `Polarimetry`

PyPOLAR is a Python-based desktop and command-line application designed to analyze polarization-resolved microscopy data, enabling the measurement of molecular orientation and order in biological samples.

## Getting Started

- **Desktop Installers (no Python required):** Download the standalone installer for your OS from the [Latest Release](https://github.com/cchandre/Polarimetry/releases):
  - **macOS:** `PyPOLAR-3.0.1-macOS-Silicon.dmg` (Apple Silicon) or `PyPOLAR-3.0.1-macOS-Intel.dmg` (Intel) — double-click, accept the BSD 2-Clause License to mount `PyPOLAR_installer`, drag `PyPOLAR.app` onto **Applications**, and eject the disk. Document icons (`.pyroi`, `.pyreg`, `.pyfig`) are registered automatically via `pyroi.icns`, `pyreg.icns`, and `pyfig.icns`.
  - **Windows:** `PyPOLAR-3.0.1-Windows-Setup.exe` (or portable `PyPOLAR-3.0.1-Windows.zip`) — accepts the BSD 2-Clause License, registers Start Menu/Desktop shortcuts, and associates `.pyroi`, `.pyreg`, and `.pyfig` with `pyroi.ico`, `pyreg.ico`, and `pyfig.ico`.
  - **Linux:** `PyPOLAR-3.0.1-Linux-x86_64.AppImage` (universal single-file app: `chmod +x` and run, no sudo) or `PyPOLAR-3.0.1-Linux-amd64.deb` (Debian/Ubuntu/Mint native installer: `sudo apt install ./PyPOLAR-3.0.1-Linux-amd64.deb`).
- **Via PyPI:** Install on any OS (Windows, macOS, Linux) with `pip install Polarimetry`. See [Install and Run PyPOLAR with PyPI](#install-and-run-pypolar-with-pypi) for details.
- **Website:** [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)
- **Source Code:** [github.com/cchandre/Polarimetry](https://github.com/cchandre/Polarimetry)

PyPOLAR is based on a code originally developed by **Sophie Brasselet** (Institut Fresnel, CNRS).

## What's New in Version 3.0.1

- **Portable, Interactive `.pyfig` Figure Format:** Saved `.pyfig` files now use a compact, safe, versioned ZIP container (`manifest.json` + compressed NumPy arrays) instead of raw Matplotlib pickles—shrinking file sizes dramatically, surviving Matplotlib/Python upgrades, preserving zoomed/cropped bounds, supporting toolbar **Save → `.pyfig`**, multi-file drag-and-drop, and restoring full v3 interactivity (docked **Figures** tab, Light/Dark mode, live preferences, scale bars, stick spacing, histogram re-binning, Crop Manager, and synchronized zoom/pan) with automatic fallback for legacy `.pyfig` files.

## What's New in Version 3.0.0

- **Modern PySide6 (Qt 6) Interface (Dark & Light Themes):** Complete architectural refactor from CustomTkinter/tksheet to a native **PySide6 (Qt 6)** + **Matplotlib QtAgg** desktop application that matches your desktop theme on startup (with one-click Dark/Light switching via `Ctrl+Shift+T`), opens at 2/3 screen height (freely resizable with scrollbars), features a collapsible left sidebar (`Ctrl+B`), crisp HiDPI icons, click-to-jump sliders, **File → Open Recent**, **Check for Updates**, one-click **Report Bug** via your desktop mail app, and **drag-and-drop** loading for TIFF files, folders, `.pyfig`, `.pyroi`/`.roi`/`.zip`, `.png` masks, `.pyreg`, and `.json` parameters.
- **Streamlined Thresholding, Mask & Synchronized Rotation Workflow:** Interactive `Ilow` and `Transparency` controls on **Thresholding / Mask** (with instant `Ilow = 0` reset and automatic **Analysis Mode** switching when loading or dropping ROIs or `.png` masks), synchronized figure rotation across both **Intensity** and **Thresholding / Mask** canvases, crisp white ROI outlines, and a blue-accented **Edge Detection** tab.
- **ImageJ-Style ROI System, Hover Handles & Undo/Redo:** Draw **Polygon / Freeform**, **Rectangle**, or **Ellipse** ROIs via the **Add ROI | ⚙** split button (with `Backspace` vertex undo, scroll-wheel or `[`/`]`/`Q`/`E` rotation while drawing, and full **Undo / Redo ROI** via `Ctrl+Z` / `Ctrl+Shift+Z`); hover to move, rotate (`Shift` snaps to 15°), resize corners/edges, or drag polygon vertices directly on either **Intensity** or **Thresholding / Mask** canvases (which also share coupled zoom/pan); access **ROI Options** and the **Selection** menu (`Specify...`, `Rotate...`, `Translate...`, `Scale...`, `Enlarge / Shrink...`, `Fit Rectangle`, `Fit Ellipse`, `Convex Hull`, `Duplicate`); and export ROIs to **ImageJ/Fiji `.zip` / `.roi`** for full round-tripping.
- **Upgraded 4POLAR Registration & Calibration Matrix Editor:** Case-insensitive substring `whitelight` filename discovery, unified interactive **Registration Quality** window (shared-axes 2×2 zoom/pan toolbar), two-stage automatic optimization maximizing **Pearson** and **Manders** coefficients on a background thread, and an interactive **4POLAR Calibration Matrix** editor with read-only lock, live condition number $\kappa(K)$ diagnostics, pseudo-inverse **$K^+$** inspection, and `.txt` import/export (`Calib_YYMMDD_nD.txt`).
- **Conditional Results & Docked Figures Tabs, Drag-to-Reorder & Colorbar Generator:** Optional **Results** summary statistics table (clicking any ROI row highlights that ROI directly on both canvases) and optional docked **Figures** tab toggled in **Options → Export** (with drag-and-drop card reordering, **Undock / Redock**, wheel scrolling over figures, and synchronized zoom/pan across views), plus a built-in **PyPOLAR Colorbar Generator** with live preview, physical variable bounds, and transparent export.
- **Background Batch Analysis, Saved Parameters & Headless CLI:** Non-blocking threaded batch analysis with live progress and **Cancel**, shareable **Analysis Parameters (`.json`)**, and a Qt-free headless CLI (`pypolar --batch ... --parameters ... --ilow auto:otsu --summary-csv ...`).

## Developers & Contact

If you encounter any issues, please reach out to the development team or open an issue on [GitHub](https://github.com/cchandre/Polarimetry/issues):

- **Cristel Chandre** (Institut de Mathématiques de Marseille, CNRS): `cristel.chandre@cnrs.fr`
- **Manos Mavrakis** (Institut Fresnel, CNRS): `manos.mavrakis@cnrs.fr`
- **Sophie Brasselet** (Institut Fresnel, CNRS): `sophie.brasselet@fresnel.fr`

## Built With & Distribution

PyPOLAR v3 targets **Python 3.9+** (tested on Python 3.10–3.12) and uses:

- **GUI:** [PySide6 (Qt 6)](https://doc.qt.io/qtforpython-6/) and Matplotlib `QtAgg`
- **Scientific:** NumPy, SciPy, OpenCV, scikit-image, tifffile, roifile, openpyxl, Pillow
- **Data & Visuals:** Matplotlib, colorcet, Material Design icons, bundled Nunito font
- **Packaging & Distribution:** `pyproject.toml`, PyInstaller 6+ (`installer/pypolar.spec`, `installer/build_app.py`), automated macOS `.dmg` builder (`diskutil` / `hdiutil` + `iconutil`), and automated PyPI Trusted Publishing (`.github/workflows/publish-pypi.yml`)

**License:** BSD 2-Clause License · Copyright © 2021–2026, Cristel Chandre. All rights reserved.

---

## Table of Contents

1. [Left Panel, Menu Bar & Shortcuts](#left-panel-menu-bar--shortcuts)
2. [Intensity Tab](#intensity-tab)
3. [Thresholding / Mask Tab](#thresholding--mask-tab)
4. [Results Tab (Summary Statistics)](#results-tab-summary-statistics)
5. [Figures Tab & Synchronized Zoom / Pan](#figures-tab--synchronized-zoom--pan)
6. [Options Tab](#options-tab)
7. [Advanced Tab](#advanced-tab)
8. [Navigation Toolbar](#navigation-toolbar)
9. [Region of Interest (ROI) & ROI Options](#region-of-interest-roi--roi-options)
10. [ROI Manager](#roi-manager)
11. [Crop Manager](#crop-manager)
12. [Polarimetry Methods](#polarimetry-methods)
13. [Convention for Angle Origins](#convention-for-angle-origins)
14. [Image Registration (4POLAR)](#image-registration-4polar)
15. [Edge Detection](#edge-detection)
16. [Dark Signal Subtraction](#dark-signal-subtraction)
17. [Disk Cone Calibration](#disk-cone-calibration)
18. [Colorbars & ImageJ LUTs](#colorbars--imagej-luts)
19. [Analysis Parameters & Headless CLI Batch Mode](#analysis-parameters--headless-cli-batch-mode)
20. [Install and Run PyPOLAR (Desktop Installers & PyPI)](#install-and-run-pypolar-with-pypi)
21. [Building Standalone Desktop Installers (macOS, Windows, Linux)](#building-standalone-desktop-installers-macos-windows-linux)
22. [Python Virtual Environment Primer (Windows, macOS, Linux)](#python-virtual-environment-primer-windows-macos-linux)

---

## Left Panel, Menu Bar & Shortcuts

The core workflow controls are organized in the collapsible left sidebar (toggle between full and compact icon mode via `Ctrl+B` or the edge toggle wedge): select a polarimetry method, open data (or drag and drop files/folders onto the window), choose an analysis mode, define ROIs, and click **Run Analysis**. PyPOLAR opens at 2/3 of the active screen height and can be resized freely (scrollbars appear automatically when compact).

### Select a Polarimetry Method

Choose from `1PF`, `CARS`, `SRS`, `SHG`, `2PF`, `4POLAR 2D`, or `4POLAR 3D` (see [Polarimetry Methods](#polarimetry-methods)). When `4POLAR 2D` or `4POLAR 3D` is selected, PyPOLAR prompts you to perform or load a 4POLAR registration (see [Image Registration (4POLAR)](#image-registration-4polar)).

### Open Data to Be Analyzed

Use the **Open Data** menu in the left sidebar, the **File** menu, or **drag and drop** directly onto the main workspace:

- **Open File...** (`Ctrl+O`): select a `.tif` or `.tiff` polarimetry stack.
- **Open Folder...** (`Ctrl+Shift+O`): select a folder of `.tif` / `.tiff` stacks for batch analysis.
- **Open Figure...**: open a saved `.pyfig` pickled PyPOLAR figure.
- **Open Recent** (`File → Open Recent`): quickly reopen recently used files, folders, or `.pyfig` figures. Window position, last directory, and recent paths persist across sessions via `QSettings`, while each session starts cleanly with default analysis/export parameters and matches your desktop theme (use **Save Parameters** / **Load Parameters** to reuse custom configurations).
- **Drag and Drop:** drag a single TIFF stack, multiple TIFF files, a folder of stacks, a `.pyfig` figure, `.pyroi`/`.roi`/`.zip` ROI files, a `.png` binary mask (validated against the loaded stack dimensions), a `.pyreg` registration file, or a `.json` parameters file directly onto the PyPOLAR window.

### Select the Analysis Mode

- **Thresholding:** Clears any active mask and ROIs and resets `Ilow` to `0`. Define intensity threshold levels (`Ilow`) and optional ROIs inside the interface.
- **Mask:** Load an external `.png` binary mask (or folder of masks for batch analysis). Loading or dropping a mask erases existing ROIs, resets `Ilow` to `0`, and switches **Analysis Mode** to **Mask**. Matching stack filenames are required for batch analysis with multiple mask files, but not for single-stack analysis or a single mask file.
- **ROI:** Load an external ROI file (`.pyroi`, ImageJ `.roi`, or `.zip`) or folder of ROI files. Loading or dropping ROIs clears any active mask, resets `Ilow` to `0`, and switches **Analysis Mode** to **ROI**. Matching stack filenames are required for batch analysis with multiple ROI files, but not for single-stack analysis or a single ROI file.

### Regions of Interest & Figures

- **Add ROI | ⚙ (Split Button):** Click **Add ROI** to start interactive ROI drawing on the **Thresholding / Mask** tab; click the attached gear icon (**⚙**) to open the ImageJ-style **ROI Options** menu (shape selection, `Specify...`, `Rotate...`, `Translate...`, `Scale...`, `Enlarge / Shrink...`, `Fit Rectangle`, `Fit Ellipse`, `Convex Hull`, `Duplicate`, and ImageJ `.zip` / `.roi` export).
- **ROI Manager** (`Ctrl+M`): Opens the centralized ROI table dialog.
- **Crop Manager:** Located under **Figures** in the left sidebar (and **Tools → Crop Manager**) to crop, resize, reset, or turn cropped regions into ROIs.

### Run Analysis & Close Figures

- **Run Analysis** (`Ctrl+R`): Runs single-stack or folder batch analysis on a **background thread** so the UI stays responsive. While running, the button switches to a square stop icon (**Cancel Analysis**) and a live progress bar appears in the status bar. Images are processed in 8-bit or 16-bit precision (32-bit stacks are converted to 16-bit before analysis).
- **Close Figures** (`Ctrl+Shift+W`): Closes all floating output figure windows and clears the **Figures** tab.

### Keyboard Shortcuts

*(On macOS, `Ctrl` corresponds to `Cmd`.)*

| Shortcut | Action |
|---|---|
| `Ctrl+O` / `Ctrl+Shift+O` | Open TIFF file / Open folder |
| `Ctrl+R` | Run Analysis |
| `Ctrl+M` | Open ROI Manager |
| `Ctrl+I` | Toggle Live Fit Inspector (`1PF`) |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Undo / Redo ROI modification |
| `Ctrl+B` | Show / Hide Left Panel (compact icon mode) |
| `Ctrl+Shift+T` | Toggle Dark / Light theme |
| `Ctrl+W` | Close active manager / dialog window |
| `Ctrl+Shift+W` | Close All Figures |
| `←` / `→` | Step backward / forward through stack slices |
| `Backspace` / `Delete` | Undo last polygon vertex while drawing an ROI |
| `Scroll wheel`, `[` / `]`, or `Q` / `E` | Rotate rectangle/ellipse while drawing (`Shift` for ±1°) |
| `Esc` | Cancel active ROI drawing, drag, or angle measurement |
| `Ctrl+Q` | Quit PyPOLAR |

---

## Intensity Tab

The **Intensity** tab displays either the total intensity image (sum over all polarization angles when the **Stack Slice** slider at the bottom right is set to `T`) or individual polarization slice `n`. The active dark value is subtracted prior to display, and axis limits are automatically clamped to the image dimensions.

- **Stack Slice Slider & Arrow Keys:** Click anywhere on the slider to jump directly to a slice, drag, or press `←` / `→` to inspect individual polarization slices or return to total intensity (`T`).
- **Contrast Slider:** Adjusts display contrast on the right tool rail (click anywhere on the track to jump directly). The chosen contrast is used for the Intensity images in output figures, without altering the numerical analysis.
- **Angle & Distance Measurement Tool:** Click the ruler/angle icon on the right rail to measure a line segment's counter-clockwise orientation angle from the horizontal axis (in degrees, following [Convention for Angle Origins](#convention-for-angle-origins)) and length (in pixels, or in µm when the pixel size in nm is entered in the `px (nm)` box directly below). Click the tool again or press `Esc` to exit measurement mode.
- **Interactive ROI Editing & Synchronized Rotation:** Existing ROIs are shown in white on the Intensity image and can be moved, rotated, resized, or vertex-edited at any time by hovering over their handles. Changing **Figure (°)** in **Advanced → Rotation & Reference Angle** rotates both the **Intensity** and **Thresholding / Mask** canvases synchronously.
- **Status Bar:** Displays the active filename and compact orange status pills for polarimetry method, stack dimensions, dark value, offset angle, polarization direction, and (for 4POLAR methods) active 4POLAR quadrant order, alongside live batch progress.

---

## Thresholding / Mask Tab

The **Thresholding / Mask** tab displays the dark-subtracted total intensity image filtered by `Ilow` at the exact same canvas height as the **Intensity** tab, together with thresholding, mask, and contour tools.

### Intensity Control (`Ilow`) & Transparency

- **Slider & Manual Entry:** Click anywhere along the `Ilow` slider to jump directly to that threshold, drag it, or type a numeric value in the entry box and press `Enter`. The `Ilow` used for each stack/ROI is recorded in the Results table and Excel export. *(Reproducible auto-thresholding methods such as `auto:otsu`, `auto:triangle`, `auto:li`, and `auto:p75`–`auto:p95` are available in [Headless CLI Batch Mode](#analysis-parameters--headless-cli-batch-mode).)*
- **Transparency:** Adjust the visibility of below-threshold background pixels (`0%` to `100%`) using the bottom-right slider. Visualization only—does not affect analysis.

### Visualization & Tools (Right Rail)

- **Contrast:** Adjust display contrast on the right rail (click icon to toggle `0.5` / `1.0` or use the slider). Display only—does not affect analysis.
- **Colormap:** Toggle the thresholded image colormap between `hot` and `gray`.
- **Background Mode:** Toggle a dark/black canvas background behind thresholded pixels for improved contrast. ROIs are drawn in crisp white outlines (against a slightly darkened light canvas in Light mode for clear legibility).
- **Export Mask:** Save a binary `.png` mask generated from ROIs, the intensity threshold, or both (respects **Per ROI** when checked).
  > **Note:** Exported masks append `_roi` (or `_roi#` when **Per ROI** is enabled) and/or `_intensity`. For **batch** analysis with multiple masks, rename each exported mask so its filename matches its TIFF stack stem identically; matching names are not required for single-stack analysis or a single mask file (and you can drag-and-drop a `.png` mask directly onto an open stack).
- **Edge Detection:** Toggles the **Edge Detection** tab for Canny + Savitzky-Golay contour-relative orientation analysis (both the rail icon and the selected **Edge Detection** tab highlight in blue while active).

*(Note: In v3.0.0, ROI Manager is opened from the left sidebar or `Ctrl+M` rather than a duplicate button on this tab.)*

---

## Results Tab (Summary Statistics)

New in v3.0.0, enable **Dock results in Results tab** in **Options → Export** to display an in-app summary statistics table immediately after analysis—so you can inspect per-stack and per-ROI metrics without opening Excel:

- Shows file name, ROI index, labels (`Label 1–3`), pixel count, `ILow`, `MeanRho`, `StdRho`, `MeanPsi`, `StdPsi`, `S2`, `S4`, `SSHG`, and `MeanEta` (depending on the active polarimetry method).
- **Interactive Canvas Highlighting:** Click any ROI row in the **Results** table to highlight that ROI in orange on both the **Intensity** and **Thresholding / Mask** canvases.
- **Copy Table / Copy Selected / Export CSV / Clear:** One-click copy (TSV) for Excel, Prism, R, or notebooks, direct `.csv` export, and table reset.

---

## Figures Tab & Synchronized Zoom / Pan

New in v3.0.0:

- **Docked Figures Tab:** Enable **Dock figures in Figures tab** in **Options → Export** to display generated Intensity, Composite, Sticks, and Histogram plots inside a single multi-column scrollable **Figures** tab instead of spawning separate floating windows. Scroll smoothly up and down with the mouse wheel or trackpad anywhere in the tab—even when the pointer hovers over a figure.
- **Drag-to-Reorder & Undock / Redock:** Grab any figure card's title bar (`⋮⋮`) to drag and rearrange figures inside the **Figures** tab. Click a card's **Undock** button to pop it out into a standalone window, and click **Redock** on the floating window's toolbar at any time to dock it back into the **Figures** tab.
- **Synchronized Zoom / Pan:** Enable **Synchronize zoom / pan across figures** in **Options → Preferences for Figures** so zooming or panning into a region on an Intensity, Composite, or Sticks figure automatically synchronizes the `xlim` / `ylim` of all other synchronized views for the same stack.

---

## Options Tab

### Figures

Check **Show** and/or **Save** for each output type:

- **Composite:** Color-coded pixel map of variable $C$ overlaid on the intensity image.
- **Sticks:** Color-coded sticks centered on pixels, colored by variable $C$ and oriented by $\rho$.
- **Histogram:** Distribution of selected variables $C$ (polar histograms for $\rho$ and $\eta$).
- **Intensity:** Total intensity image with the chosen contrast and numbered ROIs.

### Variables

Select which variables $C$ to display and save. Toggle the switch at top-right to edit the colorbar **Min** and **Max** bounds (except $\rho$, which spans `[0°, 180°)`). Physical bounds are enforced automatically: $\psi \in [0, 180]$, $S_2 \in [0, 1]$, and $S_4, S_{\text{SHG}} \in [-1, 1]$.

### Preferences for Figures

- **Axes on figures:** Display pixel coordinate axes on shown/saved figures.
- **Colorbar on figures:** Display colorbars on Composite and Sticks figures.
- **Colorblind-friendly colormaps:** Use `colorwheel` (for $\rho$) and `viridis` (for $\psi, S_2, S_4, S_{\text{SHG}}$).
- **Synchronize zoom / pan across figures:** Synchronize zoom/pan across views of the same stack (note: **Intensity** and **Thresholding / Mask** canvases are always coupled).
- **Stick spacing X / Stick spacing Y:** Controls horizontal and vertical pixel spacing between sticks on stick maps (`1` = every pixel, `2` = every other pixel, etc.) and updates open stick maps live.
- **Histogram bins:** Number of bins in histograms (default `60`, step `5`).
- **Scale bar on figures:** Overlay a calibrated physical scale bar (**Length (µm)** set to `Auto` ~20% of field of view or a custom value, **Corner**, and **Color**) on the Intensity tab and Intensity, Composite, and Sticks figures using the `px (nm)` pixel size from the **Intensity** tab.

### Export & Tools

Export options and post-analysis utilities are organized into two dedicated cards:

- **Export:** Choose **Figure format** (`.pdf` default, `.png`, `.jpeg`, `.tif`, `.tif (ImageJ)` requiring **Save** checked for Composite, or `.pyfig`), data exports (**Data (`.csv`)**, **Data (`.mat`)**, **Mean values (`.xlsx`)**, **Movie (`.gif`)**), the **Per ROI** toggle in the card header (computes histograms and exports separately per ROI), and—below the divider—**Dock results in Results tab** and **Dock figures in Figures tab**.
- **Tools:** **Live Fit Inspector** (`Ctrl+I`, for `1PF`—floating window that updates $I(\alpha)$ vs. fit, residuals, $\chi^2$, and $R^2$ live as you hover over any Composite figure, with double-click-to-lock and **Save** export), **Merge Data** (select `.csv` or `.mat` in **Export** and click to concatenate files in a folder; also check Show/Save **Histogram** and variables to concatenate histograms), **Colorbars** (opens the in-app PyPOLAR Colorbar Generator with live preview), and—separated by a divider—**Save Parameters** / **Load Parameters** (shareable `.json` files also usable in headless CLI mode). Use the reset icon on the **Figures** card header to clear all table selections.

---

## Advanced Tab

- **Dark Signal:** Shows the automatically estimated **Calculated dark value**. Activate the toggle to enter a manual **Used dark value** (for `1PF`, use a dark value greater than `480`). See [Dark Signal Subtraction](#dark-signal-subtraction).
- **Spatial Binning:** Convolves the stack with a uniform `Bin width (px) × Bin height (px)` kernel to improve SNR on dim samples (recorded in Excel output).
- **Polarization:** Displays the **Offset angle (°)** (activate the toggle to edit manually) and lets you toggle **Direction: Clockwise / Counter-CW** (recorded in Excel output).
- **Rotation & Reference Angle:**
  - **Stick (°):** Arbitrarily rotate sticks (positive = counter-clockwise, negative = clockwise).
  - **Figure (°):** Arbitrarily rotate the displayed/saved figure (positive = counter-clockwise, negative = clockwise); rotates both **Intensity** and **Thresholding / Mask** tabs synchronously.
  - **Reference angle (°):** Normalize $\rho$ with respect to this angle (if combined with figure rotation, the reference angle is defined in the rotated figure).
- **Disk Cone / Calibration Data (shown for 1PF and 4POLAR):**
  - **1PF:** Choose a bundled disk cone or `other` to load a custom `.mat` file; click the image button to visualize the active disk cone, or the wrench button to launch [Disk Cone Calibration](#disk-cone-calibration).
  - **4POLAR:** Choose a bundled calibration matrix or click the matrix button to open the interactive **4POLAR Calibration Matrix** editor (inspect/edit the `4×3` or `4×4` $K$ matrix with read-only **Editable** switch defaulting to OFF, live condition number $\kappa(K)$ diagnostics, read-only **$K^+$** pseudo-inverse view, **Load**, and **Export** as `Calib_YYMMDD_nD.txt`), and select the quadrant mapping from the **4POLAR order** dropdown.
- **Background Intensity Removal:** Define `Bin width (px)` and `Bin height (px)`, click **Pick Center on Intensity Image** to choose a background patch, and set **Subtraction factor** (`0` to `1`). The weighted mean of that patch (`Removed intensity value`) is subtracted across the stack.

---

## Navigation Toolbar

The **Intensity** tab, **Thresholding / Mask** tab, **Registration Quality** dialog, and docked/floating figures share a theme-matched Matplotlib `QtAgg` toolbar:

- **Home / Back / Forward:** Reset to full image bounds or step through previous zoom/pan views.
- **Pan / Zoom:** Left-drag pans; right-drag zooms (hold `x` or `y` to lock movement/zoom to a single axis, or `Ctrl` to constrain aspect ratio). *(Omitted on Histogram figures.)*
- **Zoom-to-Rectangle:** Drag a rectangle to zoom in (hold `x` or `y` to constrain zooming to one axis; omitted on Histogram figures).
- **Save:** Export the current canvas (`.png`, `.pdf`, `.svg`, `.tif`, `.jpg`, `.eps`, `.webp`, etc.).
- **Redock (floating figures):** Return an undocked figure back into the **Figures** tab.
- **Cursor Readout:** Hovering displays `(x, y)` coordinates, intensity, and—in Composite or Histogram figures—the local parameter value or bin count (shown on the right of workspace toolbars and at the bottom-right of output figures).

---

## Region of Interest (ROI) & ROI Options

A Region of Interest (ROI) isolates a closed area for analysis. Multiple non-overlapping ROIs can be defined before running an analysis.

### Drawing an ROI

1. **If thresholding, always threshold before adding an ROI:** adjust `Ilow` on **Thresholding / Mask** first (the current `Ilow` is stored with the new ROI and can be edited later in the ROI Manager).
2. Choose the ROI shape under **ROI Options (⚙) → ROI Shape** (or **Selection → ROI Shape**):
   - **Polygon / Freeform** *(default)*: left-click successively to place polygon vertices, or hold the right mouse button to draw freeform; double-click to close. Press `Backspace` / `Delete` while drawing to undo the last vertex.
   - **Rectangle** or **Ellipse**: click and drag to draw; use the **scroll wheel** or press `[` / `]` (or `Q` / `E`) to rotate while drawing (`Shift` for ±1°).
3. Click **Add ROI** to begin drawing, or click **Add ROI** again / press `Esc` to exit drawing mode before using Pan/Zoom. ROIs are rendered with crisp white outlines and compact labels.

### Direct On-Canvas Editing (Always-On Hover Handles)

At any time—on either the **Intensity** or **Thresholding / Mask** tab, even with a non-zero Figure Rotation—hover over an existing ROI to reveal its interactive handles (hidden when the cursor moves away):

- **Move:** Hover near the ROI center to reveal the center dot, then click and drag to reposition.
- **Rotate:** Hover near the top-right corner of the ROI to reveal the rotation diamond, then drag to rotate (`Shift` snaps to 15° increments).
- **Resize (Rectangle / Ellipse):** Drag corner or edge handles to resize (`Shift` preserves aspect ratio).
- **Edit Vertices (Polygon):** Drag individual polygon vertices directly on the canvas.

### ImageJ-Style ROI Options & Undo / Redo (`ROI Options` / `Selection` Menu / Right-Click)

- **Undo / Redo ROI (`Ctrl+Z` / `Ctrl+Shift+Z`):** Step backward or forward through up to 50 ROI changes (drawing, dragging, rotating, resizing, vertex edits, geometric transforms, duplication, loading, and deletion).
- **Specify...:** Create or update a rectangle/ellipse ROI numerically by width, height, center `(x, y)`, and rotation angle with live preview.
- **Rotate...**, **Translate...**, **Scale...**, **Enlarge / Shrink...:** Apply precise geometric transforms to selected ROIs with live preview and Cancel rollback.
- **Fit Rectangle / Fit Ellipse / Convex Hull / Duplicate:** Convert or duplicate selected ROIs.
- **Export ImageJ (`.zip` / `.roi`)...:** Export ROIs directly for Fiji/ImageJ.

---

## ROI Manager

Open the **ROI Manager** from the left sidebar or press `Ctrl+M`.

### Table Columns

All table cells are centered, and clicking outside an active cell finishes editing immediately:

- **ROI:** Numeric index matching the image labels and Excel output (editable).
- **Ilow:** Per-ROI intensity threshold (defaults to `0` on ImageJ import; edit directly in the table).
- **Label 1, 2, 3:** Custom metadata tags included in Results and Excel exports.
- **Select / Delete:** Centered per-ROI checkboxes (use the **Toggle Select All** and **Toggle Delete All** buttons above the table to toggle an entire column).

### Action Buttons

| Button | Description |
|---|---|
| **Save** | Export ROIs and their `Ilow` thresholds to a PyPOLAR `.pyroi` file. |
| **Export ImageJ** | Export ROIs to an ImageJ/Fiji `.zip` archive (or single `.roi`) for full round-tripping. |
| **Load** | Import ROIs from `.pyroi` or ImageJ/Fiji `.zip` / `.roi` (populates `Label 1` with ImageJ ROI names, resets `Ilow` to `0`, and switches **Analysis Mode** to **ROI**). |
| **Delete** | Remove checked ROIs and renumber the remaining ones automatically. |

*(For ImageJ-style geometric transforms such as `Specify...`, `Rotate...`, `Translate...`, `Scale...`, `Enlarge / Shrink...`, `Fit Rectangle`, `Fit Ellipse`, `Convex Hull`, and `Duplicate`, use **ROI Options (⚙)**, the **Selection** menu, or right-click an ROI on the canvas.)*

---

## Crop Manager

Open **Crop Manager** from the left sidebar (**Figures → Crop Manager**) or **Tools → Crop Manager** to synchronize regions across figures:

- Enter 1-based pixel coordinates for `xlim` (`[1, width]`) and `ylim` (`[1, height]`) and press `Enter` to apply across open figures.
- **Get:** Read the current `xlim` / `ylim` of the active figure.
- **Crop:** Apply the active figure's crop limits to all open figures.
- **Resize:** Match window dimensions across open figures to the active figure (*double-click a figure to define it as the active one*).
- **Create ROI:** Turn the current crop box into a rectangular ROI (also sets the region used for `.gif` movie exports).
- **Reset:** Restore full image bounds (`[1, width]` and `[1, height]`).

---

## Polarimetry Methods

### 1PF — One-Photon Fluorescence

- **Variables:** $(\rho, \psi)$ with $\rho \in [0^\circ, 180^\circ)$ (orientation) and $\psi \in [0^\circ, 180^\circ]$ (aperture).
- **Model:** Given $I(\mathbf{x}, \alpha) = a_0(\mathbf{x}) + a_2(\mathbf{x})\cos 2\alpha + b_2(\mathbf{x})\sin 2\alpha$, $\rho$ and $\psi$ are obtained via linear interpolation on the selected disk cone (configurable in **Advanced**).
- **Reference:** A. Kress et al., *Mapping the local organization of cell membranes using excitation-polarization-resolved confocal fluorescence microscopy*, Biophys. J. **105**, 127–136 (2013).

### CARS — Coherent Anti-Stokes Raman Scattering

- **Variables:** $(\rho, S_2, S_4)$ with $\rho \in [0^\circ, 180^\circ)$, $S_2 \in [0, 1]$, $S_4 \in [-1, 1]$.
- **Model:** Given $\sqrt{I(\mathbf{x}, \alpha)} = a_0(\mathbf{x}) + a_2(\mathbf{x})\cos 2\alpha + b_2(\mathbf{x})\sin 2\alpha + a_4(\mathbf{x})\cos 4\alpha + b_4(\mathbf{x})\sin 4\alpha$:
  - $S_2(\mathbf{x}) = 3\frac{\sqrt{a_2^2 + b_2^2}}{2a_0}$
  - $S_4(\mathbf{x}) = 6\frac{\sqrt{a_4^2 + b_4^2}}{a_0}\cos 4(\phi - \rho)$, where $\rho(\mathbf{x}) = \tfrac{1}{2}\operatorname{atan2}(b_2, a_2)$ and $\phi(\mathbf{x}) = \tfrac{1}{4}\operatorname{atan2}(b_4, a_4)$
- **Reference:** J. Duboisset et al., *Molecular orientational order probed by coherent anti-Stokes Raman scattering (CARS) and stimulated Raman scattering (SRS) microscopy: a spectral comparative study*, J. Phys. Chem. B **119**, 3242–3249 (2015).

### SRS — Stimulated Raman Scattering

- **Variables:** $(\rho, S_2, S_4)$ with $\rho \in [0^\circ, 180^\circ)$, $S_2 \in [0, 1]$, $S_4 \in [-1, 1]$.
- **Model:** Same harmonic formulas as CARS applied directly to $I(\mathbf{x}, \alpha)$ instead of $\sqrt{I(\mathbf{x}, \alpha)}$.
- **Reference:** J. Duboisset et al., J. Phys. Chem. B **119**, 3242–3249 (2015).

### SHG — Second-Harmonic Generation

- **Variables:** $(\rho, S_{\text{SHG}}, S_2, S_4)$ with $\rho \in [0^\circ, 180^\circ)$, $S_2 \in [0, 1]$, $S_4 \in [-1, 1]$, $S_{\text{SHG}} \in [-1, 1]$.
- **Model:** Same $I(\mathbf{x}, \alpha)$, $S_2$, and $S_4$ definitions as SRS, plus:
  - $S_{\text{SHG}}(\mathbf{x}) = -\frac{\sqrt{a_4^2 + b_4^2} - \sqrt{a_2^2 + b_2^2}}{2(\sqrt{a_4^2 + b_4^2} + \sqrt{a_2^2 + b_2^2})} - 0.65$

### 2PF — Two-Photon Fluorescence

- **Variables:** $(\rho, S_2, S_4)$, defined as in **SRS**.
- **Reference:** P. Ferrand et al., *Ultimate use of two-photon fluorescence microscopy to map orientational behavior of fluorophores*, Biophys. J. **106**, 2330–2339 (2014).

### 4POLAR 2D & 4POLAR 3D

- **4POLAR 2D:** Variables $(\rho, \psi)$ with $\rho \in [0^\circ, 180^\circ)$ and $\psi \in [0^\circ, 180^\circ]$.
- **4POLAR 3D (beta):** Variables $(\rho, \psi, \eta)$ with $\rho \in [0^\circ, 180^\circ)$, $\psi \in [0^\circ, 180^\circ]$, and $\eta \in [0^\circ, 90^\circ]$.

---

## Convention for Angle Origins

- **In-Plane Orientation ($\rho$):** Measured **counter-clockwise** within the field of view from the horizontal $+X$ axis (where $X$ increases left-to-right and $Y$ increases top-to-bottom).
- **Out-of-Plane Orientation ($\eta$, 4POLAR 3D):** Defined relative to the optical axis:
  - $0^\circ$: transition dipole is **perpendicular** to the image plane.
  - $90^\circ$: transition dipole is **parallel** to the image plane.

---

## Image Registration (4POLAR)

For `4POLAR 2D` and `4POLAR 3D`, image registration aligns the four sensor quadrants ($0^\circ, 45^\circ, 90^\circ, 135^\circ$) to sub-pixel precision.

### Registration Workflow

When selecting a 4POLAR method, choose **Load** (to import an existing `*.pyreg` file) or **Perform** (to compute a new registration from a beads stack):

1. Place a **Beads image** (`*.tif` / `*.tiff`) and a **Whitelight image** in the same folder. In v3.0.0, the whitelight file can have **any `.tif`/`.tiff` filename containing `whitelight` in any capitalization** (e.g., `Whitelight.tif`, `whitelight_cam1.tiff`, `2026_WhiteLight.TIF`; exact `whitelight` matches take priority if multiple exist).
2. Select the beads file. PyPOLAR segments the 4 apertures from the whitelight image (`Otsu` + `cv2.findContours`), extracts normalized bead quadrants, matches SIFT features (`scipy.optimize.linear_sum_assignment`), and computes RANSAC homographies mapping `UR`, `LR`, and `LL` onto the reference `UL` quadrant.
3. Review the **unified Registration Quality window** (new in v3.0.0):
   - Displays all four overlaid quadrants (`UL`, `UR`, `LL`, `LR`) inside an interactive canvas with **Home / Back / Forward / Pan / Zoom / Save** right above the metrics and action buttons—zooming or panning one quadrant updates all four simultaneously so you can inspect bead overlap closely.
   - Reports **Min Manders** and **Min Pearson** coefficients alongside `contrastThreshold` and `sigma`.
4. Choose an action:
   - **Validate:** Accept the registration for the current session.
   - **Save:** Accept and write a reusable `*.pyreg` file next to the beads stack.
   - **Optimize** *(new in v3.0.0)*: Runs a two-stage optimization on a background thread (with progress bar & **Cancel**) that sweeps `(contrastThreshold, sigma)` per quadrant and then performs sub-pixel ECC + Powell homography refinement to **directly maximize Manders and Pearson coefficients**.
   - **Change:** Manually adjust `contrastThreshold`, `sigma`, and optional sub-pixel homography refinement.
   - **Cancel:** Abort and revert to `1PF`.

### Failure Diagnostics

If registration fails at any step—missing/unreadable whitelight file, dimension mismatch between beads and whitelight images, fewer than 4 detected quadrant contours, blank quadrants, too few matched SIFT keypoints, or failed optimization—PyPOLAR opens a **Registration Failed** dialog detailing the exact per-quadrant reason(s) and actionable suggestions.

### Creating a Whitelight Mask Manually in Fiji/ImageJ

If no whitelight acquisition is available: open your beads image in Fiji, adjust Brightness/Contrast so all 4 quadrants are visible, draw a circular Oval selection (`Shift`) over each quadrant and right-click → **Create Mask**, invert the LUT (`Image → Lookup Tables → Invert LUT`) so the four circles are white on a black background, and save as `Whitelight.tif` in the beads folder.

---

## Edge Detection

Click the **Edge Detection** icon on the **Thresholding / Mask** right rail to open the **Edge Detection** tab (highlighted in blue when selected; click the icon again or the close `×` button in the **Analysis Layer** card header to deactivate and remove contours). PyPOLAR applies a Gaussian blur + Canny edge detector, filters contours by minimum length, smooths them with a Savitzky-Golay filter (`scipy.signal.savgol_filter`), and computes local contour normals to measure $\rho$ relative to cell boundaries.

| Parameter | Stage | Description |
|---|---|---|
| **Low threshold** | Detection | Hysteresis thresholding lower bound (`0–255`): edges with intensity gradients below this value are discarded. |
| **High threshold** | Detection | Hysteresis thresholding upper bound (`0–255`): edges with intensity gradients larger than this value are sure to be edges. |
| **Length** | Filter | Minimum length (in pixels) for a contour. |
| **Smoothing window** | Smoothing | Number of pixels in the Savitzky-Golay window used for smoothing contours. |
| **Distance from contour** | Layer | Offset from the detected boundary (px). |
| **Layer width** | Layer | Thickness of the analyzed boundary layer (px). |

> **Tip:** Increase **Smoothing window** if contours look jagged; increase **Low threshold** to reject background noise.

---

## Dark Signal Subtraction

- **Automatic Calculation (default):** Tiles the first image into `20 × 20 px` cells, locates the cell with the lowest mean intensity, and averages that cell across all polarization angles to yield **Calculated dark value**.
- **Manual Override:** When the sample fills the entire field of view (e.g., dense monolayers or tissue slices), enable the **Dark Signal** toggle in **Advanced** and enter your experimentally measured dark value (e.g., greater than `480` for `1PF` on the Institut Fresnel spinning-disk setup) to avoid over-subtraction.

---

## Disk Cone Calibration

For `1PF`, click the wrench button in **Advanced → Disk Cone / Calibration Data** to evaluate a library of disk cones against reference stacks (broad $\rho$, narrow $\psi$) and identify the disk cone with the lowest standard deviation in $\psi$:

1. Select the **Disk Folder** (`Disk*.mat`) and **Stack Folder** (`.tif` stacks with matching `.png` masks or `.pyroi`/`.roi`/`.zip` ROIs).
2. Click **Start**. In v3.0.0, calibration executes on a **background thread** with live progress updates and a **Cancel** button so the interface never freezes.
3. Full ranked results are automatically saved to a timestamped `calibration_results_YYYYMMDD_HHMM.csv` file in the Stack Folder.
4. Use the **Lowest N** spinner (default `20`), **Plot**, and **Plot All** to inspect $\text{Std}(\psi)$ per disk, mean $\rho$/$\psi$, and $\psi(\rho)$.

---

## Colorbars & ImageJ LUTs

| Parameter | Default Colormap | Colorblind-Friendly Colormap |
|---|---|---|
| $\rho$, $\rho_{\text{contour}}$, $\rho_{\text{angle}}$ | `hsv` | `colorwheel` (colorcet) |
| $\psi$, $S_2$, $S_4$, $S_{\text{SHG}}$ | `jet` | `viridis` |
| $\eta$ | `plasma` | `plasma` |

- **In-App Colorbar Generator:** Open **Options → Tools → Colorbars** (or **Tools → Colorbars**) to configure variable, orientation (`vertical`, `horizontal`, `polar90`, `polar180`), physical value bounds ($\psi \in [0, 180]$, $S_2 \in [0, 1]$, $S_4, S_{\text{SHG}} \in [-1, 1]$), colorblind colormap, ticks, interactive font size, and DPI with a compact embedded **Live Preview** (vertical bars display as a horizontal rotated preview with horizontal labels to fit comfortably on small screens). Render the colorbar in a new figure window (**Show Colorbar**) or export directly with a transparent background (`.tif`, `.png`, `.pdf`, `.svg`).
- To apply PyPOLAR LUTs in ImageJ/Fiji: place the LUT files into `Fiji.app/luts/` and select `Image → Lookup Tables` after opening an exported `*_ImageJ.tif` composite.

---

## Analysis Parameters & Headless CLI Batch Mode

New in v3.0.0:

### Analysis Parameters (`.json`)

Save your complete experimental configuration (method, dark level, binning, calibration, registration path, `Ilow`, edge detection, and export flags) from **File → Save Analysis Parameters (.json)...** or **Options → Tools → Save Parameters**, and reload it anytime via **Load Parameters** (or drag-and-drop the `.json` file onto the window) to guarantee reproducible lab workflows.

### Headless CLI Batch Mode

PyPOLAR's core batch engine is 100% Qt-free, enabling scripted or server-side processing without opening a GUI (including automatic thresholding via `--ilow auto:otsu`, `auto:triangle`, `auto:li`, or `auto:p75`–`auto:p95`):

```bash
# Run headless batch analysis on a folder using saved parameters and Otsu auto-thresholding
pypolar --batch path/to/stacks/ --parameters 1pf_parameters.json --ilow auto:otsu --summary-csv summary.csv

# Export a template parameters file
pypolar --dump-parameters template.json

# Run with explicit CLI overrides (CSV + Excel exports, 2x2 binning, per-ROI stats)
pypolar --batch stack1.tif stack2.tif --method 1PF --bin 2 2 --ilow auto:p90 --roi-folder rois/ --per-roi --csv --excel --summary-csv results.csv
```

Key CLI flags: `--batch PATH [PATH ...]`, `--parameters FILE.json`, `--dump-parameters FILE.json`, `--method`, `--ilow VALUE|auto:METHOD`, `--dark`, `--bin W H`, `--calibration`, `--registration FILE.pyreg`, `--polar-order`, `--roi-folder DIR`, `--mask-folder DIR`, `--per-roi`, `--csv`, `--mat`, `--excel`, `--gif`, `--summary-csv FILE.csv`, `--quiet`, `--version`.

---

## Install and Run PyPOLAR with PyPI

### Desktop Installers (No Python Required)

- **macOS:** Open `PyPOLAR-3.0.0-macOS-Silicon.dmg` (Apple Silicon) or `PyPOLAR-3.0.0-macOS-Intel.dmg` (Intel), drag `PyPOLAR.app` onto **Applications**, and eject `PyPOLAR_installer`.
- **Windows:** Run `PyPOLAR-3.0.0-Windows-Setup.exe` (or extract `PyPOLAR-3.0.0-Windows.zip` and run `PyPOLAR\PyPOLAR.exe`).
- **Linux (AppImage — any distro):**
  ```bash
  chmod +x PyPOLAR-3.0.0-Linux-x86_64.AppImage
  ./PyPOLAR-3.0.0-Linux-x86_64.AppImage
  ```
- **Linux (`.deb` — Ubuntu / Debian / Mint):**
  ```bash
  sudo apt install ./PyPOLAR-3.0.0-Linux-amd64.deb
  pypolar
  ```

### Installing via PyPI (`Polarimetry`)

**Requirements:** **Python 3.9 or newer** (`python3 --version` on macOS/Linux, `python --version` on Windows) and `pip` (`python3 -m pip --version`).

```bash
# 1. Create a virtual environment (once)
python3 -m venv pypolar_env

# 2. Activate it (macOS / Linux)
source pypolar_env/bin/activate
# (Windows Command Prompt: pypolar_env\Scripts\activate)
# (Windows PowerShell:     pypolar_env\Scripts\Activate.ps1)

# 3. Install or upgrade PyPOLAR (PyPI package name: Polarimetry)
python3 -m pip install --upgrade Polarimetry

# Optional: install a specific version
python3 -m pip install Polarimetry==3.0.0

# 4. Launch PyPOLAR (GUI) or pass --batch for headless CLI
pypolar
# or
python3 -m pypolar
```

---

## Building Standalone Desktop Installers (macOS, Windows, Linux)

PyInstaller builds native bundles for the host OS. Run these commands from the `pypolar3/` directory on each target platform—or trigger `.github/workflows/release-installers.yml` on GitHub Actions to build and attach all three OS installers automatically when a GitHub Release is published.

> **Note on virtual environment names:** `pypolar_env` (used for standalone PyPI installation) and `.venv` (used below inside a cloned source folder) are both standard Python `venv` environments—only the folder name differs. `.venv` is the conventional hidden folder name inside a Git repository and is already listed in `.gitignore`.

### macOS (`.app` & `.dmg`)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"
python installer/build_app.py --check
python installer/build_app.py --dmg         # builds dist/PyPOLAR.app + dist/PyPOLAR-3.0.0-macOS-Silicon.dmg (or -Intel.dmg)
# python installer/build_app.py --dmg-only  # repackage .dmg only from existing dist/PyPOLAR.app
```

### Windows (`.exe`, `.zip`, & `Setup.exe`)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[build]"
python installer\build_app.py --check
python installer\build_app.py --zip         # builds dist\PyPOLAR\PyPOLAR.exe + .zip

# Optional: compile single-file Setup.exe with Inno Setup 6
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\windows_installer.iss
```

### Linux (`.deb`, `.AppImage`, & `.zip`)

```bash
# Install Qt6 / OpenCV runtime libraries (Ubuntu / Debian)
sudo apt-get update
sudo apt-get install -y python3-venv libgl1 libegl1 libxkbcommon0 libdbus-1-3 libxcb-cursor0

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"
python installer/build_app.py --check
python installer/build_app.py --deb --appimage   # builds .deb + single-file .AppImage (needs appimagetool)
```

---

## Python Virtual Environment Primer (Windows, macOS, Linux)

1. **Create an isolated environment** (Python 3.9+):
   - **Windows:** `python -m venv pypolar_env`
   - **macOS / Linux:** `python3 -m venv pypolar_env`
2. **Activate it:**
   - **Windows (Command Prompt):** `pypolar_env\Scripts\activate`
   - **Windows (PowerShell):** `pypolar_env\Scripts\Activate.ps1` *(if blocked by execution policy, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first)*
   - **macOS / Linux:** `source pypolar_env/bin/activate`
3. **Install & use packages:** `pip install Polarimetry` (packages stay isolated inside `pypolar_env/`).
4. **Deactivate when finished:** `deactivate`.
5. **Reproducibility tips:** inspect with `pip list`, freeze with `pip freeze > requirements.txt`, recreate with `pip install -r requirements.txt`, and add your environment folder (`pypolar_env/` or `.venv/`) to `.gitignore`. Any folder name works—`pypolar_env` is descriptive for standalone use, while `.venv` is common inside cloned source repositories.
