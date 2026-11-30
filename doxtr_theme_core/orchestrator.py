"""Brand-to-renderer orchestration with automatic ``-core`` fallback and ``-user`` support."""

from __future__ import annotations

import copy
import importlib.util
import sys
import weakref
from typing import Any, Optional

from sphinx.util import logging

from .colors import compute_dark_palette, deep_update
from .darkmode import sync_color_scheme
from .spec import DEFAULT_CORE_THEME_SPEC, ThemeRegistry, ThemeSpec

logger = logging.getLogger(__name__)

_REGISTRY = ThemeRegistry()
_REGISTRY.register_brand(DEFAULT_CORE_THEME_SPEC)
_REGISTRY.register_renderer("html", "core", "doxtr_html_theme_core", html_theme_name="doxtr_core")
_REGISTRY.register_renderer("pdf", "core", "doxtr_pdf_theme_core")
_REGISTRY.register_renderer("epub", "core", "doxtr_epub_theme_core", html_theme_name="doxtr_epub_core")

# Per-config brand requested via setup_brand_theme() during conf.py extension loading.
_CONFIG_BRANDS: weakref.WeakKeyDictionary[Any, str] = weakref.WeakKeyDictionary()
_PENDING_BRAND_NAME: str | None = None


def register_brand_theme(spec: ThemeSpec) -> ThemeSpec:
    """Register a brand :class:`ThemeSpec` globally."""
    return _REGISTRY.register_brand(spec)


def get_brand_theme(name: str) -> Optional[ThemeSpec]:
    """Return a registered :class:`ThemeSpec` by name, or None."""
    return _REGISTRY.get_brand(name)


def list_brand_themes() -> list[str]:
    """List all registered brand theme names."""
    return _REGISTRY.list_brands()


def register_renderer(
    target_format: str,
    brand: str,
    extension_name: str,
    *,
    html_theme_name: str | None = None,
    priority: int = 100,
) -> Any:
    """Register a target renderer extension (``html``, ``pdf``, ``epub``, ``swift``)."""
    return _REGISTRY.register_renderer(
        target_format,
        brand,
        extension_name,
        html_theme_name=html_theme_name,
        priority=priority,
    )


def get_active_theme(config: Any) -> ThemeSpec:
    """Resolve the active :class:`ThemeSpec` for the current Sphinx config."""
    explicit = getattr(config, "doxtr_theme_spec", None)
    if isinstance(explicit, ThemeSpec):
        return explicit
    try:
        config_brand = _CONFIG_BRANDS.get(config)
    except TypeError:
        config_brand = None
    active_brand = getattr(config, "doxtr_active_brand", None)
    if active_brand == "core":
        active_brand = None
    brand_name = (
        getattr(config, "doxtr_theme_brand", None)
        or config_brand
        or active_brand
        or _PENDING_BRAND_NAME
        or "core"
    )
    return _REGISTRY.get_brand(str(brand_name)) or DEFAULT_CORE_THEME_SPEC


def _module_available(module_name: str) -> bool:
    if module_name in sys.modules:
        return sys.modules[module_name] is not None
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError):
        return False


def _try_setup_extension(app: Any, ext_name: str) -> bool:
    if ext_name in getattr(app, "extensions", {}):
        return True
    if not _module_available(ext_name):
        return False
    try:
        app.setup_extension(ext_name)
        return True
    except Exception as exc:
        logger.warning("[Doxtr Theme Core] Could not load renderer '%s': %s", ext_name, exc)
        return False


def _find_declared_renderer(
    extensions: list[str], target_format: str, brand: str
) -> Optional[str]:
    """Return an explicitly configured custom/brand renderer for *target_format*, if any."""
    prefix = f"doxtr_{target_format}_theme_"
    core_ext = f"{prefix}core"
    brand_ext = f"{prefix}{brand}"
    # Custom/user renderers take highest precedence over brand renderers.
    for ext in extensions:
        if ext.startswith(prefix) and ext not in {core_ext, brand_ext}:
            return ext
    if brand_ext in extensions:
        return brand_ext
    return None


def _resolve_renderer_for_brand(
    app: Any,
    target_format: str,
    brand: str,
    custom_ext: Optional[str] = None,
    *,
    autoload: bool = True,
    declared_extensions: Optional[list[str]] = None,
) -> Optional[str]:
    """Pick custom user renderer -> brand renderer (if autoload/declared) -> core fallback."""
    if custom_ext:
        if custom_ext.lower() in {"none", "off", "disabled"}:
            return None
        if _try_setup_extension(app, custom_ext):
            return custom_ext

    declared = _find_declared_renderer(declared_extensions or [], target_format, brand)
    if declared and _try_setup_extension(app, declared):
        return declared

    if autoload:
        reg = _REGISTRY.get_renderer(target_format, brand)
        if reg and _try_setup_extension(app, reg.extension_name):
            return reg.extension_name

        convention_ext = f"doxtr_{target_format}_theme_{brand}"
        if brand != "core" and _try_setup_extension(app, convention_ext):
            return convention_ext

    core_reg = _REGISTRY.get_renderer(target_format, "core")
    if core_reg and _try_setup_extension(app, core_reg.extension_name):
        return core_reg.extension_name

    core_fallback = f"doxtr_{target_format}_theme_core"
    if _try_setup_extension(app, core_fallback):
        return core_fallback
    return None


