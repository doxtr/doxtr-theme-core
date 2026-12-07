"""Typed theme specification and multi-renderer registry contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ColorPalette:
    """Semantic light or dark palette shared across HTML, PDF, and future renderers."""

    primary: str = "#183060"
    secondary: str = "#78D8F0"
    info: str = "#60D8F0"
    success: str = "#66D98E"
    warning: str = "#F0A860"
    danger: str = "#E05050"
    page: str = "#FFFFFF"
    text: str | None = None
    text_muted: str | None = None
    surface: str | None = None
    surface_alt: str | None = None
    border: str | None = None
    accent: str | None = None
    extra: dict[str, str] = field(default_factory=dict)

    def to_semantic_dict(self) -> dict[str, str]:
        """Return the ``dd:``-compatible semantic dictionary."""
        out: dict[str, str] = {
            "primary": self.primary,
            "secondary": self.secondary,
            "info": self.info,
            "success": self.success,
            "warning": self.warning,
            "danger": self.danger,
            "page": self.page,
        }
        if self.text:
            out["text"] = self.text
        if self.text_muted:
            out["text_muted"] = self.text_muted
        if self.surface:
            out["surface"] = self.surface
        if self.surface_alt:
            out["surface_alt"] = self.surface_alt
        if self.border:
            out["border"] = self.border
        if self.accent:
            out["accent"] = self.accent
        for k, v in self.extra.items():
            if isinstance(v, str):
                out[k] = v
        return out


@dataclass(frozen=True)
class FontSpec:
    """Universal typography configuration across LaTeX and web targets."""

    main_font: str = "Spectral"
    main_font_options: str = (
        "BoldFont={Spectral SemiBold}, ItalicFont={Spectral Italic}, "
        "BoldItalicFont={Spectral SemiBold Italic}"
    )
    sans_font: str = "Montserrat"
    sans_font_options: str = ""
    mono_font: str = "FiraCode Nerd Font"
    mono_font_options: str = "Scale=MatchLowercase"
    main_font_size: str = "11.5pt"
    css_body_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif"
    css_heading_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif"
    css_mono_stack: str = "ui-monospace, 'Cascadia Mono', 'SFMono-Regular', monospace"
    fonts_dirs: tuple[str, ...] = ()
    registered_families: dict[str, dict[str, Any]] = field(default_factory=dict)
    heading_fonts: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class BrandConfig:
    """Brand identity metadata shared across builders."""

    name: str = "core"
    display_name: str = "Doxtr Core"
    short_name: str = ""
    logo_light: str = ""
    logo_dark: str = ""
    favicon: str = ""
    tagline: str = ""
    footer_text: str = ""
    repository_url: str = ""


@dataclass(frozen=True)
class LayoutRegistration:
    """Describes a format-specific layout engine (e.g. ``core``, ``atlas``, ``user``)."""

    target_format: str  # e.g. 'html', 'pdf', 'epub', 'swift'
    name: str  # e.g. 'core', 'atlas', 'user'
    extension_name: str
    html_theme_name: str | None = None
    priority: int = 100


@dataclass(frozen=True)
class RendererRegistration:
    """Describes a brand-specific output-target renderer override (or future target)."""

    target_format: str  # e.g. 'html', 'pdf', 'epub', 'swift'
    brand: str
    extension_name: str
    html_theme_name: str | None = None
    priority: int = 100


@dataclass(frozen=True)
class ThemeSpec:
    """Complete brand theme specification consumed by target layouts."""

    name: str
    light: ColorPalette = field(default_factory=ColorPalette)
    dark: ColorPalette | None = None
    fonts: FontSpec = field(default_factory=FontSpec)
    branding: BrandConfig = field(default_factory=BrandConfig)
    default_layout: str = "atlas"
    dark_strategy: str = "auto"
    wcag_level: float = 4.5
    ai_guidance: str = ""
    html_options: dict[str, Any] = field(default_factory=dict)
    pdf_defaults: dict[str, Any] = field(default_factory=dict)
    epub_options: dict[str, Any] = field(default_factory=dict)
    swift_options: dict[str, Any] = field(default_factory=dict)
    pygments_style: str | None = None
    pygments_dark_style: str | None = None


class ThemeRegistry:
    """Central registry for brand specs, format layouts, and optional brand renderers."""

    def __init__(self) -> None:
        self._brands: dict[str, ThemeSpec] = {}
        self._layouts: dict[tuple[str, str], LayoutRegistration] = {}
        self._renderers: dict[tuple[str, str], RendererRegistration] = {}

    def register_brand(self, spec: ThemeSpec) -> ThemeSpec:
        self._brands[spec.name] = spec
        return spec

    def get_brand(self, name: str) -> ThemeSpec | None:
        return self._brands.get(name)

    def list_brands(self) -> list[str]:
        return sorted(self._brands)

    def register_layout(
        self,
        target_format: str,
        name: str,
        extension_name: str,
        *,
        html_theme_name: str | None = None,
        priority: int = 100,
    ) -> LayoutRegistration:
        reg = LayoutRegistration(
            target_format=target_format.lower(),
            name=name.lower(),
            extension_name=extension_name,
            html_theme_name=html_theme_name,
            priority=priority,
        )
        self._layouts[(reg.target_format, reg.name)] = reg
        return reg

    def get_layout(self, target_format: str, name: str) -> LayoutRegistration | None:
        return self._layouts.get((target_format.lower(), name.lower()))

    def list_layouts(self, target_format: str | None = None) -> list[LayoutRegistration]:
        items = list(self._layouts.values())
        if target_format is not None:
            fmt = target_format.lower()
            items = [item for item in items if item.target_format == fmt]
        return sorted(items, key=lambda item: (item.target_format, item.priority, item.name))

    def register_renderer(
        self,
        target_format: str,
        brand: str,
        extension_name: str,
        *,
        html_theme_name: str | None = None,
        priority: int = 100,
    ) -> RendererRegistration:
        reg = RendererRegistration(
            target_format=target_format.lower(),
            brand=brand.lower(),
            extension_name=extension_name,
            html_theme_name=html_theme_name,
            priority=priority,
        )
        self._renderers[(reg.target_format, reg.brand)] = reg
        return reg

    def get_renderer(self, target_format: str, brand: str) -> RendererRegistration | None:
        return self._renderers.get((target_format.lower(), brand.lower()))


DEFAULT_CORE_THEME_SPEC = ThemeSpec(
    name="core",
    light=ColorPalette(
        primary="#183060",
        secondary="#78D8F0",
        info="#60D8F0",
        success="#66D98E",
        warning="#F0A860",
        danger="#E05050",
        page="#FFFFFF",
        text="#0F172A",
        text_muted="#475569",
        surface="#F8FAFC",
        surface_alt="#EEF2F7",
        border="#CBD5E1",
        accent="#1E3A8A",
    ),
    dark=ColorPalette(
        primary="#78B4F0",
        secondary="#4DB8D8",
        info="#60C8E8",
        success="#5EC882",
        warning="#F0B068",
        danger="#EE7070",
        page="#242424",
        text="#DBDBDB",
        text_muted="#A3A3A3",
        surface="#2D2D2D",
        surface_alt="#363636",
        border="#454545",
        accent="#8EC2FA",
    ),
    fonts=FontSpec(),
    branding=BrandConfig(name="core", display_name="Doxtr Core"),
    default_layout="core",
)
