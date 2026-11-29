"""AI agent style guidance helper for authors and LLM tooling."""

from __future__ import annotations

from typing import Optional

from .spec import ThemeSpec

CORE_AI_STYLE_GUIDANCE = """# Doxtr Theme Core — AI Authoring Style Guidance

- **Color tokens over raw hex**: Use semantic `dd:` expressions (`dd:primary`, `dd:secondary`, `dd:info`, `dd:success`, `dd:warning`, `dd:danger`, `dd:page`) or `var(--dd-*)` CSS custom properties in HTML overrides so light and dark builds adapt automatically.
- **Accessibility**: Maintain at least **4.5:1** contrast for body text and **3:1** for large headings and UI boundaries in both light and dark modes. Verify derived colors with `dd:<bg>:contrast:fg:<key>`.
- **Dual-mode builds**: Provide matching `_dark` SVG/diagram assets (e.g., `arch.drawio` + `arch_dark.drawio`, `diagram.svg` + `diagram_dark.svg`) rather than relying on pixel inversion for colored artwork.
- **Boxes & callouts**: Prefer `.. stylebox:: <variant>` (with `:title:` and optional `:tone:`) over bespoke HTML/LaTeX environments so pages render cleanly in HTML, PDF, and Confluence.
- **Typography**: Respect the active `FontSpec` serif/sans/mono hierarchy and keep table widths compact or tagged cleanly so PDF tables never overflow margins.
"""


def format_brand_guidance(spec: ThemeSpec) -> str:
    """Build combined core + brand style guidance markdown."""
    lp = spec.light
    dp = spec.dark
    sections = [
        CORE_AI_STYLE_GUIDANCE.strip(),
        f"## Active Brand: {spec.branding.display_name} (`{spec.name}`)",
        "",
        "### Light Palette",
        f"- primary: `{lp.primary}`, secondary: `{lp.secondary}`, accent: `{lp.accent or lp.primary}`",
        f"- page: `{lp.page}`, surface: `{lp.surface or lp.page}`, text: `{lp.text or '#0F172A'}`",
        f"- semantic: info `{lp.info}`, success `{lp.success}`, warning `{lp.warning}`, danger `{lp.danger}`",
    ]
    if dp is not None:
        sections.extend(
            [
                "",
                "### Dark Palette",
                f"- primary: `{dp.primary}`, secondary: `{dp.secondary}`, accent: `{dp.accent or dp.primary}`",
                f"- page: `{dp.page}`, surface: `{dp.surface or dp.page}`, text: `{dp.text or '#DBDBDB'}`",
            ]
        )
    sections.extend(
        [
            "",
            "### Typography",
            f"- Body: `{spec.fonts.main_font}` / `{spec.fonts.css_body_stack}`",
            f"- Sans: `{spec.fonts.sans_font}` / `{spec.fonts.css_heading_stack}`",
            f"- Mono: `{spec.fonts.mono_font}` / `{spec.fonts.css_mono_stack}`",
        ]
    )
    if spec.ai_guidance.strip():
        sections.extend(["", "### Brand Notes", spec.ai_guidance.strip()])
    return "\n".join(sections) + "\n"


def get_ai_style_guidance(brand: Optional[str] = None) -> str:
    """Return AI authoring style guidance for *brand* (or core defaults)."""
    from .orchestrator import get_brand_theme

    spec = get_brand_theme(brand or "core")
    if spec is None:
        return CORE_AI_STYLE_GUIDANCE
    return format_brand_guidance(spec)
