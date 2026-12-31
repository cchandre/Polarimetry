#!/usr/bin/env python3
"""Generate ``pypolar/PyPOLAR_documentation.pdf`` directly from ``Polarimetry.wiki``.

Reads the GitHub Wiki Markdown pages in the order defined by ``_Sidebar.md``,
converts Markdown + GitHub Alerts + tables + LaTeX math + local repo/wiki images
into a self-contained styled HTML document (no extra third-party Markdown
packages required), and prints it to PDF via PySide6 ``QWebEnginePage.printToPdf``
(with a ``QTextDocument`` / ``QPrinter`` fallback if QtWebEngine is unavailable).

Usage:
    python docs/build_docs_pdf.py
    python docs/build_docs_pdf.py --wiki-dir /path/to/Polarimetry.wiki
    python docs/build_docs_pdf.py --output pypolar/PyPOLAR_documentation.pdf --html-out /tmp/docs.html
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import mimetypes
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import unquote

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import matplotlib.pyplot as plt
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT_DIR.parent
PKG_DIR = ROOT_DIR / "pypolar"
OUTPUT_PDF = PKG_DIR / "PyPOLAR_documentation.pdf"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pypolar.config import __version__, __version_date__

_WIKI_RAW_PREFIXES = (
    "https://raw.githubusercontent.com/cchandre/Polarimetry/master/",
    "https://raw.githubusercontent.com/cchandre/Polarimetry/main/",
)
_WIKI_WEB_PREFIX = "https://github.com/cchandre/Polarimetry/wiki/"
_TUTORIAL_VIDEO_BASE = (
    "https://raw.githubusercontent.com/cchandre/Polarimetry/master/tutorials/"
)

_SHIELD_COLOR_MAP: Dict[str, str] = {
    "orange": "#FF7F4F",
    "blue": "#1E75C9",
    "brightgreen": "#2EA44F",
    "green": "#2E8B57",
    "yellowgreen": "#97CA00",
    "yellow": "#DFB317",
    "red": "#D94A38",
    "lightgrey": "#6C757D",
    "lightgray": "#6C757D",
    "grey": "#6C757D",
    "gray": "#6C757D",
    "purple": "#7B52AB",
}


@dataclass(frozen=True)
class WikiPage:
    """Single Markdown page loaded from ``Polarimetry.wiki``."""

    path: Path
    slug: str
    sidebar_title: str
    heading_title: str
    markdown: str


def _normalize_key(name: str) -> str:
    """Normalize a wiki page name/stem for case- and dash-insensitive lookup."""
    text = unquote(name).strip()
    if text.lower().endswith(".md"):
        text = text[:-3]
    # Normalize Unicode hyphens/dashes and spaces/underscores to ASCII '-'
    text = re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2212_\s]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text.lower()


def _slugify(text: str) -> str:
    """Create a GitHub-style anchor slug from heading or page text."""
    # Strip HTML tags, LaTeX math delimiters, backticks, and markdown emphasis
    cleaned = re.sub(r"<[^>]+>", "", text)
    cleaned = re.sub(r"\$`([^`]+)`\$", r"\1", cleaned)
    cleaned = re.sub(r"\$([^$]+)\$", r"\1", cleaned)
    cleaned = cleaned.replace("`", "")
    cleaned = re.sub(r"[*_~]", "", cleaned)
    cleaned = unquote(cleaned).strip().lower()
    cleaned = re.sub(r"[^\w\s-]", "", cleaned, flags=re.UNICODE)
    cleaned = re.sub(r"[\s-]+", "-", cleaned).strip("-")
    return cleaned or "section"


def resolve_wiki_dir(wiki_dir: Optional[Path] = None) -> Path:
    """Locate the local ``Polarimetry.wiki`` directory."""
    candidates: List[Path] = []
    if wiki_dir is not None:
        candidates.append(Path(wiki_dir).expanduser())
    env_dir = os.environ.get("PYPOLAR_WIKI_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    candidates.extend(
        [
            REPO_ROOT.parent / "Polarimetry.wiki",
            REPO_ROOT / "Polarimetry.wiki",
            ROOT_DIR / "Polarimetry.wiki",
        ]
    )
    for cand in candidates:
        resolved = cand.resolve()
        if resolved.is_dir() and (
            (resolved / "Home.md").is_file() or (resolved / "_Sidebar.md").is_file()
        ):
            return resolved
    searched = "\n  - ".join(str(c) for c in candidates)
    raise FileNotFoundError(
        "Could not locate Polarimetry.wiki. Searched:\n"
        f"  - {searched}\n"
        "Pass --wiki-dir /path/to/Polarimetry.wiki or clone "
        "https://github.com/cchandre/Polarimetry.wiki.git next to Polarimetry."
    )


def _extract_first_heading(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        m = re.match(r"^\s*#\s+(.+?)\s*$", line)
        if m:
            raw = m.group(1)
            # Strip HTML tags like <picture>...</picture> and markdown formatting
            plain = re.sub(r"<[^>]+>", "", raw)
            plain = re.sub(r"\$`([^`]+)`\$", r"\1", plain)
            plain = re.sub(r"\$([^$]+)\$", r"\1", plain)
            plain = plain.replace("`", "").replace("**", "").replace("*", "").strip()
            if plain:
                return plain
    return fallback


def _parse_sidebar_entries(sidebar_text: str) -> List[Tuple[str, str]]:
    """Return ordered ``(label, target)`` pairs extracted from ``_Sidebar.md``."""
    entries: List[Tuple[str, str]] = []
    # Match either Markdown links [Label](./Target) (allowing balanced parens) or [[Target]]
    pattern = re.compile(
        r"(?<!\!)\[([^\]]+)\]\(([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\)|\[\[([^\]]+)\]\]"
    )
    for m in pattern.finditer(sidebar_text):
        if m.group(1) is not None and m.group(2) is not None:
            label = re.sub(r"<[^>]+>", "", m.group(1)).strip()
            target = m.group(2).strip()
            if target.startswith(("http://", "https://", "mailto:")):
                if target.startswith(_WIKI_WEB_PREFIX):
                    target = target[len(_WIKI_WEB_PREFIX) :]
                else:
                    continue
            target = target.lstrip("./").split("#", 1)[0]
            if target:
                entries.append((label or target, target))
        elif m.group(3) is not None:
            inner = m.group(3).strip()
            if "|" in inner:
                label, target = (part.strip() for part in inner.split("|", 1))
            else:
                label, target = inner, inner
            if target:
                entries.append((label, target))
    return entries


def discover_wiki_pages(
    wiki_dir: Path, *, include_tutorials: bool = True
) -> Tuple[List[WikiPage], Dict[str, str]]:
    """Load wiki pages in ``_Sidebar.md`` order and build a normalized target → slug map."""
    wiki_dir = Path(wiki_dir).resolve()
    all_md = sorted(
        p
        for p in wiki_dir.glob("*.md")
        if p.is_file() and not p.name.startswith("_")
    )
    lookup: Dict[str, Path] = {}
    for p in all_md:
        lookup[p.stem] = p
        lookup[p.stem.lower()] = p
        lookup[_normalize_key(p.stem)] = p
        lookup.setdefault(_slugify(p.stem), p)

    ordered_specs: List[Tuple[Path, str]] = []
    seen_paths: set[Path] = set()

    sidebar_file = wiki_dir / "_Sidebar.md"
    if sidebar_file.is_file():
        sidebar_text = sidebar_file.read_text(encoding="utf-8")
        for label, target in _parse_sidebar_entries(sidebar_text):
            key = _normalize_key(target)
            matched = (
                lookup.get(target)
                or lookup.get(target.lower())
                or lookup.get(key)
                or lookup.get(_slugify(target))
            )
            if matched is None or matched in seen_paths:
                continue
            if not include_tutorials and key.startswith("tutorial"):
                continue
            seen_paths.add(matched)
            ordered_specs.append((matched, label))

    # Ensure Home.md is first if present and not already added
    home_file = lookup.get("home")
    if home_file is not None and home_file not in seen_paths:
        seen_paths.add(home_file)
        ordered_specs.insert(0, (home_file, "Home"))

    # Only fall back to scanning all *.md files when no _Sidebar.md manifest exists
    if not sidebar_file.is_file():
        for p in all_md:
            if p in seen_paths or p.stem.lower() == "all_files":
                continue
            if not include_tutorials and _normalize_key(p.stem).startswith("tutorial"):
                continue
            seen_paths.add(p)
            ordered_specs.append((p, p.stem.replace("-", " ")))

    pages: List[WikiPage] = []
    target_to_slug: Dict[str, str] = {}
    for path, sidebar_label in ordered_specs:
        md_text = path.read_text(encoding="utf-8")
        slug = _slugify(path.stem)
        heading_title = _extract_first_heading(md_text, sidebar_label)
        page = WikiPage(
            path=path,
            slug=slug,
            sidebar_title=sidebar_label,
            heading_title=heading_title,
            markdown=md_text,
        )
        pages.append(page)
        target_to_slug[_normalize_key(path.stem)] = slug
        target_to_slug[_normalize_key(sidebar_label)] = slug
        target_to_slug[_normalize_key(heading_title)] = slug

    return pages, target_to_slug


class _WikiConverter:
    """Self-contained Markdown + LaTeX + local asset renderer for ``Polarimetry.wiki``."""

    def __init__(
        self,
        wiki_dir: Path,
        repo_root: Path,
        target_to_slug: Dict[str, str],
    ) -> None:
        self.wiki_dir = wiki_dir
        self.repo_root = repo_root
        self.target_to_slug = target_to_slug
        self._math_cache: Dict[Tuple[str, bool], str] = {}
        self._image_cache: Dict[str, Optional[str]] = {}

    # ------------------------------------------------------------------
    # Images, badges & math rendering
    # ------------------------------------------------------------------

    def _encode_local_image(self, path: Path, *, max_width: int = 1400) -> Optional[str]:
        if not path.is_file():
            return None
        suffix = path.suffix.lower()
        if suffix == ".svg":
            raw = path.read_bytes()
            return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")
        try:
            with Image.open(path) as im:
                if im.width > max_width:
                    new_h = max(1, int(round(im.height * (max_width / im.width))))
                    im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                if suffix in (".jpg", ".jpeg") and im.mode in ("RGB", "L"):
                    im.save(buf, format="JPEG", quality=90, optimize=True)
                    mime = "image/jpeg"
                else:
                    im.convert("RGBA").save(buf, format="PNG", optimize=True)
                    mime = "image/png"
                return f"data:{mime};base64," + base64.b64encode(buf.getvalue()).decode(
                    "ascii"
                )
        except Exception:
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode(
                "ascii"
            )

    def resolve_image_uri(self, src: str) -> Optional[str]:
        key = src.strip()
        if key in self._image_cache:
            return self._image_cache[key]

        result: Optional[str] = None
        if key.startswith("data:"):
            result = key
        else:
            rel_path: Optional[str] = None
            for prefix in _WIKI_RAW_PREFIXES:
                if key.startswith(prefix):
                    rel_path = unquote(key[len(prefix) :]).lstrip("/")
                    break
            if rel_path is not None:
                for base in (self.repo_root, self.wiki_dir, ROOT_DIR):
                    cand = base / rel_path
                    if cand.is_file():
                        result = self._encode_local_image(cand)
                        break
            elif not key.startswith(("http://", "https://")):
                rel = unquote(key).lstrip("./")
                for base in (self.wiki_dir, self.repo_root, ROOT_DIR):
                    cand = base / rel
                    if cand.is_file():
                        result = self._encode_local_image(cand)
                        break
            else:
                # Keep remote URL if not found locally
                result = key

        self._image_cache[key] = result
        return result

    @staticmethod
    def _render_shield_badge(url: str, alt: str = "") -> Optional[str]:
        """Render Shields.io or Software Heritage badges as crisp offline HTML pills."""
        m_swh = re.match(r"^https://archive\.softwareheritage\.org/badge/", url)
        if m_swh:
            return (
                '<span class="badge">'
                '<span class="k">SWH</span>'
                '<span class="v" style="background:#D94A38">archived</span>'
                "</span>"
            )
        m = re.match(r"^https://img\.shields\.io/badge/(.+?)(?:\?.*)?$", url)
        if not m:
            return None
        spec = m.group(1)
        # Split on single '-' (keeping '--' as escaped literal hyphen)
        parts = re.split(r"(?<!-)-(?!-)", spec)
        if len(parts) >= 3:
            color_tok = parts[-1]
            val_tok = "-".join(parts[1:-1])
            key_tok = parts[0]
        elif len(parts) == 2:
            key_tok, val_tok, color_tok = alt or "info", parts[0], parts[1]
        else:
            return None

        def _unescape(tok: str) -> str:
            t = unquote(tok).replace("--", "-").replace("__", "_").replace("_", " ")
            return html.escape(t)

        bg = _SHIELD_COLOR_MAP.get(color_tok.lower(), f"#{color_tok}" if re.fullmatch(r"[0-9a-fA-F]{6}", color_tok) else "#1E75C9")
        return (
            '<span class="badge">'
            f'<span class="k">{_unescape(key_tok)}</span>'
            f'<span class="v" style="background:{bg}">{_unescape(val_tok)}</span>'
            "</span>"
        )

    @staticmethod
    def _normalize_latex(expr: str) -> str:
        s = expr.strip()
        # Normalize common LaTeX constructs for Matplotlib mathtext (preserve outer braces)
        s = re.sub(r"\{\\bf\s+([^{}]+)\}", r"{\\mathbf{\1}}", s)
        s = re.sub(r"\{\\rm\s+([^{}]+)\}", r"{\\mathrm{\1}}", s)
        s = re.sub(r"\\text\{([^{}]+)\}", r"\\mathrm{\1}", s)
        s = re.sub(r"\\operatorname\{([^{}]+)\}", r"\\mathrm{\1}", s)
        s = s.replace(r"\bf ", r"\mathbf ")
        s = s.replace(r"\rm ", r"\mathrm ")
        return s

    def render_math_html(self, expr: str, *, display: bool = False) -> str:
        cache_key = (expr.strip(), display)
        if cache_key in self._math_cache:
            return self._math_cache[cache_key]

        norm = self._normalize_latex(expr)
        dpi = 240
        fontsize = 11.2 if display else 10.0
        try:
            fig = plt.figure(figsize=(0.1, 0.1), dpi=dpi)
            fig.patch.set_alpha(0.0)
            fig.text(
                0.0,
                0.0,
                f"${norm}$",
                fontsize=fontsize,
                color="#1F242D",
                usetex=False,
                math_fontfamily="cm",
            )
            buf = io.BytesIO()
            fig.savefig(
                buf,
                format="png",
                dpi=dpi,
                bbox_inches="tight",
                pad_inches=0.018,
                transparent=True,
            )
            plt.close(fig)
            raw = buf.getvalue()
            with Image.open(io.BytesIO(raw)) as im:
                h_pt = im.height * 72.0 / dpi
            uri = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
            alt = html.escape(expr.strip())
            if display:
                out = (
                    f'<div class="math-block">'
                    f'<img src="{uri}" alt="{alt}" style="height:{h_pt:.2f}pt;"/>'
                    f"</div>"
                )
            else:
                # Taller inline formulas (fractions/roots) sit centered; short symbols align to baseline
                valign = "-0.34em" if h_pt > 17.5 else "-0.16em"
                out = (
                    f'<img class="math-inline" src="{uri}" alt="{alt}" '
                    f'style="height:{h_pt:.2f}pt;vertical-align:{valign};"/>'
                )
        except Exception:
            out = f'<code class="math-fallback">{html.escape(expr.strip())}</code>'

        self._math_cache[cache_key] = out
        return out

    # ------------------------------------------------------------------
    # Link & raw HTML helpers
    # ------------------------------------------------------------------

    def rewrite_href(self, href: str) -> str:
        raw = href.strip()
        if not raw:
            return "#"
        if raw.startswith("#"):
            return raw

        # Rewrite relative mp4 tutorial links to GitHub raw URL
        m_vid = re.match(r"^\./Tutorial(\d+)_v3\.mp4$", raw, flags=re.IGNORECASE)
        if m_vid:
            return f"{_TUTORIAL_VIDEO_BASE}Tutorial-{m_vid.group(1)}.mp4"

        if raw.startswith(_WIKI_WEB_PREFIX):
            rel = raw[len(_WIKI_WEB_PREFIX) :]
            page_part, _, frag = rel.partition("#")
            slug = self.target_to_slug.get(_normalize_key(page_part))
            if slug:
                return f"#page-{slug}--{_slugify(frag)}" if frag else f"#page-{slug}"
            return raw

        if raw.startswith(("http://", "https://", "mailto:")):
            return raw

        # Internal relative wiki link: ./Page-Name or ./Page-Name#section
        page_part, _, frag = raw.lstrip("./").partition("#")
        slug = self.target_to_slug.get(_normalize_key(page_part))
        if slug:
            return f"#page-{slug}--{_slugify(frag)}" if frag else f"#page-{slug}"
        return raw

    def _rewrite_html_images_and_links(self, raw_html: str) -> str:
        # Unwrap <picture>...<img ...></picture> to its light-mode <img>
        def _unwrap_picture(m: re.Match[str]) -> str:
            inner = m.group(1)
            img_m = re.search(r"<img\b[^>]*>", inner, flags=re.IGNORECASE)
            return img_m.group(0) if img_m else ""

        text = re.sub(
            r"<picture\b[^>]*>(.*?)</picture>",
            _unwrap_picture,
            raw_html,
            flags=re.IGNORECASE | re.DOTALL,
        )

        # Rewrite <img src="..."> to embedded data URI (or offline badge)
        def _fix_img(m: re.Match[str]) -> str:
            tag = m.group(0)
            src_m = re.search(r'\bsrc=(["\'])(.*?)\1', tag, flags=re.IGNORECASE)
            if not src_m:
                return tag
            orig_src = src_m.group(2)
            alt_m = re.search(r'\balt=(["\'])(.*?)\1', tag, flags=re.IGNORECASE)
            alt = alt_m.group(2) if alt_m else ""
            badge = self._render_shield_badge(orig_src, alt=alt)
            if badge is not None:
                return badge
            resolved = self.resolve_image_uri(orig_src)
            if resolved is None:
                return tag
            return tag[: src_m.start(2)] + resolved + tag[src_m.end(2) :]

        text = re.sub(r"<img\b[^>]*>", _fix_img, text, flags=re.IGNORECASE)

        # Rewrite internal wiki <a href="...">
        def _fix_a(m: re.Match[str]) -> str:
            tag = m.group(0)
            href_m = re.search(r'\bhref=(["\'])(.*?)\1', tag, flags=re.IGNORECASE)
            if not href_m:
                return tag
            new_href = self.rewrite_href(href_m.group(2))
            return tag[: href_m.start(2)] + new_href + tag[href_m.end(2) :]

        text = re.sub(r"<a\b[^>]*>", _fix_a, text, flags=re.IGNORECASE)
        return text

    # ------------------------------------------------------------------
    # Inline Markdown parser
    # ------------------------------------------------------------------

    def render_inline(self, text: str) -> str:
        tokens: List[str] = []

        def _stash(fragment: str) -> str:
            idx = len(tokens)
            tokens.append(fragment)
            return f"\x00TOK{idx}\x00"

        # 1. Pre-normalize <picture>...</picture>
        text = self._rewrite_html_images_and_links(text)

        # 2. Protect GitHub backtick math $`...`$ before inline code
        def _sub_bt_math(m: re.Match[str]) -> str:
            return _stash(self.render_math_html(m.group(1), display=False))

        text = re.sub(r"\$`([^`]+)`\$", _sub_bt_math, text)

        # 3. Protect inline code spans `...`
        def _sub_code(m: re.Match[str]) -> str:
            return _stash(f"<code>{html.escape(m.group(1))}</code>")

        text = re.sub(r"`([^`]+)`", _sub_code, text)

        # 4. Protect linked badges/images [![alt](img)](href)
        def _sub_linked_img(m: re.Match[str]) -> str:
            alt, img_url, href = m.group(1), m.group(2).strip(), m.group(3).strip()
            badge = self._render_shield_badge(img_url, alt=alt)
            if badge is not None:
                return _stash(f'<a href="{html.escape(self.rewrite_href(href))}">{badge}</a>')
            uri = self.resolve_image_uri(img_url) or img_url
            return _stash(
                f'<a href="{html.escape(self.rewrite_href(href))}">'
                f'<img src="{uri}" alt="{html.escape(alt)}"/></a>'
            )

        text = re.sub(
            r"\[!\[([^\]]*)\]\(([^)]+)\)\]\(([^)]+)\)", _sub_linked_img, text
        )

        # 5. Protect standalone images ![alt](img)
        def _sub_img(m: re.Match[str]) -> str:
            alt, img_url = m.group(1), m.group(2).strip()
            badge = self._render_shield_badge(img_url, alt=alt)
            if badge is not None:
                return _stash(badge)
            uri = self.resolve_image_uri(img_url) or img_url
            return _stash(f'<img src="{uri}" alt="{html.escape(alt)}"/>')

        text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _sub_img, text)

        # 6. Protect inline HTML tags & entities so escaping doesn't break them
        text = re.sub(
            r"</?(?:img|a|sub|sup|strong|em|b|i|code|br|span)\b[^>]*>",
            lambda m: _stash(m.group(0)),
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"&(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);",
            lambda m: _stash(m.group(0)),
            text,
        )

        # 7. Protect inline LaTeX math $...$ (single line, non-empty)
        def _sub_math(m: re.Match[str]) -> str:
            return _stash(self.render_math_html(m.group(1), display=False))

        text = re.sub(
            r"(?<!\\)\$(?!\$)(?!\s)([^$\n]+?)(?<!\s)(?<!\\)\$",
            _sub_math,
            text,
        )

        # 8. Protect wiki links [[Label|Target]] and [[Target]]
        def _sub_wikilink(m: re.Match[str]) -> str:
            inner = m.group(1).strip()
            if "|" in inner:
                label, target = (p.strip() for p in inner.split("|", 1))
            else:
                label, target = inner, inner
            href = self.rewrite_href(f"./{target}")
            return _stash(f'<a href="{html.escape(href)}">{html.escape(label)}</a>')

        text = re.sub(r"\[\[([^\]]+)\]\]", _sub_wikilink, text)

        # 9. Protect standard Markdown links [label](url) (allowing balanced parens in URL)
        def _sub_mdlink(m: re.Match[str]) -> str:
            raw_label, raw_url = m.group(1), m.group(2).strip()
            href = self.rewrite_href(raw_url)
            # Recursively format label (may contain bold/italic/code/math tokens)
            formatted_label = self._format_emphasis(raw_label, tokens)
            return _stash(f'<a href="{html.escape(href)}">{formatted_label}</a>')

        text = re.sub(
            r"\[([^\]]+)\]\(([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\)",
            _sub_mdlink,
            text,
        )

        # 10. Escape remaining raw text and apply emphasis + bare URL autolinks
        result = self._format_emphasis(text, tokens)
        return self._restore_tokens(result, tokens)

    def _format_emphasis(self, text: str, tokens: List[str]) -> str:
        # Escape &, <, > in plain text segments (placeholders use \x00TOK...\x00)
        escaped = html.escape(text, quote=False)
        # Bare URLs not already inside links
        escaped = re.sub(
            r"(?<!\x00)(https?://[^\s<>()]+[^\s<>().,;:])",
            lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>',
            escaped,
        )
        # Bold+italic ***...***
        escaped = re.sub(r"\*\*\*([^\n*]+?)\*\*\*", r"<strong><em>\1</em></strong>", escaped)
        # Bold **...**
        escaped = re.sub(r"\*\*([^\n]+?)\*\*", r"<strong>\1</strong>", escaped)
        # Italic *...* (not adjacent to spaces at edges)
        escaped = re.sub(
            r"(?<!\*)\*(?!\s)([^\n*]+?)(?<!\s)\*(?!\*)",
            r"<em>\1</em>",
            escaped,
        )
        # Strikethrough ~~...~~
        escaped = re.sub(r"~~([^\n~]+?)~~", r"<del>\1</del>", escaped)
        return escaped

    @staticmethod
    def _restore_tokens(text: str, tokens: List[str]) -> str:
        # Restore iteratively in case a stashed link contained stashed math/code tokens
        for _ in range(5):
            if "\x00TOK" not in text:
                break
            text = re.sub(
                r"\x00TOK(\d+)\x00",
                lambda m: tokens[int(m.group(1))],
                text,
            )
        return text

    # ------------------------------------------------------------------
    # Block-level Markdown parser
    # ------------------------------------------------------------------

    @staticmethod
    def _is_table_sep(line: str) -> bool:
        stripped = line.strip()
        if "|" not in stripped:
            return False
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)

    @staticmethod
    def _split_table_row(line: str) -> List[str]:
        s = line.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|"):
            s = s[:-1]
        return [c.strip() for c in s.split("|")]

    @staticmethod
    def _list_marker(line: str) -> Optional[Tuple[int, str, str]]:
        """Return ``(indent, 'ul'|'ol', content)`` if ``line`` starts a list item."""
        m_ul = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
        if m_ul:
            return (len(m_ul.group(1).expandtabs(4)), "ul", m_ul.group(2))
        m_ol = re.match(r"^(\s*)\d+\.\s+(.*)$", line)
        if m_ol:
            return (len(m_ol.group(1).expandtabs(4)), "ol", m_ol.group(2))
        return None

    def convert_blocks(
        self,
        lines: Sequence[str],
        *,
        page_slug: str,
        promote_first_h1: bool = False,
    ) -> str:
        out: List[str] = []
        n = len(lines)
        i = 0
        saw_h1 = False

        while i < n:
            line = lines[i]
            stripped = line.strip()

            # Blank line or stray closing list tag in wiki source
            if not stripped or stripped.lower() in ("</ol>", "</ul>"):
                i += 1
                continue

            # Fenced code block
            m_fence = re.match(r"^\s*(`{3,}|~{3,})\s*([^\s`]*)\s*$", line)
            if m_fence:
                fence_char = m_fence.group(1)[0]
                fence_len = len(m_fence.group(1))
                lang = m_fence.group(2).strip()
                i += 1
                code_lines: List[str] = []
                while i < n:
                    if re.match(
                        rf"^\s*{re.escape(fence_char)}{{{fence_len},}}\s*$",
                        lines[i],
                    ):
                        i += 1
                        break
                    code_lines.append(lines[i])
                    i += 1
                # Dedent common leading spaces if block was indented
                non_empty = [ln for ln in code_lines if ln.strip()]
                if non_empty:
                    min_indent = min(len(ln) - len(ln.lstrip(" ")) for ln in non_empty)
                    code_lines = [ln[min_indent:] if len(ln) >= min_indent else ln for ln in code_lines]
                cls = f' class="lang-{html.escape(lang)}"' if lang else ""
                out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
                continue

            # Display math block $$...$$
            if stripped.startswith("$$"):
                if stripped.endswith("$$") and len(stripped) > 4:
                    out.append(self.render_math_html(stripped[2:-2], display=True))
                    i += 1
                    continue
                math_lines = [stripped[2:]]
                i += 1
                while i < n:
                    if lines[i].strip().endswith("$$"):
                        math_lines.append(lines[i].strip()[:-2])
                        i += 1
                        break
                    math_lines.append(lines[i])
                    i += 1
                out.append(self.render_math_html(" ".join(math_lines), display=True))
                continue

            # Horizontal rule
            if re.fullmatch(r"(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,}", stripped):
                out.append("<hr />")
                i += 1
                continue

            # ATX Heading
            m_h = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", stripped)
            if m_h:
                level = len(m_h.group(1))
                raw_title = m_h.group(2)
                inner_html = self.render_inline(raw_title)
                h_slug = _slugify(raw_title)
                if level == 1 and promote_first_h1 and not saw_h1:
                    saw_h1 = True
                    out.append(f'<h1 class="wiki-page-title">{inner_html}</h1>')
                else:
                    # Shift headings down by 1 inside sections so H1 is reserved for page titles
                    render_level = min(6, level + 1) if (promote_first_h1 and level == 1) else level
                    anchor_id = f"page-{page_slug}--{h_slug}"
                    out.append(
                        f'<h{render_level} id="{anchor_id}">{inner_html}</h{render_level}>'
                    )
                i += 1
                continue

            # Standalone HTML anchor <a id="..."></a>
            m_anchor = re.fullmatch(r'<a\s+id="([^"]+)">\s*</a>', stripped, flags=re.IGNORECASE)
            if m_anchor:
                anchor_id = f"page-{page_slug}--{_slugify(m_anchor.group(1))}"
                out.append(f'<a id="{anchor_id}"></a>')
                i += 1
                continue

            # Raw HTML block (<table ...>, <p align=...>, <div ...>, <details ...>)
            m_html_block = re.match(
                r"^<(table|p|div|details)\b[^>]*>", stripped, flags=re.IGNORECASE
            )
            if m_html_block:
                tag = m_html_block.group(1).lower()
                block_lines = [line]
                i += 1
                close_pat = re.compile(rf"</{tag}\s*>", flags=re.IGNORECASE)
                if not close_pat.search(line):
                    while i < n:
                        block_lines.append(lines[i])
                        if close_pat.search(lines[i]):
                            i += 1
                            break
                        i += 1
                raw_block = "\n".join(block_lines)
                out.append(self._rewrite_html_images_and_links(raw_block))
                continue

            # Blockquote or GitHub Alert (> [!NOTE], > [!TIP], > [!IMPORTANT], > [!CAUTION], > [!WARNING])
            if stripped.startswith(">"):
                q_lines: List[str] = []
                while i < n and lines[i].lstrip().startswith(">"):
                    q_content = re.sub(r"^\s*>\s?", "", lines[i])
                    q_lines.append(q_content)
                    i += 1
                alert_match = (
                    re.match(
                        r"^\s*\[!(NOTE|TIP|IMPORTANT|CAUTION|WARNING)\]\s*$",
                        q_lines[0],
                        flags=re.IGNORECASE,
                    )
                    if q_lines
                    else None
                )
                if alert_match:
                    kind = alert_match.group(1).upper()
                    body_html = self.convert_blocks(
                        q_lines[1:], page_slug=page_slug, promote_first_h1=False
                    )
                    out.append(
                        f'<div class="callout callout-{kind.lower()}">'
                        f'<div class="callout-title">{kind.title()}</div>'
                        f"{body_html}</div>"
                    )
                else:
                    body_html = self.convert_blocks(
                        q_lines, page_slug=page_slug, promote_first_h1=False
                    )
                    out.append(f"<blockquote>{body_html}</blockquote>")
                continue

            # GFM Pipe Table
            if "|" in line and i + 1 < n and self._is_table_sep(lines[i + 1]):
                headers = self._split_table_row(line)
                sep_cells = self._split_table_row(lines[i + 1])
                aligns: List[str] = []
                for sc in sep_cells:
                    if sc.startswith(":") and sc.endswith(":"):
                        aligns.append("center")
                    elif sc.endswith(":"):
                        aligns.append("right")
                    else:
                        aligns.append("left")
                i += 2
                rows: List[List[str]] = []
                while i < n and lines[i].strip() and "|" in lines[i]:
                    rows.append(self._split_table_row(lines[i]))
                    i += 1
                tbl_parts = ["<table><thead><tr>"]
                for idx_c, h_cell in enumerate(headers):
                    al = aligns[idx_c] if idx_c < len(aligns) else "left"
                    tbl_parts.append(
                        f'<th style="text-align:{al}">{self.render_inline(h_cell)}</th>'
                    )
                tbl_parts.append("</tr></thead><tbody>")
                for row in rows:
                    tbl_parts.append("<tr>")
                    for idx_c in range(max(len(headers), len(row))):
                        cell = row[idx_c] if idx_c < len(row) else ""
                        al = aligns[idx_c] if idx_c < len(aligns) else "left"
                        tbl_parts.append(
                            f'<td style="text-align:{al}">{self.render_inline(cell)}</td>'
                        )
                    tbl_parts.append("</tr>")
                tbl_parts.append("</tbody></table>")
                out.append("".join(tbl_parts))
                continue

            # Ordered / Unordered Lists (with nesting, sub-blocks, code fences, blockquotes)
            first_marker = self._list_marker(line)
            if first_marker is not None:
                base_indent, list_tag, _ = first_marker
                items: List[List[str]] = []
                while i < n:
                    cur = lines[i]
                    if not cur.strip():
                        # Peek ahead: keep going if next non-blank line continues this list
                        j = i + 1
                        while j < n and not lines[j].strip():
                            j += 1
                        if j >= n:
                            break
                        nxt = lines[j]
                        nxt_m = self._list_marker(nxt)
                        nxt_indent = len(nxt.expandtabs(4)) - len(nxt.expandtabs(4).lstrip(" "))
                        if (nxt_m is not None and nxt_m[0] == base_indent and nxt_m[1] == list_tag) or (
                            nxt_indent > base_indent
                        ):
                            if items:
                                items[-1].append("")
                            i += 1
                            continue
                        break

                    m_cur = self._list_marker(cur)
                    cur_indent = len(cur.expandtabs(4)) - len(cur.expandtabs(4).lstrip(" "))
                    if m_cur is not None and m_cur[0] == base_indent and m_cur[1] == list_tag:
                        items.append([m_cur[2]])
                        i += 1
                        continue
                    if cur_indent > base_indent and items:
                        # Handle fenced code blocks inside list items verbatim
                        stripped_item_line = cur.expandtabs(4)[min(cur_indent, base_indent + 2) :]
                        items[-1].append(stripped_item_line)
                        if re.match(r"^\s*(`{3,}|~{3,})", cur):
                            fence_ch = re.match(r"^\s*(`{3,}|~{3,})", cur).group(1)  # type: ignore[union-attr]
                            i += 1
                            while i < n:
                                ln_exp = lines[i].expandtabs(4)
                                items[-1].append(
                                    ln_exp[min(len(ln_exp) - len(ln_exp.lstrip(" ")), base_indent + 2) :]
                                    if ln_exp.strip()
                                    else ""
                                )
                                if re.match(
                                    rf"^\s*{re.escape(fence_ch[0])}{{{len(fence_ch)},}}\s*$",
                                    lines[i],
                                ):
                                    i += 1
                                    break
                                i += 1
                            continue
                        i += 1
                        continue
                    # Soft-wrapped continuation line for a tight list item (e.g. Publications.md)
                    cur_stripped = cur.strip()
                    if (
                        m_cur is None
                        and items
                        and not cur_stripped.startswith(("#", ">", "|", "<", "---", "***"))
                        and not self._list_marker(cur)
                    ):
                        # Only fold if directly following previous non-blank line in item
                        if items[-1] and items[-1][-1].strip():
                            items[-1][-1] = items[-1][-1] + " " + cur_stripped
                            i += 1
                            continue
                    break

                li_html: List[str] = []
                for item_lines in items:
                    # Single simple line -> inline; multi-line -> recursive blocks
                    non_blank = [ln for ln in item_lines if ln.strip()]
                    if len(non_blank) == 1 and not re.match(
                        r"^\s*(?:[-*+]|\d+\.|>|`|~)", non_blank[0]
                    ):
                        li_html.append(f"<li>{self.render_inline(non_blank[0])}</li>")
                    else:
                        first_line = item_lines[0]
                        rest = item_lines[1:]
                        # Dedent rest lines relative to their minimum indentation
                        rest_non_empty = [ln for ln in rest if ln.strip()]
                        if rest_non_empty:
                            min_sp = min(
                                len(ln.expandtabs(4)) - len(ln.expandtabs(4).lstrip(" "))
                                for ln in rest_non_empty
                            )
                            rest = [
                                ln.expandtabs(4)[min_sp:] if ln.strip() else ""
                                for ln in rest
                            ]
                        rest_html = self.convert_blocks(
                            rest, page_slug=page_slug, promote_first_h1=False
                        )
                        li_html.append(
                            f"<li>{self.render_inline(first_line)}{rest_html}</li>"
                        )
                out.append(f"<{list_tag}>{''.join(li_html)}</{list_tag}>")
                continue

            # Paragraph (collect consecutive plain lines)
            para_lines: List[str] = []
            while i < n:
                cur = lines[i]
                cur_s = cur.strip()
                if not cur_s:
                    break
                if (
                    re.match(r"^(#{1,6})\s+", cur_s)
                    or re.match(r"^\s*(`{3,}|~{3,})", cur)
                    or cur_s.startswith((">", "$$"))
                    or re.fullmatch(r"(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,}", cur_s)
                    or re.match(r"^<(table|p|div|details)\b[^>]*>", cur_s, flags=re.IGNORECASE)
                    or self._list_marker(cur) is not None
                    or ("|" in cur and i + 1 < n and self._is_table_sep(lines[i + 1]))
                ):
                    break
                para_lines.append(cur)
                i += 1

            if para_lines:
                # Preserve intentional Markdown hard line breaks (2+ trailing spaces)
                pieces: List[str] = []
                for idx_p, pl in enumerate(para_lines):
                    hard_br = pl.endswith("  ") and idx_p < len(para_lines) - 1
                    rendered_line = self.render_inline(pl.strip())
                    pieces.append(rendered_line + ("<br />" if hard_br else " "))
                joined = "".join(pieces).strip()
                # Wrap badge-only paragraphs in a flex row so Shields align cleanly
                if re.fullmatch(
                    r'(?:\s*(?:<a\b[^>]*>)?<span class="badge">.*?</span>(?:</a>)?\s*)+',
                    joined,
                ):
                    out.append(f'<div class="badges">{joined}</div>')
                else:
                    out.append(f"<p>{joined}</p>")
            else:
                i += 1

        return "\n".join(out)

    def render_page(self, page: WikiPage, *, is_home: bool = False) -> str:
        lines = page.markdown.splitlines()
        body = self.convert_blocks(
            lines,
            page_slug=page.slug,
            promote_first_h1=not is_home,
        )
        if not is_home and '<h1 class="wiki-page-title">' not in body:
            body = (
                f'<h1 class="wiki-page-title">{html.escape(page.sidebar_title)}</h1>\n'
                + body
            )
        section_cls = "wiki-page wiki-home" if is_home else "wiki-page"
        back_top = "" if is_home else '<div class="back-top"><a href="#top">Back to Top &#8593;</a></div>'
        return (
            f'<section class="{section_cls}" id="page-{page.slug}">\n'
            f"{body}\n"
            f"{back_top}\n"
            "</section>"
        )


def _render_toc(pages: Sequence[WikiPage]) -> str:
    items: List[str] = []
    for idx, page in enumerate(pages):
        if page.slug == "home":
            continue
        items.append(
            f'<li><a href="#page-{page.slug}">{html.escape(page.sidebar_title)}</a></li>'
        )
    return (
        '<section class="toc-section">\n'
        "  <h2>Table of Contents</h2>\n"
        f'  <ol class="toc-grid">{"".join(items)}</ol>\n'
        "</section>"
    )


def build_html_from_wiki(
    wiki_dir: Optional[Path] = None,
    *,
    include_tutorials: bool = True,
) -> Tuple[str, List[WikiPage]]:
    """Compile ``Polarimetry.wiki`` pages into a self-contained HTML document."""
    resolved_wiki = resolve_wiki_dir(wiki_dir)
    pages, target_to_slug = discover_wiki_pages(
        resolved_wiki, include_tutorials=include_tutorials
    )
    if not pages:
        raise RuntimeError(f"No Markdown pages found in {resolved_wiki}")

    converter = _WikiConverter(
        wiki_dir=resolved_wiki,
        repo_root=REPO_ROOT,
        target_to_slug=target_to_slug,
    )

    sections: List[str] = []
    for idx, page in enumerate(pages):
        is_home = page.slug == "home"
        sections.append(converter.render_page(page, is_home=is_home))
        if is_home and len(pages) > 1:
            sections.append(_render_toc(pages))

    if pages[0].slug != "home" and len(pages) > 1:
        sections.insert(0, _render_toc(pages))

    doc_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>PyPOLAR v{__version__} Documentation</title>
<style>
  @page {{
    size: A4;
    margin: 16mm 16mm 17mm 16mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", "Segoe UI", Arial, sans-serif;
    font-size: 10pt;
    line-height: 1.52;
    color: #1F242D;
    margin: 0;
    padding: 0;
  }}
  a {{ color: #1A6EC7; text-decoration: none; }}
  hr {{
    border: none;
    border-top: 1px solid #E5E9F0;
    margin: 12px 0;
  }}
  .doc-meta-bar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 8.6pt;
    color: #5A6475;
    border-bottom: 1.5px solid #FF7F4F;
    padding-bottom: 6px;
    margin-bottom: 14px;
  }}
  .wiki-page {{
    page-break-before: always;
  }}
  .wiki-home {{
    page-break-before: auto;
  }}
  h1, h1.wiki-page-title {{
    font-size: 19pt;
    font-weight: 800;
    color: #15181C;
    margin: 4px 0 10px 0;
    padding-bottom: 5px;
    border-bottom: 2px solid #FF7F4F;
    letter-spacing: -0.25px;
    page-break-after: avoid;
  }}
  h2 {{
    font-size: 13.5pt;
    font-weight: 700;
    color: #15181C;
    margin: 16px 0 6px 0;
    padding-bottom: 3px;
    border-bottom: 1px solid #E5E9F0;
    page-break-after: avoid;
  }}
  h3 {{
    font-size: 11.2pt;
    font-weight: 700;
    color: #23272F;
    margin: 12px 0 4px 0;
    page-break-after: avoid;
  }}
  h4 {{
    font-size: 10.3pt;
    font-weight: 700;
    color: #2E3440;
    margin: 10px 0 4px 0;
    page-break-after: avoid;
  }}
  p {{ margin: 5px 0 8px 0; }}
  ul, ol {{ margin: 4px 0 9px 0; padding-left: 20px; }}
  li {{ margin-bottom: 4px; }}
  li > ul, li > ol {{ margin-top: 3px; margin-bottom: 4px; }}
  code {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 8.8pt;
    background: #F1F4F8;
    color: #1B1E23;
    padding: 1px 4px;
    border-radius: 4px;
  }}
  pre {{
    font-family: "SFMono-Regular", Menlo, Consolas, monospace;
    font-size: 8.4pt;
    background: #F6F8FA;
    border: 1px solid #E1E6EE;
    border-radius: 6px;
    padding: 9px 11px;
    margin: 7px 0 10px 0;
    white-space: pre-wrap;
    word-break: break-word;
    line-height: 1.44;
    page-break-inside: avoid;
  }}
  pre code {{ background: transparent; padding: 0; font-size: inherit; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 9px 0 12px 0;
    font-size: 9.2pt;
    page-break-inside: auto;
  }}
  tr {{ page-break-inside: avoid; }}
  th, td {{
    border: 1px solid #D8DEE9;
    padding: 6px 9px;
    text-align: left;
    vertical-align: middle;
  }}
  th {{
    background: #F3F5F9;
    font-weight: 700;
    color: #1B1E23;
  }}
  table[border="0"] th,
  table[border="0"] td {{
    border: none;
    background: transparent;
  }}
  img {{
    max-width: 100%;
    height: auto;
    border-radius: 4px;
  }}
  h1 img, h2 img, h3 img {{
    vertical-align: middle;
    border-radius: 0;
  }}
  img.math-inline {{
    display: inline;
    max-width: none;
    border-radius: 0;
    margin: 0 1px;
  }}
  .math-block {{
    text-align: center;
    margin: 8px 0 10px 0;
    page-break-inside: avoid;
  }}
  .math-block img {{
    max-width: 100%;
    border-radius: 0;
  }}
  blockquote {{
    margin: 8px 0 10px 0;
    padding: 8px 12px;
    border-left: 3.5px solid #B8C2D1;
    background: #F8FAFC;
    border-radius: 0 6px 6px 0;
    color: #2E3440;
    page-break-inside: avoid;
  }}
  blockquote p:last-child {{ margin-bottom: 0; }}
  .callout {{
    background: #F8FAFC;
    border-left: 3.5px solid #FF7F4F;
    border-radius: 0 6px 6px 0;
    padding: 8px 12px;
    margin: 9px 0 11px 0;
    page-break-inside: avoid;
  }}
  .callout-title {{
    font-size: 9pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    margin-bottom: 3px;
    color: #C85020;
  }}
  .callout p:last-child {{ margin-bottom: 0; }}
  .callout-note {{ border-left-color: #2E6FD9; background: #F4F8FE; }}
  .callout-note .callout-title {{ color: #1E56B0; }}
  .callout-tip {{ border-left-color: #2E8B57; background: #F3FAF6; }}
  .callout-tip .callout-title {{ color: #226B42; }}
  .callout-important {{ border-left-color: #FF7F4F; background: #FFF8F5; }}
  .callout-important .callout-title {{ color: #C85020; }}
  .callout-caution, .callout-warning {{ border-left-color: #C94A38; background: #FDF6F5; }}
  .callout-caution .callout-title, .callout-warning .callout-title {{ color: #A83525; }}
  .badges {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin: 6px 0 10px 0;
  }}
  .badge {{
    display: inline-flex;
    border-radius: 4px;
    overflow: hidden;
    font-size: 8.2pt;
    font-weight: 600;
    line-height: 1;
    vertical-align: middle;
  }}
  .badge .k {{ background: #4C566A; color: #FFF; padding: 4px 7px; }}
  .badge .v {{ color: #FFF; padding: 4px 7px; }}
  .toc-section {{
    margin-top: 14px;
    padding: 12px 14px;
    background: #F8FAFC;
    border: 1px solid #E1E6EE;
    border-radius: 8px;
    page-break-inside: avoid;
  }}
  .toc-section h2 {{
    margin-top: 0;
    font-size: 12.5pt;
    border-bottom: 1px solid #DCE3EE;
  }}
  .toc-grid {{
    columns: 2;
    column-gap: 24px;
    font-size: 9.4pt;
    margin: 6px 0 0 0;
  }}
  .toc-grid li {{ break-inside: avoid; margin-bottom: 3.5px; }}
  .back-top {{
    text-align: right;
    font-size: 8.4pt;
    margin-top: 10px;
    color: #5A6475;
  }}
</style>
</head>
<body>
<a id="top"></a>
<div class="doc-meta-bar">
  <span><strong>PyPOLAR Documentation</strong> &middot; Generated from <code>Polarimetry.wiki</code></span>
  <span>v{html.escape(__version__)} ({html.escape(__version_date__)})</span>
</div>
{chr(10).join(sections)}
</body>
</html>
"""
    return doc_html, pages


