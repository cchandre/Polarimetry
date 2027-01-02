"""Build helper for creating standalone PyPOLAR macOS (.app/.dmg), Windows (.exe), or Linux bundles."""

from __future__ import annotations

import argparse
import io
import math
import os
import platform
import plistlib
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT_DIR / "pypolar"
SPEC_FILE = ROOT_DIR / "installer" / "pypolar.spec"
DIST_DIR = ROOT_DIR / "dist"
LICENSE_FILE = ROOT_DIR / "LICENSE"

REQUIRED_ASSET_DIRS = (
    ("icons", "*.png"),
    ("fonts", "*.ttf"),
    ("diskcones", "*.mat"),
    ("calibration", "*.txt"),
)
DOC_ICON_STEMS: Tuple[str, ...] = ("pyroi", "pyreg", "pyfig")

DMG_VOLUME_NAME = "PyPOLAR_installer"
DMG_WINDOW_SIZE: Tuple[int, int] = (640, 400)
DMG_TITLEBAR_HEIGHT = 28
DMG_ICON_SIZE = 96
DMG_APP_POS: Tuple[int, int] = (175, 190)
DMG_APPS_POS: Tuple[int, int] = (465, 190)
DMG_INSTRUCTIONS: Tuple[str, str] = (
    "Drag PyPOLAR to Applications",
    "Eject PyPOLAR_installer",
)


def validate_assets(
    pkg_dir: Path = PKG_DIR, *, all_platforms: bool = False
) -> List[str]:
    """Return a list of missing asset warnings/errors prior to PyInstaller bundling."""
    problems: List[str] = []
    for folder_name, pattern in REQUIRED_ASSET_DIRS:
        folder = pkg_dir / folder_name
        if not folder.is_dir():
            problems.append(f"Missing asset directory: {folder}")
        elif not any(folder.glob(pattern)):
            problems.append(f"No '{pattern}' files found in {folder}")

    if all_platforms or sys.platform == "darwin":
        if not (pkg_dir / "main_icon.icns").exists():
            problems.append(f"Missing macOS icon: {pkg_dir / 'main_icon.icns'}")
        for stem in DOC_ICON_STEMS:
            doc_icns = pkg_dir / "icons" / f"{stem}.icns"
            if not doc_icns.exists():
                problems.append(f"Missing macOS document icon: {doc_icns}")
    if all_platforms or sys.platform.startswith("win"):
        if not (pkg_dir / "main_icon.ico").exists():
            problems.append(f"Missing Windows icon: {pkg_dir / 'main_icon.ico'}")
        for stem in DOC_ICON_STEMS:
            doc_ico = pkg_dir / "icons" / f"{stem}.ico"
            if not doc_ico.exists():
                problems.append(f"Missing Windows document icon: {doc_ico}")
    return problems


def install_macos_document_icons(
    app_path: Path, pkg_dir: Path = PKG_DIR
) -> List[Path]:
    """Ensure ``pyroi.icns``, ``pyreg.icns``, and ``pyfig.icns`` exist in ``Contents/Resources``."""
    resources_dir = Path(app_path) / "Contents" / "Resources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    installed: List[Path] = []
    for stem in DOC_ICON_STEMS:
        src = Path(pkg_dir) / "icons" / f"{stem}.icns"
        if not src.exists():
            continue
        dst = resources_dir / f"{stem}.icns"
        if dst.is_symlink() or dst.exists():
            dst.unlink()
        shutil.copyfile(src, dst)
        installed.append(dst)
    return installed


