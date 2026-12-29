#!/usr/bin/env python3
"""Generate ``pypolar/PyPOLAR_documentation.pdf`` for PyPOLAR v3.0.0.

Uses Matplotlib + colorcet + Pillow to render crisp equations, colorbar strips,
and diagrams, then prints a self-contained styled HTML document to PDF via
PySide6 ``QWebEnginePage.printToPdf``.
"""

from __future__ import annotations

import base64
import io
import os
import sys
from pathlib import Path
from typing import Dict

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import colorcet as cc
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT_DIR / "pypolar"
OUTPUT_PDF = PKG_DIR / "PyPOLAR_documentation.pdf"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pypolar.config import __version__, __version_date__


def _png_data_uri(raw_png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(raw_png).decode("ascii")


def _render_logo_uri() -> str:
    for cand in (PKG_DIR / "main_icon.icns", PKG_DIR / "icons" / "blur_circular-512.png"):
        if cand.exists():
            with Image.open(cand) as im:
                rgba = im.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                rgba.save(buf, format="PNG")
                return _png_data_uri(buf.getvalue())
    return ""


def _render_formula_uri(latex: str, fontsize: int = 12) -> str:
    """Render a LaTeX math expression to a crisp transparent PNG data URI."""
    fig = plt.figure(figsize=(0.1, 0.1), dpi=240)
    fig.patch.set_alpha(0.0)
    fig.text(
        0.0,
        0.0,
        f"${latex}$",
        fontsize=fontsize,
        color="#1B1E23",
        usetex=False,
        math_fontfamily="cm",
    )
    buf = io.BytesIO()
    fig.savefig(
        buf,
        format="png",
        dpi=240,
        bbox_inches="tight",
        pad_inches=0.04,
        transparent=True,
    )
    plt.close(fig)
    return _png_data_uri(buf.getvalue())


def _render_colorbar_uri(cmap_name: str) -> str:
    """Render a crisp horizontal colorbar strip matching PyPOLAR's colormaps."""
    cmap = cc.cm.colorwheel if cmap_name == "colorwheel" else mpl.colormaps[cmap_name]
    grad = np.linspace(0.0, 1.0, 256)[np.newaxis, :]
    fig, ax = plt.subplots(figsize=(2.2, 0.28), dpi=200)
    ax.imshow(grad, aspect="auto", cmap=cmap)
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_edgecolor("#444A57")
        spine.set_linewidth(0.8)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.95, bottom=0.05)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200)
    plt.close(fig)
    return _png_data_uri(buf.getvalue())


def _render_angle_diagram_uri() -> str:
    """Render the in-plane orientation convention diagram (X/Y numbering + CCW rho)."""
    fig, ax = plt.subplots(figsize=(4.2, 3.6), dpi=220)
    fig.patch.set_facecolor("white")

    # Subtle dark microscopy-like backdrop with synthetic filament glow
    yy, xx = np.mgrid[0:220, 0:220].astype(float)
    bg = np.full((220, 220), 22.0)
    cx, cy = 110.0, 118.0
    dx, dy = xx - cx, yy - cy
    r = np.hypot(dx, dy)
    bg += 55.0 * np.exp(-((r - 58.0) ** 2) / (2.0 * 14.0**2)) * (dx > -45)
    bg += 28.0 * np.exp(-(r**2) / (2.0 * 52.0**2))
    ax.imshow(bg, cmap="gray", vmin=0, vmax=255, extent=(0, 220, 220, 0))

    # Horizontal reference line & oriented dipole stick
    ax.axhline(126, color="white", linewidth=1.4, alpha=0.9)
    p0 = (78, 162)
    p1 = (162, 74)
    ax.plot([p0[0], p1[0]], [p0[1], p1[1]], color="#32D74B", linewidth=3.4, solid_capstyle="round")

    # Counter-clockwise arc from +X to stick
    from matplotlib.patches import Arc

    arc = Arc((112, 126), 66, 66, angle=0, theta1=314, theta2=360, color="white", lw=1.8)
    ax.add_patch(arc)
    ax.annotate(
        "",
        xy=(136, 102),
        xytext=(141, 109),
        arrowprops=dict(arrowstyle="->", color="white", lw=1.6),
    )
    ax.text(150, 114, r"$\rho$", color="white", fontsize=15, fontweight="bold")
    ax.text(210, 18, "Field of view", color="white", fontsize=11, ha="right", va="top")

    ax.set_xlim(-22, 226)
    ax.set_ylim(242, -8)
    ax.axis("off")

    # X and Y pixel numbering arrows outside FOV
    ax.annotate(
        "",
        xy=(222, 232),
        xytext=(0, 232),
        arrowprops=dict(arrowstyle="->", color="#1B1E23", lw=1.8),
    )
    ax.text(110, 244, "X pixel numbering", color="#1B1E23", fontsize=10, ha="center", va="top")
    ax.annotate(
        "",
        xy=(-10, 222),
        xytext=(-10, 0),
        arrowprops=dict(arrowstyle="->", color="#1B1E23", lw=1.8),
    )
    ax.text(-20, 110, "Y pixel numbering", color="#1B1E23", fontsize=10, ha="right", va="center", rotation=90)

    fig.subplots_adjust(left=0.05, right=0.98, top=0.98, bottom=0.06)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220, facecolor="white")
    plt.close(fig)
    return _png_data_uri(buf.getvalue())


def _render_whitelight_mask_uri() -> str:
    """Render an example 4-quadrant Fiji whitelight mask."""
    fig, ax = plt.subplots(figsize=(2.0, 2.0), dpi=200)
    ax.set_facecolor("black")
    fig.patch.set_facecolor("black")
    for cx, cy in ((0.27, 0.73), (0.73, 0.73), (0.27, 0.27), (0.73, 0.27)):
        ax.add_patch(plt.Circle((cx, cy), 0.19, color="white"))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, facecolor="black")
    plt.close(fig)
    return _png_data_uri(buf.getvalue())


