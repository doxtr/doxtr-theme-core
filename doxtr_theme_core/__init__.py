"""Universal theme core for Doxtr (palettes, color DSL, dark mode, fonts, stylebox, brand orchestration)."""

from __future__ import annotations

from typing import Any

from .assets import (
    ASSETS_DIR,
    DEFAULT_ICON_NAME,
    DEFAULT_SMALL_ICON_NAME,
    get_core_asset,
    get_core_assets_dir,
    get_default_icon_path,
)
from .colors import (
    DOXTR_SEMANTIC_PALETTE,
    DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS,
    _RE_SAFE_NAME,
    _adapt_colors_in_dict,
    _compute_adaptation_compression,
    _custom_color_operations,
    _get_contrast_ratio,
    _get_luminance,
    _get_luminance_from_floats,
    _hex_to_rgb,
    _normalize_hex_with_alpha,
    _split_hex_opacity,
    adapt_color_to_page,
    blend_hex,
    compute_dark_palette,
    compute_tinted_surface,
    deep_update,
    enforce_pygments_css_wcag,
    enforce_pygments_latex_wcag,
    ensure_contrast_bg,
    ensure_contrast_fg,
    ensure_contrast_fg_multi,
    ensure_palette_wcag,
    generate_css_tokens,
    get_contrast_ratio,
    get_highest_contrast_color,
    get_safe_filename,
    hex_dark_invert,
    hex_to_cmyk_string,
    hex_to_rgb,
    hex_to_rgb_floats,
    register_color_operation,
    resolve_all_colors,
    resolve_color,
    resolve_container_colors,
    resolve_wcag_palette,
    to_bool,
)
from .confluence import (
    CONFLUENCE_BUILDERS,
    ConfluenceCapabilities,
    PlantUMLConfluencePostTransform,
    build_d2_confluence_macro,
    build_drawio_confluence_macro,
    build_plantuml_confluence_macro,
    convert_plantuml_node_for_confluence,
    copy_image_attributes,
    detect_confluence_capabilities,
    escape_cdata,
    prepare_standalone_svg,
    write_confluence_svg_asset,
)
from .dark_file_swap import (
    DARK_FILE_SWAP_DIRECTIVES_DEFAULT,
    DARK_FILE_SWAP_EXTENSIONS_DEFAULT,
    register_dark_swap_directive,
    swap_dark_includes,
    swap_dark_sources,
)
from .darkmode import (
    get_dark_mode_context,
    get_dark_palette,
    is_dark_mode_active,
    mark_image_dark_ready,
    sync_color_scheme,
)
from .directives import (
    StyleBoxConfluencePostTransform,
    StyleBoxDirective,
    StyleBoxHtmlPostTransform,
)
from .fonts import (
    SYSTEM_CSS_FONTS,
    VALID_FONT_KEYS,
    auto_discover_fonts,
    collect_font_files,
    collect_theme_fonts,
    discover_fonts_in_dir,
    find_unbundled_css_fonts,
    generate_css_font_faces,
    generate_font_features,
    get_registered_fonts,
    inject_font_features,
    parse_css_font_families,
    process_user_font_config,
    register_font_discoverer,
    register_font_families,
    register_font_family,
    register_font_renderer,
    validate_font_files,
)
from .guidance import CORE_AI_STYLE_GUIDANCE, format_brand_guidance, get_ai_style_guidance
from .orchestrator import (
    _ensure_brand_applied,
    activate_brand_theme,
    apply_brand_to_config,
    autoload_configured_layouts,
    autoload_image_theming_sidecar,
    get_active_theme,
    get_brand_theme,
    get_layout,
    has_explicit_brand_config,
    list_brand_themes,
    list_layouts,
    register_brand_theme,
    register_layout,
    register_renderer,
    resolve_active_palette,
    resolve_theme_palettes,
    setup_brand_theme,
)
from .image_theme import (
    ImageThemeContext,
    adapt_fill_and_text_for_mode,
    adapt_series_colors,
    derive_image_theme_context,
    find_dark_source_sibling,
    get_native_image_pairs,
    mark_image_native_handled,
    normalize_hex_color,
    register_native_image_pair,
    resolve_active_image_theme_context,
    resolve_image_reference_backgrounds,
    resolve_image_theme_contexts,
    should_emit_dual_theme_images,
)
from .spec import (
    DEFAULT_CORE_THEME_SPEC,
    BrandConfig,
    ColorPalette,
    FontSpec,
    LayoutRegistration,
    RendererRegistration,
    ThemeRegistry,
    ThemeSpec,
)

