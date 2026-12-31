"""OS integration for PySide6: bundled fonts, app icon, file associations, menus, and updates."""

from __future__ import annotations

import importlib
import importlib.metadata
import logging
import platform
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple
from urllib.parse import quote

import requests
from packaging import version

from pypolar.config import (
    CONTACT_EMAIL,
    FONTS_DIR,
    ICONS_DIR,
    OS_NAME,
    PACKAGE_DIR,
    PDF_DOC_PATH,
    URL_FRESNEL,
    URL_GITHUB,
    URL_PDF,
    URL_RELEASES_API,
    URL_WIKI,
    __version__,
    __version_date__,
)

logger = logging.getLogger(__name__)

FONT_VARIANTS = (
    "Nunito-Regular.ttf",
    "Nunito-Medium.ttf",
    "Nunito-Bold.ttf",
    "Nunito-Italic.ttf",
)


def _package_version(dist_name: str, module_name: Optional[str] = None) -> str:
    """Return the installed version of ``dist_name`` (source or frozen build)."""
    mod_name = module_name or dist_name
    loaded = sys.modules.get(mod_name)
    if loaded is not None:
        ver = getattr(loaded, "__version__", None)
        if ver:
            return str(ver)
    try:
        return importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        pass
    try:
        mod = importlib.import_module(mod_name)
        ver = getattr(mod, "__version__", None)
        if ver:
            return str(ver)
    except Exception:
        pass
    return "n/a"


def collect_system_info() -> List[Tuple[str, str]]:
    """Collect runtime OS, Python, GUI, and scientific library version pairs."""
    sys_name = platform.system()
    machine = platform.machine() or "unknown"
    if sys_name == "Darwin":
        mac_ver = platform.mac_ver()[0]
        chip = "Apple Silicon" if machine.lower() in ("arm64", "aarch64") else "Intel"
        os_str = (
            f"macOS {mac_ver} ({chip}, {machine})"
            if mac_ver
            else f"macOS ({chip}, {machine})"
        )
    elif sys_name == "Windows":
        os_str = f"Windows {platform.release()} ({machine})"
    else:
        os_str = f"{sys_name} {platform.release()} ({machine})"

    pyside_ver = _package_version("PySide6")
    try:
        from PySide6.QtCore import qVersion

        qt_ver = qVersion()
    except Exception:
        qt_ver = "n/a"
    gui_str = f"PySide6 {pyside_ver} (Qt {qt_ver})"

    dist_mode = "Standalone App" if getattr(sys, "frozen", False) else "Python Package"
    return [
        ("PyPOLAR", f"v{__version__} ({__version_date__})"),
        ("Distribution", dist_mode),
        ("Operating System", os_str),
        ("Python", platform.python_version()),
        ("GUI", gui_str),
        ("NumPy", _package_version("numpy")),
        ("SciPy", _package_version("scipy")),
        ("OpenCV", _package_version("opencv-python", "cv2")),
        ("Matplotlib", _package_version("matplotlib")),
        ("scikit-image", _package_version("scikit-image", "skimage")),
        ("tifffile", _package_version("tifffile")),
    ]


def format_system_info(entries: Optional[Sequence[Tuple[str, str]]] = None) -> str:
    """Format :func:`collect_system_info` as a clean plain-text block for bug reports."""
    rows = list(entries) if entries is not None else collect_system_info()
    return "\n".join(f"{label}: {value}" for label, value in rows)


def format_citation_text() -> str:
    """Return the recommended Materials & Methods citation and reference for PyPOLAR."""
    return (
        "Materials & Methods:\n"
        "Analysis and data representation, including color-coded stick representations "
        "of the measured angles per pixel and histograms, were done with PyPOLAR "
        f"(v{__version__}, RRID:SCR_024681; {URL_GITHUB}).\n\n"
        "Reference:\n"
        "Silva Martins, C., Iv, F., Suman, S. K., et al. "
        "\"Genetically encoded reporters of actin filament organization in living cells "
        "and tissues.\" Cell 188(9), 2540\u20132559 (2025)."
    )


def format_shortcut(sequence: str, *, platform_name: Optional[str] = None) -> str:
    """Format a Qt portable shortcut (e.g. ``'Ctrl+Shift+W'``) for display on the active OS.

    On macOS (``darwin``), maps ``Ctrl`` → ``Cmd`` and ``Alt`` → ``Option`` (using
    ASCII text that renders cleanly in the bundled Nunito font across both Qt and
    Matplotlib); on Windows and Linux, preserves ``Ctrl+Shift+...`` notation.
    """
    plat = sys.platform if platform_name is None else platform_name
    parts = [p.strip() for p in sequence.split("+") if p.strip()]
    if not parts:
        return sequence

    if plat == "darwin":
        mod_map = {"ctrl": "Cmd", "alt": "Option", "meta": "Ctrl", "shift": "Shift"}
        return "+".join(mod_map.get(token.lower(), token) for token in parts)

    return "+".join(parts)


