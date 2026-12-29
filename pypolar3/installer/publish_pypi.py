#!/usr/bin/env python3
"""Build, validate, and upload PyPOLAR (PyPI package ``Polarimetry``) distributions.

Examples (run from the repository root):
    python installer/publish_pypi.py --check
    python installer/publish_pypi.py --build-only
    python installer/publish_pypi.py --testpypi
    python installer/publish_pypi.py --pypi
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import List, Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
PYPROJECT_FILE = ROOT_DIR / "pyproject.toml"
CONFIG_FILE = ROOT_DIR / "pypolar" / "config.py"
DIST_PYPI_DIR = ROOT_DIR / "dist_pypi"

REQUIRED_WHEEL_ASSET_PREFIXES = (
    "pypolar/icons/",
    "pypolar/fonts/",
    "pypolar/diskcones/",
    "pypolar/calibration/",
)


def read_pyproject_metadata(pyproject_path: Path = PYPROJECT_FILE) -> dict:
    """Parse ``[project]`` metadata from ``pyproject.toml`` (Python 3.9+ compatible)."""
    text = pyproject_path.read_text(encoding="utf-8")
    for mod_name in ("tomllib", "tomli"):
        try:
            mod = __import__(mod_name)
            return mod.loads(text)
        except ModuleNotFoundError:
            pass

    # Lightweight fallback for Python 3.9/3.10 without tomli installed
    project: dict = {}
    scripts: dict = {}
    urls: dict = {}
    section = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        m = re.match(r'^([A-Za-z0-9_.-]+)\s*=\s*"([^"]*)"$', line)
        if not m:
            continue
        key, val = m.group(1), m.group(2)
        if section == "project":
            project[key] = val
        elif section == "project.scripts":
            scripts[key] = val
        elif section == "project.urls":
            urls[key] = val
    if scripts:
        project["scripts"] = scripts
    if urls:
        project["urls"] = urls
    return {"project": project}


def read_config_version(config_path: Path = CONFIG_FILE) -> str:
    """Extract ``__version__`` from ``pypolar/config.py``."""
    text = config_path.read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    if not m:
        raise ValueError(f"Could not find __version__ in {config_path}")
    return m.group(1)


def validate_release_metadata(
    *,
    pyproject_path: Path = PYPROJECT_FILE,
    config_path: Path = CONFIG_FILE,
    expected_tag: Optional[str] = None,
) -> List[str]:
    """Return a list of validation errors for PyPI release metadata and assets."""
    problems: List[str] = []
    if not pyproject_path.exists():
        return [f"Missing pyproject.toml at {pyproject_path}"]

    meta = read_pyproject_metadata(pyproject_path)
    project = meta.get("project", {})
    pkg_name = project.get("name", "")
    proj_version = project.get("version", "")

    if not pkg_name:
        problems.append("Missing [project].name in pyproject.toml")
    if not proj_version:
        problems.append("Missing [project].version in pyproject.toml")

    try:
        cfg_version = read_config_version(config_path)
    except Exception as exc:
        problems.append(str(exc))
        cfg_version = ""

    if proj_version and cfg_version and proj_version != cfg_version:
        problems.append(
            f"Version mismatch: pyproject.toml has '{proj_version}', "
            f"but pypolar/config.py has '{cfg_version}'."
        )

    if expected_tag:
        normalized_tag = expected_tag.lstrip("vV")
        if proj_version and normalized_tag != proj_version:
            problems.append(
                f"Release tag '{expected_tag}' does not match package version '{proj_version}'."
            )

    readme = project.get("readme")
    if isinstance(readme, str) and not (pyproject_path.parent / readme).exists():
        problems.append(f"Declared readme file '{readme}' does not exist.")

    sys.path.insert(0, str(ROOT_DIR))
    from installer.build_app import validate_assets

    problems.extend(validate_assets(config_path.parent, all_platforms=True))
    return problems


REQUIRED_WHEEL_ICON_FILES = (
    "pypolar/main_icon.ico",
    "pypolar/main_icon.icns",
    "pypolar/icons/pyroi.ico",
    "pypolar/icons/pyreg.ico",
    "pypolar/icons/pyfig.ico",
    "pypolar/icons/pyroi.icns",
    "pypolar/icons/pyreg.icns",
    "pypolar/icons/pyfig.icns",
)


def inspect_wheel_contents(wheel_path: Path) -> List[str]:
    """Verify a built wheel includes required PyPOLAR assets and excludes junk files."""
    problems: List[str] = []
    with zipfile.ZipFile(wheel_path, "r") as zf:
        names = zf.namelist()
    name_set = set(names)
    for prefix in REQUIRED_WHEEL_ASSET_PREFIXES:
        if not any(n.startswith(prefix) for n in names):
            problems.append(f"Wheel {wheel_path.name} is missing assets under '{prefix}'")
    for icon_rel in REQUIRED_WHEEL_ICON_FILES:
        if icon_rel not in name_set:
            problems.append(f"Wheel {wheel_path.name} is missing required icon '{icon_rel}'")
    junk = [n for n in names if n.endswith(".DS_Store") or "/__pycache__/" in n]
    if junk:
        problems.append(
            f"Wheel {wheel_path.name} contains unwanted files: {', '.join(junk[:5])}"
        )
    return problems


def build_distributions(out_dir: Path = DIST_PYPI_DIR) -> List[Path]:
    """Build clean sdist and wheel into ``out_dir`` and validate them."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [sys.executable, "-m", "build", "--outdir", str(out_dir), str(ROOT_DIR)],
        check=True,
    )
    artifacts = sorted(
        p for p in out_dir.iterdir() if p.suffix in (".whl", ".gz")
    )
    wheels = [p for p in artifacts if p.suffix == ".whl"]
    if not wheels:
        raise RuntimeError(f"No .whl file produced in {out_dir}")
    for whl in wheels:
        wheel_problems = inspect_wheel_contents(whl)
        if wheel_problems:
            raise RuntimeError("\n".join(wheel_problems))

    subprocess.run(
        [sys.executable, "-m", "twine", "check", "--strict", *[str(p) for p in artifacts]],
        check=True,
    )
    return artifacts


