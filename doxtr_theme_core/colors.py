"""Universal color mathematics, ``dd:`` expression DSL, WCAG contrast, and CSS tokens."""

from __future__ import annotations

import colorsys
import copy
import logging
import re
from typing import Any, Callable, Dict, Optional, Sequence, Union

logger = logging.getLogger(__name__)

_FALSY_STRINGS = frozenset({"false", "0", "none", "no", ""})
_MIDDLE_GRAY_LUMINANCE = 0.17912
_RE_SAFE_NAME = re.compile(r"[^a-zA-Z]")
_BUILTIN_COLOR_OPERATIONS = frozenset({"lighten", "darken", "contrast"})
_custom_color_operations: dict[str, Callable[[str, str], str]] = {}

DOXTR_SEMANTIC_PALETTE: dict[str, str] = {
    "primary": "#183060",
    "secondary": "#78D8F0",
    "info": "#60D8F0",
    "success": "#66D98E",
    "warning": "#F0A860",
    "danger": "#E05050",
    "page": "#FFFFFF",
}

DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS: dict[str, str] = {
    "page": "#242424",
}

_ADMONITION_SHORTHANDS = frozenset(
    [
        "note",
        "error",
        "caution",
        "hint",
        "tip",
        "important",
        "attention",
        "seealso",
        "admonition",
    ]
)


def register_color_operation(name: str, fn: Callable[[str, str], str]) -> None:
    """Register a custom color operation for ``dd:`` expressions."""
    if not isinstance(name, str) or not name:
        raise ValueError(
            f"register_color_operation: name must be a non-empty string, got {name!r}."
        )
    if name in _BUILTIN_COLOR_OPERATIONS:
        raise ValueError(
            f"register_color_operation: '{name}' conflicts with a built-in operation. "
            f"Built-in operations: {sorted(_BUILTIN_COLOR_OPERATIONS)}"
        )
    if not callable(fn):
        raise TypeError(
            f"register_color_operation: fn must be callable, got {type(fn).__name__}."
        )
    if name in _custom_color_operations:
        logger.warning(
            "[Doxtr Core] Color operation '%s' is already registered. Overwriting.", name
        )
    _custom_color_operations[name] = fn


def to_bool(value: Union[bool, int, str, None], default: bool = True) -> bool:
    """Coerce a config value to bool."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    return str(value).lower() not in _FALSY_STRINGS


def get_safe_filename(name: str) -> str:
    """Create a filesystem-safe stem from a project name."""
    safe = re.sub(r"[^A-Za-z0-9\s]+", "", name).strip().replace(" ", "_")
    return safe.lower() or "document"


def deep_update(d: dict[Any, Any], u: dict[Any, Any]) -> dict[Any, Any]:
    """Recursively merge *u* into *d* in-place and return *d*."""
    for k, v in u.items():
        if isinstance(v, dict) and k in d and isinstance(d[k], dict):
            deep_update(d[k], v)
        else:
            d[k] = v
    return d


def adjust_hex_brightness(hex_color: str, percentage: float) -> Optional[str]:
    """Lighten (positive %) or darken (negative %) a 3/4/6/8-digit hex color."""
    if not hex_color:
        return None
    raw = hex_color.lstrip("#")
    has_alpha = False
    alpha_str = ""
    if len(raw) in (3, 4):
        raw = "".join(c * 2 for c in raw)
    if len(raw) == 8:
        has_alpha = True
        alpha_str = raw[6:8]
        raw = raw[:6]
    if len(raw) != 6:
        logger.warning("[Doxtr Core] Invalid hex color '#%s'.", raw)
        return f"#{raw}{alpha_str}"
    r = int(raw[0:2], 16)
    g = int(raw[2:4], 16)
    b = int(raw[4:6], 16)
    factor = percentage / 100.0
    if factor > 0:
        r = r + (255 - r) * factor
        g = g + (255 - g) * factor
        b = b + (255 - b) * factor
    elif factor < 0:
        r = r * (1 + factor)
        g = g * (1 + factor)
        b = b * (1 + factor)
    r_i = max(0, min(255, int(round(r))))
    g_i = max(0, min(255, int(round(g))))
    b_i = max(0, min(255, int(round(b))))
    if has_alpha:
        return f"#{r_i:02X}{g_i:02X}{b_i:02X}{alpha_str}"
    return f"#{r_i:02X}{g_i:02X}{b_i:02X}"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    clean = hex_color.lstrip("#")
    if len(clean) == 8:
        clean = clean[:6]
    elif len(clean) == 4:
        clean = "".join(c * 2 for c in clean[:3])
    elif len(clean) == 3:
        clean = "".join(c * 2 for c in clean)
    if len(clean) != 6:
        return 0, 0, 0
    return int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)


hex_to_rgb = _hex_to_rgb


def hex_to_rgb_floats(hex_color: str) -> tuple[float, float, float]:
    """Convert a hex color to ``(r, g, b)`` floats in ``[0.0, 1.0]``."""
    if not hex_color or not isinstance(hex_color, str):
        return (0.0, 0.0, 0.0)
    r, g, b = _hex_to_rgb(hex_color)
    return (r / 255.0, g / 255.0, b / 255.0)


def _get_luminance_from_floats(r: float, g: float, b: float) -> float:
    linear = [
        x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (r, g, b)
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _get_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    return _get_luminance_from_floats(r / 255.0, g / 255.0, b / 255.0)


def _get_contrast_ratio(lum1: float, lum2: float) -> float:
    l1 = max(lum1, lum2)
    l2 = min(lum1, lum2)
    return (l1 + 0.05) / (l2 + 0.05)


def get_contrast_ratio(color1: str, color2: str) -> float:
    """Public WCAG relative contrast ratio between two hex colors."""
    return _get_contrast_ratio(_get_luminance(color1), _get_luminance(color2))


def get_highest_contrast_color(
    foreground_color: str,
    background_color: str,
    target: str = "foreground",
    adjust_percent: float = 0.0,
    wcag_level: float = 4.5,
    color_debug: bool = False,
) -> Optional[str]:
    """Adjust *foreground* or *background* until WCAG contrast meets *wcag_level*."""
    if not foreground_color or not background_color:
        return None
    if target == "foreground":
        target_color = foreground_color
        fixed_color = background_color
    else:
        target_color = background_color
        fixed_color = foreground_color
    lum_fixed = _get_luminance(fixed_color)
    lum_target = _get_luminance(target_color)
    candidate = target_color
    if _get_contrast_ratio(lum_fixed, lum_target) < wcag_level:
        direction = -1 if lum_fixed > _MIDDLE_GRAY_LUMINANCE else 1
        for i in range(1, 101):
            test_color = adjust_hex_brightness(target_color, i * direction)
            if test_color and _get_contrast_ratio(lum_fixed, _get_luminance(test_color)) >= wcag_level:
                candidate = test_color
                break
        else:
            clean = target_color.lstrip("#")
            base = "#000000" if direction == -1 else "#FFFFFF"
            if len(clean) == 8:
                candidate = base + clean[6:8]
            elif len(clean) == 4:
                candidate = base + (clean[3] * 2)
            else:
                candidate = base
        if color_debug:
            actual_ratio = _get_contrast_ratio(lum_fixed, lum_target)
            logger.warning(
                "[Doxtr WCAG] Contrast %.2f:1 < %s:1. Adjusted %s '%s' -> '%s'.",
                actual_ratio,
                wcag_level,
                target,
                target_color,
                candidate,
            )
    if adjust_percent != 0.0:
        return adjust_hex_brightness(candidate, adjust_percent)
    return candidate


def blend_hex(color_a: str, color_b: str, weight_a: float) -> str:
    """Linearly blend two hex colors in sRGB space and return ``#RRGGBB``."""
    w = max(0.0, min(1.0, float(weight_a)))
    ra, ga, ba = _hex_to_rgb(color_a)
    rb, gb, bb = _hex_to_rgb(color_b)
    r = max(0, min(255, round(ra * w + rb * (1.0 - w))))
    g = max(0, min(255, round(ga * w + gb * (1.0 - w))))
    b = max(0, min(255, round(ba * w + bb * (1.0 - w))))
    return f"#{r:02X}{g:02X}{b:02X}"


