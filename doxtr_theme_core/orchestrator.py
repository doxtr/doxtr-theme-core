"""Brand-to-layout orchestration with automatic ``atlas`` safety-net, ``-core`` fallback, and ``-user`` support."""

from __future__ import annotations

import copy
import importlib.metadata as importlib_metadata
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
from .spec import (
    DEFAULT_CORE_THEME_SPEC,
    LayoutRegistration,
    ThemeRegistry,
    ThemeSpec,
)

logger = logging.getLogger(__name__)

_REGISTRY = ThemeRegistry()
_REGISTRY.register_brand(DEFAULT_CORE_THEME_SPEC)
_REGISTRY.register_layout("html", "core", "doxtr_html_layout_core", html_theme_name="doxtr_core", priority=10)
_REGISTRY.register_layout("pdf", "core", "doxtr_pdf_layout_core", priority=10)
_REGISTRY.register_layout("epub", "core", "doxtr_epub_layout_core", html_theme_name="doxtr_epub_core", priority=10)
_REGISTRY.register_layout("html", "atlas", "doxtr_html_layout_atlas", html_theme_name="doxtr_atlas", priority=50)
_REGISTRY.register_layout("pdf", "atlas", "doxtr_pdf_layout_atlas", priority=50)
_REGISTRY.register_layout("epub", "atlas", "doxtr_epub_layout_atlas", html_theme_name="doxtr_epub_atlas", priority=50)
_REGISTRY.register_layout("html", "grid", "doxtr_html_layout_grid", html_theme_name="doxtr_grid", priority=50)
_REGISTRY.register_layout("pdf", "grid", "doxtr_pdf_layout_grid", priority=50)
_REGISTRY.register_layout("epub", "grid", "doxtr_epub_layout_grid", html_theme_name="doxtr_epub_grid", priority=50)
_REGISTRY.register_layout("html", "lcars", "doxtr_html_layout_lcars", html_theme_name="doxtr_lcars", priority=50)
_REGISTRY.register_layout("pdf", "lcars", "doxtr_pdf_layout_lcars", priority=50)
_REGISTRY.register_layout("epub", "lcars", "doxtr_epub_layout_lcars", html_theme_name="doxtr_epub_lcars", priority=50)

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


def register_layout(
    target_format: str,
    name: str,
    extension_name: str,
    *,
    html_theme_name: str | None = None,
    priority: int = 100,
) -> LayoutRegistration:
    """Register a format layout engine (``html``, ``pdf``, ``epub``, ``swift``)."""
    return _REGISTRY.register_layout(
        target_format,
        name,
        extension_name,
        html_theme_name=html_theme_name,
        priority=priority,
    )


def get_layout(target_format: str, name: str) -> Optional[LayoutRegistration]:
    """Return a registered :class:`LayoutRegistration` by format and layout name, or None."""
    return _REGISTRY.get_layout(target_format, name)


def list_layouts(target_format: str | None = None) -> list[LayoutRegistration]:
    """List registered format layouts, optionally filtered by *target_format*."""
    return _REGISTRY.list_layouts(target_format)


def register_renderer(
    target_format: str,
    brand: str,
    extension_name: str,
    *,
    html_theme_name: str | None = None,
    priority: int = 100,
) -> Any:
    """Register a brand-specific target renderer (``html``, ``pdf``, ``epub``, ``swift``)."""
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


_NONE_LAYOUT_VALUES = frozenset({"none", "off", "disabled"})
_NONE_LAYOUT_SENTINEL = "__NONE__"


def _resolve_layout_override(
    target_format: str,
    raw: Any,
    *,
    declared_extensions: Optional[list[str]] = None,
) -> Optional[str]:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    low = text.lower()
    if low in _NONE_LAYOUT_VALUES:
        return _NONE_LAYOUT_SENTINEL
    reg = _REGISTRY.get_layout(target_format, low)
    if reg is not None:
        return reg.extension_name
    if "." not in text and not text.startswith("doxtr_"):
        cand = f"doxtr_{target_format}_layout_{text}"
        if (
            cand in (declared_extensions or ())
            or cand in sys.modules
            or _module_available(cand)
        ):
            return cand
    return text