def _load_dmg_font(pkg_dir: Path, filename: str, size: int):
    from PIL import ImageFont

    font_path = pkg_dir / "fonts" / filename
    if font_path.exists():
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except OSError:
            pass
    for fallback in (
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(fallback).exists():
            try:
                return ImageFont.truetype(fallback, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def generate_dmg_background(
    output_path: Path,
    version: str = "",
    pkg_dir: Path = PKG_DIR,
    size: Tuple[int, int] = DMG_WINDOW_SIZE,
) -> Path:
    """Render a dark-themed macOS DMG background with faint PyPOLAR logo, arrow, and instructions."""
    from PIL import Image, ImageDraw

    w, h = size
    # Render at 2x resolution and downsample with LANCZOS for crisp antialiased shapes & text
    scale = 2
    cw, ch = w * scale, h * scale

    # Subtle vertical dark charcoal gradient matching PyPOLAR's UI theme
    bg = Image.new("RGBA", (cw, ch), (21, 24, 28, 255))
    draw = ImageDraw.Draw(bg)
    top_rgb = (27, 31, 38)
    bot_rgb = (17, 20, 24)
    for y in range(ch):
        t = y / max(1, ch - 1)
        r = int(round(top_rgb[0] * (1.0 - t) + bot_rgb[0] * t))
        g = int(round(top_rgb[1] * (1.0 - t) + bot_rgb[1] * t))
        b = int(round(top_rgb[2] * (1.0 - t) + bot_rgb[2] * t))
        draw.line([(0, y), (cw, y)], fill=(r, g, b, 255))

    # Fainted centered PyPOLAR watermark logo (tinted light so it reads cleanly on dark bg)
    logo_path = pkg_dir / "icons" / "blur_circular-512.png"
    if logo_path.exists():
        logo = Image.open(logo_path).convert("RGBA")
        logo_dim = int(min(cw, ch) * 0.72)
        logo = logo.resize((logo_dim, logo_dim), Image.Resampling.LANCZOS)
        a_ch = logo.getchannel("A")
        faint_alpha = a_ch.point(lambda p: int(p * 0.085))
        tinted = Image.new("RGBA", (logo_dim, logo_dim), (225, 232, 244, 0))
        tinted.putalpha(faint_alpha)
        lx = (cw - logo_dim) // 2
        ly = (ch - logo_dim) // 2
        bg.alpha_composite(tinted, (lx, ly))

    overlay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Light off-white drop-zone cards behind PyPOLAR.app and Applications icons so
    # macOS Finder's forced black icon labels remain high-contrast on the dark DMG.
    card_half_w = 72 * scale
    card_half_h = 72 * scale
    for cx_pt, cy_pt in (DMG_APP_POS, DMG_APPS_POS):
        cx, cy = cx_pt * scale, cy_pt * scale
        rect = [
            cx - card_half_w,
            cy - card_half_h + 6 * scale,
            cx + card_half_w,
            cy + card_half_h + 14 * scale,
        ]
        # Soft drop shadow under each light card
        shadow_rect = [
            rect[0],
            rect[1] + 4 * scale,
            rect[2],
            rect[3] + 5 * scale,
        ]
        od.rounded_rectangle(
            shadow_rect,
            radius=18 * scale,
            fill=(0, 0, 0, 85),
        )
        od.rounded_rectangle(
            rect,
            radius=18 * scale,
            fill=(242, 244, 248, 245),
            outline=(212, 218, 228, 255),
            width=2,
        )

    # Crisp warm-orange directional arrow between the two icon slots
    ay = DMG_APP_POS[1] * scale + 10 * scale
    x_start = (DMG_APP_POS[0] + 92) * scale
    x_end = (DMG_APPS_POS[0] - 92) * scale
    head_len = 22 * scale
    head_half_h = 16 * scale
    shaft_half_h = 5 * scale
    arrow_color = (255, 127, 79, 235)  # PyPOLAR accent orange (#FF7F4F)

    od.rounded_rectangle(
        [x_start, ay - shaft_half_h, x_end - head_len + 4 * scale, ay + shaft_half_h],
        radius=shaft_half_h,
        fill=arrow_color,
    )
    od.polygon(
        [
            (x_end, ay),
            (x_end - head_len, ay - head_half_h),
            (x_end - head_len + 5 * scale, ay),
            (x_end - head_len, ay + head_half_h),
        ],
        fill=arrow_color,
    )

    # Header title ("PyPOLAR" + optional version badge)
    title_font = _load_dmg_font(pkg_dir, "Nunito-Bold.ttf", 24 * scale)
    ver_font = _load_dmg_font(pkg_dir, "Nunito-Medium.ttf", 13 * scale)
    title_text = "PyPOLAR"
    tb = od.textbbox((0, 0), title_text, font=title_font)
    tw = tb[2] - tb[0]
    if version:
        ver_text = f"v{version}"
        vb = od.textbbox((0, 0), ver_text, font=ver_font)
        vw = vb[2] - vb[0]
        gap = 10 * scale
        pad_x = 8 * scale
        badge_w = vw + 2 * pad_x
        total_w = tw + gap + badge_w
        tx = (cw - total_w) // 2
        ty = 26 * scale
        od.text((tx, ty), title_text, font=title_font, fill=(241, 244, 248, 255))
        bx = tx + tw + gap
        by = ty + 7 * scale
        badge_h = 22 * scale
        od.rounded_rectangle(
            [bx, by, bx + badge_w, by + badge_h],
            radius=11 * scale,
            fill=(255, 127, 79, 45),
            outline=(255, 127, 79, 190),
            width=2,
        )
        vh = vb[3] - vb[1]
        vy = by + (badge_h - vh) // 2 - vb[1]
        od.text(
            (bx + pad_x - vb[0], vy),
            ver_text,
            font=ver_font,
            fill=(255, 148, 108, 255),
        )
    else:
        od.text(
            ((cw - tw) // 2, 26 * scale),
            title_text,
            font=title_font,
            fill=(241, 244, 248, 255),
        )

    # Bottom instruction pill + two-line instructions
    inst_font = _load_dmg_font(pkg_dir, "Nunito-Bold.ttf", 15 * scale)
    line1, line2 = DMG_INSTRUCTIONS
    b1 = od.textbbox((0, 0), line1, font=inst_font)
    b2 = od.textbbox((0, 0), line2, font=inst_font)
    w1, h1 = b1[2] - b1[0], b1[3] - b1[1]
    w2, h2 = b2[2] - b2[0], b2[3] - b2[1]

    pill_w = max(w1, w2) + 56 * scale
    pill_h = h1 + h2 + 30 * scale
    pill_x0 = (cw - pill_w) // 2
    pill_y0 = ch - pill_h - 22 * scale
    od.rounded_rectangle(
        [pill_x0, pill_y0, pill_x0 + pill_w, pill_y0 + pill_h],
        radius=12 * scale,
        fill=(28, 32, 39, 210),
        outline=(58, 65, 78, 200),
        width=2,
    )
    od.text(
        ((cw - w1) // 2, pill_y0 + 10 * scale),
        line1,
        font=inst_font,
        fill=(241, 244, 248, 255),
    )
    od.text(
        ((cw - w2) // 2, pill_y0 + 18 * scale + h1),
        line2,
        font=inst_font,
        fill=(241, 244, 248, 255),
    )

    # Subtle outer frame accent
    od.rectangle([0, 0, cw - 1, ch - 1], outline=(48, 54, 66, 255), width=2)

    final_img = Image.alpha_composite(bg, overlay).convert("RGB")
    final_img = final_img.resize((w, h), Image.Resampling.LANCZOS)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(output_path, format="PNG", dpi=(72, 72))
    return output_path


def generate_dmg_volume_icon(
    output_icns: Path,
    pkg_dir: Path = PKG_DIR,
    *,
    preview_png: Optional[Path] = None,
) -> Path:
    """Render a macOS installer disk icon featuring the PyPOLAR logo and save as ``.icns``."""
    from PIL import Image, ImageDraw

    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Soft drop shadow under the disk
    draw.rounded_rectangle(
        [48, 392, 464, 464],
        radius=30,
        fill=(0, 0, 0, 75),
    )

    # Lower metallic drive base (front bevel edge)
    draw.rounded_rectangle(
        [44, 344, 468, 446],
        radius=34,
        fill=(142, 149, 160, 255),
        outline=(98, 105, 118, 255),
        width=3,
    )
    # Front dark slot / LED bar on the drive face
    draw.rounded_rectangle(
        [84, 398, 212, 412],
        radius=7,
        fill=(72, 78, 90, 220),
    )
    draw.ellipse([416, 394, 434, 412], fill=(255, 127, 79, 255))

    # Upper brushed-silver disk top face (subtle vertical metallic gradient)
    top_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    td = ImageDraw.Draw(top_layer)
    top_y0, top_y1 = 56, 392
    for y in range(top_y0, top_y1 + 1):
        t = (y - top_y0) / max(1, top_y1 - top_y0)
        v = int(round(244 * (1.0 - t) + 206 * t))
        td.line([(44, y), (468, y)], fill=(v, v + 2, min(255, v + 5), 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [44, top_y0, 468, top_y1], radius=46, fill=255
    )
    img.paste(top_layer, (0, 0), mask)
    draw.rounded_rectangle(
        [44, top_y0, 468, top_y1],
        radius=46,
        outline=(255, 255, 255, 210),
        width=4,
    )

    # Embed the real PyPOLAR app badge centered on the top face of the disk
    badge_size = 268
    badge: Optional[Image.Image] = None
    icns_src = pkg_dir / "main_icon.icns"
    if icns_src.exists():
        try:
            with Image.open(icns_src) as src_im:
                badge = src_im.convert("RGBA")
        except Exception:
            badge = None
    if badge is None:
        png_src = pkg_dir / "icons" / "blur_circular-512.png"
        if png_src.exists():
            with Image.open(png_src) as src_im:
                badge = src_im.convert("RGBA")

    if badge is not None:
        badge = badge.resize((badge_size, badge_size), Image.Resampling.LANCZOS)
        bx = (size - badge_size) // 2
        by = (top_y0 + top_y1 - badge_size) // 2
        img.alpha_composite(badge, (bx, by))

    if preview_png is not None:
        preview_png = Path(preview_png)
        preview_png.parent.mkdir(parents=True, exist_ok=True)
        img.save(preview_png, format="PNG")

    output_icns = Path(output_icns)
    output_icns.parent.mkdir(parents=True, exist_ok=True)

    # Prefer Apple's native iconutil on macOS so all 10 standard iconset sizes
    # (16x16 through 512x512@2x) and TOC headers match Finder's strict validation.
    iconutil_bin = shutil.which("iconutil")
    if iconutil_bin and sys.platform == "darwin":
        with tempfile.TemporaryDirectory(prefix="pypolar_iconset_") as tmp_dir:
            iconset = Path(tmp_dir) / "VolumeIcon.iconset"
            iconset.mkdir()
            specs = (
                ("icon_16x16.png", 16),
                ("icon_16x16@2x.png", 32),
                ("icon_32x32.png", 32),
                ("icon_32x32@2x.png", 64),
                ("icon_128x128.png", 128),
                ("icon_128x128@2x.png", 256),
                ("icon_256x256.png", 256),
                ("icon_256x256@2x.png", 512),
                ("icon_512x512.png", 512),
                ("icon_512x512@2x.png", 1024),
            )
            for fname, px in specs:
                img.resize((px, px), Image.Resampling.LANCZOS).save(
                    iconset / fname, format="PNG"
                )
            res = subprocess.run(
                [iconutil_bin, "-c", "icns", "-o", str(output_icns), str(iconset)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0 and output_icns.exists():
                return output_icns

    try:
        img.save(
            output_icns,
            format="ICNS",
            append_images=[
                img.resize((s, s), Image.Resampling.LANCZOS)
                for s in (256, 128, 64, 32, 16)
            ],
        )
    except Exception:
        fallback_icns = pkg_dir / "main_icon.icns"
        if fallback_icns.exists():
            shutil.copyfile(fallback_icns, output_icns)
        else:
            raise
    return output_icns


def set_custom_volume_icon(mount_point: Path, icns_path: Path) -> None:
    """Install ``.VolumeIcon.icns`` and set the macOS ``kHasCustomIcon`` Finder flag."""
    mount_point = Path(mount_point)
    vol_icon = mount_point / ".VolumeIcon.icns"
    shutil.copyfile(icns_path, vol_icon)

    # Set kHasCustomIcon (0x0400 at bytes 8..9 of com.apple.FinderInfo) via built-in xattr
    xattr_bin = shutil.which("xattr")
    if xattr_bin:
        info = bytearray(32)
        existing = subprocess.run(
            [xattr_bin, "-px", "com.apple.FinderInfo", str(mount_point)],
            capture_output=True,
            text=True,
            check=False,
        )
        if existing.returncode == 0:
            raw_hex = "".join(existing.stdout.split())
            try:
                parsed = bytes.fromhex(raw_hex)
                if len(parsed) == 32:
                    info[:] = parsed
            except ValueError:
                pass
        info[8] |= 0x04  # kHasCustomIcon
        subprocess.run(
            [xattr_bin, "-wx", "com.apple.FinderInfo", info.hex(), str(mount_point)],
            capture_output=True,
            text=True,
            check=False,
        )


def set_custom_file_icon(target_path: Path, icns_path: Path) -> bool:
    """Attach a custom macOS Finder icon to a file (such as a ``.dmg``) via AppKit."""
    if sys.platform != "darwin":
        return False
    osascript_bin = shutil.which("osascript")
    if not osascript_bin:
        return False
    icns_str = str(Path(icns_path).resolve()).replace("\\", "\\\\").replace('"', '\\"')
    target_str = str(Path(target_path).resolve()).replace("\\", "\\\\").replace('"', '\\"')
    jxa = (
        'ObjC.import("AppKit");'
        'var ws = $.NSWorkspace.sharedWorkspace;'
        f'var img = $.NSImage.alloc.initWithContentsOfFile("{icns_str}");'
        f'var ok = img.isValid ? ws.setIconForFileOptions(img, "{target_str}", 0) : false;'
        'ok ? "ok" : "fail";'
    )
    res = subprocess.run(
        [osascript_bin, "-l", "JavaScript", "-e", jxa],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0 and "ok" in res.stdout


def build_finder_applescript(
    volume_name: str = DMG_VOLUME_NAME,
    app_name: str = "PyPOLAR.app",
    window_size: Tuple[int, int] = DMG_WINDOW_SIZE,
    app_pos: Tuple[int, int] = DMG_APP_POS,
    apps_pos: Tuple[int, int] = DMG_APPS_POS,
    icon_size: int = DMG_ICON_SIZE,
) -> str:
    """Return AppleScript configuring the macOS Finder window for the mounted DMG."""
    win_x, win_y = 160, 140
    win_right = win_x + window_size[0]
    win_bottom = win_y + window_size[1] + DMG_TITLEBAR_HEIGHT
    return f'''
tell application "Finder"
    tell disk "{volume_name}"
        open
        set current view of container window to icon view
        set toolbar visible of container window to false
        set statusbar visible of container window to false
        set the bounds of container window to {{{win_x}, {win_y}, {win_right}, {win_bottom}}}
        set viewOptions to the icon view options of container window
        set arrangement of viewOptions to not arranged
        set icon size of viewOptions to {icon_size}
        set background picture of viewOptions to file ".background:background.png"
        set position of item "{app_name}" of container window to {{{app_pos[0]}, {app_pos[1]}}}
        set position of item "Applications" of container window to {{{apps_pos[0]}, {apps_pos[1]}}}
        close
        open
        update without registering applications
        delay 2
        close
    end tell
end tell
'''.strip()


def stage_macos_dmg_dir(
    app_path: Path,
    staging_dir: Path,
    *,
    version: str = "",
    pkg_dir: Path = PKG_DIR,
) -> Path:
    """Populate ``staging_dir`` with ``PyPOLAR.app``, ``Applications`` symlink, and DMG background."""
    app_path = Path(app_path)
    staging_dir = Path(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    staged_app = staging_dir / app_path.name
    if staged_app.exists():
        shutil.rmtree(staged_app)
    shutil.copytree(app_path, staged_app, symlinks=True)
    install_macos_document_icons(staged_app, pkg_dir=pkg_dir)

    apps_link = staging_dir / "Applications"
    if apps_link.exists() or apps_link.is_symlink():
        apps_link.unlink()
    os.symlink("/Applications", apps_link)

    generate_dmg_background(
        staging_dir / ".background" / "background.png",
        version=version,
        pkg_dir=pkg_dir,
    )
    generate_dmg_volume_icon(
        staging_dir / ".VolumeIcon.icns",
        pkg_dir=pkg_dir,
    )
    # Prevent macOS Spotlight (mds_stores) from locking the temporary DMG mount
    (staging_dir / ".metadata_never_index").write_text("", encoding="utf-8")
    return staging_dir


def _supports_diskutil_image() -> bool:
    """Return True if ``diskutil image`` (macOS 26+) is available on this host."""
    if sys.platform != "darwin":
        return False
    try:
        res = subprocess.run(
            ["diskutil", "image"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return False
    combined = f"{res.stdout or ''}\n{res.stderr or ''}"
    return (
        "diskutil image" in combined
        and "did not recognize verb" not in combined
        and "Unable to run" not in combined
    )


def _estimate_dmg_size_mib(staging_dir: Path) -> int:
    """Estimate a safe writable DMG size in MiB without following symlinks."""
    total_bytes = 0
    for root, dirs, files in os.walk(staging_dir, followlinks=False):
        root_path = Path(root)
        for name in files:
            try:
                total_bytes += (root_path / name).lstat().st_size
            except OSError:
                pass
        for name in dirs:
            p = root_path / name
            if p.is_symlink():
                try:
                    total_bytes += p.lstat().st_size
                except OSError:
                    pass
    data_mib = total_bytes / (1024 * 1024)
    return max(64, int(math.ceil(data_mib * 1.35)) + 48)


def _copy_staged_contents_to_volume(staging_dir: Path, mount_point: Path) -> None:
    """Copy staged DMG contents onto a freshly mounted writable volume."""
    for item in staging_dir.iterdir():
        # .VolumeIcon.icns is installed AFTER Finder styling so Finder cannot strip it.
        if item.name == ".VolumeIcon.icns":
            continue
        dest = mount_point / item.name
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.is_dir():
            shutil.rmtree(dest)

        if item.is_symlink():
            os.symlink(os.readlink(item), dest)
        elif item.is_dir():
            shutil.copytree(item, dest, symlinks=True)
        else:
            shutil.copy2(item, dest)


def _parse_attach_output(stdout: str) -> Tuple[str, Path]:
    """Parse ``diskutil image attach`` or ``hdiutil attach`` output into ``(device, mount_point)``."""
    root_device: Optional[str] = None
    mount_device: Optional[str] = None
    mount_point: Optional[Path] = None

    for line in stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if root_device is None:
            dev_match = re.match(r"^(/dev/disk\d+)(?:\s|$)", stripped)
            if dev_match:
                root_device = dev_match.group(1)
        if "/Volumes/" in line and "\t" in line:
            parts = line.split("\t")
            if len(parts) >= 2 and parts[-1].strip().startswith("/Volumes/"):
                mount_device = parts[0].strip()
                mount_point = Path(parts[-1].strip())
                break

    if not mount_point:
        match = re.search(r"(/dev/disk\d+\S*).*?(/Volumes/.+)", stdout)
        if match:
            mount_device = match.group(1).strip()
            mount_point = Path(match.group(2).strip())

    device = root_device or mount_device
    if not device or not mount_point:
        raise RuntimeError(f"Could not parse disk image attach output:\n{stdout}")
    return device, mount_point


def _attach_dmg(dmg_path: Path, *, use_diskutil: Optional[bool] = None) -> Tuple[str, Path]:
    """Attach a read-write DMG and return ``(device_path, mount_point)``."""
    if use_diskutil is None:
        use_diskutil = _supports_diskutil_image()
    cmd = (
        ["diskutil", "image", "attach", str(dmg_path)]
        if use_diskutil
        else [
            "hdiutil",
            "attach",
            "-readwrite",
            "-noverify",
            "-noautoopen",
            str(dmg_path),
        ]
    )
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
    )
    return _parse_attach_output(proc.stdout)


def _detach_dmg(device: str, mount_point: Path) -> None:
    """Reliably flush and eject a mounted macOS DMG, retrying if Finder/Spotlight is busy."""
    subprocess.run(["sync"], check=False)
    for attempt in range(5):
        if not mount_point.exists():
            # Ensure the backing disk device is also ejected if already unmounted.
            subprocess.run(
                ["diskutil", "eject", device],
                capture_output=True,
                text=True,
                check=False,
            )
            return
        res = subprocess.run(
            ["diskutil", "eject", device],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and not mount_point.exists():
            return
        res_vol = subprocess.run(
            ["diskutil", "eject", str(mount_point)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res_vol.returncode == 0 and not mount_point.exists():
            return
        time.sleep(1.0 + attempt)

    # Final forced unmount + eject if Spotlight or Finder still holds a handle
    if mount_point.exists():
        subprocess.run(
            ["diskutil", "unmount", "force", str(mount_point)],
            capture_output=True,
            text=True,
            check=False,
        )
    subprocess.run(
        ["diskutil", "eject", device],
        capture_output=True,
        text=True,
        check=False,
    )
    time.sleep(1.0)


_MACHO_MAGICS = frozenset(
    {
        b"\xfe\xed\xfa\xce",  # MH_MAGIC
        b"\xce\xfa\xed\xfe",  # MH_CIGAM
        b"\xfe\xed\xfa\xcf",  # MH_MAGIC_64
        b"\xcf\xfa\xed\xfe",  # MH_CIGAM_64
        b"\xca\xfe\xba\xbe",  # FAT_MAGIC
        b"\xbe\xba\xfe\xca",  # FAT_CIGAM
        b"\xca\xfe\xba\xbf",  # FAT_MAGIC_64
        b"\xbf\xba\xfe\xca",  # FAT_CIGAM_64
    }
)


def _parse_macos_version_tuple(version_str: str) -> Tuple[int, ...]:
    """Parse a dotted macOS version string like ``'12.0'`` or ``'13.3.1'`` into ints."""
    parts = [int(p) for p in re.findall(r"\d+", str(version_str or ""))]
    if not parts:
        raise ValueError(f"Invalid macOS version: {version_str!r}")
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts)


def _is_macho_file(path: Path) -> bool:
    """Return True if ``path`` begins with a Mach-O or universal binary magic header."""
    try:
        with path.open("rb") as fh:
            return fh.read(4) in _MACHO_MAGICS
    except OSError:
        return False


def _parse_otool_min_macos_version(otool_output: str) -> Optional[Tuple[int, ...]]:
    """Extract the highest macOS ``minos`` / ``LC_VERSION_MIN_MACOSX`` version from ``otool -l``."""
    found: List[Tuple[int, ...]] = []
    in_build_ver = False
    in_min_macosx = False
    for raw_line in otool_output.splitlines():
        line = raw_line.strip()
        if line.startswith("cmd "):
            in_build_ver = "LC_BUILD_VERSION" in line
            in_min_macosx = "LC_VERSION_MIN_MACOSX" in line
            continue
        if in_build_ver and line.startswith("minos "):
            try:
                found.append(_parse_macos_version_tuple(line.split()[1]))
            except (IndexError, ValueError):
                pass
        elif in_min_macosx and line.startswith("version "):
            try:
                found.append(_parse_macos_version_tuple(line.split()[1]))
            except (IndexError, ValueError):
                pass
    return max(found) if found else None


def verify_macos_bundle_compat(
    bundle_path: Path,
    max_macos_version: str = "12.0",
    *,
    arch: Optional[str] = None,
) -> List[str]:
    """Verify every Mach-O binary in ``bundle_path`` targets ``<= max_macos_version``.

    Checks ``otool -l`` minimum deployment target (``minos`` / ``LC_VERSION_MIN_MACOSX``)
    and, when targeting macOS < 13.3, also verifies that no binary imports Accelerate
    ``$NEWLAPACK`` / ``$ILP64`` symbols absent on macOS 12 Monterey.
    """
    bundle_path = Path(bundle_path)
    max_ver = _parse_macos_version_tuple(max_macos_version)
    check_newlapack = max_ver < (13, 3)
    target_arch = arch
    if target_arch is None:
        host_m = platform.machine().strip().lower()
        target_arch = "arm64" if host_m in ("arm64", "aarch64") else "x86_64"

    otool_bin = shutil.which("otool")
    nm_bin = shutil.which("nm")
    if not otool_bin:
        return ["otool not found on PATH; cannot verify macOS minimum deployment target."]

    violations: List[str] = []
    for path in sorted(bundle_path.rglob("*")):
        if not path.is_file() or path.is_symlink() or not _is_macho_file(path):
            continue
        rel = path.relative_to(bundle_path).as_posix()

        res = subprocess.run(
            [otool_bin, "-arch", target_arch, "-l", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 or not res.stdout.strip():
            res = subprocess.run(
                [otool_bin, "-l", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
        minos = _parse_otool_min_macos_version(res.stdout)
        if minos is not None and minos > max_ver:
            minos_str = ".".join(str(x) for x in minos)
            violations.append(
                f"{rel}: requires macOS {minos_str} (max allowed {max_macos_version})"
            )

        if check_newlapack and nm_bin:
            nm_res = subprocess.run(
                [nm_bin, "-u", "-arch", target_arch, str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if nm_res.returncode != 0:
                nm_res = subprocess.run(
                    [nm_bin, "-u", str(path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            bad_syms = [
                ln.strip()
                for ln in nm_res.stdout.splitlines()
                if "$NEWLAPACK" in ln or "$ILP64" in ln
            ]
            if bad_syms:
                violations.append(
                    f"{rel}: references macOS 13.3+ Accelerate symbol ({bad_syms[0]})"
                )
    return violations


def macos_arch_label(
    app_path: Optional[Path] = None,
    *,
    machine: Optional[str] = None,
) -> str:
    """Return ``'Silicon'``, ``'Intel'``, or ``'Universal'`` for a macOS bundle/host."""
    if machine is None and app_path is not None and sys.platform == "darwin":
        lipo_bin = shutil.which("lipo")
        exe_path = Path(app_path) / "Contents" / "MacOS" / "PyPOLAR"
        if lipo_bin and exe_path.is_file():
            res = subprocess.run(
                [lipo_bin, "-archs", str(exe_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                archs = set(res.stdout.strip().split())
                if {"arm64", "x86_64"} <= archs:
                    return "Universal"
                if "arm64" in archs:
                    return "Silicon"
                if "x86_64" in archs:
                    return "Intel"

    raw = (machine if machine is not None else platform.machine()).strip().lower()
    if raw in ("arm64", "aarch64", "silicon", "apple-silicon"):
        return "Silicon"
    if raw in ("x86_64", "amd64", "i386", "x64", "intel"):
        return "Intel"
    if raw in ("universal", "universal2"):
        return "Universal"
    return raw or "Intel"


def macos_dmg_filename(
    version: str,
    app_path: Optional[Path] = None,
    *,
    machine: Optional[str] = None,
) -> str:
    """Return the macOS DMG filename including OS and architecture (Silicon/Intel)."""
    arch_label = macos_arch_label(app_path, machine=machine)
    return f"PyPOLAR-{version}-macOS-{arch_label}.dmg"


_UDIF_KOLY_SIZE = 512
_UDIF_XML_OFFSET_POS = 0x0D8
_UDIF_XML_LENGTH_POS = 0x0E0


def resolve_license_file(license_path: Optional[Path] = None) -> Path:
    """Return the path to PyPOLAR's ``LICENSE`` file."""
    if license_path is not None:
        return Path(license_path)
    for candidate in (LICENSE_FILE, ROOT_DIR.parent / "LICENSE"):
        if candidate.is_file():
            return candidate
    return LICENSE_FILE


def _render_license_logo_png_bytes(
    pkg_dir: Path = PKG_DIR, size: int = 88
) -> Optional[bytes]:
    """Render a crisp PNG of the PyPOLAR app badge for embedding in RTF license sheets."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    icns_src = Path(pkg_dir) / "main_icon.icns"
    if icns_src.is_file():
        try:
            with Image.open(icns_src) as im:
                badge = im.convert("RGBA").resize(
                    (size, size), Image.Resampling.LANCZOS
                )
            buf = io.BytesIO()
            badge.save(buf, format="PNG", optimize=True)
            return buf.getvalue()
        except Exception:
            pass

    png_src = Path(pkg_dir) / "icons" / "blur_circular-512.png"
    if png_src.is_file():
        try:
            badge = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            draw = ImageDraw.Draw(badge)
            draw.rounded_rectangle(
                [0, 0, size - 1, size - 1],
                radius=max(6, size // 5),
                fill=(27, 31, 38, 255),
                outline=(68, 76, 92, 255),
                width=2,
            )
            inner = int(round(size * 0.72))
            with Image.open(png_src) as im:
                glyph = im.convert("RGBA").resize(
                    (inner, inner), Image.Resampling.LANCZOS
                )
            alpha = glyph.getchannel("A")
            tinted = Image.new("RGBA", (inner, inner), (255, 127, 79, 255))
            tinted.putalpha(alpha)
            off = (size - inner) // 2
            badge.alpha_composite(tinted, (off, off))
            buf = io.BytesIO()
            badge.save(buf, format="PNG", optimize=True)
            return buf.getvalue()
        except Exception:
            pass
    return None


def _license_text_to_rtf(
    license_text: str,
    *,
    version: Optional[str] = None,
    release_date: Optional[str] = None,
    pkg_dir: Path = PKG_DIR,
) -> bytes:
    """Convert plain-text license text into a PyPOLAR-branded RTF document (Template 4).

    Uses PyPOLAR's visual aesthetic—embedded app logo, PyPOLAR orange (``#FF7F4F``)
    accent bars and clause numerals, clean divider rules, hanging-indent clauses,
    a left-accented warranty disclaimer callout, and adaptive ``\\cf0`` system
    foreground color so the window renders cleanly in both Light and Dark Mode
    across macOS DMG SLA sheets and Windows Inno Setup.
    """
    normalized = license_text.replace("\r\n", "\n").replace("\r", "\n").strip()

    if release_date is None:
        try:
            sys.path.insert(0, str(ROOT_DIR))
            from pypolar.config import __version_date__

            release_date = __version_date__
        except Exception:
            release_date = ""

    def _escape_rtf(text: str) -> str:
        out: List[str] = []
        for ch in text:
            code = ord(ch)
            if ch in ("\\", "{", "}"):
                out.append("\\" + ch)
            elif 32 <= code <= 126:
                out.append(ch)
            else:
                out.append(f"\\u{code}?")
        return "".join(out)

    def _reflow(block: str) -> str:
        return " ".join(part.strip() for part in block.splitlines() if part.strip())

    blocks = [b.strip() for b in re.split(r"\n\s*\n", normalized) if b.strip()]

    # Detect short license title on block 0 (e.g. "BSD 2-Clause License")
    license_title = ""
    start_idx = 0
    if blocks:
        first_lines = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
        if len(first_lines) == 1 and len(first_lines[0]) <= 80:
            license_title = first_lines[0]
            start_idx = 1

    short_license = re.sub(r"\s+License$", "", license_title, flags=re.IGNORECASE).strip()
    if not short_license:
        short_license = "BSD 2-Clause"

    # Extract copyright lines if they immediately follow the title
    copyright_lines: List[str] = []
    if start_idx < len(blocks):
        cand_lines = [ln.strip() for ln in blocks[start_idx].splitlines() if ln.strip()]
        if cand_lines and cand_lines[0].lower().startswith("copyright"):
            copyright_lines = cand_lines
            start_idx += 1

    body_parts: List[str] = []

    # 1. Branded top header banner (PyPOLAR logo + title/version/metadata + bottom divider)
    # Balanced readable typography with compact spacing so the full license fits cleanly.
    logo_px = 88
    logo_twips = 760  # 38 pt square (2.3x Retina PNG)
    logo_png = _render_license_logo_png_bytes(pkg_dir=pkg_dir, size=logo_px)

    ver_suffix = (
        f"\\b0\\fs21\\cf2   v{_escape_rtf(version)}" if version else ""
    )
    meta_parts = [f"\\b License:\\b0  {_escape_rtf(short_license)}"]
    if release_date:
        meta_parts.append(f"\\b Released:\\b0  {_escape_rtf(release_date)}")
    meta_line = "   \\u183?   ".join(meta_parts)

    header_text_rtf = (
        f"\\f0\\b\\fs34\\cf1 PyPOLAR{ver_suffix}"
        f"\\line\\f0\\b0\\fs19\\cf2 Polarization-Resolved Microscopy Analysis"
        f"\\line\\f0\\fs18\\cf2 {meta_line}"
    )

    row_no_borders = (
        "\\trbrdrt\\brdrnil\\trbrdrl\\brdrnil\\trbrdrb\\brdrnil"
        "\\trbrdrr\\brdrnil\\trbrdrh\\brdrnil\\trbrdrv\\brdrnil"
    )
    left_orange_only = (
        "\\clbrdrt\\brdrnil\\brdrw0"
        "\\clbrdrl\\brdrs\\brdrw45\\brdrcf1"
        "\\clbrdrb\\brdrnil\\brdrw0"
        "\\clbrdrr\\brdrnil\\brdrw0"
    )
    bottom_rule_only = (
        "\\clbrdrt\\brdrnil\\brdrw0"
        "\\clbrdrl\\brdrnil\\brdrw0"
        "\\clbrdrb\\brdrs\\brdrw15\\brdrcf3"
        "\\clbrdrr\\brdrnil\\brdrw0"
    )
    top_rule_only = (
        "\\clbrdrt\\brdrs\\brdrw10\\brdrcf3"
        "\\clbrdrl\\brdrnil\\brdrw0"
        "\\clbrdrb\\brdrnil\\brdrw0"
        "\\clbrdrr\\brdrnil\\brdrw0"
    )

    if logo_png is not None:
        hex_raw = logo_png.hex()
        hex_wrapped = "\n".join(
            hex_raw[i : i + 128] for i in range(0, len(hex_raw), 128)
        )
        pict_rtf = (
            f"{{\\pict\\pngblip\\picw{logo_px}\\pich{logo_px}"
            f"\\picwgoal{logo_twips}\\pichgoal{logo_twips}\n"
            f"{hex_wrapped}\n}}"
        )
        body_parts.append(
            f"\\trowd{row_no_borders}\\trftsWidth2\\trwWidth5000"
            "\\trpaddl20\\trpaddfl3\\trpaddr60\\trpaddfr3"
            "\\trpaddt20\\trpaddft3\\trpaddb80\\trpaddfb3"
            f"\\clvertalc{bottom_rule_only}\\clftsWidth2\\clwWidth680\\cellx960"
            f"\\clvertalc{bottom_rule_only}\\clftsWidth2\\clwWidth4320\\cellx8400\n"
            f"\\pard\\intbl\\qc\\sb0\\sa0 {pict_rtf}\\cell\n"
            f"\\pard\\intbl\\ql\\sb0\\sa0\\sl248\\slmult1 {header_text_rtf}\\cell\n"
            "\\row"
        )
    else:
        body_parts.append(
            f"\\trowd{row_no_borders}\\trftsWidth2\\trwWidth5000"
            "\\trpaddl120\\trpaddfl3\\trpaddr60\\trpaddfr3"
            "\\trpaddt20\\trpaddft3\\trpaddb80\\trpaddfb3"
            "\\clvertalc\\clbrdrt\\brdrnil\\brdrw0"
            "\\clbrdrl\\brdrs\\brdrw45\\brdrcf1"
            "\\clbrdrb\\brdrs\\brdrw15\\brdrcf3"
            "\\clbrdrr\\brdrnil\\brdrw0"
            "\\clftsWidth2\\clwWidth5000\\cellx8400\n"
            f"\\pard\\intbl\\ql\\sb0\\sa0\\sl248\\slmult1 {header_text_rtf}\\cell\n"
            "\\row"
        )

    # Minimal table separator so adjacent tables do not merge
    body_parts.append("\\pard\\sb0\\sa0\\fs4\\par")

    # 2. License title + copyright on a single compact line with orange vertical accent
    if license_title or copyright_lines:
        title_block_parts: List[str] = []
        if license_title:
            title_block_parts.append(
                f"\\f0\\b\\fs23\\cf0 {_escape_rtf(license_title)}\\b0"
            )
        if copyright_lines:
            joined_cp = "  \\u183?  ".join(
                _escape_rtf(ln.replace("(c)", "\u00A9").replace("(C)", "\u00A9"))
                for ln in copyright_lines
            )
            title_block_parts.append(f"\\f0\\b0\\fs19\\cf2 {joined_cp}")
        body_parts.append(
            f"\\trowd{row_no_borders}\\trftsWidth2\\trwWidth5000"
            "\\trpaddl120\\trpaddfl3\\trpaddr80\\trpaddfr3"
            "\\trpaddt25\\trpaddft3\\trpaddb25\\trpaddfb3"
            f"{left_orange_only}\\clftsWidth2\\clwWidth5000\\cellx8400\n"
            "\\pard\\intbl\\ql\\sb0\\sa0\\sl244\\slmult1 "
            + "   \\u183?   ".join(title_block_parts)
            + "\\cell\n\\row"
        )

    # 3. License terms, numbered clauses, and left-accented warranty disclaimer
    is_first_prose = True
    for block in blocks[start_idx:]:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue

        reflowed = _reflow(block)

        # Numbered clause (e.g. "1. Redistributions...") -> bold orange numeral + hanging indent
        num_match = re.match(r"^(\d+\.)\s+(.*)$", reflowed)
        if num_match:
            num_tok, clause_text = num_match.group(1), num_match.group(2)
            body_parts.append(
                f"\\pard\\tx340\\li340\\fi-240\\ri80\\sb0\\sa65\\sl256\\slmult1"
                f"\\f0\\b\\fs21\\cf1 {_escape_rtf(num_tok)}\\tab\\b0\\cf0 "
                f"{_escape_rtf(clause_text)}\\par"
            )
            is_first_prose = False
            continue

        # All-caps warranty disclaimer -> vertical orange left accent line (no enclosing box)
        alpha_chars = [c for c in reflowed if c.isalpha()]
        is_all_caps = bool(alpha_chars) and (
            sum(1 for c in alpha_chars if c.isupper()) / len(alpha_chars) > 0.85
        )
        if is_all_caps:
            body_parts.append(
                f"\\trowd{row_no_borders}\\trftsWidth2\\trwWidth5000"
                "\\trpaddl130\\trpaddfl3\\trpaddr80\\trpaddfr3"
                "\\trpaddt50\\trpaddft3\\trpaddb50\\trpaddfb3"
                f"{left_orange_only}\\clftsWidth2\\clwWidth5000\\cellx8400\n"
                "\\pard\\intbl\\ql\\sb0\\sa0\\sl232\\slmult1"
                "\\f0\\b\\fs18\\cf1 WARRANTY DISCLAIMER"
                f"\\line\\f0\\b0\\fs18\\cf2 {_escape_rtf(reflowed)}\\cell\n"
                "\\row"
            )
            is_first_prose = False
            continue

        # Standard prose paragraph
        sb_twips = 80 if is_first_prose else 0
        body_parts.append(
            f"\\pard\\tx560\\li80\\ri80\\sb{sb_twips}\\sa65\\sl256\\slmult1"
            f"\\f0\\b0\\fs21\\cf0 {_escape_rtf(reflowed)}\\par"
        )
        is_first_prose = False

    # 4. Subtle branded footer with top divider and PyPOLAR links (no enclosing box)
    body_parts.append("\\pard\\sb0\\sa0\\fs6\\par")
    body_parts.append(
        f"\\trowd{row_no_borders}\\trftsWidth2\\trwWidth5000"
        "\\trpaddl60\\trpaddfl3\\trpaddr60\\trpaddfr3"
        "\\trpaddt60\\trpaddft3\\trpaddb15\\trpaddfb3"
        f"{top_rule_only}\\clftsWidth2\\clwWidth5000\\cellx8400\n"
        "\\pard\\intbl\\ql\\sb0\\sa0\\sl232\\slmult1"
        "\\f0\\b0\\fs18\\cf2 Institut Fresnel & Institut de Math\\u233?matiques de Marseille (CNRS)"
        "\\line\\f0\\b\\fs18\\cf1 fresnel.fr/polarimetry"
        "\\b0\\cf2    \\u183?   "
        "\\b\\cf1 github.com/cchandre/Polarimetry\\b0\\cell\n"
        "\\row"
    )

    rtf = (
        "{\\rtf1\\ansi\\ansicpg1252\\cocoartf2761\n"
        "{\\fonttbl{\\f0\\fswiss\\fcharset0 Helvetica Neue;}}\n"
        "{\\colortbl;\\red255\\green127\\blue79;\\red138\\green146\\blue160;\\red92\\green100\\blue114;}\n"
        "\\vieww9000\\viewh6400\\viewkind0\n"
        + "\n".join(body_parts)
        + "\n}"
    )
    return rtf.encode("ascii")


def generate_installer_license_rtf(
    output_path: Optional[Path] = None,
    *,
    license_path: Optional[Path] = None,
    version: Optional[str] = None,
    release_date: Optional[str] = None,
    pkg_dir: Path = PKG_DIR,
) -> Path:
    """Write PyPOLAR's styled Template 4 license RTF to ``output_path`` (e.g. ``installer/LICENSE.rtf``)."""
    lic_file = resolve_license_file(license_path)
    if not lic_file.is_file():
        raise FileNotFoundError(f"License file not found: {lic_file}")
    if version is None:
        try:
            sys.path.insert(0, str(ROOT_DIR))
            from pypolar.config import __version__

            version = __version__
        except Exception:
            version = None
    dest = Path(output_path) if output_path is not None else (ROOT_DIR / "installer" / "LICENSE.rtf")
    dest.parent.mkdir(parents=True, exist_ok=True)
    rtf_bytes = _license_text_to_rtf(
        lic_file.read_text(encoding="utf-8"),
        version=version,
        release_date=release_date,
        pkg_dir=pkg_dir,
    )
    dest.write_bytes(rtf_bytes)
    return dest


def build_dmg_license_resources(
    license_text: str,
    *,
    version: Optional[str] = None,
    release_date: Optional[str] = None,
    pkg_dir: Path = PKG_DIR,
) -> Dict[str, List[Dict[str, Any]]]:
    """Build Apple UDIF ``resource-fork`` SLA entries (``LPic``, ``STR#``, ``TEXT``, ``RTF ``)."""
    # LPic 5000: default_lang=0 (English), count=1, entry=(lang=0, offset=0, multibyte=0)
    lpic_data = struct.pack(">HHHHH", 0, 1, 0, 0, 0)

    # STR# 5000: classic Mac Pascal string table for English Agree/Disagree dialog
    ui_strings = (
        "English",
        "Agree",
        "Disagree",
        "Print",
        "Save...",
        'If you agree to the terms of this license, click "Agree" to access the software. '
        'If you do not agree, press "Disagree".',
    )
    str_buf = bytearray(struct.pack(">H", len(ui_strings)))
    for s in ui_strings:
        encoded = s.encode("mac_roman", errors="replace")[:255]
        str_buf.append(len(encoded))
        str_buf.extend(encoded)

    plain_cr = (
        license_text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r")
    )
    text_data = plain_cr.encode("mac_roman", errors="replace")
    rtf_data = _license_text_to_rtf(
        license_text,
        version=version,
        release_date=release_date,
        pkg_dir=pkg_dir,
    )

    return {
        "LPic": [
            {
                "Attributes": "0x0000",
                "Data": lpic_data,
                "ID": "5000",
                "Name": "",
            }
        ],
        "STR#": [
            {
                "Attributes": "0x0000",
                "Data": bytes(str_buf),
                "ID": "5000",
                "Name": "English",
            }
        ],
        "TEXT": [
            {
                "Attributes": "0x0000",
                "Data": text_data,
                "ID": "5000",
                "Name": "English",
            }
        ],
        "RTF ": [
            {
                "Attributes": "0x0000",
                "Data": rtf_data,
                "ID": "5000",
                "Name": "English",
            }
        ],
    }


def attach_macos_dmg_license(
    dmg_path: Path,
    *,
    license_path: Optional[Path] = None,
    version: Optional[str] = None,
    release_date: Optional[str] = None,
    pkg_dir: Path = PKG_DIR,
) -> Path:
    """Embed a native macOS Software License Agreement (SLA) directly into a UDIF ``.dmg``.

    Updates the UDIF XML property list's ``resource-fork`` section with ``LPic``,
    ``STR#``, ``TEXT``, and ``RTF `` resources and adjusts ``XMLLength`` in the
    512-byte ``koly`` trailer—requiring neither deprecated ``Rez`` nor ``hdiutil udifrez``.
    """
    dmg_path = Path(dmg_path)
    lic_file = resolve_license_file(license_path)
    if not lic_file.is_file():
        raise FileNotFoundError(f"License file not found: {lic_file}")
    license_text = lic_file.read_text(encoding="utf-8")
    sla_resources = build_dmg_license_resources(
        license_text,
        version=version,
        release_date=release_date,
        pkg_dir=pkg_dir,
    )

    with dmg_path.open("r+b") as fh:
        fh.seek(0, os.SEEK_END)
        file_size = fh.tell()
        if file_size < _UDIF_KOLY_SIZE:
            raise ValueError(f"File too small to be a UDIF DMG: {dmg_path}")
        fh.seek(file_size - _UDIF_KOLY_SIZE)
        trailer = fh.read(_UDIF_KOLY_SIZE)
        if trailer[:4] != b"koly":
            raise ValueError(f"Not a UDIF DMG (missing 'koly' trailer): {dmg_path}")

        (xml_offset,) = struct.unpack_from(">Q", trailer, _UDIF_XML_OFFSET_POS)
        (xml_length,) = struct.unpack_from(">Q", trailer, _UDIF_XML_LENGTH_POS)
        trailer_offset = file_size - _UDIF_KOLY_SIZE
        if xml_length == 0 or xml_offset + xml_length > trailer_offset:
            raise ValueError(
                f"Invalid UDIF XML plist bounds ({xml_offset}, {xml_length}, size={file_size}) in {dmg_path}"
            )
        gap_len = trailer_offset - (xml_offset + xml_length)
        if gap_len > 0:
            fh.seek(xml_offset + xml_length)
            gap_bytes = fh.read(gap_len)
            if any(gap_bytes):
                raise ValueError(
                    f"Unexpected non-zero data ({gap_len} bytes) between UDIF XML plist and 'koly' trailer in {dmg_path}"
                )

        fh.seek(xml_offset)
        plist_obj = plistlib.loads(fh.read(xml_length))
        if not isinstance(plist_obj, dict):
            raise ValueError(f"Unexpected UDIF plist structure in {dmg_path}")

        resource_fork = plist_obj.setdefault("resource-fork", {})
        if not isinstance(resource_fork, dict):
            raise ValueError(f"Unexpected UDIF resource-fork structure in {dmg_path}")
        resource_fork.update(sla_resources)

        new_xml = plistlib.dumps(plist_obj, fmt=plistlib.FMT_XML)
        new_trailer = bytearray(trailer)
        struct.pack_into(">Q", new_trailer, _UDIF_XML_LENGTH_POS, len(new_xml))

        # Preserve 512-byte sector alignment before the koly trailer when the input DMG was aligned
        pad_len = 0
        if gap_len > 0 and trailer_offset % _UDIF_KOLY_SIZE == 0:
            rem = (xml_offset + len(new_xml)) % _UDIF_KOLY_SIZE
            if rem:
                pad_len = _UDIF_KOLY_SIZE - rem

        fh.seek(xml_offset)
        fh.write(new_xml)
        if pad_len:
            fh.write(b"\x00" * pad_len)
        fh.write(new_trailer)
        fh.truncate()

    return dmg_path


def create_macos_dmg(
    app_path: Path,
    version: str,
    *,
    pkg_dir: Path = PKG_DIR,
    arch: Optional[str] = None,
) -> Path:
    """Package ``dist/PyPOLAR.app`` into a styled drag-to-Applications macOS ``.dmg``."""
    dmg_path = DIST_DIR / macos_dmg_filename(version, app_path, machine=arch)
    if dmg_path.exists():
        dmg_path.unlink()

    use_diskutil = _supports_diskutil_image()

    with tempfile.TemporaryDirectory(prefix="pypolar_dmg_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        staging_dir = stage_macos_dmg_dir(
            app_path, tmp_root / "stage", version=version, pkg_dir=pkg_dir
        )
        rw_dmg = tmp_root / f"{DMG_VOLUME_NAME}_rw.dmg"

        # 1. Create a writable disk image (diskutil image on macOS 15/26+, hdiutil fallback on older macOS)
        # Note: `diskutil image create blank` formats the volume as APFS automatically when
        # `--volumeName` is given; passing `-fs` fails on macOS 15 because `-f` parses as `--format`.
        if use_diskutil:
            size_mib = _estimate_dmg_size_mib(staging_dir)
            subprocess.run(
                [
                    "diskutil",
                    "image",
                    "create",
                    "blank",
                    "--format",
                    "RAW",
                    "--size",
                    f"{size_mib}m",
                    "--volumeName",
                    DMG_VOLUME_NAME,
                    str(rw_dmg),
                ],
                check=True,
            )
        else:
            subprocess.run(
                [
                    "hdiutil",
                    "create",
                    "-volname",
                    DMG_VOLUME_NAME,
                    "-srcfolder",
                    str(staging_dir),
                    "-fs",
                    "HFS+",
                    "-ov",
                    "-format",
                    "UDRW",
                    str(rw_dmg),
                ],
                check=True,
            )

        # 2. Mount read-write image, populate if created blank, apply Finder layout FIRST,
        # then install custom disk icon.
        # Note: Finder's `update` / `close` can strip `.VolumeIcon.icns` and clear
        # `com.apple.FinderInfo` on macOS if applied beforehand, so the volume icon
        # must be written AFTER Finder closes the window.
        device, mount_point = _attach_dmg(rw_dmg, use_diskutil=use_diskutil)
        staged_vol_icon = staging_dir / ".VolumeIcon.icns"
        try:
            if use_diskutil:
                _copy_staged_contents_to_volume(staging_dir, mount_point)

            script = build_finder_applescript(
                volume_name=mount_point.name,
                app_name=app_path.name,
            )
            res = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                print(
                    "Note: Finder window styling skipped (headless or missing Automation "
                    f"permission): {res.stderr.strip()}",
                    file=sys.stderr,
                )

            if staged_vol_icon.exists():
                set_custom_volume_icon(mount_point, staged_vol_icon)

            subprocess.run(["sync"], check=False)
            time.sleep(1.5)
        finally:
            _detach_dmg(device, mount_point)

        # 3. Convert to compressed read-only UDZO DMG (fall back to hdiutil convert if
        # `diskutil image create from --format UDZO` is unsupported on this macOS release)
        converted = False
        if use_diskutil:
            conv_res = subprocess.run(
                [
                    "diskutil",
                    "image",
                    "create",
                    "from",
                    "--format",
                    "UDZO",
                    str(rw_dmg),
                    str(dmg_path),
                ],
                check=False,
            )
            converted = conv_res.returncode == 0 and dmg_path.is_file()
            if not converted and dmg_path.exists():
                dmg_path.unlink()
        if not converted:
            subprocess.run(
                [
                    "hdiutil",
                    "convert",
                    str(rw_dmg),
                    "-format",
                    "UDZO",
                    "-imagekey",
                    "zlib-level=9",
                    "-ov",
                    "-o",
                    str(dmg_path),
                ],
                check=True,
            )

        # 4. Embed the native macOS Software License Agreement (Agree/Disagree window)
        lic_file = resolve_license_file()
        if lic_file.is_file():
            attach_macos_dmg_license(
                dmg_path, license_path=lic_file, version=version, pkg_dir=pkg_dir
            )

        # 5. Also attach the custom PyPOLAR disk icon to the .dmg file itself in Finder
        if staged_vol_icon.exists():
            set_custom_file_icon(dmg_path, staged_vol_icon)
    return dmg_path


LINUX_APP_ID: str = "fr.fresnel.pypolar"
LINUX_DEVELOPER_ID: str = "fr.fresnel"
LINUX_MIME_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    (".pyroi", "application/x-pypolar-roi", "PyPOLAR ROI", "pyroi"),
    (".pyreg", "application/x-pypolar-registration", "PyPOLAR Registration", "pyreg"),
    (".pyfig", "application/x-pypolar-figure", "PyPOLAR Figure", "pyfig"),
)


def _render_app_png_icon(dest_png: Path, pkg_dir: Path = PKG_DIR, size: int = 256) -> Path:
    """Write a square PNG application icon (used by Linux ``.desktop`` / AppImage / ``.deb``)."""
    dest_png = Path(dest_png)
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    for src in (
        pkg_dir / "main_icon.icns",
        pkg_dir / "icons" / "blur_circular-512.png",
        pkg_dir / "icons" / "pyroi.png",
    ):
        if src.exists():
            try:
                from PIL import Image

                with Image.open(src) as im:
                    im.convert("RGBA").resize(
                        (size, size), Image.Resampling.LANCZOS
                    ).save(dest_png, format="PNG")
                return dest_png
            except Exception:
                if src.suffix.lower() == ".png":
                    shutil.copyfile(src, dest_png)
                    return dest_png
    return dest_png


def _linux_desktop_entry(exec_cmd: str = "pypolar %F") -> str:
    mimes = ";".join(mime for _, mime, _, _ in LINUX_MIME_SPECS)
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=PyPOLAR\n"
        "GenericName=Polarimetry Analysis\n"
        "Comment=Analysis of polarization-resolved microscopy data\n"
        f"Exec={exec_cmd}\n"
        "Icon=pypolar\n"
        "Terminal=false\n"
        "Categories=Science;Education;\n"
        f"MimeType={mimes};\n"
    )


def _linux_mime_xml(ext: str, mime: str, comment: str) -> str:
    icon_name = mime.replace("/", "-")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
        f'  <mime-type type="{mime}">\n'
        f"    <comment>{comment}</comment>\n"
        f'    <icon name="{icon_name}"/>\n'
        f'    <glob pattern="*{ext}"/>\n'
        "  </mime-type>\n"
        "</mime-info>\n"
    )


def _linux_appstream_xml(version: str = "") -> str:
    """Return freedesktop AppStream metadata XML (``fr.fresnel.pypolar.appdata.xml``)."""
    media_lines = "\n".join(
        f"    <mediatype>{mime}</mediatype>" for _, mime, _, _ in LINUX_MIME_SPECS
    )
    release_block = ""
    if version:
        from datetime import date

        release_block = (
            "  <releases>\n"
            f'    <release version="{version}" date="{date.today().isoformat()}"/>\n'
            "  </releases>\n"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        f"  <id>{LINUX_APP_ID}</id>\n"
        "  <metadata_license>CC0-1.0</metadata_license>\n"
        "  <project_license>BSD-2-Clause</project_license>\n"
        "  <name>PyPOLAR</name>\n"
        "  <summary>Analysis of polarization-resolved microscopy data</summary>\n"
        "  <description>\n"
        "    <p>\n"
        "      PyPOLAR is a desktop and CLI application for analyzing 1PF, CARS, SRS,\n"
        "      SHG, 2PF, 4POLAR 2D, and 4POLAR 3D polarization-resolved microscopy\n"
        "      datasets.\n"
        "    </p>\n"
        "  </description>\n"
        f'  <launchable type="desktop-id">{LINUX_APP_ID}.desktop</launchable>\n'
        '  <url type="homepage">https://www.fresnel.fr/polarimetry</url>\n'
        '  <url type="bugtracker">https://github.com/cchandre/Polarimetry/issues</url>\n'
        '  <url type="vcs-browser">https://github.com/cchandre/Polarimetry</url>\n'
        f'  <developer id="{LINUX_DEVELOPER_ID}">\n'
        "    <name>Cristel Chandre</name>\n"
        "  </developer>\n"
        "  <provides>\n"
        "    <binary>PyPOLAR</binary>\n"
        f"{media_lines}\n"
        "  </provides>\n"
        '  <content_rating type="oars-1.1"/>\n'
        f"{release_block}"
        "</component>\n"
    )


def _linux_arch_tags(machine: Optional[str] = None) -> Tuple[str, str]:
    """Return ``(appimage_arch, deb_arch)`` for the given or current host machine."""
    raw = (machine if machine is not None else platform.machine()).strip().lower()
    if raw in ("x86_64", "amd64"):
        return "x86_64", "amd64"
    if raw in ("aarch64", "arm64"):
        return "aarch64", "arm64"
    return raw or "x86_64", raw or "amd64"


def linux_appimage_filename(version: str, *, machine: Optional[str] = None) -> str:
    """Return the Linux AppImage filename including OS and architecture."""
    appimage_arch, _ = _linux_arch_tags(machine)
    return f"PyPOLAR-{version}-Linux-{appimage_arch}.AppImage"


def linux_deb_filename(version: str, *, machine: Optional[str] = None) -> str:
    """Return the Linux Debian installer filename including OS and architecture."""
    _, deb_arch = _linux_arch_tags(machine)
    return f"PyPOLAR-{version}-Linux-{deb_arch}.deb"


def zip_archive_stem(
    version: str,
    target_dir: Optional[Path] = None,
    *,
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> str:
    """Return the portable ZIP archive stem including OS (and architecture on macOS/Linux)."""
    plat = platform_name if platform_name is not None else sys.platform
    if plat.startswith("win"):
        return f"PyPOLAR-{version}-Windows"
    if plat == "darwin":
        arch_label = macos_arch_label(target_dir, machine=machine)
        return f"PyPOLAR-{version}-macOS-{arch_label}"
    appimage_arch, _ = _linux_arch_tags(machine)
    return f"PyPOLAR-{version}-Linux-{appimage_arch}"


def stage_linux_appdir(
    bundle_dir: Path,
    appdir: Path,
    *,
    version: str = "",
    pkg_dir: Path = PKG_DIR,
) -> Path:
    """Populate a standard ``PyPOLAR.AppDir`` directory ready for ``appimagetool``."""
    bundle_dir = Path(bundle_dir)
    appdir = Path(appdir)
    if appdir.exists():
        shutil.rmtree(appdir)

    opt_dir = appdir / "usr" / "lib" / "pypolar"
    opt_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundle_dir, opt_dir, symlinks=True)

    # Top-level AppRun launcher
    apprun = appdir / "AppRun"
    apprun.write_text(
        '#!/bin/sh\n'
        'HERE="$(dirname "$(readlink -f "$0")")"\n'
        'exec "$HERE/usr/lib/pypolar/PyPOLAR" "$@"\n',
        encoding="utf-8",
    )
    apprun.chmod(apprun.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # Top-level desktop file & icon required by appimagetool
    desktop_name = f"{LINUX_APP_ID}.desktop"
    desktop_text = _linux_desktop_entry(exec_cmd="PyPOLAR %F")
    (appdir / desktop_name).write_text(desktop_text, encoding="utf-8")
    apps_dir = appdir / "usr" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    (apps_dir / desktop_name).write_text(desktop_text, encoding="utf-8")

    metainfo_dir = appdir / "usr" / "share" / "metainfo"
    metainfo_dir.mkdir(parents=True, exist_ok=True)
    (metainfo_dir / f"{LINUX_APP_ID}.appdata.xml").write_text(
        _linux_appstream_xml(version=version), encoding="utf-8"
    )

    icon_png = _render_app_png_icon(appdir / "pypolar.png", pkg_dir=pkg_dir, size=256)
    hicolor_apps = appdir / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    hicolor_apps.mkdir(parents=True, exist_ok=True)
    if icon_png.exists():
        shutil.copyfile(icon_png, hicolor_apps / "pypolar.png")
        shutil.copyfile(icon_png, appdir / ".DirIcon")

    # Document icons & MIME definitions for .pyroi, .pyreg, .pyfig
    mime_dir = appdir / "usr" / "share" / "mime" / "packages"
    mime_icon_dir = (
        appdir / "usr" / "share" / "icons" / "hicolor" / "256x256" / "mimetypes"
    )
    mime_dir.mkdir(parents=True, exist_ok=True)
    mime_icon_dir.mkdir(parents=True, exist_ok=True)
    for ext, mime, comment, stem in LINUX_MIME_SPECS:
        icon_name = mime.replace("/", "-")
        (mime_dir / f"{icon_name}.xml").write_text(
            _linux_mime_xml(ext, mime, comment), encoding="utf-8"
        )
        src_icon = Path(pkg_dir) / "icons" / f"{stem}.png"
        if src_icon.exists():
            shutil.copyfile(src_icon, mime_icon_dir / f"{icon_name}.png")

    lic_file = resolve_license_file()
    if lic_file.is_file():
        doc_dir = appdir / "usr" / "share" / "doc" / "pypolar"
        doc_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(lic_file, doc_dir / "LICENSE")

    return appdir


def create_linux_appimage(
    bundle_dir: Path,
    version: str,
    *,
    pkg_dir: Path = PKG_DIR,
) -> Path:
    """Build a single-file Linux ``.AppImage`` from ``dist/PyPOLAR`` using ``appimagetool``."""
    appimagetool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool")
    if not appimagetool:
        raise RuntimeError(
            "appimagetool not found on PATH (or via APPIMAGETOOL env var). "
            "Download it from https://github.com/AppImage/appimagetool/releases"
        )
    appimage_arch, _ = _linux_arch_tags()
    out_path = DIST_DIR / linux_appimage_filename(version)
    if out_path.exists():
        out_path.unlink()

    with tempfile.TemporaryDirectory(prefix="pypolar_appimage_") as tmp_dir:
        appdir = stage_linux_appdir(
            bundle_dir,
            Path(tmp_dir) / "PyPOLAR.AppDir",
            version=version,
            pkg_dir=pkg_dir,
        )
        env = dict(os.environ)
        env["ARCH"] = appimage_arch
        env.setdefault("APPIMAGE_EXTRACT_AND_RUN", "1")
        subprocess.run(
            [appimagetool, str(appdir), str(out_path)],
            env=env,
            check=True,
        )
    out_path.chmod(out_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return out_path


def stage_linux_deb_dir(
    bundle_dir: Path,
    deb_root: Path,
    version: str,
    *,
    pkg_dir: Path = PKG_DIR,
    deb_arch: Optional[str] = None,
) -> Path:
    """Populate a Debian ``.deb`` package tree ready for ``dpkg-deb --build``."""
    bundle_dir = Path(bundle_dir)
    deb_root = Path(deb_root)
    if deb_root.exists():
        shutil.rmtree(deb_root)

    if deb_arch is None:
        _, deb_arch = _linux_arch_tags()

    opt_dir = deb_root / "opt" / "pypolar"
    opt_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundle_dir, opt_dir, symlinks=True)

    # CLI / desktop wrapper in /usr/bin/pypolar
    usr_bin = deb_root / "usr" / "bin"
    usr_bin.mkdir(parents=True, exist_ok=True)
    os.symlink("/opt/pypolar/PyPOLAR", usr_bin / "pypolar")

    # Desktop launcher & app icon
    apps_dir = deb_root / "usr" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    (apps_dir / f"{LINUX_APP_ID}.desktop").write_text(
        _linux_desktop_entry(exec_cmd="/usr/bin/pypolar %F"), encoding="utf-8"
    )
    metainfo_dir = deb_root / "usr" / "share" / "metainfo"
    metainfo_dir.mkdir(parents=True, exist_ok=True)
    (metainfo_dir / f"{LINUX_APP_ID}.appdata.xml").write_text(
        _linux_appstream_xml(version=version), encoding="utf-8"
    )
    hicolor_apps = deb_root / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    _render_app_png_icon(hicolor_apps / "pypolar.png", pkg_dir=pkg_dir, size=256)

    # Document icons & MIME types for .pyroi, .pyreg, .pyfig
    mime_dir = deb_root / "usr" / "share" / "mime" / "packages"
    mime_icon_dir = (
        deb_root / "usr" / "share" / "icons" / "hicolor" / "256x256" / "mimetypes"
    )
    mime_dir.mkdir(parents=True, exist_ok=True)
    mime_icon_dir.mkdir(parents=True, exist_ok=True)
    for ext, mime, comment, stem in LINUX_MIME_SPECS:
        icon_name = mime.replace("/", "-")
        (mime_dir / f"{icon_name}.xml").write_text(
            _linux_mime_xml(ext, mime, comment), encoding="utf-8"
        )
        src_icon = Path(pkg_dir) / "icons" / f"{stem}.png"
        if src_icon.exists():
            shutil.copyfile(src_icon, mime_icon_dir / f"{icon_name}.png")

    lic_file = resolve_license_file()
    if lic_file.is_file():
        doc_dir = deb_root / "usr" / "share" / "doc" / "pypolar"
        doc_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(lic_file, doc_dir / "copyright")
        shutil.copyfile(lic_file, opt_dir / "LICENSE")

    # Compute Installed-Size in KiB
    total_bytes = sum(
        p.stat().st_size for p in opt_dir.rglob("*") if p.is_file() and not p.is_symlink()
    )
    installed_kb = max(1, total_bytes // 1024)

    debian_dir = deb_root / "DEBIAN"
    debian_dir.mkdir(parents=True, exist_ok=True)
    (debian_dir / "control").write_text(
        "Package: pypolar\n"
        f"Version: {version}\n"
        "Section: science\n"
        "Priority: optional\n"
        f"Architecture: {deb_arch}\n"
        f"Installed-Size: {installed_kb}\n"
        "Maintainer: Cristel Chandre <cristel.chandre@cnrs.fr>\n"
        "Homepage: https://www.fresnel.fr/polarimetry\n"
        "Depends: libgl1, libegl1, libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libfontconfig1, libdbus-1-3\n"
        "Description: PyPOLAR polarization-resolved microscopy analysis\n"
        " Desktop and CLI application for analyzing 1PF, CARS, SRS, SHG, 2PF,\n"
        " 4POLAR 2D, and 4POLAR 3D polarization-resolved microscopy datasets.\n",
        encoding="utf-8",
    )

    post_script = (
        "#!/bin/sh\n"
        "set -e\n"
        "if command -v update-mime-database >/dev/null 2>&1; then\n"
        "  update-mime-database /usr/share/mime || true\n"
        "fi\n"
        "if command -v update-desktop-database >/dev/null 2>&1; then\n"
        "  update-desktop-database /usr/share/applications || true\n"
        "fi\n"
        "if command -v gtk-update-icon-cache >/dev/null 2>&1; then\n"
        "  gtk-update-icon-cache -f -t /usr/share/icons/hicolor || true\n"
        "fi\n"
    )
    for hook in ("postinst", "postrm"):
        hook_path = debian_dir / hook
        hook_path.write_text(post_script, encoding="utf-8")
        hook_path.chmod(0o755)

    return deb_root


def create_linux_deb(
    bundle_dir: Path,
    version: str,
    *,
    pkg_dir: Path = PKG_DIR,
) -> Path:
    """Build a Debian/Ubuntu ``.deb`` installer from ``dist/PyPOLAR`` using ``dpkg-deb``."""
    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        raise RuntimeError(
            "dpkg-deb not found on PATH. Run on Debian/Ubuntu to build a .deb package."
        )
    _, deb_arch = _linux_arch_tags()
    out_path = DIST_DIR / linux_deb_filename(version)
    if out_path.exists():
        out_path.unlink()

    with tempfile.TemporaryDirectory(prefix="pypolar_deb_") as tmp_dir:
        deb_root = stage_linux_deb_dir(
            bundle_dir,
            Path(tmp_dir) / f"pypolar_{version}_{deb_arch}",
            version,
            pkg_dir=pkg_dir,
            deb_arch=deb_arch,
        )
        subprocess.run(
            [dpkg_deb, "--build", "--root-owner-group", str(deb_root), str(out_path)],
            check=True,
        )
    return out_path


def create_zip_archive(
    target_dir: Path,
    version: str,
    *,
    arch: Optional[str] = None,
) -> Path:
    """Create a distributable ``.zip`` archive of the built bundle directory, preserving symlinks."""
    target_dir = Path(target_dir)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    archive_base = DIST_DIR / zip_archive_stem(
        version, target_dir, machine=arch
    )
    out_zip = archive_base.with_suffix(".zip")
    if out_zip.exists():
        out_zip.unlink()

    if sys.platform == "darwin":
        ditto_bin = shutil.which("ditto")
        if ditto_bin:
            subprocess.run(
                [
                    ditto_bin,
                    "-c",
                    "-k",
                    "--sequesterRsrc",
                    "--keepParent",
                    str(target_dir),
                    str(out_zip),
                ],
                check=True,
            )
            return out_zip
    elif not sys.platform.startswith("win"):
        zip_bin = shutil.which("zip")
        if zip_bin:
            subprocess.run(
                [zip_bin, "-ry", str(out_zip), target_dir.name],
                cwd=str(target_dir.parent),
                check=True,
            )
            return out_zip

    out = shutil.make_archive(
        str(archive_base),
        "zip",
        root_dir=str(target_dir.parent),
        base_dir=target_dir.name,
    )
    return Path(out)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build standalone PyPOLAR desktop bundle using PyInstaller."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate assets and spec file without invoking PyInstaller.",
    )
    parser.add_argument(
        "--dmg",
        action="store_true",
        help="On macOS, also package dist/PyPOLAR.app into a .dmg disk image.",
    )
    parser.add_argument(
        "--dmg-only",
        action="store_true",
        help="On macOS, build only the .dmg from an existing dist/PyPOLAR.app (skip PyInstaller).",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help="Also compress the built bundle into a .zip release archive.",
    )
    parser.add_argument(
        "--appimage",
        action="store_true",
        help="On Linux, also package dist/PyPOLAR into a single-file .AppImage (requires appimagetool).",
    )
    parser.add_argument(
        "--deb",
        action="store_true",
        help="On Linux (Debian/Ubuntu), also package dist/PyPOLAR into a .deb installer (requires dpkg-deb).",
    )
    parser.add_argument(
        "--license-rtf",
        action="store_true",
        help="Generate installer/LICENSE.rtf (Template 4 with PyPOLAR logo) and exit.",
    )
    parser.add_argument(
        "--max-macos-version",
        default=None,
        metavar="X.Y",
        help="On macOS, verify every bundled Mach-O binary targets <= macOS X.Y (e.g. 12.0).",
    )
    args = parser.parse_args(argv)

    sys.path.insert(0, str(ROOT_DIR))
    from pypolar.config import __version__, __version_date__

    if args.license_rtf:
        rtf_out = generate_installer_license_rtf(
            version=__version__, release_date=__version_date__
        )
        print(f"Generated installer license RTF: {rtf_out}")
        return 0

    problems = validate_assets()
    if problems:
        print("Asset validation failed:", file=sys.stderr)
        for msg in problems:
            print(f"  - {msg}", file=sys.stderr)
        return 1

    if not SPEC_FILE.exists():
        print(f"Spec file not found: {SPEC_FILE}", file=sys.stderr)
        return 1

    print(f"PyPOLAR v{__version__} assets validated cleanly.")
    if args.check:
        return 0

    if args.dmg_only:
        if sys.platform != "darwin":
            print("Error: --dmg-only is only supported on macOS.", file=sys.stderr)
            return 1
        bundle = DIST_DIR / "PyPOLAR.app"
        if not bundle.exists():
            print(
                f"Error: {bundle} not found. Run without --dmg-only first.",
                file=sys.stderr,
            )
            return 1
        dmg = create_macos_dmg(bundle, __version__)
        print(f"Created macOS DMG: {dmg}")
        return 0

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--clean",
        "--noconfirm",
        str(SPEC_FILE),
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT_DIR), check=True)

    if sys.platform == "darwin":
        bundle = DIST_DIR / "PyPOLAR.app"
        if bundle.exists():
            install_macos_document_icons(bundle)
        print(f"Built macOS bundle: {bundle}")
        if args.max_macos_version and bundle.exists():
            compat_issues = verify_macos_bundle_compat(
                bundle, max_macos_version=args.max_macos_version
            )
            if compat_issues:
                print(
                    f"macOS {args.max_macos_version} compatibility check failed "
                    f"({len(compat_issues)} issue(s)):",
                    file=sys.stderr,
                )
                for msg in compat_issues[:25]:
                    print(f"  - {msg}", file=sys.stderr)
                return 1
            print(
                f"Verified macOS {args.max_macos_version} binary compatibility cleanly."
            )
        if args.dmg and bundle.exists():
            dmg = create_macos_dmg(bundle, __version__)
            print(f"Created macOS DMG: {dmg}")
        if args.zip and bundle.exists():
            zf = create_zip_archive(bundle, __version__)
            print(f"Created ZIP archive: {zf}")
    else:
        bundle = DIST_DIR / "PyPOLAR"
        print(f"Built standalone directory: {bundle}")
        if sys.platform.startswith("win") and resolve_license_file().is_file():
            rtf_out = generate_installer_license_rtf(
                version=__version__, release_date=__version_date__
            )
            print(f"Generated Windows installer license RTF: {rtf_out}")
        if args.zip and bundle.exists():
            zf = create_zip_archive(bundle, __version__)
            print(f"Created ZIP archive: {zf}")
        if sys.platform.startswith("linux") and bundle.exists():
            if args.deb:
                deb = create_linux_deb(bundle, __version__)
                print(f"Created Linux DEB package: {deb}")
            if args.appimage:
                appimg = create_linux_appimage(bundle, __version__)
                print(f"Created Linux AppImage: {appimg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
