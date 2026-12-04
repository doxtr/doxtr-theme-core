"""Universal font registration and output-target formatting utilities."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Collection, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

VALID_FONT_KEYS: set[str] = {
    "dir",
    "pattern",
    "weights",
    "upright",
    "bold",
    "italic",
    "bold_italic",
    "extra_faces",
    "options",
}

SYSTEM_CSS_FONTS: frozenset[str] = frozenset(
    {
        "serif",
        "sans-serif",
        "monospace",
        "cursive",
        "fantasy",
        "system-ui",
        "ui-serif",
        "ui-sans-serif",
        "ui-monospace",
        "ui-rounded",
        "emoji",
        "math",
        "fangsong",
        "-apple-system",
        "blinkmacsystemfont",
        "segoe ui",
        "roboto",
        "helvetica neue",
        "helvetica",
        "arial",
        "georgia",
        "times new roman",
        "times",
        "courier new",
        "courier",
        "cascadia mono",
        "cascadia code",
        "sfmono-regular",
        "sf mono",
        "menlo",
        "monaco",
        "consolas",
        "liberation mono",
        "dejavu sans mono",
        "bitstream vera sans mono",
    }
)

_api_font_registrations: List[dict[str, Any]] = []
_registered_fonts: List[dict[str, Any]] = []
_fonts_processed: bool = False
_UNSAFE_LATEX_CHARS = set("[]{}#&%\\")

_WEIGHT_NAMES: Dict[int, str] = {
    100: "Thin",
    200: "ExtraLight",
    250: "ExtraLight",
    275: "ExtraLight",
    300: "Light",
    400: "",
    500: "Medium",
    600: "SemiBold",
    700: "Bold",
    800: "ExtraBold",
    900: "Black",
}

_font_renderer_fn: Optional[Callable[[List[dict[str, Any]]], str]] = None
_font_discoverer_fn: Optional[Callable[[Path], None]] = None


def register_font_family(
    name: str,
    fonts_dir: Union[str, Path],
    upright: str,
    bold: Optional[str] = None,
    italic: Optional[str] = None,
    bold_italic: Optional[str] = None,
    options: str = "",
) -> None:
    """Register a custom font family for LaTeX and web renderers."""
    global _fonts_processed
    if _fonts_processed:
        logger.warning(
            "[Doxtr Fonts] register_font_family('%s') called after config_inited.", name
        )
        return
    entry = {
        "name": name,
        "fonts_dir": Path(fonts_dir),
        "upright": upright,
        "bold": bold or upright,
        "italic": italic or upright,
        "bold_italic": bold_italic or bold or upright,
        "options": options or "",
        "source": "api",
    }
    _api_font_registrations[:] = [f for f in _api_font_registrations if f["name"] != name]
    _api_font_registrations.append(entry)


def _expand_pattern(faces: dict[str, str], pattern: Optional[Union[str, dict[str, str]]]) -> dict[str, str]:
    upright_val = faces.get("upright", faces.get("regular", ""))
    bold_val = faces.get("bold", upright_val)
    italic_val = faces.get("italic", upright_val)
    bold_italic_val = faces.get("bold_italic", bold_val)
    if pattern is None:
        return {
            "upright": upright_val,
            "bold": bold_val,
            "italic": italic_val,
            "bold_italic": bold_italic_val,
        }
    if isinstance(pattern, str):
        return {
            "upright": pattern.replace("{weight}", upright_val),
            "bold": pattern.replace("{weight}", bold_val),
            "italic": pattern.replace("{weight}", italic_val),
            "bold_italic": pattern.replace("{weight}", bold_italic_val),
        }
    upright_pattern = pattern.get("upright", pattern.get("regular", ""))
    italic_pattern = pattern.get("italic", upright_pattern)
    return {
        "upright": upright_pattern.replace("{weight}", upright_val),
        "bold": upright_pattern.replace("{weight}", bold_val),
        "italic": italic_pattern.replace("{weight}", italic_val),
        "bold_italic": italic_pattern.replace("{weight}", bold_italic_val),
    }


def register_font_families(
    fonts_dir: Union[str, Path],
    families: dict[str, dict[str, str]],
    pattern: Optional[Union[str, dict[str, str]]] = None,
    options: str = "",
) -> None:
    """Batch-register multiple font families from a single directory."""
    if pattern is not None:
        patterns = [pattern] if isinstance(pattern, str) else list(pattern.values())
        for p in patterns:
            if "{weight}" not in p:
                logger.warning(
                    "[Doxtr Fonts] Pattern '%s' does not contain {weight} placeholder.", p
                )
    for name, faces in families.items():
        resolved = _expand_pattern(faces, pattern)
        register_font_family(
            name=name,
            fonts_dir=fonts_dir,
            upright=resolved["upright"],
            bold=resolved["bold"],
            italic=resolved["italic"],
            bold_italic=resolved["bold_italic"],
            options=faces.get("options", options) or "",
        )


def get_registered_fonts() -> List[dict[str, Any]]:
    """Return a read-only shallow copy of all registered font families."""
    return list(_registered_fonts)


def _clear_font_registry() -> None:
    global _fonts_processed
    _registered_fonts.clear()
    _fonts_processed = False


def _set_fonts_processed() -> None:
    global _fonts_processed
    _fonts_processed = True


def register_font_renderer(fn: Callable[[List[dict[str, Any]]], str]) -> None:
    """Register a custom LaTeX font feature generator."""
    global _font_renderer_fn
    if _fonts_processed:
        logger.warning("[Doxtr Fonts] register_font_renderer() called too late; ignored.")
        return
    _font_renderer_fn = fn


def register_font_discoverer(fn: Callable[[Path], None]) -> None:
    """Register a custom font directory scanner."""
    global _font_discoverer_fn
    if _fonts_processed:
        logger.warning("[Doxtr Fonts] register_font_discoverer() called too late; ignored.")
        return
    _font_discoverer_fn = fn


def _deduplicate_registry() -> None:
    seen: Dict[str, int] = {}
    for i, entry in enumerate(_registered_fonts):
        seen[entry["name"]] = i
    keep = set(seen.values())
    _registered_fonts[:] = [entry for i, entry in enumerate(_registered_fonts) if i in keep]


def _get_weight_suffix(weight_class: int) -> str:
    if weight_class in _WEIGHT_NAMES:
        return _WEIGHT_NAMES[weight_class]
    closest = min(sorted(_WEIGHT_NAMES.keys()), key=lambda w: abs(w - weight_class))
    return _WEIGHT_NAMES[closest]


def _find_bold_weight(by_weight: dict[int, list[Any]], current_weight: int) -> int:
    target = 700 if current_weight <= 400 else min(current_weight + 200, 900)
    available = sorted(by_weight.keys())
    if target in by_weight:
        return target
    higher = [w for w in available if w >= target]
    if higher:
        return higher[0]
    above = [w for w in available if w > current_weight]
    return above[-1] if above else current_weight


def discover_fonts_in_dir(fonts_dir: Union[str, Path]) -> List[dict[str, Any]]:
    """Scan *fonts_dir* for ``.ttf`` / ``.otf`` / ``.woff`` / ``.woff2`` files."""
    try:
        from fontTools.ttLib import TTFont  # type: ignore[import-untyped]
    except ImportError:
        logger.info("[Doxtr Fonts] fonttools not installed; auto-discovery skipped.")
        return []
    fonts_dir = Path(fonts_dir)
    if not fonts_dir.is_dir():
        return []
    font_entries: List[dict[str, Any]] = []
    variable_fonts: List[dict[str, Any]] = []
    for ext in ("*.ttf", "*.otf", "*.woff", "*.woff2"):
        for font_path in sorted(fonts_dir.glob(ext)):
            try:
                with TTFont(font_path) as font:
                    name_table = font["name"]
                    pref_family = name_table.getName(16, 3, 1, 0x0409)
                    family_rec = name_table.getName(1, 3, 1, 0x0409)
                    chosen = pref_family or family_rec
                    if not chosen:
                        continue
                    family_name = chosen.toUnicode()
                    if not family_name:
                        continue
                    is_variable = "fvar" in font
                    weight_range = "100 900"
                    if is_variable:
                        wght_axis = next(
                            (ax for ax in font["fvar"].axes if ax.axisTag == "wght"),
                            None,
                        )
                        if wght_axis is not None:
                            weight_range = f"{int(wght_axis.minValue)} {int(wght_axis.maxValue)}"
                    os2 = font.get("OS/2")
                    weight_class = os2.usWeightClass if os2 else 400
                    is_italic = bool(os2.fsSelection & 1) if os2 else False
                    item = {
                        "path": font_path,
                        "filename": font_path.name,
                        "family": family_name,
                        "weight": weight_class,
                        "italic": is_italic,
                        "variable": is_variable,
                        "weight_range": weight_range,
                    }
                    (variable_fonts if is_variable else font_entries).append(item)
            except Exception as exc:
                logger.debug("[Doxtr Fonts] Metadata read failed for %s: %s", font_path.name, exc)

    discovered: List[dict[str, Any]] = []
    seen_names: set[str] = set()
    var_by_family: Dict[str, list[dict[str, Any]]] = {}
    for item in variable_fonts:
        var_by_family.setdefault(item["family"], []).append(item)
    for family_name, var_entries in sorted(var_by_family.items()):
        upright_var = next((e for e in var_entries if not e["italic"]), None)
        italic_var = next((e for e in var_entries if e["italic"]), None)
        base_var = upright_var or italic_var
        if base_var is None:
            continue
        upright_file = (upright_var or base_var)["filename"]
        italic_file = (italic_var or upright_var or base_var)["filename"]
        discovered.append(
            {
                "name": family_name,
                "fonts_dir": fonts_dir,
                "upright": upright_file,
                "bold": upright_file,
                "italic": italic_file,
                "bold_italic": italic_file,
                "options": "",
                "source": "auto_discover",
                "variable": True,
                "weight_range": base_var.get("weight_range", "100 900"),
            }
        )
        seen_names.add(family_name)

    families: Dict[str, list[dict[str, Any]]] = {}
    for item in font_entries:
        families.setdefault(item["family"], []).append(item)

    for family_name, entries in sorted(families.items()):
        by_weight: Dict[int, list[dict[str, Any]]] = {}
        for item in entries:
            by_weight.setdefault(item["weight"], []).append(item)
        for weight_class, weight_entries in sorted(by_weight.items()):
            suffix = _get_weight_suffix(weight_class)
            reg_name = f"{family_name} {suffix}".strip() if suffix else family_name
            if reg_name in seen_names:
                continue
            upright = next((e for e in weight_entries if not e["italic"]), None)
            italic = next((e for e in weight_entries if e["italic"]), None)
            if not upright:
                continue
            bold_w = _find_bold_weight(by_weight, weight_class)
            bold_e = next((e for e in by_weight.get(bold_w, []) if not e["italic"]), None)
            bi_e = next((e for e in by_weight.get(bold_w, []) if e["italic"]), None)
            discovered.append(
                {
                    "name": reg_name,
                    "fonts_dir": fonts_dir,
                    "upright": upright["filename"],
                    "bold": bold_e["filename"] if bold_e else upright["filename"],
                    "italic": italic["filename"] if italic else upright["filename"],
                    "bold_italic": (
                        bi_e["filename"]
                        if bi_e
                        else (bold_e["filename"] if bold_e else upright["filename"])
                    ),
                    "options": "",
                    "source": "auto_discover",
                }
            )
            seen_names.add(reg_name)
    return discovered


def auto_discover_fonts(fonts_dir: Union[str, Path]) -> None:
    """Scan *fonts_dir* and append newly discovered families to ``_registered_fonts``."""
    existing_names = {f["name"] for f in _registered_fonts}
    for entry in discover_fonts_in_dir(fonts_dir):
        if entry["name"] in existing_names:
            continue
        _registered_fonts.append(entry)
        existing_names.add(entry["name"])


def _normalize_extra_faces(raw_faces: Any) -> List[dict[str, str]]:
    """Normalize optional ``extra_faces`` declarations into ``{file, weight, style}`` dicts."""
    if not raw_faces or not isinstance(raw_faces, (list, tuple)):
        return []
    normalized: List[dict[str, str]] = []
    for item in raw_faces:
        if not isinstance(item, dict):
            continue
        fname = str(item.get("file", "") or "").strip()
        if not fname:
            continue
        weight = str(item.get("weight", "400") or "400").strip()
        raw_style = str(item.get("style", "normal") or "normal").strip().lower()
        style = "italic" if raw_style == "italic" else "normal"
        normalized.append({"file": fname, "weight": weight, "style": style})
    return normalized


def _entry_font_paths(entry: dict[str, Any]) -> List[Path]:
    """Return every font file path referenced by a registered family entry."""
    fonts_dir = Path(entry.get("fonts_dir") or ".")
    paths: List[Path] = []
    for key in ("upright", "bold", "italic", "bold_italic"):
        filename = entry.get(key)
        if filename:
            paths.append(fonts_dir / str(filename))
    for face in entry.get("extra_faces") or ():
        fname = face.get("file") if isinstance(face, dict) else None
        if fname:
            paths.append(fonts_dir / str(fname))
    return paths


def _parse_font_entry(
    name: str,
    spec: dict[str, Any],
    base_dir: Path,
    *,
    source: str,
) -> dict[str, Any]:
    """Normalize a user/theme font family mapping into an internal registry entry."""
    unknown = set(spec.keys()) - VALID_FONT_KEYS
    if unknown:
        logger.warning(
            "[Doxtr Fonts] Unknown keys in font entry '%s': %s", name, sorted(unknown)
        )
    fonts_dir = Path(spec.get("dir", "."))
    if not fonts_dir.is_absolute():
        fonts_dir = base_dir / fonts_dir
    pattern = spec.get("pattern")
    options = spec.get("options", "")
    if pattern:
        weights = spec.get("weights", {})
        uw = weights.get("upright", "")
        resolved = _expand_pattern(
            {
                "upright": uw,
                "bold": weights.get("bold", uw),
                "italic": weights.get("italic", uw),
                "bold_italic": weights.get("bold_italic", weights.get("bold", uw)),
            },
            pattern,
        )
    else:
        upright = spec.get("upright", "")
        resolved = {
            "upright": upright,
            "bold": spec.get("bold", upright),
            "italic": spec.get("italic", upright),
            "bold_italic": spec.get("bold_italic", spec.get("bold", upright)),
        }
    parsed: dict[str, Any] = {
        "name": name,
        "fonts_dir": fonts_dir,
        "upright": resolved["upright"],
        "bold": resolved["bold"],
        "italic": resolved["italic"],
        "bold_italic": resolved["bold_italic"],
        "options": options,
        "source": source,
    }
    extra_faces = _normalize_extra_faces(spec.get("extra_faces"))
    if extra_faces:
        parsed["extra_faces"] = extra_faces
    return parsed


def process_user_font_config(doxtr_fonts: dict[str, Any], confdir: str) -> None:
    """Parse user ``doxtr_fonts`` config dict and register each family."""
    base_dir = Path(confdir)
    for name, spec in (doxtr_fonts or {}).items():
        _registered_fonts[:] = [f for f in _registered_fonts if f["name"] != name]
        _registered_fonts.append(_parse_font_entry(name, spec, base_dir, source="user_config"))


def collect_theme_fonts(
    config: Any,
    confdir: Optional[Union[str, Path]] = None,
    *,
    spec: Any = None,
) -> List[dict[str, Any]]:
    """Return deduplicated font registrations for the active theme + user config.

    Precedence (lowest -> highest):
    1. ``spec.fonts.fonts_dirs`` (auto-discovered static/variable TTF/OTF/WOFF files)
    2. ``spec.fonts.registered_families`` (explicitly declared theme font families)
    3. ``register_font_family()`` API registrations
    4. Project ``<confdir>/fonts`` directory (auto-discovered, non-overwriting)
    5. User ``config.doxtr_fonts`` overrides
    """
    if spec is None:
        from .orchestrator import get_active_theme

        spec = get_active_theme(config)

    merged: Dict[str, dict[str, Any]] = {}
    base_dir = Path(confdir) if confdir else Path.cwd()
    fonts_spec = getattr(spec, "fonts", None)

    reg_entries: Dict[str, dict[str, Any]] = {}
    claimed_files: set[Path] = set()
    for fam_name, fam_spec in (getattr(fonts_spec, "registered_families", {}) or {}).items():
        if isinstance(fam_spec, dict):
            parsed = _parse_font_entry(fam_name, fam_spec, base_dir, source="theme_spec")
            reg_entries[fam_name] = parsed
            for p in _entry_font_paths(parsed):
                claimed_files.add(p.resolve())

    for raw_dir in (getattr(fonts_spec, "fonts_dirs", ()) or ()):
        dir_path = Path(raw_dir)
        if not dir_path.is_absolute():
            dir_path = base_dir / dir_path
        for entry in discover_fonts_in_dir(dir_path):
            if entry["name"] in reg_entries:
                continue
            entry_paths = {p.resolve() for p in _entry_font_paths(entry)}
            if entry_paths and entry_paths.issubset(claimed_files):
                continue
            merged.setdefault(entry["name"], entry)

    for fam_name, parsed in reg_entries.items():
        merged[fam_name] = parsed

    for api_entry in _api_font_registrations:
        merged[api_entry["name"]] = dict(api_entry)

    if confdir:
        project_fonts = Path(confdir) / "fonts"
        if project_fonts.is_dir():
            for entry in discover_fonts_in_dir(project_fonts):
                merged.setdefault(entry["name"], entry)

    user_fonts = getattr(config, "doxtr_fonts", None) or {}
    if isinstance(user_fonts, dict):
        for fam_name, fam_spec in user_fonts.items():
            if isinstance(fam_spec, dict):
                merged[fam_name] = _parse_font_entry(
                    fam_name, fam_spec, base_dir, source="user_config"
                )

    return list(merged.values())


def collect_font_files(registered: List[dict[str, Any]]) -> List[str]:
    """Return deduplicated absolute font file paths for builder copying."""
    seen: set[str] = set()
    files: List[str] = []
    for entry in registered:
        for path_obj in _entry_font_paths(entry):
            path = str(path_obj)
            if path not in seen:
                seen.add(path)
                files.append(path)
    return files


def generate_font_features(registered: List[dict[str, Any]]) -> str:
    r"""Generate LaTeX ``\defaultfontfeatures+`` blocks for registered families."""
    blocks = []
    for entry in registered:
        if not entry.get("upright"):
            logger.warning(
                "[Doxtr Fonts] Skipping family '%s': 'upright' filename is empty.",
                entry.get("name", "?"),
            )
            continue
        options_str = f",\n  {entry['options']}" if entry["options"] else ""
        blocks.append(
            f"\\defaultfontfeatures+[{entry['name']}]{{\n"
            f"  Path=./,\n"
            f"  UprightFont={entry['upright']},\n"
            f"  BoldFont={entry['bold']},\n"
            f"  ItalicFont={entry['italic']},\n"
            f"  BoldItalicFont={entry['bold_italic']}{options_str}\n"
            f"}}"
        )
    return "\n".join(blocks)


def _font_format_for_ext(fname: str, ext_filter: Optional[set[str]]) -> Optional[str]:
    ext = Path(fname).suffix.lower()
    if ext_filter is not None and ext not in ext_filter:
        return None
    if ext == ".otf":
        return "opentype"
    if ext == ".woff2":
        return "woff2"
    if ext == ".woff":
        return "woff"
    return "truetype"


def _weight_sort_key(weight: str) -> tuple[int, str]:
    first = str(weight).split()[0]
    try:
        return (int(first), str(weight))
    except ValueError:
        return (400, str(weight))


def generate_css_font_faces(
    registered: List[dict[str, Any]],
    url_prefix: str = "fonts/",
    *,
    allowed_extensions: Optional[Collection[str]] = None,
) -> str:
    """Generate CSS ``@font-face`` rules for web/HTML/EPUB renderers."""
    ext_filter: Optional[set[str]] = None
    if allowed_extensions is not None:
        ext_filter = {
            e.lower() if e.startswith(".") else f".{e.lower()}"
            for e in allowed_extensions
        }
    faces = [
        ("upright", "normal", "400"),
        ("bold", "normal", "700"),
        ("italic", "italic", "400"),
        ("bold_italic", "italic", "700"),
    ]
    blocks: list[str] = []
    for entry in registered:
        name = entry.get("name", "")
        if not name:
            continue
        seen_urls: set[tuple[str, str, str]] = set()
        seen_styles: set[tuple[str, str]] = set()
        candidates: list[tuple[str, str, str]] = []

        if entry.get("variable"):
            w_range = str(entry.get("weight_range", "100 900") or "100 900")
            if entry.get("upright"):
                candidates.append((str(entry["upright"]), "normal", w_range))
            if entry.get("italic") and entry.get("italic") != entry.get("upright"):
                candidates.append((str(entry["italic"]), "italic", w_range))
        else:
            for key, fstyle, fweight in faces:
                fname = entry.get(key)
                if fname:
                    candidates.append((str(fname), fstyle, fweight))

        for extra in entry.get("extra_faces") or ():
            if isinstance(extra, dict) and extra.get("file"):
                candidates.append(
                    (
                        str(extra["file"]),
                        "italic" if str(extra.get("style", "normal")).lower() == "italic" else "normal",
                        str(extra.get("weight", "400") or "400"),
                    )
                )

        if entry.get("extra_faces"):
            candidates.sort(key=lambda item: (_weight_sort_key(item[2]), 0 if item[1] == "normal" else 1))

        for fname, fstyle, fweight in candidates:
            fmt = _font_format_for_ext(fname, ext_filter)
            if fmt is None:
                continue
            sig = (fname, fstyle, fweight)
            style_sig = (fstyle, fweight)
            if sig in seen_urls or style_sig in seen_styles:
                continue
            seen_urls.add(sig)
            seen_styles.add(style_sig)
            blocks.append(
                f"@font-face {{\n"
                f"  font-family: '{name}';\n"
                f"  src: url('{url_prefix}{fname}') format('{fmt}');\n"
                f"  font-style: {fstyle};\n"
                f"  font-weight: {fweight};\n"
                f"  font-display: swap;\n"
                f"}}"
            )
    return "\n\n".join(blocks)


def parse_css_font_families(stack: str) -> List[str]:
    """Parse a CSS ``font-family`` stack string into unquoted family names."""
    if not stack or not isinstance(stack, str):
        return []
    out: List[str] = []
    seen: set[str] = set()
    for part in stack.split(","):
        cleaned = part.strip().strip("'\"").strip()
        if not cleaned:
            continue
        low = cleaned.lower()
        if low not in seen:
            seen.add(low)
            out.append(cleaned)
    return out


def find_unbundled_css_fonts(spec: Any, registered: List[dict[str, Any]]) -> List[str]:
    """Return custom primary CSS font families on *spec* lacking bundled font files.

    Inspects the primary (first) family declared on ``css_body_stack``,
    ``css_heading_stack``, ``css_mono_stack``, and each value in ``heading_fonts``.
    Generic CSS families and OS system fonts in :data:`SYSTEM_CSS_FONTS` are ignored.
    """
    fonts_spec = getattr(spec, "fonts", None)
    if fonts_spec is None:
        return []

    bundled_names: set[str] = set()
    for entry in registered:
        name = str(entry.get("name", "") or "").strip()
        if name and any(p.is_file() for p in _entry_font_paths(entry)):
            bundled_names.add(name.lower())

    stacks: List[str] = [
        str(getattr(fonts_spec, "css_body_stack", "") or ""),
        str(getattr(fonts_spec, "css_heading_stack", "") or ""),
        str(getattr(fonts_spec, "css_mono_stack", "") or ""),
    ]
    for h_stack in (getattr(fonts_spec, "heading_fonts", {}) or {}).values():
        if isinstance(h_stack, str) and h_stack.strip():
            stacks.append(h_stack)

    missing: List[str] = []
    seen_missing: set[str] = set()
    for stack in stacks:
        parsed = parse_css_font_families(stack)
        if not parsed:
            continue
        primary = parsed[0]
        low = primary.lower()
        if low in SYSTEM_CSS_FONTS or low in bundled_names or low in seen_missing:
            continue
        seen_missing.add(low)
        missing.append(primary)
    return missing


def validate_font_files(registered: List[dict[str, Any]]) -> None:
    """Warn on unsafe LaTeX family names or missing font files on disk."""
    for entry in registered:
        unsafe = "".join(c for c in entry["name"] if c in _UNSAFE_LATEX_CHARS)
        if unsafe:
            logger.warning(
                "[Doxtr Fonts] Family '%s' contains LaTeX-unsafe characters: %s",
                entry["name"],
                unsafe,
            )
        fonts_dir = Path(entry.get("fonts_dir") or ".")
        seen_names: set[str] = set()
        for key in ("upright", "bold", "italic", "bold_italic"):
            filename = entry.get(key)
            if not filename or filename in seen_names:
                continue
            seen_names.add(filename)
            if not (fonts_dir / filename).is_file():
                logger.warning(
                    "[Doxtr Fonts] Font file not found: %s (family '%s', face '%s')",
                    filename,
                    entry["name"],
                    key,
                )
        for face in entry.get("extra_faces") or ():
            if not isinstance(face, dict):
                continue
            filename = face.get("file")
            if not filename or filename in seen_names:
                continue
            seen_names.add(filename)
            if not (fonts_dir / filename).is_file():
                logger.warning(
                    "[Doxtr Fonts] Font file not found: %s (family '%s', extra_face %s/%s)",
                    filename,
                    entry["name"],
                    face.get("weight", "?"),
                    face.get("style", "normal"),
                )


def inject_font_features(
    latex_elements: dict[str, Any],
    dynamic_fontpkg: str,
    registered: List[dict[str, Any]],
) -> None:
    r"""Inject ``\defaultfontfeatures+`` blocks into ``latex_elements['fontpkg']``."""
    if not registered:
        latex_elements.setdefault("fontpkg", dynamic_fontpkg)
        return
    renderer = _font_renderer_fn or generate_font_features
    block = renderer(registered)
    if "fontpkg" in latex_elements:
        latex_elements["fontpkg"] = block + "\n" + latex_elements["fontpkg"]
    else:
        latex_elements["fontpkg"] = block + "\n" + dynamic_fontpkg
