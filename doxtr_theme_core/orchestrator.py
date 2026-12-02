"""Brand-to-renderer orchestration with automatic ``-core`` fallback and ``-user`` support."""

from __future__ import annotations

import copy
import importlib.util
import inspect
import sys
import weakref
from typing import Any, Optional

from sphinx.util import logging

from .colors import (
    DOXTR_SEMANTIC_PALETTE,
    DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS,
    compute_dark_palette,
    deep_update,
    resolve_wcag_palette,
)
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


def _get_app_set(app: Any, attr_name: str) -> set[str]:
    existing = getattr(app, attr_name, None)
    if isinstance(existing, set):
        return existing
    new_set: set[str] = set()
    try:
        setattr(app, attr_name, new_set)
    except AttributeError:
        pass
    return new_set


def _extensions_in_setup_stack() -> set[str]:
    names: set[str] = set()
    frame = inspect.currentframe()
    try:
        while frame is not None:
            if frame.f_code.co_name == "load_extension":
                ext = frame.f_locals.get("extname")
                if isinstance(ext, str) and ext:
                    names.add(ext)
            elif frame.f_code.co_name == "setup":
                mod_name = frame.f_globals.get("__name__")
                if isinstance(mod_name, str) and mod_name:
                    names.add(mod_name)
            frame = frame.f_back
    finally:
        del frame
    return names


def _get_caller_module_name() -> str | None:
    frame = inspect.currentframe()
    try:
        if frame is not None:
            frame = frame.f_back
        while frame is not None:
            if frame.f_code.co_name == "load_extension":
                ext = frame.f_locals.get("extname")
                if isinstance(ext, str) and ext:
                    return ext
            elif frame.f_code.co_name == "setup":
                mod_name = frame.f_globals.get("__name__")
                if isinstance(mod_name, str) and mod_name and mod_name != __name__:
                    return mod_name
            frame = frame.f_back
    finally:
        del frame
    return None


def get_active_theme(config: Any) -> ThemeSpec:
    """Resolve the active :class:`ThemeSpec` for the current Sphinx config."""
    explicit = getattr(config, "doxtr_theme_spec", None)
    auto_spec = getattr(config, "_doxtr_auto_theme_spec", None)
    if isinstance(explicit, ThemeSpec) and explicit is not auto_spec:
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


def has_explicit_brand_config(config: Any) -> bool:
    """Return True if the user explicitly configured ``doxtr_theme_brand`` or ``doxtr_theme_spec``."""
    if config is None:
        return False
    raw_cfg = getattr(config, "_raw_config", None) or {}
    overrides = getattr(config, "_overrides", None) or {}
    if (
        raw_cfg.get("doxtr_theme_brand")
        or overrides.get("doxtr_theme_brand")
        or raw_cfg.get("doxtr_theme_spec")
        or overrides.get("doxtr_theme_spec")
        or getattr(config, "doxtr_theme_brand", None)
    ):
        return True
    explicit = getattr(config, "doxtr_theme_spec", None)
    auto_spec = getattr(config, "_doxtr_auto_theme_spec", None)
    return isinstance(explicit, ThemeSpec) and explicit is not auto_spec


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
    if ext_name in _get_app_set(app, "_doxtr_active_orchestrators"):
        logger.warning(
            "[Doxtr Theme Core] Skipping cyclic renderer '%s': extension is currently orchestrating brand setup.",
            ext_name,
        )
        return False
    loading = _get_app_set(app, "_doxtr_loading_extensions")
    if ext_name in loading or ext_name in _extensions_in_setup_stack():
        return True
    if not _module_available(ext_name):
        return False
    loading.add(ext_name)
    try:
        app.setup_extension(ext_name)
        return True
    except RecursionError:
        logger.warning(
            "[Doxtr Theme Core] Skipping cyclic renderer '%s': maximum recursion depth exceeded",
            ext_name,
        )
        return False
    except Exception as exc:
        logger.warning("[Doxtr Theme Core] Could not load renderer '%s': %s", ext_name, exc)
        return False
    finally:
        loading.discard(ext_name)