def compute_tinted_surface(
    accent_color: str,
    page_bg: str,
    foregrounds: Sequence[str],
    *,
    mix_ratio: float = 0.16,
    wcag_level: float = 4.5,
) -> str:
    """Blend *accent_color* into *page_bg* while preserving WCAG contrast.

    Returns the highest-saturation blend up to *mix_ratio* such that every
    hex color in *foregrounds* meets at least *wcag_level* contrast against it.
    """
    valid_fgs = [
        fg for fg in foregrounds if isinstance(fg, str) and fg.startswith("#")
    ]
    if (
        not valid_fgs
        or not isinstance(accent_color, str)
        or not accent_color.startswith("#")
        or not isinstance(page_bg, str)
        or not page_bg.startswith("#")
    ):
        return page_bg

    steps = max(0, int(round(mix_ratio * 100)))
    best_cand = page_bg
    best_min = min(get_contrast_ratio(fg, page_bg) for fg in valid_fgs)
    for i in range(steps + 1):
        w = max(0.0, round(mix_ratio - i * 0.01, 4))
        cand = blend_hex(accent_color, page_bg, w)
        min_cr = min(get_contrast_ratio(fg, cand) for fg in valid_fgs)
        if min_cr >= wcag_level:
            return cand
        if min_cr > best_min:
            best_cand = cand
            best_min = min_cr
    return best_cand


def hex_to_cmyk_string(hex_color: str) -> Optional[str]:
    """Convert a hex color to a CMYK string for legacy LaTeX callers."""
    if not hex_color:
        return None
    clean = hex_color.lstrip("#")
    if len(clean) == 8:
        clean = clean[:6]
    elif len(clean) == 4:
        clean = "".join(c * 2 for c in clean[:3])
    elif len(clean) == 3:
        clean = "".join(c * 2 for c in clean)
    if len(clean) != 6:
        logger.warning("[Doxtr Core] Invalid hex color '#%s'. Falling back to black.", clean)
        return "0, 0, 0, 1"
    try:
        r = int(clean[0:2], 16) / 255.0
        g = int(clean[2:4], 16) / 255.0
        b = int(clean[4:6], 16) / 255.0
    except ValueError:
        return "0, 0, 0, 1"
    k = 1.0 - max(r, g, b)
    if k == 1.0:
        return "0, 0, 0, 1"
    c = (1.0 - r - k) / (1.0 - k)
    m = (1.0 - g - k) / (1.0 - k)
    y = (1.0 - b - k) / (1.0 - k)
    return f"{c:.3f}, {m:.3f}, {y:.3f}, {k:.3f}"


def hex_dark_invert(hex_color: str) -> Optional[str]:
    """Soft-invert a hex color (``invert(0.86) hue-rotate(180deg)``)."""
    if not hex_color:
        return None
    clean = hex_color.lstrip("#")
    alpha = ""
    if len(clean) in (3, 4):
        clean = "".join(c * 2 for c in clean)
    if len(clean) == 8:
        alpha = clean[6:8]
        clean = clean[:6]
    if len(clean) != 6:
        return hex_color
    try:
        r = int(clean[0:2], 16)
        g = int(clean[2:4], 16)
        b = int(clean[4:6], 16)
    except ValueError:
        return hex_color
    ri = 219.3 - 0.72 * r
    gi = 219.3 - 0.72 * g
    bi = 219.3 - 0.72 * b

    def _clamp(x: float) -> int:
        return max(0, min(255, round(x)))

    r_out = _clamp(-0.574 * ri + 1.430 * gi + 0.144 * bi)
    g_out = _clamp(0.426 * ri + 0.430 * gi + 0.144 * bi)
    b_out = _clamp(0.426 * ri + 1.430 * gi - 0.856 * bi)
    result = f"#{r_out:02X}{g_out:02X}{b_out:02X}"
    return result + alpha if alpha else result


