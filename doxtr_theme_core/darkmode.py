"""Unified light/dark mode state helpers shared across HTML, PDF, and extensions."""

from __future__ import annotations

import copy
import os
from typing import Any, Optional

from .colors import _get_luminance, hex_dark_invert, resolve_wcag_palette, to_bool

_DARK_STRATEGY_LUMINANCE_THRESHOLD = 0.35
_VALID_DARK_STRATEGIES = ("auto", "invert", "passthrough")
_PASSTHROUGH_MIN_PALETTE_KEYS = 4
_ADAPTATION_LUMINANCE_THRESHOLD = 0.05


def sync_color_scheme(config: Any) -> bool:
    """Bidirectionally synchronize ``doxtr_color_scheme`` and ``doxtr_dark_mode``.

    ``doxtr_color_scheme`` accepts ``'auto'`` (default), ``'light'``, or
    ``'dark'``. When explicitly set to ``'dark'`` or ``'light'``, it sets
    ``doxtr_dark_mode`` accordingly so PDF builds can be invoked uniformly via
    ``-D doxtr_color_scheme=light`` or ``-D doxtr_color_scheme=dark``. Conversely,
    setting ``doxtr_dark_mode=True`` while ``doxtr_color_scheme=='auto'`` updates
    ``doxtr_color_scheme`` to ``'dark'``.
    """
    raw_scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    dark_flag = to_bool(getattr(config, "doxtr_dark_mode", False), default=False)
    if raw_scheme == "dark":
        config.doxtr_dark_mode = True
        return True
    if raw_scheme == "light":
        config.doxtr_dark_mode = False
        return False
    if dark_flag:
        config.doxtr_color_scheme = "dark"
        return True
    return False


def is_dark_mode_active(config: Any) -> bool:
    """Return True when dark-themed generated diagrams/content should be emitted."""
    if not to_bool(getattr(config, "doxtr_dark_mode", False), default=False):
        scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
        if scheme != "dark":
            return False
    strategy = getattr(config, "doxtr_dark_mode_strategy_resolved", "invert")
    return strategy == "invert"


def get_dark_palette(config: Any) -> Optional[dict[str, str]]:
    """Return a copy of the resolved dark semantic palette, or None if inactive."""
    if not is_dark_mode_active(config):
        return None
    palette = getattr(config, "doxtr_dark_semantic_palette", None)
    if not palette:
        return None
    return copy.deepcopy(palette)


def get_dark_mode_context(config: Any) -> dict[str, Any]:
    """Return a bundle of dark-mode state for inline content-generating extensions."""
    raw_wcag = (
        getattr(config, "_doxtr_resolved_wcag_level", None)
        or getattr(config, "doxtr_wcag_level", None)
        or 4.5
    )
    eff_wcag = float(raw_wcag)
    eff_debug = bool(getattr(config, "doxtr_wcag_color_debug", False))

    active = is_dark_mode_active(config)
    if not active:
        return {
            "active": False,
            "strategy": getattr(config, "doxtr_dark_mode_strategy_resolved", "invert"),
            "palette": None,
            "text_color": None,
            "page_color": None,
            "wcag_level": eff_wcag,
            "invert_color": hex_dark_invert,
        }

    active_pal = getattr(config, "doxtr_active_semantic_palette", None)
    active_page = active_pal.get("page") if isinstance(active_pal, dict) else None
    if (
        isinstance(active_pal, dict)
        and active_pal
        and isinstance(active_page, str)
        and active_page.startswith("#")
        and _get_luminance(active_page) < _DARK_STRATEGY_LUMINANCE_THRESHOLD
    ):
        raw_palette: Optional[dict[str, Any]] = copy.deepcopy(active_pal)
    else:
        raw_palette = get_dark_palette(config)

    palette = (
        resolve_wcag_palette(
            raw_palette,
            is_dark=True,
            wcag_level=eff_wcag,
            color_debug=eff_debug,
        )
        if isinstance(raw_palette, dict) and raw_palette
        else None
    )
    page_color = palette.get("page") if palette else None
    text_color = getattr(config, "doxtr_dark_text_color", None) or (
        palette.get("text") if palette else None
    )
    return {
        "active": True,
        "strategy": "invert",
        "palette": palette,
        "text_color": text_color,
        "page_color": page_color,
        "wcag_level": eff_wcag,
        "invert_color": hex_dark_invert,
    }


def mark_image_dark_ready(app: Any, filename: str) -> None:
    """Mark an already-dark-themed generated image so dark recoloring skips it."""
    if not filename:
        return
    if not to_bool(getattr(app.config, "doxtr_dark_mode", False), default=False):
        scheme = str(getattr(app.config, "doxtr_color_scheme", "auto") or "").strip().lower()
        if scheme != "dark":
            return
    env = getattr(app, "env", None)
    if env is None:
        return
    if not hasattr(env, "_doxtr_dark_substituted"):
        env._doxtr_dark_substituted = set()
    env._doxtr_dark_substituted.add(os.path.basename(filename))
