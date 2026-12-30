# Tutorial 3: Batch Analysis for Multiple Files (PyPOLAR v3.0.0)

This tutorial demonstrates automated batch analysis across a folder of multiple polarization-resolved microscopy stacks (`Image1_muscle.tif`, `Image2_Celegans.tif`, and `Image3_SF_AF488.tif`) paired with matching `.pyroi` ROI files in **PyPOLAR v3.0.0**, including reusable `.json` parameters, background execution with a live progress bar and **Cancel** button, aggregated **Results**, side-by-side docked **Figures**, and the headless CLI equivalent.

- **Companion video:** [Tutorial3_v3.mp4](./Tutorial3_v3.mp4) (`1920×1080`, `30 fps`, narrated, `01:40`)
- **Documentation & Wiki:** [github.com/cchandre/Polarimetry/wiki](https://github.com/cchandre/Polarimetry/wiki) · [fresnel.fr/polarimetry](https://www.fresnel.fr/polarimetry)

---

## Video Chapter Index

| Timestamp | Step | Action |
|---|---|---|
| `00:00` | Intro | Overview of folder batch processing in PyPOLAR v3.0.0 |
| `00:12` | **1. Load Batch Folder** | Drag & drop `batch_images/` (3 TIFF stacks) or choose **Open Data → Open Folder...** |
| `00:25` | **2. Pair Matching ROIs** | Choose **Analysis Mode → ROI** and select `batch_pyROI/` for automatic filename pairing |
| `00:37` | **3. Output Options & Saved Parameters** | Configure Show/Save **Sticks** (`.pdf`), `.csv`, `.xlsx`, dock **Results** & **Figures**, and save a `.json` preset |
| `00:53` | **4. Experimental Settings & Background Batch Run** | Verify dark value and calibration data in **Advanced** and run all 3 stacks asynchronously with live status-bar progress & **Cancel** |
| `01:08` | **5. Aggregated Batch Results & Exports** | Inspect all 3 stacks in the **Results** tab; `.pdf`, `.csv`, and `.xlsx` are saved inside `batch_images/` |
| `01:18` | **6. Compare Batch Figures Side by Side** | Switch **Figures** to `3` columns to inspect and zoom into muscle, *C. elegans*, and stress-fiber maps |
| `01:29` | **7. Reset Workspace & Outro** | Click the **Reset** icon in the **Figures** card header on **Options** to clear selections for the next batch |

---

## Step-by-Step Walkthrough

### 1. Prepare Folders & Load Batch (`00:12` – `00:25`)
1. Place all `.tif` / `.tiff` polarization stacks to analyze inside a single folder (e.g., `batch_images/`):
   - `Image1_muscle.tif`
   - `Image2_Celegans.tif`
   - `Image3_SF_AF488.tif`
2. If using per-file masks or ROIs, place identically named `.png` masks or `.pyroi` / `.roi` / `.zip` ROI files inside a companion folder (e.g., `batch_pyROI/`):
   - `Image1_muscle.pyroi`
   - `Image2_Celegans.pyroi`
   - `Image3_SF_AF488.pyroi`
3. Select **Polarimetry Method → `1PF`** in the left sidebar.
4. Drag and drop `batch_images/` directly onto PyPOLAR—or choose **Open Data → Open Folder...** (`Ctrl+Shift+O` / `Cmd+Shift+O`). The first stack (`Image1_muscle.tif`) opens on **Intensity**, and the status bar confirms `Folder: batch_images (3 stacks)`.

---

### 2. Pair Matching Masks or ROIs (or Set Global `Ilow`) (`00:25` – `00:37`)
- **With Matching ROIs or Masks:** Choose **Analysis Mode → ROI** (or **Mask**) and select **Folder of ROIs** (`batch_pyROI/`)—or choose **Single ROI File** to reuse one ROI file across all stacks. PyPOLAR automatically pairs each stack stem with its matching `.pyroi` / `.roi` / `.zip` (or `.png`) file and displays the paired ROIs for the preview stack on **Thresholding / Mask**.
- **With Global Thresholding:** Alternatively, leave **Analysis Mode** on **Thresholding** and set a single global `Ilow` level appropriate across all files in the batch.

---

### 3. Configure Batch Outputs & Save Parameters (`.json`) (`00:37` – `00:53`)
1. Switch to the **Options** tab.
2. **Figures & Variables:** Check **Show** and **Save** for **Sticks** (default figure format `.pdf`), and check variable **$\rho$** (plus $\psi$ if desired).
3. **Export:** Check **Data (`.csv`)** and **Mean values (`.xlsx`)** for per-pixel and summary exports (check **Per ROI** in the card header if you want separate rows and histograms per ROI).
4. **Docked Tabs (New in v3.0.0):** Enable **Dock results in Results tab** and **Dock figures in Figures tab**.
5. **Save Parameters (New in v3.0.0):** Click **Save Parameters** under **Tools** to export `batch_1pf_parameters.json`—reusable via **Load Parameters** (or drag-and-drop) in future GUI sessions or directly in headless CLI mode:
   ```bash
   pypolar --batch batch_images/ --parameters batch_1pf_parameters.json --roi-folder batch_pyROI/ --summary-csv summary.csv
   ```

---

### 4. Set Experimental Parameters & Run Background Batch (`00:53` – `01:08`)
1. Switch to **Advanced** and verify your experimental parameters (such as dark value and disk-cone / calibration data—these settings apply to every stack in the batch).
2. Click **Run Analysis** (`Ctrl+R` / `Cmd+R`).
   - In v3.0.0, batch processing runs on a **non-blocking background thread** with a live progress bar and **Cancel** button displayed directly in the status bar.

---

### 5. Review Aggregated Results & Saved Files (`01:08` – `01:18`)
1. All exported figures (`.pdf`), per-pixel tables (`.csv`), and the combined Excel workbook (`Polarimetry.xlsx`) are written automatically into the batch folder (`batch_images/`).
2. Open the **Results** tab to inspect every processed stack side by side (`Image1_muscle`, `Image2_Celegans`, `Image3_SF_AF488`) with `MeanRho`, `StdRho`, `MeanPsi`, `StdPsi`, `TotalInt`, `N`, and calibration metadata—ready to **Copy Table** or **Export CSV...**.

---

### 6. Compare All Batch Maps Side by Side (`01:18` – `01:29`)
1. Open the **Figures** tab and set **Columns = 3**.
2. Inspect all three **Rho Sticks** maps (`Image1_muscle`, `Image2_Celegans`, `Image3_SF_AF488`) side by side, and zoom into individual structures (muscle striations, *C. elegans* pharynx, and actin stress fibers) directly inside the docked cards.

---

### 7. Reset Workspace for the Next Batch (`01:29` – `01:40`)
1. Return to the **Options** tab and click the orange **Reset** button at the top-right corner of the **Figures** card header to clear all **Figures**, **Variables**, and **Export** selections cleanly before starting a new dataset.

---

## Key Enhancements Over v2 Tutorial 3
- **Drag-and-Drop Folder Loading & Flexible Pairing:** Drop a folder of TIFF stacks onto the window and pair either a matching folder of ROIs/masks or a single shared file.
- **Non-Blocking Background Batch Engine:** Live progress bar and **Cancel** button in the status bar keep the desktop interface responsive throughout long batches.
- **In-App Aggregated Results & 3-Column Figures Tab:** Inspect all batch metrics and compare all maps side by side without opening Excel or dragging separate windows.
- **Reusable `.json` Parameters & Qt-Free Headless CLI:** Share exact batch configurations across lab members or automate server-side processing with `pypolar --batch`.