__version__ = "0.9.0"

__all__ = [
    "__version__",
    "ASSETS_DIR",
    "DEFAULT_ICON_NAME",
    "DEFAULT_SMALL_ICON_NAME",
    "get_core_assets_dir",
    "get_core_asset",
    "get_default_icon_path",
    "BrandConfig",
    "ColorPalette",
    "DEFAULT_CORE_THEME_SPEC",
    "FontSpec",
    "LayoutRegistration",
    "RendererRegistration",
    "ThemeRegistry",
    "ThemeSpec",
    "DOXTR_SEMANTIC_PALETTE",
    "DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS",
    "compute_dark_palette",
    "ensure_contrast_fg",
    "ensure_contrast_bg",
    "ensure_contrast_fg_multi",
    "ensure_palette_wcag",
    "resolve_wcag_palette",
    "resolve_container_colors",
    "resolve_theme_palettes",
    "resolve_active_palette",
    "enforce_pygments_css_wcag",
    "enforce_pygments_latex_wcag",
    "generate_css_tokens",
    "resolve_color",
    "resolve_all_colors",
    "register_color_operation",
    "get_contrast_ratio",
    "get_highest_contrast_color",
    "blend_hex",
    "compute_tinted_surface",
    "hex_dark_invert",
    "hex_to_rgb",
    "hex_to_rgb_floats",
    "hex_to_cmyk_string",
    "adapt_color_to_page",
    "deep_update",
    "to_bool",
    "get_safe_filename",
    "is_dark_mode_active",
    "get_dark_palette",
    "get_dark_mode_context",
    "mark_image_dark_ready",
    "sync_color_scheme",
    "ImageThemeContext",
    "normalize_hex_color",
    "resolve_image_reference_backgrounds",
    "derive_image_theme_context",
    "resolve_image_theme_contexts",
    "resolve_active_image_theme_context",
    "adapt_fill_and_text_for_mode",
    "adapt_series_colors",
    "should_emit_dual_theme_images",
    "register_native_image_pair",
    "mark_image_native_handled",
    "get_native_image_pairs",
    "find_dark_source_sibling",
    "autoload_image_theming_sidecar",
    "register_dark_swap_directive",
    "swap_dark_sources",
    "swap_dark_includes",
    "DARK_FILE_SWAP_DIRECTIVES_DEFAULT",
    "DARK_FILE_SWAP_EXTENSIONS_DEFAULT",
    "register_font_family",
    "register_font_families",
    "get_registered_fonts",
    "register_font_renderer",
    "register_font_discoverer",
    "generate_css_font_faces",
    "generate_font_features",
    "inject_font_features",
    "process_user_font_config",
    "auto_discover_fonts",
    "discover_fonts_in_dir",
    "collect_theme_fonts",
    "collect_font_files",
    "validate_font_files",
    "parse_css_font_families",
    "find_unbundled_css_fonts",
    "SYSTEM_CSS_FONTS",
    "VALID_FONT_KEYS",
    "StyleBoxDirective",
    "StyleBoxHtmlPostTransform",
    "StyleBoxConfluencePostTransform",
    "CONFLUENCE_BUILDERS",
    "ConfluenceCapabilities",
    "PlantUMLConfluencePostTransform",
    "detect_confluence_capabilities",
    "build_plantuml_confluence_macro",
    "build_drawio_confluence_macro",
    "build_d2_confluence_macro",
    "convert_plantuml_node_for_confluence",
    "copy_image_attributes",
    "escape_cdata",
    "prepare_standalone_svg",
    "write_confluence_svg_asset",
    "CORE_AI_STYLE_GUIDANCE",
    "format_brand_guidance",
    "get_ai_style_guidance",
    "register_brand_theme",
    "get_brand_theme",
    "list_brand_themes",
    "get_active_theme",
    "has_explicit_brand_config",
    "activate_brand_theme",
    "register_layout",
    "get_layout",
    "list_layouts",
    "register_renderer",
    "setup_brand_theme",
    "add_config_value_if_missing",
    "setup",
]