def configure_windows_app_id() -> None:
    """Set the Windows taskbar AppUserModelID (Qt handles HiDPI scaling natively)."""
    if not sys.platform.startswith("win"):
        return
    try:
        from ctypes import windll

        windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "fr.cnrs.fresnel.pypolar"
        )
    except Exception as exc:
        logger.debug("Could not set Windows AppUserModelID: %s", exc)


def load_bundled_fonts() -> str:
    """Register bundled Nunito fonts with Qt (``QFontDatabase``) and Matplotlib."""
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as m_font_manager
    from PySide6.QtGui import QFontDatabase

    family_name = "Nunito"
    for variant in FONT_VARIANTS:
        font_path = FONTS_DIR / variant
        if not font_path.exists():
            logger.debug("Font file not found: %s", font_path)
            continue
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        if font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families and "Regular" in variant:
                family_name = families[0]
        try:
            m_font_manager.fontManager.addfont(str(font_path))
        except Exception as exc:
            logger.debug("Matplotlib font registration skipped for %s: %s", variant, exc)

    plt.rcParams["font.sans-serif"] = [family_name, "DejaVu Sans"]
    plt.rcParams["font.family"] = "sans-serif"
    return family_name


MACOS_LSREGISTER = Path(
    "/System/Library/Frameworks/CoreServices.framework/"
    "Frameworks/LaunchServices.framework/Support/lsregister"
)


def _find_enclosing_macos_app(executable: Optional[Path] = None) -> Optional[Path]:
    """Return the enclosing ``.app`` bundle for ``executable`` (or ``sys.executable``)."""
    import sys

    target = Path(executable) if executable is not None else Path(sys.executable)
    try:
        resolved = target.resolve()
    except OSError:
        resolved = target
    for parent in (resolved, *resolved.parents):
        if parent.suffix == ".app" and parent.is_dir():
            return parent
    return None