def _find_declared_layout(
    extensions: list[str],
    target_format: str,
    brand: str,
    default_layout: str = "atlas",
    *,
    user_declared: Optional[list[str]] = None,
) -> Optional[str]:
    """Return an explicitly configured custom/layout/core extension for *target_format*, if any."""
    prefix = f"doxtr_{target_format}_layout_"
    core_ext = f"{prefix}core"
    brand_ext = f"{prefix}{brand}"
    default_ext = f"{prefix}{default_layout}"
    # Custom/user layouts take highest precedence over default/brand layouts.
    for ext in extensions:
        if ext.startswith(prefix) and ext not in {core_ext, brand_ext, default_ext}:
            return ext
    if default_layout != "core" and default_ext in extensions:
        return default_ext
    if brand_ext in extensions:
        return brand_ext
    if user_declared and core_ext in user_declared:
        return core_ext
    return None


def _resolve_layout_for_brand(
    app: Any,
    target_format: str,
    brand: str,
    default_layout: str = "atlas",
    custom_ext: Optional[str] = None,
    *,
    autoload: bool = True,
    declared_extensions: Optional[list[str]] = None,
    user_declared: Optional[list[str]] = None,
) -> Optional[str]:
    """Pick custom/user layout -> brand/default_layout (if autoload/declared) -> atlas safety net -> core fallback."""
    tried: set[str] = set()

    def _attempt(ext_name: Optional[str]) -> bool:
        if not ext_name or ext_name in tried:
            return False
        tried.add(ext_name)
        return _try_setup_extension(app, ext_name)

    if custom_ext == _NONE_LAYOUT_SENTINEL:
        return None
    if custom_ext:
        if _attempt(custom_ext):
            return custom_ext

    declared = _find_declared_layout(
        declared_extensions or [],
        target_format,
        brand,
        default_layout,
        user_declared=user_declared,
    )
    if declared and _attempt(declared):
        return declared

    if autoload:
        reg = _REGISTRY.get_renderer(target_format, brand)
        if reg and _attempt(reg.extension_name):
            return reg.extension_name

        eff_layout = str(default_layout or "atlas").strip().lower()
        if eff_layout and eff_layout != "core":
            layout_reg = _REGISTRY.get_layout(target_format, eff_layout)
            if layout_reg and _attempt(layout_reg.extension_name):
                return layout_reg.extension_name
            layout_conv = f"doxtr_{target_format}_layout_{eff_layout}"
            if _attempt(layout_conv):
                return layout_conv

        convention_ext = f"doxtr_{target_format}_layout_{brand}"
        if brand != "core" and _attempt(convention_ext):
            return convention_ext

        if eff_layout not in {"core", "atlas"}:
            atlas_reg = _REGISTRY.get_layout(target_format, "atlas")
            if atlas_reg and _attempt(atlas_reg.extension_name):
                return atlas_reg.extension_name
            if _attempt(f"doxtr_{target_format}_layout_atlas"):
                return f"doxtr_{target_format}_layout_atlas"

    core_reg = _REGISTRY.get_layout(target_format, "core") or _REGISTRY.get_renderer(target_format, "core")
    if core_reg and _attempt(core_reg.extension_name):
        return core_reg.extension_name

    core_fallback = f"doxtr_{target_format}_layout_core"
    if _attempt(core_fallback):
        return core_fallback
    return None


_HTML_THEME_EXTENSION_MAP: dict[str, str] = {
    "doxtr_core": "doxtr_html_layout_core",
    "doxtr_html_layout_core": "doxtr_html_layout_core",
    "doxtr_atlas": "doxtr_html_layout_atlas",
    "doxtr_html_layout_atlas": "doxtr_html_layout_atlas",
    "atlas": "doxtr_html_layout_atlas",
    "doxtr_grid": "doxtr_html_layout_grid",
    "doxtr_html_layout_grid": "doxtr_html_layout_grid",
    "grid": "doxtr_html_layout_grid",
    "doxtr_lcars": "doxtr_html_layout_lcars",
    "doxtr_html_layout_lcars": "doxtr_html_layout_lcars",
    "lcars": "doxtr_html_layout_lcars",
}
_EPUB_THEME_EXTENSION_MAP: dict[str, str] = {
    "doxtr_epub_core": "doxtr_epub_layout_core",
    "doxtr_epub_layout_core": "doxtr_epub_layout_core",
    "doxtr_epub_atlas": "doxtr_epub_layout_atlas",
    "doxtr_epub_layout_atlas": "doxtr_epub_layout_atlas",
    "doxtr_epub_grid": "doxtr_epub_layout_grid",
    "doxtr_epub_layout_grid": "doxtr_epub_layout_grid",
    "doxtr_epub_lcars": "doxtr_epub_layout_lcars",
    "doxtr_epub_layout_lcars": "doxtr_epub_layout_lcars",
}