def _extract_alpha(hex_color: str) -> str:
    clean = hex_color.lstrip("#")
    if len(clean) == 4:
        return clean[3] * 2
    if len(clean) == 8:
        return clean[6:8]
    return ""


def _compute_adaptation_compression(designed_lum: float, actual_lum: float) -> tuple[float, float]:
    orig_dark = designed_lum
    orig_light = 1.0 - designed_lum
    new_dark = actual_lum
    new_light = 1.0 - actual_lum
    compress_dark = min(1.0, new_dark / orig_dark) if orig_dark > 0.001 else 1.0
    compress_light = min(1.0, new_light / orig_light) if orig_light > 0.001 else 1.0
    return compress_dark, compress_light


def _shift_to_target_luminance(hex_color: str, target_lum: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    h, _l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    lo, hi = 0.0, 1.0
    for _ in range(20):
        mid = (lo + hi) / 2
        rt, gt, bt = colorsys.hls_to_rgb(h, mid, s)
        if _get_luminance_from_floats(rt, gt, bt) < target_lum:
            lo = mid
        else:
            hi = mid
    final_l = (lo + hi) / 2
    rf, gf, bf = colorsys.hls_to_rgb(h, final_l, s)
    ro = max(0, min(255, round(rf * 255)))
    go = max(0, min(255, round(gf * 255)))
    bo = max(0, min(255, round(bf * 255)))
    alpha = _extract_alpha(hex_color)
    result = f"#{ro:02X}{go:02X}{bo:02X}"
    return result + alpha if alpha else result


def adapt_color_to_page(
    hex_color: str,
    designed_page: str,
    actual_page: str,
    compress_dark: float,
    compress_light: float,
) -> str:
    """Shift a hex color's luminance proportionally for an adapted page background."""
    if not hex_color or not isinstance(hex_color, str) or not hex_color.startswith("#"):
        return hex_color
    if not designed_page or not isinstance(designed_page, str) or not designed_page.startswith("#"):
        return hex_color
    if not actual_page or not isinstance(actual_page, str) or not actual_page.startswith("#"):
        return hex_color
    try:
        lum_color = _get_luminance(hex_color)
        lum_designed = _get_luminance(designed_page)
        lum_actual = _get_luminance(actual_page)
        if abs(lum_color - lum_designed) < 0.001:
            alpha = _extract_alpha(hex_color)
            return actual_page + alpha if alpha else actual_page
        distance = lum_color - lum_designed
        adapted = distance * compress_dark if distance < 0 else distance * compress_light
        target_lum = max(0.0, min(1.0, lum_actual + adapted))
        return _shift_to_target_luminance(hex_color, target_lum)
    except (ValueError, TypeError):
        return hex_color


def _adapt_colors_in_dict(
    d: dict[Any, Any],
    designed_page: str,
    actual_page: str,
    compress_dark: float,
    compress_light: float,
) -> dict[Any, Any]:
    result: dict[Any, Any] = {}
    for k, v in d.items():
        if isinstance(v, dict):
            result[k] = _adapt_colors_in_dict(
                v, designed_page, actual_page, compress_dark, compress_light
            )
        elif isinstance(v, str) and v.startswith("#") and not v.startswith("##"):
            result[k] = adapt_color_to_page(
                v, designed_page, actual_page, compress_dark, compress_light
            )
        else:
            result[k] = v
    return result


def _normalize_hex_with_alpha(hex_color: str) -> str:
    clean = hex_color.lstrip("#")
    if len(clean) in (3, 4):
        clean = "".join(c * 2 for c in clean)
    return f"#{clean}"


def _split_hex_opacity(color_str: Optional[str]) -> tuple[Optional[str], str]:
    """Split a hex color into ``(base_color, opacity)``."""
    if not color_str:
        return (color_str, "1.0")
    clean_hex = color_str.lstrip("#")
    if len(clean_hex) == 8:
        try:
            opacity = str(round(int(clean_hex[6:8], 16) / 255.0, 2))
        except ValueError:
            return (color_str, "1.0")
        return (f"#{clean_hex[:6]}", opacity)
    if len(clean_hex) == 4:
        try:
            opacity = str(round(int(clean_hex[3] * 2, 16) / 255.0, 2))
        except ValueError:
            return (color_str, "1.0")
        return (f"#{clean_hex[:3]}", opacity)
    return (color_str, "1.0")


def resolve_color(
    value: str,
    palette: dict[str, Any],
    page_bg: str,
    current_section: str,
    current_dict: dict[str, Any],
    theme_defaults: dict[str, Any],
    core_config: dict[str, Any],
    user_config: dict[str, Any],
    resolve_stack: Optional[list[tuple[str, str]]] = None,
    root_config: Optional[dict[str, Any]] = None,
    wcag_level: float = 4.5,
    wcag_color_debug: bool = False,
) -> str:
    """Resolve a hex color or ``dd:`` color expression to a static hex color."""
    if resolve_stack is None:
        resolve_stack = []

    def _error(msg: str) -> str:
        logger.warning("[Doxtr Core] %s", msg)
        return "#ff0000"

    def _resolve_palette_key(key: str) -> str:
        if key in palette:
            return str(palette[key])
        return _error(f"Semantic palette key '{key}' not found. Using error color #ff0000.")

    def _apply_operation(color: str, op: str, op_arg: Optional[str] = None) -> str:
        if op == "lighten":
            try:
                pct = float(op_arg) if op_arg is not None else 0.0
                return adjust_hex_brightness(color, pct) or "#ff0000"
            except (ValueError, TypeError):
                return _error(f"Invalid lighten argument '{op_arg}'.")
        if op == "darken":
            try:
                pct = float(op_arg) if op_arg is not None else 0.0
                return adjust_hex_brightness(color, -pct) or "#ff0000"
            except (ValueError, TypeError):
                return _error(f"Invalid darken argument '{op_arg}'.")
        if op == "contrast":
            if op_arg is None:
                return _error("'contrast' operation requires a palette key suffix.")
            parts = op_arg.split(":")
            contrast_target = parts[0]
            contrast_key = parts[1] if len(parts) > 1 else None
            wcag_override = parts[2] if len(parts) > 2 else None
            effective_wcag = wcag_level
            if wcag_override:
                low = wcag_override.lower()
                if low == "aaa":
                    effective_wcag = 7.0
                elif low == "aa":
                    effective_wcag = 4.5
                else:
                    try:
                        effective_wcag = float(wcag_override)
                    except (ValueError, TypeError):
                        return _error(f"Invalid WCAG override '{wcag_override}'.")
            if contrast_target == "fg":
                desired_fg = _resolve_palette_key(contrast_key) if contrast_key else color
                desired_bg = color
            elif contrast_target == "bg":
                desired_bg = _resolve_palette_key(contrast_key) if contrast_key else color
                desired_fg = color
            else:
                return _error(f"Unknown contrast target '{contrast_target}'. Use 'fg' or 'bg'.")
            clean_color = color.lstrip("#")
            alpha = clean_color[6:8] if len(clean_color) == 8 else ""
            result = get_highest_contrast_color(
                desired_fg,
                desired_bg,
                target="foreground" if contrast_target == "fg" else "background",
                wcag_level=effective_wcag,
                color_debug=wcag_color_debug,
            )
            if result is None:
                return _error(f"Contrast calculation failed for '{value}'.")
            return f"{result[:7]}{alpha}" if alpha else result
        if op in _custom_color_operations:
            try:
                return _custom_color_operations[op](color, op_arg or "")
            except Exception as exc:
                return _error(f"Custom operation '{op}' failed: {exc}")
        return _error(f"Unknown operation '{op}'.")

    clean = value.lstrip("#")
    if len(clean) in (3, 4, 6, 8) and all(c in "0123456789ABCDEFabcdef" for c in clean):
        return _normalize_hex_with_alpha(value)

    if not value.startswith("dd:"):
        return _error(f"Invalid color value '{value}'. Use hex or 'dd:' expression.")

    expr = value[3:]
    if expr.startswith("#"):
        i = 1
        while i <= len(expr) and i <= 8:
            if i < len(expr) and expr[i] not in "0123456789ABCDEFabcdef":
                break
            i += 1
        hex_part = expr[1:i]
        remaining = expr[i:]
        if hex_part and len(hex_part) in (3, 4, 6, 8):
            base_color = f"#{hex_part}"
            if remaining.startswith(":"):
                op_parts = remaining[1:].split(":")
                op = op_parts[0] if op_parts else ""
                op_arg = ":".join(op_parts[1:]) if len(op_parts) > 1 else None
                return _apply_operation(base_color, op, op_arg)
            return _normalize_hex_with_alpha(base_color)

    if expr == "page":
        return page_bg

    if ":" not in expr:
        if expr in palette:
            return str(palette[expr])
        return _error(f"Semantic palette key '{expr}' not found. Using #ff0000.")

    first_part, rest_expr = expr.split(":", 1)
    if first_part == "page":
        if rest_expr:
            op_parts = rest_expr.split(":", 1)
            return _apply_operation(page_bg, op_parts[0], op_parts[1] if len(op_parts) > 1 else None)
        return page_bg

    if first_part in _ADMONITION_SHORTHANDS:
        if rest_expr:
            key_parts = rest_expr.split(":", 1)
            key = key_parts[0]
            op_str = key_parts[1] if len(key_parts) > 1 else None
            adm_root = root_config or current_dict
            adm_cfg = adm_root.get("admonitions", {})
            if first_part not in adm_cfg:
                return _error(f"Admonition type '{first_part}' not found.")
            val = adm_cfg[first_part].get(key) if isinstance(adm_cfg[first_part], dict) else None
            if val is None:
                return _error(f"Key '{key}' not found in 'admonitions[{first_part}]'.")
            if isinstance(val, str) and val.startswith("dd:"):
                stack_key = (current_section, f"admonitions.{first_part}.{key}")
                if stack_key in resolve_stack:
                    return _error(f"Circular dependency detected: '{value}'.")
                resolve_stack.append(stack_key)
                try:
                    val = resolve_color(
                        val,
                        palette,
                        page_bg,
                        current_section,
                        current_dict,
                        theme_defaults,
                        core_config,
                        user_config,
                        resolve_stack,
                        root_config,
                        wcag_level=wcag_level,
                        wcag_color_debug=wcag_color_debug,
                    )
                finally:
                    resolve_stack.pop()
            if op_str:
                op_parts = op_str.split(":", 1)
                val = _apply_operation(val, op_parts[0], op_parts[1] if len(op_parts) > 1 else None)
            return str(val)
        return str(palette.get(first_part, _error(f"Palette key '{first_part}' not found.")))

    if first_part in palette:
        base_color = str(palette[first_part])
        if rest_expr:
            op_parts = rest_expr.split(":", 1)
            return _apply_operation(
                base_color, op_parts[0], op_parts[1] if len(op_parts) > 1 else None
            )
        return base_color

    ref, rest = expr.split(":", 1)
    if "." in ref:
        path_parts = ref.split(".")
        keys = path_parts[1:]
        scope = None
        if keys and keys[-1].startswith("[") and keys[-1].endswith("]"):
            scope = keys[-1][1:-1]
            keys = keys[:-1]
        full_path = ".".join(path_parts)
        if scope == "theme":
            if current_section not in theme_defaults:
                return _error(
                    f"Cross-layer dependency: '{full_path}' in '{current_section}.{keys[-1] if keys else ''}' "
                    "references a layer above the current one. Core configs must not depend on theme configs."
                )
            cfg: Any = theme_defaults.get(current_section, {})
        elif scope == "core":
            if current_section not in core_config:
                return _error(
                    f"Cross-layer dependency: '{full_path}' in '{current_section}.{keys[-1] if keys else ''}' "
                    "references a layer above the current one. Core configs must not depend on theme configs."
                )
            cfg = core_config.get(current_section, {})
        elif scope == "user":
            if current_section in ("core", "theme"):
                return _error(
                    f"Cross-layer dependency: '{full_path}' in '{current_section}.{keys[-1] if keys else ''}' "
                    "references a layer above the current one. Theme configs must not depend on user configs."
                )
            cfg = user_config.get(current_section, {})
        else:
            cfg = current_dict
        for key in keys:
            if isinstance(cfg, dict) and key in cfg:
                cfg = cfg[key]
            else:
                return _error(f"Key '{key}' not found in '{full_path}'.")
        return cfg  # type: ignore[no-any-return]

    def _resolve_scope(cfg: dict[str, Any], scope_ref: str, rest_str: str, value_str: str) -> str:
        parts = rest_str.split(":", 1)
        key = parts[0]
        op_str = parts[1] if len(parts) > 1 else None
        if key not in cfg:
            return _error(f"Key '{key}' not found in '{scope_ref}'.")
        val = cfg[key]
        if isinstance(val, str) and val.startswith("dd:"):
            stack_key = (current_section, key)
            if stack_key in resolve_stack:
                return _error(f"Circular dependency detected: '{value_str}'.")
            resolve_stack.append(stack_key)
            try:
                val = resolve_color(
                    val,
                    palette,
                    page_bg,
                    current_section,
                    current_dict,
                    theme_defaults,
                    core_config,
                    user_config,
                    resolve_stack,
                    root_config,
                    wcag_level=wcag_level,
                    wcag_color_debug=wcag_color_debug,
                )
            finally:
                resolve_stack.pop()
        if op_str:
            op_parts = op_str.split(":", 1)
            val = _apply_operation(val, op_parts[0], op_parts[1] if len(op_parts) > 1 else None)
        return str(val)

    if ref == "this":
        return _resolve_scope(current_dict, current_section, rest, value)
    if ref == "theme":
        if current_section not in theme_defaults:
            return _error(f"Cross-layer dependency: 'theme' in '{current_section}.{rest}'.")
        return _resolve_scope(
            theme_defaults.get(current_section, {}), f"theme.{current_section}", rest, value
        )
    if ref == "core":
        if current_section not in core_config:
            return _error(f"Cross-layer dependency: 'core' in '{current_section}.{rest}'.")
        return _resolve_scope(
            core_config.get(current_section, {}), f"core.{current_section}", rest, value
        )
    if ref == "user":
        if current_section in ("core", "theme"):
            return _error(f"Cross-layer dependency: 'user' in '{current_section}.{rest}'.")
        return _resolve_scope(
            user_config.get(current_section, {}), f"user.{current_section}", rest, value
        )
    return _error(f"Invalid color expression '{value}'.")


def resolve_all_colors(
    config_dict: dict[str, Any],
    palette: dict[str, Any],
    page_bg: str,
    section_name: str,
    theme_defaults: dict[str, Any],
    core_config: dict[str, Any],
    user_config: dict[str, Any],
    resolve_stack: Optional[list[tuple[str, str]]] = None,
    root_config: Optional[dict[str, Any]] = None,
    wcag_level: float = 4.5,
    wcag_color_debug: bool = False,
) -> None:
    """Recursively resolve all ``dd:`` expressions inside *config_dict* in-place."""
    if resolve_stack is None:
        resolve_stack = []
    if root_config is None:
        root_config = config_dict
    for key, value in list(config_dict.items()):
        if isinstance(value, str) and value.startswith("dd:"):
            stack_key = (section_name, key)
            if stack_key in resolve_stack:
                logger.warning("[Doxtr Core] Circular dependency in '%s.%s'.", section_name, key)
                config_dict[key] = "#ff0000"
                continue
            resolve_stack.append(stack_key)
            try:
                resolved = resolve_color(
                    value,
                    palette,
                    page_bg,
                    section_name,
                    config_dict,
                    theme_defaults,
                    core_config,
                    user_config,
                    resolve_stack,
                    root_config,
                    wcag_level=wcag_level,
                    wcag_color_debug=wcag_color_debug,
                )
            finally:
                resolve_stack.pop()
            config_dict[key] = resolved
        elif isinstance(value, dict):
            resolve_all_colors(
                value,
                palette,
                page_bg,
                f"{section_name}.{key}",
                theme_defaults,
                core_config,
                user_config,
                resolve_stack,
                root_config,
                wcag_level=wcag_level,
                wcag_color_debug=wcag_color_debug,
            )


def compute_dark_palette(
    light_palette: dict[str, str],
    dark_overrides: Optional[dict[str, str]] = None,
    strategy: str = "auto",
) -> dict[str, str]:
    """Compute a complete dark semantic palette from a light palette + optional overrides."""
    overrides = dict(dark_overrides or {})
    dark_page = overrides.get("page") or DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS["page"]
    eff_strategy = strategy
    if strategy == "auto":
        eff_strategy = "invert" if _get_luminance(dark_page) < 0.35 else "passthrough"
    if eff_strategy == "passthrough":
        base = {**light_palette, "page": dark_page}
    else:
        base = {}
        for k, v in light_palette.items():
            if k == "page":
                continue
            base[k] = (hex_dark_invert(v) or v) if isinstance(v, str) and v.startswith("#") else v
        base["page"] = DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS["page"]
    return deep_update(copy.deepcopy(base), copy.deepcopy(overrides))


_CSS_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}", re.DOTALL)
_CSS_BG_RE = re.compile(
    r"(?:^|;|\s)background(?:-color)?\s*:\s*(#[0-9A-Fa-f]{6}|#[0-9A-Fa-f]{3})\b",
    re.IGNORECASE,
)
_CSS_FG_RE = re.compile(
    r"(?<![-\w])(color\s*:\s*)(#[0-9A-Fa-f]{6}|#[0-9A-Fa-f]{3})\b",
    re.IGNORECASE,
)
_CSS_HIGHLIGHT_BG_RE = re.compile(
    r"(?<![-\w])(background(?:-color)?\s*:\s*)[^;]+",
    re.IGNORECASE,
)
_TEX_FCOLORBOX_BG_RE = re.compile(
    r"\\fcolorbox\[rgb\]\{[^}]+\}\{([0-9.]+),([0-9.]+),([0-9.]+)\}"
)
_TEX_COLORBOX_BG_RE = re.compile(
    r"\\colorbox\[rgb\]\{([0-9.]+),([0-9.]+),([0-9.]+)\}"
)
_TEX_TEXTCOLOR_RE = re.compile(
    r"(\\textcolor\[rgb\]\{)([0-9.]+),([0-9.]+),([0-9.]+)(\})"
)