def register_file_associations(window: Any = None) -> None:
    """Set the application icon and force-refresh OS file associations & document icons."""
    if window is not None:
        from PySide6.QtGui import QIcon

        for icon_name in ("main_icon.icns", "main_icon.ico", "icons/blur_circular.png"):
            candidate = PACKAGE_DIR / icon_name
            if candidate.exists():
                window.setWindowIcon(QIcon(str(candidate)))
                break

    if OS_NAME == "Darwin":
        # Force macOS LaunchServices to re-register the .app bundle and flush
        # QuickLook's thumbnail cache so existing .pyroi / .pyreg / .pyfig icons
        # and thumbnails update even when an older version was cached.
        app_bundle = _find_enclosing_macos_app()
        if app_bundle is not None and MACOS_LSREGISTER.exists():
            for cmd in (
                [str(MACOS_LSREGISTER), "-f", str(app_bundle)],
                ["qlmanage", "-r"],
                ["qlmanage", "-r", "cache"],
            ):
                try:
                    subprocess.run(
                        cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
                except Exception as exc:
                    logger.debug("macOS icon/thumbnail refresh skipped (%s): %s", cmd[0], exc)

    elif OS_NAME == "Windows":
        try:
            import ctypes
            import sys
            import winreg

            specs = (
                (".pyroi", "PyPOLAR.ROI", "PyPOLAR ROI", "pyroi.ico"),
                (".pyreg", "PyPOLAR.Registration", "PyPOLAR Registration", "pyreg.ico"),
                (".pyfig", "PyPOLAR.Figure", "PyPOLAR Figure", "pyfig.ico"),
            )
            open_cmd = (
                f'"{sys.executable}" "%1"'
                if getattr(sys, "frozen", False)
                else f'"{sys.executable}" -m pypolar "%1"'
            )
            # Register under HKCU\Software\Classes so no administrator rights are needed,
            # and overwrite BOTH new ProgIDs and legacy ProgIDs (e.g. "PyPOLAR ROI") so
            # pre-existing Windows associations immediately pick up the updated .ico files.
            classes_root = "Software\\Classes"
            for ext, prog_id, legacy_prog_id, icon in specs:
                icon_path = (ICONS_DIR / icon).resolve()
                icon_value = f"{icon_path},0"

                with winreg.CreateKey(
                    winreg.HKEY_CURRENT_USER, f"{classes_root}\\{ext}"
                ) as key:
                    winreg.SetValue(key, "", winreg.REG_SZ, prog_id)
                with winreg.CreateKey(
                    winreg.HKEY_CURRENT_USER, f"{classes_root}\\{ext}\\OpenWithProgids"
                ) as owp_key:
                    winreg.SetValueEx(owp_key, prog_id, 0, winreg.REG_NONE, b"")

                for pid in (prog_id, legacy_prog_id):
                    with winreg.CreateKey(
                        winreg.HKEY_CURRENT_USER, f"{classes_root}\\{pid}"
                    ) as prog_key:
                        winreg.SetValue(prog_key, "", winreg.REG_SZ, legacy_prog_id)
                    with winreg.CreateKey(
                        winreg.HKEY_CURRENT_USER,
                        f"{classes_root}\\{pid}\\DefaultIcon",
                    ) as icon_key:
                        winreg.SetValue(icon_key, "", winreg.REG_SZ, icon_value)
                    with winreg.CreateKey(
                        winreg.HKEY_CURRENT_USER,
                        f"{classes_root}\\{pid}\\shell\\open\\command",
                    ) as cmd_key:
                        winreg.SetValue(cmd_key, "", winreg.REG_SZ, open_cmd)

            # Notify Windows Explorer immediately so existing file icons refresh without reboot.
            SHCNE_ASSOCCHANGED = 0x08000000
            SHCNF_IDLIST = 0x0000
            ctypes.windll.shell32.SHChangeNotify(
                SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None
            )
        except Exception as exc:
            logger.debug("Windows file association registration skipped: %s", exc)

    elif OS_NAME == "Linux":
        doc_specs = (
            (".pyroi", "application/x-pypolar-roi", "PyPOLAR ROI", "pyroi"),
            (
                ".pyreg",
                "application/x-pypolar-registration",
                "PyPOLAR Registration",
                "pyreg",
            ),
            (".pyfig", "application/x-pypolar-figure", "PyPOLAR Figure", "pyfig"),
        )
        app_name = "PyPOLAR"
        icon_dir = Path.home() / ".local/share/icons"
        hicolor_dir = icon_dir / "hicolor"
        mime_icon_dir = hicolor_dir / "256x256/mimetypes"
        mime_dir = Path.home() / ".local/share/mime/packages"
        apps_dir = Path.home() / ".local/share/applications"
        try:
            icon_dir.mkdir(parents=True, exist_ok=True)
            mime_icon_dir.mkdir(parents=True, exist_ok=True)
            mime_dir.mkdir(parents=True, exist_ok=True)
            for ext, mime, comment, icon_stem in doc_specs:
                mime_icon_name = mime.replace("/", "-")
                src = ICONS_DIR / f"{icon_stem}.png"
                if src.exists():
                    for dst in (
                        icon_dir / f"{icon_stem}.png",
                        mime_icon_dir / f"{mime_icon_name}.png",
                    ):
                        if dst.is_symlink() or dst.exists():
                            dst.unlink()
                        shutil.copyfile(src, dst)

                xml_path = mime_dir / f"{mime_icon_name}.xml"
                xml_path.write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
                    f'  <mime-type type="{mime}">\n'
                    f"    <comment>{comment}</comment>\n"
                    f'    <icon name="{mime_icon_name}"/>\n'
                    f'    <glob pattern="*{ext}"/>\n'
                    "  </mime-type>\n"
                    "</mime-info>\n",
                    encoding="utf-8",
                )

            mimes = tuple(mime for _, mime, _, _ in doc_specs)
            apps_dir.mkdir(parents=True, exist_ok=True)
            desktop_file = apps_dir / f"{app_name.lower()}.desktop"
            desktop_file.write_text(
                "[Desktop Entry]\n"
                f"Name={app_name}\n"
                f"Exec={app_name.lower()} %f\n"
                f"MimeType={';'.join(mimes)};\n"
                "Icon=pyroi\n"
                "Type=Application\n"
                "Categories=Science;Education;\n",
                encoding="utf-8",
            )
            for cmd in (
                ["update-mime-database", str(Path.home() / ".local/share/mime")],
                ["update-desktop-database", str(apps_dir)],
                ["gtk-update-icon-cache", "-f", "-t", str(hicolor_dir)],
            ):
                subprocess.run(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
        except Exception as exc:
            logger.debug("Linux file association registration skipped: %s", exc)


def open_web(url: str) -> None:
    """Open ``url`` in the default browser, logging any errors."""
    try:
        webbrowser.open(url, new=2)
    except Exception as exc:
        logger.error("Failed to open browser for %s: %s", url, exc)


def open_pdf_guide(pdf_path: Optional[Path] = None) -> None:
    """Open the embedded PyPOLAR PDF documentation in the user's web browser.

    Falls back to ``URL_PDF`` if the bundled local PDF file cannot be found.
    Accepts (and ignores) non-path Qt signal arguments such as ``bool`` from
    ``QPushButton.clicked`` or ``QAction.triggered``.
    """
    target = Path(pdf_path) if isinstance(pdf_path, (str, Path)) else PDF_DOC_PATH
    if not target.exists():
        open_web(URL_PDF)
        return

    resolved = target.resolve()
    uri = resolved.as_uri()
    if OS_NAME == "Darwin":
        try:
            # Resolve the user's default web browser (https handler) so macOS opens
            # the local PDF in the browser rather than redirecting to Preview.
            jxa = (
                'ObjC.import("AppKit");'
                'var ws = $.NSWorkspace.sharedWorkspace;'
                'var u = ws.URLForApplicationToOpenURL('
                '$.NSURL.URLWithString("https://example.com"));'
                'u && !u.isNil() ? u.path.js : "";'
            )
            res = subprocess.run(
                ["osascript", "-l", "JavaScript", "-e", jxa],
                capture_output=True,
                text=True,
                check=False,
            )
            browser_app = res.stdout.strip()
            if res.returncode == 0 and browser_app and Path(browser_app).exists():
                launch = subprocess.run(
                    ["open", "-a", browser_app, str(resolved)],
                    check=False,
                )
                if launch.returncode == 0:
                    return
        except Exception as exc:
            logger.debug("macOS browser lookup for local PDF failed: %s", exc)

    if not webbrowser.open(uri, new=2):
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl.fromLocalFile(str(resolved)))
        except Exception as exc:
            logger.error("Failed to open PDF guide %s: %s", resolved, exc)


