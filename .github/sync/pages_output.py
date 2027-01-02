"""Build a bounded GitHub Pages output from tracked public website artifacts."""

# Modified by: OpenAI-Codex_pages_output45
# Modified by: OpenAI-Codex_GitHubREPOManager01
# Modified by: OpenAI-Codex_GitHubREPOManager02

from __future__ import annotations

import argparse
import base64
import hashlib
import html.parser
import json
import os
import posixpath
import re
import stat
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Iterable, Mapping
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET


MODIFIED_BY = "OpenAI-Codex_pages_output45"
CANONICAL_ROOT = "https://kingsleyhk0323.github.io/ShadowPlayer"
SITEMAP_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"
MAX_FILES = 4096
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 768 * 1024 * 1024
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_VIDEO_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_VIDEO_CAPTION_BYTES = 2 * 1024 * 1024

ROOT_PAGES = frozenset(
    {
        "api-docs.html",
        "architecture.html",
        "guide.html",
        "index.html",
        "legal.html",
        "usage-guide.html",
    }
)
APP_UI_PAGES = frozenset(
    {
        "app-ui/ai-assist.html",
        "app-ui/imitate.html",
        "app-ui/index.html",
        "app-ui/learning-data.html",
        "app-ui/monitor.html",
        "app-ui/teach.html",
    }
)
FEATURE_PAGES = frozenset(
    {
        "features/configure-ai.html",
        "features/export-learning-package.html",
        "features/imitation-preview.html",
        "features/keyboard-safety.html",
        "features/load-learning-package.html",
        "features/mode-imitate.html",
        "features/mode-manual.html",
        "features/mode-teach.html",
        "features/mode-visual-rule.html",
        "features/nav-ai.html",
        "features/nav-data.html",
        "features/nav-imitate.html",
        "features/nav-observe.html",
        "features/nav-teach.html",
        "features/record-demonstration.html",
        "features/scope-boundaries.html",
        "features/scope-select.html",
    }
)
# Interactive fixtures are published separately from the canonical SEO inventory.
PREVIEW_PAGES = frozenset({
    "app-ui/preview/index.html",
    "app-ui/preview/release/index.html",
    "app-ui/preview/design/index.html",
})
PREVIEW_BRAND = "assets/brand/shadowplayer-app-icon-96.png"
PREVIEW_ASSETS = frozenset({
    "app-ui/preview-entry.js",
    "app-ui/preview/copy.js",
    "app-ui/preview/preview.css",
    "app-ui/preview/preview.js",
    "app-ui/preview/release/release.css",
    "app-ui/preview/release/release.js",
    "app-ui/preview/design/style.css",
    "app-ui/preview/design/sources.css",
    "app-ui/preview/design/shell.js",
    "app-ui/preview/design/player.js",
    "app-ui/preview/design/settings.js",
    "app-ui/preview/design/data.js",
    "app-ui/preview/design/studio.js",
    "app-ui/preview/design/lessons.js",
    "app-ui/preview/design/options.js",
    "app-ui/preview/design/safety.js",
})
PREVIEW_PAGE_RESOURCES = {
    "app-ui/preview/index.html": frozenset({
        "app-ui/preview/copy.js", "app-ui/preview/preview.css", "app-ui/preview/preview.js",
    }),
    "app-ui/preview/release/index.html": frozenset({
        "app-ui/preview/release/release.css", "app-ui/preview/release/release.js",
    }),
    "app-ui/preview/design/index.html": frozenset({
        "app-ui/preview/design/style.css", "app-ui/preview/design/sources.css",
        "app-ui/preview/design/shell.js", "app-ui/preview/design/player.js",
        "app-ui/preview/design/settings.js", "app-ui/preview/design/data.js",
        "app-ui/preview/design/studio.js", "app-ui/preview/design/lessons.js",
        "app-ui/preview/design/options.js", "app-ui/preview/design/safety.js",
    }),
}
REQUIRED_SITE_FILES = frozenset(
    {
        "404.html",
        "BingSiteAuth.xml",
        "LICENSE",
        "LICENSE-CONTENT.txt",
        "robots.txt",
        "sitemap.xml",
    }
)
FUTURE_INSTALLED_FILES = frozenset(
    {
        "installed-files.html",
        "assets/installed-files.css",
        "assets/installed-files.mjs",
        "assets/installed-files-strings.json",
        "data/installed-files.json",
    }
)
STATIC_SUFFIXES = frozenset(
    {
        ".avif",
        ".css",
        ".gif",
        ".ico",
        ".jpeg",
        ".jpg",
        ".js",
        ".json",
        ".mjs",
        ".otf",
        ".png",
        ".svg",
        ".ttf",
        ".webp",
        ".vtt",
        ".woff",
        ".woff2",
    }
)
LOCALE_CODE_RE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})?\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
COMMIT_RE = re.compile(r"[0-9a-f]{40,64}\Z")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
JS_RESOURCE_RE = re.compile(
    r"(?P<quote>['\"])(?P<path>(?:\.\.?/|/)?[A-Za-z0-9_./-]+\.(?:"
    r"avif|css|gif|ico|jpeg|jpg|js|json|mjs|mp4|otf|png|svg|ttf|vtt|webm|webp|woff|woff2"
    r")(?:\?[^'\"]*)?)(?P=quote)",
    re.IGNORECASE,
)
JS_LOAD_EXPRESSION_RE = re.compile(
    r"(?:\b(?:fetch\w*|import|load\w*|read\w*|open\w*)\s*\(\s*|"
    r"\bimport\s+(?:[^;]*?\sfrom\s+)?|"
    r"\bexport\s+[^;]*?\sfrom\s+|"
    r"\bnew\s+(?:URL|Request)\s*\(\s*)\Z",
    re.IGNORECASE,
)
ROUTE_DOWNLOAD_LABEL_RE = re.compile(
    r'(?m)^(?P<indent>[ \t]*)const objectUrl = URL\.createObjectURL\(blob\);\r?\n'
    r'(?P=indent)const download = document\.createElement\("a"\);\r?\n'
    r'(?P=indent)download\.href = objectUrl;\r?\n'
    r'(?P=indent)download\.download = "(?P<label>shadowplayer-route-demo\.json)";\r?\n'
    r'(?P=indent)download\.hidden = true;\r?\n'
    r'(?P=indent)root\.append\(download\);\r?\n'
    r'(?P=indent)download\.click\(\);\r?\n'
    r'(?P=indent)download\.remove\(\);\r?\n'
    r'(?P=indent)window\.setTimeout\(\(\) => URL\.revokeObjectURL\(objectUrl\), 1000\);[ \t]*\r?$'
)
CSS_URL_RE = re.compile(r"url\(\s*(?:\"([^\"]+)\"|'([^']+)'|([^)'\"]+))\s*\)", re.I)
CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\(\s*)?['\"]([^'\"]+)['\"]", re.I)
SECRET_RE = re.compile(
    r"(?i)(?:\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,})\b|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"\b(?:password|secret|api[_ -]?key|access[_ -]?token)\s*[:=]\s*"
    r"['\"]?(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"[A-Za-z0-9+/=_-]{32,}))"
)
LOCAL_PATH_RE = re.compile(r"(?i)(?:\b[A-Z]:\\Users\\|\b/home/[A-Za-z0-9_.-]+/|file://)")
NON_ENGLISH_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
GOOGLE_VERIFICATION_RE = re.compile(r"google[0-9a-f]{16,32}\.html\Z", re.I)
MEDIA_REFERENCE_SUFFIXES = STATIC_SUFFIXES | {".mp4", ".webm"}
FILM_LINK_SUFFIXES = frozenset({".css", ".js", ".json", ".mjs"})
FILM_CAPTION_IDS = frozenset({"01-tour", "02-website", "03-trailer", "04-tutorial"})
APPROVED_VIDEO_IDS = frozenset({"01-tour", "02-website", "03-trailer", "04-tutorial", "05-hero"})
GENERATED_DATA_NAMES = frozenset({"version.json", "versions.json", "tests.json", "releases.atom"})
RELEASE_GENERATED_ROOT_REFERENCES = frozenset(
    {
        "data/latest-release.json",
        "version.json",
        "data/releases.json",
        "data/changes.json",
        "data/deployment.json",
        "data/tests.json",
        "docs/sbom.cdx.json",
    }
)
LINUX_RELEASE_MODULE = "assets/linux-release.mjs"
LINUX_METADATA_PATHS = frozenset({"assets/linux-release.json", "assets/installed-linux.json"})
LINUX_METADATA_REFERENCES = frozenset("./" + PurePosixPath(path).name for path in LINUX_METADATA_PATHS)
LINUX_REFERENCE_FILENAMES = frozenset({"linux-release.json", "installed-linux.json", "latest-release.json", "version.json"})
LINUX_RELEASE_URL_DECLARATIONS_RE = re.compile(
    r'(?m)^const ROOT = new URL\("\.\./", import\.meta\.url\);\r?\n'
    r'const RELEASE_URL = new URL\("(?P<release>\./linux-release\.json)", import\.meta\.url\);\r?\n'
    r'const INVENTORY_URL = new URL\("(?P<inventory>\./installed-linux\.json)", import\.meta\.url\);\r?\n'
    r'const LATEST_RELEASE_URL = new URL\("(?P<latest>data/latest-release\.json)", ROOT\);\r?\n'
    r'const VERSION_URL = new URL\("(?P<version>version\.json)", ROOT\);[ \t]*\r?$'
)
OPTIONAL_JS_REFERENCE_FEATURES = {
    ("assets/system.js", "effects/fx.js"): "effects",
    ("assets/system.js", "ui/ui.js"): "ui",
    ("assets/system.js", "moments/moments.js"): "moments",
    ("assets/diagrams/diagram.js", "presets.json"): "diagram-presets",
}
OPTIONAL_UI_DYNAMIC_REFERENCES = frozenset({"meta.json", "fragment.html", "fragment.css"})
LEARNING_DATA_LABEL_REFERENCES = {
    "app-ui/learning-data.mjs": frozenset({"manifest.json", "samples.json"}),
    "app-ui/learning-data-model.mjs": frozenset(
        {"manifest.json", "samples.json", "session-01.json", "operation-log.json", "imported-manifest.json"}
    ),
}