def _find_declared_renderer(
    extensions: list[str],
    target_format: str,
    brand: str,
    *,
    user_declared: Optional[list[str]] = None,
) -> Optional[str]:
    """Return an explicitly configured custom/brand/core renderer for *target_format*, if any."""
    prefix = f"doxtr_{target_format}_theme_"
    core_ext = f"{prefix}core"
    brand_ext = f"{prefix}{brand}"
    # Custom/user renderers take highest precedence over brand renderers.
    for ext in extensions:
        if ext.startswith(prefix) and ext not in {core_ext, brand_ext}:
            return ext
    if brand_ext in extensions:
        return brand_ext
    if user_declared and core_ext in user_declared:
        return core_ext
    return None


def _resolve_renderer_for_brand(
    app: Any,
    target_format: str,
    brand: str,
    custom_ext: Optional[str] = None,
    *,
    autoload: bool = True,
    declared_extensions: Optional[list[str]] = None,
    user_declared: Optional[list[str]] = None,
) -> Optional[str]:
    """Pick custom user renderer -> brand renderer (if autoload/declared) -> core fallback."""
    tried: set[str] = set()

    def _attempt(ext_name: Optional[str]) -> bool:
        if not ext_name or ext_name in tried:
            return False
        tried.add(ext_name)
        return _try_setup_extension(app, ext_name)

    if custom_ext:
        if custom_ext.lower() in {"none", "off", "disabled"}:
            return None
        if _attempt(custom_ext):
            return custom_ext

    declared = _find_declared_renderer(
        declared_extensions or [],
        target_format,
        brand,
        user_declared=user_declared,
    )
    if declared and _attempt(declared):
        return declared

    if autoload:
        reg = _REGISTRY.get_renderer(target_format, brand)
        if reg and _attempt(reg.extension_name):
            return reg.extension_name

        convention_ext = f"doxtr_{target_format}_theme_{brand}"
        if brand != "core" and _attempt(convention_ext):
            return convention_ext

    core_reg = _REGISTRY.get_renderer(target_format, "core")
    if core_reg and _attempt(core_reg.extension_name):
        return core_reg.extension_name

    core_fallback = f"doxtr_{target_format}_theme_core"
    if _attempt(core_fallback):
        return core_fallback
    return None


_HTML_THEME_EXTENSION_MAP: dict[str, str] = {
    "doxtr_core": "doxtr_html_theme_core",
    "doxtr_html_theme_core": "doxtr_html_theme_core",
    "doxtr_aubergine": "doxtr_html_theme_aubergine",
    "doxtr_html_theme_aubergine": "doxtr_html_theme_aubergine",
    "aubergine": "doxtr_html_theme_aubergine",
}
_EPUB_THEME_EXTENSION_MAP: dict[str, str] = {
    "doxtr_epub_core": "doxtr_epub_theme_core",
    "doxtr_epub_theme_core": "doxtr_epub_theme_core",
    "doxtr_epub_aubergine": "doxtr_epub_theme_aubergine",
    "doxtr_epub_theme_aubergine": "doxtr_epub_theme_aubergine",
}


def activate_brand_theme(app: Any, brand_name: str) -> str:
    """Activate *brand_name* on *app* via ``doxtr_theme_core`` without auto-loading other renderers."""
    global _PENDING_BRAND_NAME
    app.setup_extension("doxtr_theme_core")
    cfg = getattr(app, "config", None)
    try:
        _CONFIG_BRANDS[cfg] = brand_name
    except TypeError:
        _PENDING_BRAND_NAME = brand_name
    if cfg is not None:
        auto_spec = getattr(cfg, "_doxtr_auto_theme_spec", None)
        if auto_spec is not None and getattr(cfg, "doxtr_theme_spec", None) is auto_spec:
            resolved = get_active_theme(cfg)
            try:
                cfg.doxtr_theme_spec = resolved
                cfg._doxtr_auto_theme_spec = resolved
                cfg.doxtr_active_brand = resolved.name
            except AttributeError:
                pass
    return brand_name


