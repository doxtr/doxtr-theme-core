"""Tests for shared image-theming context, WCAG derivation, native pairs, and sidecar autoload."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from sphinx.application import Sphinx

from doxtr_theme_core import (
    adapt_fill_and_text_for_mode,
    adapt_series_colors,
    autoload_image_theming_sidecar,
    derive_image_theme_context,
    find_dark_source_sibling,
    get_contrast_ratio,
    get_native_image_pairs,
    mark_image_native_handled,
    register_native_image_pair,
    resolve_active_image_theme_context,
    resolve_image_reference_backgrounds,
    resolve_image_theme_contexts,
    should_emit_dual_theme_images,
)


def test_reference_bg_precedence_and_overrides() -> None:
    cfg_standalone = SimpleNamespace()
    light_bg, dark_bg = resolve_image_reference_backgrounds(cfg_standalone)
    assert light_bg == "#FFFFFF"
    assert dark_bg == "#242424"

    cfg_dict = SimpleNamespace(
        doxtr_image_reference_bg={"light": "#FDF6E3", "dark": "#002B36"},
        doxtr_wcag_level=7.0,
    )
    light_bg, dark_bg = resolve_image_reference_backgrounds(cfg_dict)
    assert light_bg == "#FDF6E3"
    assert dark_bg == "#002B36"

    light_ctx, dark_ctx = resolve_image_theme_contexts(cfg_dict)
    assert light_ctx.wcag_level == 7.0
    assert dark_ctx.wcag_level == 7.0
    assert get_contrast_ratio(light_ctx.text, "#FDF6E3") >= 7.0
    assert get_contrast_ratio(dark_ctx.text, "#002B36") >= 7.0
    assert get_contrast_ratio(dark_ctx.line, "#002B36") >= 7.0

    cfg_str = SimpleNamespace(
        doxtr_image_reference_bg="#FAF8FC",
        doxtr_image_reference_bg_dark="#111015",
        doxtr_dark_mode=True,
    )
    active = resolve_active_image_theme_context(cfg_str)
    assert active.is_dark is True
    assert active.reference_bg == "#111015"
    assert get_contrast_ratio(active.primary, "#111015") >= 4.5


def test_derive_image_theme_context_wcag_and_series() -> None:
    # Low-contrast inputs should automatically be adjusted against reference_bg.
    dark_ctx = derive_image_theme_context(
        "dark",
        "#060912",
        {"text": "#333333", "text_muted": "#222222", "primary": "#112233", "danger": "#440000"},
        wcag_level=4.5,
    )
    assert dark_ctx.transparent is True
    assert get_contrast_ratio(dark_ctx.text, "#060912") >= 4.5
    assert get_contrast_ratio(dark_ctx.text_muted, "#060912") >= 4.5
    assert get_contrast_ratio(dark_ctx.primary, "#060912") >= 4.5
    assert get_contrast_ratio(dark_ctx.danger, "#060912") >= 4.5
    assert get_contrast_ratio(dark_ctx.border, "#060912") >= 3.0
    assert len(dark_ctx.series) >= 6
    for c in dark_ctx.series:
        assert get_contrast_ratio(c, "#060912") >= 4.5


def test_adapt_fill_and_series_colors() -> None:
    light_ctx = derive_image_theme_context("light", "#FFFFFF", wcag_level=4.5)
    dark_ctx = derive_image_theme_context("dark", "#111015", wcag_level=4.5)

    l_fill, l_txt = adapt_fill_and_text_for_mode("#BFD8D2", light_ctx)
    assert l_fill == "#BFD8D2"
    assert get_contrast_ratio(l_txt, l_fill) >= 4.5

    d_fill, d_txt = adapt_fill_and_text_for_mode("#BFD8D2", dark_ctx)
    assert d_fill != "#BFD8D2"
    assert get_contrast_ratio(d_txt, d_fill) >= 4.5

    series_dark = adapt_series_colors(["#183060", "#FEDCD2"], dark_ctx)
    for c in series_dark:
        assert get_contrast_ratio(c, dark_ctx.reference_bg) >= 4.5


def test_dual_theme_emission_gating_and_native_registry() -> None:
    html_builder = SimpleNamespace(name="html", format="html")
    epub_builder = SimpleNamespace(name="epub3", format="html")
    latex_builder = SimpleNamespace(name="latex", format="latex")
    cfg = SimpleNamespace(
        doxtr_color_scheme="auto",
        doxtr_dark_mode=False,
        doxtr_html_dark_images=True,
        doxtr_epub_dark_images=True,
    )
    assert should_emit_dual_theme_images(html_builder, cfg) is True
    assert should_emit_dual_theme_images(epub_builder, cfg) is True
    assert should_emit_dual_theme_images(latex_builder, cfg) is False
    assert should_emit_dual_theme_images(html_builder, cfg, classes=["only-light"]) is False

    cfg_dark = SimpleNamespace(
        doxtr_color_scheme="dark",
        doxtr_dark_mode=True,
        doxtr_html_dark_images=True,
        doxtr_epub_dark_images=True,
    )
    assert should_emit_dual_theme_images(html_builder, cfg_dark) is False

    app = SimpleNamespace(env=SimpleNamespace(), config=cfg)
    register_native_image_pair(app, "_images/foo.svg", "_images/foo-dark.svg")
    assert get_native_image_pairs(app.env) == {"foo.svg": "foo-dark.svg"}
    assert "foo-dark.svg" in app.env._doxtr_epub_native_dark_siblings
    assert "foo.svg" in app.env._doxtr_native_image_files
    assert "foo-dark.svg" in app.env._doxtr_native_image_files

    mark_image_native_handled(app, "_images/bar.png")
    assert "bar.png" in app.env._doxtr_native_image_files
    assert "bar.png" in app.env._doxtr_dark_substituted


def test_find_dark_source_sibling(tmp_path: Path) -> None:
    base = tmp_path / "arch.drawio"
    base.write_text("<mxfile/>", encoding="utf-8")
    assert find_dark_source_sibling(base) is None

    dark_dash = tmp_path / "arch-dark.drawio"
    dark_dash.write_text("<mxfile/>", encoding="utf-8")
    assert find_dark_source_sibling(base) == dark_dash

    dark_under = tmp_path / "arch_dark.drawio"
    dark_under.write_text("<mxfile/>", encoding="utf-8")
    assert find_dark_source_sibling(base) == dark_under


def test_sidecar_autoload_respects_disable_and_survives_error(monkeypatch, tmp_path: Path) -> None:
    class FakeEP:
        name = "broken"
        value = "nonexistent_doxtr_sidecar_mod"

    import importlib.metadata as im

    monkeypatch.setattr(im, "entry_points", lambda **kwargs: [FakeEP()] if kwargs.get("group") == "doxtr.image_theming" else [])

    # Disabled via config -> does not attempt load
    called = []
    app_disabled = SimpleNamespace(
        config=SimpleNamespace(_raw_config={"doxtr_external_image_theming": False}, _overrides={}),
        extensions={},
        setup_extension=lambda name: called.append(name),
    )
    assert autoload_image_theming_sidecar(app_disabled) == []
    assert called == []

    # Enabled with broken sidecar -> warns and does not raise
    def _boom(name: str) -> None:
        raise RuntimeError("boom")

    app_err = SimpleNamespace(
        config=SimpleNamespace(_raw_config={}, _overrides={}),
        extensions={},
        setup_extension=_boom,
    )
    assert autoload_image_theming_sidecar(app_err) == []

    # Real Sphinx build with doxtr_external_image_theming=False loads cleanly
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    (src / "conf.py").write_text(
        "extensions = ['doxtr_theme_core']\ndoxtr_external_image_theming = False\n",
        encoding="utf-8",
    )
    (src / "index.rst").write_text("Hello\n=====\n\nBody.\n", encoding="utf-8")
    app = Sphinx(str(src), str(src), str(out), str(tmp_path / "dt"), "html")
    assert app.config.doxtr_image_transparent is True
    assert app.config.doxtr_image_theme_mode == "respect"
    assert app.config.doxtr_external_image_theming is False
