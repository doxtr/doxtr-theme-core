"""Dark file swap mechanism for source-read interception."""

from __future__ import annotations

import fnmatch
import logging
import os
import re
from typing import Any, List, Optional

from .colors import deep_update, to_bool

logger = logging.getLogger(__name__)

__all__ = [
    "register_dark_swap_directive",
    "swap_dark_sources",
    "swap_dark_includes",
    "DARK_FILE_SWAP_DIRECTIVES_DEFAULT",
    "DARK_FILE_SWAP_EXTENSIONS_DEFAULT",
]

DARK_FILE_SWAP_DIRECTIVES_DEFAULT: dict[str, dict[str, list[str]]] = {
    "uml": {"options": ["file"]},
    "mermaid": {"options": ["file"]},
    "drawio": {"options": []},
    "drawio-figure": {"options": []},
    "drawio-image": {"options": []},
    "include": {"options": []},
    "literalinclude": {"options": []},
    "raw": {"options": ["file"]},
}

DARK_FILE_SWAP_EXTENSIONS_DEFAULT: list[str] = [
    ".puml",
    ".plantuml",
    ".iuml",
    ".mmd",
    ".mermaid",
    ".drawio",
    ".tex",
    ".sty",
    ".rst",
    ".txt",
    ".svg",
    ".png",
    ".jpg",
    ".pdf",
]

_EXCLUDED_DIRECTIVES = frozenset({"image", "figure"})
_DARK_SUFFIX = "_dark"
_custom_dark_swap_directives: list[dict[str, Any]] = []


def _reset_dark_swap_registry() -> None:
    """Clear all API-registered dark swap directives (test isolation)."""
    _custom_dark_swap_directives.clear()


def register_dark_swap_directive(name: str, file_options: Optional[List[str]] = None) -> None:
    """Register a custom directive for dark file swapping."""
    if not isinstance(name, str):
        raise TypeError(
            f"register_dark_swap_directive: name must be a string, got {type(name).__name__}"
        )
    if not name.strip():
        raise ValueError("register_dark_swap_directive: name must not be empty")
    if name in _EXCLUDED_DIRECTIVES:
        raise ValueError(
            f"register_dark_swap_directive: '{name}' is excluded from source-read swapping"
        )
    _custom_dark_swap_directives.append(
        {"name": name, "options": list(file_options) if file_options else []}
    )


def _get_effective_directives(config: Any) -> dict[str, Any]:
    result = dict(DARK_FILE_SWAP_DIRECTIVES_DEFAULT)
    user_directives = getattr(config, "doxtr_dark_file_swap_directives", {})
    if user_directives:
        deep_update(result, user_directives)
    for entry in _custom_dark_swap_directives:
        result[entry["name"]] = {"options": entry["options"]}
    for excl in _EXCLUDED_DIRECTIVES:
        result.pop(excl, None)
    return result


def _get_effective_extensions(config: Any) -> set[str]:
    extensions = getattr(config, "doxtr_dark_file_swap_extensions", None)
    if extensions is None:
        extensions = list(DARK_FILE_SWAP_EXTENSIONS_DEFAULT)
    else:
        extensions = list(extensions)
    extra = getattr(config, "doxtr_dark_file_swap_extra_extensions", None) or []
    extensions.extend(extra)
    return {ext.lower() for ext in extensions}


def _get_exclude_patterns(config: Any) -> list[str]:
    patterns = list(getattr(config, "doxtr_dark_file_swap_exclude", []) or [])
    shared = getattr(config, "doxtr_image_exclude_patterns", []) or []
    patterns.extend(shared)
    return patterns


def _is_excluded(filepath: str, exclude_patterns: list[str]) -> bool:
    basename = os.path.basename(filepath)
    return any(
        fnmatch.fnmatch(basename, pattern) or fnmatch.fnmatch(filepath, pattern)
        for pattern in exclude_patterns
    )


def _is_url(path: str) -> bool:
    return "://" in path or path.startswith("data:")


def _build_rst_argument_pattern(directive_names: list[str]) -> re.Pattern[str]:
    names_alt = "|".join(re.escape(name) for name in directive_names)
    return re.compile(
        r"^([ \t]*\.\.\s+)(" + names_alt + r")(::[ \t]+)(\S.*?)[ \t]*$", re.MULTILINE
    )


def _build_rst_option_pattern(option_names: list[str]) -> re.Pattern[str]:
    names_alt = "|".join(re.escape(name) for name in option_names)
    return re.compile(
        r"^([ \t]*:)(" + names_alt + r")(:[ \t]+)(\S.*?)[ \t]*$", re.MULTILINE
    )