def _build_html() -> str:
    logo_uri = _render_logo_uri()
    angle_uri = _render_angle_diagram_uri()
    wl_mask_uri = _render_whitelight_mask_uri()

    cmaps: Dict[str, str] = {
        name: _render_colorbar_uri(name)
        for name in ("hsv", "colorwheel", "jet", "viridis", "plasma")
    }

    eq: Dict[str, str] = {
        "1pf": _render_formula_uri(
            r"I(\mathbf{x}, \alpha) = a_0(\mathbf{x}) + a_2(\mathbf{x})\cos 2\alpha + b_2(\mathbf{x})\sin 2\alpha",
            fontsize=11,
        ),
        "cars_i": _render_formula_uri(
            r"\sqrt{I(\mathbf{x}, \alpha)} = a_0(\mathbf{x}) + a_2(\mathbf{x})\cos 2\alpha + b_2(\mathbf{x})\sin 2\alpha + a_4(\mathbf{x})\cos 4\alpha + b_4(\mathbf{x})\sin 4\alpha",
            fontsize=10,
        ),
        "srs_i": _render_formula_uri(
            r"I(\mathbf{x}, \alpha) = a_0(\mathbf{x}) + a_2(\mathbf{x})\cos 2\alpha + b_2(\mathbf{x})\sin 2\alpha + a_4(\mathbf{x})\cos 4\alpha + b_4(\mathbf{x})\sin 4\alpha",
            fontsize=10,
        ),
        "s2": _render_formula_uri(
            r"S_2(\mathbf{x}) = 3\,\frac{\sqrt{a_2^2 + b_2^2}}{2 a_0}",
            fontsize=11,
        ),
        "s4": _render_formula_uri(
            r"S_4(\mathbf{x}) = 6\,\frac{\sqrt{a_4^2 + b_4^2}}{a_0}\cos 4(\phi - \rho), \quad \rho(\mathbf{x}) = \frac{1}{2}\operatorname{atan2}(b_2, a_2), \quad \phi(\mathbf{x}) = \frac{1}{4}\operatorname{atan2}(b_4, a_4)",
            fontsize=10,
        ),
        "sshg": _render_formula_uri(
            r"S_{\mathrm{SHG}}(\mathbf{x}) = -\frac{\sqrt{a_4^2 + b_4^2} - \sqrt{a_2^2 + b_2^2}}{2\left(\sqrt{a_4^2 + b_4^2} + \sqrt{a_2^2 + b_2^2}\right)} - 0.65",
            fontsize=10,
        ),
    }

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>PyPOLAR v{__version__} Documentation</title>
<style>
  @page {{
    size: A4;
    margin: 18mm 17mm 19mm 17mm;
  }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", "Segoe UI", Arial, sans-serif;
    font-size: 10.3pt;
    line-height: 1.52;
    color: #1F242D;
    margin: 0;
    padding: 0;
  }}
  a {{ color: #1A6EC7; text-decoration: none; }}
  h1 {{
    font-size: 24pt;
    font-weight: 800;
    color: #15181C;
    margin: 10px 0 8px 0;
    letter-spacing: -0.3px;
  }}
  h2 {{
    font-size: 16pt;
    font-weight: 700;
    color: #15181C;
    margin: 22px 0 8px 0;
    padding-bottom: 4px;
    border-bottom: 1.5px solid #E5E9F0;
    page-break-after: avoid;
  }}
  h3 {{
    font-size: 11.8pt;
    font-weight: 700;
    color: #23272F;
    margin: 14px 0 5px 0;
    page-break-after: avoid;
  }}
  p {{ margin: 6px 0 8px 0; }}
  ul, ol {{ margin: 5px 0 10px 0; padding-left: 20px; }}
  li {{ margin-bottom: 4px; }}
  code {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 9pt;
    background: #F1F4F8;
    color: #1B1E23;
    padding: 1px 5px;
    border-radius: 4px;
  }}
  pre {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 8.6pt;
    background: #F6F8FA;
    border: 1px solid #E1E6EE;
    border-radius: 6px;
    padding: 10px 12px;
    white-space: pre-wrap;
    word-break: break-word;
    line-height: 1.45;
    page-break-inside: avoid;
  }}
  pre code {{ background: transparent; padding: 0; font-size: inherit; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 10px 0 14px 0;
    font-size: 9.6pt;
    page-break-inside: avoid;
  }}
  th, td {{
    border: 1px solid #D8DEE9;
    padding: 7px 10px;
    text-align: left;
    vertical-align: middle;
  }}
  th {{
    background: #F3F5F9;
    font-weight: 700;
    color: #1B1E23;
  }}
  .hero {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    margin-bottom: 12px;
  }}
  .hero-logo {{
    width: 92px;
    height: 92px;
    border-radius: 18px;
    flex-shrink: 0;
  }}
  .badges {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 8px;
  }}
  .badge {{
    display: inline-flex;
    border-radius: 4px;
    overflow: hidden;
    font-size: 8.3pt;
    font-weight: 600;
    line-height: 1;
  }}
  .badge .k {{ background: #4C566A; color: #FFF; padding: 4px 7px; }}
  .badge .v-blue {{ background: #1E75C9; color: #FFF; padding: 4px 7px; }}
  .badge .v-orange {{ background: #FF7F4F; color: #FFF; padding: 4px 7px; }}
  .badge .v-gray {{ background: #6C757D; color: #FFF; padding: 4px 7px; }}
  .badge .v-green {{ background: #2E8B57; color: #FFF; padding: 4px 7px; }}
  .version-line {{
    font-size: 10.5pt;
    color: #4C566A;
    font-weight: 600;
    margin-bottom: 4px;
  }}
  .callout {{
    background: #F8FAFC;
    border-left: 3.5px solid #FF7F4F;
    border-radius: 0 6px 6px 0;
    padding: 9px 13px;
    margin: 10px 0 12px 0;
    page-break-inside: avoid;
  }}
  .callout-blue {{
    border-left-color: #2E6FD9;
    background: #F5F8FD;
  }}
  .callout-warn {{
    border-left-color: #C94A38;
    background: #FDF6F5;
  }}
  .two-col {{
    display: flex;
    gap: 24px;
    margin-top: 10px;
  }}
  .two-col > div {{ flex: 1; }}
  .toc-grid {{
    columns: 2;
    column-gap: 24px;
    font-size: 9.8pt;
  }}
  .toc-grid li {{ break-inside: avoid; margin-bottom: 5px; }}
  .page-break {{ page-break-before: always; }}
  .eq-block {{
    margin: 6px 0 8px 16px;
    page-break-inside: avoid;
  }}
  .eq-block img {{ height: 28px; vertical-align: middle; }}
  .eq-tall img {{ height: 42px; vertical-align: middle; }}
  .cbar-img {{ width: 150px; height: 20px; display: block; margin-top: 3px; }}
  .diagram-center {{ text-align: center; margin: 12px 0; page-break-inside: avoid; }}
  .back-top {{ text-align: right; font-size: 8.6pt; margin-top: 10px; }}
  .pill-new {{
    display: inline-block;
    background: #FFF0E8;
    color: #C85020;
    border: 1px solid #FFC4A8;
    border-radius: 99px;
    font-size: 7.8pt;
    font-weight: 700;
    padding: 1px 7px;
    margin-left: 6px;
    vertical-align: middle;
  }}
</style>
</head>
<body>

<a id="top"></a>
<div class="hero">
  <div>
    <div class="badges">
      <span class="badge"><span class="k">version</span><span class="v-green">{__version__}</span></span>
      <span class="badge"><span class="k">platform</span><span class="v-orange">macOS | Windows | Linux</span></span>
      <span class="badge"><span class="k">PyPI</span><span class="v-blue">Polarimetry</span></span>
      <span class="badge"><span class="k">license</span><span class="v-gray">BSD-2-Clause</span></span>
    </div>
    <div class="version-line">Version {__version__} ({__version_date__})</div>
    <h1>PyPOLAR Documentation</h1>
    <p>PyPOLAR is a Python-based desktop and command-line application designed to analyze polarization-resolved microscopy data, enabling the measurement of molecular orientation and order in biological samples.</p>
  </div>
  <img class="hero-logo" src="{logo_uri}" alt="PyPOLAR Logo" />
</div>

<h2>Getting Started</h2>
<p><strong>Desktop Installers (no Python required):</strong> Download the standalone installer for your OS from the <a href="https://github.com/cchandre/Polarimetry/releases">Latest Release</a>:</p>
<ul>
  <li><strong>macOS:</strong> <code>PyPOLAR-{__version__}-macOS-Silicon.dmg</code> (Apple Silicon) or <code>PyPOLAR-{__version__}-macOS-Intel.dmg</code> (Intel) — accept the BSD 2-Clause License to mount <code>PyPOLAR_installer</code>, drag <code>PyPOLAR.app</code> onto <strong>Applications</strong>, and eject (includes custom <code>.pyroi</code> / <code>.pyreg</code> / <code>.pyfig</code> document icons)</li>
  <li><strong>Windows:</strong> <code>PyPOLAR-{__version__}-Windows-Setup.exe</code> (native setup with license acceptance and file icon associations) or portable <code>PyPOLAR-{__version__}-Windows.zip</code></li>
  <li><strong>Linux:</strong> <code>PyPOLAR-{__version__}-Linux-x86_64.AppImage</code> (universal single-file app) or <code>PyPOLAR-{__version__}-Linux-amd64.deb</code> (Debian/Ubuntu/Mint installer)</li>
</ul>
<p><strong>Via PyPI:</strong> Install on any OS (Windows, macOS, Linux) with <code>pip install Polarimetry</code>. See <a href="#pypi">Install and Run PyPOLAR with PyPI</a> for details.</p>

<table>
  <tr>
    <td style="width: 72px; text-align: center;" rowspan="2"><img src="{logo_uri}" style="width: 54px; height: 54px; border-radius: 10px;" /></td>
    <td><strong>Website:</strong> <a href="https://www.fresnel.fr/polarimetry">fresnel.fr/polarimetry</a></td>
  </tr>
  <tr>
    <td><strong>Source Code:</strong> <a href="https://github.com/cchandre/Polarimetry">github.com/cchandre/Polarimetry</a></td>
  </tr>
</table>
<p>PyPOLAR is based on a code originally developed by <strong>Sophie Brasselet</strong> (Institut Fresnel, CNRS).</p>

<div class="callout">
  <strong>Highlights in Version {__version__}:</strong>
  <ul style="margin-bottom: 2px;">
    <li><strong>Modern PySide6 (Qt 6) UI (Dark &amp; Light Themes):</strong> Complete refactor from CustomTkinter/tksheet to PySide6 + Matplotlib QtAgg matching your desktop theme on startup (toggle anytime via <code>Ctrl+Shift+T</code>), opening at 2/3 screen height (freely resizable with scrollbars), with a collapsible left sidebar (<code>Ctrl+B</code>), click-to-jump sliders, drag-and-drop loading (TIFFs, folders, <code>.pyfig</code>, ROIs, <code>.png</code> masks, <code>.pyreg</code>, <code>.json</code>), <strong>File → Open Recent</strong>, <strong>Check for Updates</strong>, and one-click desktop mail <strong>Report Bug</strong>.</li>
    <li><strong>Streamlined Thresholding, Mask &amp; Synchronized Rotation:</strong> Interactive <code>Ilow</code> and <code>Transparency</code> controls with automatic <code>Ilow = 0</code> reset and Analysis Mode switching when loading or dropping ROIs/masks, synchronized figure rotation across <strong>Intensity</strong> and <strong>Thresholding / Mask</strong>, white ROI outlines, and a blue-accented <strong>Edge Detection</strong> tab.</li>
    <li><strong>ImageJ-Style ROIs, Hover Handles &amp; Undo/Redo:</strong> Polygon/Freeform, Rectangle, and Ellipse ROIs via the <strong>Add ROI | ⚙</strong> split button (with scroll-wheel or <code>[</code>/<code>]</code>/<code>Q</code>/<code>E</code> rotation while drawing); hover handles for move, rotate, resize, and vertex editing; multi-step <strong>Undo / Redo ROI</strong> (<code>Ctrl+Z</code> / <code>Ctrl+Shift+Z</code>); ImageJ <strong>ROI Options</strong> &amp; <strong>Selection</strong> menu; and ImageJ <code>.zip</code> / <code>.roi</code> export.</li>
    <li><strong>Upgraded 4POLAR Registration &amp; Calibration Matrix Editor:</strong> Case-insensitive <code>whitelight</code> matching, unified interactive <strong>Registration Quality</strong> window with synchronized 2×2 zoom/pan, two-stage <strong>Pearson &amp; Manders optimization</strong>, and an interactive <strong>4POLAR Calibration Matrix</strong> editor with live condition number κ(K) and K<sup>+</sup> pseudo-inverse inspection.</li>
    <li><strong>Results Highlighting, Docked Figures, Colorbar Generator &amp; Headless CLI:</strong> Optional <strong>Results</strong> table (click any ROI row to highlight it on both canvases), docked <strong>Figures</strong> tab with drag-to-reorder cards, <strong>Undock / Redock</strong>, and synchronized zoom/pan, built-in <strong>Colorbar Generator</strong> with live preview and physical bounds, <code>.json</code> analysis parameters, and Qt-free CLI batch mode with <code>auto:*</code> thresholding.</li>
  </ul>
</div>

<div class="page-break"></div>
<h2>Developers, Architecture &amp; Distribution</h2>
<p>If you encounter any issues, contact the development team or open an issue on <a href="https://github.com/cchandre/Polarimetry/issues">GitHub</a>:</p>
<ul>
  <li><strong>Cristel Chandre</strong> (Institut de Mathématiques de Marseille, CNRS): <code>cristel.chandre@cnrs.fr</code></li>
  <li><strong>Manos Mavrakis</strong> (Institut Fresnel, CNRS): <code>manos.mavrakis@cnrs.fr</code></li>
  <li><strong>Sophie Brasselet</strong> (Institut Fresnel, CNRS): <code>sophie.brasselet@fresnel.fr</code></li>
</ul>

<div class="two-col">
  <div>
    <h3>Built With</h3>
    <p>Developed for <strong>Python 3.9+</strong> (tested on 3.10–3.12):</p>
    <ul>
      <li><strong>GUI:</strong> PySide6 (Qt 6) and Matplotlib QtAgg</li>
      <li><strong>Scientific:</strong> NumPy, SciPy, OpenCV, scikit-image, tifffile, roifile, openpyxl, Pillow</li>
      <li><strong>Visuals:</strong> Matplotlib, colorcet, Material Design icons, Nunito font</li>
    </ul>
    <p>Full dependencies are declared in <code>pyproject.toml</code>.</p>
  </div>
  <div>
    <h3>License &amp; Distribution</h3>
    <p><strong>BSD 2-Clause License</strong><br />Copyright © 2021–2026, Cristel Chandre. All rights reserved.</p>
    <ul>
      <li><strong>Standalone Builds:</strong> PyInstaller 6+ (<code>installer/build_app.py</code>) &amp; Inno Setup 6 (<code>windows_installer.iss</code>)</li>
      <li><strong>Installers:</strong> macOS <code>.dmg</code>, Windows <code>Setup.exe</code> / <code>.zip</code>, Linux <code>.AppImage</code> / <code>.deb</code> (automated via GitHub Actions)</li>
      <li><strong>PyPI Package:</strong> <code>Polarimetry</code> via GitHub Actions Trusted Publishing</li>
    </ul>
  </div>
</div>

<a id="toc"></a>
<h2>Table of Contents</h2>
<ol class="toc-grid">
  <li><a href="#left-panel">Left Panel, Menu Bar &amp; Shortcuts</a></li>
  <li><a href="#tab-intensity">Tab: Intensity</a></li>
  <li><a href="#tab-thresholding">Tab: Thresholding / Mask</a></li>
  <li><a href="#tab-results">Tab: Results (Summary Statistics)</a></li>
  <li><a href="#tab-figures">Tab: Figures &amp; Synchronized Zoom / Pan</a></li>
  <li><a href="#tab-options">Tab: Options</a></li>
  <li><a href="#tab-advanced">Tab: Advanced</a></li>
  <li><a href="#toolbar">Navigation Toolbar</a></li>
  <li><a href="#roi">Region of Interest (ROI) &amp; ROI Options</a></li>
  <li><a href="#roi-manager">ROI Manager</a></li>
  <li><a href="#crop-manager">Crop Manager</a></li>
  <li><a href="#methods">Polarimetry Methods</a></li>
  <li><a href="#angles">Convention for Angle Origins</a></li>
  <li><a href="#registration">Image Registration (4POLAR)</a></li>
  <li><a href="#edge-detection">Edge Detection</a></li>
  <li><a href="#dark">Dark Signal Subtraction</a></li>
  <li><a href="#calibration">Disk Cone Calibration</a></li>
  <li><a href="#colorbars">Colorbars &amp; ImageJ LUTs</a></li>
  <li><a href="#cli">Analysis Parameters &amp; Headless CLI Batch Mode</a></li>
  <li><a href="#pypi">Install and Run PyPOLAR (Desktop &amp; PyPI)</a></li>
  <li><a href="#build-installers">Building Standalone Desktop Installers</a></li>
  <li><a href="#venv">Python Virtual Environment Primer</a></li>
</ol>

<a id="left-panel"></a>
<h2>1. Left Panel, Menu Bar &amp; Shortcuts</h2>
<p>The collapsible left sidebar (toggle between full and compact icon mode via <code>Ctrl+B</code> or the edge toggle wedge) organizes the core analysis workflow: select a polarimetry method, load data, pick an analysis mode, manage ROIs, and click <strong>Run Analysis</strong>. PyPOLAR opens at 2/3 of screen height and can be resized freely (scrollbars appear automatically when compact).</p>

<h3>Select a Polarimetry Method</h3>
<p>Choose from <code>1PF</code>, <code>CARS</code>, <code>SRS</code>, <code>SHG</code>, <code>2PF</code>, <code>4POLAR 2D</code>, or <code>4POLAR 3D</code> (see <a href="#methods">Polarimetry Methods</a>). Selecting <code>4POLAR 2D</code> or <code>4POLAR 3D</code> launches the 4POLAR <a href="#registration">Image Registration</a> prompt.</p>

<h3>Open Data &amp; Drag-and-Drop</h3>
<p>Use the <strong>Open Data</strong> menu in the left sidebar, the <strong>File</strong> menu, or drag and drop onto the workspace:</p>
<ul>
  <li><strong>Open File...</strong> (<code>Ctrl+O</code>): select a single <code>.tif</code> or <code>.tiff</code> polarimetry stack.</li>
  <li><strong>Open Folder...</strong> (<code>Ctrl+Shift+O</code>): select a folder of <code>.tif</code>/<code>.tiff</code> stacks for batch analysis.</li>
  <li><strong>Open Figure...:</strong> open a saved <code>.pyfig</code> pickled PyPOLAR figure.</li>
  <li><strong>Open Recent</strong> (<code>File → Open Recent</code>): quickly reopen recently used files, folders, or <code>.pyfig</code> files. Window position, last directory, and recent paths persist via <code>QSettings</code>, while each session starts with default analysis/export parameters and matches your desktop theme (use <strong>Save Parameters</strong> / <strong>Load Parameters</strong> for custom presets).</li>
  <li><strong>Drag and Drop:</strong> drag a TIFF stack, multiple TIFF files, a folder, a <code>.pyfig</code> figure, <code>.pyroi</code>/<code>.roi</code>/<code>.zip</code> ROIs, a <code>.png</code> binary mask (validated against the loaded stack dimensions), a <code>.pyreg</code> file, or a <code>.json</code> parameters file directly onto the main window.</li>
</ul>

<h3>Select the Analysis Mode</h3>
<ul>
  <li><strong>Thresholding:</strong> Clears any active mask and ROIs and resets <code>Ilow</code> to <code>0</code>. Define intensity threshold levels (<code>Ilow</code>) and optional ROIs inside PyPOLAR.</li>
  <li><strong>Mask:</strong> Load external <code>.png</code> binary segmentation masks (clears existing ROIs, resets <code>Ilow</code> to <code>0</code>, and switches to <strong>Mask</strong> mode). Matching stack filenames are required for <strong>batch</strong> analysis with multiple masks, but not for single-stack analysis or a single mask file.</li>
  <li><strong>ROI:</strong> Load external ROI files (<code>.pyroi</code>, ImageJ <code>.roi</code>, or <code>.zip</code>; clears any active mask, resets <code>Ilow</code> to <code>0</code>, and switches to <strong>ROI</strong> mode). Matching stack filenames are required for <strong>batch</strong> analysis with multiple ROI files, but not for single-stack analysis or a single ROI file.</li>
</ul>

<h3>Regions of Interest, Figures &amp; Actions</h3>
<ul>
  <li><strong>Add ROI | ⚙ / ROI Manager:</strong> Draw new ROIs, click the attached <strong>⚙</strong> button for ROI shape and ImageJ-style geometric transforms, or open the ROI Manager table (<code>Ctrl+M</code>).</li>
  <li><strong>Crop Manager:</strong> Open directly from the <strong>Figures</strong> section of the left sidebar (or <strong>Tools → Crop Manager</strong>).</li>
  <li><strong>Run Analysis</strong> (<code>Ctrl+R</code>): Runs analysis on a <strong>background thread</strong> with a live progress bar; while running, the button switches to a square stop icon (<strong>Cancel Analysis</strong>). Stacks are analyzed in 8- or 16-bit precision (32-bit images are converted to 16-bit).</li>
  <li><strong>Close Figures</strong> (<code>Ctrl+Shift+W</code>): Closes all floating output figures and clears the <strong>Figures</strong> tab.</li>
</ul>

<table>
  <tr><th>Shortcut</th><th>Action</th></tr>
  <tr><td><code>Ctrl+O</code> / <code>Ctrl+Shift+O</code></td><td>Open TIFF file / Open folder (on macOS, <code>Ctrl</code> = <code>Cmd</code>)</td></tr>
  <tr><td><code>Ctrl+R</code> / <code>Ctrl+M</code></td><td>Run Analysis / Open ROI Manager</td></tr>
  <tr><td><code>Ctrl+I</code></td><td>Toggle Live Fit Inspector (<code>1PF</code>)</td></tr>
  <tr><td><code>Ctrl+Z</code> / <code>Ctrl+Shift+Z</code></td><td>Undo / Redo ROI modification</td></tr>
  <tr><td><code>Ctrl+B</code></td><td>Show / Hide Left Panel (compact icon mode)</td></tr>
  <tr><td><code>Ctrl+Shift+T</code></td><td>Toggle Dark / Light theme</td></tr>
  <tr><td><code>Ctrl+W</code></td><td>Close active manager / dialog window</td></tr>
  <tr><td><code>Ctrl+Shift+W</code> / <code>Ctrl+Q</code></td><td>Close All Figures / Quit PyPOLAR</td></tr>
  <tr><td><code>←</code> / <code>→</code></td><td>Step backward / forward through stack polarization slices</td></tr>
  <tr><td><code>Backspace</code> / <code>Delete</code></td><td>Undo last polygon vertex while drawing an ROI</td></tr>
  <tr><td><code>Scroll wheel</code>, <code>[</code>/<code>]</code>, or <code>Q</code>/<code>E</code></td><td>Rotate rectangle or ellipse while drawing (<code>Shift</code> for ±1°)</td></tr>
  <tr><td><code>Esc</code></td><td>Cancel active ROI drawing, drag, or angle measurement</td></tr>
</table>

<a id="tab-intensity"></a>
<h2>2. Intensity Tab</h2>
<p>Displays the dark-subtracted total intensity image (sum over all polarization angles when the <strong>Stack Slice</strong> slider is at <code>T</code>) or individual slice <code>n</code>. Axis limits are automatically clamped to the exact image dimensions.</p>
<ul>
  <li><strong>Stack Slice Navigation:</strong> Click anywhere on the slider to jump directly, drag, or press <code>←</code> / <code>→</code> to inspect individual slices.</li>
  <li><strong>Contrast Slider:</strong> Adjusts display contrast on the right rail (click anywhere on the track to jump). The chosen contrast is used for the Intensity images in output figures without changing numerical results.</li>
  <li><strong>Angle &amp; Distance Tool:</strong> Click the angle/ruler button on the right rail to draw a segment and read its counter-clockwise angle from the horizontal axis (°) and length (in pixels, or in µm when pixel size is entered in <code>px (nm)</code> below). Press <code>Esc</code> or click again to exit.</li>
  <li><strong>Direct ROI Editing &amp; Synchronized Rotation:</strong> Hover over any ROI to move, rotate, resize, or adjust polygon vertices directly on the Intensity image. Changing <strong>Figure (°)</strong> in <strong>Advanced → Rotation &amp; Reference Angle</strong> rotates both <strong>Intensity</strong> and <strong>Thresholding / Mask</strong> synchronously.</li>
</ul>

<a id="tab-thresholding"></a>
<h2>3. Thresholding / Mask Tab</h2>
<p>Displays the dark-subtracted total intensity image filtered by <code>Ilow</code> (at the exact same canvas height as the <strong>Intensity</strong> tab), with interactive thresholding and mask tools.</p>

<h3>Intensity Control (<code>Ilow</code>) &amp; Transparency</h3>
<ul>
  <li><strong>Manual Control:</strong> Click anywhere along the <code>Ilow</code> slider to jump directly, drag it, or enter a value in the numeric input box and press <code>Enter</code>. The value used is recorded in the Results table and Excel workbook. <em>(Automatic methods <code>auto:otsu</code>, <code>auto:triangle</code>, <code>auto:li</code>, and <code>auto:p75</code>–<code>auto:p95</code> are available in <a href="#cli">Headless CLI Batch Mode</a>.)</em></li>
  <li><strong>Transparency:</strong> Adjust the visibility of below-threshold background pixels (<code>0%</code>–<code>100%</code>) via the bottom-right slider. Visualization only—does not affect analysis.</li>
</ul>

<h3>Visualization &amp; Tools (Right Rail)</h3>
<ul>
  <li><strong>Contrast:</strong> Adjust display contrast on the right rail (click icon to toggle <code>0.5</code> / <code>1.0</code>). Does not affect analysis.</li>
  <li><strong>Colormap &amp; Background Mode:</strong> Toggle colormap between <code>hot</code> and <code>gray</code>, and toggle a dark/black canvas background for contrast. ROIs are drawn with crisp white outlines (and a slightly darkened light-mode canvas background for visibility).</li>
  <li><strong>Export Mask:</strong> Save a binary <code>.png</code> mask from ROIs, intensity threshold, or both (respects <strong>Per ROI</strong>). Exported files append <code>_roi</code> (or <code>_roi#</code>) and/or <code>_intensity</code>; for <strong>batch</strong> analysis with multiple masks, rename exported masks to match each stack stem identically (not required for single-stack analysis or a single mask file).</li>
  <li><strong>Edge Detection:</strong> Toggles the <strong>Edge Detection</strong> tab (both the rail button and the selected tab title/underline highlight in blue while active).</li>
</ul>

<a id="tab-results"></a>
<h2>4. Results Tab (Summary Statistics) <span class="pill-new">NEW in v3.0</span></h2>
<p>Enable <strong>Dock results in Results tab</strong> in <strong>Options → Export</strong> to display per-stack and per-ROI summary statistics directly inside PyPOLAR after each analysis—including file name, ROI index, labels, pixel count, <code>Ilow</code>, <code>MeanRho</code>, <code>StdRho</code>, <code>MeanPsi</code>, <code>StdPsi</code>, <code>S2</code>, <code>S4</code>, <code>SSHG</code>, and <code>MeanEta</code> (according to the active method).</p>
<ul>
  <li><strong>Click-to-Highlight ROI:</strong> Clicking any ROI row in the table highlights the corresponding ROI outline in orange on both the <strong>Intensity</strong> and <strong>Thresholding / Mask</strong> canvases.</li>
  <li><strong>Copy Table / Copy Selected / Export CSV / Clear:</strong> Copy full or selected rows as TSV to clipboard, export to <code>.csv</code>, or clear accumulated rows.</li>
</ul>

<a id="tab-figures"></a>
<h2>5. Figures Tab &amp; Synchronized Zoom / Pan <span class="pill-new">NEW in v3.0</span></h2>
<ul>
  <li><strong>Docked Figures View:</strong> Enable <strong>Dock figures in Figures tab</strong> in <strong>Options → Export</strong> to view generated Intensity, Composite, Sticks, and Histogram plots inside one organized multi-column scrollable tab instead of multiple floating windows. Scroll smoothly up and down even when hovering over a figure.</li>
  <li><strong>Drag-to-Reorder &amp; Undock / Redock:</strong> Drag any figure card's title bar (<code>⋮⋮</code>) to rearrange figures inside the tab. Click <strong>Undock</strong> to pop a figure into a standalone window, and click <strong>Redock</strong> on its toolbar to return it to the <strong>Figures</strong> tab.</li>
  <li><strong>Synchronized Zoom / Pan:</strong> Enable <strong>Synchronize zoom / pan across figures</strong> in <strong>Options → Preferences for Figures</strong> so zooming or panning any Intensity, Composite, or Sticks view automatically synchronizes <code>xlim</code> / <code>ylim</code> across all synchronized views for that stack.</li>
</ul>

<a id="tab-options"></a>
<h2>6. Options Tab</h2>
<h3>Figures &amp; Variables</h3>
<ul>
  <li><strong>Figures (Show / Save):</strong> Independently toggle display and saving for <strong>Composite</strong> (color-coded pixel map), <strong>Sticks</strong> (orientation sticks colored by variable <em>C</em>), <strong>Histogram</strong> (polar histograms for ρ and η), and <strong>Intensity</strong> (with numbered ROIs).</li>
  <li><strong>Variables:</strong> Choose which variables to plot/save. Activate the top-right toggle to edit colorbar <strong>Min</strong> and <strong>Max</strong> bounds (except ρ, fixed to [0°, 180°)). Physical bounds are enforced: ψ ∈ [0, 180], S<sub>2</sub> ∈ [0, 1], and S<sub>4</sub>, S<sub>SHG</sub> ∈ [−1, 1].</li>
</ul>
<h3>Preferences for Figures</h3>
<ul>
  <li><strong>Axes on figures / Colorbar on figures / Colorblind-friendly colormaps / Synchronize zoom / pan across figures:</strong> Update displayed and saved figures interactively (Intensity and Thresholding / Mask canvases are always coupled).</li>
  <li><strong>Stick spacing X / Stick spacing Y</strong> and <strong>Histogram bins</strong> (default <code>60</code>, step <code>5</code>).</li>
  <li><strong>Scale bar on figures:</strong> When enabled (with <code>px (nm) &gt; 0</code> on the <strong>Intensity</strong> tab), renders a calibrated scale bar (<strong>Length (µm)</strong> set to <code>Auto</code> ~20% width or custom, <strong>Corner</strong>, and <strong>Color</strong>) on the Intensity tab and Intensity, Composite, and Sticks figures.</li>
</ul>
<h3>Export &amp; Tools</h3>
<ul>
  <li><strong>Export Card:</strong> Choose <strong>Figure format</strong> (<code>.pdf</code> default, <code>.png</code>, <code>.jpeg</code>, <code>.tif</code>, <code>.tif (ImageJ)</code>, or <code>.pyfig</code>), data exports (<code>Data (.csv)</code>, <code>Data (.mat)</code>, <code>Mean values (.xlsx)</code>, <code>Movie (.gif)</code>), the <strong>Per ROI</strong> toggle in the card header, and—below the divider—<strong>Dock results in Results tab</strong> and <strong>Dock figures in Figures tab</strong>.</li>
  <li><strong>Tools Card:</strong> <strong>Live Fit Inspector</strong> (<code>Ctrl+I</code>, for <code>1PF</code>—floating window updating I(α) vs. fit, residuals, χ², and R² live as the cursor moves over any Composite figure, with double-click-to-lock and <strong>Save</strong> export), <strong>Merge Data</strong> (select <code>.csv</code> or <code>.mat</code> in Export to concatenate files in a folder; also check Show/Save Histogram and variables to concatenate histograms), <strong>Colorbars</strong> (built-in PyPOLAR Colorbar Generator with live preview), and—below the divider—<strong>Save Parameters / Load Parameters</strong> <span class="pill-new">NEW</span> for shareable <code>.json</code> configurations. Use the reset icon on the <strong>Figures</strong> header to clear all table selections.</li>
</ul>

<a id="tab-advanced"></a>
<h2>7. Advanced Tab</h2>
<ul>
  <li><strong>Dark Signal:</strong> Shows automatic <strong>Calculated dark value</strong>; enable the toggle to enter a manual <strong>Used dark value</strong> (for <code>1PF</code>, use a dark value greater than <code>480</code>).</li>
  <li><strong>Spatial Binning:</strong> Convolves the stack with a uniform <code>Bin width (px) × Bin height (px)</code> kernel to improve SNR on weak signals.</li>
  <li><strong>Polarization:</strong> Displays the <strong>Offset angle (°)</strong> (enable toggle to edit) and switches polarization direction (<strong>Clockwise / Counter-CW</strong>).</li>
  <li><strong>Rotation &amp; Reference Angle:</strong> Set <strong>Stick (°)</strong>, <strong>Figure (°)</strong> (positive = counter-clockwise, negative = clockwise; rotates both <strong>Intensity</strong> and <strong>Thresholding / Mask</strong> tabs synchronously), and <strong>Reference angle (°)</strong> for normalizing ρ (defined in the rotated figure when combined with Figure rotation).</li>
  <li><strong>Disk Cone / Calibration Data (shown for 1PF &amp; 4POLAR):</strong> For <code>1PF</code>, select a bundled or custom <code>.mat</code> disk cone, visualize it, or launch <a href="#calibration">Disk Cone Calibration</a>. For <code>4POLAR</code>, open the interactive <strong>4POLAR Calibration Matrix</strong> editor (read-only <strong>Editable</strong> switch off by default, live condition number κ(K), read-only <strong>K<sup>+</sup></strong> pseudo-inverse toggle, Load, and Export as <code>Calib_YYMMDD_nD.txt</code>) and choose the quadrant polarization mapping (<strong>4POLAR order</strong>).</li>
  <li><strong>Background Intensity Removal:</strong> Set <code>Bin width (px)</code> and <code>Bin height (px)</code>, click <strong>Pick Center on Intensity Image</strong>, and adjust <strong>Subtraction factor</strong> (<code>0–1</code>) to subtract a weighted local background across the stack.</li>
</ul>

<a id="toolbar"></a>
<h2>8. Navigation Toolbar</h2>
<p>Available on the <strong>Intensity</strong> tab, <strong>Thresholding / Mask</strong> tab, <strong>Registration Quality</strong> dialog, and all output figures:</p>
<ul>
  <li><strong>Home / Back / Forward:</strong> Reset to image bounds or navigate view history.</li>
  <li><strong>Pan / Zoom:</strong> Left-drag pans; right-drag zooms (hold <code>x</code> or <code>y</code> to lock to one axis, or <code>Ctrl</code> for aspect ratio; omitted on Histogram figures).</li>
  <li><strong>Zoom-to-Rectangle:</strong> Drag a box to zoom into a region (hold <code>x</code> or <code>y</code> to constrain one axis; omitted on Histogram figures).</li>
  <li><strong>Save &amp; Redock:</strong> Export canvas directly (<code>.png</code>, <code>.pdf</code>, <code>.svg</code>, <code>.tif</code>, <code>.jpg</code>, <code>.eps</code>, <code>.webp</code>); floating undocked figures also show a <strong>Redock</strong> button to return to the <strong>Figures</strong> tab.</li>
  <li><strong>Live Readout:</strong> Displays cursor <code>(x, y)</code>, intensity, and parameter value / histogram bin count (right side of workspace toolbars; bottom-right on output figures).</li>
</ul>

<a id="roi"></a>
<h2>9. Region of Interest (ROI) &amp; ROI Options <span class="pill-new">UPGRADED in v3.0</span></h2>
<p>Define one or more non-overlapping closed regions to isolate specific structures for analysis.</p>

<h3>Drawing ROIs</h3>
<ol>
  <li><strong>If thresholding, always threshold before adding an ROI:</strong> set <code>Ilow</code> on <strong>Thresholding / Mask</strong> first (stored with the new ROI; editable later in ROI Manager).</li>
  <li>Select the shape under <strong>ROI Options (⚙) → ROI Shape</strong> (or <strong>Selection → ROI Shape</strong>):
    <ul>
      <li><strong>Polygon / Freeform</strong> <em>(default)</em>: left-click to place vertices, or hold right-click for freeform drawing; double-click to close. Press <code>Backspace</code> to undo the last vertex.</li>
      <li><strong>Rectangle</strong> or <strong>Ellipse:</strong> click and drag; use the <strong>scroll wheel</strong> or press <code>[</code>/<code>]</code> or <code>Q</code>/<code>E</code> to rotate while drawing (<code>Shift</code> for ±1°).</li>
    </ul>
  </li>
  <li>Click <strong>Add ROI</strong> to draw; click again or press <code>Esc</code> to exit drawing mode before using Pan/Zoom. ROIs display with crisp white outlines and compact labels.</li>
</ol>

<h3>Always-On Hover Handles (Move, Rotate, Resize, Vertex Edit)</h3>
<p>At any time on either the <strong>Intensity</strong> or <strong>Thresholding / Mask</strong> canvas (even with non-zero Figure Rotation), hover over an ROI to reveal interactive handles (automatically hidden when the mouse leaves):</p>
<ul>
  <li><strong>Move:</strong> Hover near the ROI center to reveal the center dot, then drag to reposition.</li>
  <li><strong>Rotate:</strong> Hover near the top-right corner to reveal the rotation diamond, then drag to rotate (hold <code>Shift</code> to snap to 15° increments).</li>
  <li><strong>Resize / Vertex Edit:</strong> Drag rectangle/ellipse corners or edges to resize (<code>Shift</code> keeps aspect ratio), or drag individual polygon vertices directly.</li>
</ul>

<h3>ImageJ-Style ROI Options &amp; Undo / Redo (<code>ROI Options</code> / <code>Selection</code> Menu / Right-Click)</h3>
<p>Includes multi-step <strong>Undo / Redo ROI</strong> (<code>Ctrl+Z</code> / <code>Ctrl+Shift+Z</code>, up to 50 steps), <strong>Specify...</strong> (exact width, height, center, angle), <strong>Rotate...</strong>, <strong>Translate...</strong>, <strong>Scale...</strong>, and <strong>Enlarge / Shrink...</strong> (all with live preview and Cancel rollback), plus <strong>Fit Rectangle</strong>, <strong>Fit Ellipse</strong>, <strong>Convex Hull</strong>, <strong>Duplicate</strong>, and <strong>Export ImageJ (.zip / .roi)...</strong></p>

<a id="roi-manager"></a>
<h2>10. ROI Manager</h2>
<p>Open from the left sidebar or press <code>Ctrl+M</code>. All table cells are centered (clicking outside an active cell finishes editing immediately). Columns display <strong>ROI</strong> (index), <strong>Ilow</strong> (editable per-ROI threshold; defaults to <code>0</code> on ImageJ import), <strong>Label 1–3</strong> (exported to Results and Excel), and centered <strong>Select</strong> / <strong>Delete</strong> checkboxes (use <strong>Toggle Select All</strong> and <strong>Toggle Delete All</strong> above the table to bulk-toggle columns).</p>
<table>
  <tr><th>Button</th><th>Description</th></tr>
  <tr><td><strong>Save</strong></td><td>Export ROIs and their <code>Ilow</code> thresholds to a PyPOLAR <code>.pyroi</code> file.</td></tr>
  <tr><td><strong>Export ImageJ</strong></td><td>Export ROIs to ImageJ/Fiji <code>.zip</code> or <code>.roi</code> format for full round-tripping.</td></tr>
  <tr><td><strong>Load</strong></td><td>Import ROIs from <code>.pyroi</code> or ImageJ/Fiji <code>.zip</code> / <code>.roi</code> (populates <code>Label 1</code> with ImageJ ROI names, resets <code>Ilow</code> to <code>0</code>, and switches <strong>Analysis Mode</strong> to <strong>ROI</strong>).</td></tr>
  <tr><td><strong>Delete</strong></td><td>Remove checked ROIs and automatically renumber remaining ROIs.</td></tr>
</table>
<p style="font-size: 9.2pt; color: #4C566A;"><em>Note:</em> ImageJ-style transforms (<code>Specify...</code>, <code>Rotate...</code>, <code>Translate...</code>, <code>Scale...</code>, <code>Enlarge / Shrink...</code>, <code>Fit Rectangle</code>, <code>Fit Ellipse</code>, <code>Convex Hull</code>, <code>Duplicate</code>) are accessible from <strong>ROI Options (⚙)</strong>, the <strong>Selection</strong> menu, or right-clicking an ROI on the canvas.</p>

<a id="crop-manager"></a>
<h2>11. Crop Manager</h2>
<p>Open from the left sidebar (<strong>Figures → Crop Manager</strong>) or <strong>Tools → Crop Manager</strong>:</p>
<ul>
  <li>Enter 1-based pixel coordinates for <code>xlim</code> (<code>[1, width]</code>) and <code>ylim</code> (<code>[1, height]</code>) and press <code>Enter</code> to synchronize all open figures.</li>
  <li><strong>Get / Crop / Resize:</strong> Read active limits, apply active crop across all figures, or match window dimensions to the active figure (<em>double-click a figure to define it as the active one</em>).</li>
  <li><strong>Create ROI / Reset:</strong> Create a rectangular ROI from current crop limits (also used for <code>.gif</code> exports) or reset to full image bounds (<code>[1, width]</code> and <code>[1, height]</code>).</li>
</ul>

<a id="methods"></a>
<h2>12. Polarimetry Methods</h2>

<h3>1PF: One-Photon Fluorescence</h3>
<ul>
  <li><strong>Variables:</strong> (ρ, ψ) with ρ ∈ [0°, 180°) (orientation) and ψ ∈ [0°, 180°] (aperture).</li>
  <li><strong>Definition:</strong> Given the intensity modulation below, ρ and ψ are obtained by linear interpolation on a pre-loaded disk cone (configurable in <strong>Advanced</strong>):</li>
</ul>
<div class="eq-block"><img src="{eq['1pf']}" alt="1PF equation" /></div>
<p style="font-size: 9.2pt; color: #4C566A;"><em>Reference:</em> A. Kress, X. Wang, H. Ranchon, J. Savatier, H. Rigneault, P. Ferrand, S. Brasselet, <em>Mapping the local organization of cell membranes using excitation-polarization-resolved confocal fluorescence microscopy</em>, Biophys. J. 105, 127–136 (2013).</p>

<h3>CARS: Coherent Anti-Stokes Raman Scattering</h3>
<ul>
  <li><strong>Variables:</strong> (ρ, S<sub>2</sub>, S<sub>4</sub>) with ρ ∈ [0°, 180°), S<sub>2</sub> ∈ [0, 1], S<sub>4</sub> ∈ [−1, 1].</li>
</ul>
<div class="eq-block"><img src="{eq['cars_i']}" alt="CARS equation" /></div>
<div class="eq-block eq-tall"><img src="{eq['s2']}" alt="S2 equation" /></div>
<div class="eq-block eq-tall"><img src="{eq['s4']}" alt="S4 equation" /></div>
<p style="font-size: 9.2pt; color: #4C566A;"><em>Reference:</em> J. Duboisset, P. Berto, P. Gasecka, F.Z. Bioud, P. Ferrand, H. Rigneault, S. Brasselet, <em>Molecular orientational order probed by coherent anti-Stokes Raman scattering (CARS) and stimulated Raman Scattering (SRS) microscopy: a spectral comparative study</em>, J. Phys. Chem. B 119, 3242–3249 (2015).</p>

<h3>SRS: Stimulated Raman Scattering</h3>
<ul>
  <li><strong>Variables:</strong> (ρ, S<sub>2</sub>, S<sub>4</sub>) with ρ ∈ [0°, 180°), S<sub>2</sub> ∈ [0, 1], S<sub>4</sub> ∈ [−1, 1].</li>
  <li><strong>Definition:</strong> Same S<sub>2</sub>, S<sub>4</sub>, ρ, and φ formulas as CARS, applied directly to I(<strong>x</strong>, α):</li>
</ul>
<div class="eq-block"><img src="{eq['srs_i']}" alt="SRS equation" /></div>

<h3>SHG: Second-Harmonic Generation</h3>
<ul>
  <li><strong>Variables:</strong> (ρ, S<sub>SHG</sub>, S<sub>2</sub>, S<sub>4</sub>) with ρ ∈ [0°, 180°), S<sub>2</sub> ∈ [0, 1], S<sub>4</sub> ∈ [−1, 1], S<sub>SHG</sub> ∈ [−1, 1].</li>
  <li><strong>Definition:</strong> Same I(<strong>x</strong>, α), S<sub>2</sub>, and S<sub>4</sub> definitions as SRS, plus:</li>
</ul>
<div class="eq-block eq-tall"><img src="{eq['sshg']}" alt="SSHG equation" /></div>

<h3>2PF: Two-Photon Fluorescence</h3>
<ul>
  <li><strong>Variables:</strong> (ρ, S<sub>2</sub>, S<sub>4</sub>), defined as in <strong>SRS</strong>.</li>
</ul>
<p style="font-size: 9.2pt; color: #4C566A;"><em>Reference:</em> P. Ferrand, P. Gasecka, A. Kress, X. Wang, F.Z. Bioud, J. Duboisset, S. Brasselet, <em>Ultimate use of two-photon fluorescence microscopy to map orientational behavior of fluorophores</em>, Biophys. J. 106, 2330–2339 (2014).</p>

<h3>4POLAR 2D &amp; 4POLAR 3D (beta)</h3>
<ul>
  <li><strong>4POLAR 2D:</strong> (ρ, ψ) with ρ ∈ [0°, 180°) and ψ ∈ [0°, 180°].</li>
  <li><strong>4POLAR 3D:</strong> (ρ, ψ, η) with ρ ∈ [0°, 180°), ψ ∈ [0°, 180°], and η ∈ [0°, 90°].</li>
</ul>

<a id="angles"></a>
<h2>13. Convention for Angle Origins</h2>
<p><strong>In-Plane Orientation (ρ):</strong> Calculated <strong>counter-clockwise</strong> within the field of view from the horizontal +X axis (X increases left-to-right, Y increases top-to-bottom).</p>
<div class="diagram-center">
  <img src="{angle_uri}" style="width: 270px;" alt="In-plane angle convention" />
</div>
<p><strong>Out-of-Plane Orientation (η, 4POLAR 3D):</strong> Defined relative to the imaging depth:</p>
<ul>
  <li><strong>0°:</strong> Transition dipole is <strong>perpendicular</strong> to the image plane.</li>
  <li><strong>90°:</strong> Transition dipole is <strong>parallel</strong> to the image plane.</li>
</ul>

<div class="page-break"></div>
<a id="registration"></a>
<h2>14. Image Registration (4POLAR) <span class="pill-new">UPGRADED in v3.0</span></h2>
<p>For <code>4POLAR 2D</code> and <code>4POLAR 3D</code>, image registration aligns the four sensor quadrants (0°, 45°, 90°, 135°) to sub-pixel accuracy using SIFT feature matching, RANSAC homographies, and optional Pearson/Manders optimization.</p>

<h3>Registration Workflow</h3>
<ul>
  <li><strong>Load Existing:</strong> Click <strong>Load</strong> to import a previously saved <code>*.pyreg</code> file.</li>
  <li><strong>Perform New:</strong> Ensure your <strong>Beads image</strong> (<code>*.tif</code>/<code>*.tiff</code>) and a <strong>Whitelight image</strong> are in the same folder. In v3.0.0, any <code>.tif</code>/<code>.tiff</code> file whose name contains <code>whitelight</code> in any capitalization is matched automatically (e.g., <code>Whitelight.tif</code>, <code>whitelight_cam1.tiff</code>, <code>2026_WhiteLight.TIF</code>).</li>
  <li><strong>Unified Registration Quality Window:</strong> Displays the 2×2 overlaid quadrants (<code>UL</code>, <code>UR</code>, <code>LL</code>, <code>LR</code>) inside an interactive canvas with <strong>Home / Back / Forward / Pan / Zoom / Save</strong> directly above the metrics (<strong>Min Manders</strong>, <strong>Min Pearson</strong>) and action buttons. Zooming or panning any quadrant updates all four simultaneously.</li>
  <li><strong>Actions:</strong>
    <ul>
      <li><strong>Validate / Save:</strong> Accept for the current session or save as a reusable <code>*.pyreg</code> file.</li>
      <li><strong>Optimize</strong> <span class="pill-new">NEW</span>: Runs a background two-stage optimizer (with progress bar &amp; Cancel) that sweeps <code>(contrastThreshold, sigma)</code> per quadrant and applies sub-pixel ECC + Powell homography refinement to maximize Manders and Pearson coefficients.</li>
      <li><strong>Change:</strong> Manually enter <code>contrastThreshold</code>, <code>sigma</code>, and optional homography refinement.</li>
    </ul>
  </li>
</ul>

<div class="callout callout-blue">
  <strong>Failure Diagnostics (v3.0.0):</strong> If registration fails—missing or unreadable whitelight image, dimension mismatch, fewer than 4 quadrant contours, empty bead quadrants, too few SIFT matches, or failed optimization—PyPOLAR opens a <strong>Registration Failed</strong> dialog listing the exact per-quadrant reason(s) and actionable suggestions.
</div>

<h3>Creating a Whitelight Mask Manually in Fiji/ImageJ</h3>
<div class="two-col" style="align-items: center;">
  <div style="flex: 2.3;">
    <ol>
      <li>Open your <strong>Beads</strong> image in Fiji and adjust <strong>Brightness/Contrast</strong> until all 4 quadrants are visible.</li>
      <li>Use the <strong>Oval</strong> tool (hold <code>Shift</code>) to circle the upper-left quadrant, right-click → <code>Create Mask</code>, and repeat for the other three quadrants.</li>
      <li>Invert the LUT (<code>Image → Lookup Tables → Invert LUT</code>) so circles are white on black, and save as <code>Whitelight.tif</code> in the beads folder.</li>
    </ol>
  </div>
  <div style="flex: 1; text-align: center;">
    <img src="{wl_mask_uri}" style="width: 118px; border: 1px solid #CCC;" alt="Whitelight mask example" />
    <div style="font-size: 8.5pt; color: #555; margin-top: 3px;">Example Fiji Whitelight mask</div>
  </div>
</div>

<a id="edge-detection"></a>
<h2>15. Edge Detection</h2>
<p>Click the <strong>Edge Detection</strong> icon on the <strong>Thresholding / Mask</strong> right rail to open the <strong>Edge Detection</strong> tab (highlighted in blue when selected; click the icon again or the close <code>×</code> button in the <strong>Analysis Layer</strong> header to deactivate). PyPOLAR applies Gaussian blur + Canny edge detection, filters contours by minimum length, smooths them with a Savitzky-Golay filter (<code>scipy.signal.savgol_filter</code>), and measures ρ relative to local boundary normals.</p>
<table>
  <tr><th>Parameter</th><th>Stage</th><th>Description</th></tr>
  <tr><td><strong>Low threshold</strong></td><td>Detection</td><td>Hysteresis thresholding lower bound (0–255): edges with intensity gradients below this value are discarded.</td></tr>
  <tr><td><strong>High threshold</strong></td><td>Detection</td><td>Hysteresis thresholding upper bound (0–255): edges with intensity gradients larger than this value are sure to be edges.</td></tr>
  <tr><td><strong>Length</strong></td><td>Filter</td><td>Minimum length (in pixels) for a contour.</td></tr>
  <tr><td><strong>Smoothing window</strong></td><td>Smoothing</td><td>Number of pixels in the Savitzky-Golay window used for smoothing contours (increase if edges look jagged).</td></tr>
  <tr><td><strong>Distance from contour</strong></td><td>Layer</td><td>Offset from the detected boundary (in pixels).</td></tr>
  <tr><td><strong>Layer width</strong></td><td>Layer</td><td>Thickness of the analyzed region (in pixels).</td></tr>
</table>

<a id="dark"></a>
<h2>16. Dark Signal Subtraction</h2>
<ul>
  <li><strong>Automatic Calculation (default):</strong> Tiles the first stack frame into <code>20 × 20 px</code> cells, finds the cell with lowest mean intensity, and averages it across all polarization angles to produce <strong>Calculated dark value</strong>.</li>
  <li><strong>Manual Override:</strong> In <strong>Advanced → Dark Signal</strong>, activate the toggle and enter your measured camera dark level (for <code>1PF</code>, use a dark value greater than <code>480</code> on the Institut Fresnel spinning-disk setup).</li>
</ul>
<div class="callout callout-warn">
  <strong>Caution:</strong> If your sample fills the entire field of view (e.g., tissue slices or dense monolayers), do <strong>not</strong> use automatic calculation—enter a manual dark value to avoid over-subtracting signal.
</div>

<a id="calibration"></a>
<h2>17. Disk Cone Calibration (1PF)</h2>
<p>Open from <strong>Advanced → Disk Cone / Calibration Data</strong> (wrench icon) to identify the disk cone with the lowest standard deviation of ψ on reference stacks (broad ρ, narrow ψ):</p>
<ol>
  <li>Select the <strong>Disk Folder</strong> (<code>Disk*.mat</code>) and <strong>Stack Folder</strong> (<code>.tif</code> stacks with identically named <code>.png</code> masks or <code>.pyroi</code>/<code>.roi</code>/<code>.zip</code> ROIs).</li>
  <li>Click <strong>Start</strong>. Calibration runs on a <strong>background thread</strong> with live progress and a <strong>Cancel</strong> button.</li>
  <li>Full ranked results are saved automatically to a timestamped <code>calibration_results_YYYYMMDD_HHMM.csv</code> file in the Stack Folder.</li>
  <li>Use the <strong>Lowest N</strong> spinner (default <code>20</code>), <strong>Plot</strong>, and <strong>Plot All</strong> to inspect Std(ψ), mean ρ/ψ, and ψ(ρ).</li>
</ol>

<a id="colorbars"></a>
<h2>18. Colorbars &amp; ImageJ LUTs</h2>
<table>
  <tr>
    <th>Parameter</th>
    <th>Default Colormap</th>
    <th>Colorblind-Friendly Colormap</th>
  </tr>
  <tr>
    <td><strong>ρ, ρ<sub>contour</sub>, ρ<sub>angle</sub></strong></td>
    <td><code>hsv</code><img class="cbar-img" src="{cmaps['hsv']}" /></td>
    <td><code>colorwheel</code> (colorcet)<img class="cbar-img" src="{cmaps['colorwheel']}" /></td>
  </tr>
  <tr>
    <td><strong>ψ, S<sub>2</sub>, S<sub>4</sub>, S<sub>SHG</sub></strong></td>
    <td><code>jet</code><img class="cbar-img" src="{cmaps['jet']}" /></td>
    <td><code>viridis</code><img class="cbar-img" src="{cmaps['viridis']}" /></td>
  </tr>
  <tr>
    <td><strong>η</strong></td>
    <td><code>plasma</code><img class="cbar-img" src="{cmaps['plasma']}" /></td>
    <td><code>plasma</code><img class="cbar-img" src="{cmaps['plasma']}" /></td>
  </tr>
</table>
<p><strong>In-App Colorbar Generator:</strong> Open <strong>Options → Tools → Colorbars</strong> (or <strong>Tools → Colorbars</strong>) to configure variable, layout (<code>vertical</code>, <code>horizontal</code>, <code>polar90</code>, <code>polar180</code>), physical bounds (ψ ∈ [0, 180], S<sub>2</sub> ∈ [0, 1], S<sub>4</sub>, S<sub>SHG</sub> ∈ [−1, 1]), ticks, interactive font size, and DPI with a compact embedded <strong>Live Preview</strong> (vertical bars display horizontally with horizontal labels to fit comfortably on small screens). Display the result in a new figure window or save directly with a transparent background (<code>.tif</code>, <code>.png</code>, <code>.pdf</code>, <code>.svg</code>). To apply PyPOLAR LUTs in ImageJ/Fiji, copy the LUT files to <code>Fiji.app/luts/</code> and select <code>Image → Lookup Tables</code> on exported <code>*_ImageJ.tif</code> files.</p>

<a id="cli"></a>
<h2>19. Analysis Parameters &amp; Headless CLI Batch Mode <span class="pill-new">NEW in v3.0</span></h2>
<h3>Analysis Parameters (<code>.json</code>)</h3>
<p>Save a complete experimental configuration (method, dark, binning, calibration, registration path, <code>Ilow</code>, edge detection, and export options) via <strong>File → Save Analysis Parameters (.json)...</strong> or <strong>Options → Tools → Save Parameters</strong>, and reload it anytime via <strong>Load Parameters</strong> (or drag and drop the <code>.json</code> file onto the window) for reproducible lab protocols.</p>

<h3>Headless Command-Line Batch Processing</h3>
<p>PyPOLAR's batch processing core is completely Qt-free, enabling scripted or server-side execution without opening a desktop window (including automatic thresholding via <code>--ilow auto:otsu</code>, <code>auto:triangle</code>, <code>auto:li</code>, or <code>auto:p75</code>–<code>auto:p95</code>):</p>
<pre><code># Batch-analyze a folder using saved parameters and Otsu auto-thresholding
pypolar --batch path/to/stacks/ --parameters 1pf_parameters.json \\
        --ilow auto:otsu --summary-csv summary.csv

# Generate a starter parameters JSON template
pypolar --dump-parameters template.json

# Explicit CLI options (2x2 binning, P90 threshold, external ROIs, CSV + Excel)
pypolar --batch stack1.tif stack2.tif --method 1PF --bin 2 2 --ilow auto:p90 \\
        --roi-folder rois/ --per-roi --csv --excel --summary-csv results.csv</code></pre>
<p>Available flags: <code>--batch</code>, <code>--parameters</code>, <code>--dump-parameters</code>, <code>--method</code>, <code>--ilow VALUE|auto:METHOD</code>, <code>--dark</code>, <code>--bin W H</code>, <code>--calibration</code>, <code>--registration</code>, <code>--polar-order</code>, <code>--roi-folder</code>, <code>--mask-folder</code>, <code>--per-roi</code>, <code>--csv</code>, <code>--mat</code>, <code>--excel</code>, <code>--gif</code>, <code>--summary-csv</code>, <code>--quiet</code>, <code>--version</code>.</p>

<a id="pypi"></a>
<h2>20. Install and Run PyPOLAR (Desktop Installers &amp; PyPI)</h2>

<h3>Desktop Installers (No Python Required)</h3>
<ul>
  <li><strong>macOS:</strong> Double-click <code>PyPOLAR-{__version__}-macOS-Silicon.dmg</code> (Apple Silicon) or <code>PyPOLAR-{__version__}-macOS-Intel.dmg</code> (Intel), accept the BSD 2-Clause License, drag <code>PyPOLAR.app</code> onto <strong>Applications</strong>, and eject <code>PyPOLAR_installer</code>. Document icons for <code>.pyroi</code>, <code>.pyreg</code>, and <code>.pyfig</code> are registered automatically via LaunchServices (<code>pyroi.icns</code>, <code>pyreg.icns</code>, <code>pyfig.icns</code>).</li>
  <li><strong>Windows:</strong> Run <code>PyPOLAR-{__version__}-Windows-Setup.exe</code> (accepts the license, installs shortcuts, and associates <code>.pyroi</code>, <code>.pyreg</code>, and <code>.pyfig</code> with <code>pyroi.ico</code>, <code>pyreg.ico</code>, and <code>pyfig.ico</code>), or extract <code>PyPOLAR-{__version__}-Windows.zip</code> and launch <code>PyPOLAR\\PyPOLAR.exe</code>.</li>
  <li><strong>Linux (AppImage — universal, no sudo):</strong>
    <code>chmod +x PyPOLAR-{__version__}-Linux-x86_64.AppImage &amp;&amp; ./PyPOLAR-{__version__}-Linux-x86_64.AppImage</code>
  </li>
  <li><strong>Linux (<code>.deb</code> — Ubuntu / Debian / Mint):</strong>
    <code>sudo apt install ./PyPOLAR-{__version__}-Linux-amd64.deb &amp;&amp; pypolar</code>
  </li>
</ul>

<h3>Install via PyPI (<code>Polarimetry</code>, Python 3.9+)</h3>
<p>Requires <strong>Python 3.9 or newer</strong> and <code>pip</code> (verify with <code>python3 --version</code> and <code>python3 -m pip --version</code>). The PyPI distribution name is <strong><code>Polarimetry</code></strong>.</p>
<pre><code># 1. Create a virtual environment (once)
python3 -m venv pypolar_env

# 2. Activate the environment (macOS / Linux)
source pypolar_env/bin/activate
# Windows Command Prompt: pypolar_env\\Scripts\\activate
# Windows PowerShell:     pypolar_env\\Scripts\\Activate.ps1

# 3. Install or upgrade PyPOLAR from PyPI
python3 -m pip install --upgrade Polarimetry

# Optional: install a specific version
python3 -m pip install Polarimetry==3.0.0

# 4. Launch PyPOLAR (GUI) or pass --batch for headless CLI
pypolar</code></pre>

<a id="build-installers"></a>
<h2>21. Building Standalone Desktop Installers (macOS, Windows, Linux)</h2>
<p>PyInstaller compiles native executables for the host OS. Run the matching commands below from the <code>pypolar3/</code> directory on each target OS—or use <code>.github/workflows/release-installers.yml</code> on GitHub Actions to build and attach all three OS installers automatically on every GitHub Release.</p>
<div class="callout"><strong>Virtual environment names:</strong> <code>pypolar_env</code> (for standalone PyPI installation) and <code>.venv</code> (used below inside a cloned source folder) are both standard Python <code>venv</code> environments—only the folder name differs. <code>.venv</code> is the conventional hidden folder name inside a repository and is already listed in <code>.gitignore</code>.</div>

<h3>macOS (<code>.app</code> &amp; <code>.dmg</code>)</h3>
<pre><code>python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"
python installer/build_app.py --check
python installer/build_app.py --dmg         # builds PyPOLAR.app + PyPOLAR-{__version__}-macOS-Silicon.dmg (or -Intel.dmg)
# python installer/build_app.py --dmg-only  # repackage .dmg from existing dist/PyPOLAR.app</code></pre>

<h3>Windows (<code>.exe</code>, <code>.zip</code>, &amp; <code>Setup.exe</code>)</h3>
<pre><code>python -m venv .venv
.venv\\Scripts\\Activate.ps1
pip install -e ".[build]"
python installer\\build_app.py --check
python installer\\build_app.py --zip         # builds dist\\PyPOLAR\\PyPOLAR.exe + .zip

# Optional: compile native Setup.exe with Inno Setup 6
&amp; "C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe" installer\\windows_installer.iss</code></pre>

<h3>Linux (<code>.deb</code>, <code>.AppImage</code>, &amp; <code>.zip</code>)</h3>
<pre><code># Install Qt6 / OpenCV runtime libraries (Ubuntu / Debian)
sudo apt-get update
sudo apt-get install -y python3-venv libgl1 libegl1 libxkbcommon0 libdbus-1-3 libxcb-cursor0

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[build]"
python installer/build_app.py --check
python installer/build_app.py --deb --appimage   # builds .deb + .AppImage (needs appimagetool)</code></pre>

<a id="venv"></a>
<h2>22. Python Virtual Environment Primer (Windows, macOS, Linux)</h2>
<ol>
  <li><strong>Create a virtual environment</strong> (Python 3.9+):
    <ul>
      <li><strong>Windows:</strong> <code>python -m venv pypolar_env</code></li>
      <li><strong>macOS / Linux:</strong> <code>python3 -m venv pypolar_env</code></li>
    </ul>
  </li>
  <li><strong>Activate it:</strong>
    <ul>
      <li><strong>Windows (Command Prompt):</strong> <code>pypolar_env\\Scripts\\activate</code></li>
      <li><strong>Windows (PowerShell):</strong> <code>pypolar_env\\Scripts\\Activate.ps1</code> <em>(if blocked by execution policy, first run <code>Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass</code>)</em></li>
      <li><strong>macOS / Linux:</strong> <code>source pypolar_env/bin/activate</code></li>
    </ul>
  </li>
  <li><strong>Install &amp; use packages:</strong> Run <code>pip install Polarimetry</code> while <code>(pypolar_env)</code> is shown in your shell prompt.</li>
  <li><strong>Deactivate:</strong> Run <code>deactivate</code> when finished.</li>
  <li><strong>Optional tips:</strong> Inspect packages with <code>pip list</code>, freeze with <code>pip freeze &gt; requirements.txt</code>, recreate with <code>pip install -r requirements.txt</code>, and add your environment folder (<code>pypolar_env/</code> or <code>.venv/</code>) to <code>.gitignore</code>. Any folder name works.</li>
</ol>

<div class="back-top"><a href="#top">Back to Top ↑</a></div>
</body>
</html>
"""


def build_pdf(output_pdf: Path = OUTPUT_PDF) -> Path:
    from PySide6.QtCore import QEventLoop, QMarginsF, QTimer, QUrl
    from PySide6.QtGui import QPageLayout, QPageSize
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWidgets import QApplication

    html = _build_html()
    output_pdf = Path(output_pdf)
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    _qt_app = QApplication.instance() or QApplication(sys.argv)
    _ = _qt_app
    page = QWebEnginePage()
    loop = QEventLoop()
    result_ok = {"ok": False}

    def _on_pdf_done(_path: str, success: bool) -> None:
        result_ok["ok"] = success
        loop.quit()

    def _on_load_finished(ok: bool) -> None:
        if not ok:
            loop.quit()
            return
        layout = QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(14, 14, 14, 14),
            QPageLayout.Unit.Millimeter,
        )
        page.printToPdf(str(output_pdf), layout)

    page.loadFinished.connect(_on_load_finished)
    page.pdfPrintingFinished.connect(_on_pdf_done)

    # Safety timeout
    QTimer.singleShot(30000, loop.quit)
    page.setHtml(html, QUrl.fromLocalFile(str(ROOT_DIR) + "/"))
    loop.exec()

    if not result_ok["ok"] or not output_pdf.exists():
        raise RuntimeError(f"Failed to generate PDF at {output_pdf}")
    return output_pdf


if __name__ == "__main__":
    out = build_pdf()
    print(f"Generated {out} ({out.stat().st_size / 1024:.1f} KB)")
