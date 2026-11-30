"""Unit and Sphinx integration tests for doxtr-theme-core."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sphinx.application import Sphinx

from doxtr_theme_core import (
    ColorPalette,
    FontSpec,
    ThemeSpec,
    enforce_pygments_css_wcag,
    enforce_pygments_latex_wcag,
    ensure_palette_wcag,
    generate_css_tokens,
    get_active_theme,
    get_ai_style_guidance,
    get_contrast_ratio,
    get_core_asset,
    get_core_assets_dir,
    get_dark_mode_context,
    get_default_icon_path,
    register_brand_theme,
    register_renderer,
    resolve_color,
    setup_brand_theme,
    sync_color_scheme,
)


def test_dd_color_dsl_and_css_token_generation() -> None:
    palette = {"primary": "#183060", "page": "#FFFFFF", "info": "#60D8F0"}
    assert resolve_color("dd:primary", palette, "#FFFFFF", "s", {}, {}, {}, {}) == "#183060"
    assert resolve_color("dd:primary:contrast:fg:page", palette, "#183060", "s", {}, {}, {}, {}).startswith("#")
    css = generate_css_tokens(palette, {"primary": "#78B4F0", "page": "#242424"})
    assert "light-dark(" in css
    assert 'meta[name="color-scheme"][content="dark"]' in css
    assert "--dd-code-bg:" in css
    assert "--dd-code-fg:" in css
    assert "oklab" not in css or "oklch" not in css


def test_wcag_palette_and_pygments_enforcement() -> None:
    import re

    # Light core defaults have low-contrast pastel info/warning; ensure_palette_wcag fixes them
    fixed = ensure_palette_wcag(
        {
            "primary": "#5B21B6",  # already 8.5+:1 on #FAF8FC, must remain unchanged
            "info": "#60D8F0",  # pastel cyan: fails 4.5:1 on white/surface
            "page": "#FFFFFF",
            "surface": "#FAF8FC",
        },
        wcag_level=4.5,
    )
    assert fixed["primary"] == "#5B21B6"
    assert get_contrast_ratio(fixed["info"], "#FFFFFF") >= 4.5
    assert get_contrast_ratio(fixed["info"], "#FAF8FC") >= 4.5

    sample_css = (
        ".highlight { background: #f0f0f0; }\n"
        ".highlight .c { color: #60A0B0; font-style: italic } /* Comment */\n"
        ".highlight .w { color: #BBB } /* Whitespace */\n"
        ".highlight .cs { color: #60A0B0; background-color: #FFF0F0 }\n"
    )
    rewritten_light = enforce_pygments_css_wcag(sample_css, "#FAF8FC", wcag_level=4.5)
    assert "var(--dd-code-bg, var(--dd-surface))" in rewritten_light
    assert "var(--dd-code-fg, var(--dd-text))" in rewritten_light
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", rewritten_light):
        if sel.strip() == ".highlight":
            continue
        bg_m = re.search(r"background-color:\s*(#[0-9A-Fa-f]{3,6})", body)
        bg = bg_m.group(1) if bg_m else "#FAF8FC"
        for fg in re.findall(r"(?<![-\w])color:\s*(#[0-9A-Fa-f]{3,6})", body):
            assert get_contrast_ratio(fg, bg) >= 4.5

    dark_css = (
        ".highlight { background: #272822; color: #F8F8F2 }\n"
        ".highlight .err { color: #ED007E; background-color: #1E0010 }\n"
        ".highlight .k { color: #66D9EF }\n"
    )
    rewritten_dark = enforce_pygments_css_wcag(dark_css, "#1A1721", wcag_level=4.5)
    err_color = re.search(r"\.highlight\s+\.err\s*\{\s*color:\s*(#[0-9A-Fa-f]{6})", rewritten_dark)
    assert err_color is not None
    assert get_contrast_ratio(err_color.group(1), "#1E0010") >= 4.5

    sample_sty = (
        r"\@namedef{PYG@tok@w}{\def\PYG@tc##1{\textcolor[rgb]{0.73,0.73,0.73}{##1}}}" + "\n"
        r"\@namedef{PYG@tok@no}{\def\PYG@tc##1{\textcolor[rgb]{0.38,0.68,0.84}{##1}}}" + "\n"
        r"\@namedef{PYG@tok@cs}{\def\PYG@tc##1{\textcolor[rgb]{0.25,0.50,0.56}{##1}}"
        r"\def\PYG@bc##1{{\setlength{\fboxsep}{0pt}\colorbox[rgb]{1.00,0.94,0.94}{\strut ##1}}}}" + "\n"
    )
    rewritten_sty = enforce_pygments_latex_wcag(sample_sty, "#FAF8FC", wcag_level=4.5)
    for line in rewritten_sty.splitlines():
        cbox = re.search(r"\\colorbox\[rgb\]\{([0-9.]+),([0-9.]+),([0-9.]+)\}", line)
        bg = (
            "#{:02X}{:02X}{:02X}".format(*(int(round(float(x) * 255)) for x in cbox.groups()))
            if cbox
            else "#FAF8FC"
        )
        for tc in re.finditer(r"\\textcolor\[rgb\]\{([0-9.]+),([0-9.]+),([0-9.]+)\}", line):
            fg = "#{:02X}{:02X}{:02X}".format(*(int(round(float(x) * 255)) for x in tc.groups()))
            assert get_contrast_ratio(fg, bg) >= 4.5


def test_sync_color_scheme_and_dark_context() -> None:
    cfg = SimpleNamespace(
        doxtr_color_scheme="dark",
        doxtr_dark_mode=False,
        doxtr_dark_mode_strategy_resolved="invert",
        doxtr_dark_semantic_palette={"primary": "#78B4F0", "page": "#242424"},
        doxtr_dark_text_color="#DBDBDB",
    )
    assert sync_color_scheme(cfg) is True
    assert cfg.doxtr_dark_mode is True
    ctx = get_dark_mode_context(cfg)
    assert ctx["active"] is True
    assert ctx["page_color"] == "#242424"


def test_brand_registration_fallback_to_core_and_ai_guidance(tmp_path: Path) -> None:
    spec = ThemeSpec(
        name="custombrand",
        light=ColorPalette(primary="#224466", page="#FFFFFF"),
        dark=ColorPalette(primary="#88BBEE", page="#1A1D22"),
        fonts=FontSpec(main_font="Ubuntu Serif", sans_font="Ubuntu Sans", mono_font="Ubuntu Mono"),
        ai_guidance="Use crisp contrast for diagrams.",
    )
    register_brand_theme(spec)
    register_renderer("epub", "core", "doxtr_epub_theme_core")

    guidance = get_ai_style_guidance("custombrand")
    assert "#224466" in guidance
    assert "Ubuntu Sans" in guidance
    assert "Use crisp contrast for diagrams." in guidance

    srcdir = tmp_path / "src"
    outdir = tmp_path / "out"
    doctreedir = tmp_path / "doctrees"
    srcdir.mkdir()
    (srcdir / "conf.py").write_text(
        "\n".join(
            [
                "project = 'BrandTest'",
                "extensions = ['doxtr_theme_core']",
                "doxtr_theme_brand = 'custombrand'",
                "doxtr_color_scheme = 'dark'",
            ]
        ),
        encoding="utf-8",
    )
    (srcdir / "index.rst").write_text(
        "Hello\n=====\n\n.. stylebox:: note\n   :title: Brand Box\n\n   Inside box.\n",
        encoding="utf-8",
    )

    app = Sphinx(str(srcdir), str(srcdir), str(outdir), str(doctreedir), buildername="html")
    setup_brand_theme(app, "custombrand")
    assert get_active_theme(app.config).name == "custombrand"
    app.build()
    html = (outdir / "index.html").read_text(encoding="utf-8")
    assert "doxtr-stylebox" in html
    assert "Brand Box" in html


def test_autoload_disabled_falls_back_to_core_and_user_renderer_inherits_brand(
    tmp_path: Path, monkeypatch
) -> None:
    import sys
    from types import ModuleType

    brand = ThemeSpec(
        name="demo",
        light=ColorPalette(primary="#314159", page="#FFFFFF"),
        dark=ColorPalette(primary="#99C2FF", page="#111317"),
        fonts=FontSpec(main_font="Ubuntu", sans_font="Ubuntu", mono_font="Ubuntu Mono"),
    )
    register_brand_theme(brand)
    register_renderer("html", "demo", "doxtr_html_theme_demo", html_theme_name="doxtr_demo")
    register_renderer("pdf", "demo", "doxtr_pdf_theme_demo")

    # Provide mock core, brand, and -user renderers importable on sys.modules
    core_html_mod = ModuleType("doxtr_html_theme_core")
    core_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_pdf_mod = ModuleType("doxtr_pdf_theme_core")
    core_pdf_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_mod = ModuleType("doxtr_theme_demo")
    brand_mod.setup = lambda app: setup_brand_theme(app, "demo")  # type: ignore[attr-defined]
    brand_html_mod = ModuleType("doxtr_html_theme_demo")
    brand_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    user_html_mod = ModuleType("doxtr_html_theme_user")
    user_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    user_pdf_mod = ModuleType("doxtr_pdf_theme_user")
    user_pdf_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "doxtr_html_theme_core", core_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_theme_core", core_pdf_mod)
    monkeypatch.setitem(sys.modules, "doxtr_theme_demo", brand_mod)
    monkeypatch.setitem(sys.modules, "doxtr_html_theme_demo", brand_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_html_theme_user", user_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_theme_user", user_pdf_mod)

    # 1) doxtr_autoload_renderers = False -> falls back to core HTML & PDF renderers
    src1 = tmp_path / "src1"
    out1 = tmp_path / "out1"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        "project = 'T1'\nextensions = ['doxtr_theme_demo']\ndoxtr_autoload_renderers = False\n"
        "html_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("T1\n==\n", encoding="utf-8")
    app1 = Sphinx(str(src1), str(src1), str(out1), str(tmp_path / "dt1"), buildername="html")
    assert "doxtr_html_theme_core" in app1.extensions
    assert "doxtr_pdf_theme_core" in app1.extensions
    assert "doxtr_html_theme_demo" not in app1.extensions

    # 2) Explicit -user renderers inherit brand palette & fonts without brand overwrite
    src2 = tmp_path / "src2"
    out2 = tmp_path / "out2"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "project = 'T2'\nextensions = ['doxtr_theme_demo', 'doxtr_html_theme_user', 'doxtr_pdf_theme_user']\n"
        "html_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("T2\n==\n", encoding="utf-8")
    app2 = Sphinx(str(src2), str(src2), str(out2), str(tmp_path / "dt2"), buildername="html")
    res2 = setup_brand_theme(app2, "demo")
    assert res2["html_renderer"] == "doxtr_html_theme_user"
    assert res2["pdf_renderer"] == "doxtr_pdf_theme_user"
    assert "doxtr_html_theme_demo" not in app2.extensions
    assert app2.config.doxtr_resolved_semantic_palette["primary"] == "#314159"
    assert app2.config.doxtr_theme_defaults["semantic_palette"]["primary"] == "#314159"
    assert app2.config.doxtr_theme_defaults["globals"]["light"]["sans_font"] == "Ubuntu"


def test_core_shared_icons_available() -> None:
    assets_dir = get_core_assets_dir()
    assert assets_dir.is_dir()

    icon = get_default_icon_path()
    assert icon.name == "doxtr_icon.png"
    assert icon.is_file()

    small_icon = get_default_icon_path(small=True)
    assert small_icon.name == "doxtr_icon_small.png"
    assert small_icon.is_file()

    assert get_core_asset("doxtr_icon_small.png") == small_icon.resolve()


def test_epub_renderer_orchestration_and_config(monkeypatch, tmp_path: Path) -> None:
    import sys
    from types import ModuleType

    brand = ThemeSpec(
        name="demo_epub",
        light=ColorPalette(primary="#442266", page="#FFFFFF"),
        dark=ColorPalette(primary="#D8B4FE", page="#111015"),
    )
    register_brand_theme(brand)
    register_renderer("epub", "demo_epub", "doxtr_epub_theme_demo_epub", html_theme_name="doxtr_epub_demo")

    core_html_mod = ModuleType("doxtr_html_theme_core")
    core_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_pdf_mod = ModuleType("doxtr_pdf_theme_core")
    core_pdf_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_epub_mod = ModuleType("doxtr_epub_theme_core")
    core_epub_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_epub_mod = ModuleType("doxtr_epub_theme_demo_epub")
    brand_epub_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    user_epub_mod = ModuleType("doxtr_epub_theme_user")
    user_epub_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_mod = ModuleType("doxtr_theme_demo_epub")
    brand_mod.setup = lambda app: setup_brand_theme(app, "demo_epub")  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "doxtr_html_theme_core", core_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_theme_core", core_pdf_mod)
    monkeypatch.setitem(sys.modules, "doxtr_epub_theme_core", core_epub_mod)
    monkeypatch.setitem(sys.modules, "doxtr_epub_theme_demo_epub", brand_epub_mod)
    monkeypatch.setitem(sys.modules, "doxtr_epub_theme_user", user_epub_mod)
    monkeypatch.setitem(sys.modules, "doxtr_theme_demo_epub", brand_mod)

    # 1) Auto-loads brand EPUB renderer & sets epub_theme when default ('epub')
    src1 = tmp_path / "src_epub1"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        "project = 'E1'\nextensions = ['doxtr_theme_demo_epub']\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("E1\n==\n", encoding="utf-8")
    app1 = Sphinx(str(src1), str(src1), str(tmp_path / "out_epub1"), str(tmp_path / "dt_epub1"), buildername="html")
    assert "doxtr_epub_renderer" in app1.config.values
    assert "doxtr_epub_theme_demo_epub" in app1.extensions
    assert app1.config.epub_theme == "doxtr_epub_demo"

    # 2) Explicit user EPUB theme + renderer override preserves user's epub_theme
    src2 = tmp_path / "src_epub2"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "project = 'E2'\nextensions = ['doxtr_theme_demo_epub', 'doxtr_epub_theme_user']\n"
        "html_theme = 'basic'\nepub_theme = 'my_custom_epub'\n",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("E2\n==\n", encoding="utf-8")
    app2 = Sphinx(str(src2), str(src2), str(tmp_path / "out_epub2"), str(tmp_path / "dt_epub2"), buildername="html")
    res2 = setup_brand_theme(app2, "demo_epub")
    assert res2["epub_renderer"] == "doxtr_epub_theme_user"
    assert app2.config.epub_theme == "my_custom_epub"

    # 3) doxtr_epub_renderer = "none" disables EPUB renderer loading
    src3 = tmp_path / "src_epub3"
    src3.mkdir()
    (src3 / "conf.py").write_text(
        "project = 'E3'\nextensions = ['doxtr_theme_demo_epub']\n"
        "html_theme = 'basic'\ndoxtr_epub_renderer = 'none'\n",
        encoding="utf-8",
    )
    (src3 / "index.rst").write_text("E3\n==\n", encoding="utf-8")
    app3 = Sphinx(str(src3), str(src3), str(tmp_path / "out_epub3"), str(tmp_path / "dt_epub3"), buildername="html")
    res3 = setup_brand_theme(app3, "demo_epub")
    assert res3["epub_renderer"] is None
    assert "doxtr_epub_theme_demo_epub" not in app3.extensions