def _rgb_floats_to_hex(r_s: str, g_s: str, b_s: str) -> str:
    r = max(0, min(255, int(round(float(r_s) * 255))))
    g = max(0, min(255, int(round(float(g_s) * 255))))
    b = max(0, min(255, int(round(float(b_s) * 255))))
    return f"#{r:02X}{g:02X}{b:02X}"


def ensure_palette_wcag(
    palette: dict[str, Any],
    *,
    wcag_level: float = 4.5,
    background_keys: tuple[str, ...] = ("page", "surface"),
    foreground_keys: tuple[str, ...] = (
        "primary",
        "secondary",
        "info",
        "success",
        "warning",
        "danger",
        "accent",
        "link",
        "text",
        "text_muted",
    ),
    color_debug: bool = False,
) -> dict[str, Any]:
    """Return a copy of *palette* with foreground colors meeting WCAG contrast."""
    resolved = dict(palette)
    backgrounds = [
        str(resolved[bk])
        for bk in background_keys
        if isinstance(resolved.get(bk), str) and str(resolved[bk]).startswith("#")
    ]
    if not backgrounds:
        return resolved
    for fk in foreground_keys:
        val = resolved.get(fk)
        if not isinstance(val, str) or not val.startswith("#"):
            continue
        candidate = val
        for _ in range(2):
            for bg in backgrounds:
                candidate = (
                    get_highest_contrast_color(
                        candidate,
                        bg,
                        target="foreground",
                        wcag_level=wcag_level,
                        color_debug=color_debug,
                    )
                    or candidate
                )
        resolved[fk] = candidate
    return resolved