def _print_html_to_pdf(html_content: str, output_pdf: Path, base_dir: Path) -> Path:
    import tempfile

    output_pdf = Path(output_pdf)
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    try:
        from PySide6.QtCore import QEventLoop, QMarginsF, QTimer, QUrl
        from PySide6.QtGui import QPageLayout, QPageSize
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWidgets import QApplication

        _qt_app = QApplication.instance() or QApplication(sys.argv)
        _ = _qt_app

        # Load via a local HTML file rather than setHtml() to avoid Chromium's ~2 MB IPC limit
        with tempfile.TemporaryDirectory(prefix="pypolar_docs_pdf_") as tmp_dir:
            tmp_html = Path(tmp_dir) / "pypolar_docs.html"
            tmp_html.write_text(html_content, encoding="utf-8")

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

            QTimer.singleShot(60000, loop.quit)
            page.load(QUrl.fromLocalFile(str(tmp_html)))
            loop.exec()

            if result_ok["ok"] and output_pdf.exists():
                return output_pdf
            raise RuntimeError(f"QWebEnginePage failed to generate PDF at {output_pdf}")
    except ImportError:
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
        from PySide6.QtPrintSupport import QPrinter
        from PySide6.QtWidgets import QApplication

        _qt_app = QApplication.instance() or QApplication(sys.argv)
        _ = _qt_app
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(output_pdf))
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(14, 14, 14, 14),
                QPageLayout.Unit.Millimeter,
            )
        )
        doc = QTextDocument()
        doc.setHtml(html_content)
        doc.print_(printer)
        if not output_pdf.exists():
            raise RuntimeError(f"QPrinter failed to generate PDF at {output_pdf}")
        return output_pdf