_BROWSER_APP_TOKENS: Tuple[str, ...] = (
    "chrome",
    "safari",
    "firefox",
    "brave",
    "edge",
    "arc",
    "opera",
    "vivaldi",
    "chromium",
    "orion",
    "zen",
    "browser",
)


def _bug_report_subject_and_body() -> Tuple[str, str]:
    """Return plain-text ``(subject, body)`` for a PyPOLAR bug report."""
    subject = f"PyPOLAR v{__version__} - Bug Report"
    body = (
        "Please describe the issue and steps to reproduce:\n\n\n"
        "--- System Information ---\n"
        f"{format_system_info()}\n"
    )
    return subject, body


def build_bug_report_mailto() -> str:
    """Build an RFC-6068 ``mailto:`` URI pre-filled with version subject and system info."""
    subject, body = _bug_report_subject_and_body()
    encoded_subject = quote(subject, safe="")
    encoded_body = quote(body.replace("\n", "\r\n"), safe="")
    return f"mailto:{CONTACT_EMAIL}?subject={encoded_subject}&body={encoded_body}"


def build_gmail_compose_url() -> str:
    """Build a pre-filled Gmail web compose URL including runtime system information."""
    subject, body = _bug_report_subject_and_body()
    return (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={quote(CONTACT_EMAIL, safe='')}"
        f"&su={quote(subject, safe='')}"
        f"&body={quote(body, safe='')}"
    )


def build_outlook_compose_url() -> str:
    """Build a pre-filled Outlook web compose URL including runtime system information."""
    subject, body = _bug_report_subject_and_body()
    return (
        "https://outlook.office.com/mail/deeplink/compose"
        f"?to={quote(CONTACT_EMAIL, safe='')}"
        f"&subject={quote(subject, safe='')}"
        f"&body={quote(body, safe='')}"
    )


def build_github_issue_url() -> str:
    """Build a pre-filled GitHub New Issue URL including runtime system information."""
    title = quote(f"[v{__version__}] ", safe="")
    body = quote(
        "### Description\n\n\n"
        "### Steps to Reproduce\n1. \n2. \n\n"
        "### System Information\n```\n"
        f"{format_system_info()}\n"
        "```\n",
        safe="",
    )
    return f"{URL_GITHUB}/issues/new?title={title}&body={body}"


_MACOS_DESKTOP_MAIL_CANDIDATES: Tuple[Tuple[str, str], ...] = (
    ("com.apple.mail", "/System/Applications/Mail.app"),
    ("com.apple.mail", "/Applications/Mail.app"),
    ("org.mozilla.thunderbird", "/Applications/Thunderbird.app"),
    ("com.microsoft.Outlook", "/Applications/Microsoft Outlook.app"),
    ("com.readdle.SparkDesktop", "/Applications/Spark Desktop.app"),
    ("com.readdle.smartemail-Mac", "/Applications/Spark.app"),
    ("com.mimestream.Mimestream", "/Applications/Mimestream.app"),
)


def _is_browser_app_path(app_path: str) -> bool:
    """Return ``True`` when ``app_path`` refers to a web browser rather than a mail client."""
    name = Path(app_path).stem.lower()
    return any(tok in name for tok in _BROWSER_APP_TOKENS)


def _get_macos_mailto_handler() -> str:
    """Return the macOS application bundle path registered for ``mailto:``, or ``''``."""
    if OS_NAME != "Darwin":
        return ""
    try:
        jxa = (
            'ObjC.import("AppKit");'
            'var ws = $.NSWorkspace.sharedWorkspace;'
            'var u = ws.URLForApplicationToOpenURL('
            '$.NSURL.URLWithString("mailto:test@example.com"));'
            'u && !u.isNil() ? u.path.js : "";'
        )
        res = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", jxa],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception as exc:
        logger.debug("macOS mailto handler lookup failed: %s", exc)
    return ""