def upload_distributions(
    artifacts: Sequence[Path],
    *,
    repository: str = "pypi",
) -> None:
    """Upload built artifacts to PyPI or TestPyPI using ``twine``."""
    cmd = [sys.executable, "-m", "twine", "upload"]
    if repository == "testpypi":
        cmd.extend(["--repository", "testpypi"])
    cmd.extend(str(p) for p in artifacts)
    subprocess.run(cmd, check=True)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate, build, and publish Polarimetry (PyPOLAR) to PyPI."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate metadata, version sync, and bundled assets without building.",
    )
    parser.add_argument(
        "--expected-tag",
        default=None,
        help="Optional git release tag (e.g. v3.0.0) that must match the package version.",
    )
    parser.add_argument(
        "--build-only",
        action="store_true",
        help="Build sdist + wheel into dist_pypi/ and run twine check without uploading.",
    )
    parser.add_argument(
        "--testpypi",
        action="store_true",
        help="Build, validate, and upload to TestPyPI.",
    )
    parser.add_argument(
        "--pypi",
        action="store_true",
        help="Build, validate, and upload to production PyPI.",
    )
    args = parser.parse_args(argv)

    problems = validate_release_metadata(expected_tag=args.expected_tag)
    if problems:
        print("PyPI release validation failed:", file=sys.stderr)
        for item in problems:
            print(f"  - {item}", file=sys.stderr)
        return 1

    meta = read_pyproject_metadata()
    project = meta.get("project", {})
    print(
        f"Validated {project.get('name')} v{project.get('version')} "
        f"(assets and version sync OK)."
    )

    if args.check and not (args.build_only or args.testpypi or args.pypi):
        return 0

    artifacts = build_distributions()
    print("Built and verified distributions:")
    for art in artifacts:
        size_mb = art.stat().st_size / (1024 * 1024)
        print(f"  - {art.name} ({size_mb:.2f} MB)")

    if args.testpypi:
        upload_distributions(artifacts, repository="testpypi")
    elif args.pypi:
        upload_distributions(artifacts, repository="pypi")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