_BUILTIN_SPHINX_THEMES = frozenset(
    {
        "basic",
        "alabaster",
        "classic",
        "sphinxdoc",
        "scrolls",
        "agogo",
        "traditional",
        "nature",
        "haiku",
        "pyramid",
        "bizstyle",
        "epub",
        "pydata_sphinx_theme",
    }
)


def _theme_name_to_extension(target_format: str, theme_name: str) -> Optional[str]:
    if not theme_name or theme_name in _BUILTIN_SPHINX_THEMES:
        return None
    if target_format == "html" and theme_name in _HTML_THEME_EXTENSION_MAP:
        return _HTML_THEME_EXTENSION_MAP[theme_name]
    if target_format == "epub" and theme_name in _EPUB_THEME_EXTENSION_MAP:
        return _EPUB_THEME_EXTENSION_MAP[theme_name]
    for (fmt, _name), reg in _REGISTRY._layouts.items():
        if fmt == target_format and reg.html_theme_name == theme_name:
            return reg.extension_name
    try:
        eps = importlib_metadata.entry_points(group="sphinx.html_themes")
        for ep in eps:
            if ep.name == theme_name:
                mod_name = ep.value.split(":", 1)[0].strip()
                if mod_name.startswith(f"doxtr_{target_format}_layout_"):
                    return mod_name
    except Exception:
        pass
    return None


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


def _autoload_layouts(
    app: Any,
    brand_name: str,
    default_layout: str,
) -> tuple[str | None, str | None, str | None]:
    """Load HTML, PDF, EPUB, and custom target layouts from config/brand/registry."""
    cfg = getattr(app, "config", None)
    raw_cfg = getattr(cfg, "_raw_config", None) or {}
    overrides = getattr(cfg, "_overrides", None) or {}

    def _cfg_val(key: str, default: Any = None) -> Any:
        if key in overrides:
            return overrides[key]
        if key in raw_cfg:
            return raw_cfg[key]
        return getattr(cfg, key, default)

    user_declared = list(
        raw_cfg.get("extensions") or getattr(cfg, "extensions", None) or []
    )
    declared_exts = list(user_declared)
    # Include already-loaded extensions (except core) so setup() order never hides custom layouts
    for loaded_ext in getattr(app, "extensions", {}) or {}:
        if loaded_ext not in declared_exts:
            declared_exts.append(loaded_ext)

    autoload = _cfg_val("doxtr_autoload_layouts", True)
    global_layout_raw = _cfg_val("doxtr_layout", None)

    html_raw = _cfg_val("doxtr_html_layout", None)
    html_override = _resolve_layout_override("html", html_raw, declared_extensions=declared_exts)
    if not html_override:
        cfg_html_theme = str(getattr(cfg, "html_theme", "") or "").strip()
        raw_html_theme = str(
            overrides.get("html_theme")
            or raw_cfg.get("html_theme")
            or ("" if cfg_html_theme == "alabaster" else cfg_html_theme)
        ).strip()
        html_override = _theme_name_to_extension("html", raw_html_theme)
    if not html_override and global_layout_raw:
        html_override = _resolve_layout_override("html", global_layout_raw, declared_extensions=declared_exts)

    pdf_raw = _cfg_val("doxtr_pdf_layout", None)
    pdf_override = _resolve_layout_override("pdf", pdf_raw, declared_extensions=declared_exts)
    if not pdf_override and global_layout_raw:
        pdf_override = _resolve_layout_override("pdf", global_layout_raw, declared_extensions=declared_exts)

    epub_raw = _cfg_val("doxtr_epub_layout", None)
    epub_override = _resolve_layout_override("epub", epub_raw, declared_extensions=declared_exts)
    if not epub_override:
        cfg_epub_theme = str(getattr(cfg, "epub_theme", "") or "").strip()
        raw_epub_theme = str(
            overrides.get("epub_theme")
            or raw_cfg.get("epub_theme")
            or ("" if cfg_epub_theme == "epub" else cfg_epub_theme)
        ).strip()
        epub_override = _theme_name_to_extension("epub", raw_epub_theme)
    if not epub_override and global_layout_raw:
        epub_override = _resolve_layout_override("epub", global_layout_raw, declared_extensions=declared_exts)

    loaded_html = _resolve_layout_for_brand(
        app,
        "html",
        brand_name,
        default_layout,
        custom_ext=html_override,
        autoload=bool(autoload),
        declared_extensions=declared_exts,
        user_declared=user_declared,
    )
    loaded_pdf = _resolve_layout_for_brand(
        app,
        "pdf",
        brand_name,
        default_layout,
        custom_ext=pdf_override,
        autoload=bool(autoload),
        declared_extensions=declared_exts,
        user_declared=user_declared,
    )
    loaded_epub = _resolve_layout_for_brand(
        app,
        "epub",
        brand_name,
        default_layout,
        custom_ext=epub_override,
        autoload=bool(autoload),
        declared_extensions=declared_exts,
        user_declared=user_declared,
    )

    # Also auto-load any other registered target formats (e.g. swift in future)
    extra_targets = {fmt for (fmt, _b) in _REGISTRY._renderers} | {
        fmt for (fmt, _n) in _REGISTRY._layouts
    }
    for fmt in sorted(extra_targets):
        if fmt in {"html", "pdf", "epub"}:
            continue
        fmt_override = (
            _resolve_layout_override(fmt, global_layout_raw, declared_extensions=declared_exts)
            if global_layout_raw
            else None
        )
        _resolve_layout_for_brand(
            app,
            fmt,
            brand_name,
            default_layout,
            custom_ext=fmt_override,
            autoload=bool(autoload),
            declared_extensions=declared_exts,
            user_declared=user_declared,
        )

    return loaded_html, loaded_pdf, loaded_epub


