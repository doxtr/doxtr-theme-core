"""Unit and Sphinx integration tests for doxtr-theme-core."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sphinx.application import Sphinx

from doxtr_theme_core import (
    DEFAULT_CORE_THEME_SPEC,
    ColorPalette,
    FontSpec,
    ThemeSpec,
    blend_hex,
    compute_tinted_surface,
    enforce_pygments_css_wcag,
    enforce_pygments_latex_wcag,
    ensure_contrast_bg,
    ensure_contrast_fg,
    ensure_contrast_fg_multi,
    ensure_palette_wcag,
    generate_css_tokens,
    get_active_theme,
    get_ai_style_guidance,
    get_contrast_ratio,
    get_core_asset,
    get_core_assets_dir,
    get_dark_mode_context,
    get_default_icon_path,
    get_layout,
    list_layouts,
    register_brand_theme,
    register_layout,
    register_renderer,
    resolve_active_palette,
    resolve_color,
    resolve_container_colors,
    resolve_theme_palettes,
    resolve_wcag_palette,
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
    register_layout("epub", "core", "doxtr_epub_layout_core", html_theme_name="doxtr_epub_core")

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


def test_autoload_disabled_falls_back_to_core_and_user_layout_inherits_brand(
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
    register_renderer("html", "demo", "doxtr_html_layout_demo", html_theme_name="doxtr_demo")
    register_renderer("pdf", "demo", "doxtr_pdf_layout_demo")

    # Provide mock core, brand, and -user layouts importable on sys.modules
    core_html_mod = ModuleType("doxtr_html_layout_core")
    core_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_pdf_mod = ModuleType("doxtr_pdf_layout_core")
    core_pdf_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_mod = ModuleType("doxtr_theme_demo")
    brand_mod.setup = lambda app: setup_brand_theme(app, "demo")  # type: ignore[attr-defined]
    brand_html_mod = ModuleType("doxtr_html_layout_demo")
    brand_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    user_html_mod = ModuleType("doxtr_html_layout_user")
    user_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    user_pdf_mod = ModuleType("doxtr_pdf_layout_user")
    user_pdf_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "doxtr_html_layout_core", core_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_core", core_pdf_mod)
    monkeypatch.setitem(sys.modules, "doxtr_html_layout_atlas", None)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_atlas", None)
    monkeypatch.setitem(sys.modules, "doxtr_epub_layout_atlas", None)
    monkeypatch.setitem(sys.modules, "doxtr_theme_demo", brand_mod)
    monkeypatch.setitem(sys.modules, "doxtr_html_layout_demo", brand_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_html_layout_user", user_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_user", user_pdf_mod)

    # 1) doxtr_autoload_layouts = False -> falls back to core HTML & PDF layouts
    src1 = tmp_path / "src1"
    out1 = tmp_path / "out1"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        "project = 'T1'\nextensions = ['doxtr_theme_demo']\ndoxtr_autoload_layouts = False\n"
        "html_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("T1\n==\n", encoding="utf-8")
    app1 = Sphinx(str(src1), str(src1), str(out1), str(tmp_path / "dt1"), buildername="html")
    assert "doxtr_html_layout_core" in app1.extensions
    assert "doxtr_pdf_layout_core" in app1.extensions
    assert "doxtr_html_layout_demo" not in app1.extensions

    # 2) Explicit -user layouts inherit brand palette & fonts without brand overwrite
    src2 = tmp_path / "src2"
    out2 = tmp_path / "out2"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "project = 'T2'\nextensions = ['doxtr_theme_demo', 'doxtr_html_layout_user', 'doxtr_pdf_layout_user']\n"
        "html_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("T2\n==\n", encoding="utf-8")
    app2 = Sphinx(str(src2), str(src2), str(out2), str(tmp_path / "dt2"), buildername="html")
    res2 = setup_brand_theme(app2, "demo")
    assert res2["html_layout"] == "doxtr_html_layout_user"
    assert res2["pdf_layout"] == "doxtr_pdf_layout_user"
    assert "doxtr_html_layout_demo" not in app2.extensions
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


def test_epub_layout_orchestration_and_config(monkeypatch, tmp_path: Path) -> None:
    import sys
    from types import ModuleType

    brand = ThemeSpec(
        name="demo_epub",
        light=ColorPalette(primary="#442266", page="#FFFFFF"),
        dark=ColorPalette(primary="#D8B4FE", page="#111015"),
    )
    register_brand_theme(brand)
    register_renderer("epub", "demo_epub", "doxtr_epub_layout_demo_epub", html_theme_name="doxtr_epub_demo")

    core_html_mod = ModuleType("doxtr_html_layout_core")
    core_html_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_pdf_mod = ModuleType("doxtr_pdf_layout_core")
    core_pdf_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_epub_mod = ModuleType("doxtr_epub_layout_core")
    core_epub_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_epub_mod = ModuleType("doxtr_epub_layout_demo_epub")
    brand_epub_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    user_epub_mod = ModuleType("doxtr_epub_layout_user")
    user_epub_mod.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_mod = ModuleType("doxtr_theme_demo_epub")
    brand_mod.setup = lambda app: setup_brand_theme(app, "demo_epub")  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "doxtr_html_layout_core", core_html_mod)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_core", core_pdf_mod)
    monkeypatch.setitem(sys.modules, "doxtr_epub_layout_core", core_epub_mod)
    monkeypatch.setitem(sys.modules, "doxtr_html_layout_atlas", None)
    monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_atlas", None)
    monkeypatch.setitem(sys.modules, "doxtr_epub_layout_atlas", None)
    monkeypatch.setitem(sys.modules, "doxtr_epub_layout_demo_epub", brand_epub_mod)
    monkeypatch.setitem(sys.modules, "doxtr_epub_layout_user", user_epub_mod)
    monkeypatch.setitem(sys.modules, "doxtr_theme_demo_epub", brand_mod)

    # 1) Auto-loads brand EPUB layout & sets epub_theme when default ('epub')
    src1 = tmp_path / "src_epub1"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        "project = 'E1'\nextensions = ['doxtr_theme_demo_epub']\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("E1\n==\n", encoding="utf-8")
    app1 = Sphinx(str(src1), str(src1), str(tmp_path / "out_epub1"), str(tmp_path / "dt_epub1"), buildername="html")
    assert "doxtr_epub_layout" in app1.config.values
    assert "doxtr_epub_layout_demo_epub" in app1.extensions
    assert app1.config.epub_theme == "doxtr_epub_demo"

    # 2) Explicit user EPUB theme + layout override preserves user's epub_theme
    src2 = tmp_path / "src_epub2"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "project = 'E2'\nextensions = ['doxtr_theme_demo_epub', 'doxtr_epub_layout_user']\n"
        "html_theme = 'basic'\nepub_theme = 'my_custom_epub'\n",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("E2\n==\n", encoding="utf-8")
    app2 = Sphinx(str(src2), str(src2), str(tmp_path / "out_epub2"), str(tmp_path / "dt_epub2"), buildername="html")
    res2 = setup_brand_theme(app2, "demo_epub")
    assert res2["epub_layout"] == "doxtr_epub_layout_user"
    assert app2.config.epub_theme == "my_custom_epub"

    # 3) doxtr_epub_layout = "none" disables EPUB layout loading
    src3 = tmp_path / "src_epub3"
    src3.mkdir()
    (src3 / "conf.py").write_text(
        "project = 'E3'\nextensions = ['doxtr_theme_demo_epub']\n"
        "html_theme = 'basic'\ndoxtr_epub_layout = 'none'\n",
        encoding="utf-8",
    )
    (src3 / "index.rst").write_text("E3\n==\n", encoding="utf-8")
    app3 = Sphinx(str(src3), str(src3), str(tmp_path / "out_epub3"), str(tmp_path / "dt_epub3"), buildername="html")
    res3 = setup_brand_theme(app3, "demo_epub")
    assert res3["epub_layout"] is None
    assert "doxtr_epub_layout_demo_epub" not in app3.extensions


def test_activate_brand_theme_deferred_apply_and_mix_and_match(monkeypatch, tmp_path: Path) -> None:
    import sys
    from types import ModuleType
    from doxtr_theme_core import activate_brand_theme

    brand = ThemeSpec(
        name="mixdemo",
        light=ColorPalette(primary="#2B4C7E", page="#FFFFFF"),
        dark=ColorPalette(primary="#93C5FD", page="#121826"),
        fonts=FontSpec(main_font="Ubuntu", sans_font="Ubuntu", mono_font="Ubuntu Mono"),
    )
    register_brand_theme(brand)
    register_renderer("html", "mixdemo", "doxtr_html_layout_mixdemo", html_theme_name="doxtr_mixdemo")
    register_renderer("pdf", "mixdemo", "doxtr_pdf_layout_mixdemo")
    register_renderer("epub", "mixdemo", "doxtr_epub_layout_mixdemo", html_theme_name="doxtr_epub_mixdemo")

    core_html = ModuleType("doxtr_html_layout_core")
    core_html.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_pdf = ModuleType("doxtr_pdf_layout_core")
    core_pdf.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_epub = ModuleType("doxtr_epub_layout_core")
    core_epub.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_mod = ModuleType("doxtr_theme_mixdemo")
    brand_mod.setup = lambda app: setup_brand_theme(app, "mixdemo")  # type: ignore[attr-defined]
    brand_html = ModuleType("doxtr_html_layout_mixdemo")
    brand_html.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_pdf = ModuleType("doxtr_pdf_layout_mixdemo")
    brand_pdf.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    brand_epub = ModuleType("doxtr_epub_layout_mixdemo")
    brand_epub.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]

    for name, mod in {
        "doxtr_html_layout_core": core_html,
        "doxtr_pdf_layout_core": core_pdf,
        "doxtr_epub_layout_core": core_epub,
        "doxtr_html_layout_atlas": None,
        "doxtr_pdf_layout_atlas": None,
        "doxtr_epub_layout_atlas": None,
        "doxtr_theme_mixdemo": brand_mod,
        "doxtr_html_layout_mixdemo": brand_html,
        "doxtr_pdf_layout_mixdemo": brand_pdf,
        "doxtr_epub_layout_mixdemo": brand_epub,
    }.items():
        monkeypatch.setitem(sys.modules, name, mod)

    # 1) Explicit -core extension in conf.py overrides brand autoload for that format
    src1 = tmp_path / "mix1"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        "project = 'Mix1'\n"
        "extensions = ['doxtr_theme_mixdemo', 'doxtr_html_layout_core', 'doxtr_pdf_layout_core']\n"
        "html_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("M1\n==\n", encoding="utf-8")
    app1 = Sphinx(str(src1), str(src1), str(tmp_path / "out_mix1"), str(tmp_path / "dt_mix1"), buildername="html")
    assert "doxtr_html_layout_core" in app1.extensions
    assert "doxtr_html_layout_mixdemo" not in app1.extensions
    assert "doxtr_pdf_layout_core" in app1.extensions
    assert "doxtr_pdf_layout_mixdemo" not in app1.extensions
    assert app1.config.doxtr_resolved_semantic_palette["primary"] == "#2B4C7E"

    # 1b) html_theme='doxtr_core' with brand suite selects core HTML instead of brand HTML
    import sphinx as _sphinx

    basic_theme_dir = str(Path(_sphinx.__file__).resolve().parent / "themes" / "basic")

    def _mock_core_html_setup(app):
        app.add_html_theme("doxtr_core", basic_theme_dir)
        return {"version": "0.1"}

    core_html.setup = _mock_core_html_setup  # type: ignore[attr-defined]
    src1b = tmp_path / "mix1b"
    src1b.mkdir()
    (src1b / "conf.py").write_text(
        "project = 'Mix1b'\n"
        "extensions = ['doxtr_theme_mixdemo', 'doxtr_pdf_layout_core']\n"
        "html_theme = 'doxtr_core'\n",
        encoding="utf-8",
    )
    (src1b / "index.rst").write_text("M1b\n===\n", encoding="utf-8")
    app1b = Sphinx(str(src1b), str(src1b), str(tmp_path / "out_mix1b"), str(tmp_path / "dt_mix1b"), buildername="html")
    assert "doxtr_html_layout_core" in app1b.extensions
    assert "doxtr_html_layout_mixdemo" not in app1b.extensions

    # 2) activate_brand_theme activates brand & deferred _ensure_brand_applied works after config-inited
    src2 = tmp_path / "deferred"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "project = 'Def'\nextensions = []\nhtml_theme = 'basic'\ndoxtr_color_scheme = 'dark'\n",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("Def\n===\n", encoding="utf-8")
    app2 = Sphinx(str(src2), str(src2), str(tmp_path / "out_def"), str(tmp_path / "dt_def"), buildername="html")
    activate_brand_theme(app2, "mixdemo")
    assert "doxtr_pdf_layout_mixdemo" not in app2.extensions
    assert "doxtr_html_layout_mixdemo" not in app2.extensions
    app2.events.emit("builder-inited")
    assert app2.config.doxtr_dark_mode is True
    assert app2.config.doxtr_resolved_semantic_palette["primary"] == "#2B4C7E"

    # 3) Explicit Sphinx built-in defaults (html_theme='alabaster', epub_theme='epub') are preserved
    src3 = tmp_path / "explicit_builtins"
    src3.mkdir()
    (src3 / "conf.py").write_text(
        "project = 'Builtins'\nextensions = ['doxtr_theme_mixdemo']\nhtml_theme = 'alabaster'\nepub_theme = 'epub'\n",
        encoding="utf-8",
    )
    (src3 / "index.rst").write_text("Builtins\n========\n", encoding="utf-8")
    app3 = Sphinx(str(src3), str(src3), str(out_bi := tmp_path / "out_bi"), str(tmp_path / "dt_bi"), buildername="html")
    assert app3.config.html_theme == "alabaster"
    assert app3.config.epub_theme == "epub"
    assert out_bi is not None


def test_cyclic_renderer_and_lazy_brand_activation_no_recursion(monkeypatch, tmp_path: Path) -> None:
    import sys
    from io import StringIO
    from types import ModuleType
    from doxtr_theme_core import DEFAULT_CORE_THEME_SPEC, activate_brand_theme, has_explicit_brand_config

    cyc_spec = ThemeSpec(
        name="cyc",
        light=ColorPalette(primary="#13579B", page="#FFFFFF"),
        dark=ColorPalette(primary="#93C5FD", page="#0F172A"),
    )
    dupfail_spec = ThemeSpec(
        name="dupfail",
        default_layout="core",
        light=ColorPalette(primary="#2468AC", page="#FFFFFF"),
        dark=ColorPalette(primary="#7DD3FC", page="#0F172A"),
    )
    register_brand_theme(cyc_spec)
    register_brand_theme(dupfail_spec)
    register_renderer("html", "cyc", "doxtr_html_layout_cyc", html_theme_name="basic")
    register_renderer("html", "dupfail", "doxtr_html_layout_dupfail", html_theme_name="basic")

    core_html = ModuleType("doxtr_html_layout_core")
    core_html.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_pdf = ModuleType("doxtr_pdf_layout_core")
    core_pdf.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]
    core_epub = ModuleType("doxtr_epub_layout_core")
    core_epub.setup = lambda app: {"version": "0.1"}  # type: ignore[attr-defined]

    cyc_mod = ModuleType("doxtr_theme_cyc")

    def _cyc_setup(app):
        return setup_brand_theme(app, "cyc")

    cyc_mod.setup = _cyc_setup  # type: ignore[attr-defined]

    cyc_html = ModuleType("doxtr_html_layout_cyc")

    def _cyc_html_setup(app):
        app.setup_extension("doxtr_theme_cyc")
        return {"version": "0.1"}

    cyc_html.setup = _cyc_html_setup  # type: ignore[attr-defined]

    dupfail_mod = ModuleType("doxtr_theme_dupfail")

    def _dupfail_setup(app):
        return setup_brand_theme(app, "dupfail")

    dupfail_mod.setup = _dupfail_setup  # type: ignore[attr-defined]

    dupfail_html = ModuleType("doxtr_html_layout_dupfail")

    def _dupfail_html_setup(app):
        raise RuntimeError("boom")

    dupfail_html.setup = _dupfail_html_setup  # type: ignore[attr-defined]

    for mod_name, mod in {
        "doxtr_html_layout_core": core_html,
        "doxtr_pdf_layout_core": core_pdf,
        "doxtr_epub_layout_core": core_epub,
        "doxtr_html_layout_atlas": None,
        "doxtr_pdf_layout_atlas": None,
        "doxtr_epub_layout_atlas": None,
        "doxtr_theme_cyc": cyc_mod,
        "doxtr_html_layout_cyc": cyc_html,
        "doxtr_theme_dupfail": dupfail_mod,
        "doxtr_html_layout_dupfail": dupfail_html,
    }.items():
        monkeypatch.setitem(sys.modules, mod_name, mod)

    # 1a) Cyclic renderer starting from brand with -D doxtr_theme_brand=core -> no recursion
    src1 = tmp_path / "cyc_brand"
    src1.mkdir()
    (src1 / "conf.py").write_text(
        "project = 'Cyc1'\nextensions = ['doxtr_theme_cyc']\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1 / "index.rst").write_text("C1\n==\n", encoding="utf-8")
    warn1 = StringIO()
    app1 = Sphinx(
        str(src1),
        str(src1),
        str(tmp_path / "out_cyc1"),
        str(tmp_path / "dt_cyc1"),
        buildername="html",
        confoverrides={"doxtr_theme_brand": "core"},
        status=None,
        warning=warn1,
    )
    assert "maximum recursion depth exceeded" not in warn1.getvalue().lower()
    assert "doxtr_html_layout_cyc" in app1.extensions
    assert app1.config.doxtr_active_brand == "core"

    # 1b) Cyclic renderer starting from renderer first -> no recursion
    src1b = tmp_path / "cyc_renderer"
    src1b.mkdir()
    (src1b / "conf.py").write_text(
        "project = 'Cyc1b'\nextensions = ['doxtr_html_layout_cyc']\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src1b / "index.rst").write_text("C1b\n===\n", encoding="utf-8")
    warn1b = StringIO()
    app1b = Sphinx(
        str(src1b),
        str(src1b),
        str(tmp_path / "out_cyc1b"),
        str(tmp_path / "dt_cyc1b"),
        buildername="html",
        status=None,
        warning=warn1b,
    )
    assert "maximum recursion depth exceeded" not in warn1b.getvalue().lower()
    assert "doxtr_html_layout_cyc" in app1b.extensions
    assert "doxtr_theme_cyc" in app1b.extensions

    # 2) Misconfigured self-referential override doxtr_html_layout='doxtr_theme_cyc'
    src2 = tmp_path / "self_override"
    src2.mkdir()
    (src2 / "conf.py").write_text(
        "project = 'Cyc2'\nextensions = ['doxtr_theme_cyc']\n"
        "doxtr_html_layout = 'doxtr_theme_cyc'\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src2 / "index.rst").write_text("C2\n==\n", encoding="utf-8")
    warn2 = StringIO()
    app2 = Sphinx(
        str(src2),
        str(src2),
        str(tmp_path / "out_cyc2"),
        str(tmp_path / "dt_cyc2"),
        buildername="html",
        status=None,
        warning=warn2,
    )
    w2 = warn2.getvalue()
    assert "maximum recursion depth exceeded" not in w2.lower()
    assert "Skipping cyclic renderer 'doxtr_theme_cyc'" in w2
    assert "doxtr_html_layout_cyc" in app2.extensions

    # 3) Failing renderer whose registered name == convention name logs warning only once
    src3 = tmp_path / "dupfail"
    src3.mkdir()
    (src3 / "conf.py").write_text(
        "project = 'DupFail'\nextensions = ['doxtr_theme_dupfail']\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src3 / "index.rst").write_text("DF\n==\n", encoding="utf-8")
    warn3 = StringIO()
    app3 = Sphinx(
        str(src3),
        str(src3),
        str(tmp_path / "out_df"),
        str(tmp_path / "dt_df"),
        buildername="html",
        status=None,
        warning=warn3,
    )
    assert warn3.getvalue().count("Could not load renderer 'doxtr_html_layout_dupfail'") == 1
    assert "doxtr_html_layout_core" in app3.extensions

    # 4) Stale auto-populated Core spec/dark palette are superseded by lazy activate_brand_theme
    src4 = tmp_path / "stale_core"
    src4.mkdir()
    (src4 / "conf.py").write_text(
        "project = 'StaleCore'\nextensions = ['doxtr_theme_core']\nhtml_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src4 / "index.rst").write_text("SC\n==\n", encoding="utf-8")
    app4 = Sphinx(
        str(src4),
        str(src4),
        str(tmp_path / "out_sc"),
        str(tmp_path / "dt_sc"),
        buildername="html",
    )
    assert app4.config.doxtr_active_brand == "core"
    assert has_explicit_brand_config(app4.config) is False
    activate_brand_theme(app4, "cyc")
    assert app4.config.doxtr_active_brand == "cyc"
    assert app4.config.doxtr_theme_spec.name == "cyc"
    app4.events.emit("builder-inited")
    assert app4.config.doxtr_resolved_semantic_palette["primary"] == "#13579B"
    assert app4.config.doxtr_dark_semantic_palette["primary"] == "#93C5FD"

    # Explicit user doxtr_theme_spec = DEFAULT_CORE_THEME_SPEC must not be overwritten
    src5 = tmp_path / "explicit_spec"
    src5.mkdir()
    (src5 / "conf.py").write_text(
        "from doxtr_theme_core import DEFAULT_CORE_THEME_SPEC\n"
        "project = 'ExplicitSpec'\n"
        "extensions = ['doxtr_theme_core']\n"
        "doxtr_theme_spec = DEFAULT_CORE_THEME_SPEC\n"
        "html_theme = 'basic'\n",
        encoding="utf-8",
    )
    (src5 / "index.rst").write_text("ES\n==\n", encoding="utf-8")
    app5 = Sphinx(
        str(src5),
        str(src5),
        str(tmp_path / "out_es"),
        str(tmp_path / "dt_es"),
        buildername="html",
    )
    assert has_explicit_brand_config(app5.config) is True
    assert get_active_theme(app5.config).name == "core"


def test_cross_brand_renderer_tokens_and_font_collection(tmp_path: Path, monkeypatch) -> None:
    import sys
    from types import ModuleType
    from sphinx.application import Sphinx

    from doxtr_theme_core import (
        BrandConfig,
        ColorPalette,
        FontSpec,
        ThemeSpec,
        collect_theme_fonts,
        register_brand_theme,
        register_renderer,
    )
    from doxtr_theme_core.orchestrator import _REGISTRY

    font_dir = tmp_path / "pkg_fonts"
    font_dir.mkdir()
    ttf_stub = font_dir / "MockSans-Regular.ttf"
    ttf_stub.write_bytes(b"TTF0")

    alt_html_mod = ModuleType("doxtr_html_layout_mockalt")
    alt_html_mod.setup = lambda app: {"version": "0.1.0", "parallel_read_safe": True}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "doxtr_html_layout_mockalt", alt_html_mod)

    alt_brand = ThemeSpec(
        name="altbrand",
        light=ColorPalette(
            primary="#268BD2",
            page="#FDF6E3",
            text="#586E75",
            extra={"link": "#2AA198", "base03": "#002B36"},
        ),
        dark=ColorPalette(
            primary="#268BD2",
            page="#002B36",
            text="#839496",
            extra={"link": "#2AA198", "base03": "#002B36"},
        ),
        fonts=FontSpec(
            main_font="IBM Plex Serif",
            sans_font="IBM Plex Sans Condensed",
            mono_font="IBM Plex Mono",
            registered_families={
                "MockSans": {
                    "dir": str(font_dir),
                    "upright": "MockSans-Regular.ttf",
                }
            },
            heading_fonts={"part": "IBM Plex Serif", "chapter": "IBM Plex Sans Condensed"},
        ),
        branding=BrandConfig(name="altbrand", logo_light=str(tmp_path / "l.png"), logo_dark=str(tmp_path / "d.png")),
        dark_strategy="invert",
        wcag_level=4.5,
        pygments_style="solarized-light",
        pygments_dark_style="solarized-dark",
    )
    brand_mod = ModuleType("doxtr_theme_altbrand")
    brand_mod.setup = lambda app: (setup_brand_theme(app, "altbrand"), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "doxtr_theme_altbrand", brand_mod)

    _REGISTRY._brands["altbrand"] = alt_brand
    _REGISTRY._renderers[("html", "altbrand")] = register_renderer(
        "html",
        "altbrand",
        "doxtr_html_layout_mockalt",
        html_theme_name="basic",
    )
    monkeypatch.setattr(sys.modules[__name__], "tmp_path", tmp_path, raising=False)
    try:
        css = generate_css_tokens(
            alt_brand.light.to_semantic_dict(),
            alt_brand.dark.to_semantic_dict(),  # type: ignore[union-attr]
            heading_fonts=alt_brand.fonts.heading_fonts,
        )
        assert "--dd-link:" in css
        assert "--dd-base03: #002B36;" in css
        assert "--dd-font-heading-chapter: 'IBM Plex Sans Condensed'" in css
        assert "--dd-font-heading-part: 'IBM Plex Serif'" in css

        src = tmp_path / "alt_src"
        src.mkdir()
        (src / "conf.py").write_text(
            "project = 'Alt'\nextensions = ['doxtr_theme_altbrand']\n",
            encoding="utf-8",
        )
        (src / "index.rst").write_text("Alt\n===\n", encoding="utf-8")
        app = Sphinx(str(src), str(src), str(tmp_path / "alt_out"), str(tmp_path / "alt_dt"), buildername="html")

        assert app.config.html_theme == "basic"
        assert app.config.doxtr_dark_mode_strategy == "invert"
        assert app.config.doxtr_theme_defaults["headings"]["chapter"]["font"] == "IBM Plex Sans Condensed"
        assert app.config.doxtr_theme_defaults["parts"]["font"] == "IBM Plex Serif"
        assert app.config.doxtr_theme_defaults["globals"]["light"]["footer_logo"] == str(tmp_path / "l.png")
        assert app.config.doxtr_theme_defaults["globals"]["dark"]["footer_logo"] == str(tmp_path / "d.png")

        collected = collect_theme_fonts(app.config, confdir=app.confdir)
        assert [f["name"] for f in collected] == ["MockSans"]
    finally:
        _REGISTRY._brands.pop("altbrand", None)
        _REGISTRY._renderers.pop(("html", "altbrand"), None)


def test_blend_hex_and_compute_tinted_surface_and_css_tokens() -> None:
    import re

    assert blend_hex("#FFFFFF", "#000000", 0.5) == "#808080"
    assert blend_hex("#FF0000", "#0000FF", 1.5) == "#FF0000"
    assert blend_hex("#FF0000", "#0000FF", -0.2) == "#0000FF"

    # Invalid inputs gracefully return page_bg
    assert compute_tinted_surface("invalid", "#FFFFFF", ("#111827",)) == "#FFFFFF"
    assert compute_tinted_surface("#05C46B", "#FFFFFF", ()) == "#FFFFFF"

    # AA (4.5) and AAA (7.0) enforcement against both text and link
    for level in (4.5, 7.0):
        tint = compute_tinted_surface(
            "#05C46B",
            "#FFFFFF",
            ("#111827", "#1E3A8A"),
            mix_ratio=0.18,
            wcag_level=level,
        )
        assert tint.startswith("#")
        assert get_contrast_ratio("#111827", tint) >= level
        assert get_contrast_ratio("#1E3A8A", tint) >= level

    # Verify Core, Aubergine-style, and Solarized-style palettes emit WCAG-compliant tokens
    sample_palettes = [
        (
            "core",
            DEFAULT_CORE_THEME_SPEC.light.to_semantic_dict(),  # type: ignore[union-attr]
            {"primary": "#78B4F0", "page": "#242424"},
        ),
        (
            "aubergine",
            {
                "primary": "#5B21B6",
                "secondary": "#1D4ED8",
                "accent": "#C2410C",
                "info": "#24598F",
                "success": "#0E8420",
                "warning": "#CC7900",
                "danger": "#C7162B",
                "page": "#FFFFFF",
                "surface": "#FAF8FC",
                "surface_alt": "#F2ECF9",
                "border": "#D5CBE3",
                "text": "#111318",
                "text_muted": "#475569",
                "link": "#1D4ED8",
            },
            {
                "primary": "#C4B5FD",
                "secondary": "#60A5FA",
                "accent": "#FB923C",
                "info": "#60A5FA",
                "success": "#4ADE80",
                "warning": "#FBBF24",
                "danger": "#F87171",
                "page": "#111015",
                "surface": "#1A1721",
                "surface_alt": "#231E2E",
                "border": "#362F45",
                "text": "#F3F1F8",
                "text_muted": "#B6AFC7",
                "link": "#60A5FA",
            },
        ),
        (
            "solarized",
            {
                "primary": "#268BD2",
                "secondary": "#2AA198",
                "accent": "#CB4B16",
                "info": "#268BD2",
                "success": "#859900",
                "warning": "#B58900",
                "danger": "#DC322F",
                "page": "#FDF6E3",
                "surface": "#EEE8D5",
                "surface_alt": "#E6DEC8",
                "border": "#93A1A1",
                "text": "#586E75",
                "text_muted": "#657B83",
                "link": "#268BD2",
            },
            {
                "primary": "#268BD2",
                "secondary": "#2AA198",
                "accent": "#CB4B16",
                "info": "#2AA198",
                "success": "#859900",
                "warning": "#B58900",
                "danger": "#DC322F",
                "page": "#002B36",
                "surface": "#073642",
                "surface_alt": "#0D4452",
                "border": "#586E75",
                "text": "#839496",
                "text_muted": "#93A1A1",
                "link": "#268BD2",
            },
        ),
    ]

    for brand, light_dict, dark_dict in sample_palettes:
        css = generate_css_tokens(light_dict, dark_dict)
        root_m = re.search(r":root\s*\{(.*?)\}", css, re.DOTALL)
        dark_m = re.search(
            r"@media\s*\(prefers-color-scheme:\s*dark\)\s*\{\s*:root\s*\{(.*?)\}",
            css,
            re.DOTALL,
        )
        assert root_m is not None and dark_m is not None
        for mode, block in (("light", root_m.group(1)), ("dark", dark_m.group(1))):
            vars_map = {
                k.strip(): v.strip()
                for k, v in re.findall(r"(--dd-[a-z0-9-]+)\s*:\s*([^;]+);", block)
            }
            for tok in (
                "--dd-on-primary",
                "--dd-on-secondary",
                "--dd-on-accent",
                "--dd-on-info",
                "--dd-on-success",
                "--dd-on-warning",
                "--dd-on-danger",
                "--dd-tint-success",
                "--dd-tint-danger",
                "--dd-tint-warning",
                "--dd-tint-info",
            ):
                assert tok in vars_map, f"[{brand}/{mode}] missing {tok}"

            for accent_tok in (
                "primary",
                "secondary",
                "accent",
                "info",
                "success",
                "warning",
                "danger",
            ):
                assert (
                    get_contrast_ratio(
                        vars_map[f"--dd-on-{accent_tok}"],
                        vars_map[f"--dd-{accent_tok}"],
                    )
                    >= 4.5
                )
            for surf_key in ("--dd-bg", "--dd-surface", "--dd-surface-alt"):
                for fg_key in (
                    "--dd-primary",
                    "--dd-secondary",
                    "--dd-accent",
                    "--dd-info",
                    "--dd-success",
                    "--dd-warning",
                    "--dd-danger",
                    "--dd-text",
                    "--dd-text-muted",
                    "--dd-link",
                ):
                    assert get_contrast_ratio(vars_map[fg_key], vars_map[surf_key]) >= 4.5
            for tint_key in (
                "--dd-tint-success",
                "--dd-tint-danger",
                "--dd-tint-warning",
                "--dd-tint-info",
            ):
                assert get_contrast_ratio(vars_map["--dd-text"], vars_map[tint_key]) >= 4.5
                assert get_contrast_ratio(vars_map["--dd-text-muted"], vars_map[tint_key]) >= 4.5
                assert get_contrast_ratio(vars_map["--dd-link"], vars_map[tint_key]) >= 4.5


def test_dd_tint_operation_and_central_contrast_primitives() -> None:
    light_pal = {"primary": "#183060", "secondary": "#78D8F0", "page": "#FFFFFF"}
    dark_pal = {"primary": "#78B4F0", "secondary": "#4DB8D8", "page": "#242424"}
    cream_pal = {"primary": "#268BD2", "secondary": "#2AA198", "page": "#FDF6E3"}

    assert resolve_color("dd:secondary:tint:15", light_pal, "#FFFFFF", "s", {}, {}, {}, {}) == "#EBF9FD"
    dark_tint = resolve_color("dd:secondary:tint:15", dark_pal, "#242424", "s", {}, {}, {}, {})
    assert dark_tint == blend_hex("#4DB8D8", "#242424", 0.15)
    cream_tint = resolve_color("dd:secondary:tint:15", cream_pal, "#FDF6E3", "s", {}, {}, {}, {})
    assert cream_tint == blend_hex("#2AA198", "#FDF6E3", 0.15)
    assert resolve_color("dd:secondary:tint:15", light_pal, "#FFFFFF80", "s", {}, {}, {}, {}) == "#EBF9FD"
    assert resolve_color("dd:#78D8F080:tint:15", light_pal, "#FFFFFF", "s", {}, {}, {}, {}) == "#EBF9FD80"

    assert ensure_contrast_fg("invalid", "#FFFFFF") == "invalid"
    assert ensure_contrast_fg("#FFFFFF", "#FFFFFF80") != "#FFFFFF"
    assert get_contrast_ratio(ensure_contrast_fg("#78D8F0", "#FFFFFF"), "#FFFFFF") >= 4.5
    assert get_contrast_ratio("#000000", ensure_contrast_bg("#000000", "#111111")) >= 4.5

    multi = ensure_contrast_fg_multi("#C2410C", ("#FFFFFF", "#FAF8FC", "#F2ECF9"), wcag_level=4.5)
    for bg in ("#FFFFFF", "#FAF8FC", "#F2ECF9"):
        assert get_contrast_ratio(multi, bg) >= 4.5


def test_resolve_wcag_palette_container_colors_and_active_palette(tmp_path: Path) -> None:
    sample_palettes = [
        (
            "core_light",
            False,
            DEFAULT_CORE_THEME_SPEC.light.to_semantic_dict(),
        ),
        (
            "core_dark",
            True,
            {"primary": "#78B4F0", "secondary": "#4DB8D8", "info": "#60C8E8", "success": "#5EC882", "warning": "#F0B068", "danger": "#EE7070", "page": "#242424"},
        ),
        (
            "aubergine_light",
            False,
            {
                "primary": "#5B21B6",
                "secondary": "#1D4ED8",
                "accent": "#C2410C",
                "info": "#24598F",
                "success": "#0E8420",
                "warning": "#CC7900",
                "danger": "#C7162B",
                "page": "#FFFFFF",
                "surface": "#FAF8FC",
                "surface_alt": "#F2ECF9",
                "border": "#D5CBE3",
                "text": "#111318",
                "text_muted": "#475569",
                "link": "#1D4ED8",
            },
        ),
        (
            "aubergine_dark",
            True,
            {
                "primary": "#C4B5FD",
                "secondary": "#60A5FA",
                "accent": "#FB923C",
                "info": "#60A5FA",
                "success": "#4ADE80",
                "warning": "#FBBF24",
                "danger": "#F87171",
                "page": "#111015",
                "surface": "#1A1721",
                "surface_alt": "#241F2E",
                "border": "#362F45",
                "text": "#F3F1F8",
                "text_muted": "#B6AFC7",
                "link": "#60A5FA",
            },
        ),
        (
            "solarized_light",
            False,
            {
                "primary": "#268BD2",
                "secondary": "#2AA198",
                "accent": "#CB4B16",
                "info": "#6C71C4",
                "success": "#859900",
                "warning": "#B58900",
                "danger": "#DC322F",
                "page": "#FDF6E3",
                "surface": "#EEE8D5",
                "surface_alt": "#FDF6E3",
                "border": "#93A1A1",
                "text": "#657B83",
                "text_muted": "#586E75",
            },
        ),
        (
            "solarized_dark",
            True,
            {
                "primary": "#268BD2",
                "secondary": "#2AA198",
                "accent": "#CB4B16",
                "info": "#6C71C4",
                "success": "#859900",
                "warning": "#B58900",
                "danger": "#DC322F",
                "page": "#002B36",
                "surface": "#073642",
                "surface_alt": "#002B36",
                "border": "#586E75",
                "text": "#839496",
                "text_muted": "#93A1A1",
            },
        ),
    ]

    for label, is_dark, raw in sample_palettes:
        pal = resolve_wcag_palette(raw, is_dark=is_dark, wcag_level=4.5)
        for bg_key in ("page", "surface", "surface_alt"):
            for fg_key in ("primary", "secondary", "accent", "info", "success", "warning", "danger", "text", "text_muted", "link"):
                assert get_contrast_ratio(pal[fg_key], pal[bg_key]) >= 4.5, f"{label}: {fg_key} on {bg_key}"
        assert get_contrast_ratio(pal["code_fg"], pal["code_bg"]) >= 4.5

        for header_bg_key in ("primary", "surface_alt"):
            box = resolve_container_colors(
                raw,
                bg_key="surface",
                bg_alt_key="surface_alt",
                header_bg_key=header_bg_key,
                header_icon_key="accent",
                is_dark=is_dark,
                wcag_level=4.5,
            )
            assert get_contrast_ratio(box["header_fg"], box["header_bg"]) >= 4.5, f"{label}/{header_bg_key}"
            assert get_contrast_ratio(box["header_icon"], box["header_bg"]) >= 4.5, f"{label}/{header_bg_key}"
            for fg_k in ("text", "text_muted", "link", "primary", "secondary", "accent", "info", "success", "warning", "danger"):
                assert get_contrast_ratio(box[fg_k], box["bg"]) >= 4.5, f"{label}/{header_bg_key}: {fg_k} on bg"
            for tok in ("primary", "secondary", "accent", "info", "success", "warning", "danger"):
                assert get_contrast_ratio(box[f"on_{tok}"], box[tok]) >= 4.5, f"{label}: on_{tok}"

        # Custom dark container background inside light/dark palette
        custom_box = resolve_container_colors(
            raw,
            bg_key="#1E293B",
            header_bg_key="#334155",
            is_dark=is_dark,
            wcag_level=4.5,
        )
        assert get_contrast_ratio(custom_box["text"], "#1E293B") >= 4.5
        assert get_contrast_ratio(custom_box["header_fg"], "#334155") >= 4.5

    # Active palette & adapted palette preservation
    cfg = SimpleNamespace(
        doxtr_color_scheme="dark",
        doxtr_dark_mode=False,
        doxtr_semantic_palette={"primary": "#5B21B6", "dark": {"primary": "#C4B5FD", "page": "#111015"}},
        doxtr_dark_semantic_palette={},
        doxtr_theme_defaults={},
        doxtr_wcag_level=4.5,
        doxtr_wcag_color_debug=False,
        doxtr_active_semantic_palette={"primary": "#C4B5FD", "surface": "#252030", "page": "#191620"},
    )
    spec, l_pal, d_pal, wcag_l, _dbg, scheme = resolve_theme_palettes(cfg)
    assert spec.name == "core"
    assert scheme == "dark"
    assert wcag_l == 4.5
    assert l_pal["primary"] == "#5B21B6"
    assert d_pal["page"] == "#111015"
    active_pal, active_dark, _, _ = resolve_active_palette(cfg)
    assert active_dark is True
    assert active_pal["surface"] == "#252030"
    assert active_pal["page"] == "#191620"
    explicit_light, exp_dark, _, _ = resolve_active_palette(cfg, mode="light")
    assert exp_dark is False
    assert explicit_light["primary"] == "#5B21B6"

    # get_dark_mode_context derives text_color from WCAG-checked palette when
    # doxtr_dark_text_color is unset (e.g., HTML/EPUB builds without PDF core).
    html_dark_cfg = SimpleNamespace(
        doxtr_color_scheme="dark",
        doxtr_dark_mode=True,
        doxtr_dark_mode_strategy_resolved="invert",
        doxtr_wcag_level=4.5,
        doxtr_wcag_color_debug=False,
        doxtr_dark_semantic_palette={
            "page": "#111015",
            "surface": "#1A1721",
            "primary": "#4A1D96",  # intentionally too dark on #111015
            "text": "#555566",  # intentionally too dark on #111015
        },
        doxtr_dark_text_color=None,
    )
    dark_ctx = get_dark_mode_context(html_dark_cfg)
    assert dark_ctx["active"] is True
    assert dark_ctx["wcag_level"] == 4.5
    assert dark_ctx["palette"] is not None
    assert dark_ctx["text_color"] == dark_ctx["palette"]["text"]
    assert get_contrast_ratio(dark_ctx["text_color"], dark_ctx["page_color"]) >= 4.5
    assert get_contrast_ratio(dark_ctx["palette"]["primary"], dark_ctx["page_color"]) >= 4.5


def test_extra_faces_variable_discovery_dedup_and_unbundled_css_check(tmp_path: Path) -> None:
    import shutil
    from types import SimpleNamespace
    from doxtr_theme_core import (
        FontSpec,
        ThemeSpec,
        collect_font_files,
        collect_theme_fonts,
        discover_fonts_in_dir,
        find_unbundled_css_fonts,
        generate_css_font_faces,
        parse_css_font_families,
        validate_font_files,
    )

    fdir = tmp_path / "fonts"
    fdir.mkdir()
    for fname in (
        "CustomSans-Light.ttf",
        "CustomSans-Regular.ttf",
        "CustomSans-Bold.ttf",
        "CustomSans-Italic.ttf",
        "CustomSans-BoldItalic.ttf",
        "CustomSans-Extra.woff2",
    ):
        (fdir / fname).write_bytes(b"FONT")

    spec_bundled = ThemeSpec(
        name="custom_bundled",
        fonts=FontSpec(
            css_body_stack="'Custom Sans', system-ui, sans-serif",
            css_heading_stack="'Custom Sans', sans-serif",
            css_mono_stack="ui-monospace, monospace",
            registered_families={
                "Custom Sans": {
                    "dir": str(fdir),
                    "upright": "CustomSans-Regular.ttf",
                    "bold": "CustomSans-Bold.ttf",
                    "italic": "CustomSans-Italic.ttf",
                    "bold_italic": "CustomSans-BoldItalic.ttf",
                    "extra_faces": [
                        {"file": "CustomSans-Light.ttf", "weight": 300, "style": "normal"},
                        {"file": "CustomSans-Extra.woff2", "weight": 600, "style": "normal"},
                    ],
                }
            },
        ),
    )
    reg = collect_theme_fonts(SimpleNamespace(doxtr_fonts={}), confdir=tmp_path, spec=spec_bundled)
    files = collect_font_files(reg)
    assert len(files) == 6
    validate_font_files(reg)

    css_all = generate_css_font_faces(reg, url_prefix="fonts/")
    assert "font-weight: 300;" in css_all
    assert "CustomSans-Extra.woff2" in css_all
    assert "format('woff2')" in css_all

    css_epub = generate_css_font_faces(reg, url_prefix="fonts/", allowed_extensions={".ttf", ".otf", ".woff"})
    assert "CustomSans-Light.ttf" in css_epub
    assert "CustomSans-Extra.woff2" not in css_epub

    assert parse_css_font_families("'Ubuntu', \"Segoe UI\", sans-serif") == [
        "Ubuntu",
        "Segoe UI",
        "sans-serif",
    ]
    assert find_unbundled_css_fonts(spec_bundled, reg) == []

    spec_unbundled = ThemeSpec(
        name="unbundled_brand",
        fonts=FontSpec(
            css_body_stack="'Brand Missing Sans', sans-serif",
            css_heading_stack="'Brand Missing Heading', system-ui, sans-serif",
            css_mono_stack="ui-monospace, monospace",
            heading_fonts={"part": "Brand Missing Display"},
        ),
    )
    assert find_unbundled_css_fonts(spec_unbundled, []) == [
        "Brand Missing Sans",
        "Brand Missing Heading",
        "Brand Missing Display",
    ]

    # Variable font pairing + registered_families dedup when system fonts exist
    var_src = Path("/usr/share/fonts/truetype/custom/ubuntusans")
    if var_src.is_dir():
        var_dir = tmp_path / "var_fonts"
        var_dir.mkdir()
        for ttf in var_src.glob("*.ttf"):
            shutil.copy2(ttf, var_dir / ttf.name)
        discovered_var = discover_fonts_in_dir(var_dir)
        assert len(discovered_var) == 1
        v_entry = discovered_var[0]
        assert v_entry["name"] == "Ubuntu Sans"
        assert v_entry["variable"] is True
        assert v_entry["upright"] == "UbuntuSans[wdth,wght].ttf"
        assert v_entry["italic"] == "UbuntuSans-Italic[wdth,wght].ttf"
        v_css = generate_css_font_faces([v_entry])
        assert "font-weight: 100 800;" in v_css
        assert "font-style: italic;" in v_css

    static_src = Path("/usr/share/fonts/truetype/custom/ubuntu")
    if static_src.is_dir():
        st_dir = tmp_path / "st_fonts"
        st_dir.mkdir()
        for ttf in static_src.glob("Ubuntu-*.ttf"):
            shutil.copy2(ttf, st_dir / ttf.name)
        spec_st = ThemeSpec(
            name="dedup_test",
            fonts=FontSpec(
                css_body_stack="'Ubuntu', sans-serif",
                fonts_dirs=(str(st_dir),),
                registered_families={
                    "Ubuntu": {
                        "dir": str(st_dir),
                        "upright": "Ubuntu-Regular.ttf",
                        "bold": "Ubuntu-Bold.ttf",
                        "italic": "Ubuntu-Italic.ttf",
                        "bold_italic": "Ubuntu-BoldItalic.ttf",
                        "extra_faces": [
                            {"file": "Ubuntu-Light.ttf", "weight": 300, "style": "normal"},
                            {"file": "Ubuntu-LightItalic.ttf", "weight": 300, "style": "italic"},
                            {"file": "Ubuntu-Medium.ttf", "weight": 500, "style": "normal"},
                            {"file": "Ubuntu-MediumItalic.ttf", "weight": 500, "style": "italic"},
                        ],
                    }
                },
            ),
        )
        deduped = collect_theme_fonts(SimpleNamespace(doxtr_fonts={}), spec=spec_st)
        assert [e["name"] for e in deduped] == ["Ubuntu"]
        assert len(collect_font_files(deduped)) == 8


def test_two_axis_layout_selection_overrides_and_fallback(tmp_path: Path, monkeypatch) -> None:
    import sys
    from types import ModuleType
    import sphinx as _sphinx
    from doxtr_theme_core.orchestrator import _REGISTRY

    basic_theme_dir = str(Path(_sphinx.__file__).resolve().parent / "themes" / "basic")

    core_html = ModuleType("doxtr_html_layout_core")
    core_html.setup = lambda app: (app.add_html_theme("doxtr_core", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]
    core_pdf = ModuleType("doxtr_pdf_layout_core")
    core_pdf.setup = lambda app: {"version": "0.1.0"}  # type: ignore[attr-defined]
    core_epub = ModuleType("doxtr_epub_layout_core")
    core_epub.setup = lambda app: (app.add_html_theme("doxtr_epub_core", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]

    atlas_html = ModuleType("doxtr_html_layout_atlas")
    atlas_html.setup = lambda app: (app.add_html_theme("doxtr_atlas", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]
    atlas_pdf = ModuleType("doxtr_pdf_layout_atlas")
    atlas_pdf.setup = lambda app: {"version": "0.1.0"}  # type: ignore[attr-defined]
    atlas_epub = ModuleType("doxtr_epub_layout_atlas")
    atlas_epub.setup = lambda app: (app.add_html_theme("doxtr_epub_atlas", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]

    user_html = ModuleType("doxtr_html_layout_user")
    user_html.setup = lambda app: (app.add_html_theme("doxtr_user", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]

    atlas_brand = ThemeSpec(
        name="atlasbrand",
        default_layout="atlas",
        light=ColorPalette(primary="#268BD2", page="#FDF6E3"),
        dark=ColorPalette(primary="#268BD2", page="#002B36"),
    )
    brand_mod = ModuleType("doxtr_theme_atlasbrand")
    brand_mod.setup = lambda app: setup_brand_theme(app, "atlasbrand")  # type: ignore[attr-defined]

    register_brand_theme(atlas_brand)
    assert get_layout("html", "atlas") is not None
    assert {"core", "atlas"} <= {r.name for r in list_layouts("html")}

    for name, mod in {
        "doxtr_html_layout_core": core_html,
        "doxtr_pdf_layout_core": core_pdf,
        "doxtr_epub_layout_core": core_epub,
        "doxtr_html_layout_atlas": atlas_html,
        "doxtr_pdf_layout_atlas": atlas_pdf,
        "doxtr_epub_layout_atlas": atlas_epub,
        "doxtr_html_layout_user": user_html,
        "doxtr_theme_atlasbrand": brand_mod,
    }.items():
        monkeypatch.setitem(sys.modules, name, mod)

    try:
        # 1) default_layout="atlas" auto-loads all 3 Atlas layouts & defaults html_theme / epub_theme
        s1 = tmp_path / "ax1"
        s1.mkdir()
        (s1 / "conf.py").write_text("project = 'Ax1'\nextensions = ['doxtr_theme_atlasbrand']\n", encoding="utf-8")
        (s1 / "index.rst").write_text("Ax1\n===\n", encoding="utf-8")
        app1 = Sphinx(str(s1), str(s1), str(tmp_path / "out_ax1"), str(tmp_path / "dt_ax1"), buildername="html")
        assert app1.config.html_theme == "doxtr_atlas"
        assert app1.config.epub_theme == "doxtr_epub_atlas"
        assert "doxtr_html_layout_atlas" in app1.extensions
        assert "doxtr_pdf_layout_atlas" in app1.extensions
        assert "doxtr_epub_layout_atlas" in app1.extensions

        # 2) Global doxtr_layout = "core" overrides brand default_layout="atlas" across all formats
        s2 = tmp_path / "ax2"
        s2.mkdir()
        (s2 / "conf.py").write_text(
            "project = 'Ax2'\nextensions = ['doxtr_theme_atlasbrand']\ndoxtr_layout = 'core'\n",
            encoding="utf-8",
        )
        (s2 / "index.rst").write_text("Ax2\n===\n", encoding="utf-8")
        app2 = Sphinx(str(s2), str(s2), str(tmp_path / "out_ax2"), str(tmp_path / "dt_ax2"), buildername="html")
        assert app2.config.html_theme == "doxtr_core"
        assert app2.config.epub_theme == "doxtr_epub_core"
        assert "doxtr_html_layout_core" in app2.extensions
        assert "doxtr_pdf_layout_core" in app2.extensions
        assert "doxtr_epub_layout_core" in app2.extensions
        assert "doxtr_html_layout_atlas" not in app2.extensions

        # 3) Per-format overrides (doxtr_pdf_layout='core', doxtr_epub_layout='none', html_theme='doxtr_core')
        s3 = tmp_path / "ax3"
        s3.mkdir()
        (s3 / "conf.py").write_text(
            "project = 'Ax3'\nextensions = ['doxtr_theme_atlasbrand']\n"
            "doxtr_layout = 'atlas'\ndoxtr_pdf_layout = 'core'\ndoxtr_epub_layout = 'none'\nhtml_theme = 'doxtr_core'\n",
            encoding="utf-8",
        )
        (s3 / "index.rst").write_text("Ax3\n===\n", encoding="utf-8")
        app3 = Sphinx(str(s3), str(s3), str(tmp_path / "out_ax3"), str(tmp_path / "dt_ax3"), buildername="html")
        assert "doxtr_html_layout_core" in app3.extensions
        assert "doxtr_pdf_layout_core" in app3.extensions
        assert "doxtr_epub_layout_atlas" not in app3.extensions
        assert "doxtr_epub_layout_core" not in app3.extensions

        # 4) Fallback to Core when Atlas packages are absent
        monkeypatch.setitem(sys.modules, "doxtr_html_layout_atlas", None)
        monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_atlas", None)
        monkeypatch.setitem(sys.modules, "doxtr_epub_layout_atlas", None)
        s4 = tmp_path / "ax4"
        s4.mkdir()
        (s4 / "conf.py").write_text("project = 'Ax4'\nextensions = ['doxtr_theme_atlasbrand']\n", encoding="utf-8")
        (s4 / "index.rst").write_text("Ax4\n===\n", encoding="utf-8")
        app4 = Sphinx(str(s4), str(s4), str(tmp_path / "out_ax4"), str(tmp_path / "dt_ax4"), buildername="html")
        assert app4.config.html_theme == "doxtr_core"
        assert app4.config.epub_theme == "doxtr_epub_core"
        assert "doxtr_html_layout_core" in app4.extensions
        assert "doxtr_pdf_layout_core" in app4.extensions
        assert "doxtr_epub_layout_core" in app4.extensions

        # 5) Safety net for future new themes:
        #    - DEFAULT_CORE_THEME_SPEC remains explicitly on 'core'
        assert DEFAULT_CORE_THEME_SPEC.default_layout == "core"

        #    - Omitting default_layout on any new ThemeSpec defaults to 'atlas'
        monkeypatch.setitem(sys.modules, "doxtr_html_layout_atlas", atlas_html)
        monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_atlas", atlas_pdf)
        monkeypatch.setitem(sys.modules, "doxtr_epub_layout_atlas", atlas_epub)
        bare_brand = ThemeSpec(
            name="barenewbrand",
            light=ColorPalette(primary="#268BD2", page="#FDF6E3"),
            dark=ColorPalette(primary="#268BD2", page="#002B36"),
        )
        assert bare_brand.default_layout == "atlas"
        bare_mod = ModuleType("doxtr_theme_barenewbrand")
        bare_mod.setup = lambda app: setup_brand_theme(app, "barenewbrand")  # type: ignore[attr-defined]
        register_brand_theme(bare_brand)
        monkeypatch.setitem(sys.modules, "doxtr_theme_barenewbrand", bare_mod)

        s5 = tmp_path / "ax5"
        s5.mkdir()
        (s5 / "conf.py").write_text("project = 'Ax5'\nextensions = ['doxtr_theme_barenewbrand']\n", encoding="utf-8")
        (s5 / "index.rst").write_text("Ax5\n===\n", encoding="utf-8")
        app5 = Sphinx(str(s5), str(s5), str(tmp_path / "out_ax5"), str(tmp_path / "dt_ax5"), buildername="html")
        assert app5.config.html_theme == "doxtr_atlas"
        assert app5.config.epub_theme == "doxtr_epub_atlas"
        assert "doxtr_html_layout_atlas" in app5.extensions
        assert "doxtr_pdf_layout_atlas" in app5.extensions
        assert "doxtr_epub_layout_atlas" in app5.extensions

        #    - Missing custom default_layout falls back to Atlas when installed, then Core when absent
        missing_brand = ThemeSpec(
            name="missinglayoutbrand",
            default_layout="nonexistent",
            light=ColorPalette(primary="#268BD2", page="#FDF6E3"),
            dark=ColorPalette(primary="#268BD2", page="#002B36"),
        )
        missing_mod = ModuleType("doxtr_theme_missinglayoutbrand")
        missing_mod.setup = lambda app: setup_brand_theme(app, "missinglayoutbrand")  # type: ignore[attr-defined]
        register_brand_theme(missing_brand)
        monkeypatch.setitem(sys.modules, "doxtr_theme_missinglayoutbrand", missing_mod)

        s6a = tmp_path / "ax6a"
        s6a.mkdir()
        (s6a / "conf.py").write_text(
            "project = 'Ax6a'\nextensions = ['doxtr_theme_missinglayoutbrand']\n",
            encoding="utf-8",
        )
        (s6a / "index.rst").write_text("Ax6a\n====\n", encoding="utf-8")
        app6a = Sphinx(str(s6a), str(s6a), str(tmp_path / "out_ax6a"), str(tmp_path / "dt_ax6a"), buildername="html")
        assert app6a.config.html_theme == "doxtr_atlas"
        assert app6a.config.epub_theme == "doxtr_epub_atlas"
        assert "doxtr_html_layout_atlas" in app6a.extensions
        assert "doxtr_pdf_layout_atlas" in app6a.extensions
        assert "doxtr_epub_layout_atlas" in app6a.extensions

        monkeypatch.setitem(sys.modules, "doxtr_html_layout_atlas", None)
        monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_atlas", None)
        monkeypatch.setitem(sys.modules, "doxtr_epub_layout_atlas", None)
        s6b = tmp_path / "ax6b"
        s6b.mkdir()
        (s6b / "conf.py").write_text(
            "project = 'Ax6b'\nextensions = ['doxtr_theme_missinglayoutbrand']\n",
            encoding="utf-8",
        )
        (s6b / "index.rst").write_text("Ax6b\n====\n", encoding="utf-8")
        app6b = Sphinx(str(s6b), str(s6b), str(tmp_path / "out_ax6b"), str(tmp_path / "dt_ax6b"), buildername="html")
        assert app6b.config.html_theme == "doxtr_core"
        assert app6b.config.epub_theme == "doxtr_epub_core"
        assert "doxtr_html_layout_core" in app6b.extensions
        assert "doxtr_pdf_layout_core" in app6b.extensions
        assert "doxtr_epub_layout_core" in app6b.extensions

        #    - Explicit default_layout='core' stays on Core even when Atlas is installed
        monkeypatch.setitem(sys.modules, "doxtr_html_layout_atlas", atlas_html)
        monkeypatch.setitem(sys.modules, "doxtr_pdf_layout_atlas", atlas_pdf)
        monkeypatch.setitem(sys.modules, "doxtr_epub_layout_atlas", atlas_epub)
        explicit_core_brand = ThemeSpec(
            name="explicitcorebrand",
            default_layout="core",
            light=ColorPalette(primary="#268BD2", page="#FDF6E3"),
            dark=ColorPalette(primary="#268BD2", page="#002B36"),
        )
        explicit_core_mod = ModuleType("doxtr_theme_explicitcorebrand")
        explicit_core_mod.setup = lambda app: setup_brand_theme(app, "explicitcorebrand")  # type: ignore[attr-defined]
        register_brand_theme(explicit_core_brand)
        monkeypatch.setitem(sys.modules, "doxtr_theme_explicitcorebrand", explicit_core_mod)

        s7 = tmp_path / "ax7"
        s7.mkdir()
        (s7 / "conf.py").write_text(
            "project = 'Ax7'\nextensions = ['doxtr_theme_explicitcorebrand']\n",
            encoding="utf-8",
        )
        (s7 / "index.rst").write_text("Ax7\n===\n", encoding="utf-8")
        app7 = Sphinx(str(s7), str(s7), str(tmp_path / "out_ax7"), str(tmp_path / "dt_ax7"), buildername="html")
        assert app7.config.html_theme == "doxtr_core"
        assert app7.config.epub_theme == "doxtr_epub_core"
        assert "doxtr_html_layout_core" in app7.extensions
        assert "doxtr_pdf_layout_core" in app7.extensions
        assert "doxtr_epub_layout_core" in app7.extensions
    finally:
        _REGISTRY._brands.pop("atlasbrand", None)
        _REGISTRY._brands.pop("barenewbrand", None)
        _REGISTRY._brands.pop("missinglayoutbrand", None)
        _REGISTRY._brands.pop("explicitcorebrand", None)


def test_grid_layout_registration_and_dynamic_theme_resolution(tmp_path: Path, monkeypatch) -> None:
    import sys
    from types import ModuleType
    import sphinx as _sphinx
    from doxtr_theme_core.orchestrator import _REGISTRY, _theme_name_to_extension

    # 1) Pre-registered grid layouts and theme-name mappings
    html_grid = get_layout("html", "grid")
    pdf_grid = get_layout("pdf", "grid")
    epub_grid = get_layout("epub", "grid")
    assert html_grid is not None and html_grid.extension_name == "doxtr_html_layout_grid"
    assert html_grid.html_theme_name == "doxtr_grid"
    assert pdf_grid is not None and pdf_grid.extension_name == "doxtr_pdf_layout_grid"
    assert epub_grid is not None and epub_grid.extension_name == "doxtr_epub_layout_grid"
    assert epub_grid.html_theme_name == "doxtr_epub_grid"

    assert _theme_name_to_extension("html", "doxtr_grid") == "doxtr_html_layout_grid"
    assert _theme_name_to_extension("html", "grid") == "doxtr_html_layout_grid"
    assert _theme_name_to_extension("html", "doxtr_html_layout_grid") == "doxtr_html_layout_grid"
    assert _theme_name_to_extension("epub", "doxtr_epub_grid") == "doxtr_epub_layout_grid"
    assert _theme_name_to_extension("epub", "doxtr_epub_layout_grid") == "doxtr_epub_layout_grid"

    # 2) Entry-point fallback resolves future custom doxtr_*_layout_* themes without hardcoding
    class _FakeEP:
        def __init__(self, name: str, value: str) -> None:
            self.name = name
            self.value = value

    monkeypatch.setattr(
        "doxtr_theme_core.orchestrator.importlib_metadata.entry_points",
        lambda *, group="": [_FakeEP("doxtr_future", "doxtr_html_layout_future")],
    )
    assert _theme_name_to_extension("html", "doxtr_future") == "doxtr_html_layout_future"
    assert _theme_name_to_extension("epub", "doxtr_future") is None

    # 3) End-to-end Sphinx config-inited resolution for doxtr_layout='grid'
    basic_theme_dir = str(Path(_sphinx.__file__).resolve().parent / "themes" / "basic")
    grid_html = ModuleType("doxtr_html_layout_grid")
    grid_html.setup = lambda app: (app.add_html_theme("doxtr_grid", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]
    grid_pdf = ModuleType("doxtr_pdf_layout_grid")
    grid_pdf.setup = lambda app: {"version": "0.1.0"}  # type: ignore[attr-defined]
    grid_epub = ModuleType("doxtr_epub_layout_grid")
    grid_epub.setup = lambda app: (app.add_html_theme("doxtr_epub_grid", basic_theme_dir), {"version": "0.1.0"})[1]  # type: ignore[attr-defined]
    grid_brand = ThemeSpec(
        name="gridtest",
        default_layout="grid",
        light=ColorPalette(primary="#B83D00", page="#F7F9FC"),
        dark=ColorPalette(primary="#FF8300", page="#060912"),
    )
    grid_brand_mod = ModuleType("doxtr_theme_gridtest")
    grid_brand_mod.setup = lambda app: setup_brand_theme(app, "gridtest")  # type: ignore[attr-defined]
    register_brand_theme(grid_brand)

    for mod_name, mod_obj in {
        "doxtr_html_layout_grid": grid_html,
        "doxtr_pdf_layout_grid": grid_pdf,
        "doxtr_epub_layout_grid": grid_epub,
        "doxtr_theme_gridtest": grid_brand_mod,
    }.items():
        monkeypatch.setitem(sys.modules, mod_name, mod_obj)

    try:
        s_grid = tmp_path / "grid_ax"
        s_grid.mkdir()
        (s_grid / "conf.py").write_text("project = 'GridAx'\nextensions = ['doxtr_theme_gridtest']\n", encoding="utf-8")
        (s_grid / "index.rst").write_text("GridAx\n======\n", encoding="utf-8")
        app_grid = Sphinx(str(s_grid), str(s_grid), str(tmp_path / "out_g"), str(tmp_path / "dt_g"), buildername="html")
        assert app_grid.config.html_theme == "doxtr_grid"
        assert app_grid.config.epub_theme == "doxtr_epub_grid"
        assert "doxtr_html_layout_grid" in app_grid.extensions
        assert "doxtr_pdf_layout_grid" in app_grid.extensions
        assert "doxtr_epub_layout_grid" in app_grid.extensions
    finally:
        _REGISTRY._brands.pop("gridtest", None)