class OutputError(ValueError):
    """Raised when a publication input fails a bounded-output check."""


@dataclass(frozen=True)
class FilePlan:
    destination: str
    source: Path | None
    generated: bytes | None
    size: int
    sha256: str


def is_safe_relative_path(value: str) -> bool:
    """Return whether a Git-style relative path cannot escape an output root."""
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        return False
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        return False
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return False
    if any(part.casefold() == ".git" for part in parts):
        return False
    if any(any(character in '<>:"|?*' or ord(character) < 32 for character in part) for part in parts):
        return False
    if any(part.endswith((" ", ".")) for part in parts):
        return False
    reserved = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
    if any(part.split(".", 1)[0].casefold() in reserved for part in parts):
        return False
    return True


def _is_reparse_stat(info: os.stat_result) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & reparse_flag)


def _assert_no_reparse_chain(path: Path, *, require_exists: bool) -> None:
    absolute = Path(os.path.abspath(os.fspath(path)))
    current = Path(absolute.anchor)
    for component in absolute.parts[1:]:
        current = current / component
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            if require_exists:
                raise OutputError(f"Required path does not exist: {current}")
            continue
        if _is_reparse_stat(info):
            raise OutputError(f"Reparse point is not allowed: {current}")


def _path_is_within(candidate: Path, root: Path) -> bool:
    candidate_text = os.path.normcase(os.path.abspath(os.fspath(candidate)))
    root_text = os.path.normcase(os.path.abspath(os.fspath(root)))
    try:
        return os.path.commonpath((candidate_text, root_text)) == root_text
    except ValueError:
        return False


def validate_output_boundary(site: Path, source: Path, output: Path) -> None:
    """Require a new output directory outside both normal checkout trees."""
    if not output.is_absolute():
        raise OutputError("--out must be an absolute path")
    if any(part == ".." for part in output.parts):
        raise OutputError("--out cannot contain parent traversal")
    _assert_no_reparse_chain(site, require_exists=True)
    _assert_no_reparse_chain(source, require_exists=True)
    site_root = site.resolve(strict=True)
    source_root = source.resolve(strict=True)
    if not site_root.is_dir() or not source_root.is_dir():
        raise OutputError("Website and source inputs must be directories")
    if os.path.normcase(os.fspath(site_root)) == os.path.normcase(os.fspath(source_root)):
        raise OutputError("Website and Source_Code must be separate checkout directories")
    _assert_no_reparse_chain(site_root, require_exists=True)
    _assert_no_reparse_chain(source_root, require_exists=True)
    if os.path.lexists(output):
        raise OutputError("--out must name a path that does not already exist")
    if not output.parent.exists() or not output.parent.is_dir():
        raise OutputError("The parent of --out must already exist as a directory")
    _assert_no_reparse_chain(output.parent, require_exists=True)
    normalized_output = Path(os.path.abspath(os.fspath(output)))
    if _path_is_within(normalized_output, site_root) or _path_is_within(normalized_output, source_root):
        raise OutputError("--out must be outside both input checkout directories")
    if _path_is_within(site_root, normalized_output) or _path_is_within(source_root, normalized_output):
        raise OutputError("--out cannot contain either input checkout")