def build_pdf(
    output_pdf: Path = OUTPUT_PDF,
    *,
    wiki_dir: Optional[Path] = None,
    include_tutorials: bool = True,
    html_out: Optional[Path] = None,
) -> Path:
    """Build ``output_pdf`` directly from ``Polarimetry.wiki``."""
    resolved_wiki = resolve_wiki_dir(wiki_dir)
    doc_html, pages = build_html_from_wiki(
        resolved_wiki, include_tutorials=include_tutorials
    )
    if html_out is not None:
        html_path = Path(html_out)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(doc_html, encoding="utf-8")
    out = _print_html_to_pdf(doc_html, output_pdf, base_dir=resolved_wiki)
    print(
        f"Generated {out} ({out.stat().st_size / 1024:.1f} KB) "
        f"from {len(pages)} Polarimetry.wiki pages ({resolved_wiki})"
    )
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate pypolar/PyPOLAR_documentation.pdf from Polarimetry.wiki."
    )
    parser.add_argument(
        "--wiki-dir",
        type=Path,
        default=None,
        help="Path to Polarimetry.wiki (auto-detected next to the Polarimetry repo by default).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_PDF,
        help=f"Output PDF path (default: {OUTPUT_PDF}).",
    )
    parser.add_argument(
        "--html-out",
        type=Path,
        default=None,
        help="Optional path to also write the compiled HTML for inspection.",
    )
    parser.add_argument(
        "--no-tutorials",
        action="store_true",
        help="Omit Tutorial wiki pages from the generated PDF.",
    )
    args = parser.parse_args(argv)
    build_pdf(
        output_pdf=args.output,
        wiki_dir=args.wiki_dir,
        include_tutorials=not args.no_tutorials,
        html_out=args.html_out,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