def autoload_configured_layouts(app: Any) -> None:
    """Auto-load layouts when ``doxtr_layout`` / ``doxtr_*_layout`` is configured directly with ``doxtr_theme_core``."""
    cfg = getattr(app, "config", None)
    raw_cfg = getattr(cfg, "_raw_config", None) or {}
    overrides = getattr(cfg, "_overrides", None) or {}
    layout_keys = ("doxtr_layout", "doxtr_html_layout", "doxtr_pdf_layout", "doxtr_epub_layout")
    if not any((raw_cfg.get(k) or overrides.get(k)) for k in layout_keys):
        return
    if _get_app_set(app, "_doxtr_active_brand_setups"):
        return
    spec = get_active_theme(cfg)
    _autoload_layouts(
        app,
        spec.name,
        str(getattr(spec, "default_layout", "atlas") or "atlas").strip().lower(),
    )


def autoload_image_theming_sidecar(app: Any) -> list[str]:
    """Auto-load installed ``doxtr.image_theming`` sidecar extensions unless disabled."""
    cfg = getattr(app, "config", None)
    raw_cfg = getattr(cfg, "_raw_config", None) or {}
    overrides = getattr(cfg, "_overrides", None) or {}
    if "doxtr_external_image_theming" in overrides:
        enabled_raw = overrides["doxtr_external_image_theming"]
    elif "doxtr_external_image_theming" in raw_cfg:
        enabled_raw = raw_cfg["doxtr_external_image_theming"]
    else:
        enabled_raw = getattr(cfg, "doxtr_external_image_theming", True)

    from .colors import to_bool

    if not to_bool(enabled_raw, default=True):
        return []

    candidates: list[str] = []
    try:
        eps = importlib_metadata.entry_points(group="doxtr.image_theming")
        for ep in eps:
            mod_name = ep.value.split(":", 1)[0].strip()
            if mod_name and mod_name not in candidates:
                candidates.append(mod_name)
    except Exception as exc:
        logger.warning("[Doxtr Theme Core] Could not query 'doxtr.image_theming' entry points: %s", exc)

    if not candidates and _module_available("doxtr_image_theme"):
        candidates.append("doxtr_image_theme")

    loaded: list[str] = []
    loaded_exts = getattr(app, "extensions", {}) or {}
    for mod_name in candidates:
        if mod_name in loaded_exts:
            continue
        try:
            app.setup_extension(mod_name)
            loaded.append(mod_name)
        except Exception as exc:
            logger.warning(
                "[Doxtr Theme Core] Could not load image-theming sidecar '%s': %s",
                mod_name,
                exc,
            )
    return loaded


