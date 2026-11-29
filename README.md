# doxtr-theme-core

Universal multi-target theme foundation for the `doxtr` Sphinx ecosystem.

Provides shared primitives for HTML (`doxtr-html-theme-core`), PDF (`doxtr-pdf-theme-core`), brand suites (`doxtr-theme-aubergine`), Confluence, and future EPUB / Swift renderers:

- Typed `ThemeSpec`, `ColorPalette`, `FontSpec`, and `BrandConfig` contracts
- `dd:` dynamic color expression engine + WCAG AA/AAA contrast helpers + CSS token emission
- Unified light/dark mode state (`doxtr_color_scheme` / `doxtr_dark_mode`) and `_dark` asset swapping
- Unified font registration (`LaTeX` + `@font-face` CSS stacks)
- Universal `.. stylebox::` directive (HTML, LaTeX, Confluence)
- Brand-to-renderer orchestration with automatic `-core` fallback and `-user` renderer compatibility
- AI authoring agent style guidance (`get_ai_style_guidance`)
