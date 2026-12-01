"""Universal font registration and output-target formatting utilities."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

VALID_FONT_KEYS: set[str] = {
    "dir",
    "pattern",
    "weights",
    "upright",
    "bold",
    "italic",
    "bold_italic",
    "options",
}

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
    """Scan *fonts_dir* for ``.ttf`` / ``.otf`` files using ``fontTools`` if installed."""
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
    for ext in ("*.ttf", "*.otf"):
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
                    }
                    (variable_fonts if is_variable else font_entries).append(item)
            except Exception as exc:
                logger.debug("[Doxtr Fonts] Metadata read failed for %s: %s", font_path.name, exc)

    discovered: List[dict[str, Any]] = []
    seen_names: set[str] = set()
    for item in variable_fonts:
        if item["family"] in seen_names:
            continue
        discovered.append(
            {
                "name": item["family"],
                "fonts_dir": fonts_dir,
                "upright": item["filename"],
                "bold": item["filename"],
                "italic": item["filename"],
                "bold_italic": item["filename"],
                "options": "",
                "source": "auto_discover",
            }
        )
        seen_names.add(item["family"])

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
    return {
        "name": name,
        "fonts_dir": fonts_dir,
        "upright": resolved["upright"],
        "bold": resolved["bold"],
        "italic": resolved["italic"],
        "bold_italic": resolved["bold_italic"],
        "options": options,
        "source": source,
    }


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
    1. ``spec.fonts.fonts_dirs`` (auto-discovered static/variable TTF/OTF files)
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

    for raw_dir in (getattr(fonts_spec, "fonts_dirs", ()) or ()):
        dir_path = Path(raw_dir)
        if not dir_path.is_absolute():
            dir_path = base_dir / dir_path
        for entry in discover_fonts_in_dir(dir_path):
            merged.setdefault(entry["name"], entry)

    for fam_name, fam_spec in (getattr(fonts_spec, "registered_families", {}) or {}).items():
        if isinstance(fam_spec, dict):
            merged[fam_name] = _parse_font_entry(fam_name, fam_spec, base_dir, source="theme_spec")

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
        for key in ("upright", "bold", "italic", "bold_italic"):
            filename = entry[key]
            if not filename:
                continue
            path = str(entry["fonts_dir"] / filename)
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


def generate_css_font_faces(registered: List[dict[str, Any]], url_prefix: str = "fonts/") -> str:
    """Generate CSS ``@font-face`` rules for web/HTML renderers."""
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
        for key, fstyle, fweight in faces:
            fname = entry.get(key)
            if not fname:
                continue
            sig = (fname, fstyle, fweight)
            if sig in seen_urls:
                continue
            seen_urls.add(sig)
            ext = Path(fname).suffix.lstrip(".").lower()
            fmt = (
                "opentype"
                if ext == "otf"
                else ("woff2" if ext == "woff2" else ("woff" if ext == "woff" else "truetype"))
            )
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
        for key in ("upright", "bold", "italic", "bold_italic"):
            filename = entry[key]
            if not filename:
                continue
            if not (entry["fonts_dir"] / filename).is_file():
                logger.warning(
                    "[Doxtr Fonts] Font file not found: %s (family '%s', face '%s')",
                    filename,
                    entry["name"],
                    key,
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