def setup_brand_theme(app: Any, brand_name: str) -> dict[str, Any]:
    """Orchestrate loading shared core + brand/user HTML & PDF renderers cleanly."""
    global _PENDING_BRAND_NAME
    app.setup_extension("doxtr_theme_core")
    try:
        _CONFIG_BRANDS[app.config] = brand_name
    except TypeError:
        _PENDING_BRAND_NAME = brand_name

    raw_cfg = getattr(getattr(app, "config", None), "_raw_config", None) or {}
    declared_exts = list(
        raw_cfg.get("extensions") or getattr(app.config, "extensions", None) or []
    )
    # Include already-loaded extensions (except core) so setup() order never hides custom renderers
    for loaded_ext in getattr(app, "extensions", {}) or {}:
        if loaded_ext not in declared_exts:
            declared_exts.append(loaded_ext)

    autoload = raw_cfg.get(
        "doxtr_autoload_renderers",
        getattr(app.config, "doxtr_autoload_renderers", True),
    )
    html_override = raw_cfg.get(
        "doxtr_html_renderer",
        getattr(app.config, "doxtr_html_renderer", None),
    )
    pdf_override = raw_cfg.get(
        "doxtr_pdf_renderer",
        getattr(app.config, "doxtr_pdf_renderer", None),
    )
    epub_override = raw_cfg.get(
        "doxtr_epub_renderer",
        getattr(app.config, "doxtr_epub_renderer", None),
    )

    loaded_html = _resolve_renderer_for_brand(
        app,
        "html",
        brand_name,
        custom_ext=html_override,
        autoload=bool(autoload),
        declared_extensions=declared_exts,
    )
    loaded_pdf = _resolve_renderer_for_brand(
        app,
        "pdf",
        brand_name,
        custom_ext=pdf_override,
        autoload=bool(autoload),
        declared_extensions=declared_exts,
    )
    loaded_epub = _resolve_renderer_for_brand(
        app,
        "epub",
        brand_name,
        custom_ext=epub_override,
        autoload=bool(autoload),
        declared_extensions=declared_exts,
    )

    # Also auto-load any other registered target formats (e.g. swift in future)
    for fmt, reg_brand in list(_REGISTRY._renderers):
        if fmt in {"html", "pdf", "epub"}:
            continue
        if reg_brand in {brand_name, "core"}:
            _resolve_renderer_for_brand(
                app,
                fmt,
                brand_name,
                autoload=bool(autoload),
                declared_extensions=declared_exts,
            )

    return {
        "brand": brand_name,
        "html_renderer": loaded_html,
        "pdf_renderer": loaded_pdf,
        "epub_renderer": loaded_epub,
    }


