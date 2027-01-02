"""Unit tests for frozen-bundle path resolution and PyInstaller packaging config."""

from __future__ import annotations

import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from installer.build_app import (
    DMG_VOLUME_NAME,
    DMG_WINDOW_SIZE,
    SPEC_FILE,
    build_finder_applescript,
    generate_dmg_background,
    stage_macos_dmg_dir,
    validate_assets,
)
from pypolar.config import PACKAGE_DIR, resolve_package_dir


class TestPackaging(unittest.TestCase):
    def test_resolve_package_dir_source_mode(self) -> None:
        self.assertEqual(resolve_package_dir(), PACKAGE_DIR)
        self.assertTrue((PACKAGE_DIR / "config.py").exists())

    def test_resolve_package_dir_frozen_meipass_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundled_pkg = Path(tmp) / "pypolar"
            bundled_pkg.mkdir()
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "_MEIPASS", tmp, create=True),
            ):
                self.assertEqual(resolve_package_dir(), bundled_pkg)

    def test_pypolar_spec_parses_and_bundles_required_assets(self) -> None:
        spec_source = SPEC_FILE.read_text(encoding="utf-8")
        ast.parse(spec_source, filename=str(SPEC_FILE))
        for asset_dir in (
            "pypolar/icons",
            "pypolar/fonts",
            "pypolar/diskcones",
            "pypolar/calibration",
        ):
            self.assertIn(asset_dir, spec_source)
        self.assertIn("PySide6", spec_source)
        self.assertIn("PyPOLAR.app", spec_source)
        # Verify macOS document icon declarations for .pyroi, .pyreg, .pyfig
        self.assertIn("UTExportedTypeDeclarations", spec_source)
        self.assertIn('"CFBundleTypeIconSystemGenerated": 0', spec_source)
        for stem in ("pyroi", "pyreg", "pyfig"):
            self.assertIn(f'"CFBundleTypeIconFile": "{stem}"', spec_source)
            self.assertIn(f'"UTTypeIconFile": "{stem}"', spec_source)

    def test_macos_document_icons_and_windows_installer_associations(self) -> None:
        from installer.build_app import install_macos_document_icons

        with tempfile.TemporaryDirectory() as tmp:
            fake_app = Path(tmp) / "PyPOLAR.app"
            installed = install_macos_document_icons(fake_app, pkg_dir=PACKAGE_DIR)
            names = sorted(p.name for p in installed)
            self.assertEqual(names, ["pyfig.icns", "pyreg.icns", "pyroi.icns"])
            for icon_path in installed:
                self.assertTrue(icon_path.exists())
                self.assertEqual(icon_path.parent, fake_app / "Contents" / "Resources")
                self.assertGreater(icon_path.stat().st_size, 1024)

        iss_path = SPEC_FILE.parent / "windows_installer.iss"
        self.assertTrue(iss_path.exists())
        iss_text = iss_path.read_text(encoding="utf-8")
        self.assertIn("ChangesAssociations=yes", iss_text)
        for ext, ico in (
            (".pyroi", "pyroi.ico"),
            (".pyreg", "pyreg.ico"),
            (".pyfig", "pyfig.ico"),
        ):
            self.assertIn(ext, iss_text)
            self.assertIn(ico, iss_text)

    def test_linux_appimage_deb_staging_and_release_workflow(self) -> None:
        from installer.build_app import (
            LINUX_APP_ID,
            LINUX_DEVELOPER_ID,
            stage_linux_appdir,
            stage_linux_deb_dir,
        )
        from installer.publish_pypi import ROOT_DIR

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_bundle = root / "PyPOLAR"
            fake_bundle.mkdir()
            exe = fake_bundle / "PyPOLAR"
            exe.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")

            # 1. AppImage AppDir layout
            appdir = stage_linux_appdir(
                fake_bundle, root / "PyPOLAR.AppDir", pkg_dir=PACKAGE_DIR
            )
            self.assertTrue((appdir / "AppRun").exists())
            self.assertTrue((appdir / f"{LINUX_APP_ID}.desktop").exists())
            self.assertTrue(
                (appdir / "usr" / "share" / "applications" / f"{LINUX_APP_ID}.desktop").exists()
            )
            appdata_path = (
                appdir / "usr" / "share" / "metainfo" / f"{LINUX_APP_ID}.appdata.xml"
            )
            self.assertTrue(appdata_path.exists())
            appdata_xml = appdata_path.read_text(encoding="utf-8")
            self.assertIn(f"<id>{LINUX_APP_ID}</id>", appdata_xml)
            self.assertIn(
                f'<launchable type="desktop-id">{LINUX_APP_ID}.desktop</launchable>',
                appdata_xml,
            )
            self.assertIn(f'<developer id="{LINUX_DEVELOPER_ID}">', appdata_xml)
            self.assertNotIn("<developer_name>", appdata_xml)
            self.assertTrue((appdir / "pypolar.png").exists())
            self.assertTrue((appdir / ".DirIcon").exists())
            self.assertTrue((appdir / "usr" / "lib" / "pypolar" / "PyPOLAR").exists())
            for mime_icon in (
                "application-x-pypolar-roi",
                "application-x-pypolar-registration",
                "application-x-pypolar-figure",
            ):
                self.assertTrue(
                    (appdir / "usr" / "share" / "mime" / "packages" / f"{mime_icon}.xml").exists()
                )
                self.assertTrue(
                    (
                        appdir
                        / "usr"
                        / "share"
                        / "icons"
                        / "hicolor"
                        / "256x256"
                        / "mimetypes"
                        / f"{mime_icon}.png"
                    ).exists()
                )

            # 2. Debian .deb package tree
            deb_root = stage_linux_deb_dir(
                fake_bundle,
                root / "pypolar_3.0.0_amd64",
                version="3.0.0",
                pkg_dir=PACKAGE_DIR,
                deb_arch="amd64",
            )
            control = (deb_root / "DEBIAN" / "control").read_text(encoding="utf-8")
            self.assertIn("Package: pypolar", control)
            self.assertIn("Version: 3.0.0", control)
            self.assertIn("Architecture: amd64", control)
            self.assertTrue((deb_root / "DEBIAN" / "postinst").exists())
            self.assertTrue((deb_root / "DEBIAN" / "postrm").exists())
            self.assertTrue((deb_root / "usr" / "bin" / "pypolar").is_symlink())
            self.assertEqual(
                os.readlink(deb_root / "usr" / "bin" / "pypolar"),
                "/opt/pypolar/PyPOLAR",
            )
            self.assertTrue(
                (deb_root / "usr" / "share" / "applications" / f"{LINUX_APP_ID}.desktop").exists()
            )
            self.assertTrue(
                (
                    deb_root
                    / "usr"
                    / "share"
                    / "metainfo"
                    / f"{LINUX_APP_ID}.appdata.xml"
                ).exists()
            )
            self.assertTrue(
                (
                    deb_root
                    / "usr"
                    / "share"
                    / "icons"
                    / "hicolor"
                    / "256x256"
                    / "apps"
                    / "pypolar.png"
                ).exists()
            )

        # 3. Multi-OS GitHub Actions release workflow (at project root or repo parent root)
        wf_dir = (
            ROOT_DIR / ".github" / "workflows"
            if (ROOT_DIR / ".github" / "workflows").is_dir()
            else ROOT_DIR.parent / ".github" / "workflows"
        )
        wf = wf_dir / "release-installers.yml"
        self.assertTrue(wf.exists(), f"Missing workflow at {wf}")
        wf_text = wf.read_text(encoding="utf-8")
        for token in (
            "macos-latest",
            "macos-15-intel",
            "windows-latest",
            "ubuntu-latest",
            "--dmg",
            "--deb --appimage",
            "windows_installer.iss",
            "gh release upload",
            "PyPOLAR-*-macOS-*.dmg",
            "PyPOLAR-*-Windows-Setup.exe",
            "PyPOLAR-*-Linux-*.deb",
            "PyPOLAR-*-Linux-*.AppImage",
        ):
            self.assertIn(token, wf_text)

    def test_embedded_pdf_documentation_bundled_and_opened(self) -> None:
        from pypolar.config import PDF_DOC_PATH, URL_PDF
        from pypolar.ui import platform_integration as pi

        self.assertTrue(PDF_DOC_PATH.exists())
        self.assertGreater(PDF_DOC_PATH.stat().st_size, 10_000)

        spec_source = SPEC_FILE.read_text(encoding="utf-8")
        self.assertIn("PyPOLAR_documentation.pdf", spec_source)
        pyproject_text = (SPEC_FILE.parent.parent / "pyproject.toml").read_text(
            encoding="utf-8"
        )
        self.assertIn("PyPOLAR_documentation.pdf", pyproject_text)

        # Verify local embedded PDF opens via file:// URI (including when called
        # with Qt's QPushButton.clicked / QAction.triggered bool argument `False`)
        opened_urls = []
        with (
            patch.object(pi, "OS_NAME", "Linux"),
            patch.object(
                pi.webbrowser,
                "open",
                side_effect=lambda u, new=2: (opened_urls.append(u), True)[1],
            ),
        ):
            pi.open_pdf_guide(PDF_DOC_PATH)
            pi.open_pdf_guide(False)  # type: ignore[arg-type]
        self.assertEqual(len(opened_urls), 2)
        for u in opened_urls:
            self.assertTrue(u.startswith("file://"))
            self.assertTrue(u.endswith("PyPOLAR_documentation.pdf"))

        # Verify missing PDF falls back cleanly to URL_PDF
        fallback_urls = []
        with patch.object(pi, "open_web", side_effect=fallback_urls.append):
            pi.open_pdf_guide(Path("/nonexistent/missing_guide.pdf"))
        self.assertEqual(fallback_urls, [URL_PDF])

    def test_register_file_associations_overwrites_existing_icons_all_os(self) -> None:
        from pypolar.ui import platform_integration as pi

        # 1. macOS: forces lsregister -f on enclosing .app bundle
        with tempfile.TemporaryDirectory() as tmp:
            fake_app = Path(tmp) / "PyPOLAR.app"
            fake_exe = fake_app / "Contents" / "MacOS" / "PyPOLAR"
            fake_exe.parent.mkdir(parents=True)
            fake_exe.write_text("", encoding="utf-8")
            fake_lsreg = Path(tmp) / "lsregister"
            fake_lsreg.write_text("", encoding="utf-8")

            cmds = []
            with (
                patch.object(pi, "OS_NAME", "Darwin"),
                patch.object(pi, "MACOS_LSREGISTER", fake_lsreg),
                patch.object(pi, "_find_enclosing_macos_app", return_value=fake_app),
                patch.object(
                    pi.subprocess,
                    "run",
                    side_effect=lambda cmd, **kw: cmds.append(cmd),
                ),
            ):
                pi.register_file_associations(None)
            self.assertEqual(
                cmds,
                [
                    [str(fake_lsreg), "-f", str(fake_app)],
                    ["qlmanage", "-r"],
                    ["qlmanage", "-r", "cache"],
                ],
            )

        # 2. Linux: overwrites pre-existing stale PNG icons & refreshes gtk icon cache
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            stale = (
                fake_home
                / ".local/share/icons/hicolor/256x256/mimetypes/application-x-pypolar-roi.png"
            )
            stale.parent.mkdir(parents=True, exist_ok=True)
            stale.write_bytes(b"OLD_STALE_ICON")

            linux_cmds = []
            with (
                patch.object(pi, "OS_NAME", "Linux"),
                patch.object(Path, "home", return_value=fake_home),
                patch.object(
                    pi.subprocess,
                    "run",
                    side_effect=lambda cmd, **kw: linux_cmds.append(cmd),
                ),
            ):
                pi.register_file_associations(None)

            self.assertNotEqual(stale.read_bytes(), b"OLD_STALE_ICON")
            self.assertGreater(stale.stat().st_size, 100)
            self.assertTrue(
                any(c[0] == "gtk-update-icon-cache" and "-f" in c for c in linux_cmds)
            )

    def test_validate_assets_passes_for_workspace_and_flags_empty_dir(self) -> None:
        self.assertEqual(validate_assets(PACKAGE_DIR), [])
        with tempfile.TemporaryDirectory() as tmp:
            problems = validate_assets(Path(tmp))
            self.assertGreaterEqual(len(problems), 4)

    def test_stage_macos_dmg_dir_includes_app_and_applications_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_app = root / "PyPOLAR.app"
            (fake_app / "Contents" / "MacOS").mkdir(parents=True)
            (fake_app / "Contents" / "MacOS" / "PyPOLAR").write_text("#!/bin/sh\n")
            os.symlink("PyPOLAR", fake_app / "Contents" / "MacOS" / "PyPOLAR-link")

            staging = root / "dmg_stage"
            stage_macos_dmg_dir(fake_app, staging, version="3.0.0")

            staged_app = staging / "PyPOLAR.app"
            self.assertTrue(staged_app.is_dir())
            self.assertTrue(
                (staged_app / "Contents" / "MacOS" / "PyPOLAR-link").is_symlink()
            )
            apps_link = staging / "Applications"
            self.assertTrue(apps_link.is_symlink())
            self.assertEqual(os.readlink(apps_link), "/Applications")

            bg_file = staging / ".background" / "background.png"
            self.assertTrue(bg_file.exists())
            from PIL import Image

            with Image.open(bg_file) as im:
                self.assertEqual(im.size, DMG_WINDOW_SIZE)

            vol_icon = staging / ".VolumeIcon.icns"
            self.assertTrue(vol_icon.exists())
            self.assertGreater(vol_icon.stat().st_size, 1024)

    def test_dmg_background_and_finder_applescript(self) -> None:
        from PIL import Image
        from installer.build_app import DMG_APP_POS, DMG_APPS_POS

        with tempfile.TemporaryDirectory() as tmp:
            bg_path = Path(tmp) / "bg.png"
            generate_dmg_background(bg_path, version="3.0.0")
            self.assertTrue(bg_path.exists())
            self.assertGreater(bg_path.stat().st_size, 1024)
            with Image.open(bg_path) as im:
                # Outer canvas stays dark charcoal
                r, g, b = im.getpixel((12, 12))[:3]
                self.assertLessEqual(max(r, g, b), 60)
                # Drop-zone cards behind Finder's black "PyPOLAR" and "Applications" labels are light
                for cx, cy in (DMG_APP_POS, DMG_APPS_POS):
                    cr, cg, cb = im.getpixel((cx, cy + 62))[:3]
                    self.assertGreaterEqual(min(cr, cg, cb), 220)

        script = build_finder_applescript()
        self.assertIn(f'tell disk "{DMG_VOLUME_NAME}"', script)
        self.assertIn(".background:background.png", script)
        self.assertIn('item "PyPOLAR.app"', script)
        self.assertIn('item "Applications"', script)

    def test_pypi_release_metadata_and_workflows_are_valid(self) -> None:
        import zipfile
        from installer.publish_pypi import (
            ROOT_DIR,
            inspect_wheel_contents,
            read_pyproject_metadata,
            validate_release_metadata,
        )
        from pypolar.config import __version__

        self.assertEqual(validate_release_metadata(), [])
        self.assertEqual(validate_release_metadata(expected_tag=f"v{__version__}"), [])
        self.assertTrue(validate_release_metadata(expected_tag="v0.0.1"))

        meta = read_pyproject_metadata()
        self.assertEqual(meta["project"]["name"], "Polarimetry")
        self.assertEqual(meta["project"]["version"], __version__)
        scripts = meta["project"].get("scripts", {})
        self.assertIn("pypolar", scripts)
        self.assertEqual(
            len(scripts),
            len({name.lower() for name in scripts}),
            "Console scripts must be unique case-insensitively (macOS/Windows safety)",
        )

        wf_dir = (
            ROOT_DIR / ".github" / "workflows"
            if (ROOT_DIR / ".github" / "workflows").is_dir()
            else ROOT_DIR.parent / ".github" / "workflows"
        )
        publish_wf = wf_dir / "publish-pypi.yml"
        ci_wf = wf_dir / "ci.yml"
        self.assertTrue(publish_wf.exists(), f"Missing workflow at {publish_wf}")
        self.assertTrue(ci_wf.exists(), f"Missing workflow at {ci_wf}")
        wf_text = publish_wf.read_text(encoding="utf-8")
        self.assertIn("pypa/gh-action-pypi-publish@release/v1", wf_text)
        self.assertIn("id-token: write", wf_text)
        self.assertIn("testpypi", wf_text)

        # Verify wheel inspection flags missing assets & .DS_Store and passes when clean
        with tempfile.TemporaryDirectory() as tmp:
            bad_whl = Path(tmp) / "bad.whl"
            with zipfile.ZipFile(bad_whl, "w") as zf:
                zf.writestr("pypolar/__init__.py", "")
                zf.writestr("pypolar/.DS_Store", "junk")
            bad_problems = inspect_wheel_contents(bad_whl)
            self.assertGreaterEqual(len(bad_problems), 5)

            good_whl = Path(tmp) / "good.whl"
            with zipfile.ZipFile(good_whl, "w") as zf:
                zf.writestr("pypolar/__init__.py", "")
                zf.writestr("pypolar/icons/home.png", b"png")
                zf.writestr("pypolar/fonts/Nunito-Regular.ttf", b"ttf")
                zf.writestr("pypolar/diskcones/Disk.mat", b"mat")
                zf.writestr("pypolar/calibration/k.txt", "1")
                zf.writestr("pypolar/main_icon.ico", b"ico")
                zf.writestr("pypolar/main_icon.icns", b"icns")
                for stem in ("pyroi", "pyreg", "pyfig"):
                    zf.writestr(f"pypolar/icons/{stem}.ico", b"ico")
                    zf.writestr(f"pypolar/icons/{stem}.icns", b"icns")
            self.assertEqual(inspect_wheel_contents(good_whl), [])

    def test_diskutil_image_helpers_parse_size_and_copy_without_symlinks_following(
        self,
    ) -> None:
        from installer.build_app import (
            _copy_staged_contents_to_volume,
            _estimate_dmg_size_mib,
            _parse_attach_output,
        )

        # APFS output from `diskutil image attach`
        apfs_out = (
            "/dev/disk5  \tGUID_partition_scheme\n"
            "/dev/disk5s1\tApple_APFS\n"
            "/dev/disk6  \tApple_APFS_Container\n"
            "/dev/disk6s1\tApple_APFS_Volume    \t/Volumes/PyPOLAR_installer\n"
        )
        dev, mnt = _parse_attach_output(apfs_out)
        self.assertEqual(dev, "/dev/disk5")
        self.assertEqual(mnt, Path("/Volumes/PyPOLAR_installer"))

        # Legacy HFS+ output from `hdiutil attach`
        hfs_out = (
            "/dev/disk4          \tGUID_partition_scheme\n"
            "/dev/disk4s1        \tApple_HFS                      \t/Volumes/PyPOLAR_installer\n"
        )
        dev2, mnt2 = _parse_attach_output(hfs_out)
        self.assertEqual(dev2, "/dev/disk4")
        self.assertEqual(mnt2, Path("/Volumes/PyPOLAR_installer"))

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            vol = Path(tmp) / "vol"
            (stage / "PyPOLAR.app" / "Contents").mkdir(parents=True)
            (stage / "PyPOLAR.app" / "Contents" / "Info.plist").write_text(
                "<plist/>", encoding="utf-8"
            )
            (stage / ".VolumeIcon.icns").write_bytes(b"icns")
            (stage / ".metadata_never_index").write_text("", encoding="utf-8")
            os.symlink("/Applications", stage / "Applications")
            vol.mkdir()

            # Size estimator must not follow /Applications symlink and returns >= 64 MiB
            size_mib = _estimate_dmg_size_mib(stage)
            self.assertGreaterEqual(size_mib, 64)
            self.assertLess(size_mib, 200)

            _copy_staged_contents_to_volume(stage, vol)
            self.assertTrue((vol / "PyPOLAR.app" / "Contents" / "Info.plist").is_file())
            self.assertTrue((vol / "Applications").is_symlink())
            self.assertEqual(os.readlink(vol / "Applications"), "/Applications")
            self.assertTrue((vol / ".metadata_never_index").is_file())
            self.assertFalse((vol / ".VolumeIcon.icns").exists())

    def test_format_shortcut_adapts_to_os(self) -> None:
        from pypolar.ui.platform_integration import format_shortcut

        self.assertEqual(format_shortcut("Ctrl+O", platform_name="darwin"), "Cmd+O")
        self.assertEqual(
            format_shortcut("Ctrl+Shift+W", platform_name="darwin"), "Cmd+Shift+W"
        )
        self.assertEqual(
            format_shortcut("Ctrl+Shift+T", platform_name="darwin"), "Cmd+Shift+T"
        )
        self.assertEqual(format_shortcut("Ctrl+O", platform_name="win32"), "Ctrl+O")
        self.assertEqual(
            format_shortcut("Ctrl+Shift+W", platform_name="linux"), "Ctrl+Shift+W"
        )

    def test_installer_filenames_specify_os_and_macos_architecture(self) -> None:
        from installer.build_app import (
            linux_appimage_filename,
            linux_deb_filename,
            macos_arch_label,
            macos_dmg_filename,
            zip_archive_stem,
        )

        # macOS DMG specifies OS + Silicon / Intel
        self.assertEqual(macos_arch_label(machine="arm64"), "Silicon")
        self.assertEqual(macos_arch_label(machine="aarch64"), "Silicon")
        self.assertEqual(macos_arch_label(machine="x86_64"), "Intel")
        self.assertEqual(macos_arch_label(machine="AMD64"), "Intel")
        self.assertEqual(
            macos_dmg_filename("3.0.0", machine="arm64"),
            "PyPOLAR-3.0.0-macOS-Silicon.dmg",
        )
        self.assertEqual(
            macos_dmg_filename("3.0.0", machine="x86_64"),
            "PyPOLAR-3.0.0-macOS-Intel.dmg",
        )

        # Linux AppImage & DEB specify Linux + architecture
        self.assertEqual(
            linux_appimage_filename("3.0.0", machine="x86_64"),
            "PyPOLAR-3.0.0-Linux-x86_64.AppImage",
        )
        self.assertEqual(
            linux_appimage_filename("3.0.0", machine="aarch64"),
            "PyPOLAR-3.0.0-Linux-aarch64.AppImage",
        )
        self.assertEqual(
            linux_deb_filename("3.0.0", machine="x86_64"),
            "PyPOLAR-3.0.0-Linux-amd64.deb",
        )
        self.assertEqual(
            linux_deb_filename("3.0.0", machine="aarch64"),
            "PyPOLAR-3.0.0-Linux-arm64.deb",
        )

        # Portable ZIP stems specify OS (and Silicon/Intel on macOS)
        self.assertEqual(
            zip_archive_stem("3.0.0", platform_name="darwin", machine="arm64"),
            "PyPOLAR-3.0.0-macOS-Silicon",
        )
        self.assertEqual(
            zip_archive_stem("3.0.0", platform_name="darwin", machine="x86_64"),
            "PyPOLAR-3.0.0-macOS-Intel",
        )
        self.assertEqual(
            zip_archive_stem("3.0.0", platform_name="win32"),
            "PyPOLAR-3.0.0-Windows",
        )
        self.assertEqual(
            zip_archive_stem("3.0.0", platform_name="linux", machine="x86_64"),
            "PyPOLAR-3.0.0-Linux-x86_64",
        )

        # Windows Inno Setup output filename specifies Windows, prompts to accept LICENSE,
        # and expands the wizard window so the full license displays without scrollbars
        iss_text = (SPEC_FILE.parent / "windows_installer.iss").read_text(encoding="utf-8")
        self.assertIn("OutputBaseFilename=PyPOLAR-{#MyAppVersion}-Windows-Setup", iss_text)
        self.assertIn("LicenseFile=..\\LICENSE", iss_text)
        self.assertIn("WizardSizePercent=130,135", iss_text)

    def test_macos_dmg_license_agreement_and_linux_license_bundling(self) -> None:
        import plistlib
        import struct

        from installer.build_app import (
            LINUX_APP_ID,
            LINUX_DEVELOPER_ID,
            _UDIF_KOLY_SIZE,
            _UDIF_XML_LENGTH_POS,
            _UDIF_XML_OFFSET_POS,
            attach_macos_dmg_license,
            resolve_license_file,
            stage_linux_appdir,
            stage_linux_deb_dir,
        )

        lic_file = resolve_license_file()
        self.assertTrue(lic_file.is_file())
        lic_text = lic_file.read_text(encoding="utf-8")
        self.assertIn("BSD 2-Clause License", lic_text)

        # Build a minimal valid UDIF .dmg (data fork + XML plist + 512-byte 'koly' trailer)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dmg = tmp_path / "PyPOLAR-test.dmg"
            data_fork = b"\x00\x01\x02PYPOLAR_DATA_FORK" * 64
            base_plist = plistlib.dumps(
                {"resource-fork": {"blkx": [], "plst": []}},
                fmt=plistlib.FMT_XML,
            )
            trailer = bytearray(_UDIF_KOLY_SIZE)
            trailer[0:4] = b"koly"
            struct.pack_into(">I", trailer, 0x004, 4)
            struct.pack_into(">I", trailer, 0x008, _UDIF_KOLY_SIZE)
            struct.pack_into(">Q", trailer, _UDIF_XML_OFFSET_POS, len(data_fork))
            struct.pack_into(">Q", trailer, _UDIF_XML_LENGTH_POS, len(base_plist))
            dmg.write_bytes(data_fork + base_plist + bytes(trailer))

            attach_macos_dmg_license(dmg, license_path=lic_file, version="3.0.0")

            raw = dmg.read_bytes()
            self.assertEqual(raw[: len(data_fork)], data_fork)
            new_trailer = raw[-_UDIF_KOLY_SIZE:]
            self.assertEqual(new_trailer[:4], b"koly")
            (xml_off,) = struct.unpack_from(">Q", new_trailer, _UDIF_XML_OFFSET_POS)
            (xml_len,) = struct.unpack_from(">Q", new_trailer, _UDIF_XML_LENGTH_POS)
            self.assertEqual(xml_off, len(data_fork))
            self.assertEqual(xml_off + xml_len + _UDIF_KOLY_SIZE, len(raw))

            parsed = plistlib.loads(raw[xml_off : xml_off + xml_len])
            rf = parsed["resource-fork"]
            for key in ("LPic", "STR#", "TEXT", "RTF "):
                self.assertIn(key, rf)
                self.assertEqual(rf[key][0]["ID"], "5000")
            self.assertIn(b"Agree", rf["STR#"][0]["Data"])
            self.assertIn(b"Disagree", rf["STR#"][0]["Data"])
            self.assertIn(b"BSD 2-Clause License", rf["TEXT"][0]["Data"])
            rtf_bytes = rf["RTF "][0]["Data"]
            self.assertIn(b"{\\rtf1", rtf_bytes)
            self.assertIn(b"PyPOLAR", rtf_bytes)
            self.assertIn(b"v3.0.0", rtf_bytes)
            self.assertIn(b"BSD 2-Clause License", rtf_bytes)
            # Template 4 PyPOLAR styling: embedded PNG logo, orange vertical accent bars (no boxes), metadata, disclaimer & footer
            self.assertIn(b"\\pict\\pngblip", rtf_bytes)
            self.assertIn(b"\\red255\\green127\\blue79", rtf_bytes)
            self.assertIn(
                b"\\clbrdrt\\brdrnil\\brdrw0\\clbrdrl\\brdrs\\brdrw45\\brdrcf1"
                b"\\clbrdrb\\brdrnil\\brdrw0\\clbrdrr\\brdrnil\\brdrw0",
                rtf_bytes,
            )
            self.assertIn(b"\\trbrdrt\\brdrnil", rtf_bytes)
            self.assertIn(b"License:", rtf_bytes)
            self.assertIn(b"Released:", rtf_bytes)
            self.assertIn(b"WARRANTY DISCLAIMER", rtf_bytes)
            self.assertIn(b"fresnel.fr/polarimetry", rtf_bytes)
            self.assertIn(b"github.com/cchandre/Polarimetry", rtf_bytes)
            # Paragraphs are reflowed cleanly without hard 78-char line breaks
            self.assertIn(
                b"with or without modification, are permitted provided", rtf_bytes
            )
            # Balanced readable Template 4 sizing with compact vertical layout
            self.assertIn(b"\\vieww9000\\viewh6400", rtf_bytes)
            self.assertIn(b"\\picwgoal760\\pichgoal760", rtf_bytes)
            self.assertIn(b"\\fi-240", rtf_bytes)

            # Standalone installer/LICENSE.rtf helper produces matching Template 4 RTF
            from installer.build_app import generate_installer_license_rtf

            out_rtf = generate_installer_license_rtf(
                tmp_path / "LICENSE.rtf", license_path=lic_file, version="3.0.0"
            )
            self.assertTrue(out_rtf.is_file())
            self.assertEqual(out_rtf.read_bytes(), rtf_bytes)
            # Committed installer/LICENSE.rtf stays in sync with compact layout & version date
            from pypolar.config import __version_date__

            committed_rtf = SPEC_FILE.parent / "LICENSE.rtf"
            committed_bytes = committed_rtf.read_bytes()
            self.assertIn(b"\\vieww9000\\viewh6400", committed_bytes)
            self.assertIn(b"\\picwgoal760\\pichgoal760", committed_bytes)
            self.assertIn(__version_date__.encode("ascii"), committed_bytes)

            # Linux AppDir and DEB staging bundle the license file and AppStream metadata
            import xml.etree.ElementTree as ET

            fake_bundle = tmp_path / "PyPOLAR"
            fake_bundle.mkdir()
            (fake_bundle / "PyPOLAR").write_bytes(b"bin")
            appdir = stage_linux_appdir(fake_bundle, tmp_path / "AppDir", version="3.0.0")
            self.assertTrue((appdir / "usr" / "share" / "doc" / "pypolar" / "LICENSE").is_file())
            appdir_meta = appdir / "usr" / "share" / "metainfo" / f"{LINUX_APP_ID}.appdata.xml"
            self.assertTrue(appdir_meta.is_file())
            meta_xml = appdir_meta.read_text(encoding="utf-8")
            ET.fromstring(meta_xml)
            self.assertIn(f"<id>{LINUX_APP_ID}</id>", meta_xml)
            self.assertIn(
                f'<launchable type="desktop-id">{LINUX_APP_ID}.desktop</launchable>',
                meta_xml,
            )
            self.assertIn(f'<developer id="{LINUX_DEVELOPER_ID}">', meta_xml)
            self.assertIn("<project_license>BSD-2-Clause</project_license>", meta_xml)
            self.assertIn('version="3.0.0"', meta_xml)

            deb_root = stage_linux_deb_dir(fake_bundle, tmp_path / "deb", "3.0.0")
            self.assertTrue((deb_root / "usr" / "share" / "doc" / "pypolar" / "copyright").is_file())
            self.assertTrue((deb_root / "opt" / "pypolar" / "LICENSE").is_file())
            deb_meta = deb_root / "usr" / "share" / "metainfo" / f"{LINUX_APP_ID}.appdata.xml"
            self.assertTrue(deb_meta.is_file())
            ET.fromstring(deb_meta.read_text(encoding="utf-8"))

    def test_bug_report_urls_include_version_and_system_info(self) -> None:
        from urllib.parse import quote

        from pypolar.config import CONTACT_EMAIL, URL_GITHUB, __version__
        from pypolar.ui.platform_integration import (
            _is_browser_app_path,
            build_bug_report_mailto,
            build_github_issue_url,
            build_gmail_compose_url,
            build_outlook_compose_url,
        )

        mailto = build_bug_report_mailto()
        self.assertTrue(mailto.startswith(f"mailto:{CONTACT_EMAIL}?"))
        self.assertIn(__version__, mailto)
        self.assertIn("Python", mailto)
        self.assertIn("%0D%0A", mailto)

        gmail_url = build_gmail_compose_url()
        self.assertTrue(gmail_url.startswith("https://mail.google.com/mail/?view=cm"))
        self.assertIn(quote(CONTACT_EMAIL, safe=""), gmail_url)
        self.assertIn(__version__, gmail_url)
        self.assertIn("Python", gmail_url)

        outlook_url = build_outlook_compose_url()
        self.assertTrue(
            outlook_url.startswith("https://outlook.office.com/mail/deeplink/compose?")
        )
        self.assertIn(quote(CONTACT_EMAIL, safe=""), outlook_url)
        self.assertIn(__version__, outlook_url)
        self.assertIn("Python", outlook_url)

        gh_url = build_github_issue_url()
        self.assertTrue(gh_url.startswith(f"{URL_GITHUB}/issues/new?"))
        self.assertIn(__version__, gh_url)
        self.assertIn("Python", gh_url)

        # Browser vs. dedicated mail app detection
        self.assertTrue(_is_browser_app_path("/Applications/Google Chrome.app"))
        self.assertTrue(_is_browser_app_path("/Applications/Safari.app"))
        self.assertTrue(_is_browser_app_path("/Applications/Firefox.app"))
        self.assertFalse(_is_browser_app_path("/System/Applications/Mail.app"))
        self.assertFalse(_is_browser_app_path("/Applications/Thunderbird.app"))
        self.assertFalse(_is_browser_app_path("/Applications/Microsoft Outlook.app"))

        # When macOS routes mailto: to a browser, _launch_mailto targets Apple Mail directly
        from types import SimpleNamespace
        from unittest import mock

        from pypolar.ui import platform_integration as pi

        calls: list[list[str]] = []

        def _fake_run(cmd, **_kwargs):
            calls.append(list(cmd))
            return SimpleNamespace(returncode=0, stdout="")

        with (
            mock.patch.object(pi, "OS_NAME", "Darwin"),
            mock.patch.object(
                pi, "_get_macos_mailto_handler", return_value="/Applications/Google Chrome.app"
            ),
            mock.patch.object(
                pi, "_find_macos_desktop_mail_app", return_value="/System/Applications/Mail.app"
            ),
            mock.patch.object(pi.subprocess, "run", side_effect=_fake_run),
        ):
            self.assertTrue(pi._launch_mailto(mailto))
            self.assertEqual(
                calls, [["open", "-a", "/System/Applications/Mail.app", mailto]]
            )

        # Clicking "Send Email" in Report Bug directly launches Desktop Mail App (no secondary prompt)
        launched: list[str] = []
        prompt_calls = []

        def _fake_prompt(_parent, **kwargs):
            prompt_calls.append(kwargs.get("title"))
            return "Send Email"

        from PySide6.QtWidgets import QApplication
        from pypolar.ui import widgets as ui_widgets

        QApplication.instance() or QApplication([])
        with (
            mock.patch.object(ui_widgets, "prompt_action", side_effect=_fake_prompt),
            mock.patch.object(
                pi, "_launch_mailto", side_effect=lambda uri: (launched.append(uri), True)[1]
            ),
        ):
            pi.send_bug_report_email(parent=object())
        self.assertEqual(prompt_calls, ["Report Bug"])
        self.assertEqual(len(launched), 1)
        self.assertTrue(launched[0].startswith(f"mailto:{CONTACT_EMAIL}?"))

    def test_audit_regressions_attach_parser_udif_bounds_and_all_platforms(self) -> None:
        import struct

        from installer.build_app import (
            PKG_DIR,
            _UDIF_KOLY_SIZE,
            _UDIF_XML_LENGTH_POS,
            _UDIF_XML_OFFSET_POS,
            _parse_attach_output,
            attach_macos_dmg_license,
            validate_assets,
        )

        # 1. Space-separated (non-tab) attach output falls through to regex cleanly
        space_out = "/dev/disk7s1   Apple_APFS_Volume   /Volumes/PyPOLAR_installer\n"
        dev, mnt = _parse_attach_output(space_out)
        self.assertEqual(dev, "/dev/disk7s1")
        self.assertEqual(mnt, Path("/Volumes/PyPOLAR_installer"))

        # 2. attach_macos_dmg_license rejects non-zero data between XML plist and koly trailer,
        #    while allowing zero-padding (512-byte sector alignment produced by `diskutil image`)
        with tempfile.TemporaryDirectory() as tmp:
            bad_dmg = Path(tmp) / "bad.dmg"
            xml_bytes = b'<?xml version="1.0"?><plist version="1.0"><dict/></plist>'
            extra_data = b"SIGNATURE_DATA" + b"\x00" * 50
            trailer = bytearray(_UDIF_KOLY_SIZE)
            trailer[:4] = b"koly"
            struct.pack_into(">Q", trailer, _UDIF_XML_OFFSET_POS, 0)
            struct.pack_into(">Q", trailer, _UDIF_XML_LENGTH_POS, len(xml_bytes))
            bad_dmg.write_bytes(xml_bytes + extra_data + bytes(trailer))
            with self.assertRaisesRegex(ValueError, "Unexpected non-zero data"):
                attach_macos_dmg_license(bad_dmg)

            padded_dmg = Path(tmp) / "padded.dmg"
            pad_len = (_UDIF_KOLY_SIZE - (len(xml_bytes) % _UDIF_KOLY_SIZE)) % _UDIF_KOLY_SIZE
            padded_dmg.write_bytes(xml_bytes + (b"\x00" * pad_len) + bytes(trailer))
            attach_macos_dmg_license(padded_dmg)
            self.assertEqual(padded_dmg.stat().st_size % _UDIF_KOLY_SIZE, 0)

        # 3. validate_assets(all_platforms=True) checks both macOS and Windows icons
        self.assertEqual(validate_assets(all_platforms=True), [])

        # 4. Windows .ico files stay well under Inno Setup's Setup.e32 resource limit
        for rel in (
            "main_icon.ico",
            "icons/pyroi.ico",
            "icons/pyreg.ico",
            "icons/pyfig.ico",
        ):
            ico_file = PKG_DIR / rel
            self.assertTrue(ico_file.is_file(), f"Missing {ico_file}")
            self.assertLess(
                ico_file.stat().st_size,
                256 * 1024,
                f"{ico_file.name} exceeds Inno Setup's safe icon resource size",
            )

        # 5. create_macos_dmg with diskutil omits invalid `-fs` flag and falls back to hdiutil convert
        from types import SimpleNamespace
        from installer import build_app as ba

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fake_app = tmp_path / "PyPOLAR.app"
            (fake_app / "Contents" / "MacOS").mkdir(parents=True)
            (fake_app / "Contents" / "MacOS" / "PyPOLAR").write_text("#!/bin/sh\n")
            fake_mount = tmp_path / "mount_vol"
            fake_mount.mkdir()
            fake_dist = tmp_path / "dist"
            fake_dist.mkdir()

            recorded_cmds: list[list[str]] = []

            def _fake_run(cmd, **_kwargs):
                cmd_list = [str(c) for c in cmd]
                recorded_cmds.append(cmd_list)
                if cmd_list[:4] == ["diskutil", "image", "create", "from"]:
                    return SimpleNamespace(returncode=64, stdout="", stderr="unsupported")
                if cmd_list[:2] == ["hdiutil", "convert"]:
                    Path(cmd_list[-1]).write_bytes(b"dmg")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with (
                patch.object(ba, "DIST_DIR", fake_dist),
                patch.object(ba, "_supports_diskutil_image", return_value=True),
                patch.object(ba, "_attach_dmg", return_value=("/dev/disk9", fake_mount)),
                patch.object(ba, "_detach_dmg"),
                patch.object(ba, "set_custom_volume_icon"),
                patch.object(ba, "set_custom_file_icon"),
                patch.object(ba, "attach_macos_dmg_license"),
                patch.object(ba.time, "sleep"),
                patch.object(ba.subprocess, "run", side_effect=_fake_run),
            ):
                out_dmg = ba.create_macos_dmg(
                    fake_app, "3.0.1", pkg_dir=PKG_DIR, arch="arm64"
                )
            self.assertTrue(out_dmg.is_file())
            blank_cmds = [
                c for c in recorded_cmds if c[:4] == ["diskutil", "image", "create", "blank"]
            ]
            self.assertEqual(len(blank_cmds), 1)
            self.assertNotIn("-fs", blank_cmds[0])
            self.assertNotIn("--fs", blank_cmds[0])
            self.assertIn("--volumeName", blank_cmds[0])
            self.assertTrue(
                any(c[:2] == ["hdiutil", "convert"] for c in recorded_cmds),
                "Expected fallback to `hdiutil convert` when `diskutil image create from` fails",
            )

        # 6. macOS minimum deployment target & NEWLAPACK compatibility verifier
        self.assertEqual(
            ba._parse_otool_min_macos_version(
                "Load command 9\n  cmd LC_BUILD_VERSION\n  minos 14.0\n  sdk 14.5\n"
            ),
            (14, 0),
        )
        self.assertEqual(
            ba._parse_otool_min_macos_version(
                "Load command 9\n  cmd LC_VERSION_MIN_MACOSX\n  version 10.9\n"
            ),
            (10, 9),
        )
        with tempfile.TemporaryDirectory() as tmp:
            fake_bundle = Path(tmp) / "PyPOLAR.app"
            fw_dir = fake_bundle / "Contents" / "Frameworks"
            fw_dir.mkdir(parents=True)
            bad_so = fw_dir / "_multiarray_umath.so"
            bad_so.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 16)
            good_so = fw_dir / "ok.so"
            good_so.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 16)
            (fw_dir / "readme.txt").write_text("not macho", encoding="utf-8")

            def _fake_compat_run(cmd, **_kwargs):
                cmd_s = [str(c) for c in cmd]
                target = cmd_s[-1]
                if cmd_s[0].endswith("otool"):
                    if target.endswith("_multiarray_umath.so"):
                        return SimpleNamespace(
                            returncode=0,
                            stdout="cmd LC_BUILD_VERSION\n  minos 14.0\n",
                            stderr="",
                        )
                    return SimpleNamespace(
                        returncode=0,
                        stdout="cmd LC_BUILD_VERSION\n  minos 12.0\n",
                        stderr="",
                    )
                if cmd_s[0].endswith("nm"):
                    if target.endswith("_multiarray_umath.so"):
                        return SimpleNamespace(
                            returncode=0,
                            stdout="                 U _cblas_caxpy$NEWLAPACK$ILP64\n",
                            stderr="",
                        )
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with (
                patch.object(ba.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}"),
                patch.object(ba.subprocess, "run", side_effect=_fake_compat_run),
            ):
                issues = ba.verify_macos_bundle_compat(
                    fake_bundle, max_macos_version="12.0", arch="x86_64"
                )
            self.assertEqual(len(issues), 2)
            self.assertTrue(any("requires macOS 14.0" in m for m in issues))
            self.assertTrue(any("$NEWLAPACK$ILP64" in m for m in issues))

        # Release workflow targets macosx_12_0_x86_64 wheels & verifies <= 12.0 on Intel
        wf_dir = (
            SPEC_FILE.parent.parent / ".github" / "workflows"
            if (SPEC_FILE.parent.parent / ".github" / "workflows").is_dir()
            else SPEC_FILE.parent.parent.parent / ".github" / "workflows"
        )
        wf_text = (wf_dir / "release-installers.yml").read_text(encoding="utf-8")
        self.assertIn("macosx_12_0_x86_64", wf_text)
        self.assertIn("--max-macos-version", wf_text)


if __name__ == "__main__":
    unittest.main()