def _find_macos_desktop_mail_app() -> Optional[str]:
    """Return an installed macOS desktop mail app path (preferring a running one)."""
    if OS_NAME != "Darwin":
        return None
    known_bids = {bid for bid, _ in _MACOS_DESKTOP_MAIL_CANDIDATES}
    try:
        jxa = (
            'ObjC.import("AppKit");'
            'var apps = $.NSWorkspace.sharedWorkspace.runningApplications;'
            'var out = [];'
            'for (var i = 0; i < apps.count; i++) {'
            '  var a = apps.objectAtIndex(i);'
            '  var bid = a.bundleIdentifier;'
            '  var url = a.bundleURL;'
            '  if (bid && !bid.isNil() && url && !url.isNil()) {'
            '    out.push(bid.js + "\\t" + url.path.js);'
            '  }'
            '}'
            'out.join("\\n");'
        )
        res = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", jxa],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            for line in res.stdout.splitlines():
                if "\t" in line:
                    bid, path = line.split("\t", 1)
                    if bid.strip() in known_bids and Path(path.strip()).exists():
                        return path.strip()
    except Exception as exc:
        logger.debug("macOS running mail app lookup failed: %s", exc)

    for _bid, candidate in _MACOS_DESKTOP_MAIL_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def _launch_mailto(mailto_uri: str, *, allow_browser_handler: bool = False) -> bool:
    """Open a ``mailto:`` URI via the OS desktop mail client without double-encoding."""
    if OS_NAME == "Darwin":
        handler = _get_macos_mailto_handler()
        if handler and not _is_browser_app_path(handler):
            try:
                res = subprocess.run(
                    ["open", mailto_uri],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if res.returncode == 0:
                    return True
            except Exception as exc:
                logger.debug("macOS open failed for mailto: %s", exc)

        # If macOS routes mailto: to a browser (or default open failed), target an
        # installed/running desktop mail app (e.g. Apple Mail) directly via `open -a`.
        mail_app = _find_macos_desktop_mail_app()
        if mail_app is not None:
            try:
                res = subprocess.run(
                    ["open", "-a", mail_app, mailto_uri],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if res.returncode == 0:
                    return True
            except Exception as exc:
                logger.debug(
                    "macOS open -a %s failed for mailto: %s", mail_app, exc
                )

        if not allow_browser_handler:
            return False

    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        qurl = QUrl.fromEncoded(
            mailto_uri.encode("ascii"), QUrl.ParsingMode.StrictMode
        )
        if qurl.isValid() and QDesktopServices.openUrl(qurl):
            return True
    except Exception as exc:
        logger.debug("QDesktopServices.openUrl failed for mailto: %s", exc)

    if OS_NAME == "Windows":
        try:
            import os

            os.startfile(mailto_uri)  # type: ignore[attr-defined]
            return True
        except Exception as exc:
            logger.debug("Windows os.startfile failed for mailto: %s", exc)

    try:
        return bool(webbrowser.open(mailto_uri, new=1))
    except Exception as exc:
        logger.error("Failed to open mail client: %s", exc)
        return False


def send_bug_report_email(parent: Any = None) -> None:
    """Open a bug-report dialog (GitHub Issue, Webmail / Desktop Mail, or Copy Info)."""
    mailto_uri = build_bug_report_mailto()
    if parent is None:
        _launch_mailto(mailto_uri)
        return

    from PySide6.QtWidgets import QApplication

    from pypolar.ui.widgets import _resolve_icon_registry, prompt_action

    icons = _resolve_icon_registry(parent)
    choice = prompt_action(
        parent,
        message=(
            "Report a bug or ask a question about PyPOLAR:\n\n"
            f"\u2022 GitHub Issues: {URL_GITHUB}/issues\n"
            f"\u2022 Email: {CONTACT_EMAIL}\n\n"
            "Your system information will be included automatically."
        ),
        button_labels=("GitHub Issue", "Send Email", "Copy Email & Info", "Cancel"),
        title="Report Bug",
        pixmap=icons.pixmap("mail", size=34),
        primary_label="",
        button_icons={
            "GitHub Issue": icons.get("GitHub", size=18),
            "Send Email": icons.get("mail", size=18),
            "Copy Email & Info": icons.get("copy_table", size=18),
            "Cancel": icons.get("close", size=18),
        },
    )
    if choice == "GitHub Issue":
        open_web(build_github_issue_url())
    elif choice == "Send Email":
        if not _launch_mailto(mailto_uri):
            subject, body = _bug_report_subject_and_body()
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(f"To: {CONTACT_EMAIL}\nSubject: {subject}\n\n{body}")
            prompt_action(
                parent,
                message=(
                    "No desktop email client could be opened.\n\n"
                    f"The recipient ({CONTACT_EMAIL}), subject, and system "
                    "information have been copied to the clipboard so you can "
                    "paste them directly into your mail app or webmail."
                ),
                button_labels=("OK",),
                title="Desktop Mail App Unavailable",
                pixmap=icons.pixmap("mail", size=32),
            )
    elif choice == "Copy Email & Info":
        subject, body = _bug_report_subject_and_body()
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(f"To: {CONTACT_EMAIL}\nSubject: {subject}\n\n{body}")
        if hasattr(parent, "_update_status_bar"):
            parent._update_status_bar(
                f"Copied {CONTACT_EMAIL} and system information to clipboard"
            )


def query_latest_release(
    current_version: str = __version__,
) -> Tuple[Optional[str], Optional[str]]:
    """Query GitHub Releases and return ``(newer_version, error_message)``."""
    try:
        response = requests.get(URL_RELEASES_API, timeout=5)
        response.raise_for_status()
        latest = str(response.json()["tag_name"]).lstrip("vV")
        if version.parse(latest) > version.parse(current_version):
            return latest, None
        return None, None
    except Exception as exc:
        logger.debug("Update check failed: %s", exc)
        return None, str(exc)


def check_for_updates(current_version: str = __version__) -> Optional[str]:
    """Query GitHub Releases and return a newer version string, or ``None``."""
    latest, _error = query_latest_release(current_version)
    return latest


def _present_update_result(
    parent: Any, latest: Optional[str], error: Optional[str]
) -> None:
    """Display the update-check outcome dialog on the Qt main thread."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap

    from pypolar.ui.widgets import prompt_action

    pixmap = QPixmap()
    for name in ("main_icon.icns", "icons/blur_circular-512.png"):
        candidate = PACKAGE_DIR / name
        if candidate.exists():
            pm = QPixmap(str(candidate)).scaled(
                144,
                144,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            pm.setDevicePixelRatio(2.0)
            pixmap = pm
            break

    if latest:
        choice = prompt_action(
            parent,
            message=(
                f"The current version ({__version__}) is outdated.\n"
                f"A new version ({latest}) is available.\n\n"
                "Would you like to open the download page?"
            ),
            button_labels=("Download", "Later"),
            title="Update Available",
            pixmap=pixmap,
            primary_label="",
        )
        if choice == "Download":
            open_web(f"{URL_GITHUB}/releases")
    elif error:
        choice = prompt_action(
            parent,
            message=(
                "Could not check for updates right now.\n"
                "Please check your internet connection or visit the releases page directly.\n\n"
                f"Details: {error}"
            ),
            button_labels=("Open Releases", "OK"),
            title="Check for Updates",
            pixmap=pixmap,
            primary_label="",
        )
        if choice == "Open Releases":
            open_web(f"{URL_GITHUB}/releases")
    else:
        prompt_action(
            parent,
            message=f"You are using the latest version of PyPOLAR (v{__version__}).",
            button_labels=("OK",),
            title="Check for Updates",
            pixmap=pixmap,
        )


def show_update_dialog(parent: Any) -> None:
    """Check GitHub for a newer release asynchronously without blocking the UI thread."""
    from PySide6.QtCore import QThread, Signal

    existing = getattr(parent, "_update_check_worker", None)
    if existing is not None:
        try:
            if existing.isRunning():
                return
        except RuntimeError:
            pass

    class _UpdateCheckWorker(QThread):
        result_ready = Signal(object, object)

        def run(self) -> None:
            latest, err = query_latest_release()
            self.result_ready.emit(latest, err)

    if hasattr(parent, "_update_status_bar"):
        parent._update_status_bar("Checking for PyPOLAR updates...")

    worker = _UpdateCheckWorker(parent)

    def _on_result(latest: Optional[str], error: Optional[str]) -> None:
        if getattr(parent, "_update_check_worker", None) is worker:
            parent._update_check_worker = None
        _present_update_result(parent, latest, error)

    worker.result_ready.connect(_on_result)
    worker.finished.connect(worker.deleteLater)
    parent._update_check_worker = worker
    worker.start()


def show_about_dialog(parent: Any) -> None:
    """Display the cross-platform About PyPOLAR dialog."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout

    from pypolar.ui.widgets import install_close_shortcut

    dlg = QDialog(parent)
    dlg.setWindowTitle("About PyPOLAR")
    dlg.setFixedSize(340, 360)
    install_close_shortcut(dlg)

    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(24, 20, 24, 18)
    layout.setSpacing(10)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

    for name in ("main_icon.icns", "icons/blur_circular-512.png"):
        candidate = PACKAGE_DIR / name
        if candidate.exists():
            pm = QPixmap(str(candidate)).scaled(
                192,
                192,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            pm.setDevicePixelRatio(2.0)
            logo = QLabel(dlg)
            logo.setPixmap(pm)
            logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(logo)
            break

    title = QLabel("PyPOLAR", dlg)
    title.setObjectName("BrandTitle")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(title)

    ver = QLabel(f"Version {__version__} ({__version_date__})", dlg)
    ver.setObjectName("MutedLabel")
    ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(ver)

    info = QLabel(
        "Analysis of polarization-resolved\nmicroscopy data.\n\n"
        "BSD 2-Clause License\nCopyright \u00A9 2021\u20132026, Cristel Chandre\n"
        "All Rights Reserved",
        dlg,
    )
    info.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(info)

    from pypolar.ui.widgets import IconRegistry, apply_uniform_icon_spacing

    icons = getattr(parent, "icons", None)
    if not isinstance(icons, IconRegistry):
        icons = IconRegistry()

    ok_btn = QPushButton("OK", dlg)
    ok_btn.setIcon(icons.get("check_circle", size=18))
    ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    ok_btn.setMinimumWidth(100)
    ok_btn.clicked.connect(dlg.accept)
    layout.addWidget(ok_btn, alignment=Qt.AlignmentFlag.AlignCenter)
    apply_uniform_icon_spacing(dlg)
    dlg.exec()


def setup_menubar(window: Any) -> None:
    """Attach native File, Selection, View, Tools, and Help menus to ``window``."""
    menubar = window.menuBar()
    icons = getattr(window, "icons", None)

    def _ic(stem: str) -> Any:
        return icons.get(stem, size=16) if icons is not None else None

    def _add(menu: Any, text: str, stem: Optional[str] = None) -> Any:
        ic = _ic(stem) if stem else None
        return menu.addAction(ic, text) if ic is not None else menu.addAction(text)

    file_menu = menubar.addMenu("&File")
    act_open_file = _add(file_menu, "Open File...", "photo_fill")
    act_open_file.setShortcut("Ctrl+O")
    act_open_file.triggered.connect(lambda: window.open_file_action("Open file"))

    act_open_folder = _add(file_menu, "Open Folder...", "folder_open")
    act_open_folder.setShortcut("Ctrl+Shift+O")
    act_open_folder.triggered.connect(lambda: window.open_file_action("Open folder"))

    act_open_fig = _add(file_menu, "Open Figure (.pyfig)...", "imagesmode")
    act_open_fig.triggered.connect(lambda: window.open_file_action("Open figure"))

    window.recent_menu = file_menu.addMenu("Open Recent")
    rebuild_recent_menu(window, ())

    file_menu.addSeparator()
    _add(file_menu, "Save Analysis Parameters (.json)...", "save").triggered.connect(
        window.save_preset_dialog
    )
    _add(file_menu, "Load Analysis Parameters (.json)...", "folder_open").triggered.connect(
        window.load_preset_dialog
    )

    file_menu.addSeparator()
    act_quit = _add(file_menu, "Quit", "close")
    act_quit.setShortcut("Ctrl+Q")
    act_quit.triggered.connect(window.close)

    sel_menu = menubar.addMenu("&Selection")
    act_undo_roi = _add(sel_menu, "Undo ROI", "reset")
    act_undo_roi.setShortcut("Ctrl+Z")
    act_undo_roi.setEnabled(False)
    act_undo_roi.triggered.connect(window.undo_roi_action)
    window._act_undo_roi = act_undo_roi

    act_redo_roi = _add(sel_menu, "Redo ROI", "clockwise")
    act_redo_roi.setShortcut("Ctrl+Shift+Z")
    act_redo_roi.setEnabled(False)
    act_redo_roi.triggered.connect(window.redo_roi_action)
    window._act_redo_roi = act_redo_roi

    sel_menu.addSeparator()
    _add(sel_menu, "Add ROI", "roi").triggered.connect(
        lambda _c=False: window.add_roi_callback()
    )
    window._populate_roi_shape_submenu(sel_menu)
    _add(sel_menu, "Specify...", "build").triggered.connect(
        lambda _c=False: window.roi_specify_callback()
    )
    sel_menu.addSeparator()
    _add(sel_menu, "Rotate...", "clockwise").triggered.connect(
        lambda _c=False: window.roi_rotate_dialog_callback()
    )
    _add(sel_menu, "Translate...", "pan").triggered.connect(
        lambda _c=False: window.roi_translate_dialog_callback()
    )
    _add(sel_menu, "Scale...", "crop").triggered.connect(
        lambda _c=False: window.roi_scale_dialog_callback()
    )
    _add(sel_menu, "Enlarge / Shrink...", "zoom").triggered.connect(
        lambda _c=False: window.roi_enlarge_dialog_callback()
    )
    sel_menu.addSeparator()
    _add(sel_menu, "Fit Rectangle", "roi").triggered.connect(
        lambda _c=False: window.roi_fit_rectangle_callback()
    )
    _add(sel_menu, "Fit Ellipse", "roi").triggered.connect(
        lambda _c=False: window.roi_fit_ellipse_callback()
    )
    _add(sel_menu, "Convex Hull", "mask").triggered.connect(
        lambda _c=False: window.roi_convex_hull_callback()
    )
    sel_menu.addSeparator()
    _add(sel_menu, "Duplicate ROI(s)", "copy_table").triggered.connect(
        lambda _c=False: window.roi_duplicate_callback()
    )
    sel_menu.addAction("Select All ROIs").triggered.connect(
        lambda _c=False: window.roi_set_all_selected(True)
    )
    sel_menu.addAction("Select None").triggered.connect(
        lambda _c=False: window.roi_set_all_selected(False)
    )
    _add(sel_menu, "Export ImageJ (.zip / .roi)...", "open_in_new").triggered.connect(
        lambda _c=False: window.roi_export_imagej_callback()
    )
    _add(sel_menu, "Delete All ROIs", "delete_forever").triggered.connect(
        lambda _c=False: window.roi_delete_all_callback()
    )

    view_menu = menubar.addMenu("&View")
    theme_menu = view_menu.addMenu("Theme")
    from PySide6.QtGui import QActionGroup

    theme_group = QActionGroup(window)
    theme_group.setExclusive(True)

    act_dark = _add(theme_menu, "Dark", "moon")
    act_dark.setCheckable(True)
    act_dark.setChecked(getattr(window, "theme_mode", "dark") == "dark")
    act_dark.triggered.connect(lambda _c=False: window.set_theme_mode("dark"))
    theme_group.addAction(act_dark)

    act_light = _add(theme_menu, "Light", "sun")
    act_light.setCheckable(True)
    act_light.setChecked(getattr(window, "theme_mode", "dark") == "light")
    act_light.triggered.connect(lambda _c=False: window.set_theme_mode("light"))
    theme_group.addAction(act_light)

    window._dark_theme_action = act_dark
    window._light_theme_action = act_light

    view_menu.addSeparator()
    act_toggle_sidebar = view_menu.addAction("Show Left Panel")
    act_toggle_sidebar.setCheckable(True)
    act_toggle_sidebar.setChecked(True)
    act_toggle_sidebar.setShortcut("Ctrl+B")
    act_toggle_sidebar.triggered.connect(
        lambda checked=False: window.toggle_sidebar(checked)
    )
    window._act_toggle_sidebar = act_toggle_sidebar

    act_toggle_theme = _add(view_menu, "Toggle Dark / Light Theme", "contrast")
    act_toggle_theme.setShortcut("Ctrl+Shift+T")
    act_toggle_theme.triggered.connect(lambda _c=False: window.toggle_theme_mode())

    tools_menu = menubar.addMenu("&Tools")
    act_run = _add(tools_menu, "Run Analysis", "play")
    act_run.setShortcut("Ctrl+R")
    act_run.triggered.connect(lambda _c=False: window.analysis_callback())
    window._act_run_analysis = act_run

    act_roi_mgr = _add(tools_menu, "ROI Manager", "format_list")
    act_roi_mgr.setShortcut("Ctrl+M")
    act_roi_mgr.triggered.connect(lambda _c=False: window.roimanager_callback())

    _add(tools_menu, "Crop Manager", "crop").triggered.connect(
        lambda _c=False: window.crop_figures_callback()
    )
    act_live_fit = _add(tools_menu, "Live Fit Inspector", "live_fit")
    act_live_fit.setCheckable(True)
    act_live_fit.setShortcut("Ctrl+I")
    act_live_fit.triggered.connect(window.toggle_live_fit_inspector)
    window._act_live_fit = act_live_fit

    _add(tools_menu, "Colorbars...", "palette").triggered.connect(
        lambda _c=False: window.open_colorbar_generator()
    )
    act_calib = _add(tools_menu, "1PF Calibration...", "construction")
    act_calib.triggered.connect(
        lambda _c=False: window.calibration_procedure_callback()
    )
    window._act_calibration = act_calib
    tools_menu.addSeparator()
    act_close_figs = _add(tools_menu, "Close All Figures", "close")
    act_close_figs.setShortcut("Ctrl+Shift+W")
    act_close_figs.triggered.connect(lambda _c=False: window.close_all_figures())

    help_menu = menubar.addMenu("&Help")
    _add(help_menu, "PyPOLAR Website", "web").triggered.connect(
        lambda: open_web(URL_FRESNEL)
    )
    _add(help_menu, "PyPOLAR Help (PDF)", "pdf").triggered.connect(
        lambda _checked=False: open_pdf_guide()
    )
    _add(help_menu, "PyPOLAR Help (Wiki)", "contact_support").triggered.connect(
        lambda: open_web(URL_WIKI)
    )
    help_menu.addAction("Tutorials").triggered.connect(
        lambda: open_web(f"{URL_WIKI}/Tutorials")
    )
    help_menu.addSeparator()
    _add(help_menu, "Check for Updates...", "download").triggered.connect(
        lambda: show_update_dialog(window)
    )
    _add(help_menu, "About PyPOLAR", "blur_circular").triggered.connect(
        lambda: show_about_dialog(window)
    )


def rebuild_recent_menu(window: Any, recent_paths: Sequence[str]) -> None:
    """Populate the ``File → Open Recent`` submenu from ``recent_paths``."""
    menu = getattr(window, "recent_menu", None)
    if menu is None:
        return
    menu.clear()

    if not recent_paths:
        empty_act = menu.addAction("No recent files")
        empty_act.setEnabled(False)
        return

    icons = getattr(window, "icons", None)
    for raw_path in recent_paths:
        path = Path(raw_path)
        is_dir = path.is_dir()
        if is_dir:
            label = f"{path.name}/   ({path.parent})"
            icon_stem = "folder_open"
        elif path.suffix.lower() == ".pyfig":
            label = f"{path.name}   ({path.parent.name})"
            icon_stem = "imagesmode"
        else:
            label = f"{path.name}   ({path.parent.name})"
            icon_stem = "photo_fill"

        action = (
            menu.addAction(icons.get(icon_stem, size=18), label)
            if icons is not None
            else menu.addAction(label)
        )
        action.setToolTip(str(path))
        action.triggered.connect(
            lambda _checked=False, p=path: window.open_recent_path(p)
        )

    menu.addSeparator()
    clear_act = menu.addAction("Clear Recent")
    clear_act.triggered.connect(window.clear_recent_paths)