def apply_brand_to_config(app: Any, config: Any) -> None:
    """Populate semantic palette, dark palette, and PDF theme defaults from active brand.

    Runs early in ``config-inited`` (priority 800, BEFORE ``doxtr_pdf_theme_core``
    at priority 900) so:
    1. A custom ``-user`` PDF or HTML renderer automatically inherits the active
       brand's colors and fonts.
    2. A brand theme using ``doxtr_pdf_theme_core`` fallback automatically gets
       branded PDF typography/colors.
    3. Any user settings in ``conf.py`` always win over brand defaults.
    """
    sync_color_scheme(config)
    spec = get_active_theme(config)
    config.doxtr_active_brand = spec.name
    config.doxtr_theme_spec = spec

    # 1. Seed semantic palette (brand defaults <- user overrides)
    light_pal = spec.light.to_semantic_dict()
    user_pal_raw = dict(getattr(config, "doxtr_semantic_palette", {}) or {})
    user_dark_pal = (
        dict(user_pal_raw.get("dark", {})) if isinstance(user_pal_raw.get("dark"), dict) else {}
    )
    user_light_pal = {k: v for k, v in user_pal_raw.items() if k != "dark"}

    merged_light = deep_update(copy.deepcopy(light_pal), user_light_pal)
    brand_dark = spec.dark.to_semantic_dict() if spec.dark is not None else {}
    strategy = getattr(config, "doxtr_dark_mode_strategy", spec.dark_strategy) or "auto"
    if not getattr(config, "doxtr_dark_mode_strategy", None):
        config.doxtr_dark_mode_strategy = strategy

    merged_dark = compute_dark_palette(
        merged_light,
        deep_update(copy.deepcopy(brand_dark), user_dark_pal),
        strategy=strategy,
    )
    # Keep config.doxtr_semantic_palette strictly as user-supplied overrides so
    # downstream consumers (doxtr-roadmap, doxtr-music) preserve user-vs-core
    # precedence, while publishing resolved & brand tiers cleanly.
    config.doxtr_resolved_semantic_palette = {**merged_light, "dark": merged_dark}
    if not getattr(config, "doxtr_dark_semantic_palette", None):
        config.doxtr_dark_semantic_palette = copy.deepcopy(merged_dark)

    # 2. Seed PDF theme defaults ONLY when a non-core brand/theme is active
    # (leaving config.doxtr_theme_defaults empty {} for bare 'core' builds preserves
    # downstream consumer detection in doxtr-music and doxtr-roadmap).
    existing_theme_defaults = copy.deepcopy(getattr(config, "doxtr_theme_defaults", {}) or {})
    if spec.name != "core":
        brand_pdf = copy.deepcopy(spec.pdf_defaults or {})
        brand_pdf.setdefault(
            "semantic_palette",
            {**light_pal, **({"dark": brand_dark} if brand_dark else {})},
        )
        globals_block = dict(brand_pdf.get("globals", {}))
        globals_light = dict(globals_block.get("light", {}))
        globals_light.setdefault("main_font", spec.fonts.main_font)
        globals_light.setdefault("main_font_options", spec.fonts.main_font_options)
        globals_light.setdefault("sans_font", spec.fonts.sans_font)
        globals_light.setdefault("sans_font_options", spec.fonts.sans_font_options)
        globals_light.setdefault("mono_font", spec.fonts.mono_font)
        globals_light.setdefault("mono_font_options", spec.fonts.mono_font_options)
        globals_light.setdefault("main_font_size", spec.fonts.main_font_size)
        globals_block["light"] = globals_light
        brand_pdf["globals"] = globals_block
        config.doxtr_theme_defaults = deep_update(brand_pdf, existing_theme_defaults)
    elif existing_theme_defaults:
        config.doxtr_theme_defaults = existing_theme_defaults

    # 3. Default HTML theme only if user hasn't picked a custom/user theme and one was registered
    current_html = getattr(config, "html_theme", None)
    if current_html in {None, "", "alabaster"}:
        loaded_exts = getattr(app, "extensions", {}) or {}
        autoload = bool(getattr(config, "doxtr_autoload_renderers", True))
        custom_html_loaded = any(
            ext.startswith("doxtr_html_theme_")
            and ext not in {"doxtr_html_theme_core", f"doxtr_html_theme_{spec.name}"}
            for ext in loaded_exts
        )
        if not custom_html_loaded:
            brand_reg = _REGISTRY.get_renderer("html", spec.name)
            core_reg = _REGISTRY.get_renderer("html", "core")
            chosen_reg = None
            if brand_reg and brand_reg.extension_name in loaded_exts:
                chosen_reg = brand_reg
            elif core_reg and core_reg.extension_name in loaded_exts:
                chosen_reg = core_reg
            elif autoload and brand_reg and _module_available(brand_reg.extension_name):
                chosen_reg = brand_reg
            elif core_reg and _module_available(core_reg.extension_name):
                chosen_reg = core_reg
            if chosen_reg and chosen_reg.html_theme_name:
                config.html_theme = chosen_reg.html_theme_name

    # 4. Default EPUB theme only if user hasn't picked a custom/user theme and one was registered
    current_epub = getattr(config, "epub_theme", None)
    if current_epub in {None, "", "epub"}:
        loaded_exts = getattr(app, "extensions", {}) or {}
        autoload = bool(getattr(config, "doxtr_autoload_renderers", True))
        custom_epub_loaded = any(
            ext.startswith("doxtr_epub_theme_")
            and ext not in {"doxtr_epub_theme_core", f"doxtr_epub_theme_{spec.name}"}
            for ext in loaded_exts
        )
        if not custom_epub_loaded:
            brand_reg = _REGISTRY.get_renderer("epub", spec.name)
            core_reg = _REGISTRY.get_renderer("epub", "core")
            chosen_reg = None
            if brand_reg and brand_reg.extension_name in loaded_exts:
                chosen_reg = brand_reg
            elif core_reg and core_reg.extension_name in loaded_exts:
                chosen_reg = core_reg
            elif autoload and brand_reg and _module_available(brand_reg.extension_name):
                chosen_reg = brand_reg
            elif core_reg and _module_available(core_reg.extension_name):
                chosen_reg = core_reg
            if chosen_reg and chosen_reg.html_theme_name:
                config.epub_theme = chosen_reg.html_theme_name
