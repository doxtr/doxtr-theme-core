# doxtr-theme-core

Universal multi-target theme foundation for the `doxtr` Sphinx ecosystem.

Provides shared primitives for HTML (`doxtr-html-layout-core`, `doxtr-html-layout-atlas`), PDF (`doxtr-pdf-layout-core`, `doxtr-pdf-layout-atlas`), EPUB (`doxtr-epub-layout-core`, `doxtr-epub-layout-atlas`), brand suites (`doxtr-theme-aubergine`, `doxtr-theme-solarized`), Confluence, and future renderers:

- Typed `ThemeSpec`, `ColorPalette`, `FontSpec`, `BrandConfig`, and `LayoutRegistration` contracts
- `dd:` dynamic color expression engine + WCAG AA/AAA contrast helpers + CSS token emission
- Unified light/dark mode state (`doxtr_color_scheme` / `doxtr_dark_mode`) and `_dark` asset swapping
- Unified font registration (`LaTeX` + `@font-face` CSS stacks)
- Universal `.. stylebox::` directive (HTML, LaTeX, Confluence)
- Two-axis brand-to-layout orchestration (`setup_brand_theme`, `activate_brand_theme`, `doxtr_layout`, `doxtr_<fmt>_layout`) with automatic `atlas` safety-net fallback for new themes, `-core` structural fallback, and `-user` layout compatibility
- AI authoring agent style guidance (`get_ai_style_guidance`)

## Loading Themes & Layouts

`doxtr-theme-core` cleanly separates **color/typography themes** (`doxtr-theme-*`) from **format layouts** (`doxtr-{html,pdf,epub}-layout-*`):

- **Single-format auto-loading (`html_theme` / `epub_theme`)**:
  ```python
  # conf.py — standalone layout in neutral Core colors
  html_theme = "doxtr_atlas"           # or "doxtr_core"
  epub_theme = "doxtr_epub_atlas"      # or "doxtr_epub_core"
  ```
- **Multi-format brand suite (`extensions`)** (needed when PDF/LaTeX output is also built, because Sphinx only auto-loads HTML/EPUB themes from `html_theme` / `epub_theme`):
  ```python
  extensions = ["doxtr_theme_aubergine"]  # or ["doxtr_theme_solarized"]
  ```

## Mixing & Matching Layouts per Format

Use independent layout packages for HTML, PDF, and EPUB in `conf.py`:

```python
# PyData HTML + Atlas PDF + Core EPUB
extensions = ["doxtr_pdf_layout_atlas"]
html_theme = "pydata_sphinx_theme"
epub_theme = "doxtr_epub_core"
```

Or select/override layouts globally or per format on top of a brand suite:

```python
extensions = ["doxtr_theme_aubergine"]
doxtr_layout = "core"                  # override all formats to Core layout
# Or per-format overrides:
doxtr_html_layout = "atlas"            # or "doxtr_html_layout_core" / "none"
doxtr_pdf_layout = "core"
doxtr_epub_layout = "core"
```

## Sharing One Color Theme Across Different Layouts

Because color palettes and typography live cleanly in `doxtr-theme-core`, different HTML, PDF, and EPUB layouts automatically share the same light/dark colors and `dd:` expressions:

```python
# Core HTML + Atlas PDF + Core EPUB, all styled with your brand colors
extensions = ["doxtr_theme_core", "doxtr_pdf_layout_atlas"]
html_theme = "doxtr_core"
epub_theme = "doxtr_epub_core"
doxtr_semantic_palette = {
    "primary": "#0F4C81",
    "secondary": "#1D4ED8",
    "accent": "#EA580C",
    "dark": {"primary": "#93C5FD", "page": "#0F172A"},
}
```

Or share a reusable `ThemeSpec` brand (such as `doxtr_theme_aubergine` or `doxtr_theme_solarized`) while picking different layouts per format (`html_theme = "doxtr_core"`, `extensions = ["doxtr_theme_aubergine", "doxtr_pdf_layout_core"]`).

## Preview

Rendered from [doxamples](https://github.com/doxtr/doxamples) with the Core HTML, PDF, and EPUB3 layouts.

- **Live Browseable Showcase (HTML + Downloads):** https://doxtr.github.io/doxtr-theme-core/
  - Direct Downloads: [PDF Light](https://doxtr.github.io/doxtr-theme-core/_static/downloads/doxamples-light.pdf) · [PDF Dark](https://doxtr.github.io/doxtr-theme-core/_static/downloads/doxamples-dark.pdf) · [EPUB3 Adaptive](https://doxtr.github.io/doxtr-theme-core/_static/downloads/doxamples.epub) · [EPUB3 Light](https://doxtr.github.io/doxtr-theme-core/_static/downloads/doxamples-light.epub) · [EPUB3 Dark](https://doxtr.github.io/doxtr-theme-core/_static/downloads/doxamples-dark.epub)

| Light Mode | Dark Mode |
| --- | --- |
| ![Core HTML Light](previews/doxamples-core-html-light.png) | ![Core HTML Dark](previews/doxamples-core-html-dark.png) |
| ![Core EPUB Light](previews/doxamples-core-epub-light.png) | ![Core EPUB Dark](previews/doxamples-core-epub-dark.png) |

- **PDF (Light):** [`previews/doxamples-core-light.pdf`](previews/doxamples-core-light.pdf)
- **PDF (Dark):** [`previews/doxamples-core-dark.pdf`](previews/doxamples-core-dark.pdf)
- **EPUB3 (Auto light/dark):** [`previews/doxamples-core.epub`](previews/doxamples-core.epub)