def _run_git(repo: Path, *args: str) -> bytes:
    environment = os.environ.copy()
    environment["GIT_OPTIONAL_LOCKS"] = "0"
    completed = subprocess.run(
        ["git", "-C", os.fspath(repo), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        env=environment,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise OutputError(f"Git read failed in {repo}: {detail or 'unknown error'}")
    return completed.stdout


def _tracked_paths(repo: Path) -> frozenset[str]:
    raw = _run_git(repo, "ls-files", "-z")
    result: set[str] = set()
    folded: set[str] = set()
    for item in raw.split(b"\x00"):
        if not item:
            continue
        try:
            path = item.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise OutputError(f"A tracked path is not UTF-8 in {repo}") from exc
        if not is_safe_relative_path(path):
            raise OutputError(f"Unsafe tracked path in {repo}: {path!r}")
        if path.casefold() in folded:
            raise OutputError(f"Case-colliding tracked paths in {repo}: {path}")
        result.add(path)
        folded.add(path.casefold())
    return frozenset(result)


def _git_head(repo: Path) -> str:
    value = _run_git(repo, "rev-parse", "--verify", "HEAD").decode("ascii", errors="strict").strip()
    if not COMMIT_RE.fullmatch(value):
        raise OutputError(f"Git HEAD is not a full commit identifier in {repo}")
    return value


def _require_clean_tracked_tree(repo: Path) -> None:
    status = _run_git(repo, "status", "--porcelain=v1", "--untracked-files=no")
    if status.strip():
        raise OutputError(f"Tracked files are modified in {repo}; use a clean checkout")


def _git_lastmod(repo: Path, relative: str) -> str:
    raw = _run_git(repo, "log", "-1", "--format=%cs", "--", relative)
    value = raw.decode("ascii", errors="strict").strip()
    if not DATE_RE.fullmatch(value):
        raise OutputError(f"No valid Git commit date for {relative}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise OutputError(f"Invalid Git commit date for {relative}") from exc
    return value


def public_page_paths(tracked_paths: Iterable[str]) -> tuple[str, ...]:
    """Select the fixed public page set plus the explicitly reserved #46 page."""
    tracked = set(tracked_paths)
    required = ROOT_PAGES | APP_UI_PAGES | FEATURE_PAGES
    missing = sorted(required - tracked)
    if missing:
        raise OutputError("Required public pages are not tracked: " + ", ".join(missing))
    selected = set(required)
    if "installed-files.html" in tracked:
        selected.add("installed-files.html")
    if len(selected) not in {29, 30}:
        raise OutputError("The canonical page inventory must contain 29 or 30 pages")
    return tuple(sorted(selected))


class _ReferenceParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []
        self.inline_css: list[str] = []
        self.inline_js: list[str] = []
        self.canonicals: list[str] = []
        self.optional_features: set[str] = set()
        self._capture: str | None = None
        self._open_elements: list[dict[str, object]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.casefold(): value or "" for key, value in attrs}
        tag_name = tag.casefold()
        if "data-fx" in values or "data-glow" in values:
            self.optional_features.add("effects")
        if "data-moment" in values:
            self.optional_features.add("moments")
        if "data-ui" in values or "data-ui-load" in values:
            self.optional_features.add("ui")
        if self._open_elements:
            parent = self._open_elements[-1]
            if (
                parent.get("data_diagram")
                and tag_name == "script"
                and values.get("type", "").casefold() == "application/json"
            ):
                parent["inline_json"] = True
        if tag_name == "link":
            rel = set(values.get("rel", "").casefold().split())
            href = values.get("href", "")
            if "canonical" in rel and href:
                self.canonicals.append(href)
            if href and rel.intersection({"stylesheet", "icon", "manifest", "preload", "modulepreload", "apple-touch-icon"}):
                self.references.append(href)
        if tag_name in {"script", "img", "source", "video", "audio", "track", "iframe", "object", "embed"}:
            for key in ("src", "poster", "data"):
                if values.get(key):
                    self.references.append(values[key])
        if tag_name == "use":
            for key in ("href", "xlink:href"):
                if values.get(key):
                    self.references.append(values[key])
        if tag_name == "meta" and values.get("content"):
            property_name = values.get("property", "").casefold()
            meta_name = values.get("name", "").casefold()
            if property_name in {"og:image", "og:image:url", "og:image:secure_url"} or meta_name in {"twitter:image", "twitter:image:src"}:
                self.references.append(values["content"])
        if values.get("srcset"):
            for candidate in values["srcset"].split(","):
                first = candidate.strip().split()
                if first:
                    self.references.append(first[0])
        if values.get("style"):
            self.inline_css.append(values["style"])
        if tag_name == "script" and not values.get("src"):
            self._capture = "script"
        elif tag_name == "style":
            self._capture = "style"
        if tag_name not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self._open_elements.append(
                {
                    "tag": tag_name,
                    "data_diagram": "data-diagram" in values,
                    "diagram_value": values.get("data-diagram", ""),
                    "inline_json": False,
                }
            )

    def handle_endtag(self, tag: str) -> None:
        tag_name = tag.casefold()
        if tag_name in {"script", "style"}:
            self._capture = None
        for index in range(len(self._open_elements) - 1, -1, -1):
            if self._open_elements[index]["tag"] == tag_name:
                self._finish_elements(index)
                break

    def _finish_elements(self, start: int) -> None:
        completed = self._open_elements[start:]
        del self._open_elements[start:]
        for element in completed:
            if not element.get("data_diagram"):
                continue
            value = str(element.get("diagram_value", "")).strip()
            if value and not value.startswith("{") and not element.get("inline_json"):
                self.optional_features.add("diagram-presets")

    def close(self) -> None:
        super().close()
        self._finish_elements(0)

    def handle_data(self, data: str) -> None:
        if self._capture == "script":
            self.inline_js.append(data)
        elif self._capture == "style":
            self.inline_css.append(data)


def _extract_css_references(text: str) -> tuple[str, ...]:
    found = [match.group(1) or match.group(2) or match.group(3) or "" for match in CSS_URL_RE.finditer(text)]
    found.extend(match.group(1) for match in CSS_IMPORT_RE.finditer(text))
    return tuple(value.strip().strip("\"'") for value in found if value.strip())


def _strip_js_comments(text: str) -> str:
    """Mask JavaScript comments while preserving quoted literals."""
    output: list[str] = []
    index = 0
    quote: str | None = None
    while index < len(text):
        character = text[index]
        if quote is not None:
            output.append(character)
            if character == "\\" and index + 1 < len(text):
                output.append(text[index + 1])
                index += 2
                continue
            if character == quote:
                quote = None
            index += 1
            continue
        if character in {"'", '"', chr(96)}:
            quote = character
            output.append(character)
            index += 1
            continue
        if text.startswith("//", index):
            output.extend((" ", " "))
            index += 2
            while index < len(text) and text[index] not in "\r\n":
                output.append(" ")
                index += 1
            continue
        if text.startswith("/*", index):
            output.extend((" ", " "))
            index += 2
            while index < len(text):
                if text.startswith("*/", index):
                    output.extend((" ", " "))
                    index += 2
                    break
                output.append(text[index] if text[index] in "\r\n" else " ")
                index += 1
            continue
        output.append(character)
        index += 1
    return "".join(output)


def _js_code_at_offset(text: str, offset: int) -> bool:
    """Reject a label context inside a quoted or ambiguous multiline literal."""
    quote: str | None = None
    index = 0
    while index < offset:
        character = text[index]
        if quote is not None:
            if character == "\\":
                index += 2
                continue
            if character == quote:
                quote = None
            elif quote != chr(96) and character in "\r\n":
                return False
        elif character in {"'", '"', chr(96)}:
            quote = character
        index += 1
    return quote is None


def _extract_js_references(text: str, parent_path: str = "") -> tuple[str, ...]:
    uncommented = _strip_js_comments(text)
    label_references = LEARNING_DATA_LABEL_REFERENCES.get(parent_path, frozenset())
    download_span = None
    if parent_path == "assets/route-demo.js":
        contexts = list(ROUTE_DOWNLOAD_LABEL_RE.finditer(uncommented))
        if len(contexts) == 1 and _js_code_at_offset(uncommented, contexts[0].start()):
            download_span = contexts[0].span("label")
    if parent_path == LINUX_RELEASE_MODULE:
        declarations = list(LINUX_RELEASE_URL_DECLARATIONS_RE.finditer(uncommented))
        if len(declarations) != 1 or not _js_code_at_offset(uncommented, declarations[0].start()):
            raise OutputError("Linux release URLs must use the approved module and repository-root declarations")
        declaration = declarations[0]
        generated_linux_spans = {declaration.span("latest"), declaration.span("version")}
        metadata_linux_spans = {declaration.span("release"), declaration.span("inventory")}
    found: list[str] = []
    for match in JS_RESOURCE_RE.finditer(uncommented):
        path = match.group("path")
        if download_span is not None and match.span("path") == download_span:
            continue
        if parent_path == LINUX_RELEASE_MODULE:
            if match.span("path") in generated_linux_spans:
                # Pages generates these two root documents after copying tracked assets.
                continue
            filename = PurePosixPath(unquote(urlsplit(path).path)).name.casefold()
            if filename in LINUX_REFERENCE_FILENAMES and match.span("path") not in metadata_linux_spans:
                raise OutputError("Unexpected Linux release or Windows release-data reference in the Linux module")
        if urlsplit(path).path in label_references:
            prefix = uncommented[: match.start()]
            if not JS_LOAD_EXPRESSION_RE.search(prefix):
                continue
        found.append(path)
    return tuple(found)


def _site_optional_features(site: Path, tracked: set[str], page_paths: Iterable[str]) -> frozenset[str]:
    candidates = {path for path in page_paths if PurePosixPath(path).suffix.casefold() in {".html", ".htm"}}
    public_html = ROOT_PAGES | APP_UI_PAGES | FEATURE_PAGES | {"404.html", "installed-files.html"}
    candidates.update(tracked.intersection(public_html))
    candidates.add("404.html")
    features: set[str] = set()
    for parent in sorted(candidates):
        raw = _read_regular_file(_site_file(site, parent), MAX_FILE_BYTES)
        try:
            text = raw.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise OutputError(f"Public HTML is not UTF-8: {parent}") from exc
        parser = _ReferenceParser()
        parser.feed(text)
        parser.close()
        features.update(parser.optional_features)
    return frozenset(features)


def resolve_local_reference(parent_path: str, reference: str) -> str | None:
    """Resolve a same-site URL to a safe repository-relative path."""
    if not reference or reference.startswith("#"):
        return None
    split = urlsplit(reference.strip())
    if split.scheme or split.netloc:
        return None
    raw_path = unquote(split.path)
    if not raw_path:
        return None
    if raw_path.startswith("/"):
        if raw_path.startswith("/ShadowPlayer/"):
            raw_path = raw_path[len("/ShadowPlayer/") :]
        raw_path = raw_path.lstrip("/")
        resolved = posixpath.normpath(raw_path)
    else:
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(parent_path), raw_path))
    if not is_safe_relative_path(resolved):
        raise OutputError(f"Local reference escapes the website root: {reference!r} in {parent_path}")
    return resolved


class _PreviewParser(html.parser.HTMLParser):
    """Inspect the static boundaries of the three isolated preview documents."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.resources: list[str] = []
        self.links: list[str] = []
        self.robots: list[str] = []
        self.policies: list[str] = []
        self.brand_images: list[str] = []
        self.in_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.casefold(): value or "" for key, value in attrs}
        tag = tag.casefold()
        if len(values) != len(attrs) or any(key.startswith("on") for key in values):
            raise OutputError("Preview contains duplicate attributes or inline event handlers")
        if tag in {"base", "object", "embed", "form", "iframe"}:
            raise OutputError("Preview contains an unsupported embedded or form element")
        if tag == "meta":
            if values.get("name", "").casefold() == "robots":
                self.robots.append(values.get("content", ""))
            if values.get("http-equiv", "").casefold() == "content-security-policy":
                self.policies.append(values.get("content", ""))
            if values.get("http-equiv", "").casefold() == "refresh":
                raise OutputError("Preview redirects are not permitted")
        if tag == "script":
            if not values.get("src") or not urlsplit(values["src"]).path.endswith(".js"):
                raise OutputError("Preview scripts must be external local files")
            self.in_script = True
            self.resources.append(values["src"])
        if tag == "link":
            if (values.get("rel", "").casefold() != "stylesheet" or not values.get("href")
                    or not urlsplit(values["href"]).path.endswith(".css")):
                raise OutputError("Preview links must be local stylesheets")
            self.resources.append(values["href"])
        if tag == "img" and values.get("src"):
            if not values["src"].startswith("data:image/png;base64,"):
                raise OutputError("Preview images must be embedded PNG data")
            self.brand_images.append(values["src"].removeprefix("data:image/png;base64,"))
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "script":
            self.in_script = False

    def handle_data(self, data: str) -> None:
        if self.in_script and data.strip():
            raise OutputError("Preview inline scripts are not permitted")


class _PreviewEntryParser(html.parser.HTMLParser):
    """Read only the entry anchors and script sources of the existing public pages."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.casefold(): value or "" for key, value in attrs}
        if tag.casefold() == "a" and "data-preview-entry" in values:
            self.anchors.append(values.get("href", ""))
        if tag.casefold() == "script" and values.get("src"):
            self.scripts.append(values["src"])


def preview_inventory(site: Path, tracked: set[str]) -> frozenset[str]:
    """Require the complete preview contract when either entry or any known file exists."""
    known = PREVIEW_PAGES | PREVIEW_ASSETS
    entry_pages = ("index.html", "app-ui/index.html")
    entries = {}
    for relative in entry_pages:
        if relative not in tracked:
            continue
        raw = _read_regular_file(_site_file(site, relative), MAX_FILE_BYTES)
        entries[relative] = raw.decode("utf-8-sig", errors="strict")
    has_entry = any(
        "data-preview-entry" in text or "preview-entry.js" in text
        or "app-ui/preview/" in text or "preview/index.html" in text
        for text in entries.values()
    )
    if not has_entry and not known.intersection(tracked):
        return frozenset()
    missing = sorted(known - tracked)
    if missing:
        raise OutputError("Preview files are not tracked: " + ", ".join(missing))
    if PREVIEW_BRAND not in tracked:
        raise OutputError("Preview brand image is not tracked")
    brand = _read_regular_file(_site_file(site, PREVIEW_BRAND), 1024 * 1024)
    if not brand.startswith(b"\x89PNG\r\n\x1a\n"):
        raise OutputError("Preview brand image is not PNG")
    for relative in entry_pages:
        text = entries.get(relative, "")
        parser = _PreviewEntryParser()
        parser.feed(text)
        parser.close()
        scripts = {resolve_local_reference(relative, ref) for ref in parser.scripts}
        anchors = {resolve_local_reference(relative, ref) for ref in parser.anchors}
        if anchors != {"app-ui/preview/index.html"} or not {
            "app-ui/preview-entry.js", "app-ui/preview/copy.js"
        }.issubset(scripts):
            raise OutputError("Preview entry is incomplete: " + relative)
    for relative in sorted(PREVIEW_PAGES):
        raw = _read_regular_file(_site_file(site, relative), MAX_FILE_BYTES)
        parser = _PreviewParser()
        parser.feed(raw.decode("utf-8-sig", errors="strict"))
        parser.close()
        if len(parser.brand_images) != 1:
            raise OutputError("Preview must include one embedded brand image: " + relative)
        encoded = parser.brand_images[0]
        if len(encoded) > 1400000:
            raise OutputError("Preview brand image exceeds its size limit: " + relative)
        try:
            image = base64.b64decode(encoded, validate=True)
        except ValueError:
            raise OutputError("Preview brand image is invalid: " + relative) from None
        if image != brand:
            raise OutputError("Preview brand image differs from the tracked image: " + relative)
        if len(parser.robots) != 1 or parser.robots[0].strip().casefold() != "noindex":
            raise OutputError("Preview must declare noindex: " + relative)
        if len(parser.policies) != 1:
            raise OutputError("Preview must declare one CSP: " + relative)
        directives: dict[str, tuple[str, ...]] = {}
        for directive in parser.policies[0].split(";"):
            words = directive.casefold().split()
            if not words:
                continue
            if words[0] in directives:
                raise OutputError("Preview contains duplicate CSP directives: " + relative)
            directives[words[0]] = tuple(words[1:])
        for key, expected in {
            "default-src": ("'none'",), "script-src": ("'self'",),
            "script-src-attr": ("'none'",), "connect-src": ("'none'",),
            "object-src": ("'none'",), "base-uri": ("'none'",),
            "form-action": ("'none'",),
        }.items():
            if directives.get(key) != expected:
                raise OutputError("Preview CSP is invalid: " + relative + " " + key)
        allowed_directives = {
            "default-src": {("'none'",)}, "script-src": {("'self'",)},
            "script-src-attr": {("'none'",)}, "connect-src": {("'none'",)},
            "object-src": {("'none'",)}, "base-uri": {("'none'",)},
            "form-action": {("'none'",)}, "worker-src": {("'none'",)},
            "media-src": {("'none'",)}, "font-src": {("'none'",)},
            "img-src": {("data:",)}, "style-src": {("'self'", "'unsafe-inline'")},
            "frame-src": {("'none'",), ("'self'", "about:")},
        }
        if any(key not in allowed_directives or value not in allowed_directives[key]
               for key, value in directives.items()):
            raise OutputError("Preview CSP contains an unsupported directive: " + relative)
        if relative == "app-ui/preview/index.html" and directives.get("frame-src") != ("'self'", "about:"):
            raise OutputError("Preview wrapper must permit only its isolated frames")
        resolved = []
        for reference in parser.resources:
            target = resolve_local_reference(relative, reference)
            if target is None or target not in PREVIEW_PAGE_RESOURCES[relative]:
                raise OutputError("Preview resource is not allowed: " + relative)
            resolved.append(target)
        if len(resolved) != len(set(resolved)) or set(resolved) != PREVIEW_PAGE_RESOURCES[relative]:
            raise OutputError("Preview resource references are incomplete: " + relative)
        for reference in parser.links:
            if reference.startswith("#"):
                continue
            target = resolve_local_reference(relative, reference)
            if target is None or target not in tracked or target not in (
                PREVIEW_PAGES | ROOT_PAGES | APP_UI_PAGES
            ):
                raise OutputError("Preview navigation is not allowed: " + relative)
    for relative in sorted(PREVIEW_ASSETS):
        raw = _read_regular_file(_site_file(site, relative), MAX_FILE_BYTES)
        text = raw.decode("utf-8-sig", errors="strict")
        references = (_extract_css_references(text) if relative.endswith(".css")
                      else _extract_js_references(text, relative))
        for reference in references:
            if reference.startswith(("#", "data:")):
                continue
            target = resolve_local_reference(relative, reference)
            if target is None or target not in PREVIEW_ASSETS:
                raise OutputError("Preview asset reference is not allowed: " + relative)
    return known


def _is_publishable_resource_path(relative: str) -> bool:
    if not is_safe_relative_path(relative):
        return False
    if relative.startswith("app-ui/preview/") or relative == "app-ui/preview-entry.js":
        return relative in PREVIEW_ASSETS
    if relative in FUTURE_INSTALLED_FILES:
        return True
    parts = PurePosixPath(relative).parts
    suffix = PurePosixPath(relative).suffix.casefold()
    if PurePosixPath(relative).name.casefold() in GENERATED_DATA_NAMES:
        return False
    if suffix not in STATIC_SUFFIXES:
        return False
    if suffix == ".html":
        return False
    if parts[0] == "assets":
        if len(parts) < 2:
            return False
        if any(part.casefold() in {".git", ".github", "tests", "test", "tools", "source", "raw", "draft"} for part in parts):
            return False
        if len(parts) >= 2 and parts[1] == "film-captions":
            if len(parts) != 4 or parts[2] not in FILM_CAPTION_IDS or suffix != ".vtt":
                return False
            if not LOCALE_CODE_RE.fullmatch(PurePosixPath(relative).stem):
                return False
        return True
    if parts[0] == "app-ui" and len(parts) >= 2:
        return True
    return False


def _site_file(site: Path, relative: str) -> Path:
    if not is_safe_relative_path(relative):
        raise OutputError(f"Unsafe site-relative path: {relative!r}")
    return site.joinpath(*PurePosixPath(relative).parts)


def _read_regular_file(path: Path, limit: int) -> bytes:
    _assert_no_reparse_chain(path, require_exists=True)
    before = os.lstat(path)
    if not stat.S_ISREG(before.st_mode) or _is_reparse_stat(before):
        raise OutputError(f"Only regular files are allowed: {path}")
    if before.st_size < 0 or before.st_size > limit:
        raise OutputError(f"File exceeds its size limit: {path}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(os.fspath(path), flags)
    try:
        after = os.fstat(descriptor)
        if not stat.S_ISREG(after.st_mode) or _is_reparse_stat(after):
            raise OutputError(f"Only regular files are allowed: {path}")
        if before.st_size != after.st_size or (before.st_ino and after.st_ino and before.st_ino != after.st_ino):
            raise OutputError(f"File changed during preflight: {path}")
        chunks: list[bytes] = []
        total = 0
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise OutputError(f"File exceeds its size limit: {path}")
                chunks.append(chunk)
        latest = os.fstat(descriptor)
        if total != before.st_size or latest.st_size != before.st_size:
            raise OutputError(f"File changed while being read: {path}")
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _hash_regular_file(path: Path, limit: int) -> tuple[int, str]:
    _assert_no_reparse_chain(path, require_exists=True)
    before = os.lstat(path)
    if not stat.S_ISREG(before.st_mode) or _is_reparse_stat(before):
        raise OutputError(f"Only regular files are allowed: {path}")
    if before.st_size < 0 or before.st_size > limit:
        raise OutputError(f"File exceeds its size limit: {path}")
    digest = hashlib.sha256()
    total = 0
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(os.fspath(path), flags)
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or _is_reparse_stat(opened):
            raise OutputError(f"Only regular files are allowed: {path}")
        if before.st_size != opened.st_size or (before.st_ino and opened.st_ino and before.st_ino != opened.st_ino):
            raise OutputError(f"File changed during preflight: {path}")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise OutputError(f"File exceeds its size limit: {path}")
                digest.update(chunk)
        after = os.fstat(descriptor)
        if total != before.st_size or after.st_size != before.st_size:
            raise OutputError(f"File changed while being hashed: {path}")
        return total, digest.hexdigest()
    finally:
        os.close(descriptor)


def _canonical_for_page(relative: str) -> str:
    if relative == "index.html":
        suffix = "/"
    elif relative.endswith("/index.html"):
        suffix = "/" + relative[: -len("index.html")]
    else:
        suffix = "/" + relative
    return CANONICAL_ROOT + suffix


def canonical_page_map(site: Path, page_paths: Iterable[str], tracked: set[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for relative in page_paths:
        if relative not in tracked:
            raise OutputError(f"Public page is not tracked: {relative}")
        raw = _read_regular_file(_site_file(site, relative), MAX_FILE_BYTES)
        try:
            text = raw.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise OutputError(f"Public HTML is not UTF-8: {relative}") from exc
        parser = _ReferenceParser()
        parser.feed(text)
        parser.close()
        if len(parser.canonicals) != 1:
            raise OutputError(f"Expected exactly one canonical URL in {relative}")
        canonical = parser.canonicals[0]
        parsed = urlsplit(canonical)
        if parsed.scheme != "https" or parsed.netloc != "kingsleyhk0323.github.io" or parsed.query or parsed.fragment:
            raise OutputError(f"Canonical URL is external, ambiguous, or non-HTTPS in {relative}")
        if canonical != _canonical_for_page(relative):
            raise OutputError(f"Canonical URL does not match the page path in {relative}")
        if canonical in result:
            raise OutputError(f"Duplicate canonical URL: {canonical}")
        result[canonical] = relative
    if len(result) not in {29, 30}:
        raise OutputError("Expected 29 or 30 unique public canonical pages")
    return result


def validate_and_rewrite_sitemap(
    raw: bytes,
    canonical_pages: Mapping[str, str],
    lastmods: Mapping[str, str],
) -> bytes:
    """Validate the existing sitemap URL set and update each page lastmod."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise OutputError("sitemap.xml is not valid XML") from exc
    if root.tag != f"{{{SITEMAP_NAMESPACE}}}urlset":
        raise OutputError("sitemap.xml must use the standard sitemap urlset namespace")
    rows = root.findall(f"{{{SITEMAP_NAMESPACE}}}url")
    found: dict[str, ET.Element] = {}
    for row in rows:
        locations = row.findall(f"{{{SITEMAP_NAMESPACE}}}loc")
        if len(locations) != 1 or not (locations[0].text or "").strip():
            raise OutputError("Every sitemap url must contain exactly one loc")
        location = (locations[0].text or "").strip()
        split = urlsplit(location)
        if split.scheme != "https" or split.netloc != "kingsleyhk0323.github.io" or split.query or split.fragment:
            raise OutputError(f"Sitemap contains a non-canonical or external URL: {location}")
        if location in found:
            raise OutputError(f"Sitemap contains duplicate URL: {location}")
        if location not in canonical_pages:
            raise OutputError(f"Sitemap URL is not a public canonical page: {location}")
        lastmod_nodes = row.findall(f"{{{SITEMAP_NAMESPACE}}}lastmod")
        if len(lastmod_nodes) > 1:
            raise OutputError(f"Sitemap has duplicate lastmod values: {location}")
        relative = canonical_pages[location]
        lastmod = lastmods.get(relative)
        if not lastmod or not DATE_RE.fullmatch(lastmod):
            raise OutputError(f"Missing valid Git lastmod for {relative}")
        if lastmod_nodes:
            lastmod_nodes[0].text = lastmod
        else:
            node = ET.Element(f"{{{SITEMAP_NAMESPACE}}}lastmod")
            node.text = lastmod
            row.insert(1, node)
        found[location] = row
    if set(found) != set(canonical_pages):
        missing = sorted(set(canonical_pages) - set(found))
        raise OutputError("Sitemap does not exactly match canonical pages: " + ", ".join(missing))
    ET.register_namespace("", SITEMAP_NAMESPACE)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def robots_allows_pages(raw: bytes, canonical_pages: Iterable[str], sitemap_url: str) -> None:
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise OutputError("robots.txt is not UTF-8") from exc
    sitemap_lines: list[str] = []
    groups: list[tuple[set[str], list[tuple[str, str]]]] = []
    agents: set[str] = set()
    rules: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        name, value = line.split(":", 1)
        directive = name.strip().casefold()
        value = value.strip()
        if directive == "sitemap":
            sitemap_lines.append(value.strip())
        elif directive == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents = set()
                rules = []
            agents.add(value.casefold())
        elif directive in {"allow", "disallow"} and agents:
            rules.append((directive, value))
    if agents:
        groups.append((agents, rules))
    if sitemap_url not in sitemap_lines:
        raise OutputError("robots.txt must advertise the canonical sitemap URL")
    applicable = [(user_agents, group_rules) for user_agents, group_rules in groups if "*" in user_agents or user_agents.intersection({"googlebot", "bingbot"})]
    published_urls = list(canonical_pages) + [sitemap_url]
    for canonical in published_urls:
        path = urlsplit(canonical).path
        for _, group_rules in applicable:
            matches: list[tuple[int, str]] = []
            for directive, pattern in group_rules:
                if not pattern:
                    continue
                terminal = pattern.endswith("$")
                plain = pattern[:-1] if terminal else pattern
                escaped = re.escape(plain).replace(r"\*", ".*")
                expression = "^" + escaped + ("$" if terminal else "")
                if re.search(expression, path):
                    specificity = len(pattern.replace("*", "").replace("$", ""))
                    matches.append((specificity, directive))
            if matches:
                longest = max(value[0] for value in matches)
                decisions = {directive for specificity, directive in matches if specificity == longest}
                if "allow" not in decisions and "disallow" in decisions:
                    raise OutputError(f"robots.txt disallows a canonical public URL: {path}")


def validate_video_manifest(raw: bytes) -> tuple[dict[str, object], dict[str, tuple[int, str]]]:
    """Validate the public manifest and return its finished-artifact digest map."""
    if len(raw) > MAX_VIDEO_MANIFEST_BYTES:
        raise OutputError("videos/manifest.json exceeds its size limit")
    try:
        manifest = json.loads(raw.decode("utf-8-sig", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OutputError("videos/manifest.json is not valid UTF-8 JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise OutputError("videos/manifest.json must use version 1")
    videos = manifest.get("videos")
    files = manifest.get("files")
    if not isinstance(videos, list) or not videos or not isinstance(files, dict):
        raise OutputError("videos/manifest.json must include videos and files")
    artifact_map: dict[str, tuple[int, str]] = {}
    for relative, metadata in files.items():
        if not isinstance(relative, str) or not is_safe_relative_path(relative):
            raise OutputError("Video manifest contains an unsafe artifact path")
        path = PurePosixPath(relative)
        if len(path.parts) < 2 or path.parts[0] not in APPROVED_VIDEO_IDS:
            raise OutputError(f"Video artifact path is outside its publication folder: {relative}")
        if path.suffix.casefold() not in {".mp4", ".webm", ".vtt", ".json", ".webp"}:
            raise OutputError(f"Video manifest names a non-artifact file: {relative}")
        if path.suffix.casefold() == ".json" and path.name != "chapters.json":
            raise OutputError(f"Unexpected JSON file in video output: {relative}")
        if not (path.name == "poster.webp" or path.name.endswith("-poster.webp") or path.name.endswith(".mp4") or path.name.endswith(".webm") or path.name.endswith(".vtt") or path.name == "chapters.json" or (len(path.parts) == 3 and path.parts[1] == "thumbnails" and path.suffix.casefold() == ".webp")):
            raise OutputError(f"Video manifest contains a source or tool path: {relative}")
        if not isinstance(metadata, dict):
            raise OutputError(f"Video artifact metadata is invalid: {relative}")
        size = metadata.get("bytes")
        digest = metadata.get("sha256")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0 or size > MAX_FILE_BYTES or not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            raise OutputError(f"Video artifact size or hash is invalid: {relative}")
        artifact_map[relative] = (size, digest)
    video_ids: set[str] = set()
    declared_refs: set[str] = set()
    for video in videos:
        if not isinstance(video, dict):
            raise OutputError("Video manifest contains an invalid video entry")
        video_id = video.get("id")
        if not isinstance(video_id, str) or not re.fullmatch(r"[a-z0-9-]+", video_id) or video_id in video_ids:
            raise OutputError("Video manifest has an invalid or duplicate id")
        video_ids.add(video_id)
        for key in ("src", "poster", "vtt", "chapters", "webm"):
            relative = video.get(key)
            if relative is None:
                continue
            if not isinstance(relative, str) or not is_safe_relative_path(relative) or not relative.startswith(video_id + "/"):
                raise OutputError(f"Video entry has an unsafe {key} path: {video_id}")
            expected_suffix = {"src": ".mp4", "poster": ".webp", "vtt": ".vtt", "chapters": ".json", "webm": ".webm"}[key]
            if PurePosixPath(relative).suffix.casefold() != expected_suffix:
                raise OutputError(f"Video entry has the wrong artifact type for {key}: {relative}")
            if relative not in artifact_map:
                raise OutputError(f"Video entry references an unlisted artifact: {relative}")
            declared_refs.add(relative)
            if key == "src":
                expected = (video.get("bytes"), video.get("sha256"))
            elif key == "webm":
                expected = (video.get("webmBytes"), video.get("webmSha256"))
            else:
                expected = artifact_map[relative]
            if key in {"src", "webm"} and (
                isinstance(expected[0], bool)
                or not isinstance(expected[0], int)
                or not isinstance(expected[1], str)
                or not SHA256_RE.fullmatch(expected[1])
            ):
                raise OutputError(f"Video entry has invalid size or hash for {relative}")
            if expected != artifact_map[relative]:
                raise OutputError(f"Video entry metadata does not match files metadata: {relative}")
    if video_ids != APPROVED_VIDEO_IDS:
        raise OutputError("The public video manifest must contain the five approved film ids")
    for relative in artifact_map:
        if relative not in declared_refs:
            path = PurePosixPath(relative)
            if not (len(path.parts) == 3 and path.parts[1] == "thumbnails" and path.suffix.casefold() == ".webp"):
                raise OutputError(f"Unreferenced video artifact is not a chapter thumbnail: {relative}")
    return manifest, artifact_map


def _locale_files(tracked: set[str], directory: str) -> dict[str, str]:
    prefix = directory.rstrip("/") + "/"
    result: dict[str, str] = {}
    for relative in tracked:
        if not relative.startswith(prefix):
            continue
        suffix = relative[len(prefix) :]
        if "/" in suffix or not suffix.endswith(".json"):
            continue
        locale = suffix[:-5]
        if not LOCALE_CODE_RE.fullmatch(locale):
            raise OutputError(f"Invalid locale filename: {relative}")
        result[locale] = relative
    return result


def _validate_public_document(relative: str, raw: bytes) -> None:
    path = PurePosixPath(relative)
    if path.parts[0] != "docs" or path.suffix.casefold() != ".md":
        raise OutputError(f"Source document is outside the public docs boundary: {relative}")
    if any(word in part.casefold() for part in path.parts for word in ("private", "internal", "draft", "working", "handoff", "secret", "credential", "operation-log")):
        raise OutputError(f"Source document path is not public: {relative}")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise OutputError(f"Source document is too large: {relative}")
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise OutputError(f"Source document is not UTF-8: {relative}") from exc
    if "\x00" in text or NON_ENGLISH_RE.search(text) or SECRET_RE.search(text) or LOCAL_PATH_RE.search(text):
        raise OutputError(f"Source document failed public-English content checks: {relative}")


def _is_linux_metadata_alias(relative: str) -> bool:
    return (
        relative.casefold().startswith("assets/")
        and PurePosixPath(relative).name.casefold() in LINUX_REFERENCE_FILENAMES
        and relative not in LINUX_METADATA_PATHS
    )


def _linux_metadata_present(site: Path, tracked: set[str]) -> bool:
    """Accept no Linux publication files or the exact pair of tracked regular files."""
    if any(_is_linux_metadata_alias(relative) for relative in tracked):
        raise OutputError("Linux and current Windows release metadata must not use asset aliases")
    present: set[str] = set()
    for relative in sorted(LINUX_METADATA_PATHS):
        path = _site_file(site, relative)
        _assert_no_reparse_chain(path.parent, require_exists=True)
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or _is_reparse_stat(info):
            raise OutputError(f"Linux publication metadata must be a regular file: {relative}")
        present.add(relative)
    if present != tracked.intersection(LINUX_METADATA_PATHS) or (present and present != LINUX_METADATA_PATHS):
        raise OutputError("Linux publication metadata must be absent or present together as two tracked files")
    return bool(present)


def _collect_asset_closure(
    site: Path,
    tracked: set[str],
    page_paths: Iterable[str],
    *,
    allowed_video_paths: Iterable[str] = (),
) -> set[str]:
    selected: set[str] = set()
    linux_module_tracked = LINUX_RELEASE_MODULE in tracked
    linux_metadata_present = linux_module_tracked and _linux_metadata_present(site, tracked)
    page_sequence = tuple(page_paths)
    optional_features = _site_optional_features(site, tracked, page_sequence)
    queue: list[str] = list(page_sequence) + ["404.html"]
    videos = set(allowed_video_paths)
    visited: set[str] = set()
    while queue:
        parent = queue.pop()
        if parent in visited:
            continue
        visited.add(parent)
        suffix = PurePosixPath(parent).suffix.casefold()
        if suffix not in {".html", ".htm", ".css", ".js", ".mjs"}:
            continue
        raw = _read_regular_file(_site_file(site, parent), MAX_FILE_BYTES)
        try:
            text = raw.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise OutputError(f"Text resource is not UTF-8: {parent}") from exc
        references: list[str] = []
        if suffix in {".html", ".htm"}:
            parser = _ReferenceParser()
            parser.feed(text)
            parser.close()
            references.extend(parser.references)
            for block in parser.inline_css:
                references.extend(_extract_css_references(block))
            for block in parser.inline_js:
                references.extend(_extract_js_references(block, parent))
        elif suffix == ".css":
            references.extend(_extract_css_references(text))
        elif suffix in {".js", ".mjs"}:
            references.extend(_extract_js_references(text, parent))
        else:
            continue
        for reference in references:
            if reference.strip().casefold().startswith("data:"):
                continue
            candidate_path = urlsplit(reference.strip()).path
            optional_feature = OPTIONAL_JS_REFERENCE_FEATURES.get((parent, unquote(candidate_path)))
            if optional_feature and optional_feature not in optional_features:
                continue
            if parent == "assets/ui/ui.js" and unquote(candidate_path) in OPTIONAL_UI_DYNAMIC_REFERENCES:
                if "ui" in optional_features:
                    raise OutputError(
                        "Active data-ui fragment resources are not safely resolvable"
                    )
                continue
            if parent == "assets/releases.mjs" and unquote(candidate_path) in RELEASE_GENERATED_ROOT_REFERENCES:
                continue
            if parent == LINUX_RELEASE_MODULE and reference in LINUX_METADATA_REFERENCES and not linux_metadata_present:
                continue
            if PurePosixPath(unquote(candidate_path)).suffix.casefold() not in MEDIA_REFERENCE_SUFFIXES:
                continue
            relative = resolve_local_reference(parent, reference)
            if relative is None:
                continue
            if linux_module_tracked and _is_linux_metadata_alias(relative):
                raise OutputError(f"Linux and current Windows release metadata must not use asset aliases: {relative}")
            if PurePosixPath(relative).name.casefold() in GENERATED_DATA_NAMES:
                continue
            if relative.startswith("videos/"):
                if relative not in videos:
                    raise OutputError(f"A public page references an artifact outside videos/manifest.json: {relative}")
                continue
            if relative not in tracked:
                raise OutputError(f"A public page references an untracked asset: {relative}")
            if not _is_publishable_resource_path(relative):
                raise OutputError(f"A public page references a non-public asset path: {relative}")
            selected.add(relative)
            if PurePosixPath(relative).suffix.casefold() in {".css", ".js", ".mjs"}:
                queue.append(relative)
    return selected


def validate_film_caption_paths(
    tracked_paths: Iterable[str],
    locale_codes: Iterable[str],
    *,
    feature_referenced: bool,
) -> frozenset[str]:
    """Require the complete translated caption set whenever film code uses it."""
    found = frozenset(path for path in tracked_paths if path.startswith("assets/film-captions/"))
    if not found and not feature_referenced:
        return found
    expected = frozenset(
        f"assets/film-captions/{video_id}/{locale}.vtt"
        for locale in locale_codes
        if locale != "en"
        for video_id in FILM_CAPTION_IDS
    )
    if found != expected or len(found) != 68:
        raise OutputError("Localized film captions must be the complete 68-file D10 set")
    return found


def release_resource_paths(tracked_paths: Iterable[str]) -> frozenset[str]:
    """Include the release strings only when the public release module exists."""
    tracked = set(tracked_paths)
    module_path = "assets/releases.mjs"
    strings_path = "assets/release-strings.json"
    if module_path not in tracked:
        return frozenset()
    if strings_path not in tracked:
        raise OutputError("assets/releases.mjs requires tracked assets/release-strings.json")
    return frozenset({module_path, strings_path})


def _generated_plan(destination: str, content: bytes) -> FilePlan:
    return FilePlan(destination, None, content, len(content), hashlib.sha256(content).hexdigest())


def _source_plan(site: Path, destination: str, relative: str, limit: int = MAX_FILE_BYTES) -> FilePlan:
    path = _site_file(site, relative)
    size, digest = _hash_regular_file(path, limit)
    return FilePlan(destination, path, None, size, digest)


def _source_doc_plan(source: Path, destination: str, relative: str) -> FilePlan:
    path = _site_file(source, relative)
    raw = _read_regular_file(path, MAX_DOCUMENT_BYTES)
    _validate_public_document(relative, raw)
    return FilePlan(destination, path, None, len(raw), hashlib.sha256(raw).hexdigest())


def _prepare_output_directory(output: Path) -> None:
    try:
        os.mkdir(output)
    except FileExistsError as exc:
        raise OutputError("Output directory appeared before creation; no files were written") from exc
    info = os.lstat(output)
    if not stat.S_ISDIR(info.st_mode) or _is_reparse_stat(info):
        raise OutputError("New output path is not a normal directory")


def _ensure_output_parent(root: Path, relative: str) -> Path:
    target = root
    parent_parts = PurePosixPath(relative).parts[:-1]
    for component in parent_parts:
        target = target / component
        try:
            os.mkdir(target)
        except FileExistsError:
            info = os.lstat(target)
            if not stat.S_ISDIR(info.st_mode) or _is_reparse_stat(info):
                raise OutputError(f"Output parent is not a normal directory: {target}")
    return target / PurePosixPath(relative).name


def _write_generated(path: Path, content: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    descriptor = os.open(os.fspath(path), flags, 0o644)
    try:
        with os.fdopen(descriptor, "wb", closefd=False) as stream:
            stream.write(content)
            stream.flush()
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _copy_source(plan: FilePlan, destination: Path) -> None:
    if plan.source is None:
        raise OutputError("Internal copy plan has no source")
    before = os.lstat(plan.source)
    if not stat.S_ISREG(before.st_mode) or _is_reparse_stat(before):
        raise OutputError(f"Source changed to a non-regular file: {plan.source}")
    source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    source_fd = os.open(os.fspath(plan.source), source_flags)
    digest = hashlib.sha256()
    total = 0
    destination_fd: int | None = None
    try:
        destination_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        destination_fd = os.open(os.fspath(destination), destination_flags, 0o644)
        opened = os.fstat(source_fd)
        if not stat.S_ISREG(opened.st_mode) or _is_reparse_stat(opened):
            raise OutputError(f"Source changed to a non-regular file: {plan.source}")
        if before.st_size != opened.st_size or (before.st_ino and opened.st_ino and before.st_ino != opened.st_ino):
            raise OutputError(f"Source changed before copy: {plan.source}")
        with os.fdopen(source_fd, "rb", closefd=False) as input_stream, os.fdopen(destination_fd, "wb", closefd=False) as output_stream:
            while True:
                chunk = input_stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > plan.size:
                    raise OutputError(f"Source grew during copy: {plan.source}")
                output_stream.write(chunk)
                digest.update(chunk)
            output_stream.flush()
            os.fsync(destination_fd)
        after = os.fstat(source_fd)
        if total != plan.size or after.st_size != plan.size or digest.hexdigest() != plan.sha256:
            raise OutputError(f"Source changed after preflight: {plan.source}")
    finally:
        os.close(source_fd)
        if destination_fd is not None:
            os.close(destination_fd)


def _copy_plan(plans: Iterable[FilePlan], output: Path) -> None:
    for plan in plans:
        destination = _ensure_output_parent(output, plan.destination)
        if plan.generated is not None:
            if len(plan.generated) != plan.size or hashlib.sha256(plan.generated).hexdigest() != plan.sha256:
                raise OutputError(f"Generated content changed before write: {plan.destination}")
            _write_generated(destination, plan.generated)
        else:
            _copy_source(plan, destination)


def build_plan(site: Path, source: Path, output: Path) -> tuple[str, str, tuple[FilePlan, ...], tuple[str, ...]]:
    validate_output_boundary(site, source, output)
    _require_clean_tracked_tree(site)
    _require_clean_tracked_tree(source)
    website_commit = _git_head(site)
    source_commit = _git_head(source)
    site_tracked = set(_tracked_paths(site))
    source_tracked = set(_tracked_paths(source))

    missing_required = sorted(REQUIRED_SITE_FILES - site_tracked)
    if missing_required:
        raise OutputError("Required public site files are not tracked: " + ", ".join(missing_required))
    google_files = {path for path in site_tracked if GOOGLE_VERIFICATION_RE.fullmatch(path)}
    if len(google_files) != 1:
        raise OutputError("Exactly one tracked Google Search Console verification file is required")

    page_paths = public_page_paths(site_tracked)
    canonical_pages = canonical_page_map(site, page_paths, site_tracked)
    sitemap_raw = _read_regular_file(_site_file(site, "sitemap.xml"), MAX_VIDEO_MANIFEST_BYTES)
    lastmods = {relative: _git_lastmod(site, relative) for relative in page_paths}
    sitemap_output = validate_and_rewrite_sitemap(sitemap_raw, canonical_pages, lastmods)
    robots_raw = _read_regular_file(_site_file(site, "robots.txt"), 1024 * 1024)
    robots_allows_pages(robots_raw, canonical_pages, CANONICAL_ROOT + "/sitemap.xml")

    locale_files = _locale_files(site_tracked, "assets/locales")
    policy_files = _locale_files(site_tracked, "assets/policies")
    if len(locale_files) != 18 or set(locale_files) != set(policy_files):
        raise OutputError("All 18 locale and policy JSON files must be tracked as matching sets")

    video_manifest_path = "videos/manifest.json"
    if video_manifest_path not in site_tracked:
        raise OutputError("videos/manifest.json must be tracked")
    video_manifest_raw = _read_regular_file(_site_file(site, video_manifest_path), MAX_VIDEO_MANIFEST_BYTES)
    video_manifest, video_files = validate_video_manifest(video_manifest_raw)
    allowed_video_paths = {video_manifest_path} | {"videos/" + relative for relative in video_files}
    video_ids = {entry["id"] for entry in video_manifest["videos"] if isinstance(entry, dict) and isinstance(entry.get("id"), str)}
    required_video_ids = set(FILM_CAPTION_IDS)
    if not required_video_ids.issubset(video_ids):
        raise OutputError("The video manifest does not include the four captioned films")

    preview_files = preview_inventory(site, site_tracked)
    preview_pages = preview_files & PREVIEW_PAGES
    site_resource_roots = set(page_paths) | {"404.html"} | preview_pages
    site_resources = _collect_asset_closure(site, site_tracked, site_resource_roots, allowed_video_paths=allowed_video_paths)
    site_resources.update(preview_files - PREVIEW_PAGES)
    if preview_files:
        site_resources.add(PREVIEW_BRAND)
    site_resources.update(locale_files.values())
    site_resources.update(policy_files.values())
    site_resources.update(FUTURE_INSTALLED_FILES.intersection(site_tracked) - {"installed-files.html"})

    film_links = {
        path
        for path in site_tracked
        if PurePosixPath(path).parent.as_posix() == "assets"
        and PurePosixPath(path).stem == "film-links"
        and PurePosixPath(path).suffix.casefold() in FILM_LINK_SUFFIXES
    }
    site_resources.update(film_links)
    site_resources.update(release_resource_paths(site_tracked))
    site_resources.update(_collect_asset_closure(site, site_tracked, site_resources, allowed_video_paths=allowed_video_paths))
    caption_feature_referenced = False
    for relative in site_resources:
        if PurePosixPath(relative).suffix.casefold() not in {".js", ".mjs"}:
            continue
        code = _read_regular_file(_site_file(site, relative), MAX_FILE_BYTES).decode("utf-8-sig", errors="strict")
        if "film-captions/" in code:
            caption_feature_referenced = True
            break
    caption_paths = validate_film_caption_paths(site_tracked, locale_files, feature_referenced=caption_feature_referenced)
    site_resources.update(caption_paths)

    for relative in site_resources:
        if relative not in site_tracked:
            raise OutputError(f"Selected website artifact is not tracked: {relative}")
        if not _is_publishable_resource_path(relative):
            raise OutputError(f"Selected website artifact is outside the public asset allowlist: {relative}")

    source_docs = sorted(
        path
        for path in source_tracked
        if path.startswith("docs/") and PurePosixPath(path).suffix.casefold() == ".md"
    )
    documents = tuple("docs/" + PurePosixPath(path).relative_to("docs").as_posix() for path in source_docs)
    plans: list[FilePlan] = []
    for relative in sorted(REQUIRED_SITE_FILES | google_files):
        if relative == "sitemap.xml":
            continue
        plans.append(_source_plan(site, relative, relative, MAX_FILE_BYTES))
    for relative in sorted(set(page_paths) | preview_pages):
        plans.append(_source_plan(site, relative, relative))
    for relative in sorted(site_resources):
        limit = MAX_VIDEO_CAPTION_BYTES if relative.startswith("assets/film-captions/") else MAX_FILE_BYTES
        plan = _source_plan(site, relative, relative, limit)
        if relative.endswith(".json"):
            raw = _read_regular_file(plan.source, min(MAX_FILE_BYTES, 8 * 1024 * 1024))
            try:
                json.loads(raw.decode("utf-8-sig", errors="strict"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise OutputError(f"Public JSON is invalid: {relative}") from exc
        if relative.startswith("assets/film-captions/"):
            raw = _read_regular_file(plan.source, MAX_VIDEO_CAPTION_BYTES)
            if not raw.decode("utf-8-sig", errors="strict").lstrip().startswith("WEBVTT"):
                raise OutputError(f"Localized caption is not WebVTT: {relative}")
        plans.append(plan)

    plans.append(_generated_plan("sitemap.xml", sitemap_output))
    for relative, (expected_size, expected_hash) in sorted(video_files.items()):
        full_relative = "videos/" + relative
        if full_relative not in site_tracked:
            raise OutputError(f"A finished video artifact is not tracked: {full_relative}")
        plan = _source_plan(site, full_relative, full_relative)
        if (plan.size, plan.sha256) != (expected_size, expected_hash):
            raise OutputError(f"Finished video artifact does not match its public manifest: {full_relative}")
        plans.append(plan)
    plans.append(_source_plan(site, video_manifest_path, video_manifest_path, MAX_VIDEO_MANIFEST_BYTES))

    for relative in source_docs:
        plans.append(_source_doc_plan(source, "docs/" + PurePosixPath(relative).relative_to("docs").as_posix(), relative))
    deployment = {
        "schemaVersion": 1,
        "modifiedBy": MODIFIED_BY,
        "sourceCommit": source_commit,
        "websiteCommit": website_commit,
        "documents": list(documents),
    }
    deployment_bytes = (json.dumps(deployment, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    plans.append(_generated_plan("data/deployment.json", deployment_bytes))

    destinations: set[str] = set()
    total_size = 0
    for plan in plans:
        if not is_safe_relative_path(plan.destination):
            raise OutputError(f"Unsafe output path: {plan.destination}")
        folded = plan.destination.casefold()
        if folded in destinations:
            raise OutputError(f"Duplicate output path: {plan.destination}")
        destinations.add(folded)
        total_size += plan.size
        if total_size > MAX_TOTAL_BYTES:
            raise OutputError("The Pages output exceeds the total size limit")
    if len(plans) > MAX_FILES:
        raise OutputError("The Pages output exceeds the file count limit")
    return source_commit, website_commit, tuple(sorted(plans, key=lambda item: item.destination)), documents


def build_output(site: Path, source: Path, output: Path) -> dict[str, object]:
    source_commit, website_commit, plans, documents = build_plan(site, source, output)
    _prepare_output_directory(output)
    _copy_plan(plans, output)
    return {
        "sourceCommit": source_commit,
        "websiteCommit": website_commit,
        "fileCount": len(plans),
        "documents": list(documents),
        "output": os.fspath(output),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a bounded static GitHub Pages output")
    parser.add_argument("--site", required=True, help="Website Git checkout")
    parser.add_argument("--source", required=True, help="Source_Code Git checkout")
    parser.add_argument("--out", required=True, help="Absolute path for a new output directory")
    arguments = parser.parse_args(argv)
    try:
        result = build_output(Path(arguments.site), Path(arguments.source), Path(arguments.out))
    except (OSError, OutputError, UnicodeError) as exc:
        print(f"pages_output: error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# Signature: OpenAI-Codex_GitHubREPOManager02