def enforce_pygments_css_wcag(
    css_text: str,
    background_color: str,
    *,
    wcag_level: float = 4.5,
    color_debug: bool = False,
) -> str:
    """Enforce WCAG contrast across Pygments CSS rules against *background_color*."""
    if not css_text:
        return css_text

    def _rewrite_rule(match: re.Match[str]) -> str:
        selector = match.group(1)
        body = match.group(2)
        if selector.strip() == ".highlight":
            new_body = _CSS_HIGHLIGHT_BG_RE.sub(
                r"\1var(--dd-code-bg, var(--dd-surface))", body, count=1
            )
            if not _CSS_HIGHLIGHT_BG_RE.search(body):
                new_body = " background: var(--dd-code-bg, var(--dd-surface));" + new_body
            if _CSS_FG_RE.search(new_body):
                new_body = _CSS_FG_RE.sub(
                    r"\1var(--dd-code-fg, var(--dd-text))", new_body, count=1
                )
            else:
                sep = "" if new_body.rstrip().endswith(";") else ";"
                new_body = f"{new_body.rstrip()}{sep} color: var(--dd-code-fg, var(--dd-text)); "
            return f"{selector}{{{new_body}}}"

        bg_match = _CSS_BG_RE.search(body)
        effective_bg = bg_match.group(1) if bg_match else background_color

        def _replace_fg(fg_match: re.Match[str]) -> str:
            prefix, fg_hex = fg_match.group(1), fg_match.group(2)
            adjusted = (
                get_highest_contrast_color(
                    fg_hex,
                    effective_bg,
                    target="foreground",
                    wcag_level=wcag_level,
                    color_debug=color_debug,
                )
                or fg_hex
            )
            return f"{prefix}{adjusted}"

        return f"{selector}{{{_CSS_FG_RE.sub(_replace_fg, body)}}}"

    return _CSS_RULE_RE.sub(_rewrite_rule, css_text)


