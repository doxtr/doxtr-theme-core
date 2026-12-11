"""Shared image-theming context, WCAG foreground derivation, and native-pair coordination."""

from __future__ import annotations

import importlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from .colors import (
    DOXTR_SEMANTIC_PALETTE,
    DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS,
    _get_luminance,
    adjust_hex_brightness,
    blend_hex,
    ensure_contrast_fg,
    ensure_contrast_fg_multi,
    get_contrast_ratio,
    get_highest_contrast_color,
    hex_dark_invert,
    to_bool,
)
from .orchestrator import resolve_theme_palettes

_DARK_PAGE_LUM_THRESHOLD = 0.35
_OPT_OUT_IMAGE_CLASSES = frozenset(
    {"no-auto-image-adapt", "only-light", "only-dark", "doxtr-img-light", "doxtr-img-dark"}
)
_HTML_FAMILIES = frozenset({"html", "dirhtml", "singlehtml", "readthedocs"})

_NAMED_COLORS_HEX: dict[str, str] = {
    "black": "#000000",
    "white": "#FFFFFF",
    "red": "#FF0000",
    "green": "#008000",
    "blue": "#0000FF",
    "yellow": "#FFFF00",
    "cyan": "#00FFFF",
    "magenta": "#FF00FF",
    "gray": "#808080",
    "grey": "#808080",
    "orange": "#FFA500",
    "purple": "#800080",
}