def _build_myst_argument_pattern(directive_names: list[str]) -> re.Pattern[str]:
    names_alt = "|".join(re.escape(name) for name in directive_names)
    return re.compile(
        r"^([ \t]*`{3,}\{)(" + names_alt + r")(\}[ \t]+)(\S.*?)[ \t]*$", re.MULTILINE
    )


def _resolve_dark_variant(
    filepath: str, srcdir: str, docdir: str, valid_extensions: set[str]
) -> str:
    _, ext = os.path.splitext(filepath)
    if ext.lower() not in valid_extensions or os.path.isabs(filepath):
        return ""
    abs_path = os.path.normpath(os.path.join(docdir, filepath))
    if not os.path.isfile(abs_path):
        abs_path = os.path.normpath(os.path.join(srcdir, filepath))
        if not os.path.isfile(abs_path):
            return ""
    base, ext = os.path.splitext(filepath)
    dark_filepath = f"{base}{_DARK_SUFFIX}{ext}"
    for root in (docdir, srcdir):
        if os.path.isfile(os.path.normpath(os.path.join(root, dark_filepath))):
            return dark_filepath
    return ""


def _track_swap(
    app: Any, docname: str, original: str, dark_path: str, srcdir: str, docdir: str
) -> None:
    if not hasattr(app.env, "_doxtr_dark_source_swapped"):
        app.env._doxtr_dark_source_swapped = set()
    app.env._doxtr_dark_source_swapped.add(original)
    dark_abs = os.path.normpath(os.path.join(docdir, dark_path))
    if not os.path.isfile(dark_abs):
        dark_abs = os.path.normpath(os.path.join(srcdir, dark_path))
    app.env.note_dependency(dark_abs)
    logger.info("[Doxtr Dark Swap] %s: %s -> %s", docname, original, dark_path)


def _try_swap_path(
    filepath: str,
    srcdir: str,
    docdir: str,
    valid_extensions: set[str],
    exclude_patterns: list[str],
    app: Any,
    docname: str,
) -> str:
    if _is_url(filepath) or os.path.isabs(filepath) or _is_excluded(filepath, exclude_patterns):
        return ""
    dark_path = _resolve_dark_variant(filepath, srcdir, docdir, valid_extensions)
    if dark_path:
        _track_swap(app, docname, filepath, dark_path, srcdir, docdir)
    return dark_path


def _perform_swap(
    source_text: str,
    app: Any,
    docname: str,
    srcdir: str,
    docdir: str,
    directives_config: dict[str, Any],
    valid_extensions: set[str],
    exclude_patterns: list[str],
) -> str:
    if not source_text.strip():
        return source_text
    directive_names = list(directives_config.keys())
    if not directive_names:
        return source_text
    all_opts = {opt for dc in directives_config.values() for opt in dc.get("options", [])}

    def _sub(pat: re.Pattern[str]) -> str:
        def _repl(match: re.Match[str]) -> str:
            dark_path = _try_swap_path(
                match.group(4), srcdir, docdir, valid_extensions, exclude_patterns, app, docname
            )
            if dark_path:
                return f"{match.group(1)}{match.group(2)}{match.group(3)}{dark_path}"
            return match.group(0)

        return pat.sub(_repl, source_text)

    source_text = _sub(_build_rst_argument_pattern(directive_names))
    if all_opts:
        source_text = _sub(_build_rst_option_pattern(sorted(all_opts)))
    source_text = _sub(_build_myst_argument_pattern(directive_names))
    return source_text


def swap_dark_sources(app: Any, docname: str, source: list[str]) -> None:
    """Sphinx ``source-read`` handler rewriting file paths to ``_dark`` variants."""
    if app.builder.name != "latex":
        return
    if not to_bool(getattr(app.config, "doxtr_dark_mode", False), default=False):
        return
    if getattr(app.config, "doxtr_dark_mode_strategy_resolved", "invert") == "passthrough":
        return
    if not to_bool(getattr(app.config, "doxtr_enable_dark_file_swap", True), default=True):
        return
    srcdir = str(app.srcdir)
    docdir = os.path.dirname(os.path.join(srcdir, docname.replace("/", os.sep)))
    source[0] = _perform_swap(
        source[0],
        app,
        docname,
        srcdir,
        docdir,
        _get_effective_directives(app.config),
        _get_effective_extensions(app.config),
        _get_exclude_patterns(app.config),
    )


def swap_dark_includes(
    app: Any, relative_path: Any, parent_docname: str, source: list[str]
) -> None:
    """Sphinx ``include-read`` counterpart to :func:`swap_dark_sources`."""
    swap_dark_sources(app, parent_docname, source)