def enforce_pygments_latex_wcag(
    sty_text: str,
    background_color: str,
    *,
    wcag_level: float = 4.5,
    color_debug: bool = False,
) -> str:
    """Enforce WCAG contrast across ``sphinxhighlight.sty`` tokens against *background_color*."""
    if not sty_text:
        return sty_text
    out_lines: list[str] = []
    for line in sty_text.splitlines(keepends=True):
        if r"\textcolor[rgb]" not in line:
            out_lines.append(line)
            continue
        fbox_m = _TEX_FCOLORBOX_BG_RE.search(line)
        cbox_m = None if fbox_m else _TEX_COLORBOX_BG_RE.search(line)
        if fbox_m:
            effective_bg = _rgb_floats_to_hex(*fbox_m.groups())
        elif cbox_m:
            effective_bg = _rgb_floats_to_hex(*cbox_m.groups())
        else:
            effective_bg = background_color

        def _replace_tex_fg(m: re.Match[str]) -> str:
            fg_hex = _rgb_floats_to_hex(m.group(2), m.group(3), m.group(4))
            adjusted = (
                get_highest_contrast_color(
                    fg_hex,
                    effective_bg,
                    target="foreground",
                    wcag_level=wcag_level,
                    color_debug=color_debug,
                )
                or fg_hex
            )
            nr, ng, nb = hex_to_rgb_floats(adjusted)
            return f"{m.group(1)}{nr:.3f},{ng:.3f},{nb:.3f}{m.group(5)}"

        out_lines.append(_TEX_TEXTCOLOR_RE.sub(_replace_tex_fg, line))
    return "".join(out_lines)