def normalize_hex_color(value: Any) -> Optional[str]:
    """Return canonical ``#RRGGBB`` for a 3/4/6/8-digit hex string or known color name."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    low = raw.lower()
    if low in _NAMED_COLORS_HEX:
        return _NAMED_COLORS_HEX[low]
    if low.startswith("#"):
        clean = low[1:]
        if len(clean) in (3, 4) and all(c in "0123456789abcdef" for c in clean):
            return ("#" + "".join(c * 2 for c in clean[:3])).upper()
        if len(clean) in (6, 8) and all(c in "0123456789abcdef" for c in clean):
            return ("#" + clean[:6]).upper()
    return None


@dataclass(frozen=True)
class ImageThemeContext:
    """Resolved contrast-checked theme tokens for rendering a single diagram mode."""

    mode: str
    is_dark: bool
    transparent: bool
    reference_bg: str
    wcag_level: float
    theme_mode: str
    text: str
    text_muted: str
    line: str
    grid: str
    surface: str
    surface_alt: str
    border: str
    primary: str
    secondary: str
    accent: str
    info: str
    success: str
    warning: str
    danger: str
    series: tuple[str, ...]
    palette: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        """Serialize tokens into a plain dict compatible with darkmode contexts."""
        return {
            "mode": self.mode,
            "is_dark": self.is_dark,
            "active": self.is_dark,
            "transparent": self.transparent,
            "reference_bg": self.reference_bg,
            "page_color": self.reference_bg,
            "text_color": self.text,
            "wcag_level": self.wcag_level,
            "theme_mode": self.theme_mode,
            "text": self.text,
            "text_muted": self.text_muted,
            "line": self.line,
            "grid": self.grid,
            "surface": self.surface,
            "surface_alt": self.surface_alt,
            "border": self.border,
            "primary": self.primary,
            "secondary": self.secondary,
            "accent": self.accent,
            "info": self.info,
            "success": self.success,
            "warning": self.warning,
            "danger": self.danger,
            "series": list(self.series),
            "palette": dict(self.palette),
        }


def resolve_image_reference_backgrounds(config: Any) -> tuple[str, str]:
    """Return ``(light_reference_bg, dark_reference_bg)`` hex colors for *config*."""
    light_default = "#FFFFFF"
    dark_default = str(DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS.get("page") or "#242424")

    light_pal_page: Optional[str] = None
    dark_pal_page: Optional[str] = None
    try:
        _spec, light_pal, dark_pal, _wcag, _dbg, _scheme = resolve_theme_palettes(config)
        light_pal_page = normalize_hex_color(light_pal.get("page"))
        dark_pal_page = normalize_hex_color(dark_pal.get("page"))
    except Exception:
        light_pal_page = None
        dark_pal_page = None

    raw_ref = getattr(config, "doxtr_image_reference_bg", None)
    raw_ref_dark = getattr(config, "doxtr_image_reference_bg_dark", None)

    explicit_light: Optional[str] = None
    explicit_dark: Optional[str] = normalize_hex_color(raw_ref_dark)
    if isinstance(raw_ref, Mapping):
        explicit_light = normalize_hex_color(raw_ref.get("light"))
        if explicit_dark is None:
            explicit_dark = normalize_hex_color(raw_ref.get("dark"))
    else:
        explicit_light = normalize_hex_color(raw_ref)

    adapt_state = getattr(config, "doxtr_adaptation_state", None)
    adapted_light: Optional[str] = None
    if isinstance(adapt_state, Mapping) and adapt_state.get("active"):
        adapted_light = normalize_hex_color(adapt_state.get("actual_page"))

    light_bg = explicit_light or adapted_light or light_pal_page or light_default
    dark_bg = explicit_dark or dark_pal_page or dark_default
    return light_bg, dark_bg


def _resolve_surface(
    candidate: Optional[str],
    reference_bg: str,
    text_color: str,
    is_dark: bool,
    shift_pct: float,
) -> str:
    norm = normalize_hex_color(candidate)
    if norm:
        same_polarity = (_get_luminance(norm) < _DARK_PAGE_LUM_THRESHOLD) == is_dark
        if same_polarity and get_contrast_ratio(norm, reference_bg) >= 1.04:
            return norm
    fallback = blend_hex(text_color, reference_bg, shift_pct)
    return normalize_hex_color(fallback) or reference_bg


def derive_image_theme_context(
    mode: str,
    reference_bg: str,
    palette: Mapping[str, Any] | None = None,
    *,
    wcag_level: float = 4.5,
    transparent: bool = True,
    theme_mode: str = "respect",
    color_debug: bool = False,
) -> ImageThemeContext:
    """Derive a WCAG-verified :class:`ImageThemeContext` anchored on *reference_bg*."""
    ref_bg = normalize_hex_color(reference_bg) or (
        "#242424" if str(mode).strip().lower() == "dark" else "#FFFFFF"
    )
    norm_mode = str(mode or "").strip().lower()
    if norm_mode not in {"light", "dark"}:
        norm_mode = "dark" if _get_luminance(ref_bg) < _DARK_PAGE_LUM_THRESHOLD else "light"
    is_dark = norm_mode == "dark"

    raw = dict(palette or {})
    base_defaults = (
        {
            **DOXTR_SEMANTIC_PALETTE,
            "page": ref_bg,
            "text": "#F3F4F6",
            "text_muted": "#A3A3A3",
            "primary": "#78B4F0",
            "secondary": "#4DB8D8",
            "accent": "#8EC2FA",
            "info": "#60C8E8",
            "success": "#5EC882",
            "warning": "#F0B068",
            "danger": "#EE7070",
            "surface": "#2D2D2D",
            "surface_alt": "#363636",
            "border": "#5A5A5A",
        }
        if is_dark
        else {
            **DOXTR_SEMANTIC_PALETTE,
            "page": ref_bg,
            "text": "#0F172A",
            "text_muted": "#475569",
            "primary": "#183060",
            "secondary": "#0E7490",
            "accent": "#1E3A8A",
            "info": "#0369A1",
            "success": "#15803D",
            "warning": "#B45309",
            "danger": "#B91C1C",
            "surface": "#F8FAFC",
            "surface_alt": "#EEF2F7",
            "border": "#64748B",
        }
    )

    merged: dict[str, str] = dict(base_defaults)
    for k, v in raw.items():
        if k == "dark":
            continue
        nv = normalize_hex_color(v)
        if nv:
            merged[str(k)] = nv
    merged["page"] = ref_bg

    raw_text = merged["text"]
    surface = _resolve_surface(merged.get("surface"), ref_bg, raw_text, is_dark, 0.08)
    surface_alt = _resolve_surface(merged.get("surface_alt"), ref_bg, raw_text, is_dark, 0.14)

    reading_bgs = (ref_bg, surface, surface_alt)
    text = ensure_contrast_fg_multi(
        merged["text"],
        reading_bgs,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    text_muted = ensure_contrast_fg_multi(
        merged["text_muted"],
        reading_bgs,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )

    non_text_target = max(3.0, min(float(wcag_level), 4.5))
    line = ensure_contrast_fg(
        merged["text_muted"],
        ref_bg,
        wcag_level=float(wcag_level),
        color_debug=color_debug,
    )
    border = ensure_contrast_fg(
        merged.get("border") or merged["text_muted"],
        ref_bg,
        wcag_level=non_text_target,
        color_debug=color_debug,
    )
    grid = blend_hex(text_muted, ref_bg, 0.22)

    semantic_out: dict[str, str] = {
        "page": ref_bg,
        "surface": surface,
        "surface_alt": surface_alt,
        "border": border,
        "text": text,
        "text_muted": text_muted,
    }
    for key in ("primary", "secondary", "accent", "info", "success", "warning", "danger"):
        seed = merged.get(key) or merged["primary"]
        semantic_out[key] = ensure_contrast_fg(
            seed,
            ref_bg,
            wcag_level=float(wcag_level),
            color_debug=color_debug,
        )

    # Derive 8 distinct categorical series colors meeting contrast against reference_bg.
    series_list: list[str] = []
    seen_series: set[str] = set()
    candidates = [
        semantic_out["primary"],
        semantic_out["secondary"],
        semantic_out["accent"],
        semantic_out["success"],
        semantic_out["warning"],
        semantic_out["danger"],
        semantic_out["info"],
        text_muted,
    ]
    for cand in candidates:
        checked = ensure_contrast_fg(
            cand,
            ref_bg,
            wcag_level=max(3.0, float(wcag_level)),
            color_debug=color_debug,
        )
        if checked.upper() not in seen_series:
            seen_series.add(checked.upper())
            series_list.append(checked)

    fallback_seeds = (
        ("#60A5FA", "#34D399", "#FBBF24", "#F87171", "#A78BFA", "#2DD4BF", "#FB923C", "#F472B6")
        if is_dark
        else ("#1D4ED8", "#15803D", "#B45309", "#B91C1C", "#6D28D9", "#0F766E", "#C2410C", "#BE185D")
    )
    for seed in fallback_seeds:
        if len(series_list) >= 8:
            break
        checked = ensure_contrast_fg(
            seed,
            ref_bg,
            wcag_level=max(3.0, float(wcag_level)),
            color_debug=color_debug,
        )
        if checked.upper() not in seen_series:
            seen_series.add(checked.upper())
            series_list.append(checked)

    return ImageThemeContext(
        mode=norm_mode,
        is_dark=is_dark,
        transparent=bool(transparent),
        reference_bg=ref_bg,
        wcag_level=float(wcag_level),
        theme_mode=str(theme_mode or "respect").strip().lower(),
        text=text,
        text_muted=text_muted,
        line=line,
        grid=grid,
        surface=surface,
        surface_alt=surface_alt,
        border=border,
        primary=semantic_out["primary"],
        secondary=semantic_out["secondary"],
        accent=semantic_out["accent"],
        info=semantic_out["info"],
        success=semantic_out["success"],
        warning=semantic_out["warning"],
        danger=semantic_out["danger"],
        series=tuple(series_list),
        palette=semantic_out,
    )


def resolve_image_theme_contexts(config: Any) -> tuple[ImageThemeContext, ImageThemeContext]:
    """Resolve both ``(light_ctx, dark_ctx)`` :class:`ImageThemeContext` instances."""
    light_bg, dark_bg = resolve_image_reference_backgrounds(config)

    try:
        _spec, light_pal, dark_pal, eff_wcag, eff_debug, _scheme = resolve_theme_palettes(config)
    except Exception:
        light_pal = dict(DOXTR_SEMANTIC_PALETTE)
        dark_pal = dict(DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS)
        eff_wcag = float(getattr(config, "doxtr_wcag_level", 4.5) or 4.5)
        eff_debug = bool(getattr(config, "doxtr_wcag_color_debug", False))

    transparent = to_bool(getattr(config, "doxtr_image_transparent", True), default=True)
    raw_theme_mode = str(getattr(config, "doxtr_image_theme_mode", "respect") or "respect").strip().lower()
    theme_mode = raw_theme_mode if raw_theme_mode in {"respect", "force"} else "respect"

    light_ctx = derive_image_theme_context(
        "light",
        light_bg,
        light_pal,
        wcag_level=eff_wcag,
        transparent=transparent,
        theme_mode=theme_mode,
        color_debug=eff_debug,
    )
    dark_ctx = derive_image_theme_context(
        "dark",
        dark_bg,
        dark_pal,
        wcag_level=eff_wcag,
        transparent=transparent,
        theme_mode=theme_mode,
        color_debug=eff_debug,
    )
    return light_ctx, dark_ctx


def resolve_active_image_theme_context(
    config: Any,
    *,
    force_mode: Optional[str] = None,
) -> ImageThemeContext:
    """Return the active light or dark :class:`ImageThemeContext` for *config*."""
    light_ctx, dark_ctx = resolve_image_theme_contexts(config)
    if force_mode is not None:
        return dark_ctx if str(force_mode).strip().lower() == "dark" else light_ctx
    raw_scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    is_dark = raw_scheme == "dark" or to_bool(getattr(config, "doxtr_dark_mode", False), default=False)
    return dark_ctx if is_dark else light_ctx


def adapt_fill_and_text_for_mode(fill_hex: str, ctx: ImageThemeContext) -> tuple[str, str]:
    """Adapt a node fill color for *ctx* and return ``(adapted_fill, contrast_text)``."""
    norm_fill = normalize_hex_color(fill_hex)
    if not norm_fill:
        return fill_hex, ctx.text

    adapted = norm_fill
    if ctx.is_dark:
        if _get_luminance(norm_fill) > _DARK_PAGE_LUM_THRESHOLD:
            adapted = hex_dark_invert(norm_fill) or norm_fill
        if get_contrast_ratio(adapted, ctx.reference_bg) < 1.35:
            direction = 20 if _get_luminance(ctx.reference_bg) < _DARK_PAGE_LUM_THRESHOLD else -20
            adapted = adjust_hex_brightness(adapted, direction) or adapted

    text_on_fill = (
        get_highest_contrast_color(
            ctx.text,
            adapted,
            target="foreground",
            wcag_level=ctx.wcag_level,
        )
        or ctx.text
    )
    return adapted, text_on_fill


def adapt_series_colors(
    colors: Sequence[str],
    ctx: ImageThemeContext,
    *,
    min_contrast: Optional[float] = None,
) -> list[str]:
    """Adapt categorical series colors for *ctx.reference_bg* contrast."""
    target_wcag = ctx.wcag_level if min_contrast is None else float(min_contrast)
    adapted: list[str] = []
    for raw_color in colors:
        hex_val = normalize_hex_color(raw_color)
        if not hex_val:
            try:
                from matplotlib import colors as mpl_colors

                hex_val = normalize_hex_color(mpl_colors.to_hex(str(raw_color)))
            except Exception:
                hex_val = None
        if not hex_val:
            adapted.append(str(raw_color))
            continue

        cand = hex_val
        lum = _get_luminance(cand)
        if ctx.is_dark:
            if lum < 0.14 or lum > 0.78:
                cand = hex_dark_invert(cand) or cand
        else:
            if lum > 0.72:
                cand = adjust_hex_brightness(cand, -35) or cand

        checked = ensure_contrast_fg(cand, ctx.reference_bg, wcag_level=target_wcag)
        adapted.append(checked)
    return adapted


def _theme_uses_layout_core(builder: Any, module_name: str) -> bool:
    """Return False when a real Sphinx builder uses a theme outside *module_name*."""
    theme = getattr(builder, "theme", None)
    get_dirs = getattr(theme, "get_theme_dirs", None)
    if not callable(get_dirs):
        return True
    try:
        raw_dirs = get_dirs()
        if not isinstance(raw_dirs, (list, tuple, set, frozenset)):
            return True
        dirs = {Path(str(d)).resolve() for d in raw_dirs}
    except Exception:
        return True
    try:
        mod = importlib.import_module(module_name)
        theme_dir = getattr(mod, "THEME_DIR", None)
        if theme_dir is None:
            return True
        return Path(str(theme_dir)).resolve() in dirs
    except Exception:
        return True


def should_emit_dual_theme_images(
    builder: Any,
    config: Any,
    *,
    classes: Sequence[str] = (),
) -> bool:
    """True when an ``auto`` HTML or EPUB build should emit paired native light+dark images."""
    cls_set = {str(c) for c in (classes or ())}
    if cls_set & _OPT_OUT_IMAGE_CLASSES:
        return False

    raw_scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    dark_flag = to_bool(getattr(config, "doxtr_dark_mode", False), default=False)
    if raw_scheme != "auto" or dark_flag:
        return False

    bname = str(getattr(builder, "name", "") or "").strip().lower()
    bfmt = str(getattr(builder, "format", "") or "").strip().lower()

    if bname.startswith("epub"):
        if not (
            hasattr(config, "doxtr_epub_dark_images")
            and to_bool(getattr(config, "doxtr_epub_dark_images", True), default=True)
        ):
            return False
        return _theme_uses_layout_core(builder, "doxtr_epub_layout_core")
    if bname in _HTML_FAMILIES or (bfmt == "html" and not bname.startswith("epub")):
        if not (
            hasattr(config, "doxtr_html_dark_images")
            and to_bool(getattr(config, "doxtr_html_dark_images", True), default=True)
        ):
            return False
        return _theme_uses_layout_core(builder, "doxtr_html_layout_core")
    return False


def _ensure_env_set(env: Any, attr: str) -> set[str]:
    existing = getattr(env, attr, None)
    if isinstance(existing, set):
        return existing
    created = set(existing or ())
    setattr(env, attr, created)
    return created


def register_native_image_pair(app: Any, light_filename: str, dark_filename: str) -> None:
    """Register a natively rendered ``(light, dark)`` file pair with HTML & EPUB pipelines."""
    env = getattr(app, "env", None)
    if env is None or not light_filename or not dark_filename:
        return
    light_base = os.path.basename(str(light_filename))
    dark_base = os.path.basename(str(dark_filename))

    pairs = getattr(env, "_doxtr_native_image_pairs", None)
    if not isinstance(pairs, dict):
        pairs = {}
        env._doxtr_native_image_pairs = pairs
    pairs[light_base] = dark_base

    native_files = _ensure_env_set(env, "_doxtr_native_image_files")
    native_files.add(light_base)
    native_files.add(dark_base)

    epub_dark = _ensure_env_set(env, "_doxtr_epub_native_dark_siblings")
    epub_dark.add(dark_base)

    dark_sub = _ensure_env_set(env, "_doxtr_dark_substituted")
    dark_sub.add(dark_base)


def mark_image_native_handled(app: Any, *filenames: str) -> None:
    """Mark natively themed image filename(s) so heuristic post-processors skip them."""
    env = getattr(app, "env", None)
    if env is None:
        return
    for raw_name in filenames:
        if not raw_name:
            continue
        base = os.path.basename(str(raw_name))
        for attr in (
            "_doxtr_native_image_files",
            "_doxtr_image_skip",
            "_doxtr_html_image_skip",
            "_doxtr_epub_image_skip",
        ):
            _ensure_env_set(env, attr).add(base)
        dark_sub = _ensure_env_set(env, "_doxtr_dark_substituted")
        dark_sub.add(base)


def get_native_image_pairs(env: Any) -> dict[str, str]:
    """Return a copy of registered ``{light_basename: dark_basename}`` image pairs."""
    if env is None:
        return {}
    pairs = getattr(env, "_doxtr_native_image_pairs", None)
    return dict(pairs) if isinstance(pairs, dict) else {}


def find_dark_source_sibling(source_path: str | Path | None) -> Optional[Path]:
    """Return a user-authored ``_dark`` or ``-dark`` sibling file for *source_path*, if present."""
    if not source_path:
        return None
    src = Path(source_path)
    stem = src.stem
    ext = src.suffix
    if stem.lower().endswith(("_dark", "-dark")):
        return src if src.is_file() else None
    if stem.lower().endswith(("_light", "-light")):
        base = stem[:-6]
    else:
        base = stem
    for sep in ("_", "-"):
        cand = src.with_name(f"{base}{sep}dark{ext}")
        if cand.is_file():
            return cand
    return None