def setup_brand_theme(app: Any, brand_name: str) -> dict[str, Any]:
    """Orchestrate loading shared core + brand/user HTML, PDF & EPUB layouts cleanly."""
    active_setups = _get_app_set(app, "_doxtr_active_brand_setups")
    if brand_name in active_setups:
        return {
            "brand": brand_name,
            "html_layout": None,
            "pdf_layout": None,
            "epub_layout": None,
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

        spec = _REGISTRY.get_brand(brand_name) or DEFAULT_CORE_THEME_SPEC
        default_layout = str(getattr(spec, "default_layout", "atlas") or "atlas").strip().lower()
        loaded_html, loaded_pdf, loaded_epub = _autoload_layouts(app, brand_name, default_layout)

        return {
            "brand": brand_name,
            "html_layout": loaded_html,
            "pdf_layout": loaded_pdf,
            "epub_layout": loaded_epub,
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

    prefix = f"doxtr_{target_format}_layout_"
    loaded_exts = getattr(app, "extensions", {}) or {}
    default_layout = str(getattr(spec, "default_layout", "atlas") or "atlas").strip().lower()
    brand_reg = _REGISTRY.get_renderer(target_format, spec.name)
    layout_reg = (
        _REGISTRY.get_layout(target_format, default_layout)
        if default_layout and default_layout != "core"
        else None
    )
    atlas_reg = (
        _REGISTRY.get_layout(target_format, "atlas")
        if default_layout not in {"core", "atlas"}
        else None
    )
    core_reg = _REGISTRY.get_layout(target_format, "core") or _REGISTRY.get_renderer(target_format, "core")

    reg_by_ext: dict[str, Any] = {}
    for (fmt, _n), reg in _REGISTRY._layouts.items():
        if fmt == target_format:
            reg_by_ext[reg.extension_name] = reg
    for (fmt, _b), reg in _REGISTRY._renderers.items():
        if fmt == target_format:
            reg_by_ext[reg.extension_name] = reg

    layout_key = f"doxtr_{target_format}_layout"
    raw_override = (
        raw_cfg.get(layout_key)
        or overrides.get(layout_key)
        or getattr(config, layout_key, None)
        or raw_cfg.get("doxtr_layout")
        or overrides.get("doxtr_layout")
        or getattr(config, "doxtr_layout", None)
    )
    resolved_override = _resolve_layout_override(target_format, raw_override)
    if resolved_override == _NONE_LAYOUT_SENTINEL:
        return
    if resolved_override and resolved_override in loaded_exts:
        reg_override = reg_by_ext.get(resolved_override)
        if reg_override and reg_override.html_theme_name:
            setattr(config, attr_name, reg_override.html_theme_name)
            return
        if resolved_override.startswith(prefix):
            return

    allowed_loaded = {f"{prefix}core", f"{prefix}{spec.name}", f"{prefix}{default_layout}"}
    if brand_reg:
        allowed_loaded.add(brand_reg.extension_name)
    if layout_reg:
        allowed_loaded.add(layout_reg.extension_name)
    if atlas_reg:
        allowed_loaded.add(f"{prefix}atlas")
        allowed_loaded.add(atlas_reg.extension_name)
    if core_reg:
        allowed_loaded.add(core_reg.extension_name)

    if any(ext.startswith(prefix) and ext not in allowed_loaded for ext in loaded_exts):
        return

    autoload = bool(getattr(config, "doxtr_autoload_layouts", True))
    chosen_reg = None
    if autoload:
        if brand_reg and brand_reg.extension_name in loaded_exts:
            chosen_reg = brand_reg
        elif layout_reg and layout_reg.extension_name in loaded_exts:
            chosen_reg = layout_reg
        elif atlas_reg and atlas_reg.extension_name in loaded_exts:
            chosen_reg = atlas_reg
        elif core_reg and core_reg.extension_name in loaded_exts:
            chosen_reg = core_reg
        elif brand_reg and _module_available(brand_reg.extension_name):
            chosen_reg = brand_reg
        elif layout_reg and _module_available(layout_reg.extension_name):
            chosen_reg = layout_reg
        elif atlas_reg and _module_available(atlas_reg.extension_name):
            chosen_reg = atlas_reg
        elif core_reg and _module_available(core_reg.extension_name):
            chosen_reg = core_reg
    else:
        if core_reg and (
            core_reg.extension_name in loaded_exts or _module_available(core_reg.extension_name)
        ):
            chosen_reg = core_reg
    if chosen_reg and chosen_reg.html_theme_name:
        setattr(config, attr_name, chosen_reg.html_theme_name)


def apply_brand_to_config(app: Any, config: Any) -> None:
    """Populate semantic palette, dark palette, and PDF theme defaults from active brand.

    Runs early in ``config-inited`` (priority 800, BEFORE ``doxtr_pdf_layout_core``
    at priority 900) so:
    1. A custom ``-user`` PDF or HTML layout automatically inherits the active
       brand's colors and fonts.
    2. A brand theme using ``doxtr_pdf_layout_core`` fallback automatically gets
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