def _ensure_contrast_text(
    bg: str,
    candidate: Optional[str],
    fallback_dark: bool,
    *,
    wcag_level: float = 4.5,
    color_debug: bool = False,
) -> str:
    default_fg = "#F3F4F6" if fallback_dark else "#111827"
    fg = candidate or default_fg
    return (
        get_highest_contrast_color(
            fg, bg, target="foreground", wcag_level=wcag_level, color_debug=color_debug
        )
        or default_fg
    )


_STANDARD_CSS_PALETTE_KEYS: frozenset[str] = frozenset(
    {
        "primary",
        "on_primary",
        "secondary",
        "info",
        "success",
        "warning",
        "danger",
        "tint_success",
        "tint_danger",
        "tint_warning",
        "tint_info",
        "page",
        "surface",
        "surface_alt",
        "border",
        "text",
        "text_muted",
        "accent",
        "link",
        "code_bg",
        "code_fg",
        "dark",
    }
)


def _format_css_font_stack(family_or_stack: str, fallback_stack: str) -> str:
    val = family_or_stack.strip()
    if "," in val or "'" in val or '"' in val:
        return val
    return f"'{val}', {fallback_stack}"


def generate_css_tokens(
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    css_body_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_heading_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_mono_stack: str = "ui-monospace, 'Cascadia Mono', 'SFMono-Regular', monospace",
    heading_fonts: dict[str, str] | None = None,
    font_faces_css: str = "",
    wcag_level: float = 4.5,
    wcag_color_debug: bool = False,
) -> str:
    """Generate CSS custom properties using ``light-dark()`` + fallback media queries.

    Enforces WCAG contrast across light/dark semantic foreground tokens and
    code-block tokens against both page and surface backgrounds. Uses
    ``color-mix(in oklab, ...)`` (never ``in oklch`` with neutrals per
    modern-web-guidance) and maps explicit ``<meta name="color-scheme">`` toggles.
    """
    lp_raw: dict[str, Any] = {
        "primary": "#183060",
        "secondary": "#78D8F0",
        "info": "#60D8F0",
        "success": "#66D98E",
        "warning": "#F0A860",
        "danger": "#E05050",
        "page": "#FFFFFF",
        "surface": "#F8FAFC",
        "surface_alt": "#EEF2F7",
        "border": "#CBD5E1",
        "text": "#111827",
        "text_muted": "#475569",
    }
    dp_raw: dict[str, Any] = {
        "primary": "#78B4F0",
        "secondary": "#4DB8D8",
        "info": "#60C8E8",
        "success": "#5EC882",
        "warning": "#F0B068",
        "danger": "#EE7070",
        "page": "#242424",
        "surface": "#2D2D2D",
        "surface_alt": "#363636",
        "border": "#454545",
        "text": "#F3F4F6",
        "text_muted": "#A3A3A3",
    }
    for k, v in dict(light_palette).items():
        if v is not None:
            lp_raw[k] = v
    for k, v in dict(dark_palette).items():
        if v is not None:
            dp_raw[k] = v
    lp_raw.setdefault("accent", lp_raw["primary"])
    dp_raw.setdefault("accent", dp_raw["primary"])

    lp = ensure_palette_wcag(lp_raw, wcag_level=wcag_level, color_debug=wcag_color_debug)
    dp = ensure_palette_wcag(dp_raw, wcag_level=wcag_level, color_debug=wcag_color_debug)

    l_bg = str(lp.get("page", "#FFFFFF"))
    d_bg = str(dp.get("page", "#242424"))
    l_code_bg = str(lp.get("code_bg") or lp.get("surface", "#F8FAFC"))
    d_code_bg = str(dp.get("code_bg") or dp.get("surface", "#2D2D2D"))
    l_txt = _ensure_contrast_text(
        l_bg, lp.get("text"), fallback_dark=False, wcag_level=wcag_level, color_debug=wcag_color_debug
    )
    d_txt = _ensure_contrast_text(
        d_bg, dp.get("text"), fallback_dark=True, wcag_level=wcag_level, color_debug=wcag_color_debug
    )
    l_code_fg = _ensure_contrast_text(
        l_code_bg,
        lp.get("code_fg") or l_txt,
        fallback_dark=False,
        wcag_level=wcag_level,
        color_debug=wcag_color_debug,
    )
    d_code_fg = _ensure_contrast_text(
        d_code_bg,
        dp.get("code_fg") or d_txt,
        fallback_dark=True,
        wcag_level=wcag_level,
        color_debug=wcag_color_debug,
    )
    l_link = str(lp.get("link") or lp["primary"])
    d_link = str(dp.get("link") or dp["primary"])
    l_on_primary = (
        get_highest_contrast_color(
            l_bg,
            str(lp["primary"]),
            target="foreground",
            wcag_level=wcag_level,
            color_debug=wcag_color_debug,
        )
        or l_bg
    )
    d_on_primary = (
        get_highest_contrast_color(
            d_bg,
            str(dp["primary"]),
            target="foreground",
            wcag_level=wcag_level,
            color_debug=wcag_color_debug,
        )
        or d_bg
    )
    l_tint_success = compute_tinted_surface(
        str(lp["success"]), l_bg, (l_txt, l_link), wcag_level=wcag_level
    )
    d_tint_success = compute_tinted_surface(
        str(dp["success"]), d_bg, (d_txt, d_link), wcag_level=wcag_level
    )
    l_tint_danger = compute_tinted_surface(
        str(lp["danger"]), l_bg, (l_txt, l_link), wcag_level=wcag_level
    )
    d_tint_danger = compute_tinted_surface(
        str(dp["danger"]), d_bg, (d_txt, d_link), wcag_level=wcag_level
    )
    l_tint_warning = compute_tinted_surface(
        str(lp["warning"]), l_bg, (l_txt, l_link), wcag_level=wcag_level
    )
    d_tint_warning = compute_tinted_surface(
        str(dp["warning"]), d_bg, (d_txt, d_link), wcag_level=wcag_level
    )
    l_tint_info = compute_tinted_surface(
        str(lp["info"]), l_bg, (l_txt, l_link), wcag_level=wcag_level
    )
    d_tint_info = compute_tinted_surface(
        str(dp["info"]), d_bg, (d_txt, d_link), wcag_level=wcag_level
    )

    pairs: dict[str, tuple[str, str]] = {
        "primary": (str(lp["primary"]), str(dp["primary"])),
        "on-primary": (l_on_primary, d_on_primary),
        "secondary": (str(lp["secondary"]), str(dp["secondary"])),
        "info": (str(lp["info"]), str(dp["info"])),
        "success": (str(lp["success"]), str(dp["success"])),
        "warning": (str(lp["warning"]), str(dp["warning"])),
        "danger": (str(lp["danger"]), str(dp["danger"])),
        "tint-success": (l_tint_success, d_tint_success),
        "tint-danger": (l_tint_danger, d_tint_danger),
        "tint-warning": (l_tint_warning, d_tint_warning),
        "tint-info": (l_tint_info, d_tint_info),
        "bg": (l_bg, d_bg),
        "text": (l_txt, d_txt),
        "text-muted": (
            _ensure_contrast_text(
                l_bg,
                lp.get("text_muted"),
                fallback_dark=False,
                wcag_level=wcag_level,
                color_debug=wcag_color_debug,
            ),
            _ensure_contrast_text(
                d_bg,
                dp.get("text_muted"),
                fallback_dark=True,
                wcag_level=wcag_level,
                color_debug=wcag_color_debug,
            ),
        ),
        "surface": (str(lp["surface"]), str(dp["surface"])),
        "surface-alt": (str(lp["surface_alt"]), str(dp["surface_alt"])),
        "border": (str(lp["border"]), str(dp["border"])),
        "accent": (str(lp["accent"]), str(dp["accent"])),
        "link": (l_link, d_link),
        "code-bg": (l_code_bg, d_code_bg),
        "code-fg": (l_code_fg, d_code_fg),
    }
    for extra_key in sorted((set(light_palette) | set(dark_palette)) - _STANDARD_CSS_PALETTE_KEYS):
        raw_lv = light_palette.get(extra_key)
        raw_dv = dark_palette.get(extra_key)
        lv_str = raw_lv.strip() if isinstance(raw_lv, str) else ""
        dv_str = raw_dv.strip() if isinstance(raw_dv, str) else ""
        if not (lv_str.startswith("#") or dv_str.startswith("#")):
            continue
        css_key = re.sub(r"[^a-z0-9]+", "-", str(extra_key).lower()).strip("-")
        if css_key and css_key not in pairs:
            pairs[css_key] = (lv_str or dv_str, dv_str or lv_str)

    light_lines = "\n".join(f"  --dd-{k}: {lv};" for k, (lv, _) in pairs.items())
    dark_lines = "\n".join(f"  --dd-{k}: {dv};" for k, (_, dv) in pairs.items())
    ld_lines = "\n".join(
        f"  --dd-{k}: light-dark({lv}, {dv});" for k, (lv, dv) in pairs.items()
    )

    heading_lines_list: list[str] = []
    for lvl, fam in sorted((heading_fonts or {}).items()):
        if not isinstance(fam, str) or not fam.strip():
            continue
        safe_lvl = re.sub(r"[^a-z0-9]+", "-", str(lvl).lower()).strip("-")
        if safe_lvl:
            heading_lines_list.append(
                f"  --dd-font-heading-{safe_lvl}: {_format_css_font_stack(fam, css_heading_stack)};"
            )
    heading_font_block = ("\n" + "\n".join(heading_lines_list)) if heading_lines_list else ""

    parts = []
    if font_faces_css:
        parts.append(font_faces_css.strip())
    parts.append(
        f""":root {{
  color-scheme: light dark;
  --dd-font-sans: {css_body_stack};
  --dd-font-heading: {css_heading_stack};
  --dd-font-mono: {css_mono_stack};{heading_font_block}
{light_lines}
}}

@media (prefers-color-scheme: dark) {{
  :root {{
{dark_lines}
  }}
}}

@supports (color: light-dark(white, black)) {{
  :root {{
{ld_lines}
  }}
}}

html:has(> head > meta[name="color-scheme"][content="light"]),
html[data-color-scheme="light"] {{
  color-scheme: light;
{light_lines}
}}

html:has(> head > meta[name="color-scheme"][content="dark"]),
html[data-color-scheme="dark"] {{
  color-scheme: dark;
{dark_lines}
}}
"""
    )
    return "\n\n".join(parts)