def add_config_value_if_missing(
    app: Any,
    name: str,
    default: Any,
    rebuild: str = "env",
    types: Any = (),
) -> None:
    """Register a Sphinx config value only if not already registered."""
    values = getattr(getattr(app, "config", None), "values", None)
    if isinstance(values, dict) and name in values:
        return
    try:
        if types:
            app.add_config_value(name, default, rebuild, types=types)
        else:
            app.add_config_value(name, default, rebuild)
    except Exception:
        pass


def setup(app: Any) -> dict[str, Any]:
    """Sphinx extension entry point for ``doxtr_theme_core``."""
    app.add_directive("stylebox", StyleBoxDirective)
    app.add_post_transform(StyleBoxHtmlPostTransform)
    app.add_post_transform(StyleBoxConfluencePostTransform)
    app.add_post_transform(PlantUMLConfluencePostTransform)

    add_config_value_if_missing(app, "doxtr_color_scheme", "auto", "env")
    add_config_value_if_missing(app, "doxtr_dark_mode", False, "env")
    add_config_value_if_missing(app, "doxtr_dark_mode_strategy", "auto", "env")
    add_config_value_if_missing(app, "doxtr_dark_mode_strategy_resolved", "invert", "env")
    add_config_value_if_missing(app, "doxtr_dark_text_color", None, "env")
    add_config_value_if_missing(app, "doxtr_semantic_palette", {}, "env")
    add_config_value_if_missing(app, "doxtr_dark_semantic_palette", {}, "env")
    add_config_value_if_missing(app, "doxtr_resolved_semantic_palette", {}, "env")
    add_config_value_if_missing(app, "doxtr_active_semantic_palette", {}, "env")
    add_config_value_if_missing(app, "doxtr_theme_brand", None, "env")
    add_config_value_if_missing(app, "doxtr_active_brand", None, "env")
    add_config_value_if_missing(app, "doxtr_theme_spec", None, "env")
    add_config_value_if_missing(app, "doxtr_layout", None, "env")
    add_config_value_if_missing(app, "doxtr_html_layout", None, "env")
    add_config_value_if_missing(app, "doxtr_pdf_layout", None, "env")
    add_config_value_if_missing(app, "doxtr_epub_layout", None, "env")
    add_config_value_if_missing(app, "doxtr_autoload_layouts", True, "env")
    add_config_value_if_missing(app, "doxtr_branding", {}, "env")
    add_config_value_if_missing(app, "doxtr_fonts", {}, "env")
    add_config_value_if_missing(app, "doxtr_theme_defaults", {}, "env")
    add_config_value_if_missing(app, "doxtr_enable_dark_file_swap", True, "env")
    add_config_value_if_missing(app, "doxtr_dark_file_swap_directives", {}, "env")
    add_config_value_if_missing(app, "doxtr_dark_file_swap_extensions", None, "env")
    add_config_value_if_missing(app, "doxtr_dark_file_swap_extra_extensions", [], "env")
    add_config_value_if_missing(app, "doxtr_dark_file_swap_exclude", [], "env")
    add_config_value_if_missing(app, "doxtr_image_exclude_patterns", [], "env")
    add_config_value_if_missing(app, "doxtr_wcag_level", 4.5, "env")
    add_config_value_if_missing(app, "doxtr_pygments_wcag_level", None, "env")
    add_config_value_if_missing(app, "doxtr_wcag_color_debug", False, "env")
    add_config_value_if_missing(app, "doxtr_confluence_plugins", {}, "env")
    add_config_value_if_missing(app, "doxtr_confluence_detect_plugins", True, "env")
    add_config_value_if_missing(app, "doxtr_confluence_svg", "auto", "env", types=(str, bool))
    add_config_value_if_missing(app, "doxtr_image_transparent", True, "env")
    add_config_value_if_missing(app, "doxtr_image_reference_bg", None, "env")
    add_config_value_if_missing(app, "doxtr_image_reference_bg_dark", None, "env")
    add_config_value_if_missing(app, "doxtr_image_theme_mode", "respect", "env")
    add_config_value_if_missing(app, "doxtr_external_image_theming", True, "env")
    add_config_value_if_missing(app, "doxtr_external_image_theming_exclude", [], "env")

    app.connect("config-inited", apply_brand_to_config, priority=800)
    app.connect("builder-inited", _ensure_brand_applied, priority=50)
    autoload_configured_layouts(app)
    autoload_image_theming_sidecar(app)

    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