def setup_brand_theme(app: Any, brand_name: str) -> dict[str, Any]:
    """Orchestrate loading shared core + brand/user HTML, PDF & EPUB renderers cleanly."""
    active_setups = _get_app_set(app, "_doxtr_active_brand_setups")
    if brand_name in active_setups:
        return {
            "brand": brand_name,
            "html_renderer": None,
            "pdf_renderer": None,
            "epub_renderer": None,
        }

    active_setups.add(brand_name)
    active_orchestrators = _get_app_set(app, "_doxtr_active_orchestrators")
    caller_mod = _get_caller_module_name()
    added_orchestrator: str | None = None
    if caller_mod and caller_mod in _extensions_in_setup_stack() and caller_mod not in active_orchestrators:
        active_orchestrators.add(caller_mod)
        added_orchestrator = caller_mod

    try:
        activate_brand_theme(app, brand_name)

        raw_cfg = getattr(getattr(app, "config", None), "_raw_config", None) or {}
        user_declared = list(
            raw_cfg.get("extensions") or getattr(app.config, "extensions", None) or []
        )
        declared_exts = list(user_declared)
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
        if not html_override:
            raw_html_theme = str(raw_cfg.get("html_theme") or getattr(app.config, "html_theme", "") or "").strip()
            if raw_html_theme in _HTML_THEME_EXTENSION_MAP:
                html_override = _HTML_THEME_EXTENSION_MAP[raw_html_theme]

        pdf_override = raw_cfg.get(
            "doxtr_pdf_renderer",
            getattr(app.config, "doxtr_pdf_renderer", None),
        )
        epub_override = raw_cfg.get(
            "doxtr_epub_renderer",
            getattr(app.config, "doxtr_epub_renderer", None),
        )
        if not epub_override:
            raw_epub_theme = str(raw_cfg.get("epub_theme") or getattr(app.config, "epub_theme", "") or "").strip()
            if raw_epub_theme in _EPUB_THEME_EXTENSION_MAP:
                epub_override = _EPUB_THEME_EXTENSION_MAP[raw_epub_theme]

        loaded_html = _resolve_renderer_for_brand(
            app,
            "html",
            brand_name,
            custom_ext=html_override,
            autoload=bool(autoload),
            declared_extensions=declared_exts,
            user_declared=user_declared,
        )
        loaded_pdf = _resolve_renderer_for_brand(
            app,
            "pdf",
            brand_name,
            custom_ext=pdf_override,
            autoload=bool(autoload),
            declared_extensions=declared_exts,
            user_declared=user_declared,
        )
        loaded_epub = _resolve_renderer_for_brand(
            app,
            "epub",
            brand_name,
            custom_ext=epub_override,
            autoload=bool(autoload),
            declared_extensions=declared_exts,
            user_declared=user_declared,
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
    finally:
        active_setups.discard(brand_name)
        if added_orchestrator is not None:
            active_orchestrators.discard(added_orchestrator)


def _apply_default_sphinx_theme(
    app: Any,
    config: Any,
    spec: ThemeSpec,
    target_format: str,
    attr_name: str,
    fallback_default: str,
) -> None:
    """Default ``html_theme`` / ``epub_theme`` unless explicitly chosen by the user."""
    raw_cfg = getattr(config, "_raw_config", None) or {}
    overrides = getattr(config, "_overrides", None) or {}
    if raw_cfg.get(attr_name) or overrides.get(attr_name):
        return
    if getattr(config, attr_name, None) not in {None, "", fallback_default}:
        return

    prefix = f"doxtr_{target_format}_theme_"
    loaded_exts = getattr(app, "extensions", {}) or {}
    brand_reg = _REGISTRY.get_renderer(target_format, spec.name)
    core_reg = _REGISTRY.get_renderer(target_format, "core")
    allowed_loaded = {f"{prefix}core", f"{prefix}{spec.name}"}
    if brand_reg:
        allowed_loaded.add(brand_reg.extension_name)
    if core_reg:
        allowed_loaded.add(core_reg.extension_name)

    reg_by_ext = {
        reg.extension_name: reg
        for (fmt, _b), reg in _REGISTRY._renderers.items()
        if fmt == target_format
    }
    renderer_key = f"doxtr_{target_format}_renderer"
    renderer_override = (
        raw_cfg.get(renderer_key)
        or overrides.get(renderer_key)
        or getattr(config, renderer_key, None)
    )
    if renderer_override and renderer_override in loaded_exts:
        reg_override = reg_by_ext.get(str(renderer_override))
        if reg_override and reg_override.html_theme_name:
            setattr(config, attr_name, reg_override.html_theme_name)
            return
        if str(renderer_override).startswith(prefix):
            return

    if any(ext.startswith(prefix) and ext not in allowed_loaded for ext in loaded_exts):
        return

    autoload = bool(getattr(config, "doxtr_autoload_renderers", True))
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
        setattr(config, attr_name, chosen_reg.html_theme_name)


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
    raw_cfg = getattr(config, "_raw_config", None) or {}
    overrides = getattr(config, "_overrides", None) or {}
    raw_explicit_spec = getattr(config, "doxtr_theme_spec", None)
    auto_spec = getattr(config, "_doxtr_auto_theme_spec", None)
    user_supplied_spec = isinstance(raw_explicit_spec, ThemeSpec) and raw_explicit_spec is not auto_spec
    spec = get_active_theme(config)
    config.doxtr_active_brand = spec.name
    config.doxtr_theme_spec = spec
    if not user_supplied_spec:
        try:
            config._doxtr_auto_theme_spec = spec
        except AttributeError:
            pass

    if (
        spec.name != "core"
        and "doxtr_wcag_level" not in raw_cfg
        and "doxtr_wcag_level" not in overrides
        and getattr(spec, "wcag_level", None) is not None
    ):
        config.doxtr_wcag_level = float(spec.wcag_level)

    # 1. Seed semantic palette (brand defaults <- user overrides)
    light_pal = spec.light.to_semantic_dict()
    user_pal_raw = dict(getattr(config, "doxtr_semantic_palette", {}) or {})
    user_dark_pal = (
        dict(user_pal_raw.get("dark", {})) if isinstance(user_pal_raw.get("dark"), dict) else {}
    )
    user_light_pal = {k: v for k, v in user_pal_raw.items() if k != "dark"}

    merged_light = deep_update(copy.deepcopy(light_pal), user_light_pal)
    brand_dark = spec.dark.to_semantic_dict() if spec.dark is not None else {}
    if "doxtr_dark_mode_strategy" in raw_cfg or "doxtr_dark_mode_strategy" in overrides:
        strategy = str(
            getattr(config, "doxtr_dark_mode_strategy", None) or spec.dark_strategy or "auto"
        )
    else:
        strategy = str(spec.dark_strategy or getattr(config, "doxtr_dark_mode_strategy", "auto") or "auto")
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
    config.doxtr_active_semantic_palette = copy.deepcopy(
        merged_dark if bool(getattr(config, "doxtr_dark_mode", False)) else merged_light
    )
    existing_dark = getattr(config, "doxtr_dark_semantic_palette", None)
    auto_dark = getattr(config, "_doxtr_auto_dark_palette", None)
    user_dark_flag = getattr(config, "_doxtr_user_dark_palette", None)
    if user_dark_flag is None:
        user_dark_flag = bool(
            raw_cfg.get("doxtr_dark_semantic_palette")
            or overrides.get("doxtr_dark_semantic_palette")
            or (existing_dark and existing_dark is not auto_dark)
        )
        try:
            config._doxtr_user_dark_palette = user_dark_flag
        except AttributeError:
            pass
    if not user_dark_flag:
        new_dark = copy.deepcopy(merged_dark)
        config.doxtr_dark_semantic_palette = new_dark
        try:
            config._doxtr_auto_dark_palette = new_dark
        except AttributeError:
            pass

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
        if spec.branding.logo_light:
            globals_light.setdefault("footer_logo", spec.branding.logo_light)
        globals_block["light"] = globals_light
        if spec.branding.logo_dark:
            globals_dark = dict(globals_block.get("dark", {}))
            globals_dark.setdefault("footer_logo", spec.branding.logo_dark)
            globals_block["dark"] = globals_dark
        brand_pdf["globals"] = globals_block

        heading_fonts = getattr(spec.fonts, "heading_fonts", {}) or {}
        if heading_fonts:
            headings_block = dict(brand_pdf.get("headings", {}))
            is_wrapped_headings = "light" in headings_block or "dark" in headings_block
            headings_target = (
                dict(headings_block.get("light", {})) if is_wrapped_headings else headings_block
            )
            for lvl in ("chapter", "section", "subsection", "subsubsection"):
                if heading_fonts.get(lvl):
                    lvl_cfg = dict(headings_target.get(lvl, {}))
                    lvl_cfg.setdefault("font", heading_fonts[lvl])
                    lvl_cfg.setdefault("number_font", heading_fonts[lvl])
                    headings_target[lvl] = lvl_cfg
            if headings_target:
                if is_wrapped_headings:
                    headings_block["light"] = headings_target
                    brand_pdf["headings"] = headings_block
                else:
                    brand_pdf["headings"] = headings_target
            if heading_fonts.get("part"):
                parts_block = dict(brand_pdf.get("parts", {}))
                is_wrapped_parts = "light" in parts_block or "dark" in parts_block
                parts_target = (
                    dict(parts_block.get("light", {})) if is_wrapped_parts else parts_block
                )
                parts_target.setdefault("font", heading_fonts["part"])
                parts_target.setdefault("number_font", heading_fonts["part"])
                parts_target.setdefault("number_part_font", heading_fonts["part"])
                parts_target.setdefault("number_number_font", heading_fonts["part"])
                if is_wrapped_parts:
                    parts_block["light"] = parts_target
                    brand_pdf["parts"] = parts_block
                else:
                    brand_pdf["parts"] = parts_target

        config.doxtr_theme_defaults = deep_update(brand_pdf, existing_theme_defaults)
    elif existing_theme_defaults:
        config.doxtr_theme_defaults = existing_theme_defaults

    # 3. Default HTML and EPUB themes only if user hasn't explicitly configured them
    _apply_default_sphinx_theme(app, config, spec, "html", "html_theme", "alabaster")
    _apply_default_sphinx_theme(app, config, spec, "epub", "epub_theme", "epub")

    try:
        app._doxtr_brand_applied = True
        app._doxtr_applied_brand = spec.name
    except AttributeError:
        pass


def _ensure_brand_applied(app: Any) -> None:
    """Ensure brand config applied even when a theme loads lazily after ``config-inited``."""
    active = get_active_theme(app.config)
    if (
        not getattr(app, "_doxtr_brand_applied", False)
        or getattr(app, "_doxtr_applied_brand", None) != active.name
    ):
        apply_brand_to_config(app, app.config)


def resolve_theme_palettes(
    config: Any,
    *,
    wcag_level: Optional[float] = None,
    color_debug: Optional[bool] = None,
) -> tuple[ThemeSpec, dict[str, str], dict[str, str], float, bool, str]:
    """Resolve WCAG-checked light/dark palettes, threshold, and scheme from Sphinx config."""
    try:
        sync_color_scheme(config)
    except AttributeError:
        pass
    spec = get_active_theme(config) or DEFAULT_CORE_THEME_SPEC

    theme_defaults = getattr(config, "doxtr_theme_defaults", {}) or {}
    theme_pal_raw = (
        theme_defaults.get("semantic_palette", {})
        if isinstance(theme_defaults, dict)
        else {}
    ) or {}
    theme_dark = (
        dict(theme_pal_raw.get("dark", {}))
        if isinstance(theme_pal_raw.get("dark"), dict)
        else {}
    )
    theme_light = {k: v for k, v in theme_pal_raw.items() if k != "dark"}

    user_pal_raw = dict(getattr(config, "doxtr_semantic_palette", {}) or {})
    user_dark = (
        dict(user_pal_raw.get("dark", {}))
        if isinstance(user_pal_raw.get("dark"), dict)
        else {}
    )
    user_light = {k: v for k, v in user_pal_raw.items() if k != "dark"}

    light_base = spec.light.to_semantic_dict() if spec.light else dict(DOXTR_SEMANTIC_PALETTE)
    light_merged = deep_update(
        deep_update(copy.deepcopy(light_base), copy.deepcopy(theme_light)),
        copy.deepcopy(user_light),
    )

    dark_base = (
        spec.dark.to_semantic_dict()
        if spec.dark is not None
        else dict(DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS)
    )
    extra_dark = dict(getattr(config, "doxtr_dark_semantic_palette", {}) or {})
    strategy = str(getattr(config, "doxtr_dark_mode_strategy", spec.dark_strategy) or "auto")
    dark_overrides = deep_update(
        copy.deepcopy(dark_base),
        deep_update(
            copy.deepcopy(theme_dark),
            deep_update(copy.deepcopy(user_dark), copy.deepcopy(extra_dark)),
        ),
    )
    dark_merged = compute_dark_palette(light_merged, dark_overrides, strategy=strategy)

    if wcag_level is not None:
        eff_wcag = float(wcag_level)
    else:
        raw_wcag = (
            getattr(config, "_doxtr_resolved_wcag_level", None)
            or getattr(config, "doxtr_wcag_level", None)
            or getattr(spec, "wcag_level", 4.5)
            or 4.5
        )
        eff_wcag = float(raw_wcag)
    eff_debug = bool(
        color_debug
        if color_debug is not None
        else getattr(config, "doxtr_wcag_color_debug", False)
    )

    light_checked = resolve_wcag_palette(
        light_merged, is_dark=False, wcag_level=eff_wcag, color_debug=eff_debug
    )
    dark_checked = resolve_wcag_palette(
        dark_merged, is_dark=True, wcag_level=eff_wcag, color_debug=eff_debug
    )

    raw_scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    if raw_scheme == "dark" or bool(getattr(config, "doxtr_dark_mode", False)):
        scheme = "dark"
    elif raw_scheme == "light":
        scheme = "light"
    else:
        scheme = "auto"

    return spec, light_checked, dark_checked, eff_wcag, eff_debug, scheme


def resolve_active_palette(
    config: Any,
    *,
    mode: Optional[str] = None,
    wcag_level: Optional[float] = None,
    color_debug: Optional[bool] = None,
) -> tuple[dict[str, str], bool, float, bool]:
    """Return ``(wcag_palette, is_dark, wcag_level, color_debug)`` for *config*.

    Honors an already-published ``config.doxtr_active_semantic_palette`` (which
    preserves page adaptation in PDF builds) when *mode* is None.
    """
    _spec, light_checked, dark_checked, eff_wcag, eff_debug, scheme = resolve_theme_palettes(
        config,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    if mode is not None:
        is_dark = str(mode).strip().lower() == "dark"
    else:
        is_dark = scheme == "dark"

    if mode is None:
        active_raw = getattr(config, "doxtr_active_semantic_palette", None)
        if isinstance(active_raw, dict) and active_raw:
            return (
                resolve_wcag_palette(
                    active_raw,
                    is_dark=is_dark,
                    wcag_level=eff_wcag,
                    color_debug=eff_debug,
                ),
                is_dark,
                eff_wcag,
                eff_debug,
            )

    return (
        copy.deepcopy(dark_checked if is_dark else light_checked),
        is_dark,
        eff_wcag,
        eff_debug,
    )
